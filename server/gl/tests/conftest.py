import datetime as dt

import pytest

from catalog.models import Product, ProductParameters, ProductType
from cashdesk.models import CashRegister, Coffre
from cashdesk import services as cashdesk
from cashdesk.models import CoffreSourceType
from company.models import Company, User
from gl import services as gl
from places.models import Storage, Store
from purchases.models import Supplier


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
def period(company):
    """Période comptable ouverte couvrant toute l'année 2026 (RG-K4)."""
    return gl.open_period(
        company=company, name="2026", start_date=dt.date(2026, 1, 1), end_date=dt.date(2026, 12, 31),
    )


@pytest.fixture
def storage(company):
    return Storage.objects.create(name="Dépôt", code="D1", address="a", level=1, company=company)


@pytest.fixture
def store(company, storage):
    return Store.objects.create(name="PDV", code="S1", address="a", default_storage=storage, company=company)


@pytest.fixture
def supplier(company):
    return Supplier.objects.create(name="Grossiste", company=company)


@pytest.fixture
def product(company, user):
    ptype = ProductType.objects.create(company=company, name="Divers", code="DIV")
    p = Product.objects.create(
        product_type=ptype, company=company, name="Riz", code="P1",
        insert_date=dt.date(2026, 1, 1), insert_by=user,
    )
    ProductParameters.objects.create(
        product=p, retail_sales_amount=1000, retail_price_max=1500, wholesale_price=900,
        is_active=True,
    )
    return p


@pytest.fixture
def coffre(company, user):
    c = Coffre.objects.create(name="Coffre", company=company)
    cashdesk.coffre_in(coffre=c, amount=1_000_000, source_type=CoffreSourceType.MANUAL, insert_by=user)
    return c


@pytest.fixture
def cash_register(store):
    return CashRegister.objects.create(name="Caisse", store=store)
