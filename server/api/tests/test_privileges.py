"""Rôles personnalisés et privilèges (RG-X6, point B tranché le 10/12)."""
import pytest

from accounts.privileges import ALL, DEFAULT_ROLES

from .conftest import _client, _make_account


@pytest.fixture
def cashier(company, roles):
    return _make_account(company, "caisse", "CASHIER", roles)


@pytest.fixture
def manager(company, roles):
    return _make_account(company, "gerant", "MANAGER", roles)


def test_catalog_and_me_expose_privileges(owner_client, seller_client):
    catalog = owner_client.get("/api/v1/privileges").data["privileges"]
    assert {p["code"] for p in catalog} == ALL
    assert set(owner_client.get("/api/v1/auth/me").data["privileges"]) == ALL
    assert seller_client.get("/api/v1/auth/me").data["privileges"] == ["customer.manage", "sale.create"]


def test_default_roles_keep_former_matrix(roles):
    by_code = {code: privs for code, _, privs in DEFAULT_ROLES}
    assert "user.manage" not in by_code["MANAGER"] and "place.all" in by_code["MANAGER"]
    assert roles["OWNER"].is_system is True


def test_custom_role_grants_exactly_its_privileges(owner_client, company, roles, cashier, store,
                                                   priced_product):
    from places.models import UserStore
    UserStore.objects.create(user=cashier.anchor, store=store)
    # Rôle « Caisse sans encaissement » : vend, mais n'encaisse pas.
    created = owner_client.post("/api/v1/roles", {"name": "Caisse soir",
                                                  "privileges": ["sale.create"]}, format="json")
    assert created.status_code == 201 and created.data["code"] == "CAISSE_SOIR"
    owner_client.delete(f"/api/v1/users/{cashier.pk}/roles/{roles['CASHIER'].pk}")
    owner_client.post(f"/api/v1/users/{cashier.pk}/roles", {"roleId": created.data["id"]}, format="json")

    client = _client(cashier)
    sale = client.post("/api/v1/sales", {"storeId": store.pk, "lines": [
        {"productId": priced_product.pk, "quantity": 1}]}, format="json")
    assert sale.status_code == 201
    pay = client.post(f"/api/v1/sales/{sale.data['id']}/pay", {"paymentType": "CASH"}, format="json")
    assert pay.status_code == 403 and pay.data["code"] == "FORBIDDEN"

    # Ajouter le privilège au rôle suffit : aucune réaffectation.
    owner_client.patch(f"/api/v1/roles/{created.data['id']}",
                       {"privileges": ["sale.create", "sale.pay"]}, format="json")
    pay = _client(cashier).post(f"/api/v1/sales/{sale.data['id']}/pay", {"paymentType": "CASH"},
                                format="json")
    assert pay.status_code != 403


def test_role_validation(owner_client, roles):
    assert owner_client.post("/api/v1/roles", {"name": ""}, format="json").status_code == 400
    bad = owner_client.post("/api/v1/roles", {"name": "R", "privileges": ["vol.total"]}, format="json")
    assert bad.status_code == 400 and bad.data["code"] == "UNKNOWN_PRIVILEGE"
    assert owner_client.post("/api/v1/roles", {"name": "gérant"}, format="json").status_code == 409


def test_system_role_is_locked(owner_client, roles):
    resp = owner_client.patch(f"/api/v1/roles/{roles['OWNER'].pk}", {"privileges": []}, format="json")
    assert resp.status_code == 422 and resp.data["code"] == "SYSTEM_ROLE"
    assert owner_client.delete(f"/api/v1/roles/{roles['OWNER'].pk}").status_code == 422


def test_role_in_use_cannot_be_deleted(owner_client, roles, seller):
    resp = owner_client.delete(f"/api/v1/roles/{roles['SELLER'].pk}")
    assert resp.status_code == 409 and resp.data["code"] == "ROLE_IN_USE"
    assert owner_client.delete(f"/api/v1/roles/{roles['PURCHASING_AGENT'].pk}").status_code == 204
    codes = {r["code"] for r in owner_client.get("/api/v1/roles").data["results"]}
    assert "PURCHASING_AGENT" not in codes


def test_no_privilege_escalation(owner_client, roles, manager, seller):
    # Un gérant à qui l'on confie la gestion des utilisateurs…
    created = owner_client.post("/api/v1/roles", {"name": "Admin RH", "privileges": ["user.manage"]},
                                format="json")
    owner_client.post(f"/api/v1/users/{manager.pk}/roles", {"roleId": created.data["id"]}, format="json")
    client = _client(manager)
    # … ne peut ni créer un rôle plus puissant que lui …
    resp = client.post("/api/v1/roles", {"name": "Super", "privileges": ["company.manage"]}, format="json")
    assert resp.status_code == 403 and resp.data["code"] == "PRIVILEGE_ESCALATION"
    # … ni s'attribuer (ou attribuer) le rôle propriétaire …
    resp = client.post(f"/api/v1/users/{seller.pk}/roles", {"code": "OWNER"}, format="json")
    assert resp.status_code == 403
    # … ni toucher au compte d'un propriétaire.
    owner_id = next(u["id"] for u in client.get("/api/v1/users").data["users"] if u["username"] == "owner")
    assert client.patch(f"/api/v1/users/{owner_id}", {"password": "pirate123"},
                        format="json").status_code == 403
    # Mais il peut créer un rôle dans la limite de ses droits.
    assert client.post("/api/v1/roles", {"name": "Vendeur+", "privileges": ["sale.create", "sale.pay"]},
                       format="json").status_code == 201


def test_discount_override_requires_privilege(seller_client, company, store, priced_product, seller):
    from company.models import CompanySetting
    from places.models import UserStore
    UserStore.objects.create(user=seller.anchor, store=store)
    CompanySetting.objects.create(company=company, setting_key="DISCOUNT_MAX_PERCENT", setting_value="5")
    resp = seller_client.post("/api/v1/sales", {
        "storeId": store.pk, "discountOverride": True,
        "lines": [{"productId": priced_product.pk, "quantity": 1, "discountAmount": 500}],
    }, format="json")
    assert resp.status_code == 403
    assert resp.data["details"]["privileges"] == ["sale.discount_override"]


def test_place_all_privilege_replaces_manager_role(owner_client, company, roles, store):
    """Un rôle personnalisé avec place.all voit tous les lieux, sans affectation."""
    account = _make_account(company, "superviseur", None, roles)
    created = owner_client.post("/api/v1/roles", {"name": "Superviseur", "privileges": ["place.all"]},
                                format="json")
    owner_client.post(f"/api/v1/users/{account.pk}/roles", {"roleId": created.data["id"]}, format="json")
    me = _client(account).get("/api/v1/auth/me").data
    assert [s["id"] for s in me["stores"]] == [store.pk]
