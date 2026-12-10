"""API 2 (§13.6–13.11) : documents, ledgers et actions métier, câblés sur les **services**
déjà testés (le même service tranche quel que soit le canal, cf. §13.1).

Conventions : lecture `list`/`retrieve` seulement (jamais `PUT`/`PATCH`/`DELETE` sur un
document — les transitions passent par `POST /{ressource}/{id}/{action}`, §13.1). Périmètre
société (RG-X6), lookup `id` ou `uuid:{uuid}`, erreurs `{code, rule, message}`.
"""
from __future__ import annotations

import datetime as dt

from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts import places
from accounts.permissions import account_of, forbidden_body, require
from cashdesk import services as cash_services
from cashdesk.models import CashSession, Coffre, CoffreMode
from catalog.models import Product
from customers.models import Customer
from gl import services as gl_services
from gl.models import AccountingPeriod, GlAccount, GlEntry
from inventory import counts as count_services
from inventory import replenishment as repl_services
from inventory import services as inv_services
from inventory import transfers as transfer_services
from inventory.models import ReplenishmentRequest, Stock, StockCount, StockMovement, SourceType, Transfer
from places.models import Storage, Store
from purchases import services as purchase_services
from purchases.models import Purchase, PurchaseReturn, Supplier
from sales import returns as return_services
from sales import services as sale_services
from sales.models import RefundMode, Sale, SaleLine, SaleReturn, SaleType

from . import serializers as S

OBJ = OpenApiTypes.OBJECT


def _err(code, message, rule=None, status=422):
    body = {"code": code, "message": message}
    if rule:
        body["rule"] = rule
    return Response(body, status=status)


def _service_error(exc):
    """Traduit une ValueError de service en 422 {code, message} (règle métier refusée)."""
    return _err("BUSINESS_RULE", str(exc), status=422)


# --- Base --------------------------------------------------------------------

class BusinessViewSet(viewsets.ModelViewSet):
    """Document métier : lecture + actions. Pas de modification directe (§13.1)."""

    http_method_names = ["get", "post", "head", "options"]
    company_filter: str | None = None
    # Périmètre par lieu (RG-X6) : lookup vers le point de vente / le dépôt du document.
    store_scope: str | None = None
    storage_scope: str | None = None
    lookup_value_regex = r"[^/]+"

    def account(self):
        acc = account_of(self.request)
        if acc is None:
            raise PermissionDenied("aucun compte lié à cet utilisateur")
        return acc

    def company(self):
        return self.account().company

    def require(self, *privileges):
        require(self.account(), *privileges)

    def get_queryset(self):
        qs = self.queryset
        if self.company_filter:
            qs = qs.filter(**{self.company_filter: self.company()})
        qs = places.scope(qs, self.account(), store=self.store_scope, storage=self.storage_scope)
        return qs.order_by("-id")

    def get_object(self):
        lookup = self.kwargs[self.lookup_field]
        qs = self.get_queryset()
        obj = (qs.filter(uuid=lookup[5:]).first() if str(lookup).startswith("uuid:")
               else qs.filter(pk=lookup).first())
        if obj is None:
            raise NotFound("ressource introuvable")
        return obj

    # résolution d'entités liées, bornée à la société
    def _product(self, ident):
        p = Product.objects.filter(pk=ident, company=self.company()).first()
        if p is None:
            raise ValidationError(f"produit {ident} introuvable")
        return p

    def _scoped(self, model, ident, *, place: bool = True, **flt):
        """Entité liée, bornée à la société (``flt``) et — sauf ``place=False`` — aux lieux
        affectés (RG-X6) : point de vente, dépôt, tiroir, session de caisse, vente.
        C'est ici qu'est refusée l'ouverture d'une session sur le tiroir d'un autre PDV."""
        obj = model.objects.filter(pk=ident, **flt).first()
        if obj is None:
            raise ValidationError(f"{model.__name__} {ident} introuvable")
        if place:
            places.check(self.account(), obj)
        return obj


# --- Ventes (§13.6) ----------------------------------------------------------

