"""Administration (§13.2/§13.3) : utilisateurs + rôles, paramètres, appareils (RG-X8)."""
import pytest
from rest_framework.test import APIClient

from sync.models import Device


# --- Utilisateurs ------------------------------------------------------------

def test_users_list_reserved_to_owner(owner_client, seller_client):
    assert seller_client.get("/api/v1/users").status_code == 403
    users = owner_client.get("/api/v1/users").data["users"]
    by_name = {u["username"]: u for u in users}
    assert set(by_name) == {"owner", "seller"}
    assert by_name["owner"]["isActive"] is True and by_name["owner"]["roles"] == ["OWNER"]


def _activate_from_mail(client_mail):
    """Extrait uid / token du lien reçu par email."""
    import re
    from urllib.parse import parse_qs, urlparse
    link = re.search(r"http\S+/activate\?\S+", client_mail.body).group(0)
    query = parse_qs(urlparse(link).query)
    return query["uid"][0], query["token"][0]


def test_invite_activate_deactivate_reset(owner_client, roles, mailoutbox):
    created = owner_client.post("/api/v1/users", {"email": "caisse1@example.com",
                                                  "roles": ["CASHIER"]}, format="json")
    assert created.status_code == 201 and created.data["roles"] == ["CASHIER"]
    assert created.data["status"] == "PENDING" and created.data["inviteSent"] is True
    uid_user = created.data["id"]
    assert mailoutbox[-1].to == ["caisse1@example.com"]

    # Pas de connexion avant activation.
    anon = APIClient()
    assert anon.post("/api/v1/auth/token", {"username": "caisse1@example.com", "password": ""},
                     format="json").status_code in (400, 401)

    uid, token = _activate_from_mail(mailoutbox[-1])
    assert anon.get(f"/api/v1/auth/activate?uid={uid}&token={token}").data["email"] == "caisse1@example.com"
    assert anon.post("/api/v1/auth/activate", {"uid": uid, "token": token, "password": "court"},
                     format="json").data["code"] == "WEAK_PASSWORD"
    resp = anon.post("/api/v1/auth/activate", {"uid": uid, "token": token, "password": "passw0rd!"},
                     format="json")
    assert resp.status_code == 200
    # Lien à usage unique.
    again = anon.post("/api/v1/auth/activate", {"uid": uid, "token": token, "password": "autre-mdp1"},
                      format="json")
    assert again.status_code == 400 and again.data["code"] == "INVALID_LINK"
    login = anon.post("/api/v1/auth/token", {"username": "caisse1@example.com", "password": "passw0rd!"},
                      format="json")
    assert login.status_code == 200

    resp = owner_client.delete(f"/api/v1/users/{uid_user}")
    assert resp.status_code == 200 and resp.data["status"] == "DISABLED"
    assert anon.post("/api/v1/auth/token", {"username": "caisse1@example.com", "password": "passw0rd!"},
                     format="json").status_code == 401

    # Réactivation + mot de passe posé par l'administrateur → changement obligatoire.
    resp = owner_client.patch(f"/api/v1/users/{uid_user}", {"isActive": True, "password": "n0uveau-mdp"},
                              format="json")
    assert resp.data["isActive"] is True and resp.data["mustChangePassword"] is True
    login = anon.post("/api/v1/auth/token", {"username": "caisse1@example.com", "password": "n0uveau-mdp"},
                      format="json")
    assert login.status_code == 200
    user = APIClient()
    user.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    assert user.get("/api/v1/auth/me").data["mustChangePassword"] is True
    blocked = user.get("/api/v1/sales")
    assert blocked.status_code == 403 and blocked.data["code"] == "PASSWORD_CHANGE_REQUIRED"
    same = user.put("/api/v1/auth/me/password", {"oldPassword": "n0uveau-mdp", "newPassword": "n0uveau-mdp"},
                    format="json")
    assert same.data["code"] == "SAME_PASSWORD"
    ok = user.put("/api/v1/auth/me/password", {"oldPassword": "n0uveau-mdp", "newPassword": "m0n-propre"},
                  format="json")
    assert ok.status_code == 200
    assert user.get("/api/v1/sales").status_code == 200


