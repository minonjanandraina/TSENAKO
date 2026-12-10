"""Moteur comptable (§8, §12.9) — **seule porte d'écriture** sur ``GlEntry`` / ``GlEntryLine``.

Génération automatique des écritures depuis les documents validés (RG-K2), en partie
double (``Σ debit = Σ credit``, RG-K1), dans une ``AccountingPeriod`` ouverte (RG-K4).
Méthode retenue : **inventaire permanent** — le coût des ventes sort du stock à chaque
vente livrée (``SaleLine.unit_cost`` figé), la réception d'achat entre en stock.

Câblage (RG-K6) : les services documentaires appellent ``post_*`` dans leur propre
transaction. Si **aucune période n'existe** pour la date, la génération est différée
(``post_*`` renvoie ``None``) — les écritures sont régénérables plus tard (§12.12-A),
sans bloquer la vente/achat. Si la période existe mais est **CLOSED**, l'écriture est
refusée (``GlError``), donc le document aussi.
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from core import money

from . import accounts as acc
from .models import (
    AccountingPeriod,
    GlAccount,
    GlAccountTransactionType,
    GlEntry,
    GlEntryLine,
    PeriodStatus,
)


class GlError(ValueError):
    """Écriture déséquilibrée, compte absent, ou période close (RG-K1/K4/K5)."""


# --- Référentiels -------------------------------------------------------------

def account(code: str) -> GlAccount:
    try:
        return GlAccount.objects.get(code=code)
    except GlAccount.DoesNotExist as exc:  # plan non chargé ou code inconnu
        raise GlError(f"compte comptable {code} introuvable (plan non chargé ?)") from exc


def _transaction_type(code: str | None) -> GlAccountTransactionType | None:
    if not code:
        return None
    return GlAccountTransactionType.objects.filter(code=code).first()


# --- Périodes (RG-K4) ---------------------------------------------------------

def open_period(*, company, name: str, start_date, end_date) -> AccountingPeriod:
    return AccountingPeriod.objects.create(
        company=company, name=name, start_date=start_date, end_date=end_date,
        status=PeriodStatus.OPEN,
    )


def period_for(company, on_date: dt.date) -> AccountingPeriod | None:
    """Période couvrant la date. ``None`` si aucune (génération différée) ; lève si CLOSED (RG-K4)."""
    period = AccountingPeriod.objects.filter(
        company=company, start_date__lte=on_date, end_date__gte=on_date
    ).first()
    if period is None:
        return None
    if period.status == PeriodStatus.CLOSED:
        raise GlError(
            f"période « {period.name} » clôturée : aucune écriture au {on_date} (RG-K4)"
        )
    return period


@transaction.atomic
def close_period(period: AccountingPeriod, *, closed_by) -> AccountingPeriod:
    """Clôture une période. Après quoi plus aucune écriture n'y est possible (RG-K4)."""
    locked = AccountingPeriod.objects.select_for_update().get(pk=period.pk)
    if locked.status == PeriodStatus.CLOSED:
        raise GlError("période déjà clôturée")
    locked.status = PeriodStatus.CLOSED
    locked.closed_by = closed_by
    locked.closed_at = timezone.now()
    locked.save(update_fields=["status", "closed_by", "closed_at", "updated_at"])
    return locked


# --- Écriture générique -------------------------------------------------------

