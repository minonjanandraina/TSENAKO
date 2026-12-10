"""Routes différées rattrapées : dépenses, apports, remboursements, stock d'ouverture,
export CSV, /sync/status, médias."""
import io

import pytest


# --- Stock d'ouverture -------------------------------------------------------

def test_stock_opening(owner_client, storage, priced_product):
    resp = owner_client.post("/api/v1/stock-movements/opening",
                             {"storageId": storage.pk, "productId": priced_product.pk,
                              "quantity": 50, "unitCost": 650}, format="json")
    assert resp.status_code == 201
    from inventory.models import Stock
    assert Stock.objects.get(storage=storage, product=priced_product).quantity == 50


# --- Dépenses ----------------------------------------------------------------

def test_expense_create_and_report(owner_client, company, funded_coffre):
    from cashdesk.models import ExpenseCategory
    cat = ExpenseCategory.objects.create(name="Loyer", company=company)
    resp = owner_client.post("/api/v1/expenses",
                             {"categoryId": cat.pk, "amount": 20000, "source": "COFFRE",
                              "coffreId": funded_coffre.pk, "justificationPhoto": "x.jpg"},
                             format="json")
    assert resp.status_code == 201 and resp.data["status"] == "APPROVED"
    assert owner_client.get("/api/v1/expenses").data["results"]


def test_expense_pending_then_approve(owner_client, company, funded_coffre):
    from cashdesk.models import ExpenseCategory
    cat = ExpenseCategory.objects.create(name="Divers", company=company, approval_threshold=5000)
    created = owner_client.post("/api/v1/expenses",
                                {"categoryId": cat.pk, "amount": 8000, "source": "COFFRE",
                                 "coffreId": funded_coffre.pk, "justificationPhoto": "x.jpg"},
                                format="json")
    assert created.data["status"] == "PENDING"  # au-delà du seuil (RG-D3)
    approved = owner_client.post(f"/api/v1/expenses/{created.data['id']}/approve",
                                 {"coffreId": funded_coffre.pk}, format="json")
    assert approved.status_code == 200 and approved.data["status"] == "APPROVED"


# --- Apports de capital ------------------------------------------------------

def test_capital_injection_feeds_coffre(owner_client, company, funded_coffre):
    resp = owner_client.post("/api/v1/capital-injections",
                             {"type": "OWNER_EQUITY", "amount": 300000, "mode": "CASH"}, format="json")
    assert resp.status_code == 201
    from cashdesk import services as cash
    from cashdesk.models import CoffreMode
    assert cash.coffre_balance(funded_coffre, CoffreMode.CASH) == 1_000_000 + 300_000


# --- Remboursement de crédit -------------------------------------------------

def test_credit_repayment(owner_client, store, storage, priced_product, funded_coffre,
                          cash_register, period, owner):
    from customers.models import Customer
    from inventory import services as inv
    inv.opening(storage=storage, product=priced_product, quantity=10, unit_cost=600, insert_by=owner.anchor)
    customer = Customer.objects.create(name="Client", company=store.company, credit_limit=100000)
    sid = owner_client.post("/api/v1/sales",
                            {"storeId": store.pk, "customerId": customer.pk,
                             "lines": [{"productId": priced_product.pk, "quantity": 3}]},
                            format="json").data["id"]
    owner_client.post(f"/api/v1/sales/{sid}/pay", {"paymentType": "CREDIT"}, format="json")
    session = owner_client.post("/api/v1/cash-sessions",
                                {"cashRegisterId": cash_register.pk, "coffreId": funded_coffre.pk},
                                format="json").data
    resp = owner_client.post("/api/v1/credit-repayments",
                             {"customerId": customer.pk, "amount": 1000, "sessionId": session["id"]},
                             format="json")
    assert resp.status_code == 201
    assert owner_client.get("/api/v1/reports/receivables").data["total"] == 2000  # 3000 − 1000


# --- Export CSV --------------------------------------------------------------

def test_report_export_csv(owner_client, company):
    from cashdesk.expenses import record_expense
    from cashdesk.models import ExpenseCategory, Coffre, CoffreSourceType
    from cashdesk import services as cash
    coffre = Coffre.objects.create(name="C", company=company)
    cash.coffre_in(coffre=coffre, amount=100000, source_type=CoffreSourceType.MANUAL)
    cat = ExpenseCategory.objects.create(name="Loyer", company=company, monthly_budget=5000)
    record_expense(category=cat, amount=9000, source="COFFRE", insert_by=company.owner,
                   coffre=coffre, justification_photo="x.jpg")
    resp = owner_client.get("/api/v1/reports/expenses/export", {"format": "csv"})
    assert resp.status_code == 200
    assert resp["Content-Type"].startswith("text/csv")
    body = resp.content.decode()
    assert "name" in body and "Loyer" in body


