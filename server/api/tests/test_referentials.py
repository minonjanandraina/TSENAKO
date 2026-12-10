"""REST référentiels (§13.1) : rôles, id/uuid, idempotence, concurrence, suppression logique, scope."""
import datetime as dt

import pytest
from django.contrib.auth.models import User as AuthUser

from accounts.models import Account
from catalog.models import Product
from company.models import Company, User


PRICES = {"initPrice": 800, "retailSalesAmount": 1000, "retailPriceMax": 1200, "wholesalePrice": 900}


def _product_payload(product_type, **over):
    data = {"name": "Riz", "code": "P1", "productType": product_type.pk,
            "insertDate": "2026-01-01", "prices": PRICES}
    data.update(over)
    return data


def test_seller_cannot_create_product(seller_client, product_type):
    resp = seller_client.post("/api/v1/products", _product_payload(product_type), format="json")
    assert resp.status_code == 403  # écriture réservée PRO/GER (RG-X6)


def test_owner_creates_product_scoped_to_company(owner_client, owner, product_type):
    resp = owner_client.post("/api/v1/products", _product_payload(product_type), format="json")
    assert resp.status_code == 201
    assert resp.data["name"] == "Riz"
    product = Product.objects.get(pk=resp.data["id"])
    assert product.company_id == owner.company_id  # société imposée par le périmètre


def test_create_is_idempotent_by_uuid(owner_client, product_type):
    import uuid as uuid_lib
    u = str(uuid_lib.uuid4())
    first = owner_client.post("/api/v1/products", _product_payload(product_type, uuid=u), format="json")
    assert first.status_code == 201
    second = owner_client.post("/api/v1/products", _product_payload(product_type, uuid=u, name="Autre"), format="json")
    assert second.status_code == 200  # renvoie l'existant, pas de doublon
    assert Product.objects.filter(uuid=u).count() == 1


def test_lookup_by_id_and_uuid(owner_client, product_type):
    created = owner_client.post("/api/v1/products", _product_payload(product_type), format="json").data
    by_id = owner_client.get(f"/api/v1/products/{created['id']}")
    by_uuid = owner_client.get(f"/api/v1/products/uuid:{created['uuid']}")
    assert by_id.status_code == by_uuid.status_code == 200
    assert by_id.data["uuid"] == by_uuid.data["uuid"] == created["uuid"]


def test_stale_update_is_409(owner_client, product_type):
    created = owner_client.post("/api/v1/products", _product_payload(product_type), format="json").data
    resp = owner_client.put(
        f"/api/v1/products/{created['id']}",
        {"name": "MAJ", "code": "P1", "productType": product_type.pk, "insertDate": "2026-01-01",
         "updatedAt": "2000-01-01T00:00:00+00:00"},
        format="json",
    )
    assert resp.status_code == 409  # updatedAt périmé (§13.1)


def test_delete_is_logical_and_hidden_from_list(owner_client, product_type):
    created = owner_client.post("/api/v1/products", _product_payload(product_type), format="json").data
    assert owner_client.delete(f"/api/v1/products/{created['id']}").status_code == 204
    product = Product.objects.get(pk=created["id"])
    assert product.is_deleted is True                      # non supprimé physiquement (RG-X2)
    listing = owner_client.get("/api/v1/products")
    assert all(r["id"] != created["id"] for r in listing.data["results"])


def test_company_scoping_hides_other_company(owner_client, product_type, roles):
    # Produit d'une autre société → invisible pour cet utilisateur.
    other_owner = User.objects.create()
    other = Company.objects.create(name="Autre", code="C2", owner=other_owner, nif="N", stat="S",
                                   address="x", creation_date=dt.date(2026, 1, 1))
    Product.objects.create(product_type=product_type, company=other, name="X", code="PX",
                           insert_date=dt.date(2026, 1, 1), insert_by=other_owner)
    listing = owner_client.get("/api/v1/products")
    assert listing.data["results"] == []


def test_duplicate_barcode_is_409(owner_client, product_type):
    owner_client.post("/api/v1/products",
                      _product_payload(product_type, code="B1", barcode="12345"), format="json")
    resp = owner_client.post("/api/v1/products",
                             _product_payload(product_type, code="B2", barcode="12345"), format="json")
    # UniqueConstraint (sans validateur DRF) → IntegrityError traduite en 409 (§13.1).
    assert resp.status_code == 409
    assert resp.data["code"] == "CONFLICT"
    assert "barre" in resp.data["message"].lower()  # message spécifique au code-barres


def test_duplicate_product_code_is_409(owner_client, product_type):
    owner_client.post("/api/v1/products", _product_payload(product_type, code="DUP"), format="json")
    resp = owner_client.post("/api/v1/products", _product_payload(product_type, code="DUP"), format="json")
    assert resp.status_code == 409 and resp.data["code"] == "CONFLICT"


def test_cash_registers_and_coffres_are_read_only(owner_client):
    for path in ("/api/v1/cash-registers", "/api/v1/coffres"):
        assert owner_client.get(path).status_code == 200                       # lecture (POS)
        assert owner_client.post(path, {}, format="json").status_code == 405   # pas d'écriture ici


