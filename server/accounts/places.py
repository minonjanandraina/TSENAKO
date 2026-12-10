"""Périmètre par lieu (RG-X6, décidé le 08/12) — affectations ``UserStore`` / ``UserStorage``.

Un utilisateur n'opère que sur ses lieux affectés : **points de vente** (ventes, caisse) et
**dépôts** (stock, achats). Le privilège ``place.all`` (gérant et propriétaire par défaut)
donne toute la société (``None`` = pas de restriction de lieu).
Un utilisateur limité **sans affectation ne voit aucun lieu** (sûr par défaut).

Un vendeur / caissier voit aussi le dépôt de vente de ses points de vente
(``Store.default_storage``) : la vente en sort le stock, il doit pouvoir le consulter.

Une session de caisse appartient au point de vente de son tiroir (``CashSession`` →
``CashRegister`` → ``Store``) : ouvrir une session sur le tiroir d'un point de vente non
affecté est refusé (contrôle unique dans ``check``).
"""
from __future__ import annotations

from rest_framework.exceptions import PermissionDenied

def is_unrestricted(account) -> bool:
    return account.can("place.all")


def store_ids(account) -> set[int] | None:
    """Points de vente autorisés, ou ``None`` (toute la société)."""
    cached = getattr(account, "_tsk_store_ids", False)
    if cached is not False:
        return cached
    from places.models import UserStore

    ids = None if is_unrestricted(account) else set(
        UserStore.objects.filter(
            user=account.anchor, is_deleted=False, store__company=account.company
        ).values_list("store_id", flat=True)
    )
    account._tsk_store_ids = ids
    return ids


def storage_ids(account) -> set[int] | None:
    """Dépôts autorisés (affectés + dépôts de vente des points de vente), ou ``None``."""
    cached = getattr(account, "_tsk_storage_ids", False)
    if cached is not False:
        return cached
    from places.models import Store, UserStorage

    if is_unrestricted(account):
        ids = None
    else:
        ids = set(
            UserStorage.objects.filter(
                user=account.anchor, is_deleted=False, storage__company=account.company
            ).values_list("storage_id", flat=True)
        )
        ids |= set(
            Store.objects.filter(pk__in=store_ids(account)).values_list("default_storage_id", flat=True)
        )
    account._tsk_storage_ids = ids
    return ids


def scope(qs, account, *, store: str | None = None, storage: str | None = None):
    """Restreint ``qs`` aux lieux autorisés via le lookup donné (ex. ``store``, ``sale__store``)."""
    if store is not None:
        ids = store_ids(account)
        if ids is not None:
            qs = qs.filter(**{f"{store}__in": ids})
    if storage is not None:
        ids = storage_ids(account)
        if ids is not None:
            qs = qs.filter(**{f"{storage}__in": ids})
    return qs


def _store_of(obj):
    """Point de vente porté par un objet (ou ``None`` si l'objet n'en relève pas)."""
    from cashdesk.models import CashRegister, CashSession
    from places.models import Store
    from sales.models import Sale

    if isinstance(obj, Store):
        return obj.pk
    if isinstance(obj, CashRegister):
        return obj.store_id
    if isinstance(obj, CashSession):
        return obj.cash_register.store_id
    if isinstance(obj, Sale):
        return obj.store_id
    return None


def allowed(account, obj) -> bool:
    """Vrai si ``obj`` (point de vente, tiroir, session, vente ou dépôt) est dans le périmètre."""
    from places.models import Storage

    if isinstance(obj, Storage):
        ids = storage_ids(account)
        return ids is None or obj.pk in ids
    store = _store_of(obj)
    if store is None:
        return True  # objet sans lieu : le périmètre société suffit
    ids = store_ids(account)
    return ids is None or store in ids


def check(account, obj) -> None:
    """Lève 403 RG-X6 si ``obj`` relève d'un lieu non affecté à l'utilisateur."""
    if obj is not None and not allowed(account, obj):
        # Détail au format du contrat (§13.1) : {code, rule, message}.
        raise PermissionDenied({
            "code": "PLACE_FORBIDDEN", "rule": "RG-X6",
            "message": "ce lieu ne vous est pas affecté (point de vente ou dépôt)",
        })
