"""Authentification JWT (§13.2) : obtention de jeton, /auth/me, mot de passe, logout."""
import pytest
from rest_framework.test import APIClient


def test_token_obtain_and_me(owner):
    client = APIClient()
    resp = client.post("/api/v1/auth/token", {"username": "owner", "password": "passw0rd!"}, format="json")
    assert resp.status_code == 200
    access = resp.data["access"]

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.data["company"]["name"] == "Boutique"
    assert me.data["roles"] == ["OWNER"]


def test_token_rejects_bad_password(owner):
    client = APIClient()
    resp = client.post("/api/v1/auth/token", {"username": "owner", "password": "nope"}, format="json")
    assert resp.status_code == 401


def test_protected_route_requires_auth(db):
    assert APIClient().get("/api/v1/auth/me").status_code == 401


def test_change_password(owner):
    client = APIClient()
    token = client.post("/api/v1/auth/token", {"username": "owner", "password": "passw0rd!"}, format="json").data["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    resp = client.put("/api/v1/auth/me/password",
                      {"oldPassword": "passw0rd!", "newPassword": "newpass123"}, format="json")
    assert resp.status_code == 200
    # Nouveau mot de passe actif, ancien refusé.
    assert APIClient().post("/api/v1/auth/token", {"username": "owner", "password": "newpass123"}, format="json").status_code == 200
    assert APIClient().post("/api/v1/auth/token", {"username": "owner", "password": "passw0rd!"}, format="json").status_code == 401


def test_logout_blacklists_refresh(owner):
    client = APIClient()
    tokens = client.post("/api/v1/auth/token", {"username": "owner", "password": "passw0rd!"}, format="json").data
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    out = client.post("/api/v1/auth/logout", {"refresh": tokens["refresh"]}, format="json")
    assert out.status_code == 205
    # Le refresh blacklisté ne peut plus renouveler.
    again = APIClient().post("/api/v1/auth/token/refresh", {"refresh": tokens["refresh"]}, format="json")
    assert again.status_code == 401
