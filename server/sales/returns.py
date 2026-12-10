"""Retours client / avoirs (§6, RG-V9/M8). Service = seule porte d'écriture sur ``SaleReturn``.

Cycle ``DRAFT → VALIDATED`` (ou ``CANCELLED``). Un retour ne porte que sur une vente
**livrée** (``booked``). À la validation : remise en stock au **coût figé** de la vente
(``SALE_RETURN`` IN, RG-S9/§251), remboursement espèces/mobile (``CashOperation`` OUT) ou
avoir (``CREDIT_NOTE``, réduit l'encours), et écriture comptable inverse (RG-K2).
Montants : prix de la vente d'origine, au prorata de la remise (RG-M8).
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction
from django.db.models import Sum

from core import money
from core.sequences import next_reference
from inventory import services as inventory
from inventory.models import MovementType, SourceType

from .models import RefundMode, Sale, SaleLine, SaleReturn, SaleReturnLine, SaleStatus


def _already_returned(sale_line: SaleLine) -> float:
    """Quantité déjà retournée (retours validés) pour cette ligne de vente (RG-V9)."""
    return (
        SaleReturnLine.objects.filter(
            sale_line=sale_line, sale_return__status=SaleReturn.Status.VALIDATED
        ).aggregate(s=Sum("quantity"))["s"]
        or 0.0
    )


@transaction.atomic
def create_return(
    *, sale: Sale, insert_by, lines, reason: str, refund_mode=RefundMode.CASH,
    cash_session=None, return_date=None,
) -> SaleReturn:
    """Crée un retour ``DRAFT`` sur une vente livrée. ``lines`` = ``[{"sale_line", "quantity"}]``.

    RG-V9 : quantité ≤ vendu − déjà retourné ; motif obligatoire. RG-M8 : montants au prorata.
    """
    if sale.status != SaleStatus.BOOKED:
        raise ValueError("retour possible seulement sur une vente livrée (RG-V9)")
    if not lines:
        raise ValueError("un retour a au moins une ligne")
    if not reason:
        raise ValueError("motif de retour obligatoire (RG-V9)")

    ret = SaleReturn.objects.create(
        sale=sale, storage=sale.store.default_storage, insert_by=insert_by,
        return_date=return_date or dt.date.today(), reason=reason, refund_mode=refund_mode,
        cash_session=cash_session if refund_mode != RefundMode.CREDIT_NOTE else None,
        status=SaleReturn.Status.DRAFT,
    )

    returned_sum = 0
    for row in lines:
        sale_line = row["sale_line"]
        qty = row["quantity"]
        if sale_line.sale_id != sale.pk:
            raise ValueError("ligne de retour rattachée à une autre vente")
        available = sale_line.quantity - _already_returned(sale_line)
        if qty <= 0 or qty - available > 1e-9:
            raise ValueError(
                f"quantité {qty} > restant retournable {available} (RG-V9)"
            )
        line_amount = money.sale_return_line_amount(qty, sale_line.line_amount, sale_line.quantity)
        SaleReturnLine.objects.create(
            sale_return=ret, sale_line=sale_line, product=sale_line.product,
            quantity=qty, unit_price=sale_line.unit_price, line_amount=line_amount,
        )
        returned_sum += line_amount

    # RG-M8 : retrancher la part de la remise globale, au prorata des lignes retournées.
    sale_lines_total = sale.lines.aggregate(s=Sum("line_amount"))["s"] or 0
    discount_part = 0
    if sale.discount_amount and sale_lines_total:
        discount_part = money._div_half_up(sale.discount_amount * returned_sum, sale_lines_total)
    ret.total_amount = returned_sum - discount_part
    ret.save(update_fields=["total_amount", "updated_at"])
    return ret


@transaction.atomic
def validate_return(ret: SaleReturn, *, approved_by, device_id=None, on_date=None) -> SaleReturn:
    """Valide : remise en stock au coût figé, remboursement ou avoir, écriture inverse (RG-V9)."""
    if ret.status != SaleReturn.Status.DRAFT:
        raise ValueError("seul un retour DRAFT peut être validé")

    # Remise en stock au coût figé de la vente (RG-S9, §251).
    for line in ret.lines.select_related("sale_line"):
        inventory.record_entry(
            storage=ret.storage, product=line.product, quantity=line.quantity,
            unit_cost=line.sale_line.unit_cost if line.sale_line.unit_cost is not None else 0.0,
            source_type=SourceType.SALE_RETURN, movement_type=MovementType.IN,
            source_id=ret.pk, insert_by=approved_by, movement_date=on_date,
        )

    device_id = device_id or f"store-{ret.sale.store_id}"
    ret.reference, _ = next_reference("SALE_RETURN", device_id)
    ret.status = SaleReturn.Status.VALIDATED
    ret.approved_by = approved_by
    ret.save(update_fields=["reference", "status", "approved_by", "updated_at"])

    # Remboursement espèces / mobile money depuis une caisse ouverte (RG-V9, V13).
    if ret.refund_mode != RefundMode.CREDIT_NOTE and ret.total_amount > 0 and ret.cash_session is not None:
        from cashdesk import services as cashdesk
        from cashdesk.models import CashMode, CashSourceType

        mode = CashMode.MOBILE_MONEY if ret.refund_mode == RefundMode.MOBILE_MONEY else CashMode.CASH
        cashdesk.cash_out(
            session=ret.cash_session, amount=ret.total_amount, mode=mode,
            source_type=CashSourceType.SALE_REFUND, source_id=ret.pk, insert_by=approved_by,
            reference=ret.reference,
        )
    # CREDIT_NOTE : aucun décaissement ; l'encours baisse (voir outstanding_balance).

    # Écriture comptable inverse (RG-K2) : 707 ↔ 531/411, + reprise du coût en stock.
    from gl import services as gl
    gl.post_sale_return(ret, insert_by=approved_by)
    return ret
