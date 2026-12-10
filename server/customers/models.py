"""Client — vente à crédit / gros (groupe Cashdesk du MCD, §7)."""
from django.db import models

from company.models import Company, User
from core.models import SyncFull


class Customer(SyncFull):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, null=True, blank=True)  # normalisé +261… (RG-V11)
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="customers")
    credit_limit = models.BigIntegerField(null=True, blank=True)  # plafond ; NULL = aucun
    insert_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    insert_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.name
