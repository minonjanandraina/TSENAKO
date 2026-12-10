"""Stock et mouvements de stock (§5 des notes).

``StockMovement`` est le ledger (ajout seul) ; ``Stock`` est l'état courant,
recalculable. Toute écriture passe par ``inventory.services`` — jamais directement.
"""
from django.db import models

from catalog.models import Product
from company.models import User
from core.models import SyncDocument, SyncLight, UuidBase
from places.models import Storage


class MovementType(models.TextChoices):
    IN = "IN", "Entrée"
    OUT = "OUT", "Sortie"
    TRANSFER = "TRANSFER", "Transfert"
    ADJUST_IN = "ADJUST_IN", "Ajustement +"
    ADJUST_OUT = "ADJUST_OUT", "Ajustement −"


class SourceType(models.TextChoices):
    SALE = "SALE"
    PURCHASE = "PURCHASE"
    TRANSFER = "TRANSFER"
    MANUAL = "MANUAL"
    SALE_RETURN = "SALE_RETURN"
    PURCHASE_RETURN = "PURCHASE_RETURN"
    COUNT = "COUNT"
    REPLENISHMENT = "REPLENISHMENT"
    OPENING = "OPENING"


class Stock(UuidBase):
    """État courant d'un couple (dépôt, produit). Jamais synchronisé comme vérité :
    recalculé côté serveur depuis les mouvements. ``quantity = Σ(IN+ADJUST_IN) − Σ(OUT+ADJUST_OUT)``."""

    storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="stocks")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stocks")
    quantity = models.FloatField(default=0.0)
    avg_cost = models.FloatField(default=0.0)  # CMUP courant (RG-S9)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["storage", "product"], name="unq_stock_storage_product")
        ]

    def __str__(self):
        return f"Stock<{self.storage_id},{self.product_id}>={self.quantity}"


class StockMovement(SyncLight):
    """Historique des mouvements (ledger, ajout seul). ``quantity`` toujours positif,
    le ``type`` donne le sens. ``source_type`` + ``source_id`` = lien polymorphe vers le document."""

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="movements")
    storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="movements")
    type = models.CharField(max_length=20, choices=MovementType.choices)
    quantity = models.FloatField()
    unit_cost = models.FloatField(null=True, blank=True)  # prix d'achat (IN) / CMUP du moment (OUT)
    source_storage = models.ForeignKey(
        Storage, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    destination_storage = models.ForeignKey(
        Storage, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    source_type = models.CharField(max_length=20, choices=SourceType.choices, null=True, blank=True)
    source_id = models.BigIntegerField(null=True, blank=True)  # référence polymorphe (sans FK)
    movement_date = models.DateField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reference = models.CharField(max_length=15, null=True, blank=True)
    note = models.TextField(null=True, blank=True)

    def __str__(self):
        return f"{self.type} {self.quantity} <{self.product_id}@{self.storage_id}>"


class StockCount(SyncDocument):
    """Inventaire physique d'un dépôt (§5bis). Document à statut (RG-S6).

    À la validation, la quantité théorique de chaque ligne est **relue** depuis ``Stock``
    (les ventes faites pendant le comptage sont prises en compte) ; chaque écart génère un
    mouvement d'ajustement ``COUNT`` dans la transaction de validation.
    """

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        VALIDATED = "VALIDATED", "Validé"
        CANCELLED = "CANCELLED", "Annulé"

    storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="stock_counts")
    reference = models.CharField(max_length=30, null=True, blank=True)  # posée à la validation
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    count_date = models.DateField()
    note = models.TextField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="stock_counts_created")
    validated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    validated_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.reference or f"StockCount<{self.uuid}>"


