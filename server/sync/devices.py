"""Enregistrement et authentification des appareils (§13.2, RG-X8).

Un seul appareil **actif** par point de vente. L'authentification de synchro est minimale
(``deviceId`` + clé d'appareil) ; l'authentification utilisateur JWT complète (``/auth/token``)
relève du sprint API/backoffice.
"""
from __future__ import annotations

from django.db import transaction

from .models import Device, _new_key


class DeviceError(ValueError):
    pass


@transaction.atomic
def register_device(*, device_id: str, store=None, user=None, schema_version: int = 1) -> Device:
    """Enregistre un appareil. Idempotent par ``device_id`` ; refuse un 2e actif par PDV (RG-X8)."""
    existing = Device.objects.select_for_update().filter(device_id=device_id).first()
    if existing is not None and existing.is_active:
        return existing  # déjà enregistré (idempotent)

    if store is not None and Device.objects.filter(store=store, is_active=True).exclude(
        device_id=device_id
    ).exists():
        raise DeviceError(f"le point de vente {store.pk} a déjà un appareil actif (RG-X8)")

    if existing is not None:  # réactivation d'un appareil révoqué
        existing.is_active = True
        existing.store = store
        existing.user = user
        existing.schema_version = schema_version
        # Nouvelle clé : celle d'avant la révocation (téléphone perdu) ne doit plus servir.
        existing.key = _new_key()
        existing.save(update_fields=["is_active", "store", "user", "schema_version", "key"])
        return existing

    return Device.objects.create(
        device_id=device_id, store=store, user=user, schema_version=schema_version
    )


@transaction.atomic
def revoke_device(device: Device) -> Device:
    """Révoque un appareil (perdu / remplacé). Libère le point de vente (RG-X8)."""
    device.is_active = False
    device.save(update_fields=["is_active"])
    return device


def authenticate(device_id: str, key: str) -> Device | None:
    """Appareil actif dont la clé correspond, sinon ``None``."""
    if not device_id or not key:
        return None
    return Device.objects.filter(device_id=device_id, key=key, is_active=True).first()
