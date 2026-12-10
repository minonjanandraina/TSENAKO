"""Catalogue des privilèges (RG-X6, point B §12.12 tranché le 10/12).

Un **privilège** = une action métier. Un **rôle** (propre à la société) = un ensemble de
privilèges choisi par le propriétaire (``RolePrivilege``). Le catalogue est figé ici : un
privilège n'a de sens que si le code le vérifie. Le rôle système ``OWNER`` les a tous.

Les rôles de départ reprennent la matrice de droits en vigueur avant le 10/12, pour qu'un
utilisateur existant garde exactement les mêmes accès après la migration.
"""
from __future__ import annotations

# (code, module, libellé) — l'ordre est celui de l'écran d'édition d'un rôle.
CATALOG: list[tuple[str, str, str]] = [
    ("sale.create", "Ventes", "Créer et modifier une vente"),
    ("sale.discount_override", "Ventes", "Accorder une remise au-delà du plafond"),
    ("sale.pay", "Ventes", "Encaisser une vente"),
    ("sale.deliver", "Ventes", "Livrer une vente"),
    ("sale.cancel", "Ventes", "Annuler une vente"),
    ("sale_return.create", "Ventes", "Saisir un retour client"),
    ("sale_return.validate", "Ventes", "Valider un retour client"),
    ("cash_session.manage", "Caisse", "Ouvrir et clôturer une session de caisse"),
    ("credit.repay", "Caisse", "Encaisser un remboursement de crédit client"),
    ("customer.manage", "Clients", "Créer et modifier les clients"),
    ("expense.create", "Trésorerie", "Saisir une dépense"),
    ("expense.approve", "Trésorerie", "Valider une dépense"),
    ("expense_category.manage", "Trésorerie", "Gérer les catégories de dépense"),
    ("treasury.view", "Trésorerie", "Consulter le coffre et les apports"),
    ("capital.manage", "Trésorerie", "Enregistrer un apport de capital"),
    ("stock.view", "Stock", "Consulter le stock et sa valeur"),
    ("stock.adjust", "Stock", "Ajuster le stock, saisir le stock d'ouverture"),
    ("transfer.send", "Stock", "Préparer, envoyer et annuler un transfert (dépôt source)"),
    ("transfer.receive", "Stock", "Réceptionner un transfert (dépôt destination)"),
    ("stock_count.manage", "Stock", "Saisir et annuler un inventaire"),
    ("stock_count.validate", "Stock", "Valider un inventaire"),
    ("replenishment.request", "Stock", "Demander et expédier un réapprovisionnement"),
    ("replenishment.approve", "Stock", "Approuver ou refuser un réapprovisionnement"),
    ("purchase.manage", "Achats", "Créer, faire avancer et payer un achat"),
    ("purchase.receive", "Achats", "Réceptionner un achat"),
    ("purchase.cancel", "Achats", "Annuler un achat"),
    ("supplier.manage", "Achats", "Gérer les fournisseurs"),
    ("catalog.manage", "Catalogue & lieux", "Gérer produits, catégories et prix"),
    ("place.manage", "Catalogue & lieux", "Gérer points de vente et dépôts"),
    ("place.all", "Catalogue & lieux", "Accéder à tous les lieux, sans affectation"),
    ("report.view", "Gestion", "Tableau de bord et rapports"),
    ("accounting.view", "Gestion", "Consulter la comptabilité"),
    ("accounting.close", "Gestion", "Ouvrir et clôturer une période comptable"),
    ("company.manage", "Administration", "Modifier la société et ses paramètres"),
    ("user.manage", "Administration", "Gérer utilisateurs, rôles et affectations"),
    ("device.view", "Administration", "Consulter appareils et synchro"),
    ("device.manage", "Administration", "Enregistrer et révoquer un appareil"),
]

ALL: frozenset[str] = frozenset(code for code, _, _ in CATALOG)

OWNER_CODE = "OWNER"

_MANAGER = ALL - {
    "expense_category.manage", "capital.manage", "accounting.close",
    "company.manage", "user.manage", "device.manage",
}

# Rôles de départ (code, nom, privilèges). OWNER = rôle système : tous les privilèges.
DEFAULT_ROLES: list[tuple[str, str, frozenset[str]]] = [
    (OWNER_CODE, "Propriétaire", ALL),
    ("MANAGER", "Gérant", frozenset(_MANAGER)),
    ("CASHIER", "Caissier", frozenset({
        "sale.create", "sale.pay", "sale_return.create", "cash_session.manage",
        "credit.repay", "customer.manage", "expense.create",
    })),
    ("SELLER", "Vendeur", frozenset({"sale.create", "customer.manage"})),
    ("STORAGE_AGENT", "Agent dépôt", frozenset({
        "sale.deliver", "stock.view", "stock.adjust", "stock_count.manage",
        "replenishment.request", "purchase.receive", "transfer.send", "transfer.receive",
    })),
    ("PURCHASING_AGENT", "Agent d'approvisionnement", frozenset({
        "purchase.manage", "supplier.manage",
    })),
]


def install_default_roles(company, *, role_model=None, privilege_model=None) -> dict:
    """Crée (idempotent) les rôles de départ d'une société et leurs privilèges.

    Les modèles sont injectables pour servir aussi dans une migration de données."""
    if role_model is None:
        from company.models import Role as role_model, RolePrivilege as privilege_model
    roles = {}
    for code, name, privileges in DEFAULT_ROLES:
        role, created = role_model.objects.get_or_create(
            company=company, code=code,
            defaults={"name": name, "is_system": code == OWNER_CODE},
        )
        roles[code] = role
        if created and code != OWNER_CODE:
            privilege_model.objects.bulk_create(
                [privilege_model(role=role, privilege_code=p) for p in sorted(privileges)]
            )
    return roles
