"""Rapports agrégés (§13.11) — lecture seule, réservés PRO/GER (stock aussi DEP).

Tous les calculs s'appuient sur les mêmes sources de vérité que le métier : montants
entiers (Ariary), coût au CMUP figé (`SaleLine.unit_cost`, RG-M6/V12), encours via
`sales.services.outstanding_balance` (RG-V10), dette via `purchases.services.supplier_debt`
(RG-A6). Scope société systématique (RG-X6).
"""
from __future__ import annotations

import datetime as dt

from django.db.models import Count, F, Q, Sum
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts import places
from accounts.permissions import account_of, forbidden_body
from cashdesk import services as cash_services
from cashdesk.models import CashSession, Coffre, CoffreMode, Expense
from core import money
from inventory.models import Stock
from notifications.models import Notification
from purchases import services as purchase_services
from purchases.models import Purchase, PurchaseStatus
from sales import services as sale_services
from sales.models import PaymentType, Sale, SaleLine, SaleStatus

OBJ = OpenApiTypes.OBJECT


def _guard(request, privilege):
    acc = account_of(request)
    if acc is None:
        return None, Response({"code": "NO_ACCOUNT"}, status=403)
    if not acc.can(privilege):
        return None, Response(forbidden_body(privilege), status=403)
    return acc, None


def _date(value, default=None):
    return dt.date.fromisoformat(value) if value else default


def _active_sales(company):
    """Ventes réglées ou livrées (hors annulées) de la société."""
    return Sale.objects.filter(store__company=company).exclude(status=SaleStatus.CANCELLED)


# --- Tableau de bord du jour -------------------------------------------------

@extend_schema(responses=OBJ, description="Indicateurs du jour : ventes, marge, caisse, alertes.")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dashboard(request):
    acc, err = _guard(request, "report.view")
    if err:
        return err
    today = _date(request.query_params.get("date"), dt.date.today())
    sales = _active_sales(acc.company).filter(sale_date=today)
    sales_total = sales.aggregate(s=Sum("total_amount"))["s"] or 0

    margin = 0
    for line in SaleLine.objects.filter(sale__in=sales.filter(status=SaleStatus.BOOKED)):
        if line.unit_cost is not None:
            margin += money.line_margin(line.line_amount, line.quantity, line.unit_cost)

    coffres = Coffre.objects.filter(company=acc.company, is_active=True)
    coffre_cash = sum(cash_services.coffre_balance(c, CoffreMode.CASH) for c in coffres)
    open_sessions = CashSession.objects.filter(coffre__company=acc.company, status="OPEN")
    register_cash = sum(cash_services.register_cash_balance(s) for s in open_sessions)

    # Même périmètre que GET /notifications : société + (diffusion générale ou destinataire).
    visible = Notification.objects.filter(
        Q(company=acc.company) & (Q(user__isnull=True) | Q(user=acc.anchor)), is_read=False
    )
    low_stock = visible.filter(type="LOW_STOCK").count()
    unread = visible.count()

    return Response({
        "date": today.isoformat(),
        "sales": {"count": sales.count(), "total": sales_total, "margin": margin},
        "cash": {"openSessions": open_sessions.count(), "registerCash": register_cash,
                 "coffreCash": coffre_cash},
        "alerts": {"lowStock": low_stock, "unreadNotifications": unread},
    })


# --- Ventes ------------------------------------------------------------------

@extend_schema(responses=OBJ, description="Ventes par période, point de vente, produit, vendeur.")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sales(request):
    acc, err = _guard(request, "report.view")
    if err:
        return err
    qs = _active_sales(acc.company)
    frm, to = _date(request.query_params.get("from")), _date(request.query_params.get("to"))
    if frm:
        qs = qs.filter(sale_date__gte=frm)
    if to:
        qs = qs.filter(sale_date__lte=to)
    if request.query_params.get("storeId"):
        qs = qs.filter(store_id=request.query_params["storeId"])
    if request.query_params.get("sellerId"):
        qs = qs.filter(insert_by_id=request.query_params["sellerId"])

    # Clés camelCase (§13.1) + libellés, pour l'écran comme pour l'export CSV.
    by_store = list(
        qs.values(storeId=F("store_id"), storeName=F("store__name"))
        .annotate(count=Count("id"), total=Sum("total_amount")).order_by("-total")
    )
    by_seller = list(
        qs.values(sellerId=F("insert_by_id"), sellerName=F("insert_by__accounts__auth_user__username"))
        .annotate(count=Count("id"), total=Sum("total_amount")).order_by("-total")
    )
    lines = SaleLine.objects.filter(sale__in=qs)
    if request.query_params.get("productId"):
        lines = lines.filter(product_id=request.query_params["productId"])
    by_product = list(
        lines.values(productId=F("product_id"), productName=F("product__name"))
        .annotate(quantity=Sum("quantity"), total=Sum("line_amount"))
        .order_by("-total")
    )
    agg = qs.aggregate(count=Count("id"), total=Sum("total_amount"))
    return Response({
        "count": agg["count"] or 0, "total": agg["total"] or 0,
        "byStore": by_store, "bySeller": by_seller, "byProduct": by_product,
    })


