"""Mot de passe oublié : lien par email, réinitialisation, aucune fuite d'existence de compte."""
import datetime as dt
import re
from unittest import mock
from urllib.parse import parse_qs, urlparse

import pytest
from django.contrib.auth.models import User as AuthUser
from django.core.cache import cache
from rest_framework.test import APIClient

from accounts.models import Account
from company.models import Company, User

FORGOT = "/api/v1/auth/password/forgot"
RESET = "/api/v1/auth/password/reset"


@pytest.fixture(autouse=True)
def _reset_throttle():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def account(db):
    anchor = User.objects.create()
    company = Company.objects.create(name="Boutique", code="B1", owner=anchor, nif="", stat="",
                                     address="", creation_date=dt.date(2026, 1, 1))
    user = AuthUser.objects.create(username="soa@example.com", email="soa@example.com")
    user.set_password("ancienmdp1")
    user.save()
    return Account.objects.create(auth_user=user, anchor=anchor, company=company)


def _link(mail, path="reset-password"):
    url = re.search(rf"http\S+/{path}\?\S+", mail.body).group(0)
    q = parse_qs(urlparse(url).query)
    return q["uid"][0], q["token"][0]


def _login(api, password):
    return api.post("/api/v1/auth/token", {"username": "soa@example.com", "password": password},
                    format="json").status_code


def test_forgot_then_reset_then_login(db, api, mailoutbox, account):
    resp = api.post(FORGOT, {"email": " Soa@Example.com "}, format="json")
    assert resp.status_code == 200 and resp.data == {"status": "ok"}
    mail = mailoutbox[-1]
    assert mail.to == ["soa@example.com"]
    assert "réinitialisez votre mot de passe" in mail.subject
    assert "L'équipe Antsenakely" in mail.body
    uid, token = _link(mail)

    check = api.get(RESET, {"uid": uid, "token": token})
    assert check.status_code == 200 and check.data["username"] == "soa@example.com"
    assert api.post(RESET, {"uid": uid, "token": token, "password": "court"},
                    format="json").status_code == 400
    assert api.post(RESET, {"uid": uid, "token": token, "password": "nouveaumdp1"},
                    format="json").status_code == 200

    assert _login(api, "ancienmdp1") == 401
    assert _login(api, "nouveaumdp1") == 200
    # Usage unique : le lien ne vaut plus une fois le mot de passe changé.
    assert api.get(RESET, {"uid": uid, "token": token}).status_code == 400


def test_reset_clears_forced_change(db, api, mailoutbox, account):
    account.must_change_password = True
    account.save()
    api.post(FORGOT, {"email": "soa@example.com"}, format="json")
    uid, token = _link(mailoutbox[-1])
    api.post(RESET, {"uid": uid, "token": token, "password": "nouveaumdp1"}, format="json")
    account.refresh_from_db()
    assert account.must_change_password is False


def test_unknown_or_inactive_email_same_answer_no_mail(db, api, mailoutbox, account):
    unknown = api.post(FORGOT, {"email": "personne@example.com"}, format="json")
    account.auth_user.is_active = False
    account.auth_user.save()
    inactive = api.post(FORGOT, {"email": "soa@example.com"}, format="json")
    assert unknown.status_code == inactive.status_code == 200
    assert unknown.data == inactive.data == {"status": "ok"}
    assert mailoutbox == []


def test_pending_account_receives_activation_link_instead(db, api, mailoutbox, account):
    account.auth_user.set_unusable_password()
    account.auth_user.save()
    api.post(FORGOT, {"email": "soa@example.com"}, format="json")
    assert "/activate?" in mailoutbox[-1].body
    uid, token = _link(mailoutbox[-1], "activate")
    assert api.get("/api/v1/auth/activate", {"uid": uid, "token": token}).status_code == 200


def test_link_expires(db, api, mailoutbox, account):
    api.post(FORGOT, {"email": "soa@example.com"}, format="json")
    uid, token = _link(mailoutbox[-1])
    from accounts.invitations import reset_token
    later = reset_token._now() + dt.timedelta(hours=3)
    with mock.patch.object(type(reset_token), "_now", return_value=later):
        assert api.get(RESET, {"uid": uid, "token": token}).status_code == 400


def test_bad_link_is_400(db, api, account):
    assert api.get(RESET, {"uid": "xx", "token": "yy"}).status_code == 400
    assert api.post(RESET, {"uid": "", "token": "", "password": "nouveaumdp1"},
                    format="json").status_code == 400


def test_forgot_is_throttled(db, api, mailoutbox, account):
    from rest_framework.settings import api_settings
    from rest_framework.throttling import SimpleRateThrottle
    SimpleRateThrottle.THROTTLE_RATES = {**api_settings.DEFAULT_THROTTLE_RATES,
                                         "password_reset": "2/hour"}
    try:
        for _ in range(2):
            assert api.post(FORGOT, {"email": "x@example.com"}, format="json").status_code == 200
        assert api.post(FORGOT, {"email": "x@example.com"}, format="json").status_code == 429
    finally:
        SimpleRateThrottle.THROTTLE_RATES = api_settings.DEFAULT_THROTTLE_RATES
