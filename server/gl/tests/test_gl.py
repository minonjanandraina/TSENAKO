"""Comptabilité générale (§8, §12.9) : plan comptable, partie double, périodes,
génération automatique depuis les documents (inventaire permanent), extournes, échéancier.
"""
import datetime as dt

import pytest

from cashdesk import loans
from cashdesk import services as cashdesk
from cashdesk.expenses import record_expense
from cashdesk.models import (
    CapitalInjection,
    CashSourceType,
    ExpenseCategory,
    LoanInstallment,
)
from gl import accounts as acc
from gl import services as gl
from gl.models import GlAccount, GlEntry, GlEntryLine, PeriodStatus
from inventory import services as inventory
from inventory.models import MovementType, SourceType
from sales import services as sales
from sales.models import PaymentType, SaleType


# --- Plan comptable & partie double ------------------------------------------

def test_chart_is_seeded(db):
    assert GlAccount.objects.filter(is_base=True).count() == len(acc.CHART)
    caisse = GlAccount.objects.get(code=acc.CAISSE)
    assert caisse.gl_account_type == "Actif" and caisse.is_base


def test_post_balanced_entry(company, period, user):
    entry = gl.post(
        company=company, entry_date=dt.date(2026, 3, 1), insert_by=user,
        lines=[{"code": acc.CAISSE, "debit": 1000}, {"code": acc.VENTES, "credit": 1000}],
        tt_code="MANUAL",
    )
    assert entry is not None
    assert entry.lines.count() == 2
    assert sum(line.debit for line in entry.lines.all()) == 1000


def test_post_rejects_unbalanced(company, period, user):
    with pytest.raises(gl.GlError):
        gl.post(
            company=company, entry_date=dt.date(2026, 3, 1), insert_by=user,
            lines=[{"code": acc.CAISSE, "debit": 1000}, {"code": acc.VENTES, "credit": 900}],
        )


def test_post_rejects_debit_and_credit_same_line(company, period, user):
    with pytest.raises(gl.GlError):
        gl.post(
            company=company, entry_date=dt.date(2026, 3, 1), insert_by=user,
            lines=[{"code": acc.CAISSE, "debit": 10, "credit": 10}],
        )


# --- Périodes (RG-K4) ---------------------------------------------------------

def test_post_deferred_without_period(company, user):
    # Aucune période : la génération est différée (ni erreur ni écriture).
    entry = gl.post(
        company=company, entry_date=dt.date(2026, 3, 1), insert_by=user,
        lines=[{"code": acc.CAISSE, "debit": 1}, {"code": acc.VENTES, "credit": 1}],
    )
    assert entry is None
    assert GlEntry.objects.count() == 0


def test_closed_period_blocks_posting(company, period, user):
    gl.close_period(period, closed_by=user)
    period.refresh_from_db()
    assert period.status == PeriodStatus.CLOSED
    with pytest.raises(gl.GlError):
        gl.post(
            company=company, entry_date=dt.date(2026, 3, 1), insert_by=user,
            lines=[{"code": acc.CAISSE, "debit": 1}, {"code": acc.VENTES, "credit": 1}],
        )


# --- Vente (inventaire permanent) --------------------------------------------

def _opening_stock(storage, product, user, qty=10, unit_cost=600.0):
    inventory.record_entry(
        storage=storage, product=product, quantity=qty, unit_cost=unit_cost,
        source_type=SourceType.OPENING, movement_type=MovementType.IN, insert_by=user,
    )


def _booked_sale(store, storage, product, user, qty=5):
    _opening_stock(storage, product, user)
    sale = sales.create_sale(
        store=store, insert_by=user, lines=[{"product": product, "quantity": qty}],
        sale_type=SaleType.RETAIL, sale_date=dt.date(2026, 3, 10),
    )
    sales.pay(sale, payment_type=PaymentType.CASH, approved_by=user)
    sales.deliver(sale, finalised_by=user)
    sale.refresh_from_db()
    return sale


def test_sale_posts_revenue_and_cogs(store, storage, product, user, period):
    sale = _booked_sale(store, storage, product, user)  # 5 × 1000 = 5000 ; coût 5 × 600 = 3000
    entry = GlEntry.objects.get(source_type="SALE", source_id=sale.pk, transaction_type__code="SALE")
    by_code = {line.gl_account.code: line for line in entry.lines.all()}
    assert by_code[acc.CAISSE].debit == 5000      # réglé comptant
    assert by_code[acc.VENTES].credit == 5000     # produit
    assert by_code[acc.COUT_DES_VENTES].debit == 3000   # coût des ventes (sortie de stock)
    assert by_code[acc.STOCK_MARCHANDISES].credit == 3000
    assert sum(l.debit for l in entry.lines.all()) == sum(l.credit for l in entry.lines.all())


def test_sale_posting_is_idempotent(store, storage, product, user, period):
    sale = _booked_sale(store, storage, product, user)
    first = GlEntry.objects.get(source_type="SALE", source_id=sale.pk, transaction_type__code="SALE")
    again = gl.post_sale(sale, insert_by=user)
    assert again.pk == first.pk
    assert GlEntry.objects.filter(source_type="SALE", source_id=sale.pk, transaction_type__code="SALE").count() == 1


