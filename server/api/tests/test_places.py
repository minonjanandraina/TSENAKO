"""Périmètre par lieu (RG-X6, décidé 08/12) : UserStore / UserStorage."""
import importlib

import pytest
from django.apps import apps as django_apps

from cashdesk.models import CashRegister
from places.models import Storage, Store, UserStorage, UserStore

from .conftest import _client, _make_account


@pytest.fixture
def store2(company):
    depot = Storage.objects.create(name="Dépôt 2", code="D2", address="a", level=1, company=company)
    return Store.objects.create(name="PDV 2", code="S2", address="a", default_storage=depot,
                                company=company)


@pytest.fixture
def cashier(company, roles):
    return _make_account(company, "caisse1", "CASHIER", roles)


@pytest.fixture
def agent(company, roles):
    return _make_account(company, "depot1", "STORAGE_AGENT", roles)


def assign(owner_client, account, stores=(), storages=()):
    resp = owner_client.put(f"/api/v1/users/{account.pk}/places",
                            {"storeIds": [s.pk for s in stores], "storageIds": [s.pk for s in storages]},
                            format="json")
    assert resp.status_code == 200, resp.data
    return resp.data


# --- Vendeur / caissier : points de vente ------------------------------------

def test_unassigned_seller_sees_no_place_and_cannot_sell(seller, store, priced_product):
    client = _client(seller)
    me = client.get("/api/v1/auth/me").data
    assert me["stores"] == [] and me["storages"] == []
    resp = client.post("/api/v1/sales", {"storeId": store.pk,
                                         "lines": [{"productId": priced_product.pk, "quantity": 1}]},
                       format="json")
    assert resp.status_code == 403
    assert resp.data["code"] == "PLACE_FORBIDDEN" and resp.data["rule"] == "RG-X6"


def test_seller_works_only_in_assigned_store(owner_client, seller, store, store2, storage, priced_product):
    row = assign(owner_client, seller, stores=[store])
    assert row["storeIds"] == [store.pk]
    client = _client(seller)
    me = client.get("/api/v1/auth/me").data
    assert [s["id"] for s in me["stores"]] == [store.pk]
    # Il voit aussi le dépôt de vente de son point de vente (lecture du stock).
    assert [s["id"] for s in me["storages"]] == [storage.pk]

    mine = client.post("/api/v1/sales", {"storeId": store.pk,
                                         "lines": [{"productId": priced_product.pk, "quantity": 1}]},
                       format="json")
    assert mine.status_code == 201
    other = owner_client.post("/api/v1/sales", {"storeId": store2.pk,
                                                "lines": [{"productId": priced_product.pk, "quantity": 1}]},
                              format="json").data
    listed = [s["id"] for s in client.get("/api/v1/sales").data["results"]]
    assert listed == [mine.data["id"]]
    assert client.get(f"/api/v1/sales/{other['id']}").status_code == 404
    # Action sur une vente d'un autre PDV : jamais exécutée (refus de rôle ou introuvable).
    assert client.post(f"/api/v1/sales/{other['id']}/cancel", {"reason": "x"},
                       format="json").status_code in (403, 404)


def test_cash_session_belongs_to_the_store_of_its_register(owner_client, cashier, store, store2,
                                                           cash_register, funded_coffre):
    """Ouvrir une session = sur un tiroir d'un PDV affecté ; la session appartient à ce PDV."""
    register2 = CashRegister.objects.create(name="Caisse 2", store=store2)
    assign(owner_client, cashier, stores=[store])
    client = _client(cashier)

    registers = [r["id"] for r in client.get("/api/v1/cash-registers").data["results"]]
    assert registers == [cash_register.pk]

    refused = client.post("/api/v1/cash-sessions", {"cashRegisterId": register2.pk,
                                                    "coffreId": funded_coffre.pk, "initialFloat": 0},
                          format="json")
    assert refused.status_code == 403 and refused.data["rule"] == "RG-X6"

    opened = client.post("/api/v1/cash-sessions", {"cashRegisterId": cash_register.pk,
                                                   "coffreId": funded_coffre.pk, "initialFloat": 0},
                         format="json")
    assert opened.status_code == 201
    # Session d'un autre PDV (ouverte par le propriétaire) : invisible pour le caissier.
    owner_client.post("/api/v1/cash-sessions", {"cashRegisterId": register2.pk,
                                                "coffreId": funded_coffre.pk, "initialFloat": 0},
                      format="json")
    listed = [s["id"] for s in client.get("/api/v1/cash-sessions").data["results"]]
    assert listed == [opened.data["id"]]


# --- Agent dépôt : dépôts ----------------------------------------------------