class SaleViewSet(BusinessViewSet):
    queryset = Sale.objects.all()
    serializer_class = S.SaleSerializer
    company_filter = "store__company"
    store_scope = "store"

    # PUT autorisé uniquement pour modifier une vente ``init`` (§13.6) ; jamais PATCH/DELETE.
    http_method_names = ["get", "post", "put", "head", "options"]

    def _discount_override(self, data) -> bool:
        """Dépasser le plafond de remise (RG-V7) est un privilège, pas un simple drapeau."""
        override = bool(data.get("discountOverride", False))
        if override:
            self.require("sale.discount_override")
        return override

    def _customer_and_lines(self, data):
        customer = None
        if data.get("customerId"):
            customer = self._scoped(Customer, data["customerId"], company=self.company())
        lines = [
            {"product": self._product(r["productId"]), "quantity": r["quantity"],
             "discount_amount": int(r.get("discountAmount", 0))}
            for r in (data.get("lines") or [])
        ]
        return customer, lines

    def create(self, request, *args, **kwargs):
        self.require("sale.create")
        data = request.data
        store = self._scoped(Store, data.get("storeId"), company=self.company())
        customer, lines = self._customer_and_lines(data)
        try:
            sale = sale_services.create_sale(
                store=store, insert_by=self.account().anchor, lines=lines,
                sale_type=data.get("saleType", SaleType.RETAIL), customer=customer,
                discount_amount=int(data.get("discountAmount", 0)),
                sale_date=_date(data.get("saleDate")), note=data.get("note"),
                discount_override=self._discount_override(data),
            )
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(sale).data, status=201)

    @extend_schema(request=OBJ, responses=OBJ)
    def update(self, request, *args, **kwargs):
        """Modifier lignes et remises d'une vente ``init`` (RG-V1, V7, M3, M4)."""
        self.require("sale.create")
        sale = self.get_object()
        data = request.data
        customer, lines = self._customer_and_lines(data)
        try:
            sale_services.update_sale(
                sale, lines=lines, sale_type=data.get("saleType"), customer=customer,
                discount_amount=int(data.get("discountAmount", 0)), note=data.get("note"),
                discount_override=self._discount_override(data),
            )
        except ValueError as exc:
            return _service_error(exc)
        sale.refresh_from_db()
        return Response(self.get_serializer(sale).data)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        self.require("sale.pay")
        sale = self.get_object()
        session = None
        if request.data.get("cashSessionId"):
            session = self._scoped(CashSession, request.data["cashSessionId"],
                                   coffre__company=self.company())
        try:
            sale_services.pay(
                sale, payment_type=request.data.get("paymentType"),
                approved_by=self.account().anchor,
                paid_amount=_int_or_none(request.data.get("paidAmount")),
                cash_session=session, payment_mode=request.data.get("paymentMode"),
            )
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(sale).data)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def deliver(self, request, pk=None):
        self.require("sale.deliver")
        sale = self.get_object()
        try:
            sale_services.deliver(sale, finalised_by=self.account().anchor)
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(sale).data)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        self.require("sale.cancel")
        sale = self.get_object()
        session = None
        if request.data.get("refundSessionId"):
            session = self._scoped(CashSession, request.data["refundSessionId"],
                                   coffre__company=self.company())
        try:
            sale_services.cancel(sale, cancelled_by=self.account().anchor,
                                 reason=request.data.get("reason", ""), refund_session=session)
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(sale).data)


# --- Retours client / avoirs (§13.6, RG-V9/M8) ------------------------------

class SaleReturnViewSet(BusinessViewSet):
    queryset = SaleReturn.objects.all()
    serializer_class = S.SaleReturnSerializer
    company_filter = "sale__store__company"
    store_scope = "sale__store"

    def create(self, request, *args, **kwargs):
        self.require("sale_return.create")
        data = request.data
        sale = self._scoped(Sale, data.get("saleId"), store__company=self.company())
        lines = [
            {"sale_line": self._scoped(SaleLine, r["saleLineId"], sale=sale),
             "quantity": r["quantity"]}
            for r in (data.get("lines") or [])
        ]
        session = None
        if data.get("cashSessionId"):
            session = self._scoped(CashSession, data["cashSessionId"], coffre__company=self.company())
        try:
            ret = return_services.create_return(
                sale=sale, insert_by=self.account().anchor, lines=lines,
                reason=data.get("reason", ""), refund_mode=data.get("refundMode", RefundMode.CASH),
                cash_session=session,
            )
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(ret).data, status=201)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def validate(self, request, pk=None):
        self.require("sale_return.validate")
        ret = self.get_object()
        try:
            return_services.validate_return(ret, approved_by=self.account().anchor)
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(ret).data)


# --- Achats (§13.8) ----------------------------------------------------------

