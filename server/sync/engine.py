"""Moteur de synchro (§11) — appliqué par ``/sync/push`` et ``/sync/pull``.

**Push (appareil → serveur)** : chaque ligne arrive **sans PK**, identifiée par son ``uuid``,
ses FK exprimées par l'``uuid`` de la ligne visée (clé ``<champ>_uuid``). L'insertion est
**idempotente par ``uuid``** (rejouer un lot ne crée pas de doublon, RG-X12). Le serveur est
la vérité sur les PK et renvoie la table ``uuid → id``.

- Ledgers / lignes (``light``) : ajout seul, jamais de conflit (RG-X3) — un ``uuid`` déjà vu
  est ignoré.
- Référentiels / documents (``full`` / ``document``) : s'ils existent déjà, **conflit** si le
  serveur les a modifiés depuis le dernier pull de l'appareil (comparaison sur ``updatedAt``
  serveur, jamais l'horloge du téléphone, §838). Résolution selon ``SYNC_CONFLICT_POLICY``
  (``ASK`` / ``DEVICE_WINS`` / ``SERVER_WINS``), surchargée par ``resolution`` du lot (RG-X9).

**Pull (serveur → appareil)**, incrémental (RG-X12) : ``light`` → ``id > sinceId`` ; ``full`` /
``document`` → ``updatedAt > sinceUpdatedAt``. Les FK sont renvoyées en PK serveur **et** en
``uuid``. Curseur et page suivante renvoyés pour la relecture avec marge (§824).

**Cloisonnement par société** (``tenancy``) : un appareil ne reçoit, ne modifie et ne
référence que des lignes de sa société ; une ligne qui en sortirait est rejetée.
"""
from __future__ import annotations

import datetime as dt
import uuid as uuid_lib

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from company.models import CompanySetting

from .registry import DOCUMENT, FULL, LIGHT, entry
from .tenancy import belongs, scope

ASK, DEVICE_WINS, SERVER_WINS = "ASK", "DEVICE_WINS", "SERVER_WINS"
DEFAULT_POLICY = ASK


class SyncError(ValueError):
    pass


# --- Sérialisation ------------------------------------------------------------

def _to_json(value):
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    if isinstance(value, uuid_lib.UUID):
        return str(value)
    return value


def conflict_policy(company) -> str:
    """Politique de résolution de la société (``CompanySetting``), ``ASK`` par défaut (RG-X9)."""
    if company is None:
        return DEFAULT_POLICY
    row = CompanySetting.objects.filter(company=company, setting_key="SYNC_CONFLICT_POLICY").first()
    value = row.setting_value if row else None
    return value if value in (ASK, DEVICE_WINS, SERVER_WINS) else DEFAULT_POLICY


# --- Push ---------------------------------------------------------------------

def _resolve_fks(e, row: dict, *, company, creating: bool, instance=None):
    """Renseigne les FK d'après les ``<champ>_uuid`` du lot. Lève ``SyncError`` si parent absent
    **ou d'une autre société** (indiscernables pour l'appareil : aucune fuite d'existence)."""
    assignments = {}
    for attname, field_name, target in e.fk_fields:
        key = f"{field_name}_uuid"
        if key in row:
            ref = row[key]
            if ref in (None, ""):
                assignments[attname] = None
            else:
                parent = scope(target.objects.filter(uuid=ref), company).first()
                if parent is None:
                    raise SyncError(f"parent {field_name} uuid={ref} introuvable (ordre de synchro ?)")
                assignments[attname] = parent.pk
        elif creating:
            assignments[attname] = None  # FK non fournie → NULL à la création
    return assignments


def _apply_scalars(e, instance, row: dict):
    for name in e.scalar_fields:
        if name in row:
            field = e.model._meta.get_field(name)
            setattr(instance, name, field.to_python(row[name]))


@transaction.atomic
def push_rows(table: str, rows: list[dict], *, company=None, resolution: str | None = None) -> dict:
    """Insère / met à jour un lot (idempotent par ``uuid``). Voir en-tête du module.

    Renvoie ``{"mappings": {uuid: id}, "rejected": [...], "conflicts": [...]}``.
    """
    e = entry(table)
    model = e.model
    policy = resolution or conflict_policy(company)

    mappings, rejected, conflicts = {}, [], []
    for row in rows:
        row_uuid = row.get("uuid")
        if not row_uuid:
            rejected.append({"uuid": None, "reason": "uuid manquant"})
            continue
        try:
            # Savepoint par ligne : une ligne fautive est rejetée sans casser le lot.
            with transaction.atomic():
                _process_row(e, row, row_uuid, policy, mappings, conflicts, company)
        except (SyncError, IntegrityError) as exc:
            rejected.append({"uuid": row_uuid, "reason": str(exc)})
    return {"mappings": mappings, "rejected": rejected, "conflicts": conflicts}


