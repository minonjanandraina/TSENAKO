"""Catalogue : types de produits, produits, paramètres de prix (§3 des notes)."""
from django.db import models

from company.models import Company, User
from core.models import SyncFull


class ProductType(SyncFull):
    """Catégorie hiérarchique (``parent`` auto-référent), **propre à une société** : chaque
    entreprise a sa liste (multi-sociétés, décidé le 29/12)."""

    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="product_types")
    name = models.CharField(max_length=100, null=True, blank=True)
    code = models.CharField(max_length=10, null=True, blank=True)
    insert_date = models.DateField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")

    def __str__(self):
        return self.name or self.code or f"ProductType<{self.pk}>"


class Product(SyncFull):
    UNIT_CHOICES = [("PIECE", "Pièce"), ("KG", "Kilogramme"), ("M", "Mètre"), ("L", "Litre")]

    product_type = models.ForeignKey(ProductType, on_delete=models.PROTECT, related_name="products")
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="products")
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=10)
    unit = models.CharField(max_length=20, default="PIECE")
    insert_date = models.DateField()
    insert_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    barcode = models.CharField(max_length=50, null=True, blank=True)
    photo = models.CharField(max_length=255, null=True, blank=True)  # facultatif (RG-P8)
    min_stock = models.FloatField(null=True, blank=True)  # seuil LOW_STOCK ; NULL = pas d'alerte

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="unq_product_company_code"),
            models.UniqueConstraint(
                fields=["company", "barcode"],
                condition=models.Q(barcode__isnull=False),
                name="unq_product_company_barcode",
            ),
        ]

    def __str__(self):
        return f"{self.code} — {self.name}"


class ProductParameters(SyncFull):
    """Prix d'un produit, par période de validité (§3). Le prix courant vit ici, pas dans Product."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="parameters")
    init_price = models.FloatField(null=True, blank=True)  # prix d'achat de référence (double)
    retail_sales_amount = models.BigIntegerField(null=True, blank=True)  # prix détail
    retail_price_max = models.BigIntegerField()  # §10 : typo MCD 'retailPrice_max_prince' corrigée
    wholesale_price = models.BigIntegerField(null=True, blank=True)  # prix de gros (NULL = pas de gros)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)
    date_valid_from = models.DateField(null=True, blank=True)
    date_valid_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"Prix<{self.product_id}> {self.retail_sales_amount}"