class PurchaseViewSet(BusinessViewSet):
    queryset = Purchase.objects.all()
    serializer_class = S.PurchaseSerializer
    company_filter = "storage__company"
    storage_scope = "storage"

    def create(self, request, *args, **kwargs):
        self.require("purchase.manage")
        data = request.data
        storage = self._scoped(Storage, data.get("storageId"), company=self.company())
        supplier = self._scoped(Supplier, data.get("supplierId"), company=self.company())
        lines = [
            {"product": self._product(r["productId"]), "quantity_ordered": r["quantityOrdered"],
             "unit_price": r.get("unitPrice"), "line_amount": r.get("lineAmount")}
            for r in (data.get("lines") or [])
        ]
        try:
            purchase = purchase_services.create_purchase(
                supplier=supplier, storage=storage, insert_by=self.account().anchor,
                lines=lines, note=data.get("note"),
            )
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(purchase).data, status=201)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def advance(self, request, pk=None):
        """Étape suivante du cycle DRAFT→ORDERED→…→DELIVERED (RG-A1)."""
        self.require("purchase.manage")
        purchase = self.get_object()
        try:
            purchase_services.advance(purchase)
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(purchase).data)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):
        self.require("purchase.receive")
        purchase = self.get_object()
        received = {int(k): v for k, v in (request.data.get("receivedQuantities") or {}).items()}
        try:
            purchase_services.receive(purchase, received_by=self.account().anchor,
                                      received_quantities=received or None)
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(purchase).data)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"], url_path="pay")
    def pay_supplier(self, request, pk=None):
        self.require("purchase.manage")
        purchase = self.get_object()
        coffre = self._scoped(Coffre, request.data.get("coffreId"), company=self.company())
        try:
            purchase_services.pay_supplier(
                purchase, amount=int(request.data["amount"]), coffre=coffre,
                insert_by=self.account().anchor, mode=request.data.get("mode", "CASH"),
            )
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(purchase).data)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        self.require("purchase.cancel")
        purchase = self.get_object()
        try:
            purchase_services.cancel(purchase, cancelled_by=self.account().anchor,
                                     reason=request.data.get("reason", ""))
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(purchase).data)


# --- Sessions de caisse (§13.7) ----------------------------------------------

class CashSessionViewSet(BusinessViewSet):
    queryset = CashSession.objects.all()
    serializer_class = S.CashSessionSerializer
    company_filter = "coffre__company"
    store_scope = "cash_register__store"  # la session appartient au PDV de son tiroir

    def create(self, request, *args, **kwargs):
        self.require("cash_session.manage")
        from cashdesk.models import CashRegister
        register = self._scoped(CashRegister, request.data.get("cashRegisterId"),
                                store__company=self.company())
        coffre = self._scoped(Coffre, request.data.get("coffreId"), company=self.company())
        try:
            session = cash_services.open_session(
                cash_register=register, coffre=coffre, opened_by=self.account().anchor,
                initial_float=int(request.data.get("initialFloat", 0)),
            )
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(session).data, status=201)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        self.require("cash_session.manage")
        session = self.get_object()
        try:
            cash_services.close_session(session=session,
                                        counted_amount=int(request.data.get("countedAmount", 0)),
                                        closed_by=self.account().anchor)
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(session).data)


# --- Fonctions utilitaires ----------------------------------------------------

def _date(value):
    return dt.date.fromisoformat(value) if value else None


def _int_or_none(value):
    return None if value in (None, "") else int(value)


# --- Inventaire physique (§13.3, RG-S6) --------------------------------------

class StockCountViewSet(BusinessViewSet):
    queryset = StockCount.objects.all()
    serializer_class = S.StockCountSerializer
    company_filter = "storage__company"
    storage_scope = "storage"

    def create(self, request, *args, **kwargs):
        self.require("stock_count.manage")
        storage = self._scoped(Storage, request.data.get("storageId"), company=self.company())
        lines = [{"product": self._product(r["productId"]), "counted_qty": r["countedQty"]}
                 for r in (request.data.get("lines") or [])]
        try:
            count = count_services.start_count(storage=storage, insert_by=self.account().anchor,
                                               lines=lines, note=request.data.get("note"))
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(count).data, status=201)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def validate(self, request, pk=None):
        self.require("stock_count.validate")
        count = self.get_object()
        try:
            count_services.validate_count(count, validated_by=self.account().anchor)
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(count).data)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        self.require("stock_count.manage")
        count = self.get_object()
        try:
            count_services.cancel_count(count, cancelled_by=self.account().anchor)
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(count).data)


