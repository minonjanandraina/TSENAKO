# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

> Documentation et décisions sont en **français** (cible : petits marchands de Madagascar). Garder cette langue pour les notes de conception et les commentaires métier.

## État du projet

**Backend fonctionnellement complet** (Django/DRF, ~316 tests verts, API REST + JWT + OpenAPI sur `/api/v1`) et **backoffice web couvrant tous les modules** (React/TS, ~75 tests). L'app mobile Kotlin n'existe pas encore dans ce dépôt : les règles « des deux côtés » (invariant 1) n'ont aujourd'hui que leur moitié Python. La conception reste la **source de vérité** : toute implémentation découle des décisions déjà prises (lire la conception avant de coder), pas de choix nouveaux. Suivi : `SPRINTS.md` (serveur) et `sprints_front.md` (web) — y ajouter une entrée datée à chaque évolution, et mettre à jour `NOTES_CONCEPTION.md` (règle `RG-*`, route §13) quand une règle ou une route change.

Tsenako est une refonte **synchronisée client/serveur** de `legacy/` (une app Android autonome, mono-appareil, sans serveur). Le domaine : gestion pour petits commerçants — stock multi-dépôts, achats, ventes, caisse/trésorerie, comptabilité PCG 2005 Madagascar.

## Organisation du dépôt (racine = `Tsenako/`, **ce dossier**)

- `conception/` — **source de la conception.**
  - `MCD.dbs` — **source de vérité du schéma** (modèle DbSchema, SQLite, 54 tables). En cas de divergence, c'est le code/les notes qu'on corrige pour coller au `.dbs`.
  - `NOTES_CONCEPTION.md` — miroir lisible du `MCD.dbs` + règles métier + stack + API. **Le document à lire en premier.** Sections clés : §11 stack & protocole de synchro, §12 règles métier (`RG-*`), §12.11 montants/arrondis, §13 liste des API.
  - `conception_front.md` — conception du **backoffice web** (React/TS), à lire avec §13.
  - `Architecture.drawio`, `design/tsenako-design.html` (maquette), `draft.md`.
  - `*.bak` et `*.before-*` : instantanés historiques — **ne pas éditer, ne pas prendre pour la version courante.**
- `server/` — **backend Django/DRF** (apps : core, company, catalog, places, inventory, customers, sales, cashdesk, purchases, gl, notifications, sync, accounts, api). Tests `pytest` ; venv `.venv/`.
- `web/` — **backoffice web** (Vite + React + TypeScript), client en ligne de l'API.
- `shared/` — **vecteurs d'or partagés** serveur/mobile (`spec/`, `fixtures/`) ; les tests serveur les rejouent via `parents[3]/shared`.
- `SPRINTS.md`, `sprints_front.md` — suivi des sprints (serveur / web).
- `legacy/` — ancienne app Android autonome (Kotlin/Compose/Room). **Référence fonctionnelle uniquement.** Les règles marquées `[legacy]` dans les notes en sont tirées et restent **à confirmer** avant de les coder. Attention aux écarts : le legacy est mono-appareil sans sync, stocke les quantités en millièmes entiers (`_milli`) et les PK en UUID — Tsenako diffère (voir ci-dessous).

Dépôt git (`main`), poussé sur GitHub (`origin`) ; l'historique a été aplati en un commit de bêta, puis un commit par évolution. `legacy/` est ignoré par git et peut être absent de la copie de travail.

## Commandes

Environnement Windows (PowerShell + Git Bash). Le venv serveur est `server/.venv/` (Python 3.12).

```sh
# Backend (depuis server/)
.venv/Scripts/python.exe manage.py migrate && .venv/Scripts/python.exe manage.py seed_demo   # démo : owner / owner12345
.venv/Scripts/python.exe manage.py runserver 127.0.0.1:8000
.venv/Scripts/python.exe -m pytest -q                                   # toute la suite (~2 min)
.venv/Scripts/python.exe -m pytest -q api/tests/test_admin.py           # un fichier
.venv/Scripts/python.exe -m pytest -q -k "price and history"            # par mot-clé
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run     # aucun modèle oublié

# Web (depuis web/) — le backend doit tourner pour `dev` (proxy /api → 127.0.0.1:8000)
npm run dev                      # http://localhost:5173
npx tsc -b --noEmit              # types
npm run lint                     # ESLint, 0 warning toléré
npx vitest run src/pages/pos     # un dossier / fichier de tests ; `npm test` = toute la suite
npm run build                    # tsc + vite build
npm run gen:api                  # régénère src/types/api.ts depuis /api/v1/schema (backend lancé)

# Docker (depuis la racine) — SQLite par défaut ; PostgreSQL en ajoutant docker-compose.postgres.yml
docker compose up -d --build     # web nginx sur ${WEB_PORT:-80}, .env racine (modèle : .env.docker.example)
docker compose logs -f server    # migrations, seed (SEED_DEMO=1), gunicorn
```

