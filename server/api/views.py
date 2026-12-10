"""Vues REST backoffice (§13.3/13.4/13.5). Référentiels via ``ReferentialViewSet`` + endpoints
société et paramètres (utilisateurs et rôles : ``api.users``). camelCase, id/uuid, périmètre société (RG-X6).
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

OBJ = OpenApiTypes.OBJECT

from accounts.permissions import account_of, forbidden_body
from catalog import pricing
from catalog.models import Product, ProductParameters, ProductType
from company.models import CompanySetting

from .base import ReferentialViewSet, to_snake
from .serializers import (
    CashRegisterSerializer,
    CoffreSerializer,
    ExpenseCategorySerializer,
    CompanySettingSerializer,
    CustomerSerializer,
    ProductParametersSerializer,
    ProductSerializer,
    ProductTypeSerializer,
    StorageSerializer,
    StoreSerializer,
    SupplierSerializer,
)
from cashdesk.models import CashRegister, Coffre, ExpenseCategory
from customers.models import Customer
from places.models import Storage, Store
from purchases.models import Supplier


# --- Référentiels (CRUD) ------------------------------------------------------

class ProductTypeViewSet(ReferentialViewSet):
    queryset = ProductType.objects.all()
    serializer_class = ProductTypeSerializer
    company_field = None
    company_filter = None  # catégories globales (pas de company dans le MCD)


def _price_values(data) -> dict:
    """Champs de prix camelCase → snake_case (``initPrice``, ``retailSalesAmount``…)."""
    keys = ("initPrice", "retailSalesAmount", "retailPriceMax", "wholesalePrice")
    return {to_snake(k): (data or {}).get(k) for k in keys}


def _price_error(exc):
    return Response({"code": "BUSINESS_RULE", "rule": "RG-P9", "message": str(exc)}, status=422)


class ProductViewSet(ReferentialViewSet):
    """Produits. Un produit naît **avec son prix** (``prices``, RG-P9) ; un prix ne se modifie
    pas : ``POST /products/{id}/prices`` crée une nouvelle version datée (historique, RG-P6)."""

    queryset = Product.objects.all()
    serializer_class = ProductSerializer

    def create(self, request, *args, **kwargs):
        uuid = request.data.get("uuid")
        if uuid and Product.objects.filter(uuid=uuid).exists():
            return super().create(request, *args, **kwargs)  # idempotence : renvoie l'existant
        self._check_write()
        try:
            prices = pricing.clean_prices(_price_values(request.data.get("prices")))
        except ValueError as exc:
            return _price_error(exc)
        with transaction.atomic():
            response = super().create(request, *args, **kwargs)
            product = Product.objects.get(pk=response.data["id"])
            pricing.set_initial_price(
                product, {k: v for k, v in prices.items()}, insert_by=account_of(request).anchor
            )
        return response

    @extend_schema(request=OBJ, responses=OBJ, description=(
        "GET : historique des prix (plus récent d'abord, `current` = version en vigueur). "
        "POST : nouveau prix (`initPrice`, `retailSalesAmount`, `retailPriceMax`, "
        "`wholesalePrice`, `effectiveDate` facultative ≥ aujourd'hui) ; clôt la version en cours."))
    @action(detail=True, methods=["get", "post"])
    def prices(self, request, pk=None):
        product = self.get_object()
        if request.method == "POST":
            self._check_write()
            effective = request.data.get("effectiveDate")
            try:
                effective = dt.date.fromisoformat(effective) if effective else None
                pricing.change_price(product, _price_values(request.data),
                                     effective_date=effective, insert_by=account_of(request).anchor)
            except ValueError as exc:
                return _price_error(exc)
        current = pricing.current_price(product)
        rows = ProductParameters.objects.filter(product=product).order_by("-date_valid_from", "-id")
        return Response(
            {"current": current.pk if current else None,
             "results": ProductParametersSerializer(rows, many=True).data},
            status=201 if request.method == "POST" else 200,
        )


class ProductParametersViewSet(ReferentialViewSet):
    """Lecture seule : un prix s'écrit via ``/products/{id}/prices`` (versionné, RG-P6/P9)."""

    queryset = ProductParameters.objects.all()
    serializer_class = ProductParametersSerializer
    company_field = None                     # pas de FK company directe
    company_filter = "product__company"      # scope via le produit
    http_method_names = ["get", "head", "options"]


class StorageViewSet(ReferentialViewSet):
    write_privilege = "place.manage"
    storage_scope = "pk"  # RG-X6 : dépôts affectés (+ dépôts de vente de ses PDV)
    queryset = Storage.objects.all()
    serializer_class = StorageSerializer


class StoreViewSet(ReferentialViewSet):
    write_privilege = "place.manage"
    store_scope = "pk"  # RG-X6 : points de vente affectés
    queryset = Store.objects.all()
    serializer_class = StoreSerializer