# --- Réappro inter-dépôts (§13.3, RG-S8) -------------------------------------

class ReplenishmentViewSet(BusinessViewSet):
    queryset = ReplenishmentRequest.objects.all()
    serializer_class = S.ReplenishmentRequestSerializer
    company_filter = "requester_storage__company"
    storage_scope = "requester_storage"

    def create(self, request, *args, **kwargs):
        self.require("replenishment.request")
        requester = self._scoped(Storage, request.data.get("requesterStorageId"), company=self.company())
        supplier = self._scoped(Storage, request.data.get("supplierStorageId"), place=False,
                                company=self.company())
        lines = [{"product": self._product(r["productId"]), "quantity_requested": r["quantityRequested"]}
                 for r in (request.data.get("lines") or [])]
        try:
            req = repl_services.create_request(requester_storage=requester, supplier_storage=supplier,
                                               insert_by=self.account().anchor, lines=lines)
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(req).data, status=201)

    def _transition(self, request, fn, privilege, **kw):
        self.require(privilege)
        req = self.get_object()
        try:
            fn(req, **kw)
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(req).data)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return self._transition(request, repl_services.submit, "replenishment.request")

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        approved = {int(k): v for k, v in (request.data.get("approvedQuantities") or {}).items()}
        return self._transition(request, repl_services.approve, "replenishment.approve",
                                approved_by=self.account().anchor, approved_quantities=approved or None)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._transition(request, repl_services.reject, "replenishment.approve",
                                approved_by=self.account().anchor, reason=request.data.get("reason"))

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def fulfill(self, request, pk=None):
        """Satisfaire = créer le transfert ``PREPARATION`` des quantités approuvées (RG-S10)."""
        self.require("replenishment.request")
        req = self.get_object()
        try:
            transfer = repl_services.fulfill(req, insert_by=self.account().anchor)
        except ValueError as exc:
            return _service_error(exc)
        return Response({**self.get_serializer(req).data, "transferId": transfer.pk})


# --- Transferts entre dépôts (document, RG-S4/S10) ----------------------------

class TransferViewSet(BusinessViewSet):
    """Transfert ``PREPARATION → SENT → RECEIVED`` (ou ``CANCELLED`` avant envoi).

    Visible si le dépôt source **ou** destination est affecté (RG-X6). Préparer, modifier,
    envoyer et annuler se font depuis le dépôt source (``transfer.send``) ; réceptionner
    depuis le dépôt destination (``transfer.receive``), qui peut être tout dépôt de la société
    à la création (ex. approvisionner un point de vente).
    """

    queryset = Transfer.objects.all()
    serializer_class = S.TransferSerializer
    company_filter = "source_storage__company"
    # PUT : remplacer les lignes d'un transfert en préparation ; jamais PATCH/DELETE.
    http_method_names = ["get", "post", "put", "head", "options"]

    def get_queryset(self):
        qs = self.queryset.filter(source_storage__company=self.company())
        ids = places.storage_ids(self.account())
        if ids is not None:
            qs = qs.filter(Q(source_storage__in=ids) | Q(destination_storage__in=ids))
        status = self.request.query_params.get("status")
        if status:
            qs = qs.filter(status__in=status.split(","))
        return qs.order_by("-id")

    def _lines(self, data):
        return [{"product": self._product(r["productId"]),
                 "quantity_sent": float(r.get("quantity", r.get("quantitySent", 0)) or 0)}
                for r in (data.get("lines") or [])]

    def create(self, request, *args, **kwargs):
        self.require("transfer.send")
        data = request.data
        src = self._scoped(Storage, data.get("sourceStorageId"), company=self.company())
        dst = self._scoped(Storage, data.get("destinationStorageId"), place=False, company=self.company())
        try:
            transfer = transfer_services.create_transfer(
                source_storage=src, destination_storage=dst, insert_by=self.account().anchor,
                lines=self._lines(data), note=data.get("note") or None,
            )
        except (TypeError, ValueError) as exc:
            return _service_error(exc)
        return Response(self.get_serializer(transfer).data, status=201)

    def update(self, request, *args, **kwargs):
        self.require("transfer.send")
        transfer = self.get_object()
        places.check(self.account(), transfer.source_storage)
        try:
            transfer_services.set_lines(transfer, lines=self._lines(request.data),
                                        note=request.data.get("note"))
        except (TypeError, ValueError) as exc:
            return _service_error(exc)
        return Response(self.get_serializer(transfer).data)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def send(self, request, pk=None):
        self.require("transfer.send")
        transfer = self.get_object()
        places.check(self.account(), transfer.source_storage)
        try:
            transfer_services.send(transfer, sent_by=self.account().anchor)
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(transfer).data)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):
        self.require("transfer.receive")
        transfer = self.get_object()
        places.check(self.account(), transfer.destination_storage)
        received = {int(k): v for k, v in (request.data.get("receivedQuantities") or {}).items()}
        try:
            transfer_services.receive(transfer, received_by=self.account().anchor,
                                      received_quantities=received or None,
                                      loss_reason=request.data.get("lossReason"))
        except (TypeError, ValueError) as exc:
            return _service_error(exc)
        return Response(self.get_serializer(transfer).data)

    @extend_schema(request=OBJ, responses=OBJ)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        self.require("transfer.send")
        transfer = self.get_object()
        places.check(self.account(), transfer.source_storage)
        try:
            transfer_services.cancel(transfer, cancelled_by=self.account().anchor,
                                     reason=request.data.get("reason"))
        except ValueError as exc:
            return _service_error(exc)
        return Response(self.get_serializer(transfer).data)


