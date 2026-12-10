"""Plan comptable PCG 2005 Madagascar — socle pré-chargé (RG-K5) et constantes de comptes.

**Numéros de comptes à faire valider par un comptable malgache** (§12.9/§12.12-A). Le
module comptable retient la méthode **inventaire permanent** (décision du sprint GL) :
le coût des ventes sort du stock (37) vers les charges (607) à chaque vente livrée, et
l'achat réceptionné entre directement en stock (37) — et non en charge.

Partagé par la migration de seed (``0002_seed_chart``) et par ``gl.services``, qui
résout les comptes par ``code``.
"""

# --- Constantes de comptes (codes PCG 2005) ----------------------------------
EXPLOITANT = "108"        # Compte de l'exploitant (apport en fonds propres)
EMPRUNTS = "164"          # Emprunts auprès des établissements de crédit (prêt bancaire)
STOCK_MARCHANDISES = "37"  # Stocks de marchandises
FOURNISSEURS = "401"      # Fournisseurs
CLIENTS = "411"           # Clients
BANQUE = "512"            # Banques
MOBILE_MONEY = "517"      # Mobile money (autres organismes financiers)
CAISSE = "531"            # Caisse (espèces du point de vente)
COFFRE = "532"            # Coffre (trésorerie centrale)
COUT_DES_VENTES = "607"   # Coût des ventes (sortie de stock à la vente — inventaire permanent)
CHARGE_DIVERSE = "658"    # Charges diverses de gestion courante (écart de caisse négatif)
VENTES = "707"            # Ventes de marchandises
PRODUIT_DIVERS = "758"    # Produits divers de gestion courante (écart de caisse positif)

# Comptes de charge par défaut pour les catégories de dépense (classe 6).
ACHATS_NON_STOCKES = "606"  # Achats non stockés de matières et fournitures
SERVICES_EXTERIEURS = "62"  # Autres services extérieurs (transport, loyer…)

# A = Actif, P = Passif, CP = Capitaux Propres, CH = Charges, PR = Produits.
_A, _P, _CP, _CH, _PR = "Actif", "Passif", "Capitaux Propres", "Charges", "Produits"

# Plan de base (code, nom, type). `is_base=True` → non modifiable par le marchand (RG-K5).
CHART = [
    (EXPLOITANT, "Compte de l'exploitant", _CP),
    (EMPRUNTS, "Emprunts auprès des établissements de crédit", _P),
    (STOCK_MARCHANDISES, "Stocks de marchandises", _A),
    (FOURNISSEURS, "Fournisseurs", _P),
    (CLIENTS, "Clients", _A),
    (BANQUE, "Banques", _A),
    (MOBILE_MONEY, "Mobile money", _A),
    (CAISSE, "Caisse", _A),
    (COFFRE, "Coffre", _A),
    (ACHATS_NON_STOCKES, "Achats non stockés de matières et fournitures", _CH),
    (COUT_DES_VENTES, "Coût des ventes (marchandises)", _CH),
    (SERVICES_EXTERIEURS, "Autres services extérieurs", _CH),
    (CHARGE_DIVERSE, "Charges diverses de gestion courante", _CH),
    (VENTES, "Ventes de marchandises", _PR),
    (PRODUIT_DIVERS, "Produits divers de gestion courante", _PR),
]

# Types d'opération comptable (traçabilité de la génération auto — RG-K2).
TRANSACTION_TYPES = [
    ("SALE", "Vente"),
    ("SALE_REVERSAL", "Extourne de vente (annulation)"),
    ("PURCHASE", "Réception fournisseur"),
    ("SUPPLIER_PAYMENT", "Paiement fournisseur"),
    ("EXPENSE", "Dépense"),
    ("CAPITAL", "Apport de capital"),
    ("CASH_DIFFERENCE", "Écart de caisse"),
    ("MANUAL", "Écriture manuelle"),
    ("REVERSAL", "Extourne (contre-passation)"),
]
