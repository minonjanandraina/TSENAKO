"""Caisse & trésorerie (§7, §12.7/12.8 des notes).

Deux ledgers en **ajout seul** (patron §X3) : ``CashOperation`` (caisse d'un point de
vente) et ``CoffreOperation`` (trésorerie centrale de la société). ``amount`` toujours
positif, le ``type`` (IN/OUT) donne le sens ; solde par mode = Σ IN − Σ OUT, jamais
négatif (RG-C5). ``CashSession`` est le document ouverture→clôture (une seule OPEN par
caisse, RG-C1). Lien document→opération par ``source_type`` + ``source_id`` (sans FK).
"""
from django.db import models

from company.models import Company, User
from core.models import SyncDocument, SyncFull, SyncLight
from customers.models import Customer
from places.models import Store


class OperationType(models.TextChoices):
    IN = "IN", "Entrée"
    OUT = "OUT", "Sortie"


class CashMode(models.TextChoices):
    CASH = "CASH", "Espèces"
    MOBILE_MONEY = "MOBILE_MONEY", "Mobile money"
    CARD = "CARD", "Carte"


class CoffreMode(models.TextChoices):
    CASH = "CASH", "Espèces"
    MOBILE_MONEY = "MOBILE_MONEY", "Mobile money"
    BANK = "BANK", "Banque"


class CashSourceType(models.TextChoices):
    SALE = "SALE"
    EXPENSE = "EXPENSE"
    CREDIT_REPAYMENT = "CREDIT_REPAYMENT"
    SALE_REFUND = "SALE_REFUND"
    FLOAT_IN = "FLOAT_IN"
    CASH_DROP = "CASH_DROP"
    ADJUST = "ADJUST"


class CoffreSourceType(models.TextChoices):
    CAPITAL = "CAPITAL"
    CASH_SESSION = "CASH_SESSION"
    EXPENSE = "EXPENSE"
    SUPPLIER_PAYMENT = "SUPPLIER_PAYMENT"
    ADJUST = "ADJUST"
    MANUAL = "MANUAL"


class SessionStatus(models.TextChoices):
    OPEN = "OPEN", "Ouverte"
    CLOSED = "CLOSED", "Clôturée"


class Coffre(SyncFull):
    """Trésorerie centrale de la société. Solde (par mode) = Σ ``CoffreOperation`` IN − OUT."""

    name = models.CharField(max_length=100)
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="coffres")
    is_active = models.BooleanField(default=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"Coffre<{self.name}>"


class CashRegister(SyncFull):
    """Tiroir-caisse d'un point de vente."""

    name = models.CharField(max_length=100)
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="cash_registers")
    is_active = models.BooleanField(default=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"Caisse<{self.name}>"


class CashSession(SyncDocument):
    """Session ouverture→clôture. Une seule OPEN par caisse (RG-C1, applicatif).

    Solde théorique (espèces) = ``initial_float`` + encaissements − décaissements (RG-C2) ;
    ``difference`` = ``counted_amount`` − ``theoretical_amount`` (RG-C4 : seules les espèces
    sont comptées).
    """

    cash_register = models.ForeignKey(CashRegister, on_delete=models.PROTECT, related_name="sessions")
    coffre = models.ForeignKey(Coffre, on_delete=models.PROTECT, related_name="sessions")
    opened_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="opened_sessions")
    opened_at = models.DateTimeField()
    initial_float = models.BigIntegerField(default=0)  # fond de caisse (espèces, vient du coffre)
    closed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    counted_amount = models.BigIntegerField(null=True, blank=True)       # espèces comptées à la clôture
    theoretical_amount = models.BigIntegerField(null=True, blank=True)   # fond + IN − OUT (espèces)
    difference = models.BigIntegerField(null=True, blank=True)           # counted − theoretical
    status = models.CharField(max_length=10, choices=SessionStatus.choices, default=SessionStatus.OPEN)

    def __str__(self):
        return f"Session<{self.cash_register_id}:{self.status}>"


class CashOperation(SyncLight):
    """Ledger caisse (ajout seul). ``amount`` positif, ``type`` donne le sens."""

    cash_session = models.ForeignKey(CashSession, on_delete=models.PROTECT, related_name="operations")
    type = models.CharField(max_length=5, choices=OperationType.choices)
    amount = models.BigIntegerField()
    mode = models.CharField(max_length=15, choices=CashMode.choices, default=CashMode.CASH)
    source_type = models.CharField(max_length=20, choices=CashSourceType.choices, null=True, blank=True)
    source_id = models.BigIntegerField(null=True, blank=True)  # lien polymorphe (sans FK)
    operation_date = models.DateTimeField()
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reference = models.CharField(max_length=30, null=True, blank=True)
    note = models.TextField(null=True, blank=True)

    def __str__(self):
        return f"{self.type} {self.amount} {self.mode}"


