"""Endpoint /sale-returns (§13.6) : création + validation via REST."""
import datetime as dt

import pytest

TODAY = dt.date.today().isoformat()


@pytest.fixture
def booked_sale_id(owner_client, store, storage, priced_product, owner):
    from inventory import services as inv
    inv.opening(storage=storage, product=priced_product, quantity=10, unit_cost=600, insert_by=owner.anchor)
    sid = owner_client.post("/api/v1/sales",
                            {"storeId": store.pk, "lines": [{"productId": priced_product.pk, "quantity": 5}],
                             "saleDate": TODAY}, format="json").data["id"]
    owner_client.post(f"/api/v1/sales/{sid}/pay", {"paymentType": "CASH"}, format="json")
    owner_client.post(f"/api/v1/sales/{sid}/deliver", {}, format="json")
    return sid


def _sale_line_id(owner_client, sid):
    return owner_client.get(f"/api/v1/sales/{sid}").data["lines"][0]["id"]


def test_create_and_validate_return(owner_client, booked_sale_id, storage, priced_product, period):
    line_id = _sale_line_id(owner_client, booked_sale_id)
    created = owner_client.post("/api/v1/sale-returns",
                                {"saleId": booked_sale_id, "reason": "abîmé", "refundMode": "CREDIT_NOTE",
                                 "lines": [{"saleLineId": line_id, "quantity": 2}]}, format="json")
    assert created.status_code == 201
    assert created.data["totalAmount"] == 2000
    rid = created.data["id"]

    validated = owner_client.post(f"/api/v1/sale-returns/{rid}/validate", {}, format="json")
    assert validated.status_code == 200 and validated.data["status"] == "VALIDATED"

    from inventory.models import Stock
    assert Stock.objects.get(storage=storage, product=priced_product).quantity == 7  # 5 + 2 remis


def test_returnable_quantity_reflects_validated_returns(owner_client, booked_sale_id, period):
    sale = owner_client.get(f"/api/v1/sales/{booked_sale_id}").data
    line = sale["lines"][0]
    assert line["returnableQuantity"] == 5  # rien retourné encore (5 vendus)

    owner_client.post(
        "/api/v1/sale-returns",
        {"saleId": booked_sale_id, "reason": "x", "refundMode": "CREDIT_NOTE",
         "lines": [{"saleLineId": line["id"], "quantity": 2}]},
        format="json",
    )  # DRAFT : pas encore déduit
    assert owner_client.get(f"/api/v1/sales/{booked_sale_id}").data["lines"][0]["returnableQuantity"] == 5

    # Valider le retour créé ci-dessus → la quantité retournable baisse.
    ret_id = owner_client.get("/api/v1/sale-returns").data["results"][0]["id"]
    owner_client.post(f"/api/v1/sale-returns/{ret_id}/validate", {}, format="json")
    assert owner_client.get(f"/api/v1/sales/{booked_sale_id}").data["lines"][0]["returnableQuantity"] == 3


def test_return_over_quantity_is_422(owner_client, booked_sale_id):
    line_id = _sale_line_id(owner_client, booked_sale_id)
    resp = owner_client.post("/api/v1/sale-returns",
                             {"saleId": booked_sale_id, "reason": "x",
                              "lines": [{"saleLineId": line_id, "quantity": 99}]}, format="json")
    assert resp.status_code == 422


def test_seller_cannot_validate_return(seller_client, owner_client, booked_sale_id, period):
    line_id = _sale_line_id(owner_client, booked_sale_id)
    rid = owner_client.post("/api/v1/sale-returns",
                            {"saleId": booked_sale_id, "reason": "x", "refundMode": "CREDIT_NOTE",
                             "lines": [{"saleLineId": line_id, "quantity": 1}]}, format="json").data["id"]
    assert seller_client.post(f"/api/v1/sale-returns/{rid}/validate", {}, format="json").status_code == 403
