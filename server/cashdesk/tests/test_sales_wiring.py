"""Vente câblée à la caisse : encaissement au paiement, remboursement à l'annulation (RG-V4/V8/V13)."""
import pytest

from cashdesk import services
from cashdesk.models import CashOperation, CashSourceType, OperationType
from sales import services as sales
from sales.models import PaymentType, SaleStatus


@pytest.fixture
def open_session(user, coffre, cash_register):
    services.coffre_in(coffre=coffre, amount=100_000, source_type="MANUAL", insert_by=user)
    return services.open_session(
        cash_register=cash_register, coffre=coffre, opened_by=user, initial_float=10_000
    )


def test_cash_sale_registers_cash_in(open_session, store, user, stocked_product):
    sale = sales.create_sale(
        store=store, insert_by=user, lines=[{"product": stocked_product, "quantity": 2}]
    )
    sales.pay(sale, payment_type=PaymentType.CASH, approved_by=user, cash_session=open_session)
    sale.refresh_from_db()

    assert sale.status == SaleStatus.PAID
    assert sale.cash_session_id == open_session.pk          # rattachement (RG-V4)
    op = CashOperation.objects.get(source_type=CashSourceType.SALE, source_id=sale.pk)
    assert op.type == OperationType.IN and op.amount == 2_000   # encaissement (RG-V13)
    assert services.register_cash_balance(open_session) == 12_000  # 10 000 + 2 000


def test_credit_sale_links_session_without_cash_in(open_session, store, user, product, customer):
    sale = sales.create_sale(
        store=store, insert_by=user, customer=customer,
        lines=[{"product": product, "quantity": 2}],
    )
    sales.pay(sale, payment_type=PaymentType.CREDIT, approved_by=user, cash_session=open_session)
    sale.refresh_from_db()

    assert sale.cash_session_id == open_session.pk          # même à crédit (RG-V4)
    assert not CashOperation.objects.filter(source_id=sale.pk).exists()  # paidAmount = 0
    assert services.register_cash_balance(open_session) == 10_000


def test_cancel_paid_sale_refunds_cash(open_session, store, user, stocked_product):
    sale = sales.create_sale(
        store=store, insert_by=user, lines=[{"product": stocked_product, "quantity": 2}]
    )
    sales.pay(sale, payment_type=PaymentType.CASH, approved_by=user, cash_session=open_session)
    sales.deliver(sale, finalised_by=user)
    assert services.register_cash_balance(open_session) == 12_000

    sales.cancel(sale, cancelled_by=user, reason="erreur de saisie")
    refund = CashOperation.objects.get(source_type=CashSourceType.SALE_REFUND, source_id=sale.pk)
    assert refund.type == OperationType.OUT and refund.amount == 2_000
    assert services.register_cash_balance(open_session) == 10_000  # revenu au point de départ