@transaction.atomic
def post(
    *, company, entry_date: dt.date, insert_by, lines, tt_code: str | None = None,
    source_type: str | None = None, source_id: int | None = None,
    reference: str | None = None, note: str | None = None, posting_date=None,
) -> GlEntry | None:
    """Passe une écriture équilibrée dans la période ouverte de la date (RG-K1/K4).

    ``lines`` = liste de dicts ``{"code", "debit"?, "credit"?}`` (montants entiers ≥ 0).
    Renvoie ``None`` si aucune période ne couvre la date (génération différée). Idempotent
    sur ``(source_type, source_id, tt_code)`` : un second appel renvoie l'écriture existante.
    """
    period = period_for(company, entry_date)
    if period is None:
        return None

    if source_type is not None and source_id is not None:
        existing = GlEntry.objects.filter(
            source_type=source_type, source_id=source_id, transaction_type__code=tt_code
        ).first()
        if existing is not None:
            return existing  # déjà comptabilisé (rejeu / régénération)

    total_debit = total_credit = 0
    clean = []
    for row in lines:
        debit = int(row.get("debit", 0) or 0)
        credit = int(row.get("credit", 0) or 0)
        if debit < 0 or credit < 0:
            raise GlError("débit et crédit doivent être ≥ 0 (le sens est porté par la colonne)")
        if debit and credit:
            raise GlError("une ligne porte un débit OU un crédit, jamais les deux")
        if debit == 0 and credit == 0:
            continue  # ligne nulle ignorée
        clean.append((account(row["code"]), debit, credit))
        total_debit += debit
        total_credit += credit

    if not clean:
        raise GlError("écriture sans ligne")
    if total_debit != total_credit:  # égalité exacte sur entiers (RG-K1, M9)
        raise GlError(f"écriture déséquilibrée : Σdébit {total_debit} ≠ Σcrédit {total_credit} (RG-K1)")

    entry = GlEntry.objects.create(
        transaction_type=_transaction_type(tt_code), accounting_period=period,
        reference=reference, entry_date=entry_date, posting_date=posting_date or entry_date,
        source_type=source_type, source_id=source_id, note=note,
        insert_by=insert_by, insert_date=dt.date.today(),
    )
    GlEntryLine.objects.bulk_create([
        GlEntryLine(gl_entry=entry, gl_account=a, debit=d, credit=c) for (a, d, c) in clean
    ])
    return entry


@transaction.atomic
def reverse_entry(entry: GlEntry, *, insert_by, reason: str, on_date=None) -> GlEntry:
    """Contre-passe une écriture (extourne, RG-K3) : mêmes comptes, débit ↔ crédit.

    L'extourne est passée dans la période (ouverte) de ``on_date`` (par défaut aujourd'hui) ;
    on ne modifie jamais l'écriture d'origine.
    """
    if not reason:
        raise GlError("motif d'extourne obligatoire")
    on_date = on_date or dt.date.today()
    period = period_for(entry.accounting_period.company, on_date)
    if period is None:
        raise GlError(f"aucune période ouverte au {on_date} pour l'extourne")
    swapped = [
        {"code": line.gl_account.code, "debit": line.credit, "credit": line.debit}
        for line in entry.lines.all()
    ]
    return post(
        company=period.company, entry_date=on_date, insert_by=insert_by, lines=swapped,
        tt_code="REVERSAL", source_type=entry.source_type, source_id=entry.source_id,
        reference=f"EXT-{entry.reference or entry.pk}",
        note=f"Extourne de l'écriture {entry.reference or entry.pk} : {reason}",
    )


# --- Générateurs par document (RG-K2) -----------------------------------------

def post_sale(sale, *, insert_by=None) -> GlEntry | None:
    """Vente livrée : produit (707) contre règlement (531 payé / 411 crédit) + coût des ventes.

    Inventaire permanent : coût des ventes = ``Σ arrondi(qty × SaleLine.unit_cost)`` figé,
    débit 607 / crédit 37. Le fractionnement espèces/mobile money n'étant pas porté par la
    vente, la part réglée est imputée à la caisse (531).
    """
    total = sale.total_amount
    paid = sale.paid_amount or 0
    credit_part = total - paid
    cogs = sum(
        money.line_cost(line.quantity, line.unit_cost)
        for line in sale.lines.all()
        if line.unit_cost is not None
    )
    lines = [
        {"code": acc.CAISSE, "debit": paid},
        {"code": acc.CLIENTS, "debit": credit_part},
        {"code": acc.VENTES, "credit": total},
        {"code": acc.COUT_DES_VENTES, "debit": cogs},
        {"code": acc.STOCK_MARCHANDISES, "credit": cogs},
    ]
    return post(
        company=sale.store.company, entry_date=sale.sale_date,
        insert_by=insert_by or sale.finalised_by or sale.insert_by, lines=lines,
        tt_code="SALE", source_type="SALE", source_id=sale.pk, reference=sale.reference,
    )


