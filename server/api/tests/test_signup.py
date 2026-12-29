"""Inscription en libre-service d'une entreprise (RG-X14) et cloisonnement multi-sociétés."""
import re
from urllib.parse import parse_qs, urlparse

import pytest
from django.contrib.auth.models import User as AuthUser
from django.core.cache import cache
from rest_framework.test import APIClient

from accounts.models import Account
from cashdesk.models import CashRegister, Coffre
from catalog.models import ProductType
from company.models import Company, CompanySetting, FormalRegistration, InformalIdentity
from gl.models import AccountingPeriod
from places.models import Storage, Store

URL = "/api/v1/auth/signup"
FORMAL = {"legalStatus": "FORMAL", "nif": "400 123 4567", "stat": "47111 11 2020 0 01234",
          "address": "Lot II A 12 Analakely", "legalForm": "SARL", "rcsNumber": "2020 B 00123"}
INFORMAL = {"legalStatus": "INFORMAL", "cinNumber": "101 211 123 456", "cinIssueDate": "2015-03-10",
            "birthDate": "1990-05-02", "birthPlace": "Antsirabe",
            "activityAddress": "Marché Analakely, pavillon 3"}
FORM = {"companyName": "Épicerie Soa", "firstName": "Soa", "lastName": "Rabe",
        "email": "Soa@Example.com", "phone": "+261 34 00 000 01", **FORMAL}


@pytest.fixture(autouse=True)
def _reset_throttle():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api():
    return APIClient()


def _link(mail):
    query = parse_qs(urlparse(re.search(r"http\S+/activate\?\S+", mail.body).group(0)).query)
    return query["uid"][0], query["token"][0]


def _signup_and_activate(api, mailoutbox, **override):
    resp = api.post(URL, {**FORM, **override}, format="json")
    assert resp.status_code == 201, resp.data
    uid, token = _link(mailoutbox[-1])
    assert api.post("/api/v1/auth/activate", {"uid": uid, "token": token,
                                                  "password": "motdepasse1"},
                       format="json").status_code == 200
    login = api.post("/api/v1/auth/token", {"username": resp.data["email"],
                                               "password": "motdepasse1"}, format="json")
    assert login.status_code == 200
    authed = APIClient()
    authed.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    return authed


def test_signup_creates_company_ready_to_sell(db, api, mailoutbox):
    resp = api.post(URL, FORM, format="json")
    assert resp.status_code == 201
    assert resp.data == {"status": "pending", "email": "soa@example.com", "emailSent": True}

    company = Company.objects.get(name="Épicerie Soa")
    account = Account.objects.get(company=company)
    assert account.auth_user.username == "soa@example.com"
    assert (account.auth_user.first_name, account.auth_user.last_name) == ("Soa", "Rabe")
    assert account.phone == "+261 34 00 000 01"
    assert company.owner_id == account.anchor_id
    assert not account.auth_user.has_usable_password()  # mot de passe choisi au lien
    # Le minimum pour vendre.
    assert account.role_codes() == {"OWNER"}
    assert Storage.objects.filter(company=company).count() == 1
    store = Store.objects.get(company=company)
    assert store.default_storage is not None
    assert CashRegister.objects.filter(store=store).count() == 1
    assert Coffre.objects.filter(company=company).count() == 1
    assert AccountingPeriod.objects.filter(company=company, status="OPEN").count() == 1
    assert CompanySetting.objects.filter(company=company, setting_key="DISCOUNT_MAX_PERCENT").exists()
    assert ProductType.objects.filter(company=company).count() >= 3

    mail = mailoutbox[-1]
    assert mail.to == ["soa@example.com"]
    assert "confirmez votre inscription" in mail.subject
    assert "Épicerie Soa" in mail.body


def test_cannot_login_before_activation(db, api, mailoutbox):
    api.post(URL, FORM, format="json")
    login = api.post("/api/v1/auth/token", {"username": "soa@example.com", "password": ""},
                        format="json")
    assert login.status_code in (400, 401)