def test_credit_sale_debits_clients(store, storage, product, user, period):
    from customers.models import Customer
    customer = Customer.objects.create(name="Client", company=store.company, credit_limit=100_000)
    _opening_stock(storage, product, user)
    sale = sales.create_sale(
        store=store, insert_by=user, customer=customer,
        lines=[{"product": product, "quantity": 5}], sale_date=dt.date(2026, 3, 10),
    )
    sales.pay(sale, payment_type=PaymentType.CREDIT, approved_by=user)
    sales.deliver(sale, finalised_by=user)
    entry = GlEntry.objects.get(source_type="SALE", source_id=sale.pk, transaction_type__code="SALE")
    by_code = {line.gl_account.code: line for line in entry.lines.all()}
    assert by_code[acc.CLIENTS].debit == 5000      # vente à crédit → 411
    assert acc.CAISSE not in by_code               # rien encaissé


def test_cancel_booked_sale_reverses_entry(store, storage, product, user, period):
    sale = _booked_sale(store, storage, product, user)
    sales.cancel(sale, cancelled_by=user, reason="erreur")
    # Vente + extourne : chaque compte revient à zéro sur la balance.
    balance = {r["code"]: r["balance"] for r in gl.trial_balance(store.company)}
    assert balance.get(acc.VENTES, 0) == 0
    assert balance.get(acc.COUT_DES_VENTES, 0) == 0
    assert balance.get(acc.CAISSE, 0) == 0


# --- Achat & paiement fournisseur --------------------------------------------

def test_purchase_reception_posts_stock_vs_supplier(supplier, storage, product, user, period):
    from purchases import services as purchases
    p = purchases.create_purchase(
        supplier=supplier, storage=storage, insert_by=user,
        lines=[{"product": product, "quantity_ordered": 10, "unit_price": 800.0}],
    )
    for _ in range(4):
        purchases.advance(p)
    purchases.receive(p, received_by=user, on_date=dt.date(2026, 4, 1))
    entry = GlEntry.objects.get(source_type="PURCHASE", source_id=p.pk, transaction_type__code="PURCHASE")
    by_code = {line.gl_account.code: line for line in entry.lines.all()}
    assert by_code[acc.STOCK_MARCHANDISES].debit == 8000   # entrée en stock
    assert by_code[acc.FOURNISSEURS].credit == 8000        # dette fournisseur


def test_supplier_payment_posts_debt_vs_treasury(supplier, storage, product, user, period, coffre):
    from purchases import services as purchases
    p = purchases.create_purchase(
        supplier=supplier, storage=storage, insert_by=user,
        lines=[{"product": product, "quantity_ordered": 10, "unit_price": 800.0}],
    )
    for _ in range(4):
        purchases.advance(p)
    purchases.receive(p, received_by=user, on_date=dt.date(2026, 4, 1))
    payment = purchases.pay_supplier(
        p, amount=8000, coffre=coffre, insert_by=user, payment_date=dt.date(2026, 4, 2),
    )
    entry = GlEntry.objects.get(
        source_type="SUPPLIER_PAYMENT", source_id=payment.pk, transaction_type__code="SUPPLIER_PAYMENT"
    )
    by_code = {line.gl_account.code: line for line in entry.lines.all()}
    assert by_code[acc.FOURNISSEURS].debit == 8000
    assert by_code[acc.COFFRE].credit == 8000


# --- Dépense ------------------------------------------------------------------

def test_expense_posts_charge_vs_treasury(company, user, period, coffre):
    category = ExpenseCategory.objects.create(name="Fournitures", company=company, gl_account_code=acc.ACHATS_NON_STOCKES)
    expense = record_expense(
        category=category, amount=12_000, source="COFFRE", insert_by=user, coffre=coffre,
        expense_date=dt.date(2026, 5, 1),
    )
    entry = GlEntry.objects.get(source_type="EXPENSE", source_id=expense.pk)
    by_code = {line.gl_account.code: line for line in entry.lines.all()}
    assert by_code[acc.ACHATS_NON_STOCKES].debit == 12_000
    assert by_code[acc.COFFRE].credit == 12_000


# --- Apport & échéancier de prêt (RG-M10) ------------------------------------

def test_capital_injection_owner_equity(company, user, period, coffre):
    inj = CapitalInjection.objects.create(
        company=company, type=CapitalInjection.InjectionType.OWNER_EQUITY, amount=500_000,
        injection_date=dt.date(2026, 2, 1), insert_by=user,
    )
    cashdesk.inject_capital(inj)
    entry = GlEntry.objects.get(source_type="CAPITAL", source_id=inj.pk)
    by_code = {line.gl_account.code: line for line in entry.lines.all()}
    assert by_code[acc.COFFRE].debit == 500_000
    assert by_code[acc.EXPLOITANT].credit == 500_000


