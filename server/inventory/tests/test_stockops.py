"""Inventaire physique (RG-S6) et réappro inter-dépôts (RG-S8)."""
import datetime as dt

import pytest

from catalog.models import Product, ProductType
from company.models import Company, User
from inventory import counts, replenishment, services, transfers
from inventory.models import (
    MovementType,
    ReplenishmentRequest,
    SourceType,
    Stock,
    StockCount,
    StockMovement,
    Transfer,
)
from places.models import Storage


@pytest.fixture
def user(db):
    return User.objects.create()


@pytest.fixture
def company(user):
    return Company.objects.create(
        name="Boutique", code="C1", owner=user, nif="N", stat="S",
        address="Tana", creation_date=dt.date(2026, 1, 1),
    )


@pytest.fixture
def product(company, user):
    ptype = ProductType.objects.create(company=company, name="Divers", code="DIV")
    return Product.objects.create(
        product_type=ptype, company=company, name="Riz", code="P1",
        insert_date=dt.date(2026, 1, 1), insert_by=user,
    )


@pytest.fixture
def depot(company):
    return Storage.objects.create(name="Dépôt central", code="D1", address="a", level=1, company=company)


@pytest.fixture
def boutique_storage(company):
    return Storage.objects.create(name="Réserve PDV", code="D2", address="a", level=2, company=company)


def _qty(storage, product):
    row = Stock.objects.filter(storage=storage, product=product).first()
    return row.quantity if row else 0.0


# --- Inventaire (StockCount, RG-S6) ------------------------------------------

def test_start_count_is_draft_without_reference(depot, product, user):
    c = counts.start_count(
        storage=depot, insert_by=user, lines=[{"product": product, "counted_qty": 50}],
    )
    assert c.status == StockCount.Status.DRAFT
    assert c.reference is None
    assert c.lines.count() == 1


def test_single_draft_count_per_storage(depot, product, user):
    counts.start_count(storage=depot, insert_by=user, lines=[{"product": product, "counted_qty": 1}])
    with pytest.raises(ValueError):
        counts.start_count(storage=depot, insert_by=user, lines=[{"product": product, "counted_qty": 2}])


def test_validate_surplus_generates_adjust_in(depot, product, user):
    services.opening(storage=depot, product=product, quantity=100, unit_cost=1000)
    c = counts.start_count(storage=depot, insert_by=user, lines=[{"product": product, "counted_qty": 110}])
    counts.validate_count(c, validated_by=user)
    c.refresh_from_db()
    assert c.status == StockCount.Status.VALIDATED
    assert c.reference == "INV-000001"
    line = c.lines.get()
    assert line.theoretical_qty == 100 and line.difference == 10
    mv = StockMovement.objects.get(source_type=SourceType.COUNT, source_id=c.pk)
    assert mv.type == MovementType.ADJUST_IN and mv.quantity == 10
    assert _qty(depot, product) == 110


def test_validate_shortage_generates_adjust_out(depot, product, user):
    services.opening(storage=depot, product=product, quantity=100, unit_cost=1000)
    c = counts.start_count(storage=depot, insert_by=user, lines=[{"product": product, "counted_qty": 80}])
    counts.validate_count(c, validated_by=user)
    mv = StockMovement.objects.get(source_type=SourceType.COUNT, source_id=c.pk)
    assert mv.type == MovementType.ADJUST_OUT and mv.quantity == 20
    assert _qty(depot, product) == 80


def test_theoretical_reread_at_validation(depot, product, user):
    # Stock 100 au comptage, compté 100 ; une sortie de 30 survient avant validation.
    services.opening(storage=depot, product=product, quantity=100, unit_cost=1000)
    c = counts.start_count(storage=depot, insert_by=user, lines=[{"product": product, "counted_qty": 100}])
    services.adjust_out(storage=depot, product=product, quantity=30, note="vente", insert_by=user)
    assert _qty(depot, product) == 70
    counts.validate_count(c, validated_by=user)
    line = c.lines.get()
    assert line.theoretical_qty == 70 and line.difference == 30  # relu à la validation (RG-S6)
    assert _qty(depot, product) == 100  # ajustement +30 ramène au compté


def test_equal_count_generates_no_movement(depot, product, user):
    services.opening(storage=depot, product=product, quantity=100, unit_cost=1000)
    c = counts.start_count(storage=depot, insert_by=user, lines=[{"product": product, "counted_qty": 100}])
    counts.validate_count(c, validated_by=user)
    assert not StockMovement.objects.filter(source_type=SourceType.COUNT, source_id=c.pk).exists()


