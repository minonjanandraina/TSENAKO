"""Service de vente (§6, §12.6 des notes).

Circuit : ``init`` (vendeur) → ``paid`` (caisse) → ``booked`` (dépôt), annulation possible.
Montants via ``core.money`` (RG-M3/M4), numérotation via ``core.sequences`` (RG-X10),
sortie de stock au CMUP via ``inventory.services`` à la livraison (RG-V5, S9).

Caisse (sprint 4) : si une ``cash_session`` est fournie à ``pay``, la vente y est
rattachée (RG-V4) et le ``paid_amount`` est encaissé (``CashOperation`` IN, RG-V13) ;
l'annulation d'une vente payée rembourse (``CashOperation`` OUT, RG-V8). Sans session
fournie, le circuit reste utilisable seul (le rattachement caisse devient obligatoire
quand le mobile pilote la session).
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from catalog import pricing
from company.models import CompanySetting
from core import money
from core.sequences import next_reference
from inventory import services as inventory
from inventory.models import SourceType

from .models import PaymentType, Sale, SaleLine, SaleStatus, SaleType

DEFAULT_DISCOUNT_MAX_PERCENT = 10.0


def resolve_unit_price(product, sale_type: str, on_date: dt.date) -> int:
    """Prix figé depuis le ``ProductParameters`` actif couvrant la date (RG-V2, P6, P7)."""
    pp = pricing.current_price(product, on_date)
    if pp is None:
        raise ValueError(f"aucun prix actif pour le produit {product.pk} à la date {on_date}")
    if sale_type == SaleType.WHOLESALE:
        if pp.wholesale_price is None:
            raise ValueError(f"produit {product.pk} sans prix de gros (RG-P7)")
        return pp.wholesale_price
    if pp.retail_sales_amount is None:
        raise ValueError(f"produit {product.pk} sans prix de détail (RG-P7)")
    return pp.retail_sales_amount


def _company_of(store, lines_products):
    return store.company or (lines_products[0].company if lines_products else None)


def _setting_float(company, key: str, default: float) -> float:
    if company is None:
        return default
    row = CompanySetting.objects.filter(company=company, setting_key=key).first()
    if row and row.setting_value not in (None, ""):
        try:
            return float(row.setting_value)
        except ValueError:
            return default
    return default


def outstanding_balance(customer) -> int:
    """Encours = Σ (total − payé) des ventes à crédit/mixtes non annulées − remboursements − avoirs.

    RG-V10 : les avoirs (``SaleReturn`` ``CREDIT_NOTE`` validés) réduisent l'encours.
    """
    from cashdesk.models import CreditRepayment  # import local : évite le cycle sales↔cashdesk

    from .models import RefundMode, SaleReturn

    total = 0
    for sale in Sale.objects.filter(customer=customer).exclude(status=SaleStatus.CANCELLED):
        if sale.payment_type in (PaymentType.CREDIT, PaymentType.MIXED):
            total += sale.total_amount - sale.paid_amount
    repaid = (
        CreditRepayment.objects.filter(customer=customer)
        .aggregate(s=Sum("amount"))["s"]
        or 0
    )
    credit_notes = (
        SaleReturn.objects.filter(
            sale__customer=customer, status=SaleReturn.Status.VALIDATED,
            refund_mode=RefundMode.CREDIT_NOTE,
        ).aggregate(s=Sum("total_amount"))["s"]
        or 0
    )
    return total - repaid - credit_notes


@transaction.atomic
def create_sale(
    *, store, insert_by, lines, sale_type=SaleType.RETAIL, customer=None,
    discount_amount: int = 0, sale_date=None, note=None, discount_override: bool = False,
) -> Sale:
    """Crée une vente ``init`` : prix figés, montants calculés, aucune écriture de stock.

    ``lines`` = liste de dicts ``{"product", "quantity", "discount_amount"?}``.
    """
    if not lines:
        raise ValueError("une vente a au moins une ligne")
    sale_date = sale_date or dt.date.today()
    products = [row["product"] for row in lines]
    company = _company_of(store, products)

    # RG-V6 : vente en gros → client obligatoire.
    if sale_type == SaleType.WHOLESALE and customer is None:
        raise ValueError("vente en gros : client obligatoire (RG-V6)")

    sale = Sale.objects.create(
        store=store, customer=customer, sale_date=sale_date, type=sale_type,
        discount_amount=discount_amount, insert_by=insert_by, note=note,
        status=SaleStatus.INIT,
    )
    _write_lines(sale, lines, company=company, discount_override=discount_override)
    return sale


def _write_lines(sale: Sale, lines, *, company, discount_override: bool) -> None:
    """Crée les lignes (prix figés, RG-V2), contrôle la remise (RG-V7) et pose le total (RG-M3/M4)."""
    line_amounts, line_gross, line_discounts = [], [], []
    for row in lines:
        product = row["product"]
        quantity = row["quantity"]
        line_disc = int(row.get("discount_amount", 0))
        unit_price = resolve_unit_price(product, sale.type, sale.sale_date)
        gross = money.amount_from_price(quantity, unit_price)
        amount = money.sale_line_amount(quantity, unit_price, line_disc)
        SaleLine.objects.create(
            sale=sale, product=product, quantity=quantity, unit_price=unit_price,
            line_amount=amount, discount_amount=line_disc,
        )
        line_amounts.append(amount)
        line_gross.append(gross)
        line_discounts.append(line_disc)

    # RG-V7 : contrôle du pourcentage de remise global.
    percent = money.discount_percent(line_gross, line_discounts, sale.discount_amount)
    max_percent = _setting_float(company, "DISCOUNT_MAX_PERCENT", DEFAULT_DISCOUNT_MAX_PERCENT)
    if percent > max_percent and not discount_override:
        raise ValueError(
            f"remise {percent:.1f}% > {max_percent:.1f}% : validation gérant requise (RG-V7)"
        )

    sale.total_amount = money.sale_total_amount(line_amounts, sale.discount_amount)
    sale.save(update_fields=["total_amount", "updated_at"])


@transaction.atomic
def update_sale(
    sale: Sale, *, lines, sale_type=None, customer=None, discount_amount: int = 0,
    note=None, discount_override: bool = False,
) -> Sale:
    """Modifie une vente ``init`` (lignes, remises, type, client) — §13.6 ``PUT /sales/{id}``.

    Rien n'est encore validé (pas de référence, ni stock ni caisse touchés) : les lignes sont
    remplacées en bloc et les montants recalculés par les mêmes règles qu'à la création
    (RG-V1, V2, V6, V7, M3, M4).
    """
    if sale.status != SaleStatus.INIT:
        raise ValueError(f"vente non modifiable depuis le statut {sale.status} (init seulement)")
    if not lines:
        raise ValueError("une vente a au moins une ligne")
    sale_type = sale_type or sale.type
    if sale_type == SaleType.WHOLESALE and customer is None:
        raise ValueError("vente en gros : client obligatoire (RG-V6)")

    sale.type = sale_type
    sale.customer = customer
    sale.discount_amount = discount_amount
    sale.note = note
    sale.save(update_fields=["type", "customer", "discount_amount", "note", "updated_at"])
    sale.lines.all().delete()
    company = _company_of(sale.store, [row["product"] for row in lines])
    _write_lines(sale, lines, company=company, discount_override=discount_override)
    return sale


@transaction.atomic
def pay(
    sale: Sale, *, payment_type: str, approved_by, paid_amount=None, device_id=None,
    cash_session=None, payment_mode=None,
) -> Sale:
    """Encaisse : applique RG-V13, contrôle le crédit (RG-V6), attribue la référence (RG-X10).

    Si ``cash_session`` est fournie, la vente y est rattachée (RG-V4) et le ``paid_amount``
    est encaissé en caisse (``CashOperation`` IN, ``sourceType='SALE'``, RG-V13).
    """
    if sale.status != SaleStatus.INIT:
        raise ValueError(f"vente non payable depuis le statut {sale.status}")
    total = sale.total_amount

    if payment_type == PaymentType.CASH:
        paid_amount = total if paid_amount is None else paid_amount
        if paid_amount != total:
            raise ValueError("CASH : paidAmount doit égaler totalAmount (RG-V13)")
    elif payment_type == PaymentType.CREDIT:
        paid_amount = 0 if paid_amount is None else paid_amount
        if paid_amount != 0:
            raise ValueError("CREDIT : paidAmount = 0 (RG-V13)")
        if sale.customer is None:
            raise ValueError("CREDIT : client obligatoire (RG-V6)")
    elif payment_type == PaymentType.MIXED:
        if paid_amount is None or not (0 < paid_amount < total):
            raise ValueError("MIXED : 0 < paidAmount < totalAmount (RG-V13)")
        if sale.customer is None:
            raise ValueError("MIXED : client obligatoire (RG-V6)")
    else:
        raise ValueError(f"paymentType inconnu : {payment_type}")

    # RG-V6 : plafond de crédit.
    credit_part = total - paid_amount
    if credit_part > 0 and sale.customer and sale.customer.credit_limit is not None:
        if outstanding_balance(sale.customer) + credit_part > sale.customer.credit_limit:
            raise ValueError("plafond de crédit dépassé (RG-V6)")

    device_id = device_id or f"store-{sale.store_id}"
    reference, _ = next_reference("SALE", device_id)

    sale.payment_type = payment_type
    sale.paid_amount = paid_amount
    sale.approved_by = approved_by
    sale.reference = reference
    sale.status = SaleStatus.PAID
    sale.cash_session = cash_session
    sale.save(update_fields=[
        "payment_type", "paid_amount", "approved_by", "reference", "status",
        "cash_session", "updated_at",
    ])

    # Encaissement caisse = paidAmount (RG-V13). Nul pour une vente à crédit pur.
    if cash_session is not None and paid_amount > 0:
        from cashdesk import services as cashdesk  # import local : évite le cycle sales↔cashdesk
        from cashdesk.models import CashMode, CashSourceType

        cashdesk.cash_in(
            session=cash_session, amount=paid_amount,
            mode=payment_mode or CashMode.CASH, source_type=CashSourceType.SALE,
            source_id=sale.pk, insert_by=approved_by, reference=reference,
        )
    return sale


@transaction.atomic
def deliver(sale: Sale, *, finalised_by) -> Sale:
    """Livre : sortie de stock au CMUP (fige ``SaleLine.unit_cost``) → ``booked`` (RG-V5, S9)."""
    if sale.status != SaleStatus.PAID:
        raise ValueError(f"vente non livrable depuis le statut {sale.status}")
    storage = sale.store.default_storage
    for line in sale.lines.all():
        mv = inventory.record_exit(
            storage=storage, product=line.product, quantity=line.quantity,
            source_type=SourceType.SALE, source_id=sale.pk, insert_by=finalised_by,
        )
        line.unit_cost = mv.unit_cost  # CMUP figé (marge = line_amount − coût)
        line.save(update_fields=["unit_cost"])
    sale.status = SaleStatus.BOOKED
    sale.finalised_by = finalised_by
    sale.save(update_fields=["status", "finalised_by", "updated_at"])

    # Écriture comptable (inventaire permanent) : différée si aucune période (RG-K2/K6).
    from gl import services as gl
    gl.post_sale(sale, insert_by=finalised_by)
    return sale


@transaction.atomic
def cancel(sale: Sale, *, cancelled_by, reason: str, refund_session=None) -> Sale:
    """Annule : stock remis si déjà livré, caisse remboursée si déjà encaissée (RG-V8, X2).

    ``refund_session`` (session OUVERTE) sert au remboursement ``CashOperation`` OUT ;
    à défaut, on réutilise la session d'encaissement si elle est encore ouverte.
    """
    if sale.status == SaleStatus.CANCELLED:
        raise ValueError("vente déjà annulée")
    if not reason:
        raise ValueError("motif d'annulation obligatoire")
    was_paid = sale.status in (SaleStatus.PAID, SaleStatus.BOOKED)
    was_booked = sale.status == SaleStatus.BOOKED
    if sale.status == SaleStatus.BOOKED:
        storage = sale.store.default_storage
        for line in sale.lines.all():
            inventory.record_entry(
                storage=storage, product=line.product, quantity=line.quantity,
                unit_cost=line.unit_cost if line.unit_cost is not None else 0.0,
                source_type=SourceType.SALE_RETURN, source_id=sale.pk, insert_by=cancelled_by,
            )
    sale.status = SaleStatus.CANCELLED
    sale.cancelled_by = cancelled_by
    sale.cancelled_at = timezone.now()
    sale.cancel_reason = reason
    sale.save(update_fields=[
        "status", "cancelled_by", "cancelled_at", "cancel_reason", "updated_at"
    ])

    # Remboursement caisse si la vente avait encaissé des espèces (RG-V8, V13).
    refund = sale.paid_amount or 0
    session = refund_session or sale.cash_session
    if was_paid and refund > 0 and session is not None:
        from cashdesk import services as cashdesk  # import local : évite le cycle
        from cashdesk.models import CashMode, CashSourceType

        cashdesk.cash_out(
            session=session, amount=refund, mode=CashMode.CASH,
            source_type=CashSourceType.SALE_REFUND, source_id=sale.pk, insert_by=cancelled_by,
            note=f"Remboursement vente {sale.reference or sale.uuid} : {reason}",
        )

    # Extourne de l'écriture de vente si elle avait été comptabilisée (RG-K3/V8).
    if was_booked:
        from gl import services as gl
        gl.reverse_sale(sale, insert_by=cancelled_by)
    return sale