Sous Windows, **Docker Desktop doit être lancé** (sinon « failed to connect to the docker API »). Le conteneur `server` exécute `docker-entrypoint.sh` : attente de la base, `migrate`, `seed_demo` si `SEED_DEMO=1`, puis gunicorn ; nginx (`web/nginx.conf`) sert le build React et relaie `/api/` vers `server:8000`.

## Structure du code (ce qu'il faut savoir avant de modifier)

**Serveur.** Les règles métier vivent dans des **services** par app (`sales/services.py`, `catalog/pricing.py`, `inventory/…`, `core/money.py` + `core/cmup.py` = implémentation de référence vérifiée contre `shared/fixtures`, `core/sequences.py` = références sans trou). L'app `api/` n'est qu'une couche HTTP qui les appelle :
- `api/base.py` — `ReferentialViewSet` : scope société, lookup `id` ou `uuid:…`, création idempotente par `uuid`, 409 sur unicité, suppression logique ; `write_privilege` = privilège exigé pour écrire, `store_scope`/`storage_scope` = périmètre par lieu.
- `api/views.py` (référentiels, actions `@action` comme `products/{id}/prices`), `api/business.py` (documents et actions de statut, en vues fonction), `api/users.py` (utilisateurs, rôles), `api/extras.py` (médias), `api/reports.py`.
- **Multi-sociétés** (inscription libre `POST /auth/signup`, RG-X14) : toute donnée appartient à une société. `sync/tenancy.py` donne le chemin vers la société de chaque table synchronisée (une nouvelle table doit y figurer, un test le vérifie) ; `ReferentialViewSet` restreint ses FK à la société. Seul le plan comptable (`GlAccount…`) est commun. Le démarrage d'une société (rôles, lieux, caisse, période, catégories) est dans `company/bootstrap.py`.
- Contrôle d'accès : `accounts.permissions` (`account_of`, `require(account, "privilege")`) et `accounts.places.scope(qs, account, store=…/storage=…)` pour RG-X6. Les nouveaux privilèges s'ajoutent au catalogue `accounts/privileges.py`.
- Erreurs métier : un service lève `ValueError` (message en français, citant la règle) ; la couche API la traduit en 422 `{"code": "BUSINESS_RULE", "message"[, "rule"]}` (`_service_error` dans `business.py`). Le front affiche le message et traduit certains codes/règles dans `web/src/lib/errors.ts`.
- Paramètres société (`CompanySetting`, ex. `REQUIRE_PRODUCT_PHOTO`) : exposés au front dans `context.settings` de `/auth/me`.

