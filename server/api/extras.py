"""Routes différées rattrapées (§13.7/13.3/13.12) : dépenses, apports de capital,
remboursements de crédit, stock d'ouverture et médias (photo / justificatif).

Toutes câblées sur les services existants ; scope société et rôles (RG-X6).
"""
from __future__ import annotations

import datetime as dt

from django.db.models import Q
from django.core.files.storage import default_storage
from django.db import transaction
from django.http import FileResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts import places
from accounts.permissions import account_of, forbidden_body
from cashdesk import services as cash_services
from cashdesk.expenses import approve_expense, record_credit_repayment, record_expense
from cashdesk.models import (
    CapitalInjection,
    CashSession,
    Coffre,
    Expense,
    ExpenseCategory,
)
from catalog.models import Product
from customers.models import Customer
from inventory import services as inv_services
from places.models import Storage

from . import serializers as S

OBJ = OpenApiTypes.OBJECT


def _acc(request):
    acc = account_of(request)
    if acc is None:
        return None, Response({"code": "NO_ACCOUNT"}, status=403)
    return acc, None


def _forbidden(privilege):
    return Response(forbidden_body(privilege), status=403)


def _rule_error(exc):
    return Response({"code": "BUSINESS_RULE", "message": str(exc)}, status=422)


def _scoped(model, ident, **flt):
    return model.objects.filter(pk=ident, **flt).first()


def _date(value):
    return dt.date.fromisoformat(value) if value else None


# --- Dépenses (§13.7, RG-D1…D6) ----------------------------------------------

@extend_schema(request=OBJ, responses=OBJ, description="Lister / créer une dépense (CAI/GER/PRO).")
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def expenses(request):
    acc, err = _acc(request)
    if err:
        return err
    if request.method == "GET":
        qs = Expense.objects.filter(category__company=acc.company)
        ids = places.store_ids(acc)
        if ids is not None:  # RG-X6 : dépenses de ses PDV (directes ou via la session) + les siennes
            qs = qs.filter(Q(store__in=ids) | Q(cash_session__cash_register__store__in=ids)
                           | Q(insert_by=acc.anchor))
        params = request.query_params
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("categoryId"):
            qs = qs.filter(category_id=params["categoryId"])
        if params.get("from"):
            qs = qs.filter(expense_date__gte=_date(params["from"]))
        if params.get("to"):
            qs = qs.filter(expense_date__lte=_date(params["to"]))
        return Response({"results": S.ExpenseSerializer(qs.order_by("-id")[:200], many=True).data})

    if not acc.can("expense.create"):
        return _forbidden("expense.create")
    data = request.data
    if data.get("uuid"):  # création idempotente par uuid fourni (§13.1)
        existing = Expense.objects.filter(uuid=data["uuid"], category__company=acc.company).first()
        if existing is not None:
            return Response(S.ExpenseSerializer(existing).data, status=200)
    category = _scoped(ExpenseCategory, data.get("categoryId"), company=acc.company)
    if category is None:
        return Response({"code": "NOT_FOUND", "message": "catégorie introuvable"}, status=404)
    session = _scoped(CashSession, data.get("sessionId"), coffre__company=acc.company) if data.get("sessionId") else None
    places.check(acc, session)  # RG-X6 : pas de décaissement dans la caisse d'un autre PDV
    coffre = _scoped(Coffre, data.get("coffreId"), company=acc.company) if data.get("coffreId") else None
    try:
        expense = record_expense(
            category=category, amount=int(data["amount"]), source=data.get("source", "COFFRE"),
            insert_by=acc.anchor, mode=data.get("mode", "CASH"), session=session, coffre=coffre,
            expense_date=_date(data.get("expenseDate")), description=data.get("description"),
            justification_photo=data.get("justificationPhoto"), uuid=data.get("uuid"),
        )
    except (KeyError, ValueError) as exc:
        return _rule_error(exc)
    return Response(S.ExpenseSerializer(expense).data, status=201)


@extend_schema(request=OBJ, responses=OBJ, description="Valider une dépense PENDING (GER/PRO).")
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def expense_approve(request, pk):
    acc, err = _acc(request)
    if err:
        return err
    if not acc.can("expense.approve"):
        return _forbidden("expense.approve")
    expense = _scoped(Expense, pk, category__company=acc.company)
    if expense is None:
        return Response({"code": "NOT_FOUND"}, status=404)
    session = _scoped(CashSession, request.data.get("sessionId"), coffre__company=acc.company) if request.data.get("sessionId") else None
    coffre = _scoped(Coffre, request.data.get("coffreId"), company=acc.company) if request.data.get("coffreId") else None
    try:
        approve_expense(expense, approved_by=acc.anchor, session=session, coffre=coffre)
    except ValueError as exc:
        return _rule_error(exc)
    return Response(S.ExpenseSerializer(expense).data)


# --- Apports de capital (§13.7, RG-C7) ---------------------------------------