def reverse_sale(sale, *, insert_by=None) -> GlEntry | None:
    """Annulation d'une vente comptabilisée : extourne de l'écriture de vente (RG-K3/V8).

    Ne fait rien si la vente n'a jamais été comptabilisée (génération différée).
    """
    if not GlEntry.objects.filter(
        source_type="SALE", source_id=sale.pk, transaction_type__code="SALE"
    ).exists():
        return None
    total = sale.total_amount
    paid = sale.paid_amount or 0
    credit_part = total - paid
    cogs = sum(
        money.line_cost(line.quantity, line.unit_cost)
        for line in sale.lines.all()
        if line.unit_cost is not None
    )
    # Débit ↔ crédit par rapport à post_sale.
    lines = [
        {"code": acc.CAISSE, "credit": paid},
        {"code": acc.CLIENTS, "credit": credit_part},
        {"code": acc.VENTES, "debit": total},
        {"code": acc.COUT_DES_VENTES, "credit": cogs},
        {"code": acc.STOCK_MARCHANDISES, "debit": cogs},
    ]
    return post(
        company=sale.store.company, entry_date=sale.cancelled_at.date() if sale.cancelled_at else dt.date.today(),
        insert_by=insert_by or sale.cancelled_by or sale.insert_by, lines=lines,
        tt_code="SALE_REVERSAL", source_type="SALE", source_id=sale.pk,
        reference=f"EXT-{sale.reference or sale.pk}",
        note="Extourne de vente (annulation)",
    )


def post_sale_return(sale_return, *, insert_by=None) -> GlEntry | None:
    """Retour client : reprise du produit (707) et du coût en stock (RG-K2, §956).

    Débit 707 Ventes / Crédit 531 (remboursement espèces/mobile) ou 411 (avoir, réduit la
    créance client) ; plus Débit 37 Stock / Crédit 607 (coût figé des articles repris).
    """
    total = sale_return.total_amount
    cost = sum(
        money.line_cost(line.quantity, line.sale_line.unit_cost)
        for line in sale_return.lines.all()
        if line.sale_line.unit_cost is not None
    )
    refund_credit = acc.CLIENTS if sale_return.refund_mode == "CREDIT_NOTE" else acc.CAISSE
    lines = [
        {"code": acc.VENTES, "debit": total},
        {"code": refund_credit, "credit": total},
        {"code": acc.STOCK_MARCHANDISES, "debit": cost},
        {"code": acc.COUT_DES_VENTES, "credit": cost},
    ]
    return post(
        company=sale_return.sale.store.company, entry_date=sale_return.return_date,
        insert_by=insert_by or sale_return.approved_by or sale_return.insert_by, lines=lines,
        tt_code="SALE_REVERSAL", source_type="SALE_RETURN", source_id=sale_return.pk,
        reference=sale_return.reference,
    )


def post_purchase_reception(purchase, *, insert_by=None) -> GlEntry | None:
    """Réception fournisseur : entrée en stock (37) contre dette fournisseur (401)."""
    value = sum(
        money.purchase_line_amount(
            line.quantity_received if line.quantity_received is not None else line.quantity_ordered,
            line.unit_price,
        )
        for line in purchase.lines.all()
    )
    lines = [
        {"code": acc.STOCK_MARCHANDISES, "debit": value},
        {"code": acc.FOURNISSEURS, "credit": value},
    ]
    return post(
        company=purchase.storage.company,
        entry_date=purchase.received_date or dt.date.today(),
        insert_by=insert_by or purchase.received_by or purchase.insert_by, lines=lines,
        tt_code="PURCHASE", source_type="PURCHASE", source_id=purchase.pk,
        reference=purchase.reference,
    )


# Mode de paiement fournisseur → compte de trésorerie crédité (paiement depuis le coffre).
_SUPPLIER_PAYMENT_CREDIT = {"BANK": acc.BANQUE}


