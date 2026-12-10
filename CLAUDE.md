# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

> Documentation et décisions sont en **français** (cible : petits marchands de Madagascar). Garder cette langue pour les notes de conception et les commentaires métier.

## État du projet

**Backend fonctionnellement complet** (Django/DRF, ~228 tests verts, API REST + JWT + OpenAPI sur `/api/v1`) et **frontend web amorcé** (socle React/TS, Sprint 0). La conception reste la **source de vérité** : toute implémentation découle des décisions déjà prises (lire la conception avant de coder), pas de choix nouveaux. Suivi : `SPRINTS.md` (serveur) et `sprints_front.md` (web).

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

Dépôt git initialisé (`main`), un commit par sprint.

## Stack cible

| Couche | Technologie |
|---|---|
| Backend / API | Django + Django REST Framework (auth, API, **règles métier transactionnelles**) |
| Base serveur | PostgreSQL |
| App mobile (point de vente) | Kotlin + Jetpack Compose + **Room (SQLite locale)**, hors ligne |
| Backoffice web | React + TypeScript |
| Modélisation schéma | DbSchema (`MCD.dbs`) |

L'authentification, les comptes et mots de passe sont gérés **entièrement par Django DRF** ; la table `user` du MCD n'est qu'un point d'ancrage (`userID` + colonnes de sync). Les droits sont des **privilèges** (une action métier chacun, catalogue `server/accounts/privileges.py`) regroupés en **rôles propres à chaque société** que le propriétaire définit (`Role` / `RolePrivilege` / `UserRole`, point B tranché le 10/12). Rôles de départ : `OWNER`/`PRO` (système, tous les droits), `MANAGER`/`GER`, `CASHIER`/`CAI`, `SELLER`/`VEN`, `STORAGE_AGENT`/`DEP`, `PURCHASING_AGENT`/`APP`. **Tout contrôle d'accès vérifie un privilège, jamais un code de rôle.** Utilisateurs invités par email (activation, puis changement imposé après réinitialisation).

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
