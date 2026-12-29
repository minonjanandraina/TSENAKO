"""Registre des tables synchronisées et de leur famille de synchro (§1, §11).

Chaque entrée déclare son **nom de fil** (celui attendu par ``/sync/*``), son modèle et sa
**famille** : ``full`` (référentiels modifiables, ``updatedAt`` + ``isDeleted``), ``document``
(documents à statut, ``updatedAt`` posé serveur) ou ``light`` (ledgers / lignes, ajout seul).

L'ordre de la liste est l'**ordre d'envoi parents → enfants** (§11.2) ; ``/sync/manifest``
le restitue tel quel. Les champs scalaires et les FK (résolues par ``uuid``) sont déduits du
modèle : aucune liste de colonnes à maintenir à la main. Les tables **non synchronisées**
(``Stock``, ``DocumentSequence``, ``SyncCursor``, ``AuditLog``, ``BusinessEventLog``,
``SyncLog``, ``Device``) n'y figurent pas.
"""
from __future__ import annotations

from dataclasses import dataclass, field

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
    LoanInstallment,
)
from catalog.models import Product, ProductParameters, ProductType
from company.models import Company, CompanySetting, Role, RolePrivilege, User, UserRole
from customers.models import Customer
from gl.models import (
    AccountingPeriod,
    GlAccount,
    GlAccountTransactionType,
    GlAccountTransactionTypeParameters,
    GlEntry,
    GlEntryLine,
)
from inventory.models import (
    ReplenishmentRequest,
    ReplenishmentRequestLine,
    StockCount,
    StockCountLine,
    Transfer,
    TransferLine,
    StockMovement,
)
from notifications.models import Notification
from places.models import Storage, Store, UserStorage, UserStore
from purchases.models import (
    Purchase,
    PurchaseLine,
    PurchaseReturn,
    PurchaseReturnLine,
    Supplier,
    SupplierPayment,
)
from sales.models import Sale, SaleLine, SaleReturn, SaleReturnLine

FULL, DOCUMENT, LIGHT = "full", "document", "light"

# Champs jamais pilotés par le client : PK, identité serveur de sync, horodatage serveur.
_SERVER_MANAGED = {"id", "uuid", "synced_at", "updated_at"}


@dataclass(frozen=True)
class SyncEntry:
    name: str
    model: type
    family: str
    scalar_fields: tuple = field(default=())
    fk_fields: tuple = field(default=())  # (local_attname, field_name, target_model)

    @property
    def has_updated_at(self) -> bool:
        return self.family in (FULL, DOCUMENT)

    @property
    def soft_delete(self) -> bool:
        return self.family == FULL


def _build(name: str, model: type, family: str) -> SyncEntry:
    """Déduit du modèle les champs scalaires et les FK (résolues par ``uuid``)."""
    scalars, fks = [], []
    for f in model._meta.concrete_fields:
        if f.name in _SERVER_MANAGED or f.attname in _SERVER_MANAGED:
            continue
        if f.is_relation and f.many_to_one:
            fks.append((f.attname, f.name, f.related_model))
        elif not f.is_relation:
            scalars.append(f.name)
    return SyncEntry(name=name, model=model, family=family,
                     scalar_fields=tuple(scalars), fk_fields=tuple(fks))


# Ordre parents → enfants (§11.2). Chaque enfant suit ses parents.
_DEFS = [
    ("User", User, FULL),
    ("Company", Company, FULL),
    ("CompanySetting", CompanySetting, FULL),
    ("Role", Role, FULL),
    ("RolePrivilege", RolePrivilege, FULL),
    ("UserRole", UserRole, FULL),
    ("ProductType", ProductType, FULL),
    ("Product", Product, FULL),
    ("ProductParameters", ProductParameters, FULL),
    ("Storage", Storage, FULL),
    ("Store", Store, FULL),
    ("UserStore", UserStore, FULL),
    ("UserStorage", UserStorage, FULL),
    ("Customer", Customer, FULL),
    ("Supplier", Supplier, FULL),
    ("Coffre", Coffre, FULL),
    ("CashRegister", CashRegister, FULL),
    ("ExpenseCategory", ExpenseCategory, FULL),
    ("CapitalInjection", CapitalInjection, FULL),
    ("LoanInstallment", LoanInstallment, FULL),
    ("GlAccount", GlAccount, FULL),
    ("GlAccountTransactionType", GlAccountTransactionType, FULL),
    ("GlAccountTransactionTypeParameters", GlAccountTransactionTypeParameters, FULL),
    ("AccountingPeriod", AccountingPeriod, FULL),
    # Documents à statut (updatedAt serveur).
    ("CashSession", CashSession, DOCUMENT),
    ("Sale", Sale, DOCUMENT),
    ("SaleReturn", SaleReturn, DOCUMENT),
    ("Purchase", Purchase, DOCUMENT),
    ("PurchaseReturn", PurchaseReturn, DOCUMENT),
    ("StockCount", StockCount, DOCUMENT),
    ("ReplenishmentRequest", ReplenishmentRequest, DOCUMENT),
    ("Transfer", Transfer, DOCUMENT),
    ("Expense", Expense, DOCUMENT),
    ("Notification", Notification, DOCUMENT),
    # Lignes & ledgers (ajout seul).
    ("SaleLine", SaleLine, LIGHT),
    ("SaleReturnLine", SaleReturnLine, LIGHT),
    ("PurchaseLine", PurchaseLine, LIGHT),
    ("SupplierPayment", SupplierPayment, LIGHT),
    ("PurchaseReturnLine", PurchaseReturnLine, LIGHT),
    ("StockCountLine", StockCountLine, LIGHT),
    ("ReplenishmentRequestLine", ReplenishmentRequestLine, LIGHT),
    ("TransferLine", TransferLine, LIGHT),
    ("StockMovement", StockMovement, LIGHT),
    ("CashOperation", CashOperation, LIGHT),
    ("CoffreOperation", CoffreOperation, LIGHT),
    ("CreditRepayment", CreditRepayment, LIGHT),
    ("GlEntry", GlEntry, LIGHT),
    ("GlEntryLine", GlEntryLine, LIGHT),
]

REGISTRY: dict[str, SyncEntry] = {name: _build(name, model, family) for name, model, family in _DEFS}
TABLE_ORDER: list[str] = [name for name, _, _ in _DEFS]

# Tables **descendantes seulement** pour le mobile (pull oui, push refusé) : comptes, rôles,
# affectations de lieux, société et paramètres sont gérés côté Django / backoffice (RG-X6,
# RG-X11). Sans ce verrou, un téléphone pourrait s'octroyer un rôle ou changer un paramètre.
# Le plan comptable (PCG) est **commun à toutes les sociétés** : aucun appareil ne l'écrit.
PULL_ONLY: frozenset[str] = frozenset(
    {"User", "Company", "CompanySetting", "Role", "RolePrivilege", "UserRole", "UserStore",
     "UserStorage", "GlAccount", "GlAccountTransactionType", "GlAccountTransactionTypeParameters"}
)
SCHEMA_VERSION = 1


def entry(table: str) -> SyncEntry:
    try:
        return REGISTRY[table]
    except KeyError as exc:
        raise KeyError(f"table « {table} » non synchronisée ou inconnue") from exc