def test_storage_agent_limited_to_assigned_storage(owner_client, agent, storage, store2, priced_product):
    other = store2.default_storage
    assign(owner_client, agent, storages=[storage])
    client = _client(agent)
    assert [s["id"] for s in client.get("/api/v1/storages").data["results"]] == [storage.pk]

    ok = client.post("/api/v1/stock-movements/opening", {"storageId": storage.pk,
                     "productId": priced_product.pk, "quantity": 5, "unitCost": 700}, format="json")
    assert ok.status_code == 201
    refused = client.post("/api/v1/stock-movements/adjustments",
                          {"storageId": other.pk, "productId": priced_product.pk, "direction": "IN",
                           "quantity": 1, "note": "test"}, format="json")
    assert refused.status_code == 403 and refused.data["code"] == "PLACE_FORBIDDEN"
    # Transfert : depuis son dépôt vers un autre est permis ; l'inverse non (RG-X6).
    line = [{"productId": priced_product.pk, "quantity": 1}]
    made = client.post("/api/v1/transfers", {"sourceStorageId": storage.pk,
                       "destinationStorageId": other.pk, "lines": line}, format="json")
    assert made.status_code == 201
    assert client.post(f"/api/v1/transfers/{made.data['id']}/send", {}, format="json").status_code == 200
    assert client.post("/api/v1/transfers", {"sourceStorageId": other.pk,
                       "destinationStorageId": storage.pk, "lines": line},
                       format="json").status_code == 403
    # …et la réception se fait au dépôt destination, hors de son périmètre ici.
    assert client.post(f"/api/v1/transfers/{made.data['id']}/receive", {},
                       format="json").status_code == 403
    stock_storages = {r["storageId"] for r in client.get("/api/v1/stocks").data["results"]}
    assert stock_storages == {storage.pk}


def test_manager_and_owner_are_not_restricted(company, roles, store, store2):
    manager = _make_account(company, "gerant", "MANAGER", roles)
    me = _client(manager).get("/api/v1/auth/me").data
    assert {s["id"] for s in me["stores"]} == {store.pk, store2.pk}


# --- Administration des affectations -----------------------------------------

def test_places_replace_set_with_logical_delete(owner_client, seller, store, store2, company):
    assign(owner_client, seller, stores=[store, store2])
    row = assign(owner_client, seller, stores=[store2])
    assert row["storeIds"] == [store2.pk]
    link = UserStore.objects.get(user=seller.anchor, store=store)
    assert link.is_deleted is True  # RG-X2 : retrait logique, jamais physique
    row = assign(owner_client, seller, stores=[store, store2])
    link.refresh_from_db()
    assert link.is_deleted is False and row["storeIds"] == sorted([store.pk, store2.pk])


def test_places_validation_and_rights(owner_client, seller_client, seller, store, db):
    import datetime as dt
    from company.models import Company, User
    other = Company.objects.create(name="Autre", code="C9", owner=User.objects.create(), nif="N",
                                   stat="S", address="X", creation_date=dt.date(2026, 1, 1))
    foreign = Storage.objects.create(name="X", code="X1", address="a", level=1, company=other)
    resp = owner_client.put(f"/api/v1/users/{seller.pk}/places",
                            {"storeIds": [], "storageIds": [foreign.pk]}, format="json")
    assert resp.status_code == 404 and resp.data["details"]["storageIds"] == [foreign.pk]
    assert owner_client.put(f"/api/v1/users/{seller.pk}/places", {"storeIds": "1"},
                            format="json").status_code == 400
    assert seller_client.put(f"/api/v1/users/{seller.pk}/places", {"storeIds": [store.pk]},
                             format="json").status_code == 403


# --- Migration : les utilisateurs existants gardent leur accès ---------------

def test_data_migration_assigns_existing_limited_users(company, roles, owner, store, store2, storage):
    seller = _make_account(company, "ancien_vendeur", "SELLER", roles)
    agent = _make_account(company, "ancien_depot", "STORAGE_AGENT", roles)
    migration = importlib.import_module("places.migrations.0003_assign_existing_users")
    migration.assign(django_apps, None)
    assert set(UserStore.objects.filter(user=seller.anchor).values_list("store_id", flat=True)) == \
        {store.pk, store2.pk}
    assert set(UserStorage.objects.filter(user=agent.anchor).values_list("storage_id", flat=True)) == \
        {storage.pk, store2.default_storage_id}
    # Le propriétaire n'est pas limité : aucune affectation créée pour lui.
    assert not UserStore.objects.filter(user=owner.anchor).exists()


# --- Synchro : affectations descendantes seulement ---------------------------

def test_device_cannot_push_roles_or_places(store):
    from rest_framework.test import APIClient
    from sync.models import Device
    device = Device.objects.create(device_id="tel-1", store=store)
    client = APIClient()
    headers = {"HTTP_X_DEVICE_KEY": device.key}
    for table in ("UserRole", "UserStore", "CompanySetting"):
        resp = client.post("/api/v1/sync/push", {"deviceId": "tel-1", "table": table, "rows": []},
                           format="json", **headers)
        assert resp.status_code == 403 and resp.data["code"] == "READ_ONLY_TABLE", table
    manifest = client.get("/api/v1/sync/manifest", {"deviceId": "tel-1"}, **headers).data
    flags = {t["name"]: t["push"] for t in manifest["tables"]}
    assert flags["UserStore"] is False and flags["Sale"] is True
    assert manifest["order"].index("UserStore") > manifest["order"].index("Store")