def test_resend_invite_invalidates_previous_link(owner_client, roles, mailoutbox):
    created = owner_client.post("/api/v1/users", {"email": "v@example.com", "roles": ["SELLER"]},
                                format="json")
    first = _activate_from_mail(mailoutbox[-1])
    resp = owner_client.post(f"/api/v1/users/{created.data['id']}/invite")
    assert resp.status_code == 200 and len(mailoutbox) == 2
    anon = APIClient()
    old = anon.post("/api/v1/auth/activate", {"uid": first[0], "token": first[1], "password": "passw0rd!"},
                    format="json")
    assert old.status_code == 400
    uid, token = _activate_from_mail(mailoutbox[-1])
    assert anon.post("/api/v1/auth/activate", {"uid": uid, "token": token, "password": "passw0rd!"},
                     format="json").status_code == 200
    # Activé : plus d'invitation possible.
    resp = owner_client.post(f"/api/v1/users/{created.data['id']}/invite")
    assert resp.status_code == 422 and resp.data["code"] == "NOT_PENDING"


def test_disabled_invite_link_is_dead(owner_client, roles, mailoutbox):
    created = owner_client.post("/api/v1/users", {"email": "d@example.com"}, format="json")
    uid, token = _activate_from_mail(mailoutbox[-1])
    owner_client.delete(f"/api/v1/users/{created.data['id']}")
    resp = APIClient().post("/api/v1/auth/activate", {"uid": uid, "token": token, "password": "passw0rd!"},
                            format="json")
    assert resp.status_code == 400


def test_invite_rejects_bad_or_taken_email(owner_client, owner):
    assert owner_client.post("/api/v1/users", {"email": "pas-un-email"}, format="json").status_code == 400
    owner.auth_user.email = "owner@example.com"
    owner.auth_user.save()
    resp = owner_client.post("/api/v1/users", {"email": "OWNER@example.com"}, format="json")
    assert resp.status_code == 409


def test_create_with_profile_and_provisional_password(owner_client, roles, mailoutbox):
    """Création avec fiche complète et mot de passe provisoire : aucun email, connexion
    immédiate, changement de mot de passe imposé."""
    created = owner_client.post("/api/v1/users", {
        "email": "Rasoa@Example.com", "firstName": " Rasoa ", "lastName": "Rakoto",
        "phone": "+261 34 12 345 67", "jobTitle": "Caissière du soir", "note": "Remplaçante",
        "roles": ["CASHIER"], "password": "provis0ire",
    }, format="json")
    assert created.status_code == 201, created.data
    d = created.data
    assert (d["email"], d["firstName"], d["lastName"], d["fullName"]) == \
        ("rasoa@example.com", "Rasoa", "Rakoto", "Rasoa Rakoto")
    assert (d["phone"], d["jobTitle"], d["note"]) == ("+261 34 12 345 67", "Caissière du soir", "Remplaçante")
    assert d["status"] == "ACTIVE" and d["mustChangePassword"] is True and d["inviteSent"] is False
    assert mailoutbox == []

    login = APIClient().post("/api/v1/auth/token", {"username": "rasoa@example.com", "password": "provis0ire"},
                             format="json")
    assert login.status_code == 200
    user = APIClient()
    user.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    assert user.get("/api/v1/sales").data["code"] == "PASSWORD_CHANGE_REQUIRED"


def test_create_rejects_short_password_and_bad_phone(owner_client, roles):
    short = owner_client.post("/api/v1/users", {"email": "a@example.com", "password": "court"}, format="json")
    assert short.status_code == 400
    phone = owner_client.post("/api/v1/users", {"email": "a@example.com", "phone": "appelle-moi"},
                              format="json")
    assert phone.status_code == 400 and phone.data["details"]["field"] == "phone"
    from django.contrib.auth.models import User as AuthUser
    assert not AuthUser.objects.filter(username="a@example.com").exists()


def test_edit_profile_and_email_changes_login(owner_client, seller, owner):
    resp = owner_client.patch(f"/api/v1/users/{seller.pk}", {
        "firstName": "Hery", "lastName": "Andria", "phone": "034 00 000 00",
        "jobTitle": "Vendeur", "note": "", "email": "hery@example.com",
    }, format="json")
    assert resp.status_code == 200, resp.data
    assert resp.data["fullName"] == "Hery Andria" and resp.data["username"] == "hery@example.com"
    seller.auth_user.refresh_from_db()
    assert seller.auth_user.username == "hery@example.com"

    # Email déjà pris par un autre compte → 409, rien n'est modifié.
    owner.auth_user.email = "owner@example.com"
    owner.auth_user.save()
    taken = owner_client.patch(f"/api/v1/users/{seller.pk}",
                               {"email": "OWNER@example.com", "firstName": "Autre"}, format="json")
    assert taken.status_code == 409
    seller.auth_user.refresh_from_db()
    assert seller.auth_user.first_name == "Hery"


