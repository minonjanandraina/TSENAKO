"""Dépenses (RG-D) et remboursements de crédit (RG-V10)."""
import pytest

from cashdesk import expenses, services
from cashdesk.models import (
    CashMode,
    CashSourceType,
    CoffreMode,
    CoffreSourceType,
    Expense,
)
from company.models import CompanySetting


@pytest.fixture
def open_session(user, coffre, cash_register):
    services.coffre_in(coffre=coffre, amount=100_000, source_type=CoffreSourceType.MANUAL, insert_by=user)
    return services.open_session(
        cash_register=cash_register, coffre=coffre, opened_by=user, initial_float=30_000
    )


def test_expense_from_register_disburses_cash(open_session, expense_category, user):
    exp = expenses.record_expense(
        category=expense_category, amount=5_000, source=Expense.Source.CASH_REGISTER,
        session=open_session, insert_by=user,
    )
    assert exp.status == Expense.Status.APPROVED
    assert services.register_cash_balance(open_session) == 25_000  # 30 000 − 5 000


def test_expense_from_coffre_disburses_coffre(coffre, expense_category, user):
    services.coffre_in(coffre=coffre, amount=50_000, source_type=CoffreSourceType.MANUAL, insert_by=user)
    exp = expenses.record_expense(
        category=expense_category, amount=12_000, source=Expense.Source.COFFRE,
        coffre=coffre, insert_by=user,
    )
    assert exp.status == Expense.Status.APPROVED
    assert services.coffre_balance(coffre, CoffreMode.CASH) == 38_000  # 50 000 − 12 000


def test_expense_over_threshold_is_pending_without_disbursement(open_session, expense_category, user):
    expense_category.approval_threshold = 10_000
    expense_category.save()
    exp = expenses.record_expense(
        category=expense_category, amount=20_000, source=Expense.Source.CASH_REGISTER,
        session=open_session, insert_by=user, justification_photo="proof.jpg",
    )
    assert exp.status == Expense.Status.PENDING
    assert services.register_cash_balance(open_session) == 30_000  # aucun décaissement (RG-D3)

    expenses.approve_expense(exp, approved_by=user, session=open_session)
    exp.refresh_from_db()
    assert exp.status == Expense.Status.APPROVED
    assert services.register_cash_balance(open_session) == 10_000  # décaissé à la validation


def test_expense_requires_proof_over_min(company, open_session, expense_category, user):
    CompanySetting.objects.create(
        company=company, setting_key="EXPENSE_PROOF_MIN_AMOUNT", setting_value="5000"
    )
    with pytest.raises(ValueError):  # RG-D5 : ≥ 5 000 sans justificatif
        expenses.record_expense(
            category=expense_category, amount=6_000, source=Expense.Source.CASH_REGISTER,
            session=open_session, insert_by=user,
        )


def test_credit_repayment_reduces_outstanding(open_session, store, user, product, company):
    from customers.models import Customer
    from sales import services as sales
    from sales.models import PaymentType

    cust = Customer.objects.create(name="Débiteur", company=company, credit_limit=None)
    sale = sales.create_sale(
        store=store, insert_by=user, customer=cust,
        lines=[{"product": product, "quantity": 3}],   # total 3000
    )
    sales.pay(sale, payment_type=PaymentType.CREDIT, approved_by=user, cash_session=open_session)
    assert sales.outstanding_balance(cust) == 3_000

    expenses.record_credit_repayment(customer=cust, amount=1_200, session=open_session, insert_by=user)
    assert sales.outstanding_balance(cust) == 1_800
    # L'encaissement du remboursement est bien en caisse.
    assert services.register_cash_balance(open_session) == 30_000 + 1_200
