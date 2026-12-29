import datetime as dt

import pytest

from catalog.models import Product, ProductType
from company.models import Company, User
from places.models import Storage, Store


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
def product_type(company):
    return ProductType.objects.create(company=company, name="Divers", code="DIV")


@pytest.fixture
def product(company, product_type, user):
    return Product.objects.create(
        product_type=product_type, company=company, name="Riz", code="P1",
        insert_date=dt.date(2026, 1, 1), insert_by=user,
    )


@pytest.fixture
def storage(company):
    return Storage.objects.create(name="Dépôt", code="D1", address="a", level=1, company=company)


@pytest.fixture
def store(company, storage):
    return Store.objects.create(name="PDV", code="S1", address="a", default_storage=storage, company=company)
