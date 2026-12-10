"""Échéancier de prêt (RG-M10, RG-C7) — différé du sprint 4, construit au sprint GL.

Un ``CapitalInjection`` de type ``BANK_LOAN`` génère son échéancier : ``duration_months``
échéances mensuelles, principal réparti en entiers (le dernier terme absorbe l'écart
d'arrondi, donc ``Σ principal = loan_principal``), intérêt mensuel simple sur le principal
initial. Tous les montants sont entiers (Ariary) ; ``interest_rate`` reste un taux annuel
en pourcentage (``double``). Le taux annuel est réparti linéairement sur 12 mois.
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction

from core.money import round_ar

from .models import CapitalInjection, LoanInstallment


def _add_months(base: dt.date, months: int) -> dt.date:
    """``base`` décalé de ``months`` mois (le jour est ramené au dernier jour valide du mois)."""
    month_index = base.month - 1 + months
    year = base.year + month_index // 12
    month = month_index % 12 + 1
    # Dernier jour du mois cible (évite le 31 d'un mois à 30 jours / février).
    next_month_first = dt.date(year + (month // 12), (month % 12) + 1, 1)
    last_day = (next_month_first - dt.timedelta(days=1)).day
    return dt.date(year, month, min(base.day, last_day))


@transaction.atomic
def generate_loan_schedule(injection: CapitalInjection) -> list[LoanInstallment]:
    """Crée l'échéancier d'un prêt bancaire (idempotent : ne régénère pas s'il existe déjà).

    Principal réparti également, le dernier terme absorbant le reste (RG-M10). Intérêt
    mensuel = ``arrondi(loan_principal × interest_rate / 100 / 12)``, constant sur la durée.
    """
    if injection.type != CapitalInjection.InjectionType.BANK_LOAN:
        raise ValueError("échéancier réservé à un apport de type BANK_LOAN (RG-C7)")
    principal = injection.loan_principal
    n = injection.duration_months
    if not principal or not n or n <= 0:
        raise ValueError("prêt incomplet : loan_principal et duration_months requis (RG-M10)")
    if injection.first_due_date is None:
        raise ValueError("prêt sans première échéance (first_due_date) — RG-C7")
    if injection.installments.exists():
        return list(injection.installments.all())

    rate = injection.interest_rate or 0.0
    monthly_interest = round_ar(principal * rate / 100 / 12)
    base_principal = principal // n

    created = []
    allocated = 0
    for i in range(1, n + 1):
        # Le dernier terme absorbe l'écart d'arrondi (RG-M10 : Σ principal = loan_principal).
        principal_i = principal - allocated if i == n else base_principal
        allocated += principal_i
        installment = LoanInstallment.objects.create(
            capital_injection=injection, installment_number=i,
            due_date=_add_months(injection.first_due_date, i - 1),
            principal_amount=principal_i, interest_amount=monthly_interest,
            total_amount=principal_i + monthly_interest,
            status=LoanInstallment.Status.PENDING, insert_by=injection.insert_by,
        )
        created.append(installment)
    return created


@transaction.atomic
def mark_overdue(injection: CapitalInjection, *, as_of: dt.date | None = None) -> int:
    """Passe à ``LATE`` les échéances ``PENDING`` dépassées + notifie (RG-C7). Renvoie le nombre."""
    as_of = as_of or dt.date.today()
    from notifications import services as notify
    late = list(injection.installments.filter(
        status=LoanInstallment.Status.PENDING, due_date__lt=as_of
    ))
    for installment in late:
        installment.status = LoanInstallment.Status.LATE
        installment.save(update_fields=["status"])
        notify.loan_installment(installment, late=True)
    return len(late)


@transaction.atomic
def notify_due(injection: CapitalInjection, *, within_days: int = 7, as_of: dt.date | None = None) -> int:
    """Notifie les échéances ``PENDING`` arrivant à échéance sous ``within_days`` jours (RG-C7)."""
    as_of = as_of or dt.date.today()
    from notifications import services as notify
    horizon = as_of + dt.timedelta(days=within_days)
    due = list(injection.installments.filter(
        status=LoanInstallment.Status.PENDING, due_date__gte=as_of, due_date__lte=horizon
    ))
    for installment in due:
        notify.loan_installment(installment, late=False)
    return len(due)
