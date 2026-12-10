"""Notifications (§9). Générées par l'application : stock sous le seuil (RG-S5), écart de
caisse (RG-C6), échéance de prêt proche/dépassée (RG-C7), dépense à valider (RG-D3), demande
de réappro (RG-S8)… ``userId`` NULL = visible par tous les utilisateurs de la société.

Famille **sync documents** (``updatedAt`` posé serveur) : marquer comme lu est une
modification qui remonte à la synchro.
"""
from django.db import models

from company.models import Company, User
from core.models import SyncDocument


class NotificationType(models.TextChoices):
    LOW_STOCK = "LOW_STOCK", "Stock bas"
    LOAN_DUE = "LOAN_DUE", "Échéance de prêt proche"
    LOAN_LATE = "LOAN_LATE", "Échéance de prêt en retard"
    CASH_DIFFERENCE = "CASH_DIFFERENCE", "Écart de caisse"
    EXPENSE_PENDING = "EXPENSE_PENDING", "Dépense à valider"
    REPLENISHMENT_REQUEST = "REPLENISHMENT_REQUEST", "Demande de réappro"
    TRANSFER_SENT = "TRANSFER_SENT", "Transfert envoyé"


class Notification(SyncDocument):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="notifications")
    user = models.ForeignKey(  # NULL = visible par tous les utilisateurs de la société
        User, on_delete=models.CASCADE, null=True, blank=True, related_name="notifications"
    )
    type = models.CharField(max_length=30, choices=NotificationType.choices)
    title = models.CharField(max_length=150, null=True, blank=True)
    message = models.TextField(null=True, blank=True)
    entity_type = models.CharField(max_length=50, null=True, blank=True)  # référence polymorphe
    entity_id = models.BigIntegerField(null=True, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["company", "type", "entity_type", "entity_id"])]

    def __str__(self):
        return f"{self.type}: {self.title}"
