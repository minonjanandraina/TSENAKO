"""Retours client / avoirs (RG-V9/M8) : remise en stock, remboursement, avoir, encours, compta."""
import datetime as dt

import pytest

from cashdesk import services as cashdesk
from cashdesk.models import CashMode, CashRegister, Coffre, CoffreSourceType
from catalog.models import Product, ProductParameters, ProductType
from company.models import Company, User
from customers.models import Customer
from gl import services as gl
from gl.models import GlEntry
from inventory import services as inv
from inventory.models import MovementType, SourceType, Stock, StockMovement
from places.models import Storage, Store
from sales import returns as return_services
from sales import services as sale_services
from sales.models import PaymentType, RefundMode, SaleReturn, SaleStatus, SaleType


@pytest.fixture
def user(db):
    return User.objects.create()


@pytest.fixture
def company(user):
    return Company.objects.create(name="B", code="C1", owner=user, nif="N", stat="S",
                                  address="a", creation_date=dt.date(2026, 1, 1))


@pytest.fixture
def storage(company):
    return Storage.objects.create(name="D", code="D1", address="a", level=1, company=company)


@pytest.fixture
def store(company, storage):
    return Store.objects.create(name="PDV", code="S1", address="a", default_storage=storage, company=company)


@pytest.fixture
def product(company, user):
    ptype = ProductType.objects.create(company=company, name="Div", code="DIV")
    p = Product.objects.create(product_type=ptype, company=company, name="Riz", code="P1",
                               insert_date=dt.date(2026, 1, 1), insert_by=user)
    ProductParameters.objects.create(product=p, retail_sales_amount=1000, retail_price_max=1500,
                                     wholesale_price=900, is_active=True)
    return p


@pytest.fixture
def period(company):
    return gl.open_period(company=company, name="2026",
                          start_date=dt.date(2026, 1, 1), end_date=dt.date(2026, 12, 31))


@pytest.fixture
def booked_sale(store, storage, product, user):
    """Vente comptant livrée de 5 @1000 (stock ouvert 10 @600)."""
    inv.opening(storage=storage, product=product, quantity=10, unit_cost=600, insert_by=user)
    sale = sale_services.create_sale(store=store, insert_by=user,
                                     lines=[{"product": product, "quantity": 5}],
                                     sale_type=SaleType.RETAIL, sale_date=dt.date(2026, 3, 1))
    sale_services.pay(sale, payment_type=PaymentType.CASH, approved_by=user)
    sale_services.deliver(sale, finalised_by=user)
    sale.refresh_from_db()
    return sale


def _qty(storage, product):
    row = Stock.objects.filter(storage=storage, product=product).first()
    return row.quantity if row else 0.0


def test_return_requires_booked_sale(store, storage, product, user):
    sale = sale_services.create_sale(store=store, insert_by=user,
                                     lines=[{"product": product, "quantity": 1}])
    with pytest.raises(ValueError):
        return_services.create_return(sale=sale, insert_by=user,
                                      lines=[{"sale_line": sale.lines.first(), "quantity": 1}],
                                      reason="x")


def test_return_amount_prorata(booked_sale, user):
    line = booked_sale.lines.first()
    ret = return_services.create_return(sale=booked_sale, insert_by=user,
                                        lines=[{"sale_line": line, "quantity": 2}], reason="abîmé")
    assert ret.total_amount == 2000  # 2 × 1000


def test_return_quantity_capped(booked_sale, user):
    line = booked_sale.lines.first()
    with pytest.raises(ValueError):  # 6 > 5 vendus
        return_services.create_return(sale=booked_sale, insert_by=user,
                                      lines=[{"sale_line": line, "quantity": 6}], reason="x")


def test_validate_returns_stock_at_frozen_cost(booked_sale, storage, product, user):
    assert _qty(storage, product) == 5  # après vente
    line = booked_sale.lines.first()
    ret = return_services.create_return(sale=booked_sale, insert_by=user,
                                        lines=[{"sale_line": line, "quantity": 2}], reason="abîmé")
    return_services.validate_return(ret, approved_by=user)
    ret.refresh_from_db()
    assert ret.status == SaleReturn.Status.VALIDATED and ret.reference == "AV-000001"
    assert _qty(storage, product) == 7  # 5 + 2 remis
    mv = StockMovement.objects.get(source_type=SourceType.SALE_RETURN, source_id=ret.pk)
    assert mv.type == MovementType.IN and mv.unit_cost == 600  # coût figé repris


def test_cash_refund_decreases_register(store, storage, product, user, company):
    inv.opening(storage=storage, product=product, quantity=10, unit_cost=600, insert_by=user)
    coffre = Coffre.objects.create(name="C", company=company)
    cashdesk.coffre_in(coffre=coffre, amount=500000, source_type=CoffreSourceType.MANUAL, insert_by=user)
    register = CashRegister.objects.create(name="C1", store=store)
    session = cashdesk.open_session(cash_register=register, coffre=coffre, opened_by=user, initial_float=0)
    sale = sale_services.create_sale(store=store, insert_by=user,
                                     lines=[{"product": product, "quantity": 5}])
    sale_services.pay(sale, payment_type=PaymentType.CASH, approved_by=user, cash_session=session)
    sale_services.deliver(sale, finalised_by=user)
    assert cashdesk.register_cash_balance(session) == 5000  # encaissé
    ret = return_services.create_return(sale=sale, insert_by=user,
                                        lines=[{"sale_line": sale.lines.first(), "quantity": 2}],
                                        reason="x", refund_mode=RefundMode.CASH, cash_session=session)
    return_services.validate_return(ret, approved_by=user)
    assert cashdesk.register_cash_balance(session) == 3000  # 5000 − 2000 remboursés


def test_credit_note_reduces_outstanding(store, storage, product, user, company):
    inv.opening(storage=storage, product=product, quantity=10, unit_cost=600, insert_by=user)
    customer = Customer.objects.create(name="Client", company=company, credit_limit=100000)
    sale = sale_services.create_sale(store=store, insert_by=user, customer=customer,
                                     lines=[{"product": product, "quantity": 5}])
    sale_services.pay(sale, payment_type=PaymentType.CREDIT, approved_by=user)
    sale_services.deliver(sale, finalised_by=user)
    assert sale_services.outstanding_balance(customer) == 5000
    ret = return_services.create_return(sale=sale, insert_by=user,
                                        lines=[{"sale_line": sale.lines.first(), "quantity": 2}],
                                        reason="x", refund_mode=RefundMode.CREDIT_NOTE)
    return_services.validate_return(ret, approved_by=user)
    assert sale_services.outstanding_balance(customer) == 3000  # avoir 2000 déduit


def test_return_books_reverse_gl_entry(booked_sale, user, period):
    line = booked_sale.lines.first()
    ret = return_services.create_return(sale=booked_sale, insert_by=user,
                                        lines=[{"sale_line": line, "quantity": 2}], reason="x")
    return_services.validate_return(ret, approved_by=user)
    entry = GlEntry.objects.get(source_type="SALE_RETURN", source_id=ret.pk)
    debit = sum(l.debit for l in entry.lines.all())
    credit = sum(l.credit for l in entry.lines.all())
    assert debit == credit  # équilibrée
    # 707 débité du montant retourné (reprise de produit) ; 37 débité du coût repris.
    by_code = {l.gl_account.code: l for l in entry.lines.all()}
    assert by_code["707"].debit == 2000
    assert by_code["37"].debit == 2 * 600
