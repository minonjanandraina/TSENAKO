"""Comptabilité générale (§8, §12.9 des notes).

Le plan comptable (``GlAccount``) et les types d'opération (``GlAccountTransactionType`` /
``...Parameters``) sont des référentiels (sync complète). Les écritures (``GlEntry`` /
``GlEntryLine``) sont un **ledger en ajout seul** (sync légère, patron §X3) : jamais
modifiées ni supprimées — une correction est une contre-passation (extourne, RG-K3).
Partie double : ``Σ debit = Σ credit`` par ``gl_entry`` (RG-K1). Aucune écriture dans
une ``AccountingPeriod`` ``CLOSED`` (RG-K4).
"""
from django.db import models

from company.models import Company, User
from core.models import SyncFull, SyncLight


class GlAccountType(models.TextChoices):
    ASSET = "Actif", "Actif"
    LIABILITY = "Passif", "Passif"
    EQUITY = "Capitaux Propres", "Capitaux Propres"
    EXPENSE = "Charges", "Charges"
    REVENUE = "Produits", "Produits"


class GlAccount(SyncFull):
    """Compte du plan comptable PCG 2005 Madagascar (RG-K5). ``code`` = clé métier.

    Pré-chargé par migration ; le marchand ajoute des sous-comptes sans modifier les
    comptes de base (contrôle applicatif ``is_base``).
    """

    code = models.CharField(max_length=15, unique=True)
    name = models.CharField(max_length=100)
    gl_account_type = models.CharField(max_length=20, choices=GlAccountType.choices)
    description = models.TextField(null=True, blank=True)
    is_base = models.BooleanField(default=False)  # compte du socle PCG : non modifiable (RG-K5)
    is_active = models.BooleanField(default=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} — {self.name}"


class GlAccountTransactionType(SyncFull):
    """Type d'opération comptable (``SALE``, ``PURCHASE``…) — traçabilité de la génération (RG-K2)."""

    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.code


class GlAccountTransactionTypeParameters(SyncFull):
    """Comptes débit / crédit associés à un type d'opération (plusieurs par type possible)."""

    name = models.CharField(max_length=100)
    transaction_type = models.ForeignKey(
        GlAccountTransactionType, on_delete=models.PROTECT, related_name="parameters"
    )
    gl_account_debit = models.ForeignKey(
        GlAccount, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    gl_account_credit = models.ForeignKey(
        GlAccount, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    is_active = models.BooleanField(default=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"{self.transaction_type_id}:{self.name}"


class PeriodStatus(models.TextChoices):
    OPEN = "OPEN", "Ouverte"
    CLOSED = "CLOSED", "Clôturée"


class AccountingPeriod(SyncFull):
    """Période comptable. Aucune écriture possible quand ``CLOSED`` (RG-K4)."""

    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="accounting_periods")
    name = models.CharField(max_length=50)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=10, choices=PeriodStatus.choices, default=PeriodStatus.OPEN)
    closed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="unq_period_company_name")
        ]

    def __str__(self):
        return f"{self.name} ({self.status})"


class GlEntry(SyncLight):
    """En-tête d'écriture (journal). Ledger en ajout seul (RG-X3/K3).

    ``source_type`` + ``source_id`` pointent le document d'origine (lien polymorphe, sans FK).
    """

    transaction_type = models.ForeignKey(
        GlAccountTransactionType, on_delete=models.PROTECT, null=True, blank=True, related_name="entries"
    )
    accounting_period = models.ForeignKey(AccountingPeriod, on_delete=models.PROTECT, related_name="entries")
    reference = models.CharField(max_length=30, null=True, blank=True)
    entry_date = models.DateField()
    posting_date = models.DateField(null=True, blank=True)
    source_type = models.CharField(max_length=20, null=True, blank=True)
    source_id = models.BigIntegerField(null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="gl_entries")
    insert_date = models.DateField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["source_type", "source_id"])]

    def __str__(self):
        return self.reference or f"GlEntry<{self.uuid}>"


class GlEntryLine(SyncLight):
    """Une ligne = un compte + (débit OU crédit). Ledger en ajout seul (RG-X3).

    Équilibre applicatif : ``Σ debit = Σ credit`` par ``gl_entry`` (RG-K1, posé par le service).
    """

    gl_entry = models.ForeignKey(GlEntry, on_delete=models.CASCADE, related_name="lines")
    gl_account = models.ForeignKey(GlAccount, on_delete=models.PROTECT, related_name="entry_lines")
    debit = models.BigIntegerField(default=0)
    credit = models.BigIntegerField(default=0)

    def __str__(self):
        return f"{self.gl_account_id} D{self.debit} C{self.credit}"