def test_manual_password_on_pending_user(owner_client, roles, mailoutbox):
    """Mot de passe posé à la main sur un invité : compte utilisable tout de suite, changement
    imposé à la première connexion, lien d'invitation caduc."""
    created = owner_client.post("/api/v1/users", {"email": "p@example.com", "roles": ["SELLER"]},
                                format="json")
    uid, token = _activate_from_mail(mailoutbox[-1])
    resp = owner_client.patch(f"/api/v1/users/{created.data['id']}", {"password": "m4nuel-mdp"},
                              format="json")
    assert resp.data["status"] == "ACTIVE" and resp.data["mustChangePassword"] is True
    anon = APIClient()
    assert anon.post("/api/v1/auth/activate", {"uid": uid, "token": token, "password": "passw0rd!"},
                     format="json").status_code == 400
    login = anon.post("/api/v1/auth/token", {"username": "p@example.com", "password": "m4nuel-mdp"},
                      format="json")
    assert login.status_code == 200
    user = APIClient()
    user.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    assert user.get("/api/v1/sales").data["code"] == "PASSWORD_CHANGE_REQUIRED"


def test_refused_patch_changes_nothing(owner_client, owner):
    """Désactivation de son propre compte refusée : la fiche envoyée avec n'est pas enregistrée."""
    resp = owner_client.patch(f"/api/v1/users/{owner.pk}",
                              {"isActive": False, "firstName": "Pirate"}, format="json")
    assert resp.status_code == 422 and resp.data["code"] == "SELF_LOCKOUT"
    owner.auth_user.refresh_from_db()
    assert owner.auth_user.first_name != "Pirate" and owner.auth_user.is_active


def test_owner_cannot_lock_himself_out(owner_client, owner, roles):
    resp = owner_client.delete(f"/api/v1/users/{owner.pk}")
    assert resp.status_code == 422 and resp.data["code"] == "SELF_LOCKOUT"
    resp = owner_client.delete(f"/api/v1/users/{owner.pk}/roles/{roles['OWNER'].pk}")
    assert resp.status_code == 422 and resp.data["code"] == "SELF_LOCKOUT"


def test_role_removal_is_logical_and_reassignable(owner_client, seller, roles):
    from company.models import UserRole
    resp = owner_client.delete(f"/api/v1/users/{seller.pk}/roles/{roles['SELLER'].pk}")
    assert resp.status_code == 200 and resp.data["roles"] == []
    link = UserRole.objects.get(user=seller.anchor, role=roles["SELLER"])
    assert link.is_deleted is True                     # RG-X2 : jamais supprimé physiquement
    assert "SELLER" not in seller.role_codes()          # … mais n'accorde plus de droit

    resp = owner_client.post(f"/api/v1/users/{seller.pk}/roles", {"code": "SELLER"}, format="json")
    assert resp.status_code == 201 and resp.data["roles"] == ["SELLER"]
    link.refresh_from_db()
    assert link.is_deleted is False


def test_seller_cannot_manage_users(seller_client, owner, roles):
    assert seller_client.delete(f"/api/v1/users/{owner.pk}").status_code == 403
    assert seller_client.post(f"/api/v1/users/{owner.pk}/roles", {"code": "SELLER"},
                              format="json").status_code == 403


# --- Paramètres --------------------------------------------------------------

@pytest.mark.parametrize("key,value", [
    ("DISCOUNT_MAX_PERCENT", "150"),
    ("DISCOUNT_MAX_PERCENT", "dix"),
    ("EXPENSE_PROOF_MIN_AMOUNT", "-5"),
    ("EXPENSE_PROOF_MIN_AMOUNT", "12.5"),
    ("SYNC_CONFLICT_POLICY", "RANDOM"),
    ("REQUIRE_PRODUCT_PHOTO", "peut-être"),
    ("ANY_NEW_KEY", ""),
])
def test_invalid_setting_rejected(owner_client, key, value):
    resp = owner_client.put(f"/api/v1/settings/{key}", {"value": value}, format="json")
    assert resp.status_code == 400 and resp.data["code"] == "INVALID_SETTING"


