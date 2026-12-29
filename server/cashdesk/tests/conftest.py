import datetime as dt

import pytest

from catalog.models import Product, ProductParameters, ProductType
from cashdesk.models import CashRegister, Coffre, ExpenseCategory
from company.models import Company, User
from customers.models import Customer
from inventory import services as inventory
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
def storage(company):
    return Storage.objects.create(name="Dépôt", code="D1", address="a", level=1, company=company)


@pytest.fixture
def store(company, storage):
    return Store.objects.create(
        name="PDV", code="S1", address="a", default_storage=storage, company=company
    )


@pytest.fixture
def coffre(company):
    return Coffre.objects.create(name="Coffre", company=company)


@pytest.fixture
def cash_register(store):
    return CashRegister.objects.create(name="Caisse 1", store=store)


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
def stocked_product(product, storage):
    inventory.opening(storage=storage, product=product, quantity=100, unit_cost=800)
    return product


@pytest.fixture
def customer(company):
    return Customer.objects.create(name="Rakoto", company=company, credit_limit=None)


@pytest.fixture
def expense_category(company):
    return ExpenseCategory.objects.create(name="Transport", company=company)