def post_supplier_payment(payment, *, insert_by=None) -> GlEntry | None:
    """Paiement fournisseur : dette fournisseur (401) contre trésorerie (532 coffre / 512 banque)."""
    credit_code = _SUPPLIER_PAYMENT_CREDIT.get(payment.mode, acc.COFFRE)
    lines = [
        {"code": acc.FOURNISSEURS, "debit": payment.amount},
        {"code": credit_code, "credit": payment.amount},
    ]
    return post(
        company=payment.purchase.storage.company, entry_date=payment.payment_date,
        insert_by=insert_by or payment.insert_by, lines=lines,
        tt_code="SUPPLIER_PAYMENT", source_type="SUPPLIER_PAYMENT", source_id=payment.pk,
        reference=payment.reference,
    )


def post_expense(expense, *, insert_by=None) -> GlEntry | None:
    """Dépense validée : charge (6x de la catégorie) contre trésorerie (531 caisse / 532 coffre).

    Une dépense hors caisse (``OFF``) ne touche aucune trésorerie : pas d'écriture.
    """
    if expense.status != expense.Status.APPROVED:
        return None
    if expense.source == expense.Source.OFF:
        return None
    credit_code = acc.CAISSE if expense.source == expense.Source.CASH_REGISTER else acc.COFFRE
    charge_code = expense.category.gl_account_code or acc.ACHATS_NON_STOCKES
    lines = [
        {"code": charge_code, "debit": expense.amount},
        {"code": credit_code, "credit": expense.amount},
    ]
    return post(
        company=expense.category.company, entry_date=expense.expense_date,
        insert_by=insert_by or expense.insert_by, lines=lines,
        tt_code="EXPENSE", source_type="EXPENSE", source_id=expense.pk,
    )


def post_capital_injection(injection, *, insert_by=None) -> GlEntry | None:
    """Apport : trésorerie (532 coffre / 512 banque) contre fonds propres (108) ou emprunt (164)."""
    debit_code = acc.BANQUE if injection.mode == "BANK" else acc.COFFRE
    credit_code = acc.EMPRUNTS if injection.type == injection.InjectionType.BANK_LOAN else acc.EXPLOITANT
    lines = [
        {"code": debit_code, "debit": injection.amount},
        {"code": credit_code, "credit": injection.amount},
    ]
    return post(
        company=injection.company, entry_date=injection.injection_date,
        insert_by=insert_by or injection.insert_by, lines=lines,
        tt_code="CAPITAL", source_type="CAPITAL", source_id=injection.pk,
        reference=injection.reference,
    )


def post_cash_difference(session, *, insert_by=None) -> GlEntry | None:
    """Écart de caisse non nul (RG-C6) : manque → 658/531 ; excédent → 531/758."""
    diff = session.difference or 0
    if diff == 0:
        return None
    if diff < 0:  # manque d'espèces
        lines = [{"code": acc.CHARGE_DIVERSE, "debit": -diff}, {"code": acc.CAISSE, "credit": -diff}]
    else:         # excédent
        lines = [{"code": acc.CAISSE, "debit": diff}, {"code": acc.PRODUIT_DIVERS, "credit": diff}]
    entry_date = session.closed_at.date() if session.closed_at else dt.date.today()
    return post(
        company=session.coffre.company, entry_date=entry_date,
        insert_by=insert_by or session.closed_by, lines=lines,
        tt_code="CASH_DIFFERENCE", source_type="CASH_SESSION", source_id=session.pk,
    )


# --- Restitutions -------------------------------------------------------------

def trial_balance(company, *, from_date=None, to_date=None) -> list[dict]:
    """Balance par compte (RG-K1) : total débit, total crédit, solde — sur la plage de dates."""
    qs = GlEntryLine.objects.filter(gl_entry__accounting_period__company=company)
    if from_date is not None:
        qs = qs.filter(gl_entry__entry_date__gte=from_date)
    if to_date is not None:
        qs = qs.filter(gl_entry__entry_date__lte=to_date)
    rows = (
        qs.values("gl_account__code", "gl_account__name", "gl_account__gl_account_type")
        .annotate(debit=Sum("debit"), credit=Sum("credit"))
        .order_by("gl_account__code")
    )
    return [
        {
            "code": r["gl_account__code"],
            "name": r["gl_account__name"],
            "type": r["gl_account__gl_account_type"],
            "debit": r["debit"] or 0,
            "credit": r["credit"] or 0,
            "balance": (r["debit"] or 0) - (r["credit"] or 0),
        }
        for r in rows
    ]