def test_valid_setting_saved_and_free_key_allowed(owner_client):
    assert owner_client.put("/api/v1/settings/SYNC_CONFLICT_POLICY", {"value": "SERVER_WINS"},
                            format="json").status_code == 200
    assert owner_client.put("/api/v1/settings/MY_FLAG", {"value": " abc "},
                            format="json").data["value"] == "abc"
    settings = owner_client.get("/api/v1/settings").data
    assert settings["SYNC_CONFLICT_POLICY"] == "SERVER_WINS" and settings["MY_FLAG"] == "abc"


# --- Appareils (RG-X8) -------------------------------------------------------

def test_devices_require_authentication():
    anon = APIClient()
    assert anon.get("/api/v1/devices").status_code == 401
    assert anon.post("/api/v1/devices", {"deviceId": "x"}, format="json").status_code == 401


def test_register_device_returns_key_once_scoped(owner_client, seller_client, store):
    resp = owner_client.post("/api/v1/devices", {"deviceId": "phone-9", "storeId": store.pk}, format="json")
    assert resp.status_code == 201 and resp.data["key"]
    assert Device.objects.filter(device_id="phone-9", is_active=True).exists()
    # Renvoi idempotent (§13.1) : même ressource, 200.
    again = owner_client.post("/api/v1/devices", {"deviceId": "phone-9", "storeId": store.pk}, format="json")
    assert again.status_code == 200 and again.data["id"] == resp.data["id"]
    # Le vendeur n'enregistre ni ne liste.
    assert seller_client.post("/api/v1/devices", {"deviceId": "p", "storeId": store.pk},
                              format="json").status_code == 403
    assert seller_client.get("/api/v1/devices").status_code == 403
    listed = owner_client.get("/api/v1/devices").data["devices"]
    assert [d["deviceId"] for d in listed] == ["phone-9"] and "key" not in listed[0]


def test_register_second_device_rejected(owner_client, store):
    Device.objects.create(device_id="phone-1", store=store)
    resp = owner_client.post("/api/v1/devices", {"deviceId": "phone-2", "storeId": store.pk}, format="json")
    assert resp.status_code == 409 and resp.data["rule"] == "RG-X8"


def test_devices_of_other_company_invisible(owner_client, db):
    import datetime as dt
    from company.models import Company, User
    from places.models import Storage, Store
    other = Company.objects.create(name="Autre", code="C2", owner=User.objects.create(), nif="N",
                                   stat="S", address="X", creation_date=dt.date(2026, 1, 1))
    other_storage = Storage.objects.create(name="D", code="D2", level=1, company=other)
    other_store = Store.objects.create(name="PDV autre", code="S2", address="a",
                                       default_storage=other_storage, company=other)
    Device.objects.create(device_id="foreign", store=other_store)
    assert owner_client.get("/api/v1/devices").data["devices"] == []
    resp = owner_client.post("/api/v1/devices", {"deviceId": "x", "storeId": other_store.pk}, format="json")
    assert resp.status_code == 404


def test_revoke_frees_store_and_rotates_key(owner_client, store):
    first = owner_client.post("/api/v1/devices", {"deviceId": "phone-1", "storeId": store.pk},
                              format="json").data
    resp = owner_client.post(f"/api/v1/devices/{first['id']}/revoke", {}, format="json")
    assert resp.status_code == 200 and resp.data["isActive"] is False
    # Le PDV est libéré : un nouvel appareil peut être enregistré.
    assert owner_client.post("/api/v1/devices", {"deviceId": "phone-2", "storeId": store.pk},
                             format="json").status_code == 201
    # L'ancien téléphone retrouvé ne récupère pas son ancienne clé.
    owner_client.post(f"/api/v1/devices/{Device.objects.get(device_id='phone-2').pk}/revoke", {}, format="json")
    again = owner_client.post("/api/v1/devices", {"deviceId": "phone-1", "storeId": store.pk},
                              format="json").data
    assert again["key"] != first["key"]
