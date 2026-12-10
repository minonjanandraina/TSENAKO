# Fonctionnalités possibles — Tsenako (par module)

> Brouillon dérivé de `MCD.dbs` / `NOTES_CONCEPTION.md`.
> Légende : **[MCD]** = portée par le modèle de données (`MCD.dbs`, mis à jour le 18/11) · **[APP]** = règle / logique applicative (Django, app offline) · **[+]** = reste à ajouter au MCD (lots / péremption uniquement).

---

## 1. Socle : Société & Utilisateurs
- Gérer la fiche société (nom, code, NIF, STAT, adresse, date de création) **[MCD]**
- Authentification, login, mot de passe (Django DRF) **[APP]**
- Gestion des rôles et permissions : vendeur, caissier, agent dépôt, agent d'approvisionnement, gérant **[MCD]** + **[APP]** (rôle non stocké dans `user`)
- Traçabilité « qui a créé quoi, quand » sur toutes les tables (`insertBy`, `insertDate`) **[MCD]**
- Suppression logique et restauration d'un enregistrement (`isDeleted`) **[MCD]**
- Multi-société (isolation des données par `companyId`) **[MCD]** partiel

## 2. Produits (Product)
- Créer / modifier / archiver un produit (nom, code, unité) **[MCD]**
- Unités de mesure : pièce, kg, m, l… (texte libre) **[MCD]**
- Catégories de produits hiérarchiques (type → sous-type) **[MCD]**
- Gestion des prix par période de validité (`dateValidFrom` / `dateValidTo`) **[MCD]**
  - prix d'achat de référence, prix de vente détail, prix détail maximum, prix de gros
