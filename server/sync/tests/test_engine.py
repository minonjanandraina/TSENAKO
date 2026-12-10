"""Moteur de synchro : identité par uuid, idempotence, FK par uuid, pull incrémental, conflits."""
import datetime as dt
import uuid as uuid_lib

import pytest
from django.utils import timezone

from catalog.models import Product, ProductType
from customers.models import Customer
from inventory.models import MovementType, StockMovement
from sync import engine


def _u():
    return str(uuid_lib.uuid4())


# --- Création & idempotence (RG-X12) -----------------------------------------

def test_create_referential_assigns_server_pk(db):
    u = _u()
    res = engine.push_rows("ProductType", [{"uuid": u, "name": "Boissons", "code": "BOI"}])
    assert u in res["mappings"]
    pk = res["mappings"][u]
    assert ProductType.objects.get(uuid=u).pk == pk


def test_push_is_idempotent_by_uuid(db):
    u = _u()
    row = {"uuid": u, "name": "Boissons", "code": "BOI"}
    first = engine.push_rows("ProductType", [row])["mappings"][u]
    second = engine.push_rows("ProductType", [row])["mappings"][u]
    assert first == second
    assert ProductType.objects.filter(uuid=u).count() == 1


def test_fk_resolved_by_uuid(company, product_type, user):
    # Le client exprime les FK par l'uuid de la ligne visée, jamais par un PK (RG-X12).
    u = _u()
    res = engine.push_rows("Product", [{
        "uuid": u, "name": "Lait", "code": "P9", "insert_date": "2026-01-01",
        "company_uuid": str(company.uuid), "product_type_uuid": str(product_type.uuid),
        "insert_by_uuid": str(user.uuid),
    }])
    assert u in res["mappings"]
    created = Product.objects.get(uuid=u)
    assert created.company_id == company.pk          # résolu vers le PK serveur
    assert created.product_type_id == product_type.pk


def test_missing_parent_is_rejected(db):
    res = engine.push_rows("Product", [{
        "uuid": _u(), "name": "X", "code": "PX", "insert_date": "2026-01-01",
        "company_uuid": _u(), "product_type_uuid": _u(),  # parents inexistants
    }])
    assert res["mappings"] == {}
    assert len(res["rejected"]) == 1 and "introuvable" in res["rejected"][0]["reason"]


def test_row_without_uuid_is_rejected(db):
    res = engine.push_rows("ProductType", [{"name": "Sans uuid", "code": "NUL"}])
    assert res["rejected"][0]["reason"] == "uuid manquant"


# --- Ledgers : ajout seul, jamais de conflit (RG-X3) -------------------------

def test_ledger_push_is_add_only_idempotent(product, storage, user):
    u = _u()
    row = {
        "uuid": u, "type": MovementType.IN, "quantity": 5.0, "unit_cost": 100.0,
        "source_type": "OPENING", "movement_date": "2026-01-02",
        "product_uuid": str(product.uuid), "storage_uuid": str(storage.uuid),
    }
    engine.push_rows("StockMovement", [row])
    engine.push_rows("StockMovement", [row])  # rejoué
    assert StockMovement.objects.filter(uuid=u).count() == 1


# --- Pull incrémental (RG-X12) -----------------------------------------------

def test_pull_light_is_incremental_by_id(product, storage):
    for i in range(3):
        StockMovement.objects.create(
            product=product, storage=storage, type=MovementType.IN, quantity=i + 1,
        )
    first = engine.pull_rows("StockMovement", since_id=0, limit=2)
    assert len(first["rows"]) == 2 and first["hasMore"] is True
    nxt = first["cursor"]["sinceId"]
    second = engine.pull_rows("StockMovement", since_id=nxt, limit=2)
    assert len(second["rows"]) == 1 and second["hasMore"] is False


def test_pull_emits_fk_as_id_and_uuid(product, storage):
    StockMovement.objects.create(product=product, storage=storage, type=MovementType.IN, quantity=1)
    row = engine.pull_rows("StockMovement", since_id=0)["rows"][0]
    assert row["product_id"] == product.pk
    assert row["product_uuid"] == str(product.uuid)


def test_pull_document_is_incremental_by_updated_at(company):
    # updatedAt contrôlés explicitement (bypass auto_now) pour un test déterministe.
    t1 = timezone.now() - dt.timedelta(minutes=2)
    t2 = timezone.now() - dt.timedelta(minutes=1)
    a = Customer.objects.create(name="A", company=company)
    b = Customer.objects.create(name="B", company=company)
    Customer.objects.filter(pk=a.pk).update(updated_at=t1)
    Customer.objects.filter(pk=b.pk).update(updated_at=t2)
    after = engine.pull_rows("Customer", since_updated_at=t1.isoformat())
    names = [r["name"] for r in after["rows"]]
    assert names == ["B"]  # A (== curseur) exclu, B (> curseur) inclus


# --- Conflits (RG-X9) ---------------------------------------------------------

def _stale_base(instance):
    return (instance.updated_at - dt.timedelta(seconds=1)).isoformat()


def test_conflict_ask_reports_without_applying(company):
    c = Customer.objects.create(name="Origine", company=company)
    res = engine.push_rows(
        "Customer",
        [{"uuid": str(c.uuid), "name": "Appareil", "base_updated_at": _stale_base(c),
          "company_uuid": str(company.uuid)}],
        company=company, resolution="ASK",
    )
    assert res["conflicts"] and res["conflicts"][0]["resolution"] == "ASK"
    c.refresh_from_db()
    assert c.name == "Origine"  # non écrasé


def test_conflict_device_wins_overwrites(company):
    c = Customer.objects.create(name="Origine", company=company)
    engine.push_rows(
        "Customer",
        [{"uuid": str(c.uuid), "name": "Appareil", "base_updated_at": _stale_base(c),
          "company_uuid": str(company.uuid)}],
        company=company, resolution="DEVICE_WINS",
    )
    c.refresh_from_db()
    assert c.name == "Appareil"


def test_conflict_server_wins_keeps_server(company):
    c = Customer.objects.create(name="Origine", company=company)
    res = engine.push_rows(
        "Customer",
        [{"uuid": str(c.uuid), "name": "Appareil", "base_updated_at": _stale_base(c),
          "company_uuid": str(company.uuid)}],
        company=company, resolution="SERVER_WINS",
    )
    assert res["conflicts"][0]["resolution"] == "SERVER_WINS"
    c.refresh_from_db()
    assert c.name == "Origine"


def test_update_without_server_change_is_applied(company):
    c = Customer.objects.create(name="Origine", company=company)
    engine.push_rows(
        "Customer",
        [{"uuid": str(c.uuid), "name": "Corrigé", "base_updated_at": c.updated_at.isoformat(),
          "company_uuid": str(company.uuid)}],
        company=company,
    )
    c.refresh_from_db()
    assert c.name == "Corrigé"  # serveur inchangé depuis la base → mise à jour acceptée
