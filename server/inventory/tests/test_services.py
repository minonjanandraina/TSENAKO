"""Tests du service de mouvement : upsert, CMUP, stock négatif, transfert."""
import datetime as dt

import pytest

from catalog.models import Product, ProductType
from company.models import Company, User
from inventory import services
from inventory.models import MovementType, Stock, StockMovement
from places.models import Storage


@pytest.fixture
def company(db):
    owner = User.objects.create()
    return Company.objects.create(
        name="Boutique", code="C1", owner=owner, nif="N", stat="S",
        address="Tana", creation_date=dt.date(2026, 1, 1),
    )


@pytest.fixture
def product(company):
    ptype = ProductType.objects.create(company=company, name="Divers", code="DIV")
    return Product.objects.create(
        product_type=ptype, company=company, name="Riz", code="P1",
        insert_date=dt.date(2026, 1, 1), insert_by=User.objects.create(),
    )


@pytest.fixture
def storages(company):
    s1 = Storage.objects.create(name="Dépôt 1", code="D1", address="a", level=1, company=company)
    s2 = Storage.objects.create(name="Dépôt 2", code="D2", address="a", level=2, company=company)
    return s1, s2


def _qty(storage, product):
    return Stock.objects.get(storage=storage, product=product).quantity


def _avg(storage, product):
    return Stock.objects.get(storage=storage, product=product).avg_cost


def test_no_stock_row_before_first_movement(product, storages):
    # RG-S2 : pas de pré-création.
    assert Stock.objects.count() == 0


def test_opening_creates_row_and_sets_cmup(product, storages):
    s1, _ = storages
    services.opening(storage=s1, product=product, quantity=100, unit_cost=1000)
    assert _qty(s1, product) == 100
    assert _avg(s1, product) == 1000  # stock nul -> avgCost = unitCost (RG-S9)
    assert Stock.objects.count() == 1


def test_cmup_weighted_average_on_entries(product, storages):
    s1, _ = storages
    services.opening(storage=s1, product=product, quantity=100, unit_cost=1000)
    services.record_entry(storage=s1, product=product, quantity=100, unit_cost=1200, source_type="PURCHASE")
    assert _avg(s1, product) == pytest.approx(1100)  # (100*1000+100*1200)/200
    assert _qty(s1, product) == 200


def test_exit_freezes_cmup_and_keeps_avg(product, storages):
    s1, _ = storages
    services.opening(storage=s1, product=product, quantity=100, unit_cost=1000)
    services.record_entry(storage=s1, product=product, quantity=100, unit_cost=1200, source_type="PURCHASE")
    mv = services.record_exit(storage=s1, product=product, quantity=50, source_type="SALE")
    assert mv.unit_cost == pytest.approx(1100)  # CMUP figé sur le mouvement (= SaleLine.unitCost)
    assert _avg(s1, product) == pytest.approx(1100)  # CMUP inchangé à la sortie
    assert _qty(s1, product) == 150


def test_negative_stock_refused(product, storages):
    s1, _ = storages
    services.opening(storage=s1, product=product, quantity=10, unit_cost=500)
    with pytest.raises(services.NegativeStockError):
        services.record_exit(storage=s1, product=product, quantity=11, source_type="SALE")
    assert _qty(s1, product) == 10  # inchangé : refus dans la transaction


def test_upsert_single_row_per_storage_product(product, storages):
    s1, _ = storages
    services.opening(storage=s1, product=product, quantity=10, unit_cost=500)
    services.record_entry(storage=s1, product=product, quantity=5, unit_cost=500, source_type="PURCHASE")
    assert Stock.objects.filter(storage=s1, product=product).count() == 1
    assert _qty(s1, product) == 15


def test_transfer_moves_quantity_and_cost(product, storages):
    s1, s2 = storages
    services.opening(storage=s1, product=product, quantity=100, unit_cost=800)
    out_mv, in_mv = services.transfer(
        source_storage=s1, destination_storage=s2, product=product, quantity=30
    )
    assert _qty(s1, product) == 70
    assert _qty(s2, product) == 30
    assert _avg(s2, product) == pytest.approx(800)  # entre au CMUP du dépôt source
    assert out_mv.type == MovementType.TRANSFER and in_mv.type == MovementType.TRANSFER
    assert out_mv.source_storage_id == s1.pk and out_mv.destination_storage_id == s2.pk
    assert StockMovement.objects.filter(type=MovementType.TRANSFER).count() == 2


def test_transfer_same_storage_refused(product, storages):
    s1, _ = storages
    services.opening(storage=s1, product=product, quantity=10, unit_cost=500)
    with pytest.raises(ValueError):
        services.transfer(source_storage=s1, destination_storage=s1, product=product, quantity=1)


def test_adjust_requires_reason(product, storages):
    s1, _ = storages
    services.opening(storage=s1, product=product, quantity=10, unit_cost=500)
    with pytest.raises(ValueError):
        services.adjust_out(storage=s1, product=product, quantity=1, note="")


def test_adjust_out_reduces_stock(product, storages):
    s1, _ = storages
    services.opening(storage=s1, product=product, quantity=10, unit_cost=500)
    services.adjust_out(storage=s1, product=product, quantity=3, note="casse")
    assert _qty(s1, product) == 7


def test_cmup_entry_on_depleted_stock_resets_cost(product, storages):
    s1, _ = storages
    services.opening(storage=s1, product=product, quantity=10, unit_cost=1000)
    services.record_exit(storage=s1, product=product, quantity=10, source_type="SALE")
    services.record_entry(storage=s1, product=product, quantity=5, unit_cost=600, source_type="PURCHASE")
    assert _avg(s1, product) == pytest.approx(600)  # stock nul -> avgCost = unitCost
