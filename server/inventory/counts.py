"""Inventaire physique (§5bis, RG-S6) — ``StockCount``.

Cycle ``DRAFT → VALIDATED`` (ou ``CANCELLED``). Un seul inventaire ``DRAFT`` par dépôt.
La quantité théorique est **relue à la validation** (les ventes faites pendant le comptage
comptent) ; chaque écart génère un ``StockMovement`` ``ADJUST_IN`` / ``ADJUST_OUT``
(``sourceType='COUNT'``) via ``inventory.services``, dans la même transaction.
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction
from django.utils import timezone

from core.sequences import next_reference

from . import services
from .models import (
    MovementType,
    SourceType,
    Stock,
    StockCount,
    StockCountLine,
)

_EPS = 1e-9


@transaction.atomic
def start_count(*, storage, insert_by, lines, count_date=None, note=None) -> StockCount:
    """Démarre un inventaire ``DRAFT``. Un seul en cours par dépôt (RG-S6).

    ``lines`` = liste de dicts ``{"product", "counted_qty"}``. Les produits non listés
    ne sont pas touchés à la validation.
    """
    if not lines:
        raise ValueError("un inventaire a au moins une ligne")
    if StockCount.objects.filter(storage=storage, status=StockCount.Status.DRAFT).exists():
        raise ValueError("un inventaire DRAFT existe déjà pour ce dépôt (RG-S6)")

    count = StockCount.objects.create(
        storage=storage, insert_by=insert_by, count_date=count_date or dt.date.today(),
        note=note, status=StockCount.Status.DRAFT,
    )
    for row in lines:
        StockCountLine.objects.create(
            stock_count=count, product=row["product"], counted_qty=row["counted_qty"],
        )
    return count


@transaction.atomic
def set_lines(count: StockCount, *, lines) -> StockCount:
    """Saisit / corrige les quantités comptées (``DRAFT`` seulement) — upsert par produit (RG-S6)."""
    if count.status != StockCount.Status.DRAFT:
        raise ValueError("seul un inventaire DRAFT est modifiable (RG-S6)")
    for row in lines:
        StockCountLine.objects.update_or_create(
            stock_count=count, product=row["product"],
            defaults={"counted_qty": row["counted_qty"]},
        )
    count.save(update_fields=["updated_at"])  # l'en-tête bouge (sync document)
    return count


@transaction.atomic
def validate_count(count: StockCount, *, validated_by, device_id=None, on_date=None) -> StockCount:
    """Valide : relit le stock théorique et génère un ajustement par ligne en écart (RG-S6)."""
    if count.status != StockCount.Status.DRAFT:
        raise ValueError("seul un inventaire DRAFT peut être validé (RG-S6)")

    for line in count.lines.select_related("product"):
        stock = Stock.objects.filter(storage=count.storage, product=line.product).first()
        theoretical = stock.quantity if stock else 0.0
        difference = line.counted_qty - theoretical  # counted − theoretical
        line.theoretical_qty = theoretical
        line.difference = difference
        line.save(update_fields=["theoretical_qty", "difference"])

        note = f"Inventaire {count.reference or count.uuid}"
        if difference > _EPS:      # surplus → ADJUST_IN
            services.record_entry(
                storage=count.storage, product=line.product, quantity=difference,
                unit_cost=stock.avg_cost if stock else 0.0, source_type=SourceType.COUNT,
                movement_type=MovementType.ADJUST_IN, source_id=count.pk,
                insert_by=validated_by, movement_date=on_date, note=note,
            )
        elif difference < -_EPS:   # manque → ADJUST_OUT
            services.record_exit(
                storage=count.storage, product=line.product, quantity=-difference,
                source_type=SourceType.COUNT, movement_type=MovementType.ADJUST_OUT,
                source_id=count.pk, insert_by=validated_by, movement_date=on_date, note=note,
            )

    device_id = device_id or f"storage-{count.storage_id}"
    count.reference, _ = next_reference("STOCK_COUNT", device_id)
    count.status = StockCount.Status.VALIDATED
    count.validated_by = validated_by
    count.validated_at = timezone.now()
    count.save(update_fields=["reference", "status", "validated_by", "validated_at", "updated_at"])
    return count


@transaction.atomic
def cancel_count(count: StockCount, *, cancelled_by=None) -> StockCount:
    """Annule un inventaire ``DRAFT`` (aucun mouvement n'a été généré)."""
    if count.status != StockCount.Status.DRAFT:
        raise ValueError("seul un inventaire DRAFT peut être annulé")
    count.status = StockCount.Status.CANCELLED
    count.save(update_fields=["status", "updated_at"])
    return count