def test_cancel_draft_count(depot, product, user):
    c = counts.start_count(storage=depot, insert_by=user, lines=[{"product": product, "counted_qty": 1}])
    counts.cancel_count(c)
    c.refresh_from_db()
    assert c.status == StockCount.Status.CANCELLED


def test_validate_requires_draft(depot, product, user):
    services.opening(storage=depot, product=product, quantity=10, unit_cost=1)
    c = counts.start_count(storage=depot, insert_by=user, lines=[{"product": product, "counted_qty": 10}])
    counts.validate_count(c, validated_by=user)
    with pytest.raises(ValueError):
        counts.validate_count(c, validated_by=user)


# --- Réappro (ReplenishmentRequest, RG-S8) -----------------------------------

def test_submit_assigns_reference(depot, boutique_storage, product, user):
    req = replenishment.create_request(
        requester_storage=boutique_storage, supplier_storage=depot, insert_by=user,
        lines=[{"product": product, "quantity_requested": 20}],
    )
    assert req.status == ReplenishmentRequest.Status.DRAFT and req.reference is None
    replenishment.submit(req)
    req.refresh_from_db()
    assert req.status == ReplenishmentRequest.Status.REQUESTED
    assert req.reference == "RA-000001"


def test_full_cycle_transfers_stock(depot, boutique_storage, product, user):
    """Satisfaire crée un transfert en préparation ; le stock bouge à l'envoi / la réception (RG-S10)."""
    services.opening(storage=depot, product=product, quantity=100, unit_cost=1000)
    req = replenishment.create_request(
        requester_storage=boutique_storage, supplier_storage=depot, insert_by=user,
        lines=[{"product": product, "quantity_requested": 30}],
    )
    replenishment.submit(req)
    replenishment.approve(req, approved_by=user)
    assert req.lines.get().quantity_approved == 30
    tr = replenishment.fulfill(req, insert_by=user)
    req.refresh_from_db()
    assert req.status == ReplenishmentRequest.Status.FULFILLED
    assert tr.status == Transfer.Status.PREPARATION and tr.replenishment_request_id == req.pk
    assert tr.source_storage == depot and tr.destination_storage == boutique_storage
    assert _qty(depot, product) == 100            # rien ne bouge en préparation
    transfers.send(tr, sent_by=user)
    assert _qty(depot, product) == 70             # sorti du fournisseur à l'envoi
    assert _qty(boutique_storage, product) == 0   # en transit
    transfers.receive(tr, received_by=user)
    assert _qty(boutique_storage, product) == 30  # entré chez le demandeur à la réception
    movements = StockMovement.objects.filter(source_type=SourceType.TRANSFER, source_id=tr.pk)
    assert movements.count() == 2                 # transfert = 2 mouvements (RG-S4)


def test_cancelled_transfer_reopens_request(depot, boutique_storage, product, user):
    services.opening(storage=depot, product=product, quantity=100, unit_cost=1000)
    req = replenishment.create_request(
        requester_storage=boutique_storage, supplier_storage=depot, insert_by=user,
        lines=[{"product": product, "quantity_requested": 10}],
    )
    replenishment.submit(req)
    replenishment.approve(req, approved_by=user)
    tr = replenishment.fulfill(req, insert_by=user)
    transfers.cancel(tr)
    req.refresh_from_db()
    assert req.status == ReplenishmentRequest.Status.APPROVED  # à re-satisfaire


def test_approve_capped_by_available(depot, boutique_storage, product, user):
    services.opening(storage=depot, product=product, quantity=10, unit_cost=1000)
    req = replenishment.create_request(
        requester_storage=boutique_storage, supplier_storage=depot, insert_by=user,
        lines=[{"product": product, "quantity_requested": 50}],
    )
    replenishment.submit(req)
    with pytest.raises(ValueError):  # 50 > 10 disponibles (RG-S8)
        replenishment.approve(req, approved_by=user)


def test_approve_partial_quantity(depot, boutique_storage, product, user):
    services.opening(storage=depot, product=product, quantity=100, unit_cost=1000)
    req = replenishment.create_request(
        requester_storage=boutique_storage, supplier_storage=depot, insert_by=user,
        lines=[{"product": product, "quantity_requested": 40}],
    )
    replenishment.submit(req)
    line_id = req.lines.get().pk
    replenishment.approve(req, approved_by=user, approved_quantities={line_id: 25})
    tr = replenishment.fulfill(req, insert_by=user)
    assert tr.lines.get().quantity_sent == 25


