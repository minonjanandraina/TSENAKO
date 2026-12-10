"""Réappro inter-dépôts (§5bis, RG-S8) — ``ReplenishmentRequest``.

Cycle ``DRAFT → REQUESTED → APPROVED → FULFILLED`` (ou ``REJECTED`` / ``CANCELLED``).
Satisfaite par un **transfert** (document ``Transfer``, RG-S10) du dépôt fournisseur vers le
demandeur : le stock bouge à l'envoi puis à la réception du transfert. La quantité approuvée ne peut dépasser le stock
disponible du dépôt fournisseur (contrôlé à l'exécution par la garde de stock négatif).
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction
from django.utils import timezone

from core.sequences import next_reference

from .models import (
    ReplenishmentRequest,
    ReplenishmentRequestLine,
    Stock,
)

_EPS = 1e-9
Status = ReplenishmentRequest.Status


@transaction.atomic
def create_request(
    *, requester_storage, supplier_storage, insert_by, lines, request_date=None, note=None,
) -> ReplenishmentRequest:
    """Crée une demande ``DRAFT``. ``lines`` = ``[{"product", "quantity_requested"}]`` (RG-S8)."""
    if not lines:
        raise ValueError("une demande de réappro a au moins une ligne")
    if requester_storage.pk == supplier_storage.pk:
        raise ValueError("dépôt demandeur et fournisseur identiques (RG-S4)")
    request = ReplenishmentRequest.objects.create(
        requester_storage=requester_storage, supplier_storage=supplier_storage,
        insert_by=insert_by, request_date=request_date or dt.date.today(), note=note,
        status=Status.DRAFT,
    )
    for row in lines:
        ReplenishmentRequestLine.objects.create(
            request=request, product=row["product"], quantity_requested=row["quantity_requested"],
        )
    return request


@transaction.atomic
def submit(request: ReplenishmentRequest, *, device_id=None) -> ReplenishmentRequest:
    """``DRAFT → REQUESTED`` : la référence sans trou est attribuée (RG-X10).

    (La notification au dépôt fournisseur sera posée au sprint Notifications.)
    """
    if request.status != Status.DRAFT:
        raise ValueError("seule une demande DRAFT peut être soumise")
    device_id = device_id or f"storage-{request.requester_storage_id}"
    request.reference, _ = next_reference("REPLENISHMENT", device_id)
    request.status = Status.REQUESTED
    request.save(update_fields=["reference", "status", "updated_at"])
    # RG-S8 : notifier le dépôt fournisseur.
    from notifications import services as notify
    notify.replenishment_request(request)
    return request


@transaction.atomic
def approve(request: ReplenishmentRequest, *, approved_by, approved_quantities=None) -> ReplenishmentRequest:
    """``REQUESTED → APPROVED`` : fixe ``quantity_approved`` par ligne (défaut = demandé).

    Chaque quantité approuvée doit être ≤ stock disponible du dépôt fournisseur (RG-S8).
    """
    if request.status != Status.REQUESTED:
        raise ValueError("seule une demande REQUESTED peut être approuvée")
    approved_quantities = approved_quantities or {}
    for line in request.lines.select_related("product"):
        qty = approved_quantities.get(line.pk, line.quantity_requested)
        if qty < 0:
            raise ValueError("quantité approuvée négative interdite")
        available = _available(request.supplier_storage, line.product)
        if qty - available > _EPS:
            raise ValueError(
                f"quantité approuvée {qty} > stock disponible {available} au dépôt fournisseur (RG-S8)"
            )
        line.quantity_approved = qty
        line.save(update_fields=["quantity_approved"])
    request.status = Status.APPROVED
    request.approved_by = approved_by
    request.approved_at = timezone.now()
    request.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
    return request


@transaction.atomic
def reject(request: ReplenishmentRequest, *, approved_by, reason=None) -> ReplenishmentRequest:
    """``REQUESTED → REJECTED``."""
    if request.status != Status.REQUESTED:
        raise ValueError("seule une demande REQUESTED peut être rejetée")
    request.status = Status.REJECTED
    request.approved_by = approved_by
    request.approved_at = timezone.now()
    if reason:
        request.note = (request.note + "\n" if request.note else "") + f"Rejet : {reason}"
    request.save(update_fields=["status", "approved_by", "approved_at", "note", "updated_at"])
    return request


@transaction.atomic
def fulfill(request: ReplenishmentRequest, *, insert_by, on_date=None):
    """``APPROVED → FULFILLED`` : crée le **transfert** ``PREPARATION`` des quantités approuvées.

    Le stock bouge ensuite avec le transfert (envoi → sortie source, réception → entrée
    destination, RG-S10). Si ce transfert est annulé, la demande redevient ``APPROVED``.
    Renvoie le transfert créé.
    """
    from . import transfers

    if request.status != Status.APPROVED:
        raise ValueError("seule une demande APPROVED peut être exécutée")
    lines = [{"product": line.product, "quantity_sent": line.quantity_approved}
             for line in request.lines.select_related("product")
             if (line.quantity_approved or 0.0) > _EPS]
    if not lines:
        raise ValueError("aucune quantité approuvée à transférer")
    transfer = transfers.create_transfer(
        source_storage=request.supplier_storage, destination_storage=request.requester_storage,
        insert_by=insert_by, lines=lines, transfer_date=on_date,
        note=f"Réappro {request.reference}", replenishment_request=request,
    )
    request.status = Status.FULFILLED
    request.save(update_fields=["status", "updated_at"])
    return transfer


@transaction.atomic
def cancel(request: ReplenishmentRequest, *, cancelled_by=None) -> ReplenishmentRequest:
    """Annule une demande non encore satisfaite."""
    if request.status in (Status.FULFILLED, Status.CANCELLED):
        raise ValueError("demande déjà satisfaite ou annulée")
    request.status = Status.CANCELLED
    request.save(update_fields=["status", "updated_at"])
    return request


def _available(storage, product) -> float:
    stock = Stock.objects.filter(storage=storage, product=product).first()
    return stock.quantity if stock else 0.0
