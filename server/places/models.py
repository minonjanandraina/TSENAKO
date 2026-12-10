"""Lieux : dépôts hiérarchiques (``Storage``) et points de vente (``Store``) (§4 des notes)."""
from django.db import models

from company.models import Company, User
from core.models import SyncFull


class Storage(SyncFull):
    """Dépôt. ``level`` = étage dans la chaîne de distribution ; ``parent`` = dépôt qui l'alimente.
    Règle applicative (non MCD) : parent.level > enfant.level, pas de cycle."""

    name = models.CharField(max_length=100)
    code = models.CharField(max_length=10)
    address = models.CharField(max_length=100)
    level = models.SmallIntegerField()
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="storages")
    insert_date = models.DateField(null=True, blank=True)
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="unq_storage_company_code")
        ]

    def __str__(self):
        return f"{self.code} — {self.name}"


class Store(SyncFull):
    """Point de vente. Vend depuis un seul dépôt (``default_storage``, en général level 1)."""

    name = models.CharField(max_length=100)
    code = models.CharField(max_length=10)
    address = models.CharField(max_length=100)
    default_storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="stores")
    company = models.ForeignKey(Company, on_delete=models.PROTECT, null=True, blank=True, related_name="stores")
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"{self.code} — {self.name}"


class UserStore(SyncFull):
    """Affectation d'un utilisateur à un point de vente (RG-X6). Groupe Security du MCD.

    Vendeur et caissier n'opèrent que dans leurs points de vente ; retirer une affectation =
    suppression logique (``is_deleted``, RG-X2)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="store_links")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="user_links")
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "store"], name="unq_userstore_user_store")]


class UserStorage(SyncFull):
    """Affectation d'un utilisateur à un dépôt (RG-X6). Groupe Security du MCD.

    Agent dépôt et agent d'approvisionnement n'opèrent que sur leurs dépôts."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="storage_links")
    storage = models.ForeignKey(Storage, on_delete=models.PROTECT, related_name="user_links")
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "storage"], name="unq_userstorage_user_storage")
        ]
