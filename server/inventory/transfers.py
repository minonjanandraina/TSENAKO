"""Transfert entre dépôts — document ``Transfer`` (RG-S4, RG-S10, décidé le 10/12).

Cycle ``PREPARATION → SENT → RECEIVED`` (ou ``CANCELLED`` tant que non envoyé) :

- **Préparation** : on compose les lignes (modifiables), aucun mouvement de stock.
- **Envoi** : référence sans trou attribuée (RG-X10) ; une sortie ``TRANSFER`` par ligne au
  dépôt source, au CMUP du moment, figé sur ``TransferLine.unit_cost`` (RG-S9). La garde de
  stock négatif (RG-S3) refuse un envoi au-delà du disponible.
- **Réception** : quantités reçues ≤ envoyées (défaut = envoyé). Entrée ``TRANSFER`` de la
  quantité envoyée au dépôt destination, au coût figé, puis l'écart éventuel sort en
  ``ADJUST_OUT`` « perte en transit » avec motif obligatoire (RG-S7). Ainsi le ledger garde
  la trace de la perte et ``Stock`` reste la somme des mouvements (RG-S1).

Entre l'envoi et la réception, la marchandise n'est dans aucun dépôt (« en transit »).
Toutes les écritures passent par ``inventory.services`` (seule porte sur ``Stock``).
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction
from django.utils import timezone

from core.sequences import next_reference

from . import services
from .models import MovementType, SourceType, Transfer, TransferLine

_EPS = 1e-9
Status = Transfer.Status


def _check_lines(lines) -> None:
    if not lines:
        raise ValueError("un transfert a au moins une ligne")
    products = [row["product"].pk for row in lines]
    if len(set(products)) != len(products):
        raise ValueError("produit en double dans le transfert")
    for row in lines:
        if not row["quantity_sent"] or row["quantity_sent"] <= _EPS:
            raise ValueError("quantité à transférer strictement positive attendue")


@transaction.atomic
def create_transfer(
    *, source_storage, destination_storage, insert_by, lines, transfer_date=None, note=None,
    replenishment_request=None,
) -> Transfer:
    """Crée un transfert ``PREPARATION``. ``lines`` = ``[{"product", "quantity_sent"}]``."""
    if source_storage.pk == destination_storage.pk:
        raise ValueError("dépôt source et destination identiques (RG-S4)")
    _check_lines(lines)
    transfer = Transfer.objects.create(
        source_storage=source_storage, destination_storage=destination_storage,
        insert_by=insert_by, transfer_date=transfer_date or dt.date.today(), note=note,
        replenishment_request=replenishment_request, status=Status.PREPARATION,
    )
    for row in lines:
        TransferLine.objects.create(transfer=transfer, product=row["product"],
                                    quantity_sent=row["quantity_sent"])
    return transfer


@transaction.atomic
def set_lines(transfer: Transfer, *, lines, note=None) -> Transfer:
    """Remplace les lignes d'un transfert en préparation (le document entier est l'unité)."""
    if transfer.status != Status.PREPARATION:
        raise ValueError("seul un transfert en préparation est modifiable (RG-S10)")
    _check_lines(lines)
    transfer.lines.all().delete()
    for row in lines:
        TransferLine.objects.create(transfer=transfer, product=row["product"],
                                    quantity_sent=row["quantity_sent"])
    if note is not None:
        transfer.note = note or None
    transfer.save(update_fields=["note", "updated_at"])
    return transfer


@transaction.atomic
def send(transfer: Transfer, *, sent_by, device_id=None, on_date=None) -> Transfer:
    """``PREPARATION → SENT`` : sorties du dépôt source, CMUP figé par ligne."""
    if transfer.status != Status.PREPARATION:
        raise ValueError("seul un transfert en préparation peut être envoyé (RG-S10)")
    device_id = device_id or f"storage-{transfer.source_storage_id}"
    transfer.reference, _ = next_reference("TRANSFER", device_id)
    for line in transfer.lines.select_related("product"):
        out = services.record_exit(
            storage=transfer.source_storage, product=line.product, quantity=line.quantity_sent,
            source_type=SourceType.TRANSFER, movement_type=MovementType.TRANSFER,
            source_id=transfer.pk, insert_by=sent_by, movement_date=on_date,
            reference=transfer.reference, note=transfer.note,
            source_storage=transfer.source_storage, destination_storage=transfer.destination_storage,
        )
        line.unit_cost = out.unit_cost
        line.save(update_fields=["unit_cost"])
    transfer.status = Status.SENT
    transfer.sent_by = sent_by
    transfer.sent_at = timezone.now()
    transfer.save(update_fields=["reference", "status", "sent_by", "sent_at", "updated_at"])
    from notifications import services as notify
    notify.transfer_sent(transfer)
    return transfer


@transaction.atomic
def receive(transfer: Transfer, *, received_by, received_quantities=None, loss_reason=None,
            on_date=None) -> Transfer:
    """``SENT → RECEIVED`` : entrée au dépôt destination, écart = perte en transit (RG-S10).

    ``received_quantities`` = ``{lineId: quantité}`` (défaut = quantité envoyée). Une
    quantité reçue doit être comprise entre 0 et l'envoyé ; tout écart exige un motif.
    """
    if transfer.status != Status.SENT:
        raise ValueError("seul un transfert envoyé peut être réceptionné (RG-S10)")
    received_quantities = received_quantities or {}
    lines = list(transfer.lines.select_related("product"))
    for line in lines:
        qty = float(received_quantities.get(line.pk, line.quantity_sent))
        if qty < -_EPS or qty - line.quantity_sent > _EPS:
            raise ValueError(
                f"quantité reçue {qty} hors limites : entre 0 et l'envoyé ({line.quantity_sent}) (RG-S10)"
            )
        line.quantity_received = qty
    has_loss = any(line.quantity_sent - line.quantity_received > _EPS for line in lines)
    if has_loss and not (loss_reason or "").strip():
        raise ValueError("motif obligatoire pour une perte en transit (RG-S7)")

    common = dict(source_type=SourceType.TRANSFER, source_id=transfer.pk, insert_by=received_by,
                  movement_date=on_date, reference=transfer.reference)
    for line in lines:
        services.record_entry(
            storage=transfer.destination_storage, product=line.product,
            quantity=line.quantity_sent, unit_cost=line.unit_cost or 0.0,
            movement_type=MovementType.TRANSFER, note=transfer.note,
            source_storage=transfer.source_storage, destination_storage=transfer.destination_storage,
            **common,
        )
        loss = line.quantity_sent - line.quantity_received
        if loss > _EPS:
            services.record_exit(
                storage=transfer.destination_storage, product=line.product, quantity=loss,
                movement_type=MovementType.ADJUST_OUT,
                note=f"Perte en transit {transfer.reference} : {loss_reason.strip()}", **common,
            )
        line.save(update_fields=["quantity_received"])

    transfer.status = Status.RECEIVED
    transfer.received_by = received_by
    transfer.received_at = timezone.now()
    if has_loss:
        transfer.note = (transfer.note + "\n" if transfer.note else "") + f"Perte : {loss_reason.strip()}"
    transfer.save(update_fields=["status", "received_by", "received_at", "note", "updated_at"])
    return transfer


@transaction.atomic
def cancel(transfer: Transfer, *, cancelled_by=None, reason=None) -> Transfer:
    """Annule un transfert **non envoyé** (aucun mouvement n'a eu lieu).

    S'il venait d'une demande de réappro, celle-ci redevient ``APPROVED`` (à re-satisfaire).
    Un transfert envoyé ne s'annule pas : on le réceptionne (avec perte au besoin)."""
    if transfer.status != Status.PREPARATION:
        raise ValueError("seul un transfert en préparation peut être annulé (RG-S10)")
    transfer.status = Status.CANCELLED
    if reason:
        transfer.note = (transfer.note + "\n" if transfer.note else "") + f"Annulation : {reason}"
    transfer.save(update_fields=["status", "note", "updated_at"])
    request = transfer.replenishment_request
    if request is not None and request.status == request.Status.FULFILLED:
        request.status = request.Status.APPROVED
        request.save(update_fields=["status", "updated_at"])
    return transfer
