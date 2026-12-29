# Tsenako — Suivi des sprints

Source de vérité fonctionnelle : `conception/NOTES_CONCEPTION.md` (+ `MCD.dbs`).
Chaque sprint livre quelque chose qui tourne et des tests verts.

## ✅ Sprint 0 — Socle & outillage (terminé le 2026-11-22)

- [x] Dépôt git à la racine `Tsenako/` (`.gitignore`, `.gitattributes`), `legacy/` exclu
- [x] Backend Django 5.2 + DRF qui démarre, endpoint public `GET /api/v1/health`
- [x] SQLite en dev, PostgreSQL via `DATABASE_URL` en prod
- [x] Implémentation de référence **montants** (RG-M1…M8, M11) et **CMUP** (RG-S9)
- [x] Vecteurs d'or partagés serveur/mobile (`shared/fixtures`, `shared/spec`)
- [x] Décision **RG-M11** : quantités à 3 décimales, chemin monétaire en arithmétique entière
- [x] Tests : 38 verts

## ✅ Sprint 1 — Couche référentielle (terminé le 2026-11-22)

Modèles Django du socle, du catalogue et des lieux + migrations qui tournent.
Pas encore de stock, de ventes ni de services transactionnels.

- [x] `core` : modèles abstraits des 3 familles de synchro (complète / légère / document)
- [x] Socle : `Company`, `User` (ancre), `Role`, `UserRole`, `CompanySetting`
- [x] Catalogue : `ProductType`, `Product`, `ProductParameters`
- [x] Lieux : `Storage`, `Store`
- [x] Contraintes d'unicité du MCD (`UNIQUE(company, code)`, `(company, barcode)` partielle)
- [x] Correctifs §10 : PK en `BigAutoField`, typo `retailPrice_max_prince` → `retail_price_max`
- [x] Migration initiale + tests de modèles (unicité, colonnes de synchro) — 42 tests verts

## ✅ Sprint 2 — Stock & mouvements (terminé le 2026-11-22)