def test_activation_then_login_gives_owner_rights(db, api, mailoutbox):
    authed = _signup_and_activate(api, mailoutbox)
    me = authed.get("/api/v1/auth/me").data
    assert me["company"]["name"] == "Épicerie Soa"
    assert "user.manage" in me["privileges"]
    assert len(me["stores"]) == 1


def test_resubmit_while_pending_resends_link(db, api, mailoutbox):
    api.post(URL, FORM, format="json")
    first = _link(mailoutbox[-1])
    again = api.post(URL, {**FORM, "companyName": "Autre nom"}, format="json")
    assert again.status_code == 201
    assert len(mailoutbox) == 2
    assert Company.objects.filter(name__in=["Épicerie Soa", "Autre nom"]).count() == 1
    # L'ancien lien ne vaut plus, le nouveau oui.
    assert api.get("/api/v1/auth/activate", {"uid": first[0], "token": first[1]}).status_code == 400
    uid, token = _link(mailoutbox[-1])
    assert api.get("/api/v1/auth/activate", {"uid": uid, "token": token}).status_code == 200


def test_email_of_active_account_is_409(db, api, mailoutbox):
    _signup_and_activate(api, mailoutbox)
    resp = api.post(URL, FORM, format="json")
    assert resp.status_code == 409 and resp.data["code"] == "EMAIL_TAKEN"


@pytest.mark.parametrize("field,value", [
    ("companyName", ""), ("firstName", " "), ("lastName", ""), ("email", "pas-un-email"),
    ("phone", "abc"), ("companyName", "x" * 101),
])
def test_invalid_form_is_400(db, api, field, value):
    resp = api.post(URL, {**FORM, field: value}, format="json")
    assert resp.status_code == 400
    assert resp.data["details"]["field"] == field
    assert not Company.objects.exists()


def test_honeypot_creates_nothing(db, api, mailoutbox):
    resp = api.post(URL, {**FORM, "website": "http://spam"}, format="json")
    assert resp.status_code == 201
    assert not Company.objects.exists() and not mailoutbox


def test_signup_is_throttled(db, api, mailoutbox):
    from rest_framework.settings import api_settings
    from rest_framework.throttling import SimpleRateThrottle
    rates = {**api_settings.DEFAULT_THROTTLE_RATES, "signup": "2/hour"}
    SimpleRateThrottle.THROTTLE_RATES = rates
    try:
        for i in range(2):
            assert api.post(URL, {**FORM, "email": f"a{i}@example.com"},
                               format="json").status_code == 201
        assert api.post(URL, {**FORM, "email": "a3@example.com"}, format="json").status_code == 429
    finally:
        SimpleRateThrottle.THROTTLE_RATES = api_settings.DEFAULT_THROTTLE_RATES


# --- Deux sociétés inscrites : aucune ne voit ni ne touche l'autre -------------

def test_two_signed_up_companies_are_isolated(db, api, mailoutbox):
    a = _signup_and_activate(api, mailoutbox)
    b = _signup_and_activate(api, mailoutbox, companyName="Quincaillerie Hery",
                             email="hery@example.com")
    cats_a = a.get("/api/v1/product-types").data["results"]
    cats_b = b.get("/api/v1/product-types").data["results"]
    assert {c["id"] for c in cats_a}.isdisjoint({c["id"] for c in cats_b})

    # B crée une catégorie : A ne la voit pas, et ne peut pas s'en servir pour un produit.
    cat_b = b.post("/api/v1/product-types", {"name": "Outils", "code": "OUT"}, format="json").data
    assert all(c["id"] != cat_b["id"] for c in a.get("/api/v1/product-types").data["results"])
    resp = a.post("/api/v1/products", {"name": "Marteau", "code": "M1", "unit": "PIECE",
                                       "productType": cat_b["id"], "insertDate": "2026-12-29",
                                       "prices": {"initPrice": 1000, "retailSalesAmount": 1500,
                                                  "retailPriceMax": 2000, "wholesalePrice": 1200}},
                  format="json")
    assert resp.status_code == 400 and "product_type" in resp.data
    # … ni la rattacher comme sous-catégorie, ni la modifier.
    own = a.post("/api/v1/product-types", {"name": "Sous", "code": "S", "parent": cat_b["id"]},
                 format="json")
    assert own.status_code == 400
    assert a.patch(f"/api/v1/product-types/{cat_b['id']}", {"name": "Piraté"},
                   format="json").status_code == 404
    # Réutiliser l'uuid d'une catégorie de B ne renvoie pas la ligne de B.
    stolen = a.post("/api/v1/product-types", {"uuid": cat_b["uuid"], "name": "X", "code": "X"},
                    format="json")
    assert stolen.status_code == 409
    assert AuthUser.objects.filter(username="hery@example.com").exists()


