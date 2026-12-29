import datetime as dt

import pytest
from django.contrib.auth.models import User as AuthUser
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import Account
from catalog.models import ProductType
from company.models import Company, User, UserRole
from places.models import Storage, Store


@pytest.fixture
def roles(company):
    """Rôles de départ de la société, avec leurs privilèges (RG-X6)."""
    from accounts.privileges import install_default_roles
    return install_default_roles(company)


@pytest.fixture
def company(db):
    owner_anchor = User.objects.create()
    return Company.objects.create(
        name="Boutique", code="C1", owner=owner_anchor, nif="N", stat="S",
        address="Tana", creation_date=dt.date(2026, 1, 1),
    )


def _make_account(company, username, role, roles_map):
    auth_user = AuthUser.objects.create_user(username=username, password="passw0rd!")
    anchor = User.objects.create()
    account = Account.objects.create(auth_user=auth_user, anchor=anchor, company=company)
    if role:
        UserRole.objects.create(user=anchor, role=roles_map[role])
    return account


@pytest.fixture
def owner(company, roles):
    return _make_account(company, "owner", "OWNER", roles)


@pytest.fixture
def seller(company, roles):
    return _make_account(company, "seller", "SELLER", roles)


def _client(account):
    client = APIClient()
    token = AccessToken.for_user(account.auth_user)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


@pytest.fixture
def owner_client(owner):
    return _client(owner)


@pytest.fixture
def seller_client(seller):
    return _client(seller)


@pytest.fixture
def product_type(company):
    return ProductType.objects.create(company=company, name="Divers", code="DIV")


@pytest.fixture
def storage(company):
    return Storage.objects.create(name="Dépôt", code="D1", address="a", level=1, company=company)


@pytest.fixture
def store(company, storage):
    return Store.objects.create(name="PDV", code="S1", address="a", default_storage=storage, company=company)


@pytest.fixture
def priced_product(company, product_type, owner):
    from catalog.models import Product, ProductParameters
    p = Product.objects.create(product_type=product_type, company=company, name="Riz", code="P1",
                               insert_date=dt.date(2026, 1, 1), insert_by=owner.anchor)
    ProductParameters.objects.create(product=p, retail_sales_amount=1000, retail_price_max=1500,
                                     wholesale_price=900, is_active=True)
    return p


@pytest.fixture
def funded_coffre(company, owner):
    from cashdesk import services as cash
    from cashdesk.models import Coffre, CoffreSourceType
    coffre = Coffre.objects.create(name="Coffre", company=company)
    cash.coffre_in(coffre=coffre, amount=1_000_000, source_type=CoffreSourceType.MANUAL, insert_by=owner.anchor)
    return coffre


@pytest.fixture
def cash_register(store):
    from cashdesk.models import CashRegister
    return CashRegister.objects.create(name="Caisse 1", store=store)


@pytest.fixture
def period(company):
    from gl import services as gl
    return gl.open_period(company=company, name="2026",
                          start_date=dt.date(2026, 1, 1), end_date=dt.date(2026, 12, 31))


@pytest.fixture
def supplier(company, owner):
    from purchases.models import Supplier
    return Supplier.objects.create(name="Grossiste", company=company, insert_by=owner.anchor)
