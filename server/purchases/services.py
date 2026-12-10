"""Service d'achat (§6bis, §12.5 des notes).

Cycle de statuts RG-A1 (une date par étape), pas de livraison partielle (RG-A2).
Le stock n'entre qu'à ``RECEIVED`` via ``inventory.services`` (RG-A3/A4, CMUP RG-S9).
Le paiement fournisseur sort du coffre via ``cashdesk.services`` (RG-A6).
Montants de ligne via ``core.money`` (RG-M7). Référence sans trou (RG-X10).
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from cashdesk import services as cashdesk
from cashdesk.models import CoffreMode, CoffreSourceType
from core import money
from core.sequences import next_reference
from inventory import services as inventory
from inventory.models import MovementType, SourceType

from .models import (
    PaymentMode,
    Purchase,
    PurchaseLine,
    PurchaseReturn,
    PurchaseReturnLine,
    PurchaseStatus,
    Supplier,
    SupplierPayment,
)

# Transitions linéaires simples (une date posée par étape) — RG-A1.
_FLOW = {
    PurchaseStatus.DRAFT: PurchaseStatus.ORDERED,
    PurchaseStatus.ORDERED: PurchaseStatus.PURCHASED,
    PurchaseStatus.PURCHASED: PurchaseStatus.LABELED,
    PurchaseStatus.LABELED: PurchaseStatus.DELIVERED,
    PurchaseStatus.DELIVERED: PurchaseStatus.RECEIVED,
}
_DATE_FIELD = {
    PurchaseStatus.ORDERED: "order_date",
    PurchaseStatus.PURCHASED: "purchased_date",
    PurchaseStatus.LABELED: "labeled_date",
    PurchaseStatus.DELIVERED: "delivered_date",
    PurchaseStatus.RECEIVED: "received_date",
}

_COFFRE_MODE = {
    PaymentMode.CASH: CoffreMode.CASH,
    PaymentMode.MOBILE_MONEY: CoffreMode.MOBILE_MONEY,
    PaymentMode.BANK: CoffreMode.BANK,
}


@transaction.atomic
def create_purchase(
    *, supplier: Supplier, storage, insert_by, lines, note=None, order_date=None,
) -> Purchase:
    """Crée un achat ``DRAFT`` : prix figés, montants calculés (RG-M7), aucun stock.

    ``lines`` = liste de dicts ``{"product", "quantity_ordered", "unit_price"?, "line_amount"?}``.
    Fournir ``unit_price`` (prix saisi) **ou** ``line_amount`` (montant saisi) — RG-M7.
    """
    if not lines:
        raise ValueError("un achat a au moins une ligne")
    purchase = Purchase.objects.create(
        supplier=supplier, storage=storage, insert_by=insert_by, note=note,
        status=PurchaseStatus.DRAFT,
    )
    total = 0
    for row in lines:
        qty = row["quantity_ordered"]
        if "unit_price" in row and row["unit_price"] is not None:
            unit_price = float(row["unit_price"])
            line_amount = money.purchase_line_amount(qty, unit_price)
        elif "line_amount" in row and row["line_amount"] is not None:
            line_amount = int(row["line_amount"])
            unit_price = money.unit_price_from_amount(line_amount, qty)
        else:
            raise ValueError("ligne d'achat : fournir unit_price ou line_amount (RG-M7)")
        PurchaseLine.objects.create(
            purchase=purchase, product=row["product"], quantity_ordered=qty,
            unit_price=unit_price, line_amount=line_amount,
        )
        total += line_amount
    purchase.total_amount = total
    purchase.save(update_fields=["total_amount", "updated_at"])
    return purchase


@transaction.atomic
def advance(purchase: Purchase, *, device_id=None, on_date=None) -> Purchase:
    """Passe l'achat à l'étape suivante du cycle (RG-A1), en posant la date d'étape.

    La référence sans trou est attribuée au passage ``DRAFT → ORDERED`` (RG-X10).
    L'entrée en stock se fait au passage ``DELIVERED → RECEIVED`` (``receive``).
    """
    nxt = _FLOW.get(purchase.status)
    if nxt is None:
        raise ValueError(f"achat non avançable depuis le statut {purchase.status}")
    if nxt == PurchaseStatus.RECEIVED:
        raise ValueError("réception : utiliser receive() (entrée en stock)")

    if purchase.status == PurchaseStatus.DRAFT:
        device_id = device_id or f"storage-{purchase.storage_id}"
        reference, _ = next_reference("PURCHASE", device_id)
        purchase.reference = reference

    purchase.status = nxt
    setattr(purchase, _DATE_FIELD[nxt], on_date or dt.date.today())
    purchase.save(update_fields=["reference", "status", _DATE_FIELD[nxt], "updated_at"])
    return purchase


@transaction.atomic
def receive(purchase: Purchase, *, received_by, received_quantities=None, on_date=None) -> Purchase:
    """Réceptionne (``DELIVERED → RECEIVED``) : une entrée en stock par ligne (RG-A3/A4).

    ``received_quantities`` = dict ``{purchase_line_id: quantity_received}`` ; par défaut
    la quantité commandée. Chaque ligne crée un ``StockMovement`` IN au CMUP (RG-S9).
    """
    if purchase.status != PurchaseStatus.DELIVERED:
        raise ValueError(f"réception impossible depuis le statut {purchase.status} (RG-A1/A2)")
    received_quantities = received_quantities or {}
    for line in purchase.lines.all():
        qty = received_quantities.get(line.pk, line.quantity_ordered)
        line.quantity_received = qty
        line.save(update_fields=["quantity_received"])
        if qty and qty > 0:
            inventory.record_entry(
                storage=purchase.storage, product=line.product, quantity=qty,
                unit_cost=line.unit_price, source_type=SourceType.PURCHASE,
                movement_type=MovementType.IN, source_id=purchase.pk, insert_by=received_by,
                reference=purchase.reference, movement_date=on_date,
            )
    purchase.status = PurchaseStatus.RECEIVED
    purchase.received_by = received_by
    purchase.received_date = on_date or dt.date.today()
    purchase.save(update_fields=["status", "received_by", "received_date", "updated_at"])

    # Écriture comptable : entrée en stock (37) contre dette fournisseur (401). RG-K2/K6.
    from gl import services as gl
    gl.post_purchase_reception(purchase, insert_by=received_by)
    return purchase


@transaction.atomic
def cancel(purchase: Purchase, *, cancelled_by, reason: str) -> Purchase:
    """Annule un achat tant que rien n'est reçu (RG-A5). Jamais de suppression (RG-X2)."""
    if purchase.status == PurchaseStatus.RECEIVED:
        raise ValueError("achat déjà réceptionné : annulation interdite (RG-A5)")
    if purchase.status == PurchaseStatus.CANCELLED:
        raise ValueError("achat déjà annulé")
    if not reason:
        raise ValueError("motif d'annulation obligatoire")
    purchase.status = PurchaseStatus.CANCELLED
    purchase.cancelled_by = cancelled_by
    purchase.cancelled_at = timezone.now()
    purchase.cancel_reason = reason
    purchase.save(update_fields=["status", "cancelled_by", "cancelled_at", "cancel_reason", "updated_at"])
    return purchase


