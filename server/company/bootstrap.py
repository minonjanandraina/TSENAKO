"""Démarrage d'une société : le minimum pour vendre dès la première connexion (RG-X14).

Partagé par l'inscription en libre-service (``POST /auth/signup``) et ``seed_demo`` :
rôles de départ + rôle propriétaire, un dépôt, un point de vente, une caisse, un coffre, la
période comptable de l'année en cours, les paramètres par défaut et quelques catégories de
base (modifiables). Ni produit ni client : la société les saisit elle-même.

Idempotent (``get_or_create``) : rejouer ne crée pas de doublon.
"""
from __future__ import annotations

import datetime as dt

from accounts.privileges import install_default_roles
from cashdesk.models import CashRegister, Coffre
from catalog.models import ProductType
from company.models import CompanySetting, UserRole
from gl.models import AccountingPeriod, PeriodStatus
from places.models import Storage, Store

DEFAULT_SETTINGS = [
    ("DISCOUNT_MAX_PERCENT", "10"),
    ("SYNC_CONFLICT_POLICY", "ASK"),
    ("EXPENSE_PROOF_MIN_AMOUNT", "50000"),
    ("REQUIRE_PRODUCT_PHOTO", "0"),
]

BASE_CATEGORIES = [
    ("ALI", "Alimentation"),
    ("BOI", "Boissons"),
    ("HYG", "Hygiène et entretien"),
    ("DIV", "Divers"),
]


def bootstrap_company(company, owner_anchor, *, address: str = "", today: dt.date | None = None):
    """Installe le nécessaire pour vendre ; renvoie ``{"storage", "store"}``."""
    today = today or dt.date.today()
    roles = install_default_roles(company)
    UserRole.objects.get_or_create(user=owner_anchor, role=roles["OWNER"],
                                   defaults={"insert_date": today})

    storage, _ = Storage.objects.get_or_create(
        company=company, code="D1", defaults=dict(name="Dépôt central", address=address, level=1),
    )
    store, _ = Store.objects.get_or_create(
        company=company, code="S1",
        defaults=dict(name="Point de vente 1", address=address, default_storage=storage),
    )
    Coffre.objects.get_or_create(company=company, name="Coffre principal")
    CashRegister.objects.get_or_create(store=store, name="Caisse 1")
    AccountingPeriod.objects.get_or_create(
        company=company, name=str(today.year),
        defaults=dict(start_date=dt.date(today.year, 1, 1), end_date=dt.date(today.year, 12, 31),
                      status=PeriodStatus.OPEN),
    )
    for key, value in DEFAULT_SETTINGS:
        CompanySetting.objects.get_or_create(company=company, setting_key=key,
                                             defaults={"setting_value": value})
    for code, name in BASE_CATEGORIES:
        ProductType.objects.get_or_create(
            company=company, code=code,
            defaults={"name": name, "insert_date": today, "insert_by": owner_anchor},
        )
    return {"storage": storage, "store": store}