**Web.** Client en ligne, le serveur tranche (pas de calcul monétaire de référence côté web).
- `lib/api.ts` (fetch + refresh JWT), `lib/crud.ts` (`createResource(path)` → `list/get/create/update/remove`), `lib/resources.ts` (ressources et types des référentiels), un module par domaine (`pos.ts`, `purchases.ts`, `stock.ts`, `admin.ts`…), `lib/hooks.ts` (`useList`), `lib/prices.ts` (version de prix en vigueur, RG-P6).
- Composants partagés : `ResourceManager` + `CrudForm` (écrans de référentiel pilotés par un schéma de champs ; `group` sur un champ = sections en grille), `Modal` (`size="wide"`), `DocSteps` (frise de statut d'un document).
- Les écrans de saisie de documents (vente, achat, réappro, inventaire, transfert) partagent `pages/stock/ProductCatalog.tsx` (recherche, catégories en boutons, tuiles) et `pages/stock/stockInput.ts` (`useStockMap(storageId)` : stock + CMUP d'un dépôt).
- Menu : `components/nav.ts` (entrées et privilèges requis) + `SidebarNav.tsx`. Session/privilèges : `auth/session.ts` (`can(privileges, "…")`, `usePrivileges()`).
- Tests : Vitest + Testing Library + **MSW avec `onUnhandledRequest: "error"`** — toute requête non simulée fait échouer le test. Handlers par défaut dans `src/test/server.ts` (auth, `/product-types`) ; chaque test ajoute les siens via `server.use(...)`.

## Pièges connus

- **Prettier** : plusieurs fichiers existants (dont des tests) ne sont pas formatés. Ne lancer `prettier --write` que sur un fichier propre à `HEAD` (`git show HEAD:web/<f> | npx prettier --check --stdin-filepath <f>`) ou entièrement réécrit, sinon le diff se remplit de reformatage.
- **Fins de ligne** : certains fichiers sont en CRLF. Un script d'édition doit préserver la fin de ligne d'origine ; écrire en mode texte Python sous Windows convertit en CRLF. Les `*.sh` doivent rester en LF (le `Dockerfile` serveur les nettoie par sécurité).
- **Libellés et `getByLabelText`** : un `<label>` qui englobe une aide (`field-help`) inclut ce texte dans son nom accessible — utiliser une regex ancrée (`/^Mot de passe provisoire/`).

## Stack cible

| Couche | Technologie |
|---|---|
| Backend / API | Django + Django REST Framework (auth, API, **règles métier transactionnelles**) |
| Base serveur | PostgreSQL |
| App mobile (point de vente) | Kotlin + Jetpack Compose + **Room (SQLite locale)**, hors ligne |
| Backoffice web | React + TypeScript |
| Modélisation schéma | DbSchema (`MCD.dbs`) |

L'authentification, les comptes et mots de passe sont gérés **entièrement par Django DRF** ; la table `user` du MCD n'est qu'un point d'ancrage (`userID` + colonnes de sync). Les droits sont des **privilèges** (une action métier chacun, catalogue `server/accounts/privileges.py`) regroupés en **rôles propres à chaque société** que le propriétaire définit (`Role` / `RolePrivilege` / `UserRole`, point B tranché le 10/12). Rôles de départ : `OWNER`/`PRO` (système, tous les droits), `MANAGER`/`GER`, `CASHIER`/`CAI`, `SELLER`/`VEN`, `STORAGE_AGENT`/`DEP`, `PURCHASING_AGENT`/`APP`. **Tout contrôle d'accès vérifie un privilège, jamais un code de rôle.** Utilisateurs créés par l'administrateur (email = identifiant) : soit invitation par email (activation), soit mot de passe provisoire ; tout mot de passe posé par un administrateur impose un changement à la connexion suivante (`Account.must_change_password`). La fiche (prénom, nom, téléphone, fonction, note) est côté Django (`auth.User` + `accounts.Account`), pas dans le MCD.

## Invariants d'architecture (à ne jamais contourner)

Ces principes traversent tout le modèle ; les enfreindre casse la synchro, la comptabilité ou la caisse.

1. **Deux implémentations des mêmes règles.** Les contrôles critiques existent en Python (serveur) **et** en Kotlin (mobile) ; le serveur tranche en dernier, dans une transaction. Toute règle de §12 doit être testée des deux côtés avec des résultats identiques. Le mobile anticipe, le serveur valide.

2. **`uuid` = identité réelle, jamais le PK entier.** Chaque enregistrement synchronisé porte un `uuid` (varchar 36) généré côté client. Les PK `integer autoincrement` sont **locaux à chaque base** (mobile ≠ serveur). Le serveur est la vérité absolue sur les PK ; le mobile crée des **PK provisoires négatifs** remplacés par les PK serveur à la synchro (FK en `ON UPDATE CASCADE`). Toute FK inter-appareils passe par l'`uuid`. Voir §11 « Protocole de synchro ».

3. **Patron ledger — montants/quantités toujours positifs, le `type` donne le sens.** `StockMovement`, `CashOperation`, `CoffreOperation`, `GlEntryLine` sont en **ajout seul** : jamais modifiés ni supprimés. Une correction = un mouvement inverse. Pas de `PUT`/`PATCH`/`DELETE` dessus (RG-X3).

4. **`StockMovement` est la seule porte d'écriture sur `Stock`.** Aucune vente/achat/transfert n'écrit directement dans `Stock`. `Stock.quantity = Σ(IN + ADJUST_IN) − Σ(OUT + ADJUST_OUT)` par dépôt, recalculable. Un transfert = **2 mouvements** (OUT source + IN destination). `Stock` n'est jamais synchronisé : le serveur le recalcule depuis les mouvements. Stock négatif **interdit** à la saisie (contrôle dans la transaction).

5. **Argent = entiers 64 bits (`bigint`, Ariary sans décimale).** Jamais de `float`/`double` pour de l'argent. Restent en `double` : quantités (kg, m, l), coûts unitaires CMUP, prix d'achat unitaires, `Product.minStock`, `interestRate`. **Arrondi : à l'Ariary, moitié vers le haut, ligne par ligne** (jamais sur le total). Mobile et serveur appliquent exactement la même fonction d'arrondi (§12.11, RG-M1…M10). Tous les contrôles de somme (écart de caisse, Σdébit=Σcrédit, solde coffre) sont des **égalités exactes sur entiers**.

6. **Valorisation au CMUP** (coût moyen unitaire pondéré), par dépôt et produit. `Stock.avgCost` recalculé à chaque entrée ; `StockMovement.unitCost` = prix d'achat à l'entrée / CMUP du moment à la sortie ; `SaleLine.unitCost` = CMUP **figé** à la vente (marge = `unitPrice − unitCost`). Hors ligne, le mobile affiche un coût provisoire ; **le coût définitif est calculé par le serveur à la synchro** (il dépend de l'ordre des entrées).

7. **Rien de validé n'est supprimé.** Documents : annulation par statut `cancelled` + mouvements/écritures inverses. Référentiels : suppression logique `isDeleted`. Les transitions de statut passent par des actions dédiées (`POST /{ressource}/{id}/{action}` : `pay`, `deliver`, `receive`, `validate`, `close`…), jamais par un `PATCH` de statut.

8. **Numérotation sans trou par appareil.** `reference` (ex. `V-000124`) vient de `DocumentSequence` (table **locale, non synchronisée**), attribuée **à la validation**, jamais réutilisée. Fonctionne parce qu'il y a **un seul appareil mobile par point de vente** (RG-X8). `uuid` reste l'identité ; `Sale` a `UNIQUE(storeId, reference)`.

9. **Écritures comptables générées automatiquement** depuis les documents validés, via `GlAccountTransactionType`/`...Parameters`. Partie double `Σdebit = Σcredit`. Aucune écriture dans une `AccountingPeriod` `CLOSED` (correction = extourne). **Pas de TVA** nulle part dans le modèle (décision assumée).

## Familles de synchronisation (colonnes par table)

Choisir les colonnes de sync d'une table selon sa famille (§1 des notes) :

- **Sync complète** (référentiels modifiables) : `uuid` UNIQUE + `updatedAt` + `syncedAt` + `isDeleted`.
- **Sync légère** (ledgers, lignes, paiements — **ajout seul**, jamais modifiés) : `uuid` UNIQUE + `syncedAt`.
- **Sync documents** (documents à statut : `Sale`, `Purchase`, `SaleReturn`, `PurchaseReturn`, `StockCount`, `ReplenishmentRequest`, `Transfer`, `Expense`, `CashSession`, + `Notification`) : `uuid` + `updatedAt` + `syncedAt`. `updatedAt` est **posé par le serveur** et sert de curseur de pull ; le **document entier** (en-tête + lignes) est l'unité de synchro — modifier une ligne met à jour l'`updatedAt` de l'en-tête.
- **Aucune sync** (local à l'appareil) : `AuditLog`, `BusinessEventLog`, `DocumentSequence`, `SyncCursor` ; `SyncLog` a un `uuid` non unique.

Pull incrémental via `SyncCursor` : `WHERE PK > lastServerId` (ajout seul) ou `WHERE updatedAt > lastUpdatedAt` (modifiables). Insertion **idempotente par `uuid`** (rejouer un push ne crée pas de doublon). Conflits (serveur plus récent) résolus selon `CompanySetting.SYNC_CONFLICT_POLICY` : `ASK` (défaut) / `DEVICE_WINS` / `SERVER_WINS`. Les ledgers n'ont jamais de conflit.

## Modules et conventions du modèle

- Modules (groupes du layout) : Product, Place (`Storage` dépôts hiérarchiques / `Store` points de vente), Storage_balance (stock, inventaires, réappro), Purchases, sales, Cashdesk (caisse, coffre, capital, clients, dépenses), GL (comptabilité), LOG, Security, + `Company`/`user`.
- **PK** toujours `<table>Id` (exceptions `Storage.storageID`, `user.userID`).
- **Paramètres métier** (seuils de remise, justificatif, politique de conflit…) en clé/valeur dans `CompanySetting` — ajouter un paramètre ne demande aucune migration. Un PIN gérant n'y est **jamais** stocké (reste côté Django).
- Lien polymorphe document→mouvement : `sourceType` + `sourceId` (sans FK) sur les ledgers.
- Défauts connus du MCD, encore ouverts (§10) : faute de frappe `ProductParameters.retailPrice_max_prince`, placeholder `Company.signature`, quelques PK sans `autoincrement`. À régler à la génération des modèles Django/Room.

## API backend (proposée, §13 des notes)

Préfixe `/api/v1`, JWT (sauf `/auth/token` et `/health`). **Deux canaux d'écriture** : le mobile écrit uniquement via `/sync/push` (documents arrivant déjà dans leur état final, le serveur rejoue les contrôles) ; le backoffice utilise les routes REST. Toute route appelle un **service** Django partagé, pour que la même règle s'applique quel que soit le canal. Routes acceptent `id` ou `uuid:{uuid}`. Erreurs : `{"code","rule","message","details"}` avec le code de règle (`RG-*`). Création idempotente par `uuid` fourni.