def test_roles_readable_by_all_but_created_with_user_manage(owner_client, seller_client):
    assert seller_client.get("/api/v1/roles").status_code == 200
    assert seller_client.post("/api/v1/roles", {"name": "X"}, format="json").status_code == 403
    assert owner_client.post("/api/v1/roles", {"name": "X"}, format="json").status_code == 201


def test_owner_updates_setting(owner_client):
    resp = owner_client.put("/api/v1/settings/DISCOUNT_MAX_PERCENT", {"value": "15"}, format="json")
    assert resp.status_code == 200 and resp.data["value"] == "15"
    assert owner_client.get("/api/v1/settings").data["DISCOUNT_MAX_PERCENT"] == "15"


def test_owner_creates_user_with_role(owner_client):
    resp = owner_client.post(
        "/api/v1/users", {"email": "Cashier1@Example.com", "roles": ["CAI"]}, format="json",
    )
    assert resp.status_code == 201
    assert resp.data["roles"] == ["CASHIER"] and resp.data["status"] == "PENDING"
    assert AuthUser.objects.filter(username="cashier1@example.com").exists()


def test_seller_cannot_create_user(seller_client):
    resp = seller_client.post("/api/v1/users", {"email": "x@example.com"}, format="json")
    assert resp.status_code == 403


# --- Prix obligatoires à la création, versionnés ensuite (RG-P6, P7, P9) -----

def test_product_creation_requires_prices(owner_client, product_type):
    from catalog.models import ProductParameters
    no_price = _product_payload(product_type)
    no_price.pop("prices")
    resp = owner_client.post("/api/v1/products", no_price, format="json")
    assert resp.status_code == 422 and resp.data["rule"] == "RG-P9"
    missing = _product_payload(product_type, prices={**PRICES, "initPrice": None})
    assert owner_client.post("/api/v1/products", missing, format="json").status_code == 422
    above_max = _product_payload(product_type, prices={**PRICES, "retailSalesAmount": 1500})
    assert owner_client.post("/api/v1/products", above_max, format="json").status_code == 422
    assert not Product.objects.exists() and not ProductParameters.objects.exists()  # rien de créé


def test_product_created_with_its_price_wholesale_optional(owner_client, product_type):
    prices = {k: v for k, v in PRICES.items() if k != "wholesalePrice"}
    resp = owner_client.post("/api/v1/products", _product_payload(product_type, prices=prices),
                             format="json")
    assert resp.status_code == 201, resp.data
    history = owner_client.get(f"/api/v1/products/{resp.data['id']}/prices").data
    assert len(history["results"]) == 1
    current = history["results"][0]
    assert history["current"] == current["id"]
    assert current["retailSalesAmount"] == 1000 and current["wholesalePrice"] is None
    assert current["dateValidFrom"] == dt.date.today().isoformat() and current["isActive"]


def test_price_change_keeps_history_and_applies_to_new_sales(owner_client, product_type):
    from sales.services import resolve_unit_price
    created = owner_client.post("/api/v1/products", _product_payload(product_type), format="json").data
    pid = created["id"]
    today = dt.date.today()
    tomorrow = today + dt.timedelta(days=1)

    # Prix programmé pour demain : aujourd'hui reste à 1000, demain 1100.
    resp = owner_client.post(f"/api/v1/products/{pid}/prices",
                             {**PRICES, "retailSalesAmount": 1100, "effectiveDate": tomorrow.isoformat()},
                             format="json")
    assert resp.status_code == 201, resp.data
    product = Product.objects.get(pk=pid)
    assert resolve_unit_price(product, "retail", today) == 1000
    assert resolve_unit_price(product, "retail", tomorrow) == 1100
    old = [r for r in resp.data["results"] if r["retailSalesAmount"] == 1000][0]
    assert old["dateValidTo"] == today.isoformat()           # version clôturée, conservée

    # Changement immédiat : la version du jour est remplacée, l'historique garde tout.
    now = owner_client.post(f"/api/v1/products/{pid}/prices",
                            {**PRICES, "retailSalesAmount": 950}, format="json").data
    assert resolve_unit_price(product, "retail", today) == 950
    assert len(now["results"]) == 3
    assert owner_client.post(f"/api/v1/products/{pid}/prices",
                             {**PRICES, "effectiveDate": "2000-01-01"}, format="json").status_code == 422


def test_price_change_is_a_write_privilege_and_parameters_read_only(owner_client, seller_client,
                                                                     product_type):
    created = owner_client.post("/api/v1/products", _product_payload(product_type), format="json").data
    assert seller_client.post(f"/api/v1/products/{created['id']}/prices", PRICES,
                              format="json").status_code == 403
    assert seller_client.get(f"/api/v1/products/{created['id']}/prices").status_code == 200
    # Les versions ne se réécrivent pas directement (historique) : écriture via /prices seulement.
    assert owner_client.post("/api/v1/product-parameters", {"product": created["id"], **PRICES},
                             format="json").status_code == 405
