"""API 2 (§13.6–13.11) : flux ventes / achats / caisse / stock / compta via REST."""
import datetime as dt

import pytest

from cashdesk.models import CoffreMode
from inventory.models import Stock


def _stock_qty(storage, product):
    row = Stock.objects.filter(storage=storage, product=product).first()
    return row.quantity if row else 0.0


# --- Vente : circuit complet (création → paiement → livraison) ---------------

def test_sale_full_flow_moves_stock_and_books_gl(owner_client, store, storage, priced_product,
                                                 funded_coffre, cash_register, period, owner):
    from inventory import services as inv
    inv.opening(storage=storage, product=priced_product, quantity=10, unit_cost=600, insert_by=owner.anchor)

    session = owner_client.post("/api/v1/cash-sessions",
                                {"cashRegisterId": cash_register.pk, "coffreId": funded_coffre.pk,
                                 "initialFloat": 50000}, format="json")
    assert session.status_code == 201

    sale = owner_client.post("/api/v1/sales",
                             {"storeId": store.pk, "lines": [{"productId": priced_product.pk, "quantity": 4}]},
                             format="json")
    assert sale.status_code == 201
    assert sale.data["totalAmount"] == 4000  # 4 × 1000
    sid = sale.data["id"]

    paid = owner_client.post(f"/api/v1/sales/{sid}/pay",
                             {"paymentType": "CASH", "cashSessionId": session.data["id"]}, format="json")
    assert paid.status_code == 200 and paid.data["status"] == "paid"

    delivered = owner_client.post(f"/api/v1/sales/{sid}/deliver", {}, format="json")
    assert delivered.status_code == 200 and delivered.data["status"] == "booked"
    assert _stock_qty(storage, priced_product) == 6  # 10 − 4

    # La vente a généré une écriture équilibrée (inventaire permanent).
    tb = owner_client.get("/api/v1/accounting/trial-balance")
    assert tb.status_code == 200 and tb.data["totalDebit"] == tb.data["totalCredit"]
    assert tb.data["totalDebit"] > 0


def test_sale_retrieve_by_uuid_includes_lines(owner_client, store, priced_product):
    created = owner_client.post("/api/v1/sales",
                                {"storeId": store.pk, "lines": [{"productId": priced_product.pk, "quantity": 2}]},
                                format="json").data
    got = owner_client.get(f"/api/v1/sales/uuid:{created['uuid']}")
    assert got.status_code == 200
    assert len(got.data["lines"]) == 1 and got.data["lines"][0]["quantity"] == 2


def test_seller_cannot_deliver(seller_client, owner_client, store, storage, priced_product, owner):
    from inventory import services as inv
    inv.opening(storage=storage, product=priced_product, quantity=5, unit_cost=600, insert_by=owner.anchor)
    sid = owner_client.post("/api/v1/sales",
                            {"storeId": store.pk, "lines": [{"productId": priced_product.pk, "quantity": 1}]},
                            format="json").data["id"]
    owner_client.post(f"/api/v1/sales/{sid}/pay", {"paymentType": "CASH"}, format="json")
    resp = seller_client.post(f"/api/v1/sales/{sid}/deliver", {}, format="json")
    assert resp.status_code == 403  # livraison réservée DEP/GER/PRO (RG-X6)


def test_sale_documents_are_not_deletable(owner_client, store, priced_product):
    sid = owner_client.post("/api/v1/sales",
                            {"storeId": store.pk, "lines": [{"productId": priced_product.pk, "quantity": 1}]},
                            format="json").data["id"]
    assert owner_client.delete(f"/api/v1/sales/{sid}").status_code == 405  # pas de DELETE (§13.1)


def test_put_updates_init_sale_then_refused_after_pay(owner_client, store, priced_product):
    sid = owner_client.post("/api/v1/sales",
                            {"storeId": store.pk, "lines": [{"productId": priced_product.pk, "quantity": 1}]},
                            format="json").data["id"]
    upd = owner_client.put(f"/api/v1/sales/{sid}",
                           {"lines": [{"productId": priced_product.pk, "quantity": 3}]}, format="json")
    assert upd.status_code == 200
    assert upd.data["totalAmount"] == 3000 and len(upd.data["lines"]) == 1

    owner_client.post(f"/api/v1/sales/{sid}/pay", {"paymentType": "CASH"}, format="json")
    again = owner_client.put(f"/api/v1/sales/{sid}",
                             {"lines": [{"productId": priced_product.pk, "quantity": 9}]}, format="json")
    assert again.status_code == 422  # init seulement
    assert owner_client.patch(f"/api/v1/sales/{sid}", {}, format="json").status_code == 405


