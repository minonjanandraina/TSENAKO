import datetime as dt

import pytest

from catalog.models import Product, ProductParameters, ProductType
from cashdesk.models import Coffre
from cashdesk import services as cashdesk
from cashdesk.models import CoffreSourceType
from company.models import Company, User
from places.models import Storage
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
def storage(company):
    return Storage.objects.create(name="Dépôt", code="D1", address="a", level=1, company=company)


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
def funded_coffre(company, user):
    """Coffre alimenté à 1 000 000 Ar (espèces) pour payer les fournisseurs."""
    coffre = Coffre.objects.create(name="Coffre", company=company)
    cashdesk.coffre_in(coffre=coffre, amount=1_000_000, source_type=CoffreSourceType.MANUAL, insert_by=user)
    return coffre