class CustomerViewSet(ReferentialViewSet):
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer
    write_privilege = "customer.manage"


class SupplierViewSet(ReferentialViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    write_privilege = "supplier.manage"


class CashRegisterViewSet(ReferentialViewSet):
    """Tiroirs-caisse (lecture, §13.7). Nécessaire au POS pour ouvrir une session de caisse."""

    queryset = CashRegister.objects.filter(is_active=True)
    serializer_class = CashRegisterSerializer
    company_field = None
    company_filter = "store__company"
    store_scope = "store"  # RG-X6 : tiroirs des points de vente affectés
    http_method_names = ["get", "head", "options"]


class CoffreViewSet(ReferentialViewSet):
    """Coffres / trésorerie (lecture, §13.7). Nécessaire au POS et aux paiements fournisseurs."""

    queryset = Coffre.objects.filter(is_active=True)
    serializer_class = CoffreSerializer
    http_method_names = ["get", "head", "options"]


class ExpenseCategoryViewSet(ReferentialViewSet):
    """Catégories de dépense (§13.7, RG-D1/D3/D4) : compte de charge, budget mensuel, seuil
    de validation. Lecture : tous ; écriture : ``expense_category.manage``."""

    queryset = ExpenseCategory.objects.all().order_by("name")
    serializer_class = ExpenseCategorySerializer
    write_privilege = "expense_category.manage"


# --- Société & paramètres -----------------------------------------------------

@extend_schema(request=OBJ, responses=OBJ, description="Société courante (PUT réservé au propriétaire).")
@api_view(["GET", "PUT"])
@permission_classes([IsAuthenticated])
def company_detail(request):
    """GET / PUT /company — société courante (§13.3). Modification : PRO."""
    account = account_of(request)
    if account is None:
        return Response({"code": "NO_ACCOUNT"}, status=403)
    company = account.company
    if request.method == "PUT":
        if not account.can("company.manage"):
            return Response(forbidden_body("company.manage"), status=403)
        for field in ("name", "description", "address", "nif", "stat"):
            if field in request.data:
                setattr(company, field, request.data[field])
        company.save()
    return Response({
        "id": company.pk, "uuid": str(company.uuid), "name": company.name,
        "code": company.code, "description": company.description, "address": company.address,
        "nif": company.nif, "stat": company.stat,
    })


@extend_schema(responses=OBJ, description="Paramètres de la société (clé/valeur).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def settings_list(request):
    """GET /settings — paramètres de la société (§13.3, RG-X11)."""
    account = account_of(request)
    if account is None:
        return Response({"code": "NO_ACCOUNT"}, status=403)
    rows = CompanySetting.objects.filter(company=account.company)
    return Response({s.setting_key: s.setting_value for s in rows})


@extend_schema(request=OBJ, responses=OBJ, description="Modifier un paramètre {value} (PRO).")
@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def settings_update(request, key):
    """PUT /settings/{key} — modifier un paramètre (§13.3, RG-X11). PRO."""
    account = account_of(request)
    if account is None:
        return Response({"code": "NO_ACCOUNT"}, status=403)
    if not account.can("company.manage"):
        return Response(forbidden_body("company.manage"), status=403)
    value = request.data.get("value")
    error = _invalid_setting(key, value)
    if error:
        return Response({"code": "INVALID_SETTING", "rule": "RG-X11", "message": error,
                         "details": {"key": key}}, status=400)
    value = str(value).strip()
    setting, _ = CompanySetting.objects.update_or_create(
        company=account.company, setting_key=key,
        defaults={"setting_value": value, "updated_by": account.anchor},
    )
    return Response({"key": setting.setting_key, "value": setting.setting_value})


# Paramètres connus et leur contrôle de valeur (RG-X11). Une clé inconnue reste libre
# (ajouter un paramètre ne demande ni migration ni déploiement), mais jamais vide.
SYNC_CONFLICT_POLICIES = ("ASK", "DEVICE_WINS", "SERVER_WINS")


def _invalid_setting(key: str, value) -> str | None:
    if value is None or str(value).strip() == "":
        return "valeur obligatoire"
    text = str(value).strip()
    if key == "DISCOUNT_MAX_PERCENT":
        try:
            pct = float(text)
        except ValueError:
            return "pourcentage attendu (0 à 100)"
        return None if 0 <= pct <= 100 else "pourcentage attendu (0 à 100)"
    if key == "EXPENSE_PROOF_MIN_AMOUNT":
        return None if text.isdigit() else "montant entier en Ariary attendu (≥ 0)"
    if key == "SYNC_CONFLICT_POLICY":
        return None if text in SYNC_CONFLICT_POLICIES else f"valeur attendue : {', '.join(SYNC_CONFLICT_POLICIES)}"
    if key == "REQUIRE_PRODUCT_PHOTO":
        return None if text in ("0", "1", "true", "false") else "booléen attendu (0 / 1)"
    return None


