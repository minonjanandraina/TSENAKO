"""Achats fournisseur (§6bis, §12.5 des notes).

Cycle : ``DRAFT → ORDERED → PURCHASED → LABELED → DELIVERED → RECEIVED`` (ou ``CANCELLED``),
une date par étape (RG-A1). Pas de livraison partielle (RG-A2). Le stock n'entre qu'à
``RECEIVED`` (RG-A3). ``Purchase`` / ``PurchaseReturn`` = documents à statut ; ``PurchaseLine``,
``SupplierPayment``, ``PurchaseReturnLine`` = lignes/ledgers (ajout seul).
"""
from django.db import models

from catalog.models import Product
from company.models import Company, User
from core.models import SyncDocument, SyncFull, SyncLight
from places.models import Storage


class PurchaseStatus(models.TextChoices):
    DRAFT = "DRAFT", "Brouillon"
    ORDERED = "ORDERED", "Commandé"
    PURCHASED = "PURCHASED", "Acheté"
    LABELED = "LABELED", "Étiqueté"
    DELIVERED = "DELIVERED", "Livré"
    RECEIVED = "RECEIVED", "Réceptionné"
    CANCELLED = "CANCELLED", "Annulé"


class PaymentMode(models.TextChoices):
    CASH = "CASH", "Espèces"
    MOBILE_MONEY = "MOBILE_MONEY", "Mobile money"
    BANK = "BANK", "Banque"


class Supplier(SyncFull):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, null=True, blank=True)
    address = models.CharField(max_length=100, null=True, blank=True)
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="suppliers")
    is_active = models.BooleanField(default=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.name


class Purchase(SyncDocument):
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchases")
    storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="purchases")  # dépôt destinataire
    reference = models.CharField(max_length=30, null=True, blank=True)  # posée à la commande (RG-X10)
    status = models.CharField(max_length=15, choices=PurchaseStatus.choices, default=PurchaseStatus.DRAFT)
    order_date = models.DateField(null=True, blank=True)
    purchased_date = models.DateField(null=True, blank=True)
    labeled_date = models.DateField(null=True, blank=True)
    delivered_date = models.DateField(null=True, blank=True)
    received_date = models.DateField(null=True, blank=True)
    total_amount = models.BigIntegerField(default=0)
    insert_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="purchases_created")  # agent d'appro
    received_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancelled_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(null=True, blank=True)
    note = models.TextField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["storage", "reference"],
                condition=models.Q(reference__isnull=False),
                name="unq_purchase_storage_reference",
            )
        ]

    def __str__(self):
        return self.reference or f"Purchase<{self.uuid}>"


class PurchaseLine(SyncLight):
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="purchase_lines")
    quantity_ordered = models.FloatField()
    quantity_received = models.FloatField(null=True, blank=True)  # NULL tant que non reçu (RG-A4)
    unit_price = models.FloatField()  # prix d'achat figé, double (RG-A8, M7)
    line_amount = models.BigIntegerField()

    def __str__(self):
        return f"{self.quantity_ordered}×{self.product_id} @{self.unit_price}"


class SupplierPayment(SyncLight):
    """Paiement total, partiel ou acompte → CoffreOperation OUT (RG-A6). Ledger (ajout seul)."""

    purchase = models.ForeignKey(Purchase, on_delete=models.PROTECT, related_name="payments")
    amount = models.BigIntegerField()
    mode = models.CharField(max_length=15, choices=PaymentMode.choices, default=PaymentMode.CASH)
    payment_date = models.DateField()
    reference = models.CharField(max_length=30, null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    def __str__(self):
        return f"Paiement<{self.purchase_id}:{self.amount}>"


class PurchaseReturn(SyncDocument):
    """Retour fournisseur : sortie de stock à la validation, la dette diminue (RG-A7)."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        VALIDATED = "VALIDATED", "Validé"
        CANCELLED = "CANCELLED", "Annulé"

    purchase = models.ForeignKey(Purchase, on_delete=models.PROTECT, related_name="returns")
    storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="purchase_returns")  # dépôt d'où sort la marchandise
    reference = models.CharField(max_length=30, null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    return_date = models.DateField()
    reason = models.TextField(null=True, blank=True)
    total_amount = models.BigIntegerField(default=0)
    insert_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="purchase_returns_created")

    def __str__(self):
        return self.reference or f"PurchaseReturn<{self.uuid}>"


class PurchaseReturnLine(SyncLight):
    purchase_return = models.ForeignKey(PurchaseReturn, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="purchase_return_lines")
    quantity = models.FloatField()
    unit_price = models.FloatField(null=True, blank=True)
    line_amount = models.BigIntegerField()

    def __str__(self):
        return f"{self.quantity}×{self.product_id}"