def test_report_export_pdf_unsupported(owner_client):
    resp = owner_client.get("/api/v1/reports/sales/export", {"format": "pdf"})
    assert resp.status_code == 400


# --- /sync/status ------------------------------------------------------------

def test_sync_status(owner_client, store):
    from sync.models import Device
    Device.objects.create(device_id="phone-x", store=store)
    resp = owner_client.get("/api/v1/sync/status")
    assert resp.status_code == 200
    assert any(d["deviceId"] == "phone-x" for d in resp.data["devices"])


# --- Médias ------------------------------------------------------------------

def test_media_upload_and_read(owner_client, priced_product, settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    img = io.BytesIO(b"fake-image-bytes")
    img.name = "photo.jpg"
    put = owner_client.put(f"/api/v1/media/product/{priced_product.uuid}",
                           {"file": img}, format="multipart")
    assert put.status_code == 201
    get = owner_client.get(f"/api/v1/media/product/{priced_product.uuid}")
    assert get.status_code == 200
    assert b"".join(get.streaming_content) == b"fake-image-bytes"
    priced_product.refresh_from_db()
    assert priced_product.photo == f"product/{priced_product.uuid}"  # rattachée au produit (RG-P8)


def test_media_rejects_unknown_product(owner_client):
    import uuid as uuid_lib
    resp = owner_client.get(f"/api/v1/media/product/{uuid_lib.uuid4()}")
    assert resp.status_code == 404


# --- Catégories de dépense (§13.7) & dépense avec justificatif ------------------

def test_expense_categories_crud_owner_only(owner_client, seller_client, company):
    created = owner_client.post("/api/v1/expense-categories",
                                {"name": "Transport", "glAccountCode": "624",
                                 "approvalThreshold": 20000}, format="json")
    assert created.status_code == 201 and created.data["company"] == company.pk
    listed = seller_client.get("/api/v1/expense-categories")
    assert listed.status_code == 200
    assert [c["name"] for c in listed.data["results"]] == ["Transport"]
    denied = seller_client.post("/api/v1/expense-categories", {"name": "X"}, format="json")
    assert denied.status_code == 403  # écriture réservée PRO
    assert owner_client.delete(f"/api/v1/expense-categories/{created.data['id']}").status_code == 204
    assert owner_client.get("/api/v1/expense-categories").data["results"] == []


def test_expense_client_uuid_is_idempotent_and_filters(owner_client, company, funded_coffre):
    import uuid as uuidlib

    from cashdesk.models import ExpenseCategory
    cat = ExpenseCategory.objects.create(name="Loyer", company=company)
    uid = str(uuidlib.uuid4())
    body = {"uuid": uid, "categoryId": cat.pk, "amount": 60000, "source": "COFFRE",
            "coffreId": funded_coffre.pk, "justificationPhoto": f"expense/{uid}"}
    first = owner_client.post("/api/v1/expenses", body, format="json")
    assert first.status_code == 201 and first.data["uuid"] == uid
    again = owner_client.post("/api/v1/expenses", body, format="json")
    assert again.status_code == 200 and again.data["id"] == first.data["id"]  # pas de double décaissement

    assert owner_client.get("/api/v1/expenses", {"status": "PENDING"}).data["results"] == []
    assert len(owner_client.get("/api/v1/expenses", {"categoryId": cat.pk}).data["results"]) == 1


def test_expense_proof_upload_links_expense(owner_client, company, funded_coffre, settings, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from cashdesk.models import Expense, ExpenseCategory
    settings.MEDIA_ROOT = str(tmp_path)
    cat = ExpenseCategory.objects.create(name="Divers", company=company)
    exp = owner_client.post("/api/v1/expenses",
                            {"categoryId": cat.pk, "amount": 1000, "source": "OFF"}, format="json").data
    assert exp["justificationPhoto"] is None  # sous le seuil RG-D5 : justificatif facultatif
    put = owner_client.put(f"/api/v1/media/expense/{exp['uuid']}",
                           {"file": SimpleUploadedFile("recu.jpg", b"jpgdata", content_type="image/jpeg")},
                           format="multipart")
    assert put.status_code == 201
    assert Expense.objects.get(pk=exp["id"]).justification_photo == f"expense/{exp['uuid']}"


def test_incomplete_loan_creates_nothing(owner_client, company, funded_coffre):
    from cashdesk.models import CapitalInjection
    resp = owner_client.post("/api/v1/capital-injections",
                             {"type": "BANK_LOAN", "amount": 100000, "mode": "BANK"}, format="json")
    assert resp.status_code >= 400  # prêt sans durée ni échéance (RG-M10/C7)
    assert not CapitalInjection.objects.filter(company=company).exists()  # tout ou rien