- [x] `Stock`, `StockMovement` (patron ledger, upsert par `(storage, product)`)
- [x] Service de mouvement (`inventory.services`, seule porte d'écriture sur `Stock`)
- [x] Stock négatif interdit dans la transaction (RG-S3) ; pas de pré-création (RG-S2)
- [x] CMUP câblé sur les entrées/sorties réelles via `core.cmup` (RG-S9)
- [x] Transferts en 2 mouvements (RG-S4), ajustements `ADJUST_IN/OUT` à motif, stock d'ouverture
- [x] Tests : 53 verts (+11)

## ✅ Sprint 3 — Ventes (terminé le 2026-11-22)

- [x] `Sale`, `SaleLine`, circuit `init → paid → booked` + annulation (`sales.services`)
- [x] Prix figés depuis `ProductParameters` (RG-V2/P6/P7), montants via `core.money`
- [x] Numérotation sans trou `V-00000N` via `core.sequences` + `DocumentSequence` (RG-X10)
- [x] Livraison : sortie de stock au CMUP via `inventory.services`, `SaleLine.unit_cost` figé (RG-V5/S9)
- [x] Règles de règlement RG-V13 (CASH/CREDIT/MIXED), client obligatoire crédit/gros (RG-V6)
- [x] Plafond de crédit (RG-V6), contrôle de remise `DISCOUNT_MAX_PERCENT` (RG-V7)
- [x] `Customer` + normalisation du téléphone malgache (RG-V11)
- [x] Annulation : stock remis si livré (RG-V8/X2)
- [x] Tests : 75 verts (+22)

**Différé au sprint Caisse** (crochets `TODO caisse` dans `sales/services.py`) :
lien `Sale.cash_session` (RG-V4), encaissement `CashOperation` au paiement,
remboursement à l'annulation (RG-V8/V13). L'encours client (RG-V10) est partiel
(sans retours ni remboursements, pas encore construits).
→ **Tout branché au sprint 4** (voir ci-dessous).

## ✅ Sprint 4 — Caisse & trésorerie (terminé le 2026-11-23)

Les deux ledgers d'argent, le cycle de session et le câblage des ventes à la caisse.

- [x] `Coffre`, `CashRegister`, `CashSession`, ledgers `CashOperation` / `CoffreOperation`
- [x] Soldes par mode recalculables (Σ IN − Σ OUT), service seule porte d'écriture
- [x] Cycle session : ouverture (fond sorti du coffre, RG-C3), clôture (écart RG-C2/C4, reversement espèces + mobile money au coffre)
- [x] Garde-fous : une seule session `OPEN` par caisse (RG-C1), solde caisse/coffre jamais négatif (RG-C5), aucune opération sur session `CLOSED`
- [x] `CapitalInjection` → entrée coffre (RG-C7, `OWNER_EQUITY`/`BANK_LOAN`)
- [x] `ExpenseCategory` + `Expense` : décaissement caisse/coffre/hors-caisse (RG-D1/D2), seuil de validation `PENDING` (RG-D3), justificatif obligatoire (RG-D5)
- [x] `CreditRepayment` → encaissement caisse, encours client déduit (RG-V10 quasi complet)
- [x] **Crochets `TODO caisse` du sprint 3 branchés** : `Sale.cash_session` posée en `paid` (RG-V4), `CashOperation` IN = `paidAmount` (RG-V13), remboursement `SALE_REFUND` OUT à l'annulation (RG-V8)
- [x] Tests : 90 verts (+15)

**Différé** : échéancier de prêt `LoanInstallment` (RG-M10, arrondi des termes) → sprint Prêt/GL ;
écart de caisse non nul (RG-C6) et comptes de charge `GlAccount` des catégories → sprint GL ;
rapprochement bancaire effectif (RG-C8) → colonnes présentes, service à venir.

## ✅ Sprint 5 — Achats / fournisseurs (terminé le 2026-11-23)

Ferme la boucle d'entrée du stock (jusqu'ici le stock n'entrait que par `opening`/ajustement)
et paie depuis le coffre — en miroir des ventes.

- [x] `Supplier`, `Purchase`, `PurchaseLine`, `SupplierPayment`, `PurchaseReturn`, `PurchaseReturnLine`
- [x] Cycle `DRAFT → ORDERED → PURCHASED → LABELED → DELIVERED → RECEIVED` (ou `CANCELLED`), une date par étape (RG-A1), pas de livraison partielle (RG-A2)
- [x] Réception : entrée en stock par ligne au CMUP via `inventory.services` (RG-A3), `quantityReceived` ≠ `quantityOrdered` possible (RG-A4)
- [x] Montants de ligne RG-M7 : prix unitaire saisi → `arrondi(qty × prix)` ; montant saisi → prix unitaire déduit (`double`)
- [x] Numérotation sans trou `A-00000N` posée à la commande (RG-X10)
- [x] Dette fournisseur = `total − Σ paiements − Σ retours validés` ; `SupplierPayment` ≤ reste à payer, sortie coffre `SUPPLIER_PAYMENT` (RG-A6, garde RG-C5)
- [x] Annulation interdite après réception (RG-A5)
- [x] Retour fournisseur : sortie de stock `PURCHASE_RETURN` à la validation, dette réduite (RG-A7)
- [x] Tests : 106 verts (+16)

**Différé** : écritures comptables (`GlEntry sourceType='PURCHASE'`) → sprint GL ;
paiement fournisseur depuis une caisse ouverte (alternative au coffre, RG-A6) → à brancher si besoin.

## ✅ Sprint 6 — Comptabilité générale (GL) (terminé le 2026-11-24)

Génération automatique des écritures depuis les documents validés, en partie double.
**Décision §12.12-A tranchée : inventaire permanent** — le coût des ventes sort du stock
(37) vers les charges (607) à chaque vente livrée, l'achat réceptionné entre en stock (37).

- [x] App `gl` : `GlAccount`, `GlAccountTransactionType(+Parameters)`, `AccountingPeriod`, `GlEntry`, `GlEntryLine`
- [x] Plan comptable PCG 2005 Madagascar pré-chargé par migration (`is_base`, RG-K5), + types d'opération
- [x] Moteur d'écritures (`gl.services`, seule porte) : équilibre exact Σdébit=Σcrédit (RG-K1), idempotent par `(source_type, source_id, type)`
- [x] Périodes : aucune écriture dans une période `CLOSED` (RG-K4) ; extourne = contre-passation (RG-K3)
- [x] Génération branchée **dans la transaction du document** (RG-K6) : vente (707 + coût 607/37), achat (37/401), paiement fournisseur (401/532|512), dépense (6x/531|532), apport (532/108|164), écart de caisse (658/531 ou 531/758, RG-C6)
- [x] Génération **différée** si aucune période ouverte (ni erreur ni blocage du document ; régénérable plus tard, §12.12-A) → les 106 tests des sprints 0–5 restent verts
- [x] `LoanInstallment` + échéancier de prêt (RG-M10 : Σ principal = capital, dernier terme absorbe l'arrondi ; `mark_overdue` → `LATE`, RG-C7)
- [x] Balance comptable (`trial_balance`)
- [x] Tests : 128 verts (+22)

**Différé** : routes REST GL (§13.10 : `/gl-accounts`, `/gl-entries`, `/accounting-periods`, `/trial-balance`) → sprint API/backoffice ;
`Notification` `CASH_DIFFERENCE` (RG-C6) → sprint Notifications ;
génération pilotée par `GlAccountTransactionTypeParameters` (ici les comptes sont résolus par code dans le service, les types ne servent qu'à la traçabilité) ;
fractionnement espèces/mobile money d'une vente dans l'écriture (part réglée imputée à 531) → à affiner si besoin ;
**numéros de comptes à faire valider par un comptable malgache** (RG-K5).

## ✅ Sprint 7 — Inventaires & réappro (terminé le 2026-11-24)

Ferme le module Storage_balance : inventaire physique et transferts inter-dépôts pilotés
par des documents à statut, s'appuyant sur `inventory.services` (seule porte sur `Stock`).

- [x] `StockCount` / `StockCountLine` (`inventory.counts`) : cycle `DRAFT → VALIDATED` (ou `CANCELLED`), un seul `DRAFT` par dépôt (RG-S6)
- [x] Validation : **théorique relu depuis `Stock`** (les sorties pendant le comptage comptent), écart par ligne → `ADJUST_IN`/`ADJUST_OUT` `sourceType='COUNT'` dans la transaction (RG-S6)
- [x] `ReplenishmentRequest` / `ReplenishmentRequestLine` (`inventory.replenishment`) : cycle `DRAFT → REQUESTED → APPROVED → FULFILLED` (ou `REJECTED`/`CANCELLED`)
- [x] Approbation plafonnée au stock disponible du dépôt fournisseur (RG-S8) ; exécution = transfert 2 mouvements `sourceType='REPLENISHMENT'` (RG-S4), garde stock négatif (RG-S3)
- [x] Numérotation sans trou `INV-00000N` / `RA-00000N` (RG-X10)
- [x] Tests : 142 verts (+14)

**Différé** : `Notification` `LOW_STOCK` (RG-S5) et notification au dépôt fournisseur à la soumission → sprint Notifications ;
routes REST (`/stock-counts`, `/replenishments`, §13.3) → sprint API/backoffice.

## ✅ Sprint 8 — Protocole de synchronisation (terminé le 2026-11-24)

Le cœur du modèle client/serveur (§11) côté serveur : identité par `uuid`, le serveur est
la vérité sur les PK, push idempotent, pull incrémental, conflits.

- [x] App `sync` : `Device` (registre serveur, un seul actif par PDV RG-X8), `SyncLog` (journal des runs)
- [x] **Registre** des tables synchronisées en ordre parents → enfants (§11.2), familles `full`/`document`/`light` déduites des modèles (champs scalaires + FK auto-détectés)
- [x] **Moteur** (`sync.engine`) : push **idempotent par `uuid`** (rejeu sans doublon), FK exprimées par `uuid` → résolues en PK serveur, savepoint par ligne (une ligne fautive n'abat pas le lot)
- [x] Ledgers (`light`) en ajout seul, jamais de conflit (RG-X3) ; référentiels/documents avec **détection de conflit** sur `updatedAt` serveur et politique `ASK`/`DEVICE_WINS`/`SERVER_WINS` (RG-X9)
- [x] **Pull incrémental** : `light` par `id > sinceId`, `full`/`document` par `updatedAt > sinceUpdatedAt` ; FK renvoyées en PK **et** `uuid` ; curseur + `hasMore`
- [x] Endpoints : `GET /sync/manifest`, `POST /sync/push`, `GET /sync/pull`, `GET /sync/logs`, `GET|POST /devices` (auth minimale `deviceId` + en-tête `X-Device-Key`)
- [x] Tests : 161 verts (+19, moteur + bout-en-bout HTTP)

**Différé** : auth utilisateur JWT complète (`/auth/token`), `/sync/status`, révocation d'appareil et `/media` (upload photo/justificatif) → sprint API/backoffice ;
traçage du conflit résolu dans `AuditLog` (anciennes/nouvelles valeurs, §847) → sprint LOG ;
côté **mobile** (Kotlin/Room : PK provisoires négatifs, `ON UPDATE CASCADE`, `SyncCursor` local) → sprint mobile.

## ✅ Sprint 9 — API REST backoffice & auth JWT (terminé le 2026-11-24)

Authentification JWT, couche de permissions par rôle et REST des référentiels (§13.1/13.2/13.3).

- [x] App `accounts` : `Account` relie `auth.User` (identifiants Django) ↔ ancre de sync `User` + société ; rôles via `UserRole`
- [x] JWT (SimpleJWT) : `POST /auth/token`, `/auth/token/refresh`, `/auth/logout` (blacklist), `GET /auth/me` (société, rôles, PDV/dépôts, paramètres), `PUT /auth/me/password`
- [x] Permissions par rôle (`accounts.permissions.HasAnyRole`) — **matrice proposée §13** appliquée (point B §12.12, provisoire) ; alias `PRO/GER/CAI/VEN/DEP/APP` ↔ `OWNER/MANAGER/...`
- [x] App `api` : socle REST (`ReferentialViewSet`) — **camelCase**, lookup `id` ou `uuid:{uuid}`, création **idempotente par `uuid`**, concurrence optimiste (`updatedAt` périmé → 409), suppression **logique** (`isDeleted`), **périmètre société** (RG-X6), `insert_by` imposé serveur
- [x] Ressources : `/products`, `/product-types`, `/product-parameters`, `/storages`, `/stores`, `/customers`, `/suppliers`, `/roles` (lecture seule), `/company`, `/settings[/{key}]`, `/users[/{id}/roles]`
- [x] Défaut DRF : `IsAuthenticated` (routes publiques `/health` et appareil `/sync/*` surchargent en `AllowAny`)
- [x] Tests : 177 verts (+16, auth + conventions REST + permissions + scope)

**Différé** : routes REST **documents / ledgers / actions** (`/sales` + `pay|deliver|cancel`, `/purchases` + `receive|pay`, `/stock-counts`, `/replenishments`, GL, caisse) et **rapports** (§13.6–13.11) → sprint API 2 ;
`/media` (upload photo/justificatif), `/sync/status`, révocation d'appareil, `/schema` OpenAPI ;
scope fin par PDV pour `VEN`/`CAI` (ici scope société) ; matrice de droits définitive (point B).

## ✅ Sprint 10 — API 2 : documents & actions métier en REST (terminé le 2026-11-24)

Expose en REST les documents/ledgers et leurs transitions, câblés sur les services déjà
testés (même service quel que soit le canal). Transitions = `POST /{ressource}/{id}/{action}`,
jamais de `PUT`/`PATCH`/`DELETE` sur un document (§13.1).

- [x] **Ventes** : `GET/POST /sales` + `/{id}/pay|deliver|cancel` (circuit `init→paid→booked`)
- [x] **Achats** : `GET/POST /purchases` + `/{id}/advance|receive|pay|cancel`
- [x] **Caisse** : `GET/POST /cash-sessions` (ouverture) + `/{id}/close`
- [x] **Inventaire** : `/stock-counts` (+`validate`/`cancel`), `/replenishments` (+`submit`/`approve`/`reject`/`fulfill`)
- [x] **Stock** : `GET /stocks` (filtres, `belowMinStock`), `GET /stock-movements`, `POST /stock-movements/adjustments`, `POST /transfers`
- [x] **Compta** : `GET /gl-accounts`, `GET /gl-entries`, `GET/POST /accounting-periods` + `/{id}/close`, `GET /accounting/trial-balance`
- [x] Périmètre société (RG-X6), lookup `id`/`uuid:`, documents imbriquant leurs lignes, rôles par action (matrice §13), erreurs métier → 422 `{code, rule, message}`
- [x] Tout dans Swagger (`/api/v1/docs`) avec « Try it out »
- [x] Tests : 186 verts (+9, circuits bout-en-bout vente/achat + stock + clôture de période)

**Différé** : dépenses / apports / remboursements crédit en REST, rapports agrégés (§13.11),
`/media`, `/sync/status`, `/sales/{id}/return` (avoir client), scope fin par PDV pour `VEN`/`CAI`.

## ✅ Sprint 11 — Notifications (terminé le 2026-11-24)

Ajoute le modèle `Notification` (§9) et la génération automatique depuis les services métier,
plus les routes de consultation. `userId` NULL = visible par tous les utilisateurs de la société.

- [x] App `notifications` : modèle `Notification` (sync documents), service `notify()` **dédupliqué** (pas de doublon non lu par entité)
- [x] Générateurs branchés : `LOW_STOCK` à la sortie de stock sous le seuil (RG-S5), `CASH_DIFFERENCE` à la clôture (RG-C6), `EXPENSE_PENDING` au-delà du seuil (RG-D3), `REPLENISHMENT_REQUEST` à la soumission (RG-S8), `LOAN_LATE`/`LOAN_DUE` sur échéancier (RG-C7, `mark_overdue` + `notify_due`)
- [x] REST : `GET /notifications` (`?isRead=&type=`, + compteur non lues), `POST /notifications/{id}/read`, `POST /notifications/read-all` ; portée société **et** utilisateur (RG-X6)
- [x] `Notification` ajoutée au registre de synchro (famille documents)
- [x] Tests : 198 verts (+12, génération + dédup + endpoints + portée)

**Différé** : balayage planifié des échéances de prêt (commande/cron appelant `notify_due`/`mark_overdue`) ; notifications ciblées par rôle (ici société entière via `user=NULL`).

## ✅ Sprint 12 — Rapports (terminé le 2026-11-24)

Endpoints agrégés en lecture seule (§13.11), réservés PRO/GER (stock aussi DEP), sur les
mêmes sources de vérité que le métier (montants entiers, coût CMUP figé, encours/dette services).

- [x] `GET /reports/dashboard` : ventes, marge, caisse (coffre + sessions ouvertes), alertes du jour
- [x] `GET /reports/sales` : total + ventilation par point de vente et par produit (filtres `from/to/storeId/productId/sellerId`)
- [x] `GET /reports/margin` : marge par produit au CMUP figé (RG-V12/M6)
- [x] `GET /reports/stock` : stock valorisé au CMUP + produits sous le seuil (RG-S5/S9)
- [x] `GET /reports/cash` : sessions, écarts, soldes du coffre par mode (RG-C2/C6)
- [x] `GET /reports/receivables` : encours clients + ancienneté (RG-V10) ; `GET /reports/payables` : dettes fournisseurs (RG-A6)
- [x] `GET /reports/expenses` : dépenses par catégorie vs budget mensuel (RG-D4)
- [x] Tests : 207 verts (+9, chiffres exacts sur un scénario achat→vente→dépense)

**Différé** : export CSV/PDF (`/reports/{report}/export`, §13.11) → selon besoin.

Le **backend est fonctionnellement complet** (socle, catalogue, lieux, stock, ventes, achats,
caisse/trésorerie, comptabilité, inventaires/réappro, synchro, API REST + JWT, notifications,
rapports). Restent les clients et quelques routes mineures différées.

## ✅ Sprint 13 — Routes différées (terminé le 2026-11-24)

Rattrape les routes laissées de côté par les sprints 9–12, câblées sur les services existants.

- [x] **Dépenses** : `GET/POST /expenses`, `POST /expenses/{id}/approve` (RG-D1…D6)
- [x] **Apports** : `GET/POST /capital-injections` (→ coffre + écriture + échéancier de prêt, RG-C7)
- [x] **Remboursement crédit** : `POST /credit-repayments` (encaissement caisse, RG-V10)
- [x] **Stock d'ouverture** : `POST /stock-movements/opening` (IN/OPENING au coût, RG-S9)
- [x] **Export CSV** : `GET /reports/{report}/export?format=csv` (PDF non supporté) ; `URL_FORMAT_OVERRIDE=None` pour rendre `?format=` aux rapports
- [x] **`/sync/status`** : dernière synchro + dernier run par appareil (backoffice, PRO/GER)
- [x] **Médias** : `PUT/GET /media/{entity}/{uuid}` (photo produit / justificatif dépense), stockées sous `MEDIA_ROOT`, scope société (RG-P8/D5)
- [x] Tests : 217 verts (+10)

**Toujours différé** : avoir client / retour de vente (`SaleReturn`/`SaleReturnLine` — domaine à part entière, RG-V9/M8) ; export **PDF** des rapports.

## ✅ Sprint 14 — Retours client / avoirs (terminé le 2026-11-24)

Dernier domaine métier manquant : `SaleReturn` / `SaleReturnLine` (§6, RG-V9/M8).

- [x] Modèles `SaleReturn` (document à statut) / `SaleReturnLine`, migration + registre de synchro
- [x] Service (`sales.returns`) : cycle `DRAFT → VALIDATED`, retour **uniquement sur vente livrée**, quantité ≤ vendu − déjà retourné, motif obligatoire (RG-V9)
- [x] Montants au **prorata** du prix de vente et de la remise globale (RG-M8) ; remise en stock `SALE_RETURN` IN au **coût figé** (RG-S9/§251)
- [x] Remboursement espèces/mobile (`CashOperation` OUT caisse ouverte) **ou** avoir `CREDIT_NOTE` → réduit l'encours client (RG-V10, `outstanding_balance` complété)
- [x] Écriture comptable inverse (707 ↔ 531/411 + reprise du coût 37/607, RG-K2/§956)
- [x] REST : `GET/POST /sale-returns` + `POST /sale-returns/{id}/validate` (création CAI/GER/PRO, validation GER/PRO)
- [x] Tests : 227 verts (+10, service + REST + stock + compta + encours)

**Le backend métier est complet.** Note mineure : RG-V8 « annulation possible … sans retour » — un garde-fou empêchant d'annuler une vente déjà retournée reste à ajouter si souhaité.

## ✅ Évolution (serveur + web) — Affectation des utilisateurs aux lieux (RG-X6, 2026-12-08)

Décision du 08/12 : les rôles **opérationnels** n'opèrent que sur leurs lieux — vendeur / caissier
sur leurs points de vente, agent dépôt / approvisionnement sur leurs dépôts ; gérant et propriétaire
voient toute la société ; un utilisateur limité **sans lieu ne voit rien** (sûr par défaut).

- [x] MCD : tables `UserStore` et `UserStorage` (groupe Security, sync complète, 51 tables) ;
  `NOTES_CONCEPTION.md` à jour, RG-X6 passe de `[legacy]` à `[décidé 08/12]`
- [x] Serveur : périmètre central `accounts/places.py`, appliqué aux listes (ventes, retours, sessions,
  tiroirs, achats, inventaires, réappro, stock, mouvements, dépenses, rapport stock, `/auth/me`) et
  aux créations. **Une session de caisse appartient au point de vente de son tiroir** : l'ouvrir sur
  le tiroir d'un PDV non affecté est refusé (`PLACE_FORBIDDEN`, RG-X6). Transfert : depuis un dépôt
  affecté vers tout dépôt de la société. `PUT /users/{id}/places` (retraits logiques, RG-X2)
- [x] Migration de données : les utilisateurs limités **existants** sont affectés à tous les lieux de
  leur société (aucun changement visible à l'introduction de la règle)
- [x] **Faille corrigée** : `/sync/push` acceptait toute table, dont `UserRole` et `CompanySetting` (un
  téléphone pouvait s'octroyer un rôle). Comptes, rôles, affectations, société et paramètres sont
  désormais en **descente seule** (`READ_ONLY_TABLE`) ; le manifeste indique `push` par table
- [x] Web : colonne « Lieux » (« Toute la société », « Aucun lieu » signalé) et dialogue d'affectation
- [x] Tests : serveur **267** (+9), web **58** (+1)
- [ ] **Mobile** : rejouer le même périmètre en Kotlin (invariant n°1) — à faire avec l'app mobile

## ✅ Utilisateurs, rôles & privilèges (10/12, point B tranché)

Décision du 10/12 : **le propriétaire crée les rôles et choisit leurs privilèges** (une action métier
= un privilège, ~35 au catalogue) ; les utilisateurs sont **invités par email** (lien d'activation
à usage unique, 48 h) et choisissent leur mot de passe ; un mot de passe réinitialisé par
l'administrateur doit être changé à la connexion suivante.

- [x] MCD : `Role` devient propre à la société (`companyId`, `isSystem`, `UNIQUE(companyId, code)`),
  nouvelle table `RolePrivilege` (groupe Security, sync complète, 52 tables) ; notes §2, RG-X6,
  §12.12 B et §13.2/13.3 à jour
- [x] Serveur : catalogue `accounts/privileges.py` ; **tous** les contrôles par rôle remplacés par un
  privilège (référentiels, ventes, caisse, stock, achats, trésorerie, compta, rapports, appareils,
  périmètre par lieu via `place.all`). Rôles CRUD `/roles`, `/privileges`, invitation `POST /users`
  `{email, roleIds}`, `POST /users/{id}/invite`, `/auth/activate` (public), blocage
  `PASSWORD_CHANGE_REQUIRED`. **Pas d'escalade** : on n'accorde que ce que l'on détient ; seul un
  propriétaire touche au rôle et aux comptes propriétaires
- [x] Migration de données : les rôles globaux deviennent, par société, les 6 **rôles de départ**
  porteurs de l'ancienne matrice — chaque utilisateur garde exactement ses droits (vérifié sur une
  copie de la base de dev)
- [x] **Faille corrigée** : `discountOverride` (remise au-delà du plafond, RG-V7) était accepté de
  n'importe quel vendeur — c'est désormais le privilège `sale.discount_override`
- [x] Email : console en dev ; SMTP en prod via `EMAIL_URL`, `DEFAULT_FROM_EMAIL`, `WEB_BASE_URL`
  (voir `server/.env.example`)
- [x] Web : menu et écrans filtrés par privilège (`can()` / `usePrivileges()`) ; Administration →
  « Utilisateurs » (invitation, statut « Invitation envoyée », renvoi, réinitialisation) et
  « Rôles & droits » (éditeur par module, droits non détenus grisés) ; pages `/activate` et
  `/password` (imposée tant que le changement est requis)
- [x] Tests : serveur **279** (+12), web **64** (+6) ; parcours complet vérifié sur serveur réel
  (invitation → activation → connexion → réinitialisation → changement imposé)
- [ ] **Mobile** : lire `RolePrivilege` (descente seule) et rejouer les contrôles par privilège en
  Kotlin (invariant n°1)
- [ ] Prod : configurer `EMAIL_URL` et lancer `migrate` (`company.0002`, `accounts.0002`)

## ✅ Transferts entre dépôts : document à statut (10/12, RG-S10)

- [x] Conception : tables `Transfer` / `TransferLine` dans `MCD.dbs` (groupe Storage_balance,
  **sync documents**, 54 tables) ; notes §5, RG-S4/S8 complétées, **RG-S10** ajoutée, routes §13.3
- [x] Cycle `PREPARATION → SENT → RECEIVED` (ou `CANCELLED` avant envoi) : préparation modifiable
  sans mouvement ; **envoi** = sortie `TRANSFER` au dépôt source au CMUP (figé sur la ligne),
  référence `TR-` sans trou, notification `TRANSFER_SENT` ; **réception** = entrée au dépôt
  destination au coût figé, reçu ≤ envoyé, écart = **perte en transit** `ADJUST_OUT` motivée
- [x] Réappro : « Satisfaire » crée le transfert en préparation (réponse `transferId`) ; annuler ce
  transfert rouvre la demande (`APPROVED`)
- [x] Privilèges `transfer.send` (dépôt source) et `transfer.receive` (dépôt destination, RG-X6) ;
  migration `company.0003` : les rôles qui avaient `stock.adjust` les reçoivent (continuité)
- [x] API `/transfers` (GET/POST, `?status=`), `/transfers/{id}` (GET/PUT en préparation),
  `/send`, `/receive`, `/cancel` ; l'ancien transfert immédiat est retiré
- [x] Web : liste filtrée, préparation au catalogue (`/transfers/new`, `/:id/edit`), détail avec
  frise, envoi, réception en place (motif exigé si perte) ; lien réappro ↔ transfert
- [x] Tests : serveur **287**, web **67** ; migrations appliquées à la base de dev (copie
  `dev-before-transfers.sqlite3`)
- [ ] **Mobile** : rejouer RG-S10 en Kotlin (invariant n°1)
- [ ] Prod : lancer `migrate` (`inventory.0003`, `company.0003`, `notifications.0002`)

## ✅ Produits : prix obligatoires à la création, prix versionnés, photo exigée (10/12, RG-P9)

- [x] Conception : **RG-P9** ajoutée, RG-P8 complétée, routes §13.3 ; aucune table nouvelle (les
  versions de prix utilisent `dateValidFrom/To` + `isActive` de `ProductParameters`, RG-P6)
- [x] Création `POST /products` avec `prices` (détail, détail max, achat de référence obligatoires ;
  gros facultatif ; détail ≤ max) — produit et premier prix dans une même transaction
- [x] Changement de prix `POST /products/{id}/prices` (date d'effet ≥ aujourd'hui) : nouvelle version,
  la précédente est clôturée, jamais réécrite ; `GET` = historique ; `/product-parameters` en lecture
  seule ; la vente résout son prix via le même service (`catalog.pricing`)
- [x] Photo : l'envoi renseigne `Product.photo` ; à l'écran, photo obligatoire à la création si
  `REQUIRE_PRODUCT_PHOTO = 1`, badge « manquante » dans la liste
- [x] Web : formulaire de création produit + prix + photo ; fenêtre « Prix » avec version en
  vigueur, historique (en vigueur / programmé / clôturé / remplacé) et « Modifier le prix » pré-rempli
- [x] Tests : serveur **291** (+4), web **70** (+3)
- [ ] **Mobile** : rejouer RG-P9 en Kotlin (invariant n°1)

## ✅ Fiche utilisateur complète, création avec mot de passe provisoire (21/12)

- [x] `Account` : téléphone, fonction, note interne (migration `accounts.0003`) ; prénom / nom sur `auth.User`
- [x] `POST /users` : fiche complète + `password` facultatif (mot de passe provisoire, changement imposé, aucun email) ;
  sans `password`, invitation par email comme avant
- [x] `PATCH /users/{id}` : modification de la fiche et de l'email (= identifiant) ; tous les contrôles avant écriture
  (une requête refusée ne modifie rien)
- [x] Web (Administration → Utilisateurs) : « Nouvel utilisateur » (sections Identité / Contact et connexion / Accès /
  Note interne, choix invitation ou mot de passe provisoire), action « Modifier », colonnes Nom, Identifiant, Téléphone

## ✅ Multi-sociétés et inscription gratuite (2026-12-29)

- [x] **Cloisonnement de la synchro par société (RG-X13)** — corrige une fuite : `/sync/pull` renvoyait les lignes de
  toutes les sociétés et `/sync/push` acceptait un `uuid` ou une FK d'une autre société. `sync/tenancy.py` : chemin
  vers la société pour chaque table (un test impose qu'aucune table synchronisée n'en manque) ; pull filtré, push
  refusé hors société (ligne existante, parents, contrôle après écriture). Plan comptable commun en `PULL_ONLY`.
- [x] Backoffice : les FK des sérialiseurs (`ReferentialViewSet.get_serializer`) ne proposent que les lignes de la
  société ; création avec l'`uuid` d'une autre société → 409
- [x] **Catégories par société** : `ProductType.company` (MCD `companyId`), migration `catalog.0002` (catégories
  existantes attribuées à la société de leurs produits, dupliquées si partagées)
- [x] `company/bootstrap.py` : le minimum pour vendre (rôles, dépôt, PDV, caisse, coffre, période de l'année,
  paramètres, 4 catégories de base), partagé par l'inscription et `seed_demo`
- [x] **`POST /auth/signup` (RG-X14)** : inscription publique, propriétaire sans mot de passe + lien d'activation
  (email de bienvenue), renvoi du lien si en attente, 409 si actif, limite par IP (`SIGNUP_RATE`, `NUM_PROXIES`),
  champ piège. `SITE_NAME` pour les emails. Tests : `api/tests/test_signup.py`, isolation dans `sync/tests`

## ✅ Mot de passe oublié et nom de la plateforme (2026-12-29)

- [x] **RG-X15** `POST /auth/password/forgot` (réponse identique que le compte existe ou non, limite par IP
  `PASSWORD_RESET_RATE`) et `GET/POST /auth/password/reset` (jeton propre, 2 h, caduc après changement du mot de
  passe ou connexion) ; un compte jamais activé reçoit un nouveau lien d'activation. Tests : `test_password_reset.py`
- [x] Emails signés « L'équipe {SITE_NAME} » ; défauts `SITE_NAME=Antsenakely`,
  `DEFAULT_FROM_EMAIL=Antsenakely <notifications@antsenakely.com>`, titre OpenAPI « Antsenakely API »

## ✅ Statut légal à l'inscription (2026-12-30)

- [x] **RG-X16** `POST /auth/signup` exige `legalStatus` : `FORMAL` (NIF 10 chiffres, STAT 17 chiffres, siège →
  `Company` ; forme juridique + RCS → `company.FormalRegistration`) ou `INFORMAL` (CIN 12 chiffres, délivrance,
  naissance, lieu, adresse de l'activité → `company.InformalIdentity`) ; responsable majeur. Migration
  `company.0004_legal_identity` (tables hors MCD et hors synchro). Tests dans `test_signup.py`

## 🚧 Sprints suivants

- [ ] App mobile (Kotlin/Compose/Room) rejouant les vecteurs partagés · Backoffice web (React/TS)
- [ ] Finitions optionnelles : export PDF, garde RG-V8 (vente retournée non annulable), scope fin par PDV (`VEN`/`CAI`)

## Décisions transverses

- **DB en snake_case Django** (`id` `BigAutoField`, colonnes snake_case). Le MCD est en camelCase ; la correspondance camelCase de l'API (§13) est portée par les sérialiseurs DRF, pas par les colonnes. L'identité inter-systèmes est l'`uuid`, jamais le nom de colonne ni le PK entier.