def _sum(qs, field) -> int:
    return qs.aggregate(s=Sum(field))["s"] or 0


def supplier_debt(purchase: Purchase) -> int:
    """Dette d'un achat = ``totalAmount − Σ paiements − Σ retours validés`` (RG-A6/A7)."""
    paid = _sum(SupplierPayment.objects.filter(purchase=purchase), "amount")
    returned = _sum(
        PurchaseReturn.objects.filter(purchase=purchase, status=PurchaseReturn.Status.VALIDATED),
        "total_amount",
    )
    return purchase.total_amount - paid - returned


@transaction.atomic
def pay_supplier(
    purchase: Purchase, *, amount: int, coffre, insert_by,
    mode=PaymentMode.CASH, payment_date=None, reference=None, note=None,
) -> SupplierPayment:
    """Paie le fournisseur : ``SupplierPayment`` ≤ reste à payer + ``CoffreOperation`` OUT (RG-A6).

    Le solde du coffre (par mode) ne peut pas devenir négatif (garde RG-C5 dans ``coffre_out``).
    Un acompte = un paiement avant ``RECEIVED``, autorisé (RG-A6).
    """
    if amount <= 0:
        raise ValueError("montant de paiement strictement positif attendu")
    if purchase.status == PurchaseStatus.CANCELLED:
        raise ValueError("achat annulé : aucun paiement")
    remaining = supplier_debt(purchase)
    if amount > remaining:
        raise ValueError(f"paiement {amount} > reste à payer {remaining} (RG-A6)")

    payment = SupplierPayment.objects.create(
        purchase=purchase, amount=amount, mode=mode,
        payment_date=payment_date or dt.date.today(), reference=reference, note=note,
        insert_by=insert_by,
    )
    cashdesk.coffre_out(
        coffre=coffre, amount=amount, mode=_COFFRE_MODE[mode],
        source_type=CoffreSourceType.SUPPLIER_PAYMENT, source_id=payment.pk,
        insert_by=insert_by, reference=reference,
    )
    # Écriture comptable : dette fournisseur (401) contre trésorerie (532 / 512). RG-K2/K6.
    from gl import services as gl
    gl.post_supplier_payment(payment, insert_by=insert_by)
    return payment


@transaction.atomic
def create_purchase_return(*, purchase: Purchase, insert_by, lines, reason=None, return_date=None) -> PurchaseReturn:
    """Crée un retour fournisseur ``DRAFT`` (aucun stock touché avant validation)."""
    if not lines:
        raise ValueError("un retour a au moins une ligne")
    ret = PurchaseReturn.objects.create(
        purchase=purchase, storage=purchase.storage, insert_by=insert_by,
        return_date=return_date or dt.date.today(), reason=reason,
        status=PurchaseReturn.Status.DRAFT,
    )
    total = 0
    for row in lines:
        qty = row["quantity"]
        unit_price = float(row.get("unit_price", 0.0))
        line_amount = money.purchase_line_amount(qty, unit_price)
        PurchaseReturnLine.objects.create(
            purchase_return=ret, product=row["product"], quantity=qty,
            unit_price=unit_price, line_amount=line_amount,
        )
        total += line_amount
    ret.total_amount = total
    ret.save(update_fields=["total_amount", "updated_at"])
    return ret


@transaction.atomic
def validate_return(ret: PurchaseReturn, *, validated_by, device_id=None) -> PurchaseReturn:
    """Valide le retour : sortie de stock ``PURCHASE_RETURN`` au CMUP ; la dette baisse (RG-A7)."""
    if ret.status != PurchaseReturn.Status.DRAFT:
        raise ValueError("seul un retour DRAFT peut être validé")
    for line in ret.lines.all():
        inventory.record_exit(
            storage=ret.storage, product=line.product, quantity=line.quantity,
            source_type=SourceType.PURCHASE_RETURN, movement_type=MovementType.OUT,
            source_id=ret.pk, insert_by=validated_by,
        )
    device_id = device_id or f"storage-{ret.storage_id}"
    ret.reference, _ = next_reference("PURCHASE_RETURN", device_id)
    ret.status = PurchaseReturn.Status.VALIDATED
    ret.save(update_fields=["reference", "status", "updated_at"])
    return ret
