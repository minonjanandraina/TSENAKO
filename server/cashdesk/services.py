"""Service de caisse & trésorerie (§7, §12.7/12.8) — **seule porte d'écriture** sur les
ledgers ``CashOperation`` / ``CoffreOperation`` et sur le cycle ``CashSession``.

Règles appliquées dans une transaction (RG-X7) :
- RG-C1 : une seule session ``OPEN`` par caisse ; aucune opération sur une session ``CLOSED``.
- RG-C2 : solde théorique = ``initial_float`` + encaissements − décaissements (espèces).
- RG-C3 : à l'ouverture le fond sort du coffre ; à la clôture espèces + mobile money y reviennent.
- RG-C5 : un décaissement d'espèces ne dépasse pas les espèces en caisse ; solde coffre ≥ 0 par mode.
- RG-X3 : ledgers en ajout seul ; une correction = une opération inverse.
"""
from __future__ import annotations

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    CashMode,
    CashOperation,
    CashSession,
    CashSourceType,
    Coffre,
    CoffreMode,
    CoffreOperation,
    CoffreSourceType,
    OperationType,
    SessionStatus,
)


class TreasuryError(ValueError):
    """Solde insuffisant (caisse ou coffre) ou opération interdite (RG-C1/C5)."""


def _sum(qs, field="amount") -> int:
    return qs.aggregate(total=Sum(field))["total"] or 0


# --- Soldes (recalculables depuis les ledgers) --------------------------------

def coffre_balance(coffre: Coffre, mode: str = CoffreMode.CASH) -> int:
    """Solde du coffre pour un mode = Σ IN − Σ OUT (RG-C5)."""
    ops = CoffreOperation.objects.filter(coffre=coffre, mode=mode)
    return _sum(ops.filter(type=OperationType.IN)) - _sum(ops.filter(type=OperationType.OUT))


def register_cash_balance(session: CashSession) -> int:
    """Espèces en caisse dans la session = fond + Σ CASH IN − Σ CASH OUT (RG-C2/C5)."""
    ops = CashOperation.objects.filter(cash_session=session, mode=CashMode.CASH)
    return (
        session.initial_float
        + _sum(ops.filter(type=OperationType.IN))
        - _sum(ops.filter(type=OperationType.OUT))
    )


def theoretical_amount(session: CashSession) -> int:
    """Solde théorique **espèces** à la clôture (RG-C2/C4) — identique à ``register_cash_balance``."""
    return register_cash_balance(session)


def _mobile_net(session: CashSession) -> int:
    """Mobile money net encaissé dans la session (reversé au coffre à la clôture)."""
    ops = CashOperation.objects.filter(cash_session=session, mode=CashMode.MOBILE_MONEY)
    return _sum(ops.filter(type=OperationType.IN)) - _sum(ops.filter(type=OperationType.OUT))


# --- Coffre -------------------------------------------------------------------

@transaction.atomic
def coffre_in(*, coffre, amount, mode=CoffreMode.CASH, source_type, source_id=None,
              insert_by=None, operation_date=None, reference=None, note=None) -> CoffreOperation:
    """Entrée coffre (ajout seul)."""
    if amount <= 0:
        raise TreasuryError("montant d'entrée strictement positif attendu")
    return CoffreOperation.objects.create(
        coffre=coffre, type=OperationType.IN, amount=amount, mode=mode,
        source_type=source_type, source_id=source_id, insert_by=insert_by,
        operation_date=operation_date or timezone.now(), reference=reference, note=note,
    )


@transaction.atomic
def coffre_out(*, coffre, amount, mode=CoffreMode.CASH, source_type, source_id=None,
               insert_by=None, operation_date=None, reference=None, note=None) -> CoffreOperation:
    """Sortie coffre (ajout seul). Refuse un solde négatif par mode (RG-C5)."""
    if amount <= 0:
        raise TreasuryError("montant de sortie strictement positif attendu")
    locked = Coffre.objects.select_for_update().get(pk=coffre.pk)
    if coffre_balance(locked, mode) - amount < 0:
        raise TreasuryError(
            f"solde coffre {mode} insuffisant : {coffre_balance(locked, mode)} − {amount} < 0 (RG-C5)"
        )
    return CoffreOperation.objects.create(
        coffre=locked, type=OperationType.OUT, amount=amount, mode=mode,
        source_type=source_type, source_id=source_id, insert_by=insert_by,
        operation_date=operation_date or timezone.now(), reference=reference, note=note,
    )


@transaction.atomic
def inject_capital(capital_injection) -> CoffreOperation:
    """Apport de capital → entrée coffre (CoffreOperation IN, source CAPITAL) — RG-C7.

    Le mode du coffre suit celui de l'apport. Un prêt (``BANK_LOAN``) génère son
    échéancier ``LoanInstallment`` (RG-M10) ; l'écriture comptable (108 / 164) est posée
    par ``gl.services.post_capital_injection`` si une période est ouverte (RG-K2/K6).
    """
    coffre = Coffre.objects.filter(
        company=capital_injection.company, is_active=True
    ).first()
    if coffre is None:
        raise TreasuryError("aucun coffre actif pour cette société")
    operation = coffre_in(
        coffre=coffre, amount=capital_injection.amount, mode=capital_injection.mode,
        source_type=CoffreSourceType.CAPITAL, source_id=capital_injection.pk,
        insert_by=capital_injection.insert_by, operation_date=timezone.now(),
        reference=capital_injection.reference,
    )
    if capital_injection.type == capital_injection.InjectionType.BANK_LOAN:
        from . import loans  # import local : évite une dépendance au chargement
        loans.generate_loan_schedule(capital_injection)

    from gl import services as gl  # écriture comptable (différée si aucune période)
    gl.post_capital_injection(capital_injection)
    return operation