- Historique des prix, prix courant d'un produit **[MCD]**
- Activer / désactiver un prix (`isActive`) **[MCD]**
- Recherche et filtre par code, nom, catégorie **[APP]**
- Import / export de la liste produits (CSV, Excel) **[APP]**
- Code-barres / QR code, photo produit **[MCD]**
- Lots, dates de péremption, FIFO/FEFO **[+]** (écartés pour l'instant)

## 3. Lieux : Dépôts (Storage) et Points de vente (Store)
- Créer des dépôts avec une hiérarchie multi-niveaux (`level`, `storageParentId`) **[MCD]**
- Visualiser l'arbre de distribution (sommet → terrain) **[MCD]** / **[APP]**
- Créer des points de vente rattachés à un dépôt par défaut **[MCD]**
- Garantir un code dépôt unique par société **[MCD]**
- Contrôle `parent.level > enfant.level` **[APP]**
- Activer / désactiver un lieu, déplacer un dépôt dans l'arbre **[APP]**

## 4. Stock (Storage_balance)
- Consulter le stock par dépôt et par produit **[MCD]**
- Consulter le stock consolidé d'un dépôt et de ses enfants **[APP]**
- Entrée en stock (réception d'un achat) **[MCD]**
- Sortie de stock (vente) **[MCD]**
- Transfert entre dépôts (2 mouvements OUT + IN liés) **[MCD]**
- Ajustement / inventaire (casse, perte, écart de comptage) **[MCD]**
- Historique complet des mouvements avec lien vers la vente / l'achat d'origine **[MCD]**
- Interdire le stock négatif (contrôle transactionnel) **[APP]**
- Recalcul / audit du stock : `Stock.quantity = Σ IN − Σ OUT` **[APP]**
- Alertes de stock bas, seuil minimum par produit **[MCD]**
- Valorisation du stock (valeur au prix d'achat) **[APP]** (approximation via `initPrice`)
- Inventaire physique avec feuille de comptage et validation **[MCD]**
- Demande de réapprovisionnement d'un dépôt enfant vers son parent **[MCD]**

## 5. Achats fournisseurs (Purchases)
- Gérer les fournisseurs (nom, téléphone, adresse, actif) **[MCD]**
- Créer une commande d'achat avec ses lignes **[MCD]**
- Suivre le cycle : brouillon → commandé → acheté → étiqueté → livré → reçu / annulé **[MCD]**
- Dates par étape de la commande **[MCD]**
- Réception et validation par l'agent du dépôt, avec quantités reçues ≠ commandées (manquants, casse) **[MCD]**
- Génération automatique des entrées en stock à la réception **[APP]**
- Paiement fournisseur depuis le coffre **[MCD]** (via `CoffreOperation`)
- Historique d'achats par fournisseur, par produit **[APP]**
- Comparaison des prix d'achat entre fournisseurs **[APP]**
- Paiement partiel / acompte fournisseur, dette fournisseur **[MCD]**
- Retour fournisseur **[MCD]**

## 6. Ventes (sales)
- Créer une vente avec ses lignes (point de vente, produits, quantités) **[MCD]**
- Vente au détail et vente en gros avec prix différents **[MCD]**
- Prix figé à la vente, copié depuis `ProductParameters` **[APP]**
- Circuit à 3 acteurs : vendeur (initie) → caisse (encaisse) → agent dépôt (livre) **[MCD]**
- Statuts : initiée → payée → livrée **[MCD]**
- Types de paiement : comptant, crédit, mixte **[MCD]**
- Vente anonyme comptant ; client obligatoire pour crédit et gros **[MCD]** / **[APP]**
- Décrémentation automatique du stock à la livraison **[APP]**
- Référence de vente, note **[MCD]**
- Ticket / facture imprimable, PDF **[APP]**
- Historique des ventes par client, vendeur, point de vente, période **[APP]**
- Annulation de vente et remise en stock **[MCD]** (statut `cancelled`)
- Retour client / avoir **[MCD]**
- Remises, promotions **[MCD]**
- ~~TVA / taxes~~ : non gérée pour le moment (cible : petits marchands)

## 7. Caisse & Trésorerie (Cashdesk)
### Clients et crédit
- Gérer les clients (nom, téléphone) **[MCD]**
- Suivre le crédit client : encours, historique **[MCD]** / **[APP]**
- Enregistrer un remboursement (par vente ou global) **[MCD]**
- Relances, plafond de crédit par client **[MCD]**

### Caisses et sessions
- Plusieurs caisses par point de vente **[MCD]**
- Ouverture de session avec fond de caisse issu du coffre **[MCD]**
- Une seule session ouverte par caisse **[APP]**
- Encaissements et décaissements dans le ledger de caisse (espèces, mobile money, carte) **[MCD]**
- Clôture : montant compté, théorique, écart **[MCD]**
- Dépôt de caisse vers le coffre (`CASH_DROP`) **[MCD]**
- Rapport de fin de journée (Z de caisse) **[APP]**

### Coffre
- Coffre central par société **[MCD]**
- Solde par mode (espèces, mobile money, banque) = Σ IN − Σ OUT **[MCD]**
- Entrées : capital, versement de caisse ; sorties : dépenses, paiement fournisseur **[MCD]**
- Rapprochement bancaire **[MCD]**
- Transfert entre modes (espèces → banque) **[APP]**

### Capital et prêts
- Enregistrer un apport (fonds propres, prêt bancaire) **[MCD]**
- Échéancier de remboursement d'un prêt (principal, intérêt, statut) **[MCD]**
- Suivi des échéances en retard, alerte avant échéance **[APP]**
- Génération automatique de l'échéancier à partir des paramètres du prêt **[APP]**

### Dépenses
- Catégories de dépenses liées à un compte de charge **[MCD]**
- Saisie d'une dépense (caisse, coffre ou hors caisse) avec photo justificative **[MCD]**
- Dépense au niveau société ou point de vente **[MCD]**
- Budget par catégorie, validation d'une dépense par un responsable **[MCD]**

## 8. Comptabilité générale (GL)
- Plan comptable (Actif, Passif, Capitaux propres, Charges, Produits) **[MCD]**
- Paramétrer le schéma comptable de chaque type d'opération (compte débit / crédit) **[MCD]**
- Écritures de journal avec lignes débit / crédit, liées à leur source (vente, achat, stock, manuelle) **[MCD]**
- Contrôle d'équilibre débit = crédit **[APP]**
- Génération automatique d'écritures à partir des ventes, achats, dépenses, apports **[APP]**
- Écritures manuelles **[MCD]**
- Grand livre, balance, compte de résultat, bilan simplifié **[APP]**
- Clôture de période, verrouillage des écritures **[MCD]**
- Export comptable **[APP]**

## 9. Rapports & tableaux de bord (transverse)
- Chiffre d'affaires par période, point de vente, produit, vendeur **[APP]**
- Marge brute (prix de vente − prix d'achat de référence) **[APP]**
- Meilleures ventes, produits dormants **[APP]**
- État du stock par dépôt, mouvements sur période **[APP]**
- Position de trésorerie : caisses + coffre **[APP]**
- Créances clients, dettes fournisseurs, échéances de prêts **[APP]**
- Dépenses par catégorie **[APP]**
- Écarts de caisse par caissier **[APP]**
- Export PDF / Excel **[APP]**

## 10. Journalisation, audit & synchronisation (LOG)
- Journal d'audit des modifications (table, ligne, anciennes / nouvelles valeurs) **[MCD]**
- Journal d'événements métier (vente terminée, transfert de stock, etc.) **[MCD]**
- Fonctionnement hors ligne avec identifiants `uuid` **[MCD]**
- Synchronisation PUSH / PULL par table avec journal de chaque exécution **[MCD]**
- Détection des enregistrements modifiés depuis la dernière synchro (`updatedAt` / `syncedAt`) **[MCD]**
- Gestion des conflits de synchronisation (règle de résolution) **[APP]**
- Reprise après échec, relance des lignes en erreur **[APP]**
- Sauvegarde / restauration **[APP]**
- Notifications (stock bas, échéance, écart de caisse) **[MCD]**

---

## Synthèse : ce qui n'est pas encore dans le MCD
Seul manque : lots / péremption / FIFO-FEFO (décision du 14/11 : pas de lots pour l'instant).