class CoffreOperation(SyncLight):
    """Ledger coffre (ajout seul). Solde par mode = Σ IN − Σ OUT (jamais négatif, RG-C5)."""

    coffre = models.ForeignKey(Coffre, on_delete=models.PROTECT, related_name="operations")
    type = models.CharField(max_length=5, choices=OperationType.choices)
    amount = models.BigIntegerField()
    mode = models.CharField(max_length=15, choices=CoffreMode.choices, default=CoffreMode.CASH)
    source_type = models.CharField(max_length=20, choices=CoffreSourceType.choices, null=True, blank=True)
    source_id = models.BigIntegerField(null=True, blank=True)
    operation_date = models.DateTimeField()
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reference = models.CharField(max_length=30, null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    reconciled_at = models.DateTimeField(null=True, blank=True)  # rapprochement bancaire (RG-C8)
    bank_reference = models.CharField(max_length=50, null=True, blank=True)

    def __str__(self):
        return f"{self.type} {self.amount} {self.mode}"


class CapitalInjection(SyncFull):
    """Apport de capital (fonds propre ou prêt). Alimente le coffre (CoffreOperation IN, RG-C7).

    ``BANK_LOAN`` : l'échéancier ``LoanInstallment`` (RG-M10) est différé au sprint Prêt/GL.
    """

    class InjectionType(models.TextChoices):
        OWNER_EQUITY = "OWNER_EQUITY", "Fonds propre"
        BANK_LOAN = "BANK_LOAN", "Prêt bancaire"

    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="capital_injections")
    type = models.CharField(max_length=20, choices=InjectionType.choices)
    amount = models.BigIntegerField()
    mode = models.CharField(max_length=15, choices=CoffreMode.choices, default=CoffreMode.CASH)
    source_name = models.CharField(max_length=150, null=True, blank=True)  # bailleur / banque
    reference = models.CharField(max_length=50, null=True, blank=True)
    injection_date = models.DateField()
    loan_principal = models.BigIntegerField(null=True, blank=True)
    interest_rate = models.FloatField(null=True, blank=True)  # taux (double), RG-M10
    duration_months = models.IntegerField(null=True, blank=True)
    first_due_date = models.DateField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    note = models.TextField(null=True, blank=True)

    def __str__(self):
        return f"{self.type} {self.amount}"


class LoanInstallment(SyncFull):
    """Échéance d'un prêt (``CapitalInjection`` de type ``BANK_LOAN``) — RG-M10/C7.

    Montants entiers (Ariary) ; ``Σ principal_amount`` d'un échéancier = ``loan_principal``
    (le dernier terme absorbe l'arrondi). Une échéance ``PENDING`` dépassée passe ``LATE``.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "À échoir"
        PARTIAL = "PARTIAL", "Partiel"
        PAID = "PAID", "Payée"
        LATE = "LATE", "En retard"

    capital_injection = models.ForeignKey(
        CapitalInjection, on_delete=models.CASCADE, related_name="installments"
    )
    installment_number = models.IntegerField()
    due_date = models.DateField()
    principal_amount = models.BigIntegerField(default=0)
    interest_amount = models.BigIntegerField(default=0)
    total_amount = models.BigIntegerField()  # principal + intérêt
    paid_amount = models.BigIntegerField(default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    paid_date = models.DateField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["capital_injection_id", "installment_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["capital_injection", "installment_number"],
                name="unq_installment_injection_number",
            )
        ]

    def __str__(self):
        return f"Échéance<{self.capital_injection_id}:{self.installment_number}>"


class ExpenseCategory(SyncFull):
    """Catégorie de dépense, liée à un compte de charge (classe 6). RG-D1."""

    name = models.CharField(max_length=100)
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="expense_categories")
    gl_account_code = models.CharField(max_length=15, null=True, blank=True)  # FK GlAccount posée au sprint GL
    monthly_budget = models.BigIntegerField(null=True, blank=True)       # RG-D4
    approval_threshold = models.BigIntegerField(null=True, blank=True)   # RG-D3
    is_active = models.BooleanField(default=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.name


class Expense(SyncDocument):
    """Dépense : décaissement caisse ou coffre (RG-D1…D6)."""

    class Source(models.TextChoices):
        CASH_REGISTER = "CASH_REGISTER", "Caisse"
        COFFRE = "COFFRE", "Coffre"
        OFF = "OFF", "Hors caisse"

    class Status(models.TextChoices):
        PENDING = "PENDING", "À valider"
        APPROVED = "APPROVED", "Validée"
        REJECTED = "REJECTED", "Rejetée"
        CANCELLED = "CANCELLED", "Annulée"

    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, related_name="expenses")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, null=True, blank=True, related_name="expenses")
    amount = models.BigIntegerField()
    mode = models.CharField(max_length=15, choices=CashMode.choices, default=CashMode.CASH)
    source = models.CharField(max_length=15, choices=Source.choices)
    cash_session = models.ForeignKey(
        CashSession, on_delete=models.PROTECT, null=True, blank=True, related_name="expenses"
    )
    expense_date = models.DateField()
    justification_photo = models.CharField(max_length=255, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.APPROVED)
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="expenses_created")

    def __str__(self):
        return f"Dépense<{self.amount} {self.category_id}>"


class CreditRepayment(SyncLight):
    """Remboursement d'un crédit client → CashOperation IN (RG-V10). Ledger (ajout seul)."""

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="repayments")
    sale = models.ForeignKey(
        "sales.Sale", on_delete=models.PROTECT, null=True, blank=True, related_name="repayments"
    )  # NULL = remboursement global du client
    amount = models.BigIntegerField()
    mode = models.CharField(max_length=15, choices=CashMode.choices, default=CashMode.CASH)
    cash_session = models.ForeignKey(
        CashSession, on_delete=models.PROTECT, null=True, blank=True, related_name="repayments"
    )
    repayment_date = models.DateTimeField()
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    def __str__(self):
        return f"Remb<{self.customer_id}:{self.amount}>"
