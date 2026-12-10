# Conception — Backoffice web Tsenako

> Document de conception du **frontend web** (React + TypeScript). À lire avec
> `NOTES_CONCEPTION.md` (métier, règles `RG-*`, schéma) et la section §13 (API REST) qui est
> le **contrat** que le web consomme. Documentation en français (cible : petits marchands de
> Madagascar). La maquette de référence est `conception/design/tsenako-design.html`.

## 0. Positionnement

Tsenako a **deux clients** du même backend Django/DRF :

- **Web (ce document)** — application **complète**, en ligne : elle couvre **toutes** les
  fonctionnalités, y compris la **vente** et la **dépense** (ce n'est pas un simple back-office
  d'administration). C'est l'outil du propriétaire, du gérant et du personnel quand il y a du
  réseau (bureau, arrière-boutique, plusieurs postes).
- **Mobile (hors de ce document)** — Kotlin/Compose/Room, **hors ligne d'abord**, un seul
  appareil par point de vente, qui écrit uniquement via `/sync/push`. C'est **une autre façon
  d'utiliser le produit** sur le terrain, pas un sous-ensemble ni un périmètre différent.

**Conséquence d'architecture (§13.1).** Le web écrit **en ligne via les routes REST** (`POST
/sales`, `/sales/{id}/pay`, `/expenses`…). Le mobile écrit hors ligne puis synchronise. Les
deux appellent **les mêmes services serveur**, donc les mêmes règles s'appliquent quel que
soit le canal. Le web n'a donc **pas** besoin de gérer le protocole de synchro ni les PK
provisoires : il parle directement à l'API et le serveur tranche dans une transaction.

### Non-objectifs du web
- Pas de mode hors ligne complet (c'est le rôle du mobile). Une coupure réseau = erreur
  affichée + reprise, pas de file d'attente locale.
- Pas de PK provisoires, pas de `SyncCursor`, pas de résolution de conflits côté client.
- Le web **administre** les appareils mobiles (`/devices`, `/sync/status`) mais n'est pas
  lui-même un appareil de synchro.

## 1. Stack cible

| Couche | Choix | Raison |
|---|---|---|
| Langage | **TypeScript** (strict) | sûreté de type sur un domaine à montants entiers et règles nombreuses |
| Framework | **React 18+** | imposé par la conception (§11) |
| Build / dev | **Vite** | démarrage rapide, HMR, build léger |
| Données serveur | **TanStack Query (React Query)** | cache, invalidation, états de chargement/erreur, retris |
| Client HTTP | **fetch** encapsulé + **types générés depuis l'OpenAPI** (`/api/v1/schema`) | le contrat vient du serveur, pas réécrit à la main |
| Routing | **React Router** | SPA multi-écrans |
| Formulaires | **React Hook Form** + validation (zod) | formulaires de vente/achat complexes |
| État UI local | hooks React / **Zustand** si besoin (session, panier de vente) | léger |
| Styles | à décider (Tailwind recommandé) en reprenant la maquette `tsenako-design.html` | cohérence visuelle |
| i18n | **français par défaut**, malgache en option | cible Madagascar |
| Tests | **Vitest** + **Testing Library**, **MSW** (mock API), **Playwright** (e2e) | |

**Génération du client API.** Un script régénère les types et le client depuis
`GET /api/v1/schema` (OpenAPI 3, servi par drf-spectacular) avec `openapi-typescript` (types) et
un petit wrapper, ou `orval`. **Règle** : on ne duplique jamais à la main la forme d'une
réponse ; on régénère. Le schéma est la source de vérité du contrat.

## 2. Intégration API (le contrat, §13)

- **Base** : `"/api/v1"`. Toutes les routes (sauf `/auth/token`, `/health`, `/docs`,
  `/schema`) exigent un **JWT**.
- **Authentification** : `POST /auth/token` (`{username, password}`) → `{access, refresh}`.
  Le client met `Authorization: Bearer <access>` sur chaque requête. À l'expiration (401), il
  tente `POST /auth/token/refresh` une fois ; si ça échoue → déconnexion. `POST /auth/logout`
  blackliste le refresh. `GET /auth/me` fournit le **contexte** (société, rôles, points de
  vente et dépôts autorisés, paramètres) — à charger au login et à garder en mémoire.
- **Stockage des jetons** : en mémoire + `refresh` en cookie/stockage selon la politique de
  sécurité retenue (⚠ XSS). À trancher au Sprint 0 ; par défaut, mémoire + re-login.
- **Conventions de charge utile (§13.1)** :
  - **camelCase** partout (le serveur l'impose).
  - **Identifiants** : `GET /sales/{id}` ou `GET /sales/uuid:{uuid}`.
  - **Montants** = **entiers d'Ariary** (`number` JS entier ; jamais de décimale pour
    l'argent). Les **quantités** sont décimales (≤ 3 décimales, RG-M11). Voir §4.
  - **Transitions** = `POST /{ressource}/{id}/{action}` (`pay`, `deliver`, `validate`,
    `close`, `receive`…). **Jamais** de `PATCH` de statut.
  - **Création idempotente** : le client **génère un `uuid`** (v4) et l'envoie ; renvoyer le
    même `uuid` renvoie l'existant (200 au lieu de 201). Utile pour les double-clics et les
    renvois réseau.
  - **Concurrence optimiste** : à la modification d'un référentiel/document, renvoyer
    l'`updatedAt` lu ; si le serveur répond **409**, recharger et rejouer.
- **Modèle d'erreur** : `{ "code", "rule", "message", "details" }`. Codes HTTP : 400 (saisie),
  401 (non connecté), 403 (droit), 404, 409 (conflit/version), 422 (règle métier refusée).
  Le `rule` (`RG-*`) permet des messages traduits précis (ex. `RG-S3` → « stock insuffisant »,
  `RG-C5` → « solde caisse insuffisant »). **Afficher `message`** par défaut, mapper les
  `code`/`rule` connus vers un libellé i18n.
- **Listes** : pagination `?page=&pageSize=`, tri `?ordering=`, filtres nommés, `?search=`.

## 3. Rôles et permissions (RG-X6)

`GET /auth/me` renvoie `roles` (codes longs : `OWNER`, `MANAGER`, `CASHIER`, `SELLER`,
`STORAGE_AGENT`, `PURCHASING_AGENT`). Le serveur **applique** la matrice (il reste l'autorité) ;
le web **reflète** ces droits dans l'UI (masquer/désactiver ce qui n'est pas permis), selon la
matrice proposée §13 (provisoire tant que le point B §12.12 n'est pas tranché) :

| Écran / action | Rôles autorisés (indicatif §13) |
|---|---|
| Ventes (créer) | SELLER, CASHIER, MANAGER, OWNER |
| Vente : encaisser (`pay`) | CASHIER, MANAGER, OWNER |
| Vente : livrer (`deliver`) | STORAGE_AGENT, MANAGER, OWNER |
| Vente : annuler / retour validé | MANAGER, OWNER |
| Achats | PURCHASING_AGENT, MANAGER, OWNER (réception : STORAGE_AGENT) |
| Caisse (ouvrir/fermer) | CASHIER, MANAGER, OWNER |
| Dépenses (créer) | CASHIER, MANAGER, OWNER ; approuver : MANAGER, OWNER |
| Stock : ajustement/transfert/inventaire | STORAGE_AGENT, MANAGER, OWNER |
| Comptabilité, rapports | MANAGER, OWNER |
| Société, utilisateurs, paramètres, période comptable | OWNER |

**Principe UI** : l'absence de droit se traduit par un contrôle **absent ou désactivé**, pas
par un écran qui plante sur un 403. On garde malgré tout la gestion du 403 (double sécurité).

## 4. Transversaux (à implémenter une fois, réutilisés partout)

- **Argent** : type `Ariary = number` (entier). Formatage d'affichage « 12 500 Ar » (séparateur
  de milliers, aucune décimale). **Ne jamais** faire d'arithmétique monétaire fractionnaire
  côté web : les totaux de référence viennent du serveur. Le web peut **estimer** un total de
  panier pour l'affichage, mais le montant **réel** est celui renvoyé par `POST /sales`.
- **Quantités** : décimales bornées à 3 (RG-M11) ; pour une unité `PIECE`, entier. Valider à la
  saisie selon `product.unit`.
- **Dates** : ISO 8601 UTC pour les horodatages, `AAAA-MM-JJ` pour les dates ; afficher en
  fuseau local, saisir en local → convertir.
- **i18n** : toutes les chaînes externalisées ; messages d'erreur mappés par `code`/`rule`.
- **États** : chaque écran gère explicitement *chargement / vide / erreur / succès*.
- **Nombres négatifs interdits** là où le domaine l'interdit (montants, quantités) — validation
  côté formulaire **en plus** du serveur (le serveur tranche).

## 5. Écrans (spécification fonctionnelle → endpoints)

Chaque écran liste les routes consommées. Tout est filtré par la société de l'utilisateur.

### 5.1 Connexion & session
- Login (`/auth/token`), refresh silencieux, logout. Au login : `GET /auth/me` → contexte.
- Sélecteur de **point de vente actif** si l'utilisateur en a plusieurs (influe sur ventes/caisse).

### 5.2 Tableau de bord
- `GET /reports/dashboard` : ventes du jour, marge, caisse (coffre + sessions ouvertes),
  alertes. Compteur de notifications non lues (`GET /notifications?isRead=0`).

### 5.3 Catalogue
- Produits : `GET/POST/PUT/DELETE /products`, prix via `/product-parameters`, catégories
  `/product-types`. Photo via `PUT/GET /media/product/{uuid}` (RG-P8). Code-barres unique
  par société (gérer le 409).

### 5.4 Lieux
- Dépôts `/storages` (hiérarchie, RG-L3), points de vente `/stores`.

### 5.5 Ventes (POS web) — **cœur du web**
- Liste/filtre `GET /sales` ; détail `GET /sales/{id}` (lignes + `returnableQuantity` par ligne).
- Nouvelle vente : panier → `POST /sales` (lignes `{productId, quantity, discountAmount?}`,
  `saleType`, `customerId?`). Afficher le total renvoyé par le serveur.
- Encaisser : `POST /sales/{id}/pay` (`paymentType` CASH/CREDIT/MIXED, `paidAmount?`,
  `cashSessionId`). Livrer : `POST /sales/{id}/deliver`. Annuler : `POST /sales/{id}/cancel`.
- Remise : contrôle du seuil `DISCOUNT_MAX_PERCENT` → au dépassement, demander une validation
  gérant (RG-V7).
- Vente à crédit : `customerId` obligatoire, plafond contrôlé serveur (RG-V6) → gérer le 422.

### 5.6 Retours / avoirs
- `GET/POST /sale-returns` (lignes `{saleLineId, quantity}` ≤ `returnableQuantity`),
  `POST /sale-returns/{id}/validate`. `refundMode` : CASH/MOBILE_MONEY (caisse ouverte) ou
  CREDIT_NOTE (avoir, réduit l'encours). Montants au prorata affichés depuis le serveur.

### 5.7 Clients
- `GET/POST/PUT /customers` ; téléphone normalisé `+261…` (RG-V11, le serveur normalise).
- Encours & relevé : exposés par les rapports `/reports/receivables` et par l'encours calculé.
- Remboursement de crédit : `POST /credit-repayments`.

### 5.8 Achats & fournisseurs
- Fournisseurs `/suppliers`. Achats : `GET/POST /purchases`, cycle via
  `POST /purchases/{id}/advance` (DRAFT→…→DELIVERED) puis `/receive` (entrée en stock),
  `/pay` (dette fournisseur, depuis le coffre), `/cancel`. Dette & payables via
  `/reports/payables`.

### 5.9 Caisse & trésorerie
- Sessions : `GET/POST /cash-sessions` (ouverture), `POST /cash-sessions/{id}/close`
  (saisie du compté → écart affiché). Dépenses `/expenses` (+ `/{id}/approve`), apports
  `/capital-injections`. Soldes via `/reports/cash`.

### 5.10 Stock & inventaire
- Stock courant/valorisé : `GET /stocks`, `/reports/stock`. Mouvements : `GET /stock-movements`.
- Ajustements `POST /stock-movements/adjustments` (motif obligatoire), transferts `/transfers`,
  stock d'ouverture `/stock-movements/opening`.
- Inventaires `/stock-counts` (+`validate`/`cancel`), réappro `/replenishments`
  (+`submit`/`approve`/`reject`/`fulfill`).

### 5.11 Comptabilité
- Plan de comptes `GET /gl-accounts`, journal `GET /gl-entries`, balance
  `GET /accounting/trial-balance` (Σdébit = Σcrédit visible), périodes
  `GET/POST /accounting-periods` + `/{id}/close` (OWNER). Écritures **générées
  automatiquement** par le serveur — le web est en **lecture** ici (pas de saisie manuelle au
  Sprint 1 ; l'extourne manuelle viendra plus tard si besoin).

### 5.12 Rapports
- Les 8 rapports §13.11 (dashboard, sales, margin, stock, cash, receivables, payables,
  expenses), avec filtres de période/PDV/produit et **export CSV** (`/reports/{report}/export?format=csv`).

### 5.13 Notifications
- Cloche + liste `GET /notifications`, `POST /notifications/{id}/read`, `/read-all`.

### 5.14 Administration
- Société `GET/PUT /company`, utilisateurs `/users` (+ rôles), paramètres `/settings`
  (dont `DISCOUNT_MAX_PERCENT`, `SYNC_CONFLICT_POLICY`, `EXPENSE_PROOF_MIN_AMOUNT`,
  `REQUIRE_PRODUCT_PHOTO`). Appareils mobiles `/devices` (enregistrer/révoquer) et état de
  synchro `GET /sync/status`.

## 6. Design & composants

- Reprendre la **maquette** `conception/design/tsenako-design.html` (identité visuelle,
  couleurs, densité). En extraire un petit **design system** : boutons, champs, tableaux
  paginés, badges de statut (vente `init/paid/booked/cancelled`, achat, etc.), modale de
  confirmation pour les actions sensibles (annulation, clôture, validation d'inventaire).
- **Accessibilité** et usage **tactile** (le web peut tourner sur tablette en boutique) :
  cibles larges, lisibilité, peu de saisie clavier pour la vente.
- Composants transverses à mutualiser : `MoneyInput`/`MoneyDisplay` (Ariary entiers),
  `QuantityInput` (selon l'unité), `StatusBadge`, `DataTable` (tri/filtre/pagination serveur),
  `ActionButton` (gère droits + 422/409), `ErrorBanner` (mappe `code`/`rule`).

## 7. Qualité & sécurité

- **Types générés** depuis l'OpenAPI, régénérés en CI ; un écart contrat ⇒ build rouge.
- Tests : unités (formatage argent/quantité, mapping d'erreurs), intégration avec **MSW**
  (parcours vente, retour, achat), e2e **Playwright** sur le flux critique « vente → encaisser
  → livrer ».
- Ne jamais logguer de jeton ; en-têtes d'auth seulement vers l'API Tsenako.
- Respecter les droits côté UI **et** gérer les 401/403/409/422 proprement (double sécurité).

## 8. Points ouverts (à trancher avant / pendant le dev)
- Stockage du `refresh` (sécurité XSS) — Sprint 0.
- Librairie de styles (Tailwind proposé) et degré de reprise de la maquette — Sprint 0.
- Matrice de droits définitive (point B §12.12) — le web suit §13 en attendant.
- Besoin d'un **export PDF** des rapports (serveur ne fait que CSV pour l'instant).
- Multi-société pour un même utilisateur : non prévu (un compte = une société, §accounts).