def test_reject_request(depot, boutique_storage, product, user):
    req = replenishment.create_request(
        requester_storage=boutique_storage, supplier_storage=depot, insert_by=user,
        lines=[{"product": product, "quantity_requested": 5}],
    )
    replenishment.submit(req)
    replenishment.reject(req, approved_by=user, reason="rupture")
    req.refresh_from_db()
    assert req.status == ReplenishmentRequest.Status.REJECTED


def test_same_storage_rejected(depot, product, user):
    with pytest.raises(ValueError):
        replenishment.create_request(
            requester_storage=depot, supplier_storage=depot, insert_by=user,
            lines=[{"product": product, "quantity_requested": 1}],
        )


# --- Transfert entre dépôts (document Transfer, RG-S10) ----------------------

def _transfer(depot, boutique_storage, product, user, qty=10):
    return transfers.create_transfer(
        source_storage=depot, destination_storage=boutique_storage, insert_by=user,
        lines=[{"product": product, "quantity_sent": qty}],
    )


def test_transfer_send_then_receive_moves_stock_at_each_step(depot, boutique_storage, product, user):
    services.opening(storage=depot, product=product, quantity=50, unit_cost=800)
    tr = _transfer(depot, boutique_storage, product, user)
    assert tr.status == Transfer.Status.PREPARATION and tr.reference is None
    transfers.send(tr, sent_by=user)
    tr.refresh_from_db()
    assert tr.status == Transfer.Status.SENT and tr.reference == "TR-000001"
    assert tr.lines.get().unit_cost == 800        # CMUP source figé à l'envoi
    assert _qty(depot, product) == 40 and _qty(boutique_storage, product) == 0
    transfers.receive(tr, received_by=user)
    tr.refresh_from_db()
    assert tr.status == Transfer.Status.RECEIVED
    assert _qty(boutique_storage, product) == 10
    assert Stock.objects.get(storage=boutique_storage, product=product).avg_cost == 800


def test_transfer_send_refused_beyond_stock(depot, boutique_storage, product, user):
    services.opening(storage=depot, product=product, quantity=5, unit_cost=800)
    tr = _transfer(depot, boutique_storage, product, user, qty=8)
    with pytest.raises(ValueError):               # stock négatif interdit (RG-S3)
        transfers.send(tr, sent_by=user)
    tr.refresh_from_db()
    assert tr.status == Transfer.Status.PREPARATION and _qty(depot, product) == 5


def test_transfer_loss_in_transit_needs_reason_and_is_traced(depot, boutique_storage, product, user):
    services.opening(storage=depot, product=product, quantity=50, unit_cost=800)
    tr = _transfer(depot, boutique_storage, product, user)
    transfers.send(tr, sent_by=user)
    line_id = tr.lines.get().pk
    with pytest.raises(ValueError):               # écart sans motif (RG-S7)
        transfers.receive(tr, received_by=user, received_quantities={line_id: 7})
    with pytest.raises(ValueError):               # reçu > envoyé (RG-S10)
        transfers.receive(tr, received_by=user, received_quantities={line_id: 11}, loss_reason="x")
    transfers.receive(tr, received_by=user, received_quantities={line_id: 7}, loss_reason="casse")
    assert _qty(boutique_storage, product) == 7
    assert tr.lines.get().quantity_received == 7
    loss = StockMovement.objects.get(source_id=tr.pk, type=MovementType.ADJUST_OUT)
    assert loss.quantity == 3 and "casse" in loss.note


def test_transfer_cancel_only_in_preparation(depot, boutique_storage, product, user):
    services.opening(storage=depot, product=product, quantity=50, unit_cost=800)
    tr = _transfer(depot, boutique_storage, product, user)
    transfers.send(tr, sent_by=user)
    with pytest.raises(ValueError):               # envoyé : on réceptionne, on n'annule pas
        transfers.cancel(tr)


def test_transfer_lines_editable_only_in_preparation(depot, boutique_storage, product, user):
    services.opening(storage=depot, product=product, quantity=50, unit_cost=800)
    tr = _transfer(depot, boutique_storage, product, user)
    transfers.set_lines(tr, lines=[{"product": product, "quantity_sent": 4}])
    assert tr.lines.get().quantity_sent == 4
    transfers.send(tr, sent_by=user)
    with pytest.raises(ValueError):
        transfers.set_lines(tr, lines=[{"product": product, "quantity_sent": 5}])
