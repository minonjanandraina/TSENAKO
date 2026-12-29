"""Endpoints HTTP : enregistrement d'appareil, auth minimale, manifest, push, pull."""
import uuid as uuid_lib

import pytest
from rest_framework.test import APIClient

from catalog.models import ProductType
from sync.models import Device


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def device(store):
    return Device.objects.create(device_id="phone-1", store=store)


# Enregistrement d'appareil (POST /devices, authentifié PRO) : voir api/tests/test_admin.py.


def test_manifest_requires_device_key(client):
    resp = client.get("/api/v1/sync/manifest", {"deviceId": "phone-1"})
    assert resp.status_code == 401


def test_manifest_lists_tables_in_order(client, device):
    resp = client.get(
        "/api/v1/sync/manifest", {"deviceId": device.device_id},
        HTTP_X_DEVICE_KEY=device.key,
    )
    assert resp.status_code == 200
    assert resp.data["order"][0] == "User"           # parents avant enfants
    assert "SaleLine" in resp.data["order"]


def test_push_then_pull_roundtrip(client, device):
    u = str(uuid_lib.uuid4())
    push = client.post(
        "/api/v1/sync/push",
        {"deviceId": device.device_id, "table": "ProductType",
         "rows": [{"uuid": u, "name": "Boissons", "code": "BOI",
                   "company_uuid": str(device.store.company.uuid)}]},
        format="json", HTTP_X_DEVICE_KEY=device.key,
    )
    assert push.status_code == 200
    pk = push.data["mappings"][u]
    assert ProductType.objects.get(pk=pk).name == "Boissons"

    pull = client.get(
        "/api/v1/sync/pull", {"deviceId": device.device_id, "table": "ProductType"},
        HTTP_X_DEVICE_KEY=device.key,
    )
    assert pull.status_code == 200
    assert any(r["uuid"] == u for r in pull.data["rows"])


def test_push_unknown_table_is_400(client, device):
    resp = client.post(
        "/api/v1/sync/push",
        {"deviceId": device.device_id, "table": "Stock", "rows": []},
        format="json", HTTP_X_DEVICE_KEY=device.key,
    )
    assert resp.status_code == 400  # Stock n'est jamais synchronisé (§11.5)
