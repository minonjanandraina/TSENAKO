"""Endpoints notifications (§13.11) : liste, filtre, marquer lu, portée société/utilisateur."""
import pytest

from notifications.models import Notification, NotificationType


def _make(company, **over):
    data = dict(company=company, type=NotificationType.LOW_STOCK, title="Stock bas")
    data.update(over)
    return Notification.objects.create(**data)


def test_list_and_unread_count(owner_client, company):
    _make(company)
    _make(company, is_read=True)
    resp = owner_client.get("/api/v1/notifications")
    assert resp.status_code == 200
    assert resp.data["unread"] == 1
    assert len(resp.data["results"]) == 2


def test_filter_unread(owner_client, company):
    _make(company)
    _make(company, is_read=True)
    resp = owner_client.get("/api/v1/notifications", {"isRead": "0"})
    assert all(not r["isRead"] for r in resp.data["results"])


def test_mark_read(owner_client, company):
    n = _make(company)
    resp = owner_client.post(f"/api/v1/notifications/{n.pk}/read", {}, format="json")
    assert resp.status_code == 200 and resp.data["isRead"] is True
    n.refresh_from_db()
    assert n.is_read and n.read_at is not None


def test_read_all(owner_client, company):
    _make(company)
    _make(company)
    resp = owner_client.post("/api/v1/notifications/read-all", {}, format="json")
    assert resp.data["markedRead"] == 2
    assert owner_client.get("/api/v1/notifications").data["unread"] == 0


def test_user_scoped_notification_hidden_from_others(owner_client, company, owner):
    from company.models import User
    someone_else = User.objects.create()
    _make(company, user=someone_else)          # adressée à un autre utilisateur
    _make(company, user=owner.anchor)          # adressée au propriétaire
    _make(company, user=None)                  # visible par tous
    resp = owner_client.get("/api/v1/notifications")
    assert len(resp.data["results"]) == 2      # celle de l'autre utilisateur est masquée


def test_other_company_notification_hidden(owner_client, company, roles):
    import datetime as dt
    from company.models import Company, User
    other = Company.objects.create(name="Autre", code="C2", owner=User.objects.create(),
                                   nif="N", stat="S", address="x", creation_date=dt.date(2026, 1, 1))
    _make(other)
    assert owner_client.get("/api/v1/notifications").data["results"] == []
