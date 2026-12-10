"""Achats : cycle de statuts, réception (CMUP), dette, paiement fournisseur, retour."""
import pytest

from cashdesk import services as cashdesk
from cashdesk.models import CoffreMode, CoffreOperation, CoffreSourceType
from inventory.models import MovementType, SourceType, Stock, StockMovement
from purchases import services
from purchases.models import PaymentMode, PurchaseReturn, PurchaseStatus


def _ordered_to_delivered(purchase):
    """Fait avancer un achat DRAFT jusqu'à DELIVERED (prêt à réceptionner)."""
    for _ in range(4):  # DRAFT→ORDERED→PURCHASED→LABELED→DELIVERED
        services.advance(purchase)
    return purchase


def test_create_purchase_amounts_from_unit_price(supplier, storage, user, product):
    p = services.create_purchase(
        supplier=supplier, storage=storage, insert_by=user,
        lines=[{"product": product, "quantity_ordered": 10, "unit_price": 750.0}],
    )
    assert p.status == PurchaseStatus.DRAFT
    assert p.reference is None
    assert p.total_amount == 7500      # 10 × 750
    assert p.lines.get().line_amount == 7500


def test_create_purchase_amounts_from_line_amount(supplier, storage, user, product):
    # Montant saisi → prix unitaire déduit (RG-M7).
    p = services.create_purchase(
        supplier=supplier, storage=storage, insert_by=user,
        lines=[{"product": product, "quantity_ordered": 3, "line_amount": 1000}],
    )
    line = p.lines.get()
    assert line.line_amount == 1000
    assert line.unit_price == pytest.approx(1000 / 3)


def test_reference_assigned_on_order(supplier, storage, user, product):
    p = services.create_purchase(
        supplier=supplier, storage=storage, insert_by=user,
        lines=[{"product": product, "quantity_ordered": 1, "unit_price": 500}],
    )
    services.advance(p)       # DRAFT → ORDERED
    p.refresh_from_db()
    assert p.status == PurchaseStatus.ORDERED
    assert p.reference == "A-000001"      # numérotation sans trou (RG-X10)
    assert p.order_date is not None


def test_receive_enters_stock_at_cost(supplier, storage, user, product):
    p = services.create_purchase(
        supplier=supplier, storage=storage, insert_by=user,
        lines=[{"product": product, "quantity_ordered": 10, "unit_price": 800}],
    )
    _ordered_to_delivered(p)
    services.receive(p, received_by=user)
    p.refresh_from_db()

    assert p.status == PurchaseStatus.RECEIVED
    stock = Stock.objects.get(storage=storage, product=product)
    assert stock.quantity == 10
    assert stock.avg_cost == pytest.approx(800)      # CMUP = prix d'achat (RG-S9)
    mv = StockMovement.objects.get(source_type=SourceType.PURCHASE, source_id=p.pk)
    assert mv.type == MovementType.IN and mv.quantity == 10


def test_received_quantity_may_differ(supplier, storage, user, product):
    p = services.create_purchase(
        supplier=supplier, storage=storage, insert_by=user,
        lines=[{"product": product, "quantity_ordered": 10, "unit_price": 800}],
    )
    _ordered_to_delivered(p)
    line = p.lines.get()
    services.receive(p, received_by=user, received_quantities={line.pk: 8})  # 2 manquants (RG-A4)
    assert Stock.objects.get(storage=storage, product=product).quantity == 8


def test_cannot_cancel_after_received(supplier, storage, user, product):
    p = services.create_purchase(
        supplier=supplier, storage=storage, insert_by=user,
        lines=[{"product": product, "quantity_ordered": 1, "unit_price": 500}],
    )
    _ordered_to_delivered(p)
    services.receive(p, received_by=user)
    with pytest.raises(ValueError):          # RG-A5
        services.cancel(p, cancelled_by=user, reason="trop tard")


def test_pay_supplier_reduces_debt_and_coffre(supplier, storage, user, product, funded_coffre):
    p = services.create_purchase(
        supplier=supplier, storage=storage, insert_by=user,
        lines=[{"product": product, "quantity_ordered": 10, "unit_price": 800}],   # total 8000
    )
    assert services.supplier_debt(p) == 8000
    services.pay_supplier(p, amount=3000, coffre=funded_coffre, insert_by=user)   # acompte
    assert services.supplier_debt(p) == 5000
    assert cashdesk.coffre_balance(funded_coffre, CoffreMode.CASH) == 1_000_000 - 3000
    op = CoffreOperation.objects.get(source_type=CoffreSourceType.SUPPLIER_PAYMENT)
    assert op.amount == 3000


def test_pay_more_than_due_refused(supplier, storage, user, product, funded_coffre):
    p = services.create_purchase(
        supplier=supplier, storage=storage, insert_by=user,
        lines=[{"product": product, "quantity_ordered": 1, "unit_price": 500}],   # total 500
    )
    with pytest.raises(ValueError):          # RG-A6
        services.pay_supplier(p, amount=600, coffre=funded_coffre, insert_by=user)


def test_purchase_return_exits_stock_and_cuts_debt(supplier, storage, user, product, funded_coffre):
    p = services.create_purchase(
        supplier=supplier, storage=storage, insert_by=user,
        lines=[{"product": product, "quantity_ordered": 10, "unit_price": 800}],   # total 8000
    )
    _ordered_to_delivered(p)
    services.receive(p, received_by=user)
    assert Stock.objects.get(storage=storage, product=product).quantity == 10

    ret = services.create_purchase_return(
        purchase=p, insert_by=user,
        lines=[{"product": product, "quantity": 2, "unit_price": 800}],   # 1600
    )
    services.validate_return(ret, validated_by=user)
    ret.refresh_from_db()

    assert ret.status == PurchaseReturn.Status.VALIDATED
    assert Stock.objects.get(storage=storage, product=product).quantity == 8   # 2 sortis (RG-A7)
    assert services.supplier_debt(p) == 8000 - 1600                            # dette réduite
    assert StockMovement.objects.filter(
        source_type=SourceType.PURCHASE_RETURN, source_id=ret.pk
    ).count() == 1
