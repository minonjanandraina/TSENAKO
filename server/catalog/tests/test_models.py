"""Tests des modèles référentiels : unicité du MCD et colonnes de synchro."""
import datetime as dt
import uuid

import pytest
from django.db import IntegrityError

from catalog.models import Product, ProductType
from company.models import Company, User


def _company():
    owner = User.objects.create()
    return Company.objects.create(
        name="Boutique", code="C1", owner=owner, nif="NIF1", stat="STAT1",
        address="Antananarivo", creation_date=dt.date(2026, 1, 1),
    )


def _product(company, code="P1", barcode=None):
    ptype = ProductType.objects.create(company=company, name="Divers", code="DIV")
    return Product.objects.create(
        product_type=ptype, company=company, name="Riz", code=code,
        insert_date=dt.date(2026, 1, 1), insert_by=User.objects.create(), barcode=barcode,
    )


@pytest.mark.django_db
def test_uuid_and_sync_columns_auto_set():
    company = _company()
    assert isinstance(company.uuid, uuid.UUID)      # uuid auto
    assert company.is_deleted is False               # défaut sync complète
    assert company.updated_at is not None            # updatedAt posé
    assert company.synced_at is None                 # pas encore synchronisé


@pytest.mark.django_db
def test_product_code_unique_per_company():
    company = _company()
    _product(company, code="P1")
    with pytest.raises(IntegrityError):
        _product(company, code="P1")  # même (company, code) → refus


@pytest.mark.django_db
def test_product_barcode_unique_but_multiple_nulls_allowed():
    company = _company()
    _product(company, code="P1", barcode=None)
    _product(company, code="P2", barcode=None)       # plusieurs barcode NULL OK
    _product(company, code="P3", barcode="123")
    with pytest.raises(IntegrityError):
        _product(company, code="P4", barcode="123")  # barcode dupliqué → refus


@pytest.mark.django_db
def test_different_companies_can_reuse_code():
    c1 = _company()
    c2 = _company()
    _product(c1, code="P1")
    _product(c2, code="P1")  # même code, société différente → OK
    assert Product.objects.filter(code="P1").count() == 2
