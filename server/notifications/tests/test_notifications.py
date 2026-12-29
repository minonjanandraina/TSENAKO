"""Génération des notifications (RG-S5/C6/C7/D3/S8) et déduplication."""
import datetime as dt

import pytest

from cashdesk import loans
from cashdesk.models import CapitalInjection, LoanInstallment
from inventory import services as inv
from notifications.models import Notification, NotificationType
from notifications import services as notify


def test_low_stock_fires_when_crossing_threshold(storage, product, user):
    inv.opening(storage=storage, product=product, quantity=12, unit_cost=100, insert_by=user)
    assert not Notification.objects.filter(type=NotificationType.LOW_STOCK).exists()  # 12 > 10
    inv.record_exit(storage=storage, product=product, quantity=5,
                    source_type="SALE", insert_by=user)  # 7 ≤ 10
    assert Notification.objects.filter(type=NotificationType.LOW_STOCK).count() == 1


def test_low_stock_is_deduped_while_unread(storage, product, user):
    inv.opening(storage=storage, product=product, quantity=12, unit_cost=100, insert_by=user)
    inv.record_exit(storage=storage, product=product, quantity=3, source_type="SALE", insert_by=user)  # 9
    inv.record_exit(storage=storage, product=product, quantity=1, source_type="SALE", insert_by=user)  # 8
    assert Notification.objects.filter(type=NotificationType.LOW_STOCK).count() == 1  # pas de spam


def test_no_low_stock_without_threshold(storage, company, user):
    from catalog.models import Product, ProductType
    ptype = ProductType.objects.create(company=company, name="X", code="X")
    p = Product.objects.create(product_type=ptype, company=company, name="Sans seuil", code="P2",
                               insert_date=dt.date(2026, 1, 1), insert_by=user)  # min_stock None
    inv.opening(storage=storage, product=p, quantity=1, unit_cost=100, insert_by=user)
    inv.record_exit(storage=storage, product=p, quantity=1, source_type="SALE", insert_by=user)
    assert not Notification.objects.filter(type=NotificationType.LOW_STOCK).exists()


def test_loan_late_notifications(company, user):
    inj = CapitalInjection.objects.create(
        company=company, type=CapitalInjection.InjectionType.BANK_LOAN, amount=1000,
        loan_principal=1000, interest_rate=0.0, duration_months=2,
        first_due_date=dt.date(2026, 1, 1), injection_date=dt.date(2026, 1, 1), insert_by=user,
    )
    loans.generate_loan_schedule(inj)
    n = loans.mark_overdue(inj, as_of=dt.date(2026, 3, 1))
    assert n == 2
    assert Notification.objects.filter(type=NotificationType.LOAN_LATE).count() == 2


def test_loan_due_notifications(company, user):
    inj = CapitalInjection.objects.create(
        company=company, type=CapitalInjection.InjectionType.BANK_LOAN, amount=1000,
        loan_principal=1000, interest_rate=0.0, duration_months=2,
        first_due_date=dt.date(2026, 6, 1), injection_date=dt.date(2026, 1, 1), insert_by=user,
    )
    loans.generate_loan_schedule(inj)
    due = loans.notify_due(inj, within_days=7, as_of=dt.date(2026, 5, 28))
    assert due == 1
    assert Notification.objects.filter(type=NotificationType.LOAN_DUE).count() == 1


def test_notify_dedupe_respects_read_state(company):
    first = notify.notify(company=company, type=NotificationType.LOW_STOCK, title="x",
                          entity_type="STOCK", entity_id=1)
    second = notify.notify(company=company, type=NotificationType.LOW_STOCK, title="x",
                           entity_type="STOCK", entity_id=1)
    assert first is not None and second is None  # doublon non lu ignoré
    first.is_read = True
    first.save(update_fields=["is_read"])
    third = notify.notify(company=company, type=NotificationType.LOW_STOCK, title="x",
                          entity_type="STOCK", entity_id=1)
    assert third is not None  # relance possible une fois la précédente lue
