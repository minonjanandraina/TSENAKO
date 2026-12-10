"""Service de mouvement de stock — **seule porte d'écriture sur ``Stock``** (RG-S1).

Règles appliquées, chacune dans une transaction (RG-X7) :
- RG-S2 : pas de pré-création ; la ligne ``Stock`` naît au premier mouvement (upsert).
- RG-S3 : stock négatif interdit à la saisie (OUT / TRANSFER / ADJUST_OUT refusés).
- RG-S4 : transfert = 2 mouvements (OUT source + IN destination), source ≠ destination.
- RG-S9 : valorisation CMUP via ``core.cmup`` (entrée recalcule, sortie fige le coût).
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction

from core.cmup import StockPosition

from .models import MovementType, SourceType, Stock, StockMovement

_EPS = 1e-9  # tolérance flottante sur la quantité


class NegativeStockError(ValueError):
    """Levée quand un mouvement rendrait le stock négatif (RG-S3)."""


def _locked_stock(storage, product) -> Stock:
    """Ligne Stock(dépôt, produit) verrouillée, créée au premier mouvement (RG-S2)."""
    stock, _ = Stock.objects.select_for_update().get_or_create(
        storage=storage, product=product, defaults={"quantity": 0.0, "avg_cost": 0.0}
    )
    return stock


@transaction.atomic
def record_entry(
    *, storage, product, quantity: float, unit_cost: float, source_type: str,
    movement_type: str = MovementType.IN, source_id=None, insert_by=None,
    movement_date=None, reference=None, note=None, source_storage=None, destination_storage=None,
) -> StockMovement:
    """Entrée (IN / ADJUST_IN / OPENING) : recalcule le CMUP puis crée le mouvement."""
    if quantity <= 0:
        raise ValueError("quantité d'entrée strictement positive attendue")
    stock = _locked_stock(storage, product)
    pos = StockPosition(stock.quantity, stock.avg_cost).apply_in(quantity, unit_cost)
    stock.quantity, stock.avg_cost = pos.quantity, pos.avg_cost
    stock.save(update_fields=["quantity", "avg_cost"])
    return StockMovement.objects.create(
        product=product, storage=storage, type=movement_type, quantity=quantity,
        unit_cost=unit_cost, source_type=source_type, source_id=source_id,
        insert_by=insert_by, movement_date=movement_date or dt.date.today(),
        reference=reference, note=note,
        source_storage=source_storage, destination_storage=destination_storage,
    )


@transaction.atomic
def record_exit(
    *, storage, product, quantity: float, source_type: str,
    movement_type: str = MovementType.OUT, source_id=None, insert_by=None,
    movement_date=None, reference=None, note=None, source_storage=None, destination_storage=None,
) -> StockMovement:
    """Sortie (OUT / TRANSFER / ADJUST_OUT) : fige le CMUP du moment, refuse le négatif."""
    if quantity <= 0:
        raise ValueError("quantité de sortie strictement positive attendue")
    stock = _locked_stock(storage, product)
    if stock.quantity - quantity < -_EPS:
        raise NegativeStockError(
            f"stock insuffisant : {stock.quantity} − {quantity} < 0 "
            f"(dépôt {storage.pk}, produit {product.pk})"
        )
    new_pos, unit_cost = StockPosition(stock.quantity, stock.avg_cost).apply_out(quantity)
    stock.quantity = new_pos.quantity  # avg_cost inchangé à la sortie (RG-S9)
    stock.save(update_fields=["quantity"])
    # Alerte stock bas si le seuil est franchi (RG-S5).
    from notifications import services as _notify
    _notify.low_stock(stock)
    return StockMovement.objects.create(
        product=product, storage=storage, type=movement_type, quantity=quantity,
        unit_cost=unit_cost, source_type=source_type, source_id=source_id,
        insert_by=insert_by, movement_date=movement_date or dt.date.today(),
        reference=reference, note=note,
        source_storage=source_storage, destination_storage=destination_storage,
    )


def opening(*, storage, product, quantity, unit_cost, **kw) -> StockMovement:
    """Stock initial : entrée ``IN`` avec son coût, ``source_type='OPENING'`` (RG-S9)."""
    return record_entry(
        storage=storage, product=product, quantity=quantity, unit_cost=unit_cost,
        source_type=SourceType.OPENING, movement_type=MovementType.IN, **kw
    )


def adjust_in(*, storage, product, quantity, note, unit_cost=None, **kw) -> StockMovement:
    """Surplus trouvé (inventaire, erreur). ``unit_cost`` par défaut = CMUP courant
    (CMUP inchangé). Motif obligatoire (RG-S7)."""
    if not note:
        raise ValueError("motif obligatoire pour un ajustement (RG-S7)")
    if unit_cost is None:
        stock = Stock.objects.filter(storage=storage, product=product).first()
        unit_cost = stock.avg_cost if stock else 0.0
    return record_entry(
        storage=storage, product=product, quantity=quantity, unit_cost=unit_cost,
        source_type=SourceType.MANUAL, movement_type=MovementType.ADJUST_IN, note=note, **kw
    )


def adjust_out(*, storage, product, quantity, note, **kw) -> StockMovement:
    """Perte (casse, péremption, vol). Motif obligatoire (RG-S7)."""
    if not note:
        raise ValueError("motif obligatoire pour un ajustement (RG-S7)")
    return record_exit(
        storage=storage, product=product, quantity=quantity,
        source_type=SourceType.MANUAL, movement_type=MovementType.ADJUST_OUT, note=note, **kw
    )


@transaction.atomic
def transfer(
    *, source_storage, destination_storage, product, quantity,
    source_type: str = SourceType.TRANSFER, source_id=None, insert_by=None,
    movement_date=None, reference=None, note=None,
) -> tuple[StockMovement, StockMovement]:
    """Transfert inter-dépôts : 2 mouvements dans une transaction (RG-S4).

    La marchandise part au CMUP du dépôt source, qui devient son coût d'entrée
    au dépôt destination. Renvoie ``(mouvement_OUT, mouvement_IN)``.
    """
    if source_storage.pk == destination_storage.pk:
        raise ValueError("dépôt source et destination identiques (RG-S4)")
    common = dict(
        product=product, quantity=quantity, source_type=source_type, source_id=source_id,
        insert_by=insert_by, movement_date=movement_date, reference=reference, note=note,
        source_storage=source_storage, destination_storage=destination_storage,
    )
    out_mv = record_exit(storage=source_storage, movement_type=MovementType.TRANSFER, **common)
    in_mv = record_entry(
        storage=destination_storage, unit_cost=out_mv.unit_cost,
        movement_type=MovementType.TRANSFER, **common
    )
    return out_mv, in_mv