# --- Session de caisse --------------------------------------------------------

@transaction.atomic
def open_session(*, cash_register, coffre, opened_by, initial_float: int = 0) -> CashSession:
    """Ouvre une session. Une seule OPEN par caisse (RG-C1) ; le fond sort du coffre (RG-C3)."""
    if CashSession.objects.filter(
        cash_register=cash_register, status=SessionStatus.OPEN
    ).exists():
        raise TreasuryError("une session est déjà ouverte sur cette caisse (RG-C1)")
    if initial_float < 0:
        raise TreasuryError("fond de caisse négatif interdit")

    session = CashSession.objects.create(
        cash_register=cash_register, coffre=coffre, opened_by=opened_by,
        opened_at=timezone.now(), initial_float=initial_float, status=SessionStatus.OPEN,
    )
    if initial_float > 0:
        # Le fond (espèces) sort du coffre vers la caisse (RG-C3, garde RG-C5).
        coffre_out(
            coffre=coffre, amount=initial_float, mode=CoffreMode.CASH,
            source_type=CoffreSourceType.CASH_SESSION, source_id=session.pk,
            insert_by=opened_by,
        )
    return session


def _require_open(session: CashSession) -> CashSession:
    locked = CashSession.objects.select_for_update().get(pk=session.pk)
    if locked.status != SessionStatus.OPEN:
        raise TreasuryError("session clôturée : aucune opération possible (RG-C1)")
    return locked


@transaction.atomic
def cash_in(*, session, amount, mode=CashMode.CASH, source_type, source_id=None,
            insert_by=None, reference=None, note=None) -> CashOperation:
    """Encaissement caisse (ajout seul) dans une session ouverte."""
    if amount <= 0:
        raise TreasuryError("montant d'encaissement strictement positif attendu")
    session = _require_open(session)
    return CashOperation.objects.create(
        cash_session=session, type=OperationType.IN, amount=amount, mode=mode,
        source_type=source_type, source_id=source_id, insert_by=insert_by,
        operation_date=timezone.now(), reference=reference, note=note,
    )


@transaction.atomic
def cash_out(*, session, amount, mode=CashMode.CASH, source_type, source_id=None,
             insert_by=None, reference=None, note=None) -> CashOperation:
    """Décaissement caisse (ajout seul). Les espèces ne peuvent pas devenir négatives (RG-C5)."""
    if amount <= 0:
        raise TreasuryError("montant de décaissement strictement positif attendu")
    session = _require_open(session)
    if mode == CashMode.CASH and register_cash_balance(session) - amount < 0:
        raise TreasuryError(
            f"espèces en caisse insuffisantes : {register_cash_balance(session)} − {amount} < 0 (RG-C5)"
        )
    return CashOperation.objects.create(
        cash_session=session, type=OperationType.OUT, amount=amount, mode=mode,
        source_type=source_type, source_id=source_id, insert_by=insert_by,
        operation_date=timezone.now(), reference=reference, note=note,
    )


@transaction.atomic
def close_session(*, session, counted_amount: int, closed_by) -> CashSession:
    """Clôture : fige le théorique et l'écart, reverse espèces + mobile money au coffre (RG-C2/C3).

    ``counted_amount`` = espèces comptées (RG-C4). ``difference`` = comptées − théoriques ;
    si non nul, RG-C6 (Notification + écriture comptable) est déclenché par le sprint GL.
    """
    session = _require_open(session)
    if counted_amount < 0:
        raise TreasuryError("montant compté négatif interdit")

    theoretical = theoretical_amount(session)
    mobile_net = _mobile_net(session)

    session.theoretical_amount = theoretical
    session.counted_amount = counted_amount
    session.difference = counted_amount - theoretical  # égalité exacte sur entiers (RG-M)
    session.closed_by = closed_by
    session.closed_at = timezone.now()
    session.status = SessionStatus.CLOSED
    session.save(update_fields=[
        "theoretical_amount", "counted_amount", "difference",
        "closed_by", "closed_at", "status", "updated_at",
    ])

    # Reversement au coffre (RG-C3) : espèces comptées + mobile money net encaissé.
    if counted_amount > 0:
        coffre_in(
            coffre=session.coffre, amount=counted_amount, mode=CoffreMode.CASH,
            source_type=CoffreSourceType.CASH_SESSION, source_id=session.pk, insert_by=closed_by,
        )
    if mobile_net > 0:
        coffre_in(
            coffre=session.coffre, amount=mobile_net, mode=CoffreMode.MOBILE_MONEY,
            source_type=CoffreSourceType.CASH_SESSION, source_id=session.pk, insert_by=closed_by,
        )
    # Écart non nul (RG-C6) → écriture comptable (manque 658/531, excédent 531/758) + notification.
    if session.difference:
        from gl import services as gl
        from notifications import services as notify
        gl.post_cash_difference(session, insert_by=closed_by)
        notify.cash_difference(session)
    return session