# --- Achat : cycle → réception → paiement ------------------------------------

def test_purchase_flow_receives_stock_and_pays_supplier(owner_client, storage, priced_product,
                                                         supplier, funded_coffre, period):
    created = owner_client.post("/api/v1/purchases",
                                {"storageId": storage.pk, "supplierId": supplier.pk,
                                 "lines": [{"productId": priced_product.pk, "quantityOrdered": 20, "unitPrice": 700}]},
                                format="json")
    assert created.status_code == 201
    pid = created.data["id"]
    assert created.data["totalAmount"] == 14000  # 20 × 700

    for _ in range(4):  # DRAFT → … → DELIVERED
        assert owner_client.post(f"/api/v1/purchases/{pid}/advance", {}, format="json").status_code == 200
    received = owner_client.post(f"/api/v1/purchases/{pid}/receive", {}, format="json")
    assert received.status_code == 200 and received.data["status"] == "RECEIVED"
    assert _stock_qty(storage, priced_product) == 20

    pay = owner_client.post(f"/api/v1/purchases/{pid}/pay",
                            {"amount": 14000, "coffreId": funded_coffre.pk, "mode": "CASH"}, format="json")
    assert pay.status_code == 200


def test_purchase_overpay_rejected(owner_client, storage, priced_product, supplier, funded_coffre):
    pid = owner_client.post("/api/v1/purchases",
                            {"storageId": storage.pk, "supplierId": supplier.pk,
                             "lines": [{"productId": priced_product.pk, "quantityOrdered": 1, "unitPrice": 500}]},
                            format="json").data["id"]
    resp = owner_client.post(f"/api/v1/purchases/{pid}/pay",
                             {"amount": 999999, "coffreId": funded_coffre.pk}, format="json")
    assert resp.status_code == 422 and resp.data["code"] == "BUSINESS_RULE"


# --- Stock : lecture, ajustement, transfert ----------------------------------

def test_stock_list_and_adjustment(owner_client, storage, priced_product, owner):
    from inventory import services as inv
    inv.opening(storage=storage, product=priced_product, quantity=8, unit_cost=600, insert_by=owner.anchor)
    listing = owner_client.get("/api/v1/stocks")
    assert any(r["productId"] == priced_product.pk and r["quantity"] == 8 for r in listing.data["results"])

    adj = owner_client.post("/api/v1/stock-movements/adjustments",
                            {"storageId": storage.pk, "productId": priced_product.pk,
                             "direction": "OUT", "quantity": 3, "note": "casse"}, format="json")
    assert adj.status_code == 201
    assert _stock_qty(storage, priced_product) == 5


def test_adjustment_requires_reason(owner_client, storage, priced_product, owner):
    from inventory import services as inv
    inv.opening(storage=storage, product=priced_product, quantity=5, unit_cost=600, insert_by=owner.anchor)
    resp = owner_client.post("/api/v1/stock-movements/adjustments",
                             {"storageId": storage.pk, "productId": priced_product.pk,
                              "direction": "OUT", "quantity": 1, "note": ""}, format="json")
    assert resp.status_code == 422  # motif obligatoire (RG-S7)


def _second_product(company, priced_product, owner):
    from catalog.models import Product
    return Product.objects.create(product_type=priced_product.product_type, company=company,
                                  name="Sucre", code="P2", insert_date=dt.date(2026, 1, 1),
                                  insert_by=owner.anchor)


