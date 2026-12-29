"""Cloisonnement par société de la synchro (RG-X6, multi-sociétés).

Un appareil appartient à une société (celle de son point de vente). Il ne reçoit (pull) et ne
modifie (push) **que** les lignes de cette société, et ne peut faire référencer à une ligne
que des lignes de cette même société.

``COMPANY_PATHS`` donne, pour chaque table synchronisée, le lookup ORM qui mène à sa société.
Un tuple = plusieurs chemins possibles (OU). ``None`` = donnée **commune** à toutes les sociétés (plan comptable PCG), en lecture seule
pour les appareils (``PULL_ONLY``). Toute nouvelle table de ``registry._DEFS`` doit figurer
ici : un test le vérifie.
"""
from __future__ import annotations

from django.db.models import Q

from company.models import User

from .registry import REGISTRY

COMPANY_PATHS: dict[str, str | tuple | None] = {
    # Ancre utilisateur : membre (compte) ou propriétaire de la société.
    "User": ("accounts__company", "owned_companies"),
    "Company": "pk",
    "CompanySetting": "company",
    "Role": "company",
    "RolePrivilege": "role__company",
    "UserRole": "role__company",
    "ProductType": "company",
    "Product": "company",
    "ProductParameters": "product__company",
    "Storage": "company",
    "Store": "company",
    "UserStore": "store__company",
    "UserStorage": "storage__company",
    "Customer": "company",
    "Supplier": "company",
    "Coffre": "company",
    "CashRegister": "store__company",
    "ExpenseCategory": "company",
    "CapitalInjection": "company",
    "LoanInstallment": "capital_injection__company",
    "GlAccount": None,
    "GlAccountTransactionType": None,
    "GlAccountTransactionTypeParameters": None,
    "AccountingPeriod": "company",
    "CashSession": "cash_register__store__company",
    "Sale": "store__company",
    "SaleReturn": "sale__store__company",
    "Purchase": "storage__company",
    "PurchaseReturn": "purchase__storage__company",
    "StockCount": "storage__company",
    "ReplenishmentRequest": "requester_storage__company",
    "Transfer": "source_storage__company",
    "Expense": "category__company",
    "Notification": "company",
    "SaleLine": "sale__store__company",
    "SaleReturnLine": "sale_return__sale__store__company",
    "PurchaseLine": "purchase__storage__company",
    "SupplierPayment": "purchase__storage__company",
    "PurchaseReturnLine": "purchase_return__purchase__storage__company",
    "StockCountLine": "stock_count__storage__company",
    "ReplenishmentRequestLine": "request__requester_storage__company",
    "TransferLine": "transfer__source_storage__company",
    "StockMovement": "storage__company",
    "CashOperation": "cash_session__cash_register__store__company",
    "CoffreOperation": "coffre__company",
    "CreditRepayment": "customer__company",
    "GlEntry": "accounting_period__company",
    "GlEntryLine": "gl_entry__accounting_period__company",
}

# Même information indexée par modèle (pour contrôler la cible d'une FK).
_BY_MODEL = {REGISTRY[name].model: path for name, path in COMPANY_PATHS.items() if name in REGISTRY}
_BY_MODEL.setdefault(User, COMPANY_PATHS["User"])


def shared(model) -> bool:
    """Vrai pour une donnée commune à toutes les sociétés (aucun cloisonnement)."""
    return model in _BY_MODEL and _BY_MODEL[model] is None


def scope(qs, company):
    """Restreint ``qs`` à ``company`` ; sans société (appareil sans point de vente) → vide,
    sauf pour les données communes."""
    path = _BY_MODEL.get(qs.model, "__missing__")
    if path is None:
        return qs
    if path == "__missing__" or company is None:
        return qs.none()
    if isinstance(path, tuple):
        cond = Q()
        for p in path:
            cond |= Q(**{p: company.pk if p == "pk" else company})
        return qs.filter(cond).distinct()
    return qs.filter(**{path: company.pk if path == "pk" else company})


def known(model) -> bool:
    """Vrai si le cloisonnement de ``model`` est connu (table synchronisée ou ``User``)."""
    return model in _BY_MODEL


def belongs(obj, company) -> bool:
    """Vrai si ``obj`` appartient à ``company`` (ou est une donnée commune)."""
    if shared(type(obj)):
        return True
    return scope(type(obj).objects.filter(pk=obj.pk), company).exists()