# --- Statut légal (RG-X16) ------------------------------------------------------

def test_formal_company_stores_nif_stat_and_registration(db, api, mailoutbox):
    assert api.post(URL, FORM, format="json").status_code == 201
    company = Company.objects.get(name="Épicerie Soa")
    assert (company.nif, company.stat) == ("4001234567", "47111112020001234")  # chiffres seuls
    assert company.address == "Lot II A 12 Analakely"
    reg = FormalRegistration.objects.get(company=company)
    assert (reg.legal_form, reg.rcs_number) == ("SARL", "2020 B 00123")
    assert not InformalIdentity.objects.filter(company=company).exists()
    assert Storage.objects.get(company=company).address == "Lot II A 12 Analakely"


def test_informal_activity_stores_owner_identity(db, api, mailoutbox):
    base = {k: v for k, v in FORM.items() if k not in FORMAL}
    assert api.post(URL, {**base, **INFORMAL}, format="json").status_code == 201
    company = Company.objects.get(name="Épicerie Soa")
    assert (company.nif, company.stat) == ("", "")
    assert company.address == "Marché Analakely, pavillon 3"
    ident = InformalIdentity.objects.get(company=company)
    assert ident.cin_number == "101211123456"
    assert str(ident.cin_issue_date) == "2015-03-10" and str(ident.birth_date) == "1990-05-02"
    assert ident.birth_place == "Antsirabe"
    assert not FormalRegistration.objects.filter(company=company).exists()


@pytest.mark.parametrize("override,field", [
    ({"legalStatus": ""}, "legalStatus"),
    ({"nif": "123"}, "nif"),
    ({"stat": "12345"}, "stat"),
    ({"address": ""}, "address"),
    ({"legalForm": "XYZ"}, "legalForm"),
])
def test_invalid_formal_is_400(db, api, override, field):
    resp = api.post(URL, {**FORM, **override}, format="json")
    assert resp.status_code == 400 and resp.data["details"]["field"] == field
    assert resp.data["rule"] == "RG-X16"
    assert not Company.objects.exists()


@pytest.mark.parametrize("override,field", [
    ({"cinNumber": "12345"}, "cinNumber"),
    ({"cinIssueDate": "10/03/2015"}, "cinIssueDate"),
    ({"cinIssueDate": "2999-01-01"}, "cinIssueDate"),
    ({"birthDate": "2016-01-01"}, "birthDate"),       # après la délivrance
    ({"birthDate": "2015-01-01", "cinIssueDate": "2015-06-01"}, "birthDate"),  # mineur
    ({"birthPlace": ""}, "birthPlace"),
    ({"activityAddress": ""}, "activityAddress"),
])
def test_invalid_informal_is_400(db, api, override, field):
    base = {k: v for k, v in FORM.items() if k not in FORMAL}
    resp = api.post(URL, {**base, **INFORMAL, **override}, format="json")
    assert resp.status_code == 400 and resp.data["details"]["field"] == field
    assert not Company.objects.exists()