@extend_schema(request=OBJ, responses=OBJ, description="Lister / créer un apport (PRO).")
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def capital_injections(request):
    acc, err = _acc(request)
    if err:
        return err
    if request.method == "GET":
        qs = CapitalInjection.objects.filter(company=acc.company).order_by("-id")
        return Response({"results": S.CapitalInjectionSerializer(qs, many=True).data})

    if not acc.can("capital.manage"):
        return _forbidden("capital.manage")
    data = request.data
    try:
        with transaction.atomic():  # apport + coffre + échéancier : tout ou rien
            injection = CapitalInjection.objects.create(
                company=acc.company, type=data.get("type", CapitalInjection.InjectionType.OWNER_EQUITY),
                amount=int(data["amount"]), mode=data.get("mode", "CASH"),
                source_name=data.get("sourceName"), reference=data.get("reference"),
                injection_date=_date(data.get("injectionDate")) or dt.date.today(),
                loan_principal=data.get("loanPrincipal"), interest_rate=data.get("interestRate"),
                duration_months=data.get("durationMonths"), first_due_date=_date(data.get("firstDueDate")),
                insert_by=acc.anchor,
            )
            cash_services.inject_capital(injection)
    except (KeyError, ValueError) as exc:
        return _rule_error(exc)
    return Response(S.CapitalInjectionSerializer(injection).data, status=201)


# --- Remboursement de crédit client (§13.7, RG-V10) --------------------------

@extend_schema(request=OBJ, responses=OBJ, description="Encaisser un remboursement de crédit (CAI/GER/PRO).")
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def credit_repayments(request):
    acc, err = _acc(request)
    if err:
        return err
    if not acc.can("credit.repay"):
        return _forbidden("credit.repay")
    data = request.data
    customer = _scoped(Customer, data.get("customerId"), company=acc.company)
    session = _scoped(CashSession, data.get("sessionId"), coffre__company=acc.company)
    if customer is None or session is None:
        return Response({"code": "NOT_FOUND", "message": "client ou session introuvable"}, status=404)
    places.check(acc, session)  # RG-X6
    sale = None
    if data.get("saleId"):
        from sales.models import Sale
        sale = _scoped(Sale, data["saleId"], store__company=acc.company)
        places.check(acc, sale)
    try:
        repayment = record_credit_repayment(
            customer=customer, amount=int(data["amount"]), session=session,
            insert_by=acc.anchor, sale=sale, mode=data.get("mode", "CASH"),
        )
    except (KeyError, ValueError) as exc:
        return _rule_error(exc)
    return Response(S.CreditRepaymentSerializer(repayment).data, status=201)


# --- Stock d'ouverture (§13.3, RG-S9) ----------------------------------------

@extend_schema(request=OBJ, responses=OBJ, description="Stock initial avec coût (IN, OPENING).")
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def stock_opening(request):
    acc, err = _acc(request)
    if err:
        return err
    if not acc.can("stock.adjust"):
        return _forbidden("stock.adjust")
    storage = _scoped(Storage, request.data.get("storageId"), company=acc.company)
    product = _scoped(Product, request.data.get("productId"), company=acc.company)
    if storage is None or product is None:
        return Response({"code": "NOT_FOUND", "message": "dépôt ou produit introuvable"}, status=404)
    places.check(acc, storage)  # RG-X6
    try:
        mv = inv_services.opening(
            storage=storage, product=product, quantity=float(request.data["quantity"]),
            unit_cost=float(request.data["unitCost"]), insert_by=acc.anchor,
        )
    except (KeyError, ValueError) as exc:
        return _rule_error(exc)
    return Response(S.StockMovementSerializer(mv).data, status=201)


# --- Médias : photo produit / justificatif dépense (§13.12, RG-P8/D5) --------

_MEDIA_ENTITIES = {"product": (Product, "store__company"), "expense": (Expense, None)}


def _media_path(entity: str, uuid: str) -> str:
    return f"{entity}/{uuid}"


def _media_entity_in_company(entity, uuid, company):
    """Vérifie que l'objet visé appartient à la société (évite une fuite inter-sociétés)."""
    if entity == "product":
        return Product.objects.filter(uuid=uuid, company=company).exists()
    if entity == "expense":
        return Expense.objects.filter(uuid=uuid, category__company=company).exists()
    return False


@extend_schema(request=OBJ, responses=OBJ,
               description="Envoyer (PUT, champ 'file') / lire (GET) une photo ou un justificatif.")
@api_view(["PUT", "GET"])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def media(request, entity, uuid):
    acc, err = _acc(request)
    if err:
        return err
    if entity not in _MEDIA_ENTITIES:
        return Response({"code": "BAD_REQUEST", "message": "entité média inconnue"}, status=400)
    if not _media_entity_in_company(entity, uuid, acc.company):
        return Response({"code": "NOT_FOUND", "message": "objet introuvable"}, status=404)

    path = _media_path(entity, uuid)
    if request.method == "PUT":
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"code": "BAD_REQUEST", "message": "champ 'file' obligatoire"}, status=400)
        if default_storage.exists(path):
            default_storage.delete(path)
        saved = default_storage.save(path, upload)
        if entity == "product":  # rattache la photo au produit (RG-P8)
            Product.objects.filter(uuid=uuid).update(photo=path, updated_at=timezone.now())
        if entity == "expense":  # rattache le justificatif à la dépense (RG-D5)
            Expense.objects.filter(uuid=uuid, justification_photo__isnull=True).update(
                justification_photo=path, updated_at=timezone.now())
        return Response({"path": saved, "url": default_storage.url(saved)}, status=201)

    if not default_storage.exists(path):
        return Response({"code": "NOT_FOUND", "message": "aucun fichier"}, status=404)
    return FileResponse(default_storage.open(path, "rb"))