def test_transfer_document_flow(owner_client, company, storage, priced_product, owner):
    """Transfert document : préparation → envoi (sortie source) → réception avec perte (RG-S10)."""
    from inventory import services as inv
    from places.models import Storage
    dst = Storage.objects.create(name="Boutique", code="D2", address="a", level=2, company=company)
    sugar = _second_product(company, priced_product, owner)
    inv.opening(storage=storage, product=priced_product, quantity=10, unit_cost=600, insert_by=owner.anchor)
    inv.opening(storage=storage, product=sugar, quantity=4, unit_cost=900, insert_by=owner.anchor)

    made = owner_client.post("/api/v1/transfers", {
        "sourceStorageId": storage.pk, "destinationStorageId": dst.pk, "note": "Réassort",
        "lines": [{"productId": priced_product.pk, "quantity": 3}, {"productId": sugar.pk, "quantity": 4}],
    }, format="json")
    assert made.status_code == 201, made.data
    tid = made.data["id"]
    assert made.data["status"] == "PREPARATION" and _stock_qty(storage, priced_product) == 10

    # Préparation : les lignes se modifient encore (PUT).
    edited = owner_client.put(f"/api/v1/transfers/{tid}", {
        "lines": [{"productId": priced_product.pk, "quantity": 5}, {"productId": sugar.pk, "quantity": 4}],
    }, format="json")
    assert edited.status_code == 200, edited.data

    sent = owner_client.post(f"/api/v1/transfers/{tid}/send", {}, format="json")
    assert sent.status_code == 200 and sent.data["status"] == "SENT"
    assert sent.data["reference"].startswith("TR-")
    assert _stock_qty(storage, priced_product) == 5 and _stock_qty(dst, priced_product) == 0
    assert owner_client.put(f"/api/v1/transfers/{tid}", {"lines": []}, format="json").status_code == 422

    rice_line = next(line for line in sent.data["lines"] if line["product"] == priced_product.pk)
    no_reason = owner_client.post(f"/api/v1/transfers/{tid}/receive",
                                  {"receivedQuantities": {rice_line["id"]: 4}}, format="json")
    assert no_reason.status_code == 422  # perte sans motif (RG-S7)
    got = owner_client.post(f"/api/v1/transfers/{tid}/receive",
                            {"receivedQuantities": {rice_line["id"]: 4}, "lossReason": "casse"},
                            format="json")
    assert got.status_code == 200 and got.data["status"] == "RECEIVED"
    assert _stock_qty(dst, priced_product) == 4 and _stock_qty(dst, sugar) == 4
    listed = owner_client.get("/api/v1/transfers?status=RECEIVED").data["results"]
    assert [t["id"] for t in listed] == [tid]


def test_transfer_send_refused_beyond_stock(owner_client, company, storage, priced_product, owner):
    from inventory import services as inv
    from places.models import Storage
    dst = Storage.objects.create(name="Boutique", code="D2", address="a", level=2, company=company)
    inv.opening(storage=storage, product=priced_product, quantity=2, unit_cost=600, insert_by=owner.anchor)
    made = owner_client.post("/api/v1/transfers", {
        "sourceStorageId": storage.pk, "destinationStorageId": dst.pk,
        "lines": [{"productId": priced_product.pk, "quantity": 3}],
    }, format="json")
    resp = owner_client.post(f"/api/v1/transfers/{made.data['id']}/send", {}, format="json")
    assert resp.status_code == 422  # stock négatif interdit (RG-S3)
    assert _stock_qty(storage, priced_product) == 2


# --- Compta : période & balance ----------------------------------------------

def test_close_period_blocks_posting(owner_client, company, period, store, storage, priced_product, owner):
    close = owner_client.post(f"/api/v1/accounting-periods/{period.pk}/close", {}, format="json")
    assert close.status_code == 200 and close.data["status"] == "CLOSED"
    # Une vente livrée en période close est refusée (l'écriture casse la transaction, RG-K4).
    from inventory import services as inv
    inv.opening(storage=storage, product=priced_product, quantity=5, unit_cost=600, insert_by=owner.anchor)
    sid = owner_client.post("/api/v1/sales",
                            {"storeId": store.pk, "lines": [{"productId": priced_product.pk, "quantity": 1}],
                             "saleDate": "2026-05-01"}, format="json").data["id"]
    owner_client.post(f"/api/v1/sales/{sid}/pay", {"paymentType": "CASH"}, format="json")
    resp = owner_client.post(f"/api/v1/sales/{sid}/deliver", {}, format="json")
    assert resp.status_code == 422  # période close (RG-K4)