# --- Stock : lecture & opérations (§13.3) ------------------------------------

def _company_or_403(request):
    acc = account_of(request)
    if acc is None:
        raise PermissionDenied("aucun compte lié à cet utilisateur")
    return acc


@extend_schema(responses=OBJ, description="Stock courant et CMUP (?storageId=&productId=&belowMinStock=).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def stocks(request):
    acc = _company_or_403(request)
    qs = Stock.objects.filter(storage__company=acc.company).select_related("product")
    qs = places.scope(qs, acc, storage="storage")  # RG-X6
    if request.query_params.get("storageId"):
        qs = qs.filter(storage_id=request.query_params["storageId"])
    if request.query_params.get("productId"):
        qs = qs.filter(product_id=request.query_params["productId"])
    rows = []
    below = request.query_params.get("belowMinStock") in ("1", "true", "True")
    for s in qs:
        if below and (s.product.min_stock is None or s.quantity > s.product.min_stock):
            continue
        rows.append({"storageId": s.storage_id, "productId": s.product_id,
                     "quantity": s.quantity, "avgCost": s.avg_cost})
    return Response({"results": rows})


@extend_schema(responses=OBJ, description="Historique des mouvements de stock (ledger).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def stock_movements(request):
    acc = _company_or_403(request)
    qs = places.scope(StockMovement.objects.filter(storage__company=acc.company), acc,
                      storage="storage").order_by("-id")  # RG-X6
    for f in ("storageId", "productId"):
        if request.query_params.get(f):
            qs = qs.filter(**{f[:-2].lower() + "_id": request.query_params[f]})
    if request.query_params.get("type"):
        qs = qs.filter(type=request.query_params["type"])
    return Response({"results": S.StockMovementSerializer(qs[:200], many=True).data})


@extend_schema(request=OBJ, responses=OBJ, description="Ajustement manuel ADJUST_IN/OUT à motif obligatoire (RG-S7).")
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def stock_adjustment(request):
    acc = _company_or_403(request)
    if not acc.can("stock.adjust"):
        return Response(forbidden_body("stock.adjust"), status=403)
    storage = Storage.objects.filter(pk=request.data.get("storageId"), company=acc.company).first()
    product = Product.objects.filter(pk=request.data.get("productId"), company=acc.company).first()
    if storage is None or product is None:
        return _err("NOT_FOUND", "dépôt ou produit introuvable", status=404)
    places.check(acc, storage)  # RG-X6
    direction = request.data.get("direction", "OUT")
    qty = float(request.data.get("quantity", 0))
    note = request.data.get("note", "")
    try:
        fn = inv_services.adjust_in if direction == "IN" else inv_services.adjust_out
        mv = fn(storage=storage, product=product, quantity=qty, note=note, insert_by=acc.anchor)
    except ValueError as exc:
        return _service_error(exc)
    return Response(S.StockMovementSerializer(mv).data, status=201)


# --- Comptabilité (§13.10) ---------------------------------------------------

@extend_schema(responses=OBJ, description="Plan comptable.")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def gl_accounts(request):
    _company_or_403(request)
    return Response({"results": S.GlAccountSerializer(GlAccount.objects.all(), many=True).data})


@extend_schema(request=OBJ, responses=OBJ, description="Lister / créer une période comptable (POST : PRO).")
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def accounting_periods(request):
    acc = _company_or_403(request)
    if request.method == "GET":
        qs = AccountingPeriod.objects.filter(company=acc.company).order_by("-start_date")
        return Response({"results": S.AccountingPeriodSerializer(qs, many=True).data})
    if not acc.can("accounting.close"):
        return Response(forbidden_body("accounting.close"), status=403)
    try:
        period = gl_services.open_period(
            company=acc.company, name=request.data["name"],
            start_date=_date(request.data["startDate"]), end_date=_date(request.data["endDate"]),
        )
    except (KeyError, ValueError) as exc:
        return _err("BAD_REQUEST", str(exc), status=400)
    return Response(S.AccountingPeriodSerializer(period).data, status=201)


@extend_schema(request=OBJ, responses=OBJ, description="Clôturer une période (RG-K4). PRO.")
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def close_period(request, pk):
    acc = _company_or_403(request)
    if not acc.can("accounting.close"):
        return Response(forbidden_body("accounting.close"), status=403)
    period = AccountingPeriod.objects.filter(pk=pk, company=acc.company).first()
    if period is None:
        return _err("NOT_FOUND", "période introuvable", status=404)
    try:
        period = gl_services.close_period(period, closed_by=acc.anchor)
    except ValueError as exc:
        return _service_error(exc)
    return Response(S.AccountingPeriodSerializer(period).data)


@extend_schema(responses=OBJ, description="Balance comptable (?from=&to=). Σdébit = Σcrédit (RG-K1).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def trial_balance(request):
    acc = _company_or_403(request)
    if not acc.can("accounting.view"):
        return Response(forbidden_body("accounting.view"), status=403)
    rows = gl_services.trial_balance(acc.company, from_date=_date(request.query_params.get("from")),
                                     to_date=_date(request.query_params.get("to")))
    return Response({"results": rows,
                     "totalDebit": sum(r["debit"] for r in rows),
                     "totalCredit": sum(r["credit"] for r in rows)})


@extend_schema(responses=OBJ, description="Écritures comptables (journal).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def gl_entries(request):
    acc = _company_or_403(request)
    if not acc.can("accounting.view"):
        return Response(forbidden_body("accounting.view"), status=403)
    qs = GlEntry.objects.filter(accounting_period__company=acc.company).order_by("-id")[:200]
    return Response({"results": S.GlEntrySerializer(qs, many=True).data})


# --- Notifications (§13.11) --------------------------------------------------

def _visible_notifications(acc):
    from django.db.models import Q
    from notifications.models import Notification
    return Notification.objects.filter(
        Q(company=acc.company) & (Q(user__isnull=True) | Q(user=acc.anchor))
    )


@extend_schema(responses=OBJ, description="Notifications de l'utilisateur (?isRead=&type=).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def notifications(request):
    acc = _company_or_403(request)
    qs = _visible_notifications(acc)
    is_read = request.query_params.get("isRead")
    if is_read in ("0", "false", "False"):
        qs = qs.filter(is_read=False)
    elif is_read in ("1", "true", "True"):
        qs = qs.filter(is_read=True)
    if request.query_params.get("type"):
        qs = qs.filter(type=request.query_params["type"])
    return Response({
        "unread": _visible_notifications(acc).filter(is_read=False).count(),
        "results": S.NotificationSerializer(qs[:200], many=True).data,
    })


@extend_schema(request=OBJ, responses=OBJ, description="Marquer une notification comme lue.")
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def notification_read(request, pk):
    from django.utils import timezone
    acc = _company_or_403(request)
    notif = _visible_notifications(acc).filter(pk=pk).first()
    if notif is None:
        return _err("NOT_FOUND", "notification introuvable", status=404)
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = timezone.now()
        notif.save(update_fields=["is_read", "read_at", "updated_at"])
    return Response(S.NotificationSerializer(notif).data)


@extend_schema(request=OBJ, responses=OBJ, description="Tout marquer comme lu.")
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def notifications_read_all(request):
    from django.utils import timezone
    acc = _company_or_403(request)
    count = _visible_notifications(acc).filter(is_read=False).update(
        is_read=True, read_at=timezone.now()
    )
    return Response({"markedRead": count})
