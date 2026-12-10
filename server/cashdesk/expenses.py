"""Dépenses (RG-D1…D6) et remboursements de crédit client (RG-V10).

Une dépense ``APPROVED`` décaisse sa source (caisse ou coffre) par une opération OUT ;
au-delà du seuil de validation elle reste ``PENDING`` sans aucune écriture (RG-D3).
Un remboursement de crédit encaisse en caisse (CashOperation IN) et réduit l'encours.
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction
from django.utils import timezone

from company.models import CompanySetting

from . import services
from .models import (
    CashMode,
    CashSourceType,
    CoffreMode,
    CoffreSourceType,
    CreditRepayment,
    Expense,
    ExpenseCategory,
)

DEFAULT_EXPENSE_PROOF_MIN_AMOUNT = 50_000  # RG-D5 (Ariary), surchargé par CompanySetting


def _setting_int(company, key: str, default: int) -> int:
    row = CompanySetting.objects.filter(company=company, setting_key=key).first()
    if row and row.setting_value not in (None, ""):
        try:
            return int(row.setting_value)
        except ValueError:
            return default
    return default


@transaction.atomic
def record_expense(
    *, category: ExpenseCategory, amount: int, source: str, insert_by,
    store=None, mode=CashMode.CASH, session=None, coffre=None,
    expense_date: dt.date | None = None, description=None, justification_photo=None, uuid=None,
) -> Expense:
    """Enregistre une dépense et décaisse sa source si elle est validée (RG-D1…D5).

    - ``source='CASH_REGISTER'`` : décaissement dans la session ouverte (RG-D2).
    - ``source='COFFRE'`` : décaissement coffre.
    - ``source='OFF'`` : hors caisse, aucune opération de trésorerie.
    Au-delà de ``approval_threshold`` : statut ``PENDING``, aucun décaissement (RG-D3).
    ``uuid`` : identité fournie par le client (§11) — permet de référencer le justificatif
    ``expense/{uuid}`` avant son envoi par ``/media/expense/{uuid}``.
    """
    if amount <= 0:
        raise ValueError("montant de dépense strictement positif attendu")

    # RG-D5 : justificatif obligatoire au-delà du seuil.
    proof_min = _setting_int(category.company, "EXPENSE_PROOF_MIN_AMOUNT", DEFAULT_EXPENSE_PROOF_MIN_AMOUNT)
    if amount >= proof_min and not justification_photo:
        raise ValueError(f"justificatif obligatoire au-delà de {proof_min} Ar (RG-D5)")

    # RG-D3 : seuil de validation → PENDING, sans décaissement.
    threshold = category.approval_threshold
    pending = threshold is not None and amount > threshold
    status = Expense.Status.PENDING if pending else Expense.Status.APPROVED

    extra = {"uuid": uuid} if uuid else {}
    expense = Expense.objects.create(
        **extra,
        category=category, store=store, amount=amount, mode=mode, source=source,
        cash_session=session if source == Expense.Source.CASH_REGISTER else None,
        expense_date=expense_date or dt.date.today(), description=description,
        justification_photo=justification_photo, status=status, insert_by=insert_by,
        approved_at=None if pending else timezone.now(),
    )
    if not pending:
        _disburse(expense, session=session, coffre=coffre, insert_by=insert_by)
        _post_gl(expense)
    else:
        # RG-D3 : dépense au-delà du seuil → notification de validation.
        from notifications import services as notify
        notify.expense_pending(expense)
    return expense


@transaction.atomic
def approve_expense(expense: Expense, *, approved_by, session=None, coffre=None) -> Expense:
    """Valide une dépense ``PENDING`` : décaisse sa source (RG-D3)."""
    if expense.status != Expense.Status.PENDING:
        raise ValueError("seule une dépense PENDING peut être validée")
    expense.status = Expense.Status.APPROVED
    expense.approved_by = approved_by
    expense.approved_at = timezone.now()
    expense.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
    _disburse(expense, session=session, coffre=coffre, insert_by=approved_by)
    _post_gl(expense)
    return expense


def _post_gl(expense: Expense) -> None:
    """Écriture comptable d'une dépense validée (charge 6x / trésorerie). RG-K2/K6."""
    from gl import services as gl
    gl.post_expense(expense)


def _disburse(expense: Expense, *, session, coffre, insert_by) -> None:
    """Décaissement effectif selon la source (RG-D2). Solde insuffisant ⇒ refus (RG-C5)."""
    if expense.source == Expense.Source.CASH_REGISTER:
        if session is None:
            raise ValueError("source CASH_REGISTER : session de caisse obligatoire (RG-D2)")
        services.cash_out(
            session=session, amount=expense.amount, mode=expense.mode,
            source_type=CashSourceType.EXPENSE, source_id=expense.pk, insert_by=insert_by,
        )
    elif expense.source == Expense.Source.COFFRE:
        if coffre is None:
            raise ValueError("source COFFRE : coffre obligatoire (RG-D2)")
        coffre_mode = CoffreMode.MOBILE_MONEY if expense.mode == CashMode.MOBILE_MONEY else CoffreMode.CASH
        services.coffre_out(
            coffre=coffre, amount=expense.amount, mode=coffre_mode,
            source_type=CoffreSourceType.EXPENSE, source_id=expense.pk, insert_by=insert_by,
        )
    # source == OFF : aucune opération de trésorerie (RG-D2).


@transaction.atomic
def record_credit_repayment(
    *, customer, amount: int, session, insert_by, sale=None, mode=CashMode.CASH,
) -> CreditRepayment:
    """Remboursement d'un crédit client → encaissement caisse, réduit l'encours (RG-V10)."""
    if amount <= 0:
        raise ValueError("montant de remboursement strictement positif attendu")
    repayment = CreditRepayment.objects.create(
        customer=customer, sale=sale, amount=amount, mode=mode,
        cash_session=session, repayment_date=timezone.now(), insert_by=insert_by,
    )
    services.cash_in(
        session=session, amount=amount, mode=mode,
        source_type=CashSourceType.CREDIT_REPAYMENT, source_id=repayment.pk, insert_by=insert_by,
    )
    return repayment
