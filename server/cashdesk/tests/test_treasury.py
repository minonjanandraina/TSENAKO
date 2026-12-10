"""Cycle de caisse & trésorerie : capital, session, encaissement, écart, garde-fous RG-C."""
import pytest

from cashdesk import services
from cashdesk.models import (
    CapitalInjection,
    CashMode,
    CashSourceType,
    CoffreMode,
    CoffreOperation,
    CoffreSourceType,
    SessionStatus,
)


def test_inject_capital_feeds_coffre(company, user, coffre):
    inj = CapitalInjection.objects.create(
        company=company, type=CapitalInjection.InjectionType.OWNER_EQUITY,
        amount=500_000, mode=CoffreMode.CASH, injection_date="2026-01-01", insert_by=user,
    )
    services.inject_capital(inj)
    assert services.coffre_balance(coffre, CoffreMode.CASH) == 500_000


def test_open_session_pulls_float_from_coffre(company, user, coffre, cash_register):
    services.coffre_in(coffre=coffre, amount=100_000, source_type=CoffreSourceType.MANUAL, insert_by=user)
    session = services.open_session(
        cash_register=cash_register, coffre=coffre, opened_by=user, initial_float=20_000
    )
    assert session.status == SessionStatus.OPEN
    assert services.register_cash_balance(session) == 20_000       # fond en caisse
    assert services.coffre_balance(coffre, CoffreMode.CASH) == 80_000  # fond sorti du coffre (RG-C3)


def test_only_one_open_session_per_register(company, user, coffre, cash_register):
    services.coffre_in(coffre=coffre, amount=100_000, source_type=CoffreSourceType.MANUAL, insert_by=user)
    services.open_session(cash_register=cash_register, coffre=coffre, opened_by=user, initial_float=0)
    with pytest.raises(services.TreasuryError):
        services.open_session(cash_register=cash_register, coffre=coffre, opened_by=user, initial_float=0)


def test_float_cannot_exceed_coffre(company, user, coffre, cash_register):
    services.coffre_in(coffre=coffre, amount=10_000, source_type=CoffreSourceType.MANUAL, insert_by=user)
    with pytest.raises(services.TreasuryError):  # RG-C5 : solde coffre ne peut être négatif
        services.open_session(cash_register=cash_register, coffre=coffre, opened_by=user, initial_float=20_000)


def test_cash_out_cannot_exceed_register(company, user, coffre, cash_register):
    services.coffre_in(coffre=coffre, amount=100_000, source_type=CoffreSourceType.MANUAL, insert_by=user)
    session = services.open_session(
        cash_register=cash_register, coffre=coffre, opened_by=user, initial_float=5_000
    )
    with pytest.raises(services.TreasuryError):  # RG-C5 : 5 000 − 9 000 < 0
        services.cash_out(session=session, amount=9_000, source_type=CashSourceType.CASH_DROP, insert_by=user)


def test_close_session_computes_difference_and_returns_to_coffre(company, user, coffre, cash_register):
    services.coffre_in(coffre=coffre, amount=100_000, source_type=CoffreSourceType.MANUAL, insert_by=user)
    session = services.open_session(
        cash_register=cash_register, coffre=coffre, opened_by=user, initial_float=10_000
    )
    services.cash_in(session=session, amount=4_000, source_type=CashSourceType.SALE, insert_by=user)
    # Mobile money encaissé séparément (compté à part, reversé au coffre).
    services.cash_in(
        session=session, amount=3_000, mode=CashMode.MOBILE_MONEY,
        source_type=CashSourceType.SALE, insert_by=user,
    )
    # Théorique espèces = 10 000 + 4 000 = 14 000 ; compté 13 500 → écart −500.
    session = services.close_session(session=session, counted_amount=13_500, closed_by=user)

    assert session.status == SessionStatus.CLOSED
    assert session.theoretical_amount == 14_000
    assert session.difference == -500
    # Coffre : 90 000 restant + 13 500 espèces reversées + 3 000 mobile money.
    assert services.coffre_balance(coffre, CoffreMode.CASH) == 90_000 + 13_500
    assert services.coffre_balance(coffre, CoffreMode.MOBILE_MONEY) == 3_000


def test_no_operation_on_closed_session(company, user, coffre, cash_register):
    services.coffre_in(coffre=coffre, amount=100_000, source_type=CoffreSourceType.MANUAL, insert_by=user)
    session = services.open_session(
        cash_register=cash_register, coffre=coffre, opened_by=user, initial_float=0
    )
    services.close_session(session=session, counted_amount=0, closed_by=user)
    with pytest.raises(services.TreasuryError):  # RG-C1
        services.cash_in(session=session, amount=1_000, source_type=CashSourceType.SALE, insert_by=user)
