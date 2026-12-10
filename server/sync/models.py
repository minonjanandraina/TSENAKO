"""Tables **serveur** du protocole de synchro (§11) — non synchronisées elles-mêmes.

``Device`` : registre serveur des appareils mobiles (absent du MCD, §13.13) — applique
« un seul appareil actif par point de vente » (RG-X8) et permet la révocation. ``SyncLog`` :
le serveur journalise chaque lot reçu / envoyé (§832). ``SyncCursor`` et ``DocumentSequence``
restent **locaux à l'appareil** : le serveur ne les stocke pas (le curseur de pull arrive
dans la requête ``/sync/pull``).
"""
import secrets

from django.db import models

from company.models import User
from places.models import Store


def _new_key() -> str:
    return secrets.token_urlsafe(32)


class Device(models.Model):
    """Appareil mobile enregistré (table serveur, non synchronisée). RG-X8."""

    device_id = models.CharField(max_length=50, unique=True)
    store = models.ForeignKey(Store, on_delete=models.PROTECT, null=True, blank=True, related_name="devices")
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    key = models.CharField(max_length=64, default=_new_key)  # jeton d'appareil (auth minimale sync)
    schema_version = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "sync_device"
        constraints = [
            # Un seul appareil actif par point de vente (RG-X8).
            models.UniqueConstraint(
                fields=["store"], condition=models.Q(is_active=True), name="unq_active_device_per_store"
            )
        ]

    def __str__(self):
        return f"Device<{self.device_id}:{'actif' if self.is_active else 'révoqué'}>"


class SyncLog(models.Model):
    """Journal d'un run de synchro (§650). ``uuid`` = id du run (non unique)."""

    class Direction(models.TextChoices):
        PUSH = "PUSH", "Push"
        PULL = "PULL", "Pull"

    uuid = models.CharField(max_length=500, null=True, blank=True)  # id de run, non unique
    device_id = models.CharField(max_length=50)
    direction = models.CharField(max_length=4, choices=Direction.choices)
    table_name = models.CharField(max_length=100)
    rows_sent = models.IntegerField(default=0)
    rows_received = models.IntegerField(default=0)
    rows_failed = models.IntegerField(default=0)
    status = models.CharField(max_length=10, default="OK")  # OK | PARTIAL | ERROR
    error_message = models.TextField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "sync_log"
        ordering = ["-started_at", "-id"]

    def __str__(self):
        return f"{self.direction} {self.table_name} ({self.status})"
