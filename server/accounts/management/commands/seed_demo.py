"""Amorçage d'un jeu de démonstration pour tester l'API et la synchro en local.

Idempotent (``get_or_create``). Crée une société, un propriétaire (OWNER), les rôles, un
dépôt + point de vente, un coffre et une période comptable ouverte. À n'utiliser qu'en dev.

    python manage.py seed_demo
"""
import datetime as dt

from django.contrib.auth.models import User as AuthUser
from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Account
from cashdesk.models import CashRegister, Coffre
from catalog.models import Product, ProductParameters, ProductType
from accounts.privileges import install_default_roles
from company.models import Company, CompanySetting, User, UserRole
from customers.models import Customer
from gl.models import AccountingPeriod, PeriodStatus
from places.models import Storage, Store
from purchases.models import Supplier

class Command(BaseCommand):
    help = "Crée un jeu de démonstration (société, propriétaire, rôles, lieux) en local."

    @transaction.atomic
    def handle(self, *args, **options):
        auth_user, auth_created = AuthUser.objects.get_or_create(username="owner")
        if auth_created:
            auth_user.set_password("owner12345")
            auth_user.save()

        # Idempotent : réutiliser l'ancre du compte existant plutôt que d'en recréer une.
        account = Account.objects.filter(auth_user=auth_user).select_related("anchor", "company").first()
        if account is not None:
            owner_anchor, company = account.anchor, account.company
            self.stdout.write(self.style.WARNING("Compte owner déjà présent — réutilisé."))
        else:
            owner_anchor = User.objects.create()
            company = Company.objects.filter(code="DEMO").first() or Company.objects.create(
                name="Boutique Démo", code="DEMO", owner=owner_anchor, nif="NIF-DEMO",
                stat="STAT-DEMO", address="Antananarivo", creation_date=dt.date(2026, 1, 1),
            )
            account = Account.objects.create(auth_user=auth_user, anchor=owner_anchor, company=company)

        roles = install_default_roles(company)  # rôles de départ et leurs privilèges (RG-X6)
        UserRole.objects.get_or_create(user=account.anchor, role=roles["OWNER"],
                                       defaults={"insert_date": dt.date.today()})

        storage, _ = Storage.objects.get_or_create(
            company=company, code="D1",
            defaults=dict(name="Dépôt central", address="Antananarivo", level=1),
        )
        store, _ = Store.objects.get_or_create(
            company=company, code="S1",
            defaults=dict(name="Point de vente 1", address="Antananarivo", default_storage=storage),
        )
        Coffre.objects.get_or_create(company=company, name="Coffre principal")
        CashRegister.objects.get_or_create(store=store, name="Caisse 1")
        AccountingPeriod.objects.get_or_create(
            company=company, name="2026",
            defaults=dict(start_date=dt.date(2026, 1, 1), end_date=dt.date(2026, 12, 31),
                          status=PeriodStatus.OPEN),
        )

        # --- Paramètres société (RG-X11) -------------------------------------
        for key, value in [
            ("DISCOUNT_MAX_PERCENT", "10"),
            ("SYNC_CONFLICT_POLICY", "ASK"),
            ("EXPENSE_PROOF_MIN_AMOUNT", "50000"),
            ("REQUIRE_PRODUCT_PHOTO", "0"),
        ]:
            CompanySetting.objects.get_or_create(
                company=company, setting_key=key, defaults={"setting_value": value}
            )

        # --- Catalogue : catégories, produits, prix --------------------------
        cat_boi, _ = ProductType.objects.get_or_create(code="BOI", defaults={"name": "Boissons"})
        cat_ali, _ = ProductType.objects.get_or_create(code="ALI", defaults={"name": "Alimentation"})

        catalogue = [
            (cat_ali, "P1", "Riz 1kg", "KG", 2800, 3500, 2500),
            (cat_ali, "P2", "Huile 1L", "L", 9000, 11000, 8200),
            (cat_ali, "P3", "Sucre 1kg", "KG", 4500, 5500, 4100),
            (cat_boi, "P4", "Eau 1,5L", "PIECE", 1500, 2000, 1200),
            (cat_boi, "P5", "Soda 33cl", "PIECE", 2000, 2500, 1700),
        ]
        for ptype, code, name, unit, retail, retail_max, wholesale in catalogue:
            product, made = Product.objects.get_or_create(
                company=company, code=code,
                defaults=dict(product_type=ptype, name=name, unit=unit,
                              insert_date=dt.date(2026, 1, 1), insert_by=owner_anchor),
            )
            if made:
                ProductParameters.objects.create(
                    product=product, retail_sales_amount=retail, retail_price_max=retail_max,
                    wholesale_price=wholesale, is_active=True,
                    date_valid_from=dt.date(2026, 1, 1),
                )

        # --- Partenaires -----------------------------------------------------
        for code, name, phone, limit in [
            ("CL1", "Épicerie Rakoto", "+261340000001", 200000),
            ("CL2", "Cantine Hery", "+261340000002", 500000),
            ("CL3", "Client comptant", None, None),
        ]:
            Customer.objects.get_or_create(
                company=company, name=name,
                defaults=dict(phone=phone, credit_limit=limit, insert_by=owner_anchor),
            )
        for name, phone in [("Grossiste Analakely", "+261340000010"),
                            ("Importateur Tana", "+261340000011")]:
            Supplier.objects.get_or_create(
                company=company, name=name, defaults=dict(phone=phone, insert_by=owner_anchor)
            )

        self.stdout.write(self.style.SUCCESS(
            "Jeu de démonstration prêt.\n"
            "  Identifiant : owner\n"
            "  Mot de passe : owner12345\n"
            "  Société : Boutique Démo (code DEMO)\n"
            "  Rôle : OWNER (PRO) — accès complet"
        ))