class StockCountLine(SyncLight):
    """Ligne d'inventaire. ``theoretical_qty`` est figé **à la validation** (RG-S6)."""

    stock_count = models.ForeignKey(StockCount, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="count_lines")
    theoretical_qty = models.FloatField(null=True, blank=True)  # Stock.quantity relu à la validation
    counted_qty = models.FloatField()
    difference = models.FloatField(null=True, blank=True)       # counted − theoretical, posé à la validation

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["stock_count", "product"], name="unq_countline_count_product")
        ]

    def __str__(self):
        return f"{self.product_id}: {self.counted_qty}"


class ReplenishmentRequest(SyncDocument):
    """Demande de réappro inter-dépôts (§5bis). Satisfaite par un transfert (RG-S4/S8).

    ``supplier_storage`` fournit ``requester_storage`` (en général son parent). La quantité
    approuvée ne peut dépasser le stock disponible du dépôt fournisseur.
    """

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        REQUESTED = "REQUESTED", "Demandé"
        APPROVED = "APPROVED", "Approuvé"
        REJECTED = "REJECTED", "Rejeté"
        FULFILLED = "FULFILLED", "Satisfait"
        CANCELLED = "CANCELLED", "Annulé"

    requester_storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="replenishment_requests")
    supplier_storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="replenishment_supplies")
    reference = models.CharField(max_length=30, null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    request_date = models.DateField()
    note = models.TextField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="replenishments_created")
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.reference or f"ReplenishmentRequest<{self.uuid}>"


class Transfer(SyncDocument):
    """Transfert entre dépôts (document à statut, décidé le 10/12) : RG-S4, RG-S10.

    Cycle ``PREPARATION → SENT → RECEIVED`` (ou ``CANCELLED`` tant que non envoyé).
    - À l'envoi : sortie ``TRANSFER`` au dépôt source, au CMUP du moment (figé sur la ligne).
    - À la réception : entrée ``TRANSFER`` au dépôt destination au coût figé ; l'écart
      ``envoyé − reçu`` est une **perte en transit** (``ADJUST_OUT`` motivé, RG-S7).
    Entre les deux, la marchandise est « en transit » : elle n'est dans aucun dépôt.
    Peut naître d'une demande de réappro satisfaite (``replenishment_request``).
    """

    class Status(models.TextChoices):
        PREPARATION = "PREPARATION", "En préparation"
        SENT = "SENT", "Envoyé"
        RECEIVED = "RECEIVED", "Reçu"
        CANCELLED = "CANCELLED", "Annulé"

    source_storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="transfers_out")
    destination_storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="transfers_in")
    replenishment_request = models.ForeignKey(
        ReplenishmentRequest, on_delete=models.PROTECT, null=True, blank=True, related_name="transfers"
    )
    reference = models.CharField(max_length=30, null=True, blank=True)  # posée à l'envoi
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PREPARATION)
    transfer_date = models.DateField()
    note = models.TextField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="transfers_created")
    sent_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sent_at = models.DateTimeField(null=True, blank=True)
    received_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    received_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.reference or f"Transfer<{self.uuid}>"


class TransferLine(SyncLight):
    """Ligne de transfert. ``unit_cost`` = CMUP source figé à l'envoi ;
    ``quantity_received`` ≤ ``quantity_sent``, NULL tant que non reçu (RG-S10)."""

    transfer = models.ForeignKey(Transfer, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="transfer_lines")
    quantity_sent = models.FloatField()
    quantity_received = models.FloatField(null=True, blank=True)
    unit_cost = models.FloatField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["transfer", "product"], name="unq_transferline_transfer_product")
        ]

    def __str__(self):
        return f"{self.product_id}: {self.quantity_sent}"


class ReplenishmentRequestLine(SyncLight):
    request = models.ForeignKey(ReplenishmentRequest, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="replenishment_lines")
    quantity_requested = models.FloatField()
    quantity_approved = models.FloatField(null=True, blank=True)  # NULL tant que non traité

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["request", "product"], name="unq_replenline_request_product")
        ]

    def __str__(self):
        return f"{self.product_id}: {self.quantity_requested}"