def _process_row(e, row, row_uuid, policy, mappings, conflicts, company):
    existing = e.model.objects.filter(uuid=row_uuid).first()
    if existing is not None and not belongs(existing, company):
        # uuid d'une autre société : jamais lu ni modifié (même réponse qu'un uuid pris).
        raise SyncError("uuid déjà utilisé")

    # Ledgers / lignes : ajout seul, idempotent, jamais de conflit (RG-X3).
    if e.family == LIGHT:
        mappings[row_uuid] = existing.pk if existing is not None else _create(e, row, company).pk
        return

    # Référentiels / documents.
    if existing is None:
        mappings[row_uuid] = _create(e, row, company).pk
        return

    # L'uuid existe → mise à jour potentielle, avec détection de conflit.
    if _server_changed_since(existing, row.get("base_updated_at")):
        if policy == SERVER_WINS:
            # Le serveur garde sa version ; l'appareil sera écrasé au prochain pull.
            conflicts.append({"uuid": row_uuid, "resolution": SERVER_WINS, "id": existing.pk})
            mappings[row_uuid] = existing.pk
            return
        if policy != DEVICE_WINS:  # ASK sans résolution fournie
            conflicts.append({"uuid": row_uuid, "resolution": "ASK", "id": existing.pk,
                              "serverUpdatedAt": _to_json(existing.updated_at)})
            return
        # DEVICE_WINS → on écrase avec la version de l'appareil.
    _update(e, existing, row, company)
    mappings[row_uuid] = existing.pk


def _create(e, row: dict, company):
    instance = e.model(uuid=row["uuid"])
    _apply_scalars(e, instance, row)
    for attname, value in _resolve_fks(e, row, company=company, creating=True).items():
        setattr(instance, attname, value)
    instance.synced_at = timezone.now()
    instance.save()
    _check_tenant(instance, company)
    return instance


def _update(e, instance, row: dict, company):
    _apply_scalars(e, instance, row)
    for attname, value in _resolve_fks(e, row, company=company, creating=False,
                                       instance=instance).items():
        setattr(instance, attname, value)
    instance.synced_at = timezone.now()
    instance.save()
    _check_tenant(instance, company)
    return instance


def _check_tenant(instance, company):
    """Après écriture (dans le savepoint de la ligne) : la ligne doit appartenir à la société
    de l'appareil, sinon elle est rejetée et annulée."""
    if not belongs(instance, company):
        raise SyncError("ligne hors de la société de l'appareil")


def _server_changed_since(instance, base_updated_at) -> bool:
    """Vrai si le serveur a modifié la ligne depuis ce que l'appareil avait pullé (§838)."""
    if base_updated_at in (None, ""):
        return False  # l'appareil n'indique pas de base → pas de conflit détectable
    base = parse_datetime(base_updated_at) if isinstance(base_updated_at, str) else base_updated_at
    if base is None:
        return False
    return instance.updated_at > base


# --- Pull ---------------------------------------------------------------------

def pull_rows(table: str, *, company, since_id: int = 0, since_updated_at=None,
              limit: int = 200) -> dict:
    """Pull incrémental d'une table, limité à la société de l'appareil. Renvoie lignes +
    nouveau curseur + ``hasMore`` (RG-X12)."""
    e = entry(table)
    qs = scope(e.model.objects.all(), company).select_related(*[fn for _, fn, _ in e.fk_fields])

    if e.family == LIGHT:
        qs = qs.filter(pk__gt=since_id or 0).order_by("pk")
    else:
        if since_updated_at not in (None, ""):
            base = parse_datetime(since_updated_at) if isinstance(since_updated_at, str) else since_updated_at
            if base is not None:
                qs = qs.filter(updated_at__gt=base)
        qs = qs.order_by("updated_at", "pk")

    window = list(qs[: limit + 1])
    has_more = len(window) > limit
    page = window[:limit]
    rows = [_serialize(e, obj) for obj in page]

    cursor = {"sinceId": since_id or 0, "sinceUpdatedAt": _to_json(since_updated_at) if since_updated_at else None}
    if page:
        last = page[-1]
        if e.family == LIGHT:
            cursor["sinceId"] = last.pk
        else:
            cursor["sinceUpdatedAt"] = _to_json(last.updated_at)
            cursor["sinceId"] = last.pk
    return {"table": table, "rows": rows, "cursor": cursor, "hasMore": has_more}


def _serialize(e, obj) -> dict:
    row = {"id": obj.pk, "uuid": str(obj.uuid)}
    for name in e.scalar_fields:
        row[name] = _to_json(getattr(obj, name))
    if e.has_updated_at:
        row["updatedAt"] = _to_json(obj.updated_at)
    for attname, field_name, _ in e.fk_fields:
        fk_id = getattr(obj, attname)
        row[f"{field_name}_id"] = fk_id
        parent = getattr(obj, field_name) if fk_id is not None else None
        row[f"{field_name}_uuid"] = str(parent.uuid) if parent is not None else None
    return row
