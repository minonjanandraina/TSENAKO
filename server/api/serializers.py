"""Sérialiseurs référentiels (§13.3/13.4/13.5). Construits depuis les modèles : camelCase,
``synced_at`` masqué, ``updatedAt`` / ``isDeleted`` / ``company`` en lecture seule (la société
est imposée par le périmètre de l'utilisateur, la suppression passe par ``DELETE``).
"""
from __future__ import annotations

from rest_framework import serializers

from cashdesk.models import (
    CapitalInjection,
    CashOperation,
    CashRegister,
    CashSession,
    Coffre,
    CoffreOperation,
    CreditRepayment,
    Expense,
    ExpenseCategory,
)
from catalog.models import Product, ProductParameters, ProductType
from company.models import CompanySetting, Role
from customers.models import Customer
from gl.models import AccountingPeriod, GlAccount, GlEntry, GlEntryLine
from notifications.models import Notification
from inventory.models import (
    ReplenishmentRequest,
    ReplenishmentRequestLine,
    Transfer,
    TransferLine,
    Stock,
    StockCount,
    StockCountLine,
    StockMovement,
)
from places.models import Storage, Store
from purchases.models import (
    Purchase,
    PurchaseLine,
    PurchaseReturn,
    PurchaseReturnLine,
    Supplier,
    SupplierPayment,
)
from sales.models import Sale, SaleLine, SaleReturn, SaleReturnLine

from .base import CamelCaseModelSerializer

_ALWAYS_READ_ONLY = ("updated_at", "is_deleted", "synced_at", "insert_by")


def _make(model_cls, *, read_only=()):
    field_names = {f.name for f in model_cls._meta.get_fields()}
    ro = [f for f in (*_ALWAYS_READ_ONLY, "company", *read_only) if f in field_names]
    meta = type("Meta", (), {
        "model": model_cls,
        "exclude": ("synced_at",),
        "read_only_fields": tuple(f for f in ro if f != "synced_at"),
    })
    return type(f"{model_cls.__name__}Serializer", (CamelCaseModelSerializer,), {"Meta": meta})


ProductTypeSerializer = _make(ProductType)
ProductSerializer = _make(Product)
ProductParametersSerializer = _make(ProductParameters)
StorageSerializer = _make(Storage)
StoreSerializer = _make(Store)
CustomerSerializer = _make(Customer)
SupplierSerializer = _make(Supplier)
RoleSerializer = _make(Role)
CompanySettingSerializer = _make(CompanySetting)
CashRegisterSerializer = _make(CashRegister)
CoffreSerializer = _make(Coffre)
ExpenseCategorySerializer = _make(ExpenseCategory)

# --- Documents & ledgers (lecture, §13.6–13.11) ------------------------------

class SaleLineSerializer(CamelCaseModelSerializer):
    """Ligne de vente + ``returnableQuantity`` = quantité encore retournable (RG-V9)."""

    returnable_quantity = serializers.SerializerMethodField()

    class Meta:
        model = SaleLine
        exclude = ("synced_at",)

    def get_returnable_quantity(self, obj) -> float:
        from sales.returns import _already_returned
        return obj.quantity - _already_returned(obj)


SaleReturnLineSerializer = _make(SaleReturnLine)
PurchaseLineSerializer = _make(PurchaseLine)
SupplierPaymentSerializer = _make(SupplierPayment)
PurchaseReturnLineSerializer = _make(PurchaseReturnLine)
StockSerializer = _make(Stock)
StockMovementSerializer = _make(StockMovement)
StockCountLineSerializer = _make(StockCountLine)
ReplenishmentRequestLineSerializer = _make(ReplenishmentRequestLine)
TransferLineSerializer = _make(TransferLine)
CashOperationSerializer = _make(CashOperation)
CoffreOperationSerializer = _make(CoffreOperation)
ExpenseSerializer = _make(Expense)
CapitalInjectionSerializer = _make(CapitalInjection)
CreditRepaymentSerializer = _make(CreditRepayment)
GlAccountSerializer = _make(GlAccount)
GlEntryLineSerializer = _make(GlEntryLine)


def _with_lines(model_cls, line_serializer, related="lines"):
    """Sérialiseur de document avec ses lignes imbriquées (lecture)."""
    meta = type("Meta", (), {"model": model_cls, "exclude": ("synced_at",)})
    return type(
        f"{model_cls.__name__}DetailSerializer",
        (CamelCaseModelSerializer,),
        {"Meta": meta, related: line_serializer(many=True, read_only=True)},
    )


SaleSerializer = _with_lines(Sale, SaleLineSerializer)
SaleReturnSerializer = _with_lines(SaleReturn, SaleReturnLineSerializer)
PurchaseSerializer = _with_lines(Purchase, PurchaseLineSerializer)
PurchaseReturnSerializer = _with_lines(PurchaseReturn, PurchaseReturnLineSerializer)
StockCountSerializer = _with_lines(StockCount, StockCountLineSerializer)
ReplenishmentRequestSerializer = _with_lines(ReplenishmentRequest, ReplenishmentRequestLineSerializer)
TransferSerializer = _with_lines(Transfer, TransferLineSerializer)
CashSessionSerializer = _make(CashSession)
GlEntrySerializer = _with_lines(GlEntry, GlEntryLineSerializer)
AccountingPeriodSerializer = _make(AccountingPeriod)
NotificationSerializer = _make(Notification)
