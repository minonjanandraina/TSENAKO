"""Modèles abstraits : les 3 familles de colonnes de synchronisation (§1 des notes).

Toutes les tables synchronisées héritent de l'une de ces bases. L'identité
inter-systèmes est l'``uuid`` (jamais le PK entier, local à chaque base — §11).
"""
import uuid as uuid_lib

from django.db import models


class UuidBase(models.Model):
    """Colonnes communes à toute table synchronisée : ``uuid`` + ``syncedAt``."""

    uuid = models.UUIDField(default=uuid_lib.uuid4, unique=True, editable=False)
    synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True


class SyncFull(UuidBase):
    """Sync complète — référentiels modifiables (+ ``updatedAt`` + ``isDeleted``)."""

    updated_at = models.DateTimeField(auto_now=True)
    is_deleted = models.BooleanField(default=False)

    class Meta:
        abstract = True


class SyncLight(UuidBase):
    """Sync légère — ledgers / lignes / paiements en ajout seul (jamais modifiés)."""

    class Meta:
        abstract = True


class SyncDocument(UuidBase):
    """Sync documents — documents à statut modifiables (``updatedAt`` posé serveur)."""

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class DocumentSequence(models.Model):
    """Compteur de numérotation (§9) — **local, jamais synchronisé** (pas d'``uuid``).

    Numéro attribué à la validation, jamais réutilisé. Unicité par (appareil, type).
    Comme il n'y a qu'un appareil par point de vente, la numérotation est sans trou
    par point de vente (RG-X10).
    """

    device_id = models.CharField(max_length=50)
    doc_type = models.CharField(max_length=10)
    last_number = models.IntegerField(default=0)

    class Meta:
        db_table = "document_sequence"
        constraints = [
            models.UniqueConstraint(fields=["device_id", "doc_type"], name="unq_docseq_device_type")
        ]

    def __str__(self):
        return f"{self.doc_type}@{self.device_id}={self.last_number}"
