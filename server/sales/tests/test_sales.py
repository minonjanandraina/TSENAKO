"""Tests du circuit de vente : montants, numérotation, livraison, crédit, annulation."""
import pytest

from company.models import Company, CompanySetting
from customers.models import Customer
from inventory.models import MovementType, Stock, StockMovement
from sales import services
from sales.models import PaymentType, SaleStatus, SaleType


def test_create_sale_retail_amounts(store, user, product):
    sale = services.create_sale(
        store=store, insert_by=user, lines=[{"product": product, "quantity": 2}]
    )
    assert sale.status == SaleStatus.INIT
    assert sale.reference is None
    assert sale.total_amount == 2000       # 2 × 1000
    line = sale.lines.get()
    assert line.unit_price == 1000 and line.line_amount == 2000


def test_full_flow_pay_then_deliver(store, user, stocked_product):
    sale = services.create_sale(
        store=store, insert_by=user, lines=[{"product": stocked_product, "quantity": 2}]
    )
    services.pay(sale, payment_type=PaymentType.CASH, approved_by=user)
    sale.refresh_from_db()
    assert sale.status == SaleStatus.PAID
    assert sale.reference == "V-000001"     # numérotation sans trou (RG-X10)
    assert sale.paid_amount == 2000

    services.deliver(sale, finalised_by=user)
    sale.refresh_from_db()
    assert sale.status == SaleStatus.BOOKED
    # Stock sorti au CMUP.
    assert Stock.objects.get(storage=store.default_storage, product=stocked_product).quantity == 98
    line = sale.lines.get()
    assert line.unit_cost == pytest.approx(800)   # CMUP figé (RG-S9)
    assert StockMovement.objects.filter(type=MovementType.OUT, source_id=sale.pk).count() == 1


def test_numbering_is_gapless_per_store(store, user, product):
    s1 = services.create_sale(store=store, insert_by=user, lines=[{"product": product, "quantity": 1}])
    s2 = services.create_sale(store=store, insert_by=user, lines=[{"product": product, "quantity": 1}])
    services.pay(s1, payment_type=PaymentType.CASH, approved_by=user)
    services.pay(s2, payment_type=PaymentType.CASH, approved_by=user)
    s1.refresh_from_db(); s2.refresh_from_db()
    assert (s1.reference, s2.reference) == ("V-000001", "V-000002")


def test_wholesale_requires_customer(store, user, product):
    with pytest.raises(ValueError):
        services.create_sale(
            store=store, insert_by=user, sale_type=SaleType.WHOLESALE,
            lines=[{"product": product, "quantity": 1}],
        )


def test_wholesale_uses_wholesale_price(store, user, product, customer):
    sale = services.create_sale(
        store=store, insert_by=user, sale_type=SaleType.WHOLESALE, customer=customer,
        lines=[{"product": product, "quantity": 2}],
    )
    assert sale.total_amount == 1800        # 2 × 900 (prix de gros)


def test_cash_paid_must_equal_total(store, user, product):
    sale = services.create_sale(store=store, insert_by=user, lines=[{"product": product, "quantity": 2}])
    with pytest.raises(ValueError):
        services.pay(sale, payment_type=PaymentType.CASH, approved_by=user, paid_amount=1500)


def test_credit_requires_customer(store, user, product):
    sale = services.create_sale(store=store, insert_by=user, lines=[{"product": product, "quantity": 1}])
    with pytest.raises(ValueError):
        services.pay(sale, payment_type=PaymentType.CREDIT, approved_by=user)


def test_credit_limit_enforced(store, user, product, company):
    cust = Customer.objects.create(name="Limité", company=company, credit_limit=1000)
    sale = services.create_sale(
        store=store, insert_by=user, customer=cust,
        lines=[{"product": product, "quantity": 2}],   # total 2000
    )
    with pytest.raises(ValueError):
        services.pay(sale, payment_type=PaymentType.CREDIT, approved_by=user)  # 2000 > 1000


def test_discount_over_max_requires_override(store, user, product):
    # 1 ligne : brut 2000, remise 500 = 25 % > 10 %.
    with pytest.raises(ValueError):
        services.create_sale(
            store=store, insert_by=user,
            lines=[{"product": product, "quantity": 2, "discount_amount": 500}],
        )
    sale = services.create_sale(
        store=store, insert_by=user, discount_override=True,
        lines=[{"product": product, "quantity": 2, "discount_amount": 500}],
    )
    assert sale.total_amount == 1500


def test_discount_max_percent_from_company_setting(store, user, product, company):
    CompanySetting.objects.create(company=company, setting_key="DISCOUNT_MAX_PERCENT", setting_value="30")
    sale = services.create_sale(
        store=store, insert_by=user,
        lines=[{"product": product, "quantity": 2, "discount_amount": 500}],  # 25 % < 30 %
    )
    assert sale.total_amount == 1500


def test_cancel_booked_restores_stock(store, user, stocked_product):
    sale = services.create_sale(store=store, insert_by=user, lines=[{"product": stocked_product, "quantity": 5}])
    services.pay(sale, payment_type=PaymentType.CASH, approved_by=user)
    services.deliver(sale, finalised_by=user)
    assert Stock.objects.get(storage=store.default_storage, product=stocked_product).quantity == 95

    services.cancel(sale, cancelled_by=user, reason="erreur")
    sale.refresh_from_db()
    assert sale.status == SaleStatus.CANCELLED
    assert Stock.objects.get(storage=store.default_storage, product=stocked_product).quantity == 100
    assert StockMovement.objects.filter(source_id=sale.pk).count() == 2  # OUT livraison + IN annulation


def test_cannot_deliver_before_pay(store, user, stocked_product):
    sale = services.create_sale(store=store, insert_by=user, lines=[{"product": stocked_product, "quantity": 1}])
    with pytest.raises(ValueError):
        services.deliver(sale, finalised_by=user)


# --- Modification d'une vente init (§13.6 PUT /sales/{id}) --------------------

def test_update_init_sale_replaces_lines_and_recomputes_total(store, user, product):
    sale = services.create_sale(store=store, insert_by=user, lines=[{"product": product, "quantity": 2}])
    services.update_sale(sale, lines=[{"product": product, "quantity": 5, "discount_amount": 100}])
    sale.refresh_from_db()
    assert sale.status == SaleStatus.INIT and sale.reference is None
    line = sale.lines.get()
    assert line.quantity == 5 and line.line_amount == 4900   # 5 × 1000 − 100
    assert sale.total_amount == 4900


def test_update_rejected_once_paid(store, user, product):
    sale = services.create_sale(store=store, insert_by=user, lines=[{"product": product, "quantity": 1}])
    services.pay(sale, payment_type=PaymentType.CASH, approved_by=user)
    with pytest.raises(ValueError, match="init"):
        services.update_sale(sale, lines=[{"product": product, "quantity": 3}])


def test_update_wholesale_requires_customer(store, user, product):
    sale = services.create_sale(store=store, insert_by=user, lines=[{"product": product, "quantity": 1}])
    with pytest.raises(ValueError, match="RG-V6"):
        services.update_sale(sale, lines=[{"product": product, "quantity": 1}],
                             sale_type=SaleType.WHOLESALE)
