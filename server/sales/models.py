"""Ventes (§6 des notes). ``Sale`` = document à statut ; ``SaleLine`` = ligne (ledger léger)."""
from django.db import models

from catalog.models import Product
from company.models import User
from core.models import SyncDocument, SyncLight
from customers.models import Customer
from places.models import Storage, Store


class SaleStatus(models.TextChoices):
    INIT = "init", "Initiée"
    PAID = "paid", "Payée"
    BOOKED = "booked", "Livrée"
    CANCELLED = "cancelled", "Annulée"


class SaleType(models.TextChoices):
    RETAIL = "retail", "Détail"
    WHOLESALE = "wholesale", "Gros"


class PaymentType(models.TextChoices):
    CASH = "CASH", "Comptant"
    CREDIT = "CREDIT", "Crédit"
    MIXED = "MIXED", "Mixte"


class Sale(SyncDocument):
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="sales")
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="sales"
    )
    sale_date = models.DateField()
    total_amount = models.BigIntegerField(default=0)
    reference = models.CharField(max_length=15, null=True, blank=True)  # posée au passage en paid
    status = models.CharField(max_length=15, choices=SaleStatus.choices, default=SaleStatus.INIT)
    type = models.CharField(max_length=20, choices=SaleType.choices, default=SaleType.RETAIL)
    payment_type = models.CharField(max_length=12, choices=PaymentType.choices, null=True, blank=True)
    paid_amount = models.BigIntegerField(default=0)
    discount_amount = models.BigIntegerField(default=0)  # remise globale
    insert_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="sales_created")  # vendeur
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")  # caisse
    finalised_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")  # dépôt
    cancelled_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    cash_session = models.ForeignKey(  # session qui encaisse la vente (RG-V4), posée en paid
        "cashdesk.CashSession", on_delete=models.PROTECT, null=True, blank=True, related_name="sales"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["store", "reference"],
                condition=models.Q(reference__isnull=False),
                name="unq_sale_store_reference",
            )
        ]

    def __str__(self):
        return self.reference or f"Sale<{self.uuid}>"


class SaleLine(SyncLight):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sale_lines")
    quantity = models.FloatField()
    unit_price = models.BigIntegerField()  # prix figé depuis ProductParameters (RG-V2)
    line_amount = models.BigIntegerField()
    discount_amount = models.BigIntegerField(default=0)
    unit_cost = models.FloatField(null=True, blank=True)  # CMUP figé à la livraison (RG-S9, M6)

    def __str__(self):
        return f"{self.quantity}×{self.product_id} @{self.unit_price}"


class RefundMode(models.TextChoices):
    CASH = "CASH", "Espèces"
    MOBILE_MONEY = "MOBILE_MONEY", "Mobile money"
    CREDIT_NOTE = "CREDIT_NOTE", "Avoir"


class SaleReturn(SyncDocument):
    """Retour client / avoir (§6, RG-V9/M8). Document à statut.

    À la validation : remise en stock (``SALE_RETURN`` IN au coût figé), puis remboursement
    espèces/mobile (``CashOperation`` OUT) **ou** avoir (``CREDIT_NOTE``) qui réduit l'encours
    du client. Les montants reprennent le prix de la vente d'origine, au prorata (RG-M8).
    """

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        VALIDATED = "VALIDATED", "Validé"
        CANCELLED = "CANCELLED", "Annulé"

    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="returns")
    storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="sale_returns")
    reference = models.CharField(max_length=30, null=True, blank=True)  # posée à la validation
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    return_date = models.DateField()
    reason = models.TextField(null=True, blank=True)
    total_amount = models.BigIntegerField(default=0)
    refund_mode = models.CharField(max_length=15, choices=RefundMode.choices, default=RefundMode.CASH)
    cash_session = models.ForeignKey(
        "cashdesk.CashSession", on_delete=models.PROTECT, null=True, blank=True, related_name="sale_returns"
    )
    insert_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="sale_returns_created")
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    def __str__(self):
        return self.reference or f"SaleReturn<{self.uuid}>"


class SaleReturnLine(SyncLight):
    sale_return = models.ForeignKey(SaleReturn, on_delete=models.CASCADE, related_name="lines")
    sale_line = models.ForeignKey(SaleLine, on_delete=models.PROTECT, related_name="return_lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sale_return_lines")
    quantity = models.FloatField()
    unit_price = models.BigIntegerField()
    line_amount = models.BigIntegerField()

    def __str__(self):
        return f"{self.quantity}×{self.product_id}"