# --- Marge (CMUP) ------------------------------------------------------------

@extend_schema(responses=OBJ, description="Marge par produit (coût CMUP figé, RG-V12/M6).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def margin(request):
    acc, err = _guard(request, "report.view")
    if err:
        return err
    qs = _active_sales(acc.company).filter(status=SaleStatus.BOOKED)
    frm, to = _date(request.query_params.get("from")), _date(request.query_params.get("to"))
    if frm:
        qs = qs.filter(sale_date__gte=frm)
    if to:
        qs = qs.filter(sale_date__lte=to)
    if request.query_params.get("storeId"):
        qs = qs.filter(store_id=request.query_params["storeId"])

    per_product: dict[int, dict] = {}
    total_revenue = total_cost = 0
    for line in SaleLine.objects.filter(sale__in=qs).select_related("product"):
        if line.unit_cost is None:
            continue
        cost = money.line_cost(line.quantity, line.unit_cost)
        row = per_product.setdefault(line.product_id, {"productId": line.product_id,
                                                        "productName": line.product.name,
                                                        "revenue": 0, "cost": 0, "margin": 0})
        row["revenue"] += line.line_amount
        row["cost"] += cost
        row["margin"] += line.line_amount - cost
        total_revenue += line.line_amount
        total_cost += cost
    return Response({
        "totalRevenue": total_revenue, "totalCost": total_cost,
        "totalMargin": total_revenue - total_cost,
        "byProduct": sorted(per_product.values(), key=lambda r: -r["margin"]),
    })


# --- Stock valorisé ----------------------------------------------------------

@extend_schema(responses=OBJ, description="Stock, stock valorisé au CMUP, produits sous le seuil (RG-S5/S9).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def stock(request):
    acc, err = _guard(request, "stock.view")
    if err:
        return err
    qs = Stock.objects.filter(storage__company=acc.company).select_related("product", "storage")
    qs = places.scope(qs, acc, storage="storage")  # RG-X6 : agent dépôt → ses dépôts
    if request.query_params.get("storageId"):
        qs = qs.filter(storage_id=request.query_params["storageId"])
    rows, total_valuation, below = [], 0, []
    for s in qs:
        valuation = money.line_cost(s.quantity, s.avg_cost)
        total_valuation += valuation
        row = {"storageId": s.storage_id, "storageName": s.storage.name,
               "productId": s.product_id, "productName": s.product.name,
               "quantity": s.quantity, "avgCost": s.avg_cost, "valuation": valuation}
        rows.append(row)
        if s.product.min_stock is not None and s.quantity <= s.product.min_stock:
            below.append({"storageId": s.storage_id, "productId": s.product_id,
                          "quantity": s.quantity, "minStock": s.product.min_stock})
    return Response({"totalValuation": total_valuation, "belowThreshold": below, "results": rows})


# --- Caisse ------------------------------------------------------------------

@extend_schema(responses=OBJ, description="Sessions, écarts de caisse, soldes du coffre (RG-C2/C6).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def cash(request):
    acc, err = _guard(request, "report.view")
    if err:
        return err
    sessions = CashSession.objects.filter(coffre__company=acc.company).order_by("-id")[:200]
    session_rows = [
        {"id": s.pk, "status": s.status, "theoretical": s.theoretical_amount,
         "counted": s.counted_amount, "difference": s.difference}
        for s in sessions
    ]
    coffres = Coffre.objects.filter(company=acc.company, is_active=True)
    coffre_rows = [
        {"id": c.pk, "name": c.name,
         "cash": cash_services.coffre_balance(c, CoffreMode.CASH),
         "mobileMoney": cash_services.coffre_balance(c, CoffreMode.MOBILE_MONEY),
         "bank": cash_services.coffre_balance(c, CoffreMode.BANK)}
        for c in coffres
    ]
    total_diff = sum(s.difference or 0 for s in sessions)
    return Response({"sessions": session_rows, "coffres": coffre_rows, "totalDifference": total_diff})


# --- Encours clients ---------------------------------------------------------

@extend_schema(responses=OBJ, description="Encours clients et ancienneté des impayés (RG-V10).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def receivables(request):
    acc, err = _guard(request, "report.view")
    if err:
        return err
    from customers.models import Customer
    today = _date(request.query_params.get("date"), dt.date.today())
    buckets_total = {"d0_30": 0, "d31_60": 0, "d61_90": 0, "d90_plus": 0}
    rows, grand_total = [], 0
    for customer in Customer.objects.filter(company=acc.company):
        outstanding = sale_services.outstanding_balance(customer)
        if outstanding <= 0:
            continue
        grand_total += outstanding
        rows.append({"customerId": customer.pk, "name": customer.name, "outstanding": outstanding})
        # Ancienneté approximée sur la vente à crédit la plus ancienne non soldée.
        oldest = (
            _active_sales(acc.company)
            .filter(customer=customer, payment_type__in=[PaymentType.CREDIT, PaymentType.MIXED])
            .order_by("sale_date").first()
        )
        if oldest:
            age = (today - oldest.sale_date).days
            key = ("d0_30" if age <= 30 else "d31_60" if age <= 60 else "d61_90" if age <= 90 else "d90_plus")
            buckets_total[key] += outstanding
    return Response({"total": grand_total, "aging": buckets_total,
                     "customers": sorted(rows, key=lambda r: -r["outstanding"])})


# --- Dettes fournisseurs -----------------------------------------------------

@extend_schema(responses=OBJ, description="Dettes fournisseurs (RG-A6).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def payables(request):
    acc, err = _guard(request, "report.view")
    if err:
        return err
    per_supplier: dict[int, dict] = {}
    grand_total = 0
    purchases = Purchase.objects.filter(
        storage__company=acc.company
    ).exclude(status=PurchaseStatus.CANCELLED).select_related("supplier")
    for purchase in purchases:
        debt = purchase_services.supplier_debt(purchase)
        if debt <= 0:
            continue
        grand_total += debt
        row = per_supplier.setdefault(
            purchase.supplier_id,
            {"supplierId": purchase.supplier_id, "name": purchase.supplier.name, "debt": 0},
        )
        row["debt"] += debt
    return Response({"total": grand_total,
                     "suppliers": sorted(per_supplier.values(), key=lambda r: -r["debt"])})


# --- Dépenses vs budget ------------------------------------------------------

@extend_schema(responses=OBJ, description="Dépenses par catégorie et comparaison au budget (RG-D4).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def expenses(request):
    acc, err = _guard(request, "report.view")
    if err:
        return err
    qs = Expense.objects.filter(category__company=acc.company, status=Expense.Status.APPROVED)
    frm, to = _date(request.query_params.get("from")), _date(request.query_params.get("to"))
    if frm:
        qs = qs.filter(expense_date__gte=frm)
    if to:
        qs = qs.filter(expense_date__lte=to)
    rows = (
        qs.values("category_id", "category__name", "category__monthly_budget")
        .annotate(total=Sum("amount")).order_by("-total")
    )
    out = []
    for r in rows:
        budget = r["category__monthly_budget"]
        out.append({"categoryId": r["category_id"], "name": r["category__name"],
                    "total": r["total"] or 0, "monthlyBudget": budget,
                    "overBudget": budget is not None and (r["total"] or 0) > budget})
    return Response({"total": qs.aggregate(s=Sum("amount"))["s"] or 0, "byCategory": out})


# --- Export CSV --------------------------------------------------------------

# report → (vue, clé de la liste principale)
_EXPORT = {
    "sales": (sales, "byProduct"),
    "margin": (margin, "byProduct"),
    "stock": (stock, "results"),
    "payables": (payables, "suppliers"),
    "receivables": (receivables, "customers"),
    "cash": (cash, "sessions"),
    "expenses": (expenses, "byCategory"),
}


@extend_schema(responses=OBJ, description="Export CSV d'un rapport (?format=csv ; PDF non supporté).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def export(request, report):
    import csv
    import io

    from django.http import HttpResponse

    fmt = request.query_params.get("format", "csv")
    if fmt != "csv":
        return Response({"code": "UNSUPPORTED", "message": "seul le format csv est supporté"}, status=400)
    if report not in _EXPORT:
        return Response({"code": "NOT_FOUND", "message": f"rapport « {report} » inconnu"}, status=404)

    view, list_key = _EXPORT[report]
    result = view(request._request if hasattr(request, "_request") else request)
    if result.status_code != 200:
        return result
    rows = result.data.get(list_key, [])

    buffer = io.StringIO()
    if rows:
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    response = HttpResponse(buffer.getvalue(), content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{report}.csv"'
    return response