def test_bank_loan_generates_schedule_and_entry(company, user, period, coffre):
    inj = CapitalInjection.objects.create(
        company=company, type=CapitalInjection.InjectionType.BANK_LOAN, amount=1_200_000,
        loan_principal=1_200_000, interest_rate=12.0, duration_months=12,
        first_due_date=dt.date(2026, 2, 28), injection_date=dt.date(2026, 2, 1), insert_by=user,
    )
    cashdesk.inject_capital(inj)
    installments = list(inj.installments.all())
    assert len(installments) == 12
    assert sum(i.principal_amount for i in installments) == 1_200_000  # RG-M10
    assert all(i.interest_amount == 12_000 for i in installments)      # 1 200 000 × 12% / 12
    entry = GlEntry.objects.get(source_type="CAPITAL", source_id=inj.pk)
    by_code = {line.gl_account.code: line for line in entry.lines.all()}
    assert by_code[acc.EMPRUNTS].credit == 1_200_000


def test_loan_last_term_absorbs_rounding(company, user):
    inj = CapitalInjection.objects.create(
        company=company, type=CapitalInjection.InjectionType.BANK_LOAN, amount=1000,
        loan_principal=1000, interest_rate=0.0, duration_months=3,
        first_due_date=dt.date(2026, 2, 1), injection_date=dt.date(2026, 1, 1), insert_by=user,
    )
    schedule = loans.generate_loan_schedule(inj)
    principals = [i.principal_amount for i in schedule]
    assert principals == [333, 333, 334]        # le dernier terme absorbe l'écart
    assert sum(principals) == 1000


def test_mark_overdue_sets_late(company, user):
    inj = CapitalInjection.objects.create(
        company=company, type=CapitalInjection.InjectionType.BANK_LOAN, amount=1000,
        loan_principal=1000, interest_rate=0.0, duration_months=2,
        first_due_date=dt.date(2026, 1, 1), injection_date=dt.date(2026, 1, 1), insert_by=user,
    )
    loans.generate_loan_schedule(inj)
    n = loans.mark_overdue(inj, as_of=dt.date(2026, 3, 1))
    assert n == 2
    assert inj.installments.filter(status=LoanInstallment.Status.LATE).count() == 2


# --- Écart de caisse (RG-C6) --------------------------------------------------

def _closed_session(company, cash_register, coffre, user, counted):
    session = cashdesk.open_session(
        cash_register=cash_register, coffre=coffre, opened_by=user, initial_float=20_000
    )
    cashdesk.cash_in(session=session, amount=4_000, source_type=CashSourceType.SALE, insert_by=user)
    return cashdesk.close_session(session=session, counted_amount=counted, closed_by=user)


def test_cash_shortage_posts_658(company, cash_register, coffre, user, period):
    session = _closed_session(company, cash_register, coffre, user, counted=23_500)  # théorique 24 000
    assert session.difference == -500
    entry = GlEntry.objects.get(source_type="CASH_SESSION", source_id=session.pk)
    by_code = {line.gl_account.code: line for line in entry.lines.all()}
    assert by_code[acc.CHARGE_DIVERSE].debit == 500
    assert by_code[acc.CAISSE].credit == 500


def test_cash_surplus_posts_758(company, cash_register, coffre, user, period):
    session = _closed_session(company, cash_register, coffre, user, counted=24_500)  # excédent 500
    assert session.difference == 500
    entry = GlEntry.objects.get(source_type="CASH_SESSION", source_id=session.pk)
    by_code = {line.gl_account.code: line for line in entry.lines.all()}
    assert by_code[acc.CAISSE].debit == 500
    assert by_code[acc.PRODUIT_DIVERS].credit == 500


def test_no_entry_when_balanced(company, cash_register, coffre, user, period):
    session = _closed_session(company, cash_register, coffre, user, counted=24_000)
    assert session.difference == 0
    assert not GlEntry.objects.filter(source_type="CASH_SESSION", source_id=session.pk).exists()


# --- Extourne manuelle & balance ---------------------------------------------

def test_reverse_entry_swaps_debit_credit(company, period, user):
    entry = gl.post(
        company=company, entry_date=dt.date(2026, 3, 1), insert_by=user,
        lines=[{"code": acc.CAISSE, "debit": 1000}, {"code": acc.VENTES, "credit": 1000}],
        tt_code="MANUAL", source_type="MANUAL", source_id=1,
    )
    reversal = gl.reverse_entry(entry, insert_by=user, reason="correction", on_date=dt.date(2026, 3, 2))
    by_code = {line.gl_account.code: line for line in reversal.lines.all()}
    assert by_code[acc.CAISSE].credit == 1000
    assert by_code[acc.VENTES].debit == 1000
    balance = {r["code"]: r["balance"] for r in gl.trial_balance(company)}
    assert balance[acc.CAISSE] == 0 and balance[acc.VENTES] == 0


def test_trial_balance_is_balanced(store, storage, product, user, period):
    _booked_sale(store, storage, product, user)
    rows = gl.trial_balance(store.company)
    assert sum(r["debit"] for r in rows) == sum(r["credit"] for r in rows)
