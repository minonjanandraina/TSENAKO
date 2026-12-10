"""Rapports (§13.11) : exactitude des agrégats sur un scénario complet + contrôle de rôle."""
import datetime as dt

import pytest

TODAY = dt.date.today().isoformat()


@pytest.fixture
def scenario(owner_client, store, storage, priced_product, supplier, funded_coffre,
             cash_register, period, owner):
    """Achat réceptionné (stock 20 @700) + une vente livrée de 4 @1000, comptant."""
    from inventory import services as inv
    # Stock via achat (pour une dette fournisseur testable aussi).
    pid = owner_client.post("/api/v1/purchases",
                            {"storageId": storage.pk, "supplierId": supplier.pk,
                             "lines": [{"productId": priced_product.pk, "quantityOrdered": 20, "unitPrice": 700}]},
                            format="json").data["id"]
    for _ in range(4):
        owner_client.post(f"/api/v1/purchases/{pid}/advance", {}, format="json")
    owner_client.post(f"/api/v1/purchases/{pid}/receive", {}, format="json")

    session = owner_client.post("/api/v1/cash-sessions",
                                {"cashRegisterId": cash_register.pk, "coffreId": funded_coffre.pk,
                                 "initialFloat": 0}, format="json").data
    sid = owner_client.post("/api/v1/sales",
                            {"storeId": store.pk,
                             "lines": [{"productId": priced_product.pk, "quantity": 4}], "saleDate": TODAY},
                            format="json").data["id"]
    owner_client.post(f"/api/v1/sales/{sid}/pay",
                      {"paymentType": "CASH", "cashSessionId": session["id"]}, format="json")
    owner_client.post(f"/api/v1/sales/{sid}/deliver", {}, format="json")
    return {"purchaseId": pid, "saleId": sid, "sessionId": session["id"]}


def test_dashboard_today(owner_client, scenario):
    r = owner_client.get("/api/v1/reports/dashboard").data
    assert r["sales"]["count"] == 1
    assert r["sales"]["total"] == 4000
    assert r["sales"]["margin"] == 4000 - 4 * 700  # 1200 (CMUP figé 700)


def test_sales_report_breakdown(owner_client, scenario, store, priced_product):
    r = owner_client.get("/api/v1/reports/sales").data
    assert r["count"] == 1 and r["total"] == 4000
    assert r["byStore"][0] == {"storeId": store.pk, "storeName": store.name, "count": 1, "total": 4000}
    assert r["byProduct"][0]["productId"] == priced_product.pk
    assert r["byProduct"][0]["productName"] == priced_product.name
    # Ventilation par vendeur (§13.11) : le vendeur est l'auteur de la vente.
    assert r["bySeller"][0]["count"] == 1 and r["bySeller"][0]["total"] == 4000
    assert r["bySeller"][0]["sellerName"] == "owner"


def test_margin_report(owner_client, scenario):
    r = owner_client.get("/api/v1/reports/margin").data
    assert r["totalRevenue"] == 4000
    assert r["totalCost"] == 2800         # 4 × 700
    assert r["totalMargin"] == 1200


def test_stock_report_valuation(owner_client, scenario, storage, priced_product):
    r = owner_client.get("/api/v1/reports/stock").data
    # 20 reçus − 4 vendus = 16 @ CMUP 700 = 11 200.
    assert r["totalValuation"] == 16 * 700
    row = r["results"][0]
    assert row["productName"] == priced_product.name and row["storageName"] == storage.name


def test_payables_report(owner_client, scenario, supplier):
    r = owner_client.get("/api/v1/reports/payables").data
    assert r["total"] == 14000            # achat 20 × 700, non payé
    assert r["suppliers"][0]["supplierId"] == supplier.pk


def test_receivables_report(owner_client, store, storage, priced_product, period, owner):
    from inventory import services as inv
    from customers.models import Customer
    inv.opening(storage=storage, product=priced_product, quantity=10, unit_cost=600, insert_by=owner.anchor)
    customer = Customer.objects.create(name="Client crédit", company=store.company, credit_limit=100000)
    sid = owner_client.post("/api/v1/sales",
                            {"storeId": store.pk, "customerId": customer.pk,
                             "lines": [{"productId": priced_product.pk, "quantity": 3}]},
                            format="json").data["id"]
    owner_client.post(f"/api/v1/sales/{sid}/pay", {"paymentType": "CREDIT"}, format="json")
    owner_client.post(f"/api/v1/sales/{sid}/deliver", {}, format="json")
    r = owner_client.get("/api/v1/reports/receivables").data
    assert r["total"] == 3000             # 3 × 1000 à crédit
    assert r["customers"][0]["customerId"] == customer.pk


def test_expenses_report_over_budget(owner_client, company, funded_coffre, owner):
    from cashdesk.expenses import record_expense
    from cashdesk.models import ExpenseCategory
    cat = ExpenseCategory.objects.create(name="Loyer", company=company, monthly_budget=10000)
    record_expense(category=cat, amount=12000, source="COFFRE", insert_by=owner.anchor,
                   coffre=funded_coffre, justification_photo="x.jpg")
    r = owner_client.get("/api/v1/reports/expenses").data
    assert r["total"] == 12000
    assert r["byCategory"][0]["overBudget"] is True


def test_reports_require_manager_or_owner(seller_client):
    assert seller_client.get("/api/v1/reports/dashboard").status_code == 403
    assert seller_client.get("/api/v1/reports/margin").status_code == 403


def test_cash_report_smoke(owner_client, scenario):
    r = owner_client.get("/api/v1/reports/cash").data
    assert "coffres" in r and "sessions" in r
    assert len(r["sessions"]) >= 1


def test_margin_report_store_filter(owner_client, scenario, store, priced_product):
    r = owner_client.get("/api/v1/reports/margin", {"storeId": store.pk}).data
    assert r["totalMargin"] == 1200
    assert r["byProduct"][0]["productName"] == priced_product.name
    other = owner_client.get("/api/v1/reports/margin", {"storeId": store.pk + 999}).data
    assert other["totalMargin"] == 0 and other["byProduct"] == []


def test_dashboard_unread_only_visible_notifications(owner_client, company, owner, seller):
    """Le compteur du tableau de bord suit le périmètre de GET /notifications."""
    from notifications.models import Notification

    def notif(user):
        Notification.objects.create(company=company, user=user, type="LOW_STOCK", title="t")

    notif(None)               # diffusée à toute la société
    notif(owner.anchor)       # adressée au propriétaire
    notif(seller.anchor)      # adressée à un autre : invisible pour le propriétaire
    r = owner_client.get("/api/v1/reports/dashboard").data
    listed = owner_client.get("/api/v1/notifications").data
    assert r["alerts"]["unreadNotifications"] == listed["unread"] == 2
    assert r["alerts"]["lowStock"] == 2


def test_cash_report_export_csv(owner_client, scenario):
    resp = owner_client.get("/api/v1/reports/cash/export", {"format": "csv"})
    assert resp.status_code == 200
    header = resp.content.decode().splitlines()[0]
    assert header == "id,status,theoretical,counted,difference"
