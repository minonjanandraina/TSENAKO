# Notes de conception — Tsenako

> Ce fichier reflète **l'état exact de `MCD.dbs`** (SQLite, schéma `Default`).
> Source de vérité = `MCD.dbs`. En cas de divergence, c'est ce fichier qu'on corrige.
> Les points à trancher / écarts constatés sont en §10 ; la stack technique en §11 ; les règles métier en §12 ; la liste des API du backend en §13.

Dernière mise à jour : 2026-11-18 (évolutions « [+] » de `draft.md` + décisions sur les 7 points ouverts : numérotation, conflits de synchro, photo, CMUP, paramètres, lien vente ↔ session de caisse, unicité produit — voir « Évolutions du 18/11 » et « Décisions du 18/11 (suite) » en §10 ; protocole de synchro ; montants en entiers ; points restants §12.12 ; API du backend §13 ; 49 tables)

---

## 1. Conventions

- **Types** : `integer`, `bigint` (montants en Ariary), `varchar(n)`, `text`, `double`, `date`, `datetime`, `boolean`, `smallint`, `char(n)`.
- **PK** : toujours `<table>Id` (sauf `Storage.storageID`, `user.userID`). `autoincrement` indiqué quand activé dans le MCD.
- **Colonnes de synchronisation** (offline / sync) — 3 familles :
  - **Sync complète** = `uuid` (NOT NULL, UNIQUE) + `updatedAt` + `syncedAt` + `isDeleted` (défaut `0`, suppression logique).
  - **Sync légère** = `uuid` (NOT NULL, UNIQUE) + `syncedAt` (tables en **ajout seul** : ledgers, lignes de transaction, paiements ; jamais modifiées).
  - **Sync documents** = `uuid` + `updatedAt` + `syncedAt` : documents à statut **modifiables** (`Sale`, `Purchase`, `SaleReturn`, `PurchaseReturn`, `StockCount`, `ReplenishmentRequest`, `Transfer`, `Expense`, `CashSession`) et `Notification`. `updatedAt` est **posé par le serveur** et sert de curseur de pull. Les lignes (`SaleLine`, `PurchaseLine`…) suivent leur en-tête : le **document** (en-tête + lignes) est l'unité de synchro, et toute modification d'une ligne met à jour `updatedAt` de l'en-tête. Dans les sections ci-dessous, ces tables n'affichent que `syncedAt` ; `updatedAt` s'y ajoute.
  - **Aucune** : `AuditLog`, `BusinessEventLog`, `DocumentSequence` et `SyncCursor` (tables locales à l'appareil, jamais synchronisées). `SyncLog` a un `uuid` non unique (id du run de sync).
- **Montants** : tous les montants d'argent (Ariary, sans décimales) sont des **entiers 64 bits (`bigint`)** ; aucun `float` / `double` pour l'argent. Restent en `double` : les **quantités** (kg, m, l…), les **coûts unitaires** (`Stock.avgCost`, `StockMovement.unitCost`, `SaleLine.unitCost`), les **prix d'achat unitaires** (`ProductParameters.initPrice`, `PurchaseLine.unitPrice`, `PurchaseReturnLine.unitPrice`, qui peuvent être fractionnaires, ex. 10 000 Ar pour 12 pièces), `Product.minStock` et `CapitalInjection.interestRate`. Règles de calcul et d'arrondi : §12.11.
- **Traçabilité** : `insertBy` → FK `user.userID`, `insertDate` (selon les tables).
- Les **ledgers** (`StockMovement`, `CashOperation`, `CoffreOperation`) : `quantity` / `amount` toujours positif, le `type` donne le sens.

### Modules (groupes du layout)
| Groupe | Tables |
|---|---|
| Product | Product, ProductType, ProductParameters |
| Place | Storage, Store |
| Storage_balance | Stock, StockMovement, StockCount, StockCountLine, ReplenishmentRequest, ReplenishmentRequestLine, Transfer, TransferLine |
| Purchases | Supplier, Purchase, PurchaseLine, SupplierPayment, PurchaseReturn, PurchaseReturnLine |
| sales | Sale, SaleLine, SaleReturn, SaleReturnLine |
| Cashdesk | Coffre, CashRegister, CashSession, CashOperation, CoffreOperation, CapitalInjection, LoanInstallment, ExpenseCategory, Expense, CreditRepayment, Customer |
| GL | GlAccount, GlEntry, GlEntryLine, GlAccountTransactionType, GlAccountTransactionTypeParameters, AccountingPeriod |
| LOG | AuditLog, BusinessEventLog, SyncLog, Notification, DocumentSequence, SyncCursor |
| Security | Role, UserRole, UserStore, UserStorage, CompanySetting |
| (hors groupe) | Company, user |

---

## 2. Socle : `user` et `Company`

### `user`
```
userID      integer   PK, autoincrement, NOT NULL
uuid        varchar(36) NOT NULL  UNIQUE
updatedAt   datetime
syncedAt    datetime
isDeleted   integer   DEFAULT 0
```
→ Table volontairement quasi vide (pas de nom/login/mot de passe : gérés par Django DRF). Les **rôles** sont portés par `Role` / `UserRole` (ci-dessous).

### `Role`, `RolePrivilege` et `UserRole` (groupe Security)
```
Role           roleId integer PK autoincrement | companyId integer NOT NULL → FK Company
               code varchar(30) NOT NULL | name varchar(100) NOT NULL | description text
               isActive boolean DEFAULT 1 | isSystem boolean DEFAULT 0          + sync complète
               UNIQUE(companyId, code)
RolePrivilege  rolePrivilegeId integer PK autoincrement | roleId integer NOT NULL → FK Role
               privilegeCode varchar(50) NOT NULL | insertBy → FK user | insertDate date + sync complète
               UNIQUE(roleId, privilegeCode)
UserRole       userRoleId integer PK autoincrement | userId integer NOT NULL → FK user | roleId integer NOT NULL → FK Role
               insertBy → FK user | insertDate date                             + sync complète
               UNIQUE(userId, roleId)  (un utilisateur peut cumuler plusieurs rôles)
```
**Rôle = ensemble de privilèges, défini par le propriétaire** (point B §12.12, tranché le 10/12).
Un **privilège** est une action métier (`sale.pay`, `stock_count.validate`, `user.manage`…) ; le
catalogue est figé dans le code (`server/accounts/privileges.py`, miroir web
`web/src/auth/privileges.ts`) car un privilège n'a de sens que si le code le vérifie. Les droits
d'un utilisateur = union des privilèges de ses rôles actifs.

Chaque société reçoit à sa création six **rôles de départ** reprenant l'ancienne matrice :
`OWNER` (propriétaire, `isSystem` : tous les privilèges, ni modifiable ni supprimable), `MANAGER`,
`CASHIER`, `SELLER`, `STORAGE_AGENT`, `PURCHASING_AGENT` — ces cinq-là sont modifiables, et le
propriétaire peut créer ses propres rôles (ex. « Caisse du soir »). Un rôle attribué ne se supprime
pas ; retirer un privilège = suppression logique (RG-X2). **[décidé 10/12]**

**Comptes (côté Django, hors MCD).** L'administrateur crée un utilisateur avec son **email**
(= identifiant) : une **invitation** part par email avec un lien d'activation à usage unique
(48 h) ; l'utilisateur choisit lui-même son mot de passe. Un mot de passe **réinitialisé** par
l'administrateur doit être changé à la connexion suivante (seules `/auth/me`, `/auth/me/password`
et `/auth/logout` répondent d'ici là). **[décidé 10/12]**

### `UserStore` et `UserStorage` — affectation d'un utilisateur à ses lieux (groupe Security, RG-X6)
```
UserStore    userStoreId integer PK autoincrement | userId integer NOT NULL → FK user
             storeId integer NOT NULL → FK Store | insertBy → FK user | insertDate date   + sync complète
             UNIQUE(userId, storeId)
UserStorage  userStorageId integer PK autoincrement | userId integer NOT NULL → FK user
             storageID integer NOT NULL → FK Storage | insertBy → FK user | insertDate date + sync complète
             UNIQUE(userId, storageID)
```
Deux tables de liaison (vraies FK) plutôt qu'une table polymorphe : points de vente et dépôts sont des
tables distinctes, et l'intégrité reste garantie par la base. Retirer une affectation = suppression
logique (`isDeleted`, RG-X2). Un utilisateur peut avoir plusieurs lieux. **[décidé 08/12]**

### `CompanySetting` — paramètres par société (clé / valeur)
```
companySettingId integer PK autoincrement | companyId integer NOT NULL → FK Company
settingKey       varchar(50) NOT NULL      -- nom du paramètre
settingValue     varchar(255)              -- valeur en texte, convertie par l'application
updatedBy        integer → FK user
UNIQUE(companyId, settingKey)              + sync complète
```
Ajouter un paramètre ne demande aucune migration du schéma. Le code PIN d'un gérant (validation d'une remise) n'est **jamais** stocké ici : il reste dans l'authentification Django.

| `settingKey` | Défaut | Rôle |
|---|---|---|
| `DISCOUNT_MAX_PERCENT` | `10` | Remise (en %) au-delà de laquelle un gérant / propriétaire doit valider |
| `EXPENSE_PROOF_MIN_AMOUNT` | `50000` | Montant (Ar) au-delà duquel le justificatif photo d'une dépense est obligatoire |
| `REQUIRE_PRODUCT_PHOTO` | `0` | `1` = la photo est obligatoire à la création d'un produit (à l'écran) |
| `CREDIT_LATE_DAYS` | `30` | Nombre de jours après lesquels un crédit client est en retard |
| `CASH_DIFFERENCE_TOLERANCE` | `0` | Écart de caisse (Ar) toléré avant notification |
| `SYNC_CONFLICT_POLICY` | `ASK` | Comportement en cas de conflit de synchro : `ASK`, `DEVICE_WINS` ou `SERVER_WINS` (voir §11) |

`ExpenseCategory.approvalThreshold` reste distinct : c'est un seuil de **validation** par catégorie, alors que `EXPENSE_PROOF_MIN_AMOUNT` est un seuil de **justificatif** global.

### `Company`
```
companyId     integer      PK, NOT NULL (pas d'autoincrement)
name          varchar(100) NOT NULL
code          varchar(50)  NOT NULL
description   text
userID        integer      NOT NULL → FK user (Fk_Company)
NIF           varchar(200) NOT NULL
STAT          varchar(255) NOT NULL
address       varchar(100) NOT NULL
creationDate  date         NOT NULL
signature     text         DEFAULT 'ehtzrhtkljaerht'   (placeholder)
+ sync complète
```
Pas d'index UNIQUE sur `code`.

---

## 3. Produits

### `Product`
```
productId     integer      PK, NOT NULL
productTypeId integer      NOT NULL → FK ProductType (fk_product_producttype)
companyId     integer      NOT NULL → FK Company (fk_product_company)   -- société propriétaire
name          varchar(100) NOT NULL
code          varchar(10)  NOT NULL
unit          varchar(20)  NOT NULL DEFAULT 'PIECE'   -- 'PIECE' | 'KG' | 'M' | 'L' ...
insertDate    date         NOT NULL
insertBy      integer      NOT NULL → FK user (fk_product_user)
barcode       varchar(50)                          -- code-barres / QR (scan en caisse)
photo         varchar(255)                         -- chemin / URL de la photo
minStock      double                               -- seuil d'alerte stock bas (Notification LOW_STOCK) ; NULL = pas d'alerte
+ sync complète
```
Index : `pk_Product`, `unq_Product_uuid`, **`UNIQUE(companyId, code)`**, **`UNIQUE(companyId, barcode)`** (plusieurs `barcode` NULL autorisés). Pas de prix, pas de `isActive` (seulement `isDeleted`). Un produit n'est jamais supprimé, donc un code n'est jamais réutilisé.
Code généré hors ligne : préfixe d'appareil pour éviter les collisions (ex. `P-C1-0012`, 9 caractères pour 10 autorisés), ou code laissé libre ; en cas de collision à la synchro, le serveur refuse le second et le signale.

### `ProductType` (hiérarchique)
```
productTypeId integer      PK, NOT NULL
companyId     integer      NOT NULL → FK Company (fk_producttype_company)
name          varchar(100)
code          varchar(10)
insertDate    date
insertBy      integer      → FK user (Fk_ProductType)
parentID      integer      (type parent)
+ sync complète
```
FK auto-référente `fk_producttype_producttype` : `parentID` → `productTypeId` (sens corrigé le 18/11).
**Catégories propres à chaque société** (`companyId`, ajouté le 29/12/2026 avec l'inscription multi-sociétés, RG-X14) : une catégorie, son parent et les produits qui la portent appartiennent à la même société. Reprise des catégories existantes (migration `catalog.0002`) : attribuées à la société de leurs produits, dupliquées si plusieurs sociétés les utilisaient.

### `ProductParameters` (prix, avec période de validité)
```
productParametersId    integer  PK, NOT NULL (pas d'autoincrement)
initPrice              double
retailSalesAmount      bigint              -- prix de vente détail
retailPrice_max_prince bigint   NOT NULL   -- prix détail max (nom tel quel dans le MCD, faute "prince")
wholesalePrice         bigint              -- prix de gros
insertBy               integer  → FK user
insertDate             date
dateValidFrom          date
dateValidTo            date
isActive               boolean
productID              integer  → FK Product (fk_productparameters_product)
+ sync complète
```
→ Le prix courant d'un produit vit dans `ProductParameters` (par période), pas dans `Product`.

---

## 4. Lieux : `Storage` (dépôts) et `Store` (points de vente)

### `Storage`
```
storageID       integer      PK, NOT NULL (pas d'autoincrement)
name            varchar(100) NOT NULL
code            varchar(10)  NOT NULL
address         varchar(100) NOT NULL
level           smallint     NOT NULL
companyId       integer      NOT NULL → FK Company (Fk_Storage)
insertDate      date
insertBy        integer      → FK user (fk_storage_user)
storageParentId integer      → FK Storage.storageID (fk_storage_storage, auto-référence)
+ sync complète
```
Index : `pk_Storage`, `unq_Storage_code` (**UNIQUE(companyId, code)**), `unq_Storage_uuid`. Pas d'unicité sur `storageParentId`.

**Modèle de distribution hiérarchique**
- `level` = étage dans la chaîne : level 1 = dépôt le plus proche du terrain (alimente les `Store`) ; plus le niveau monte, plus la zone desservie est large.
- `storageParentId` = dépôt qui alimente celui-ci ; `NULL` = sommet de la pyramide. Un parent peut avoir **plusieurs** enfants.
- `level` (filtrage direct) et `storageParentId` (chaîne exacte) sont complémentaires.
- Règle métier (applicative, non portée par le MCD) : `parent.level > enfant.level`.

### `Store`
```
storeId          integer      PK, NOT NULL (pas d'autoincrement)
name             varchar(100) NOT NULL
code             varchar(10)  NOT NULL
address          varchar(100) NOT NULL
defaultStorageId integer      NOT NULL → FK Storage (Fk_Store_storage)
companyId        integer      → FK Company (Fk_Store_company)   (nullable)
insertBy         integer      → FK user (fk_store_user)
insertDate       date
+ sync complète
```
`defaultStorageId` pointe naturellement vers un `Storage` de level 1.

---

## 5. Stock

### Principe : `StockMovement` = seule porte d'écriture sur `Stock`
Patron « ledger » : aucune autre table (vente, achat, transfert) n'écrit directement dans `Stock`. Les quantités sont en `double` (unités décimales : KG, M, L).
```
Sale → SaleLine → StockMovement (OUT) → Stock
Achat → StockMovement (IN) → Stock          (voir §6bis)
Transfert → 2 × StockMovement (OUT + IN) → Stock
```

### `Stock` (état actuel)
```
stockId    integer  PK, NOT NULL (pas d'autoincrement)
storageID  integer  NOT NULL → FK Storage (fk_stock_storage)
productId  integer  NOT NULL → FK Product (fk_stock_product)
quantity   double   DEFAULT 0
avgCost    double                                        -- CMUP courant (coût moyen unitaire pondéré) de ce produit dans ce dépôt
uuid       varchar(36) NOT NULL UNIQUE
syncedAt   datetime
```
- Index : `Pk_Stock_stockId`, `unq_Stock_uuid`, **`UNIQUE(storageID, productId)`** : une seule ligne de stock par dépôt et par produit ; permet l'upsert `INSERT … ON CONFLICT(storageID, productId) DO UPDATE SET quantity = quantity + :qty`.
- Règle applicative retenue : **pas de pré-création à 0**. La ligne `Stock(D,P)` naît au premier mouvement ; « pas de ligne » = quantité 0.

### `StockMovement` (historique)
```
stockMovementId      integer     PK, NOT NULL (pas d'autoincrement)
productId            integer     → FK Product
storageID            integer     → FK Storage  (dépôt concerné par CETTE ligne)
type                 varchar(20) NOT NULL   -- 'IN' | 'OUT' | 'TRANSFER' | 'ADJUST_IN' | 'ADJUST_OUT'
quantity             double      NOT NULL
unitCost             double      -- coût unitaire du mouvement : prix d'achat (IN), CMUP du moment (OUT / TRANSFER)
sourceStorageId      integer     → FK Storage (fk_stockmovement_storage_source)
destinationStorageId integer     → FK Storage (fk_stockmovement_storage_destination)
sourceType           varchar(20) -- 'SALE' | 'PURCHASE' | 'TRANSFER' | 'MANUAL' (perte / correction manuelle)
sourceId             integer     -- id de la Sale / Purchase / ... à l'origine du mouvement
movementDate         date
insertBy             integer     → FK user (fk_stockmovement_user)
reference            varchar(15)
note                 text(600)
uuid                 varchar(36) NOT NULL UNIQUE
syncedAt             datetime
```
- `sourceType` + `sourceId` : lien vers la vente / l'achat d'origine (pour une vente : `sourceType='SALE'`, `sourceId=Sale.saleId`). Référence polymorphe, donc sans FK.
- Remplissage selon le type :

| type | storageID | sourceStorageId | destinationStorageId |
|---|---|---|---|
| IN (achat) | dépôt qui reçoit | NULL | NULL |
| OUT (vente) | dépôt qui sort | NULL | NULL |
| TRANSFER | dépôt de la ligne | source | destination |
| ADJUST_IN (surplus) | dépôt ajusté | NULL | NULL |
| ADJUST_OUT (manque, perte) | dépôt ajusté | NULL | NULL |

- Transfert = **2 lignes** (OUT sur la source, IN sur la destination) ; `Stock.quantity` = Σ(IN + ADJUST_IN) − Σ(OUT + ADJUST_OUT) par dépôt.
- `sourceType` étendu : `'SALE_RETURN'` (retour client, IN), `'PURCHASE_RETURN'` (retour fournisseur, OUT), `'COUNT'` (ajustement d'inventaire), `'REPLENISHMENT'` (transfert d'une demande de réappro), `'OPENING'` (stock initial, saisi avec son coût d'achat).

### Valorisation du stock : CMUP
- **Entrée (`IN`)** : `unitCost` = prix d'achat (ou coût saisi pour `OPENING`). Le CMUP du dépôt est recalculé : `avgCost = (quantité × avgCost + quantitéEntrée × unitCost) / (quantité + quantitéEntrée)`. Sur un stock nul ou négatif, le coût d'entrée devient directement le CMUP.
- **Sortie (`OUT`, `TRANSFER`)** : `unitCost` = `avgCost` du dépôt source au moment du mouvement ; le CMUP ne change pas à la sortie. Un transfert entre dépôts n'a pas d'impact sur le résultat (il passe au CMUP du dépôt source, qui devient le coût d'entrée du dépôt destination).
- **Vente** : le CMUP est **figé** dans `SaleLine.unitCost` (marge = `unitPrice − unitCost`). Un retour client reprend ce coût figé.
- **Retour fournisseur** : sortie au CMUP du moment.
- **Hors ligne** : le CMUP dépend de l'ordre des entrées ; le coût **définitif** est calculé par le serveur à la synchro, le mobile affiche un coût provisoire.

### `StockCount` / `StockCountLine` — inventaire physique
```
StockCount      stockCountId PK autoincrement | storageID NOT NULL → FK Storage | reference varchar(30)
                status varchar(10) NOT NULL DEFAULT 'DRAFT'   -- 'DRAFT' | 'VALIDATED' | 'CANCELLED'
                countDate date NOT NULL | note text | insertBy → FK user | validatedBy → FK user | validatedAt datetime
                uuid UNIQUE NOT NULL | syncedAt
StockCountLine  stockCountLineId PK autoincrement | stockCountId NOT NULL → FK StockCount | productId NOT NULL → FK Product
                theoreticalQty double (Stock.quantity au moment du comptage) | countedQty double | difference double (counted − theoretical)
                uuid UNIQUE NOT NULL | syncedAt
```
À la validation : un `StockMovement` `type='ADJUST_IN'` (écart positif) ou `'ADJUST_OUT'` (écart négatif), `sourceType='COUNT'`, `sourceId=stockCountId`, `quantity` = valeur absolue de l'écart, par ligne en écart, dans la même transaction que la mise à jour de `Stock`.

### `ReplenishmentRequest` / `ReplenishmentRequestLine` — réappro inter-dépôts
```
ReplenishmentRequest  replenishmentRequestId PK autoincrement
                      requesterStorageId NOT NULL → FK Storage   -- dépôt qui demande
                      supplierStorageId  NOT NULL → FK Storage   -- dépôt qui fournit (en général storageParentId)
                      reference varchar(30) | status varchar(12) NOT NULL DEFAULT 'DRAFT'
                        -- 'DRAFT' | 'REQUESTED' | 'APPROVED' | 'REJECTED' | 'FULFILLED' | 'CANCELLED'
                      requestDate date NOT NULL | note text | insertBy → FK user | approvedBy → FK user | approvedAt datetime
                      uuid UNIQUE NOT NULL | syncedAt
ReplenishmentRequestLine  replenishmentRequestLineId PK autoincrement | replenishmentRequestId NOT NULL → FK | productId NOT NULL → FK Product
                      quantityRequested double NOT NULL | quantityApproved double (NULL tant que non traité)
                      uuid UNIQUE NOT NULL | syncedAt
```
Satisfaite par un **transfert** (`Transfer` ci-dessous, `replenishmentRequestId` renseigné) créé en `PREPARATION` avec les quantités approuvées ; la demande passe `FULFILLED`. Si ce transfert est annulé avant envoi, la demande redevient `APPROVED` (RG-S8, RG-S10). *(Avant le 10/12 : transfert immédiat `sourceType='REPLENISHMENT'`.)*

### `Transfer` / `TransferLine` — transfert entre dépôts (document, décidé le 10/12)
```
Transfer      transferId PK autoincrement
              sourceStorageId      NOT NULL → FK Storage   -- dépôt qui expédie
              destinationStorageId NOT NULL → FK Storage   -- dépôt qui reçoit
              replenishmentRequestId → FK ReplenishmentRequest (NULL = transfert saisi directement)
              reference varchar(30)  -- 'TR-000001', attribuée à l'envoi (DocumentSequence)
              status varchar(12) NOT NULL DEFAULT 'PREPARATION'
                -- 'PREPARATION' | 'SENT' | 'RECEIVED' | 'CANCELLED'
              transferDate date NOT NULL | note text
              insertBy | sentBy | receivedBy → FK user | sentAt | receivedAt datetime
              uuid UNIQUE NOT NULL | updatedAt | syncedAt          -- sync documents
TransferLine  transferLineId PK autoincrement | transferId NOT NULL → FK | productId NOT NULL → FK Product
              quantitySent double NOT NULL       -- préparée puis expédiée (modifiable en PREPARATION)
              quantityReceived double            -- NULL tant que non reçu ; 0 ≤ reçu ≤ envoyé
              unitCost double                    -- CMUP source figé à l'envoi = coût d'entrée à destination
              uuid UNIQUE NOT NULL | syncedAt    -- UNIQUE(transferId, productId)
```
Mouvements (RG-S10) : à l'**envoi**, un `StockMovement` `TRANSFER` par ligne au dépôt source (sortie au CMUP, figé sur la ligne) ; à la **réception**, un `TRANSFER` d'entrée au dépôt destination pour la quantité envoyée, au coût figé, puis, si `reçu < envoyé`, un `ADJUST_OUT` « perte en transit » motivé au dépôt destination. `sourceType='TRANSFER'`, `sourceId=transferId`, `reference` = celle du transfert. Entre envoi et réception la marchandise est **en transit** (dans aucun dépôt).

---

## 6. Ventes

### `Sale`
```
saleId       integer     PK, NOT NULL, autoincrement
storeId      integer     → FK Store (fk_sale_store)
saleDate     date
totalAmount  bigint
reference    varchar(15)   -- numéro sans trou, ex. 'V-000124' (voir §11) ; UNIQUE(storeId, reference)
insertBy     integer     → FK user (fk_sale_user_init)   -- vendeur
approvedBy   integer     → FK user (fk_sale_approved)     -- caisse
finalisedBy  integer     → FK user (fk_sale_finalised)    -- agent dépôt
note         text(600)
status       char(15)    -- init : vente initiée | paid : paiement effectué | booked : livré | cancelled : annulée
type         char(20)    -- wholesale : gros | retail : détail
customerId   integer     → FK Customer (fk_sale_customer)
                         -- NULL si comptant anonyme ; obligatoire si crédit/gros
paymentType  varchar(12) -- 'CASH' | 'CREDIT' | 'MIXED'
paidAmount   bigint DEFAULT 0     -- montant réglé immédiatement ; part à crédit = totalAmount − paidAmount
discountAmount bigint DEFAULT 0   -- remise globale (en plus des remises de ligne)
cancelledBy  integer     → FK user (fk_sale_cancelled)
cancelledAt  datetime
cancelReason text
cashSessionId integer    → FK CashSession (fk_sale_cashsession)   -- session qui encaisse la vente, renseignée au passage en paid
uuid         varchar(36) NOT NULL UNIQUE
updatedAt    datetime             -- posé par le serveur (curseur de pull)
syncedAt     datetime
```
`cashSessionId` rattache toute vente (y compris à crédit, sans entrée de caisse) à une session : rapport de session complet, et annulation possible « tant que la session est ouverte ». La `CashOperation` reste le ledger de l'argent.

### `SaleLine`
```
saleLineId  integer  PK, NOT NULL (pas d'autoincrement)
saleId      integer  → FK Sale
productId   integer  → FK Product
quantity    double
unitPrice   bigint
lineAmount  bigint   -- commentaire MCD : retailSalesAmount (ProductParameters) pour détail,
                     --                  wholesalePrice pour gros
discountAmount bigint DEFAULT 0   -- remise sur la ligne (montant)
unitCost    double               -- CMUP figé au moment de la vente (calcul de la marge)
uuid        varchar(36) NOT NULL UNIQUE
syncedAt    datetime
```
`unitPrice` doit être copié depuis `ProductParameters` au moment de la vente (prix figé).

**Annulation** : passage de `status` à `cancelled` (+ `cancelledBy/At/Reason`). Si la vente avait été livrée (`booked`), le stock est remis par des `StockMovement` IN (`sourceType='SALE_RETURN'`) ; si elle était payée, la caisse est remboursée (`CashOperation` OUT, `SALE_REFUND`). Contrôle applicatif.

### `SaleReturn` / `SaleReturnLine` — retour client / avoir
```
SaleReturn      saleReturnId PK autoincrement | saleId NOT NULL → FK Sale | storageID NOT NULL → FK Storage (dépôt qui reprend)
                reference varchar(30) | status varchar(10) NOT NULL DEFAULT 'DRAFT'   -- 'DRAFT' | 'VALIDATED' | 'CANCELLED'
                returnDate date NOT NULL | reason text | totalAmount bigint
                refundMode varchar(15)       -- 'CASH' | 'MOBILE_MONEY' | 'CREDIT_NOTE' (avoir)
                cashSessionId → FK CashSession (NULL si avoir) | insertBy → FK user | approvedBy → FK user
                uuid UNIQUE NOT NULL | syncedAt
SaleReturnLine  saleReturnLineId PK autoincrement | saleReturnId NOT NULL → FK SaleReturn | saleLineId → FK SaleLine
                productId NOT NULL → FK Product | quantity double NOT NULL | unitPrice bigint | lineAmount bigint
                uuid UNIQUE NOT NULL | syncedAt
```
À la validation : `StockMovement` IN (`sourceType='SALE_RETURN'`) ; remboursement → `CashOperation` OUT (`sourceType='SALE_REFUND'`) ; `CREDIT_NOTE` → diminue l'encours du client.

---

## 6bis. Achats fournisseur (groupe Purchases)

L'**agent d'approvisionnement** achète chez un fournisseur externe, les produits sont revendus ensuite. Cycle : commande → achat → étiquetage (avant livraison) → livraison au dépôt → réception et validation → entrée en stock. **Pas de livraison partielle** : une commande = une seule réception.

### `Supplier`
```
supplierId integer PK autoincrement | name varchar(100) NOT NULL | phone varchar(20) | address varchar(100)
companyId integer NOT NULL → FK Company | isActive boolean DEFAULT 1 | insertBy → FK user | insertDate date
+ sync complète
```

### `Purchase` — en-tête
```
purchaseId    integer     PK autoincrement
supplierId    integer     NOT NULL → FK Supplier
storageID     integer     NOT NULL → FK Storage   -- dépôt destinataire
reference     varchar(30)
status        varchar(15) NOT NULL DEFAULT 'DRAFT'
              -- 'DRAFT' | 'ORDERED' | 'PURCHASED' | 'LABELED' | 'DELIVERED' | 'RECEIVED' | 'CANCELLED'
orderDate, purchasedDate, labeledDate, deliveredDate, receivedDate   date   -- une date par étape
totalAmount   bigint
insertBy      integer     → FK user (fk_purchase_user)       -- agent d'approvisionnement
receivedBy    integer     → FK user (fk_purchase_received)   -- agent qui valide la réception
note          text
uuid UNIQUE NOT NULL | syncedAt
```

### `PurchaseLine`
```
purchaseLineId   integer PK autoincrement
purchaseId       integer NOT NULL → FK Purchase
productId        integer NOT NULL → FK Product
quantityOrdered  double  NOT NULL
quantityReceived double            -- NULL tant que non reçu ; peut différer (manquants, casse)
unitPrice        double  NOT NULL  -- prix d'achat figé
lineAmount       bigint
uuid UNIQUE NOT NULL | syncedAt
```

### Règles
- Statuts : `DRAFT → ORDERED → PURCHASED → LABELED → DELIVERED → RECEIVED` (ou `CANCELLED`).
- **Le stock n'est touché qu'à `RECEIVED`** : pour chaque ligne, un `StockMovement` `type='IN'`, `quantity = quantityReceived`, `sourceType='PURCHASE'`, `sourceId=purchaseId`, sur `Purchase.storageID`.
- Paiement fournisseur : voir `SupplierPayment` ci-dessous (`CoffreOperation` `OUT`, `sourceType='SUPPLIER_PAYMENT'`, `sourceId=supplierPaymentId`). Écriture comptable : `GlEntry` `sourceType='PURCHASE'`.
- Le suivi par étape repose sur les colonnes `*Date` ; `BusinessEventLog` peut garder qui/quand par transition.

### `SupplierPayment` — paiement total, partiel ou acompte
```
supplierPaymentId integer PK autoincrement | purchaseId integer NOT NULL → FK Purchase
amount bigint NOT NULL | mode varchar(15) ('CASH'|'MOBILE_MONEY'|'BANK') | paymentDate date NOT NULL
reference varchar(30) | note text | insertBy → FK user | uuid UNIQUE NOT NULL | syncedAt
```
- **Dette fournisseur** d'un achat = `Purchase.totalAmount − Σ SupplierPayment.amount`. Un acompte = un paiement antérieur à `RECEIVED`.
- Chaque paiement génère une `CoffreOperation` OUT (`sourceId = supplierPaymentId`).

### `PurchaseReturn` / `PurchaseReturnLine` — retour fournisseur
```
PurchaseReturn      purchaseReturnId PK autoincrement | purchaseId NOT NULL → FK Purchase | storageID NOT NULL → FK Storage (dépôt dont sort la marchandise)
                    reference varchar(30) | status varchar(10) NOT NULL DEFAULT 'DRAFT' ('DRAFT'|'VALIDATED'|'CANCELLED')
                    returnDate date NOT NULL | reason text | totalAmount bigint | insertBy → FK user | uuid UNIQUE NOT NULL | syncedAt
PurchaseReturnLine  purchaseReturnLineId PK autoincrement | purchaseReturnId NOT NULL → FK | productId NOT NULL → FK Product
                    quantity double NOT NULL | unitPrice double | lineAmount bigint | uuid UNIQUE NOT NULL | syncedAt
```
À la validation : `StockMovement` OUT (`sourceType='PURCHASE_RETURN'`, `sourceId=purchaseReturnId`).

---

## 7. Module Caisse / Trésorerie (groupe Cashdesk)

### `Customer` — client (vente à crédit / gros)
```
customerId integer PK autoincrement | name varchar(100) NOT NULL | phone varchar(20)
companyId integer NOT NULL → FK Company | creditLimit bigint (plafond de crédit, NULL = aucun)
insertBy → FK user | insertDate date
+ sync complète
```
Encours client = Σ (`totalAmount` − `paidAmount`) des ventes à crédit ou mixtes − Σ `CreditRepayment` (− avoirs `CREDIT_NOTE`). Le plafond est contrôlé à la vente (applicatif). Les relances se calculent à partir de l'encours (applicatif).

### `Coffre` — trésorerie centrale de la société
```
coffreId integer PK autoincrement | name varchar(100) NOT NULL
companyId integer NOT NULL → FK Company | isActive boolean DEFAULT 1
insertBy → FK user | insertDate date
+ sync complète
```

### `CashRegister` — caisse (tiroir-caisse) d'un point de vente
```
cashRegisterId integer PK autoincrement | name varchar(100) NOT NULL
storeId integer NOT NULL → FK Store | isActive boolean DEFAULT 1
insertBy → FK user | insertDate date
+ sync complète
```

### `CashSession` — ouverture → clôture (une seule session OPEN par caisse, règle applicative)
```
cashSessionId     integer PK autoincrement
cashRegisterId    integer NOT NULL → FK CashRegister
openedBy          integer NOT NULL → FK user
openedAt          datetime NOT NULL
initialFloat      bigint     -- fond de caisse à l'ouverture (vient du coffre)
closedBy          integer    → FK user
closedAt          datetime
countedAmount     bigint     -- espèces comptées à la clôture
theoreticalAmount bigint     -- fond + encaissements − décaissements
difference        bigint     -- countedAmount − theoreticalAmount
status            varchar(10) NOT NULL   -- 'OPEN' | 'CLOSED'
uuid UNIQUE NOT NULL | syncedAt
```

### `CashOperation` — ledger caisse
```
cashOperationId integer PK autoincrement
cashSessionId   integer NOT NULL → FK CashSession
type            varchar(5)  NOT NULL   -- 'IN' | 'OUT'
amount          bigint      NOT NULL
mode            varchar(15)            -- 'CASH' | 'MOBILE_MONEY' | 'CARD'
sourceType      varchar(20)            -- 'SALE' | 'EXPENSE' | 'CREDIT_REPAYMENT' | 'SALE_REFUND' | 'FLOAT_IN' | 'CASH_DROP' | 'ADJUST'
sourceId        integer
operationDate   datetime NOT NULL
insertBy        integer → FK user
reference       varchar(30) | note text
uuid UNIQUE NOT NULL | syncedAt
```

### `CoffreOperation` — ledger coffre (solde par mode = Σ IN − Σ OUT)
```
coffreOperationId integer PK autoincrement
coffreId          integer NOT NULL → FK Coffre
type              varchar(5)  NOT NULL   -- 'IN' | 'OUT'
amount            bigint      NOT NULL
mode              varchar(15)            -- 'CASH' | 'MOBILE_MONEY' | 'BANK'
sourceType        varchar(20)            -- 'CAPITAL' | 'CASH_SESSION' | 'EXPENSE' | 'SUPPLIER_PAYMENT' | 'ADJUST' | 'MANUAL'
sourceId          integer
operationDate     datetime NOT NULL
insertBy          integer → FK user
reference         varchar(30) | note text
reconciledAt      datetime               -- rapprochement bancaire : date de pointage ; NULL = non rapproché
bankReference     varchar(50)            -- référence de la ligne du relevé bancaire
uuid UNIQUE NOT NULL | syncedAt
```
Rapprochement bancaire : les opérations `mode='BANK'` sont pointées avec le relevé (`reconciledAt` renseigné). Un transfert entre modes (espèces → banque) = 2 opérations OUT + IN `sourceType='ADJUST'`/`'MANUAL'` (applicatif).

### `CapitalInjection` — apport de capital (fonds propre ou prêt bancaire)
```
capitalInjectionId integer PK autoincrement
companyId          integer NOT NULL → FK Company
type               varchar(20) NOT NULL   -- 'OWNER_EQUITY' | 'BANK_LOAN'
amount             bigint      NOT NULL
mode               varchar(15)            -- 'CASH' | 'MOBILE_MONEY' | 'BANK'
sourceName         varchar(150)           -- bailleur / banque
reference          varchar(50)            -- n° de contrat de prêt
injectionDate      date        NOT NULL
loanPrincipal / interestRate / durationMonths / firstDueDate   -- NULL si fonds propre
insertBy → FK user | note text
+ sync complète
```
Alimente le coffre via une `CoffreOperation`.

### `LoanInstallment` — échéancier d'un prêt (une ligne par échéance)
```
loanInstallmentId  integer PK autoincrement
capitalInjectionId integer NOT NULL → FK CapitalInjection
installmentNumber  integer NOT NULL
dueDate            date    NOT NULL
principalAmount, interestAmount  bigint
totalAmount        bigint  NOT NULL   -- principal + intérêt
paidAmount         bigint  DEFAULT 0
status             varchar(12)        -- 'PENDING' | 'PAID' | 'PARTIAL' | 'LATE'
paidDate           date
insertBy → FK user
+ sync complète
```

### `ExpenseCategory`
```
expenseCategoryId integer PK autoincrement | name varchar(100) NOT NULL
glAccountId integer → FK GlAccount (compte de charge, classe 6)
monthlyBudget bigint          -- budget mensuel (NULL = pas de budget) ; comparé à Σ Expense du mois
approvalThreshold bigint      -- au-delà : l'Expense passe en PENDING (validation responsable) ; NULL = jamais
isActive boolean DEFAULT 1 | insertBy → FK user | insertDate date
+ sync complète
```

### `Expense` — dépense (génère une CashOperation / CoffreOperation OUT)
```
expenseId          integer PK autoincrement
expenseCategoryId  integer NOT NULL → FK ExpenseCategory
storeId            integer → FK Store          -- NULL = dépense niveau société
amount             bigint  NOT NULL
mode               varchar(15)                 -- 'CASH' | 'MOBILE_MONEY'
source             varchar(15)                 -- 'CASH_REGISTER' | 'COFFRE' | 'OFF' (hors caisse)
cashSessionId      integer → FK CashSession    -- NULL si pas payé depuis une caisse
expenseDate        date NOT NULL
justificationPhoto varchar(255) | description text
status             varchar(10) NOT NULL DEFAULT 'APPROVED'   -- 'PENDING' | 'APPROVED' | 'REJECTED'
approvedBy         integer → FK user (fk_expense_approved) | approvedAt datetime
insertBy → FK user
uuid UNIQUE NOT NULL | syncedAt
```

### `CreditRepayment` — remboursement d'un crédit client (→ CashOperation IN, sourceType = CREDIT_REPAYMENT)
```
creditRepaymentId integer PK autoincrement
customerId        integer NOT NULL → FK Customer
saleId            integer → FK Sale          -- NULL = remboursement global du client
amount            bigint  NOT NULL
mode              varchar(15)                -- 'CASH' | 'MOBILE_MONEY'
cashSessionId     integer → FK CashSession
repaymentDate     datetime NOT NULL
insertBy → FK user
uuid UNIQUE NOT NULL | syncedAt
```

---

## 8. Comptabilité générale (groupe GL)

### `GlAccount`
```
glAccountId   integer PK, NOT NULL (pas d'autoincrement)
name          varchar(100) NOT NULL | code varchar(15)
glAccountType varchar(250)   -- Actif | Passif | Capitaux Propres | Charges | Produits
description   text | insertDate date | insertBy → FK user
isActive      boolean
+ sync complète
```

### `GlAccountTransactionType` — comment une opération est comptabilisée
```
glAccountTransactionTypeId integer PK autoincrement
name varchar(100) | code varchar(15) | description text
insertBy → FK user | insertDate date
+ sync complète
```

### `GlAccountTransactionTypeParameters` — comptes à utiliser (plusieurs paramètres possibles par type)
```
glAccountTransactionTypeParametersId integer PK autoincrement
Name                       varchar(100)   -- ex : ProfitMargin, penalty, capital
glAccountIdDebit           integer → FK GlAccount (fk_glaccttp_debit)
glAccountIdCredit          integer → FK GlAccount (fk_glaccttp_credit)
glAccountTransactionTypeId integer → FK GlAccountTransactionType
insertBy → FK user | insertDate date | isActive boolean
+ sync complète
```

### `GlEntry` — en-tête d'écriture (journal)
```
glEntryId                  integer PK autoincrement
glAccountTransactionTypeId integer → FK GlAccountTransactionType
reference                  varchar(30)
entryDate                  date NOT NULL
postingDate                date     -- date de valeur comptable
sourceType                 varchar(20)   -- 'SALE' | 'STOCK' | 'PURCHASE' | 'MANUAL' ...
sourceId                   integer
accountingPeriodId         integer → FK AccountingPeriod   -- période de l'écriture (refusée si CLOSED)
note text | insertBy integer NOT NULL → FK user | insertDate date
uuid UNIQUE NOT NULL | syncedAt
```

### `AccountingPeriod` — clôture de période
```
accountingPeriodId integer PK autoincrement | companyId integer NOT NULL → FK Company
name varchar(50) NOT NULL | startDate date NOT NULL | endDate date NOT NULL
status varchar(10) NOT NULL DEFAULT 'OPEN'   -- 'OPEN' | 'CLOSED'
closedBy → FK user | closedAt datetime
UNIQUE(companyId, name)                       + sync complète
```
Règle applicative : on ne peut plus créer / modifier de `GlEntry` dont `accountingPeriodId` pointe une période `CLOSED` (correction = écriture d'extourne dans une période ouverte).

### `GlEntryLine` — une ligne = 1 compte + (débit OU crédit)
```
glEntryLineId integer PK autoincrement
glEntryId     integer NOT NULL → FK GlEntry
glAccountId   integer NOT NULL → FK GlAccount
debit         bigint DEFAULT 0 | credit bigint DEFAULT 0
uuid UNIQUE NOT NULL | syncedAt
```
Règle d'équilibre (applicative) : `SUM(debit) = SUM(credit)` par `glEntryId`.

---

## 9. Journaux techniques (groupe LOG)

### `AuditLog`
```
auditLogId integer PK, NOT NULL (pas d'autoincrement)
tableName varchar(100) | rowId integer | action text
oldValues text (JSON) | newValues text (JSON)
insertBy integer NOT NULL → FK user | insertDate date DEFAULT CURRENT_DATE
```

### `BusinessEventLog`
```
businessEventLogId integer PK, NOT NULL (pas d'autoincrement)
eventType   varchar(500)   -- 'SALE_COMPLETED' | 'STOCK_TRANSFER' | ...
entityId    integer        -- id de l'objet concerné
entityType  varchar(255)   -- 'Sale', 'Product', 'Storage'...
payload     text NOT NULL  -- JSON
companyId   integer → FK Company | insertBy → FK user | insertDate date
```

### `SyncLog`
```
syncLogId integer PK autoincrement
uuid varchar(500) (id du run, non unique) | deviceId text
direction text ('PUSH' | 'PULL') | tableName varchar(100)
rowsSent / rowsReceived / rowsFailed integer
status text(1) | lastSyncAt datetime | errorMessage text
startedAt datetime | finishedAt datetime
```

### `Notification`
```
notificationId integer PK autoincrement | companyId integer NOT NULL → FK Company
userId integer → FK user (NULL = visible par tous les utilisateurs de la société)
type varchar(30) NOT NULL   -- 'LOW_STOCK' | 'LOAN_DUE' | 'LOAN_LATE' | 'CASH_DIFFERENCE' | 'EXPENSE_PENDING' | 'REPLENISHMENT_REQUEST' ...
title varchar(150) | message text | entityType varchar(50) | entityId integer   -- objet concerné (référence polymorphe)
isRead boolean DEFAULT 0 | createdAt datetime NOT NULL | readAt datetime
uuid UNIQUE NOT NULL | syncedAt
```
Générées par l'application (stock < `Product.minStock`, échéance de prêt proche ou dépassée, écart de caisse, dépense en attente…).

### `DocumentSequence` — compteur de numérotation (local, non synchronisé)
```
documentSequenceId integer PK autoincrement
deviceId   varchar(50) NOT NULL    -- identifiant de l'appareil (même valeur que SyncLog.deviceId)
docType    varchar(10) NOT NULL    -- 'SALE' | 'SALE_RETURN' | 'PURCHASE' | 'STOCK_MOVEMENT' | 'EXPENSE' ...
lastNumber integer NOT NULL DEFAULT 0   -- dernier numéro attribué, jamais réutilisé
UNIQUE(deviceId, docType)          -- aucune colonne uuid / syncedAt : propre à chaque appareil
```
Le numéro est attribué à la **validation** du document, dans la même transaction. `reference` = préfixe du type + numéro sur 6 chiffres (`V-000124`). Un document annulé garde son numéro (statut `cancelled`).

### `SyncCursor` — curseur de pull par table (local, non synchronisé)
```
syncCursorId  integer PK autoincrement
tableName     varchar(100) NOT NULL UNIQUE
lastServerId  integer DEFAULT 0     -- plus grand PK serveur déjà reçu (tables en ajout seul)
lastUpdatedAt datetime              -- plus grand updatedAt serveur déjà reçu (tables modifiables)
lastPulledAt  datetime
```
Aucune colonne `uuid` / `syncedAt` : propre à chaque appareil. Une nouvelle installation repart de zéro (`lastServerId = 0`) et fait un pull complet.

---

## 10. Points ouverts et écarts constatés dans MCD.dbs

### À corriger dans le MCD (probables erreurs)
*(Corrigés le 18/11 : FK `ProductType`, FK `Product.productTypeId`, FK `Sale.approvedBy` / `finalisedBy`, FK `StockMovement.insertBy`, `Stock` unique par dépôt et produit — voir la décision 10 ci-dessous.)*
- **`ProductParameters.retailPrice_max_prince`** : faute de frappe dans le nom de colonne (`prince`).
- **`Company.signature`** : défaut `ehtzrhtkljaerht` = placeholder à nettoyer avant la prod.
- **PK sans `autoincrement`** : `Company`, `Product`, `ProductType`, `ProductParameters`, `Storage`, `Store`, `Stock`, `StockMovement`, `SaleLine`, `GlAccount`, `AuditLog`, `BusinessEventLog` (les autres l'ont).
- **Colonnes nullables à reconsidérer** (ex. `Sale.storeId`, `Sale.saleDate`, `SaleLine.saleId/productId/quantity/unitPrice`).

### Décisions prises (14/11) — appliquées dans MCD.dbs
- **`Storage` : `UNIQUE(companyId, code)`** → index `unq_Storage_code` ajouté.
- **`Storage.address`** : reste `NOT NULL` (confirmé).
- **`user`** : l'authentification et les infos utilisateur (nom, login, rôle, mot de passe) seront gérées par **Django DRF** ; la table `user` du MCD reste un simple point d'ancrage (`userID` + colonnes de sync). Fiche utilisateur côté Django : prénom, nom, email (= identifiant) sur `auth.User` ; téléphone, fonction (libellé libre, distinct du rôle), note interne sur `Account`. *(21/12)*
- **Unité de mesure** : colonne `Product.unit` `varchar(20) NOT NULL DEFAULT 'PIECE'` (`'PIECE'` | `'KG'` | `'M'` | `'L'`…), **texte libre** (pas de table `Unit`).
- **Quantités décimales** : `Stock.quantity` et `StockMovement.quantity` passés de `integer` à `double`.
- **Achats** : `Supplier`, `Purchase`, `PurchaseLine` ajoutés (voir §6bis). Achat par l'agent d'appro chez un fournisseur externe, étiquetage avant livraison, pas de livraison partielle.
- **Archivage / nommage** : `is_active` renommé en **`isActive`** (`GlAccount`, `GlAccountTransactionTypeParameters`, `ProductParameters`). Toutes les colonnes booléennes d'activation sont maintenant `isActive`.
- **Stock négatif** : **interdit**. Contrôle applicatif (Django) avant d'écrire le `StockMovement` OUT / TRANSFER : refuser si `Stock.quantity − qty < 0`, dans la même transaction que la mise à jour du `Stock`.
- **Lien Sale → StockMovement** : `StockMovement.sourceType` + `sourceId` ajoutés (`'SALE'` + `saleId`).

### Évolutions du 18/11 — appliquées dans MCD.dbs (13 tables + colonnes, 46 tables au total)
Reprise des points « [+] » de `draft.md` :
- **Rôles** : `Role`, `UserRole` (groupe Security).
- **Produit** : `barcode`, `photo`, `minStock`.
- **Stock** : `StockCount` / `StockCountLine` (inventaire physique), `ReplenishmentRequest` / `ReplenishmentRequestLine` (réappro inter-dépôts) ; nouveaux `sourceType` de `StockMovement`.
- **Achats** : `SupplierPayment` (paiement partiel / acompte / dette), `PurchaseReturn` / `PurchaseReturnLine`. ⚠ `CoffreOperation.sourceId` d'un paiement fournisseur = `supplierPaymentId` (et non plus `purchaseId`).
- **Ventes** : statut `cancelled` + `cancelledBy/At/Reason`, `discountAmount` (Sale, SaleLine), `SaleReturn` / `SaleReturnLine` (retour / avoir).
- **Caisse** : `Customer.creditLimit`, `CoffreOperation.reconciledAt` / `bankReference` (rapprochement bancaire), `ExpenseCategory.monthlyBudget` / `approvalThreshold`, `Expense.status` / `approvedBy` / `approvedAt`.
- **Comptabilité** : `AccountingPeriod` + `GlEntry.accountingPeriodId`.
- **Notifications** : table `Notification`.
- **Non fait** : lots / péremption (décision du 14/11 maintenue, voir ci-dessous).
- Toutes les nouvelles tables de document / ledger sont en **sync légère** (`uuid` + `syncedAt`) ; `Role`, `UserRole`, `AccountingPeriod` en **sync complète**.
- **TVA : non gérée** (décision du 18/11, cible = petits marchands) ; aucune colonne de taxe dans le MCD. À rouvrir si besoin.
- ~~Point à surveiller : sens (+/−) d'un `ADJUST`~~ → **résolu** : `ADJUST` est scindé en `ADJUST_IN` / `ADJUST_OUT` (voir « Décisions du 18/11 (suite) »).

### Décisions du 18/11 (suite) — les 7 points ouverts, tranchés et appliqués dans MCD.dbs (49 tables)
1. **Numérotation sans trou hors ligne** : séquence **par appareil** (table locale `DocumentSequence`, non synchronisée). Comme il n'y a **qu'un seul appareil par point de vente**, la numérotation est sans trou par point de vente. Numéro attribué à la validation, jamais réutilisé ; `Sale` : `UNIQUE(storeId, reference)`. L'`uuid` reste l'identité réelle du document.
2. **Conflits de synchronisation** : l'usage hors ligne est autorisé, mais **un seul appareil par point de vente**. Si, à la synchro, le serveur détient une donnée plus récente que celle envoyée par l'appareil, le comportement est **au choix** (`CompanySetting` `SYNC_CONFLICT_POLICY`) : `DEVICE_WINS` (la donnée de l'appareil écrase celle du serveur), `SERVER_WINS` (le serveur garde la sienne et la base locale de l'appareil est écrasée) ou `ASK` (l'utilisateur choisit à chaque synchro, valeur par défaut). Détail en §11.
3. **Photo produit** : **facultative** en base (`photo` nullable). Obligatoire à l'écran seulement si `REQUIRE_PRODUCT_PHOTO = 1`. Le fichier est envoyé après la ligne `Product`, nommé d'après l'`uuid` du produit.
4. **Valorisation** : **CMUP**. Nouvelles colonnes `StockMovement.unitCost`, `Stock.avgCost`, `SaleLine.unitCost` ; `sourceType` `'OPENING'` pour le stock initial. Le coût définitif est calculé par le serveur à la synchro.
5. **Paramètres** : table `CompanySetting` (clé / valeur par société), voir §2.
6. **Lien vente ↔ session de caisse** : colonne **`Sale.cashSessionId`** (FK `CashSession`), renseignée au passage en `paid`.
7. **Unicité produit** : `Product.companyId` ajouté (NOT NULL, FK `Company`) ; `UNIQUE(companyId, code)` et `UNIQUE(companyId, barcode)`.

8. **Ajustement de stock** : `StockMovement.type` `'ADJUST'` scindé en **`'ADJUST_IN'`** (surplus, + stock) et **`'ADJUST_OUT'`** (manque ou perte, − stock), pour que `Stock.quantity = Σ(IN + ADJUST_IN) − Σ(OUT + ADJUST_OUT)` reste exact. Un ajustement sert à corriger le stock enregistré quand il ne correspond plus à la réalité (inventaire, casse, vol, péremption, erreur de saisie) ; il laisse toujours une trace (qui, quand, motif).

9. **Ventes mixtes** : colonne **`Sale.paidAmount`** (montant réglé immédiatement). Part à crédit = `totalAmount − paidAmount`. `CASH` : `paidAmount = totalAmount` ; `CREDIT` : `0` ; `MIXED` : entre les deux. L'encours client en dépend (RG-V13).
10. **Défauts du MCD corrigés** : sens de la FK `ProductType.parentID → productTypeId` ; FK `Product.productTypeId → ProductType` ; FK `Sale.approvedBy` et `Sale.finalisedBy → user` ; FK `StockMovement.insertBy → user` ; `Stock` : `storageID` et `productId` NOT NULL, `quantity` par défaut 0, **`UNIQUE(storageID, productId)`**.

11. **Protocole de synchro** : le **serveur est la vérité absolue sur les PK** ; synchro par `uuid` ; PK provisoires négatifs sur le téléphone, remplacés par les PK serveur à l'envoi (FK en `ON UPDATE CASCADE`) ; pull **incrémental** : sur le PK serveur pour les tables en ajout seul, sur `updatedAt` serveur pour les tables modifiables ; relecture avec marge de sécurité. Détail en §11.
12. **Familles de sync revues** : les documents à statut modifiables (`Sale`, `Purchase`, `SaleReturn`, `PurchaseReturn`, `StockCount`, `ReplenishmentRequest`, `Expense`, `CashSession`) et `Notification` reçoivent `updatedAt` (« sync documents »). Nouvelle table locale `SyncCursor` (curseur de pull par table).

13. **Type des montants** : tous les montants d'argent passent en **`bigint`** (Ariary entier, 64 bits) ; 36 colonnes converties. Les quantités, coûts unitaires (CMUP), prix d'achat unitaires, `minStock` et `interestRate` restent en `double`. Raison : avec des `double`, une somme de ventes peut différer de l'attendu d'une fraction, ce qui fausserait l'écart de caisse et l'équilibre débit = crédit. Formules et arrondi en §12.11.

Restent ouverts (mineurs) : faute de frappe `ProductParameters.retailPrice_max_prince`, placeholder `Company.signature`, PK sans `autoincrement`, colonnes nullables à reconsidérer (listés en tête de ce §10).

### Lots / péremption / prix d'achat — à quoi ça sert
Un **lot** = un arrivage d'un produit (date de réception, prix d'achat, éventuelle date de péremption). Utile seulement si :
1. **Péremption** : produits périssables → vendre d'abord les plus anciens (FIFO/FEFO), alerter avant expiration.
2. **Marge réelle** : un même produit acheté à des prix différents → connaître le coût exact de chaque unité vendue.
3. **Traçabilité** : retrouver d'où vient un produit défectueux.

Coût : une table `Lot` entre `Product` et `Stock`, le stock devient « par lot », et chaque vente doit choisir/consommer un lot. Sans lots, le modèle actuel (quantité simple par dépôt/produit) suffit.
**Retenu pour l'instant : pas de lots.** À rouvrir si vous vendez des périssables ou voulez la marge exacte par vente. À noter : `ProductParameters.initPrice` donne déjà un prix d'achat de référence, sans historique par arrivage.

### Questions ouvertes
Aucune bloquante pour le schéma. Les points restants (comptabilité, matrice des rôles, règles reprises du legacy) sont listés avec leur échéance en §12.12.

---

## 11. Stack technique

Légende : **[établi]** = visible dans le projet ou décidé · **[à confirmer]** = non décidé, ne pas considérer comme acquis.

### Architecture (d'après `Architecture.drawio`)
- Un **serveur cloud Ubuntu** héberge le **backend server** et le **frontend server**.
- Deux types de clients : un **navigateur web** (*backoffice*) et une **application mobile** (*store* = point de vente). **[établi]**
- L'application mobile doit fonctionner **hors ligne** puis se synchroniser avec le serveur (colonnes `uuid` / `updatedAt` / `syncedAt` / `isDeleted`, table `SyncLog`, directions `PUSH` / `PULL`). **[établi]**
- **Un seul appareil mobile par point de vente** (pas de deux téléphones dans le même shop). Le serveur peut en revanche être modifié en parallèle depuis le backoffice web. **[établi]**

### Composants
| Élément | Choix | Statut |
|---|---|---|
| Backend / API | **Django + Django REST Framework** (authentification, API, règles métier transactionnelles) | [établi] |
| Authentification | Gérée par Django DRF ; la table `user` du MCD n'est qu'un point d'ancrage ; rôles via `Role` / `UserRole` | [établi] |
| Base de données (modèle) | **SQLite**, schéma `Default`, modélisé dans `MCD.dbs` (connecteur DbSchema vers `myApp/database_schema.sqlite3`) | [établi] |
| Base côté serveur | **PostgreSQL** | [établi] |
| Base côté mobile | **SQLite locale** (via Room), copie partielle synchronisée | [établi] |
| Outil de modélisation | **DbSchema** (`MCD.dbs`) — source de vérité du schéma | [établi] |
| Application mobile | **Kotlin + Jetpack Compose + Room** (Android natif ; même stack que l'ancienne version `legacy/`, mais ici synchronisée avec le serveur) | [établi] |
| Frontend web (backoffice) | **React + TypeScript** | [établi] |
| Maquette | `design/tsenako-design.html` | [établi] |
| Identifiants | `uuid` (varchar 36) généré côté client pour tout enregistrement synchronisé ; clés `integer` autoincrement locales | [établi] |
| Monnaie | Ariary (MGA), sans décimales : montants en `bigint` (`Long` Kotlin, `int` Python, `BigIntegerField` Django) ; arrondi à l'Ariary identique sur mobile et serveur (§12.11) | [établi] |
| Comptabilité | PCG 2005 Madagascar (repris du `legacy`) | [établi] |

### Organisation du dépôt
- `conception/` : `MCD.dbs`, cette note, `Architecture.drawio`, `design/`, `draft.md`.
- `server/` : backend Django/DRF ; `web/` : backoffice React/TS ; `shared/` : vecteurs d'or partagés serveur/mobile.
- `legacy/` : première version Android autonome (référence fonctionnelle, voir sa `Claude.md`).

### Conséquences du choix « PostgreSQL serveur + SQLite/Room mobile » sur le modèle
- Le `MCD.dbs` est dessiné en SQLite (types `datetime`, `boolean`, `varchar`…) mais le serveur sera en **PostgreSQL** : à la génération des modèles Django, `datetime` → `timestamp`, `boolean` → `boolean` (SQLite stocke 0/1), `uuid varchar(36)` → type `uuid` côté PostgreSQL, et la contrainte `UNIQUE` / les index doivent être recréés à l'identique. Le mobile (Room) reprend les mêmes tables en SQLite.
- Les `integer` autoincrement sont **locaux à chaque base** : sur le mobile et sur le serveur, deux lignes peuvent avoir le même `xxxId`. La synchronisation et les références entre appareils doivent donc s'appuyer sur l'`uuid`, jamais sur l'`Id` entier (voir « Protocole de synchro » ci-dessous : le serveur est la vérité sur les PK).
- Deux implémentations des mêmes règles (Kotlin sur mobile, Python sur serveur) : les règles critiques de §12 doivent être testées des deux côtés.

### Conséquences du choix « Django + offline » sur le modèle
- Les contrôles critiques (stock négatif, solde de caisse, période clôturée, équilibre des écritures) sont faits **côté serveur dans une transaction** ; l'app mobile les anticipe mais le serveur tranche.
- Les **ledgers** (`StockMovement`, `CashOperation`, `CoffreOperation`) sont en ajout seul : pas de conflit de sync, `Stock` est recalculable.
- Numérotation `reference` : séquence **par appareil** (`DocumentSequence`), donc sans trou par point de vente puisqu'il n'y a qu'un appareil par point de vente. Les documents créés depuis le backoffice web ont leur propre séquence côté serveur. **[établi]**

### Protocole de synchro **[établi]**

**Principe : le serveur (PostgreSQL) est la vérité absolue sur les PK** de toutes les tables synchronisées. Les échanges passent par l'`uuid`. Le téléphone n'invente jamais un PK définitif.

**1. Création hors ligne**
- Chaque nouvelle ligne reçoit un `uuid` et un **PK provisoire négatif** local (−1, −2…), pour ne jamais le confondre avec un PK serveur.
- Pendant la période hors ligne, les FK entre lignes locales utilisent ces PK provisoires.

**2. Push (téléphone → serveur)**
1. Les tables sont envoyées dans un **ordre fixe, parents avant enfants** : `Company`, `user`, `Role`/`UserRole`, `Product`/`ProductType`/`ProductParameters`, `Storage`/`Store`, `UserStore`/`UserStorage`, `Customer`/`Supplier`, `CashRegister`/`CashSession`, documents (en-tête puis lignes), ledgers.
2. Chaque ligne part **sans PK**, et ses FK sont exprimées par l'**`uuid`** de la ligne visée (pas par un numéro).
3. Le serveur crée la ligne et lui attribue son PK. Si l'`uuid` existe déjà, il ne crée rien et renvoie le PK existant : l'envoi est **idempotent** et peut être rejoué sans doublon (coupure réseau entre la création et la réponse).
4. Le serveur répond avec la table de correspondance `uuid → PK serveur`.
5. Le téléphone, **dans une seule transaction**, remplace ses PK provisoires par les PK serveur. Les FK locales sont déclarées `ON UPDATE CASCADE` (Room) : les lignes enfants suivent leur parent. Puis `syncedAt` est renseigné.

**3. Pull (serveur → téléphone), incrémental**
- Le curseur de chaque table est conservé localement dans `SyncCursor`.
- **Tables en ajout seul** (ledgers, lignes, paiements) : `WHERE PK > lastServerId`.
- **Tables modifiables** (documents à statut, référentiels) : `WHERE updatedAt > lastUpdatedAt`, avec `updatedAt` posé par le serveur. Le document est repris en entier (en-tête + lignes).
- Le serveur renvoie les FK déjà exprimées en PK serveur, avec l'`uuid` de chaque ligne.
- **Marge de sécurité** : PostgreSQL peut valider des écritures simultanées dans le désordre (le PK 102 visible avant le 101). À chaque pull, on relit un peu en arrière (par exemple les 100 derniers PK ou quelques minutes d'`updatedAt`) ; comme l'insertion est idempotente par `uuid`, relire ne crée pas de doublon.
- Nouvelle installation : curseurs à zéro, pull complet, dans le même ordre parents → enfants.

**4. Conflits** (voir plus bas) : avant d'accepter la modification d'une ligne modifiable, le serveur vérifie qu'elle n'a pas changé de son côté depuis le dernier pull de l'appareil ; sinon la politique `SYNC_CONFLICT_POLICY` s'applique.

**5. Hors périmètre de ce protocole**
- `DocumentSequence` et `SyncCursor` : locales, jamais envoyées.
- `Stock` : jamais synchronisé, recalculé côté serveur depuis les mouvements (le téléphone recalcule le sien).
- `AuditLog`, `BusinessEventLog`, `SyncLog` : propres à chaque base (le serveur journalise lui-même ce qu'il reçoit). **[à confirmer]**

### Synchronisation et conflits **[établi]**
- **Ledgers** (`StockMovement`, `CashOperation`, `CoffreOperation`, `GlEntryLine`) : ajout seul, insertion idempotente par `uuid` (si l'`uuid` existe déjà, ignorer). Pas de conflit possible.
- **`Stock`** : jamais synchronisé comme source de vérité ; recalculé côté serveur depuis les mouvements.
- **Photos** : la ligne `Product` part d'abord, le fichier ensuite (nom = `uuid` du produit).
- **Enregistrements modifiables** (référentiels, documents à statut) : il y a **conflit** quand l'enregistrement a été modifié sur l'appareil depuis sa dernière synchro **et** modifié sur le serveur depuis cette même synchro (le serveur détient alors une donnée plus récente). La comparaison utilise l'**heure du serveur** (`syncedAt` posé à la réception), jamais l'horloge du téléphone.
- **Politique de résolution** (`CompanySetting` `SYNC_CONFLICT_POLICY`, modifiable par le propriétaire) :

| Valeur | Effet |
|---|---|
| `DEVICE_WINS` | la donnée envoyée par l'appareil **écrase** celle du serveur |
| `SERVER_WINS` | le serveur **garde** sa donnée ; la base locale de l'appareil est **écrasée** par celle du serveur |
| `ASK` (défaut) | l'utilisateur choisit à la synchro ; le choix s'applique à l'ensemble des conflits de cette synchro |

- Chaque conflit résolu est tracé dans `SyncLog` (`rowsFailed` / `errorMessage`) et dans `AuditLog` (anciennes / nouvelles valeurs), pour retrouver la donnée écrasée.
- La suppression logique (`isDeleted`) est une modification comme une autre : elle suit la même politique.

---

## 12. Règles métier

Légende : **[décidé]** = décision prise pour Tsenako · **[MCD]** = portée par une contrainte du modèle · **[legacy]** = reprise de l'ancienne version (`legacy/Claude.md`), **à confirmer** · **[à trancher]** = pas de décision. Les règles « applicatives » ne sont **pas** garanties par le MCD : elles doivent être codées côté Django (et relayées côté mobile).

### 12.1 Transverses
- **RG-X1** Hors ligne d'abord : toute saisie est possible sans réseau ; l'`uuid` est créé à la saisie, la synchro se fait ensuite. **[décidé]**
- **RG-X2** Aucun document validé n'est supprimé : annulation par document inverse (mouvements / écritures inverses), suppression logique (`isDeleted`) pour les référentiels. **[legacy]**
- **RG-X3** Les ledgers (`StockMovement`, `CashOperation`, `CoffreOperation`, `GlEntryLine`) ne sont jamais modifiés ; montants toujours positifs, le `type` donne le sens. **[décidé]**
- **RG-X4** Traçabilité : `insertBy` / `insertDate` partout, `AuditLog` pour les opérations sensibles, `BusinessEventLog` pour les évènements métier. **[MCD]**
- **RG-X5** **Aucune TVA ni taxe** : prix saisis = prix payés (cible : petits marchands). **[décidé 18/11]**
- **RG-X6** Accès par **privilège** (rôles définis par le propriétaire : `Role` / `RolePrivilege` / `UserRole`, §2) **et par lieu** (`UserStore` / `UserStorage`). Chaque action vérifie un privilège précis ; un utilisateur n'opère que sur ses lieux affectés : **points de vente** (ventes, retours, tiroirs-caisse et sessions de caisse — une session appartient au point de vente de son tiroir) et **dépôts** (stock, inventaires, réappro, achats). Le privilège `place.all` (gérant et propriétaire par défaut) donne toute la société. Un utilisateur limité **sans aucune affectation ne voit aucun lieu** (sûr par défaut). Un utilisateur voit aussi en lecture le dépôt de vente de ses points de vente (`Store.defaultStorage`). **Pas d'escalade** : on n'accorde (à un rôle, ou via un rôle à un utilisateur) que des privilèges que l'on détient ; seul un propriétaire attribue le rôle propriétaire ou modifie un compte propriétaire. **[décidé 08/12, privilèges 10/12]**
- **RG-X7** Les contrôles bloquants sont exécutés dans la même transaction que l'opération (refus du contrôle = refus de l'opération). **[décidé]**
- **RG-X8** **Un seul appareil mobile par point de vente.** Le mode hors ligne est autorisé. **[décidé 18/11]**
- **RG-X9** Conflit de synchro (le serveur détient une donnée plus récente que celle envoyée) : résolu selon `SYNC_CONFLICT_POLICY` — `DEVICE_WINS`, `SERVER_WINS` ou `ASK` ; les ledgers n'ont jamais de conflit (ajout seul). Voir §11. **[décidé 18/11]**
- **RG-X10** Numérotation sans trou par appareil (`DocumentSequence`), attribuée à la validation du document, jamais réutilisée (un document annulé garde son numéro). **[décidé 18/11]**
- **RG-X11** Les paramètres métier (remise maximale, justificatif, conflit de synchro…) sont stockés dans `CompanySetting`, par société. **[décidé 18/11]**
- **RG-X12** Le serveur est la vérité absolue sur les PK ; synchro par `uuid` ; PK provisoires négatifs sur le téléphone ; pull incrémental (PK serveur pour les tables en ajout seul, `updatedAt` serveur pour les tables modifiables). Voir « Protocole de synchro » en §11. **[décidé 18/11]**
- **RG-X13** Cloisonnement par société : un appareil ne reçoit (pull), ne modifie (push) et ne référence (FK par `uuid`) que des lignes de la société de son point de vente ; une ligne qui en sortirait est rejetée. Le plan comptable (`GlAccount`, `GlAccountTransactionType…`) est commun à toutes les sociétés et en lecture seule pour les appareils. Côté backoffice, une FK vers une ligne d'une autre société est « introuvable » et un `uuid` d'une autre société répond 409. (`sync/tenancy.py`) **[décidé 29/12]**
- **RG-X14** Inscription libre et gratuite d'une entreprise (`POST /auth/signup`) : nom de l'entreprise, prénom, nom, email, téléphone. Crée la société, son propriétaire **sans mot de passe** et le minimum pour vendre (rôles de départ, un dépôt, un point de vente, une caisse, un coffre, la période comptable de l'année, les paramètres par défaut, quelques catégories) ; aucun produit ni client. Un lien d'activation (même jeton que les invitations, 48 h) permet de choisir son mot de passe ; sans activation, aucune connexion possible. Email en attente ⇒ le formulaire renvoie un nouveau lien ; email déjà actif ⇒ 409. Limite par IP et champ piège anti-robot. (`accounts/signup.py`, `company/bootstrap.py`) **[décidé 29/12]**
- **RG-X16** Statut légal à l'inscription : **entreprise formelle** — NIF (10 chiffres), STAT (17 chiffres) et adresse du siège dans `Company` (`nif`, `stat`, `address`), forme juridique (EI, SARL, SARLU, SA, SAS, SNC, autre) et n° RCS facultatif dans `FormalRegistration` ; ou **activité informelle** (sans NIF ni STAT) — numéro CIN (12 chiffres), date de délivrance, date et lieu de naissance, adresse de l'activité dans `InformalIdentity` (adresse recopiée dans `Company.address`). Le responsable doit être majeur (18 ans) ; la naissance précède la délivrance de la CIN, elle-même non future. Ces deux tables sont **hors MCD et hors synchro** (données administratives côté Django, comme la fiche utilisateur). **[décidé 30/12]**
- **RG-X15** Mot de passe oublié : sur demande (`POST /auth/password/forgot`), un compte actif reçoit un lien de réinitialisation valable 2 h, caduc dès que le mot de passe change ou après une connexion ; un compte jamais activé reçoit à la place un nouveau lien d'activation ; un compte inconnu ou désactivé ne reçoit rien. La réponse est **identique dans tous les cas** (on ne révèle pas quels emails ont un compte). Le nouveau mot de passe lève l'obligation de changement. Limite par IP. **[décidé 29/12]**

### 12.2 Produits
- **RG-P1** Un produit a obligatoirement une catégorie (`productTypeId` NOT NULL). **[MCD]** (FK `fk_product_producttype`)
- **RG-P2** Un produit n'est jamais supprimé (il est référencé par les mouvements) : `isDeleted`. **[legacy]**
- **RG-P3** Une catégorie qui contient des produits ne peut pas être supprimée ; une catégorie ne peut pas être placée dans elle-même ni dans une de ses sous-catégories. **[legacy]**
- **RG-P4** Code produit unique **par société** (`UNIQUE(companyId, code)`) et code-barres unique par société s'il est saisi (`UNIQUE(companyId, barcode)`). Un code n'est jamais réutilisé (RG-P2). Création hors ligne : code préfixé par l'appareil ; collision à la synchro ⇒ le second est refusé et signalé. **[MCD]**
- **RG-P5** Une quantité décimale n'est acceptée que si l'unité le permet (`KG`, `L`, `M`…), jamais pour `PIECE`. **[legacy]**
- **RG-P6** Le prix courant vient de `ProductParameters` : un seul enregistrement actif (`isActive`) couvrant la date du jour (`dateValidFrom` ≤ jour ≤ `dateValidTo`). **[décidé]**
- **RG-P7** Le prix de vente au détail est obligatoire ; le prix de gros est facultatif : sans `wholesalePrice`, le produit ne peut pas être vendu en gros. **[legacy]**
- **RG-P8** La photo est **facultative** en base (`photo` nullable) ; elle est obligatoire à l'écran de création seulement si `REQUIRE_PRODUCT_PHOTO = 1`. Un pictogramme par défaut s'affiche sans photo. **[décidé 18/11]** L'envoi du fichier (`/media/product/{uuid}`) renseigne `Product.photo` ; la liste signale « photo manquante » quand le paramètre est actif. *(10/12)*
- **RG-P9** Un produit naît **avec son prix** : la création (`POST /products`, champ `prices`) crée le produit et sa première version `ProductParameters` dans une même transaction. Obligatoires : prix détail, prix détail maximum, prix d'achat de référence (`initPrice`) ; prix de gros facultatif (RG-P7) ; tous > 0 et prix détail ≤ prix détail maximum. Un prix **ne se modifie pas** : un changement crée une **nouvelle version datée** (`dateValidFrom` = date d'effet, aujourd'hui ou future, jamais passée) et clôt la version en cours (`dateValidTo` = veille de la date d'effet, ou `isActive = 0` si elle n'a pas encore servi). L'historique = la liste des versions. Les ventes passées gardent leur prix figé (RG-V2). **[décidé 10/12]**

### 12.3 Lieux
- **RG-L1** Un point de vente vend depuis un seul dépôt (`Store.defaultStorageId`). **[MCD]**
- **RG-L2** `UNIQUE(companyId, code)` pour les dépôts. **[MCD]**
- **RG-L3** Hiérarchie : `parent.level > enfant.level`, pas de cycle dans `storageParentId`. **[décidé]**
- **RG-L4** Un dépôt qui alimente un point de vente actif ne peut pas être désactivé. **[legacy]**

### 12.4 Stock
- **RG-S1** Le stock n'est jamais modifié directement : tout passe par un `StockMovement` ; `Stock.quantity = Σ(IN + ADJUST_IN) − Σ(OUT + ADJUST_OUT)` par dépôt, recalculable. **[décidé]**
- **RG-S2** Pas de pré-création : la ligne `Stock(dépôt, produit)` naît au premier mouvement ; pas de ligne = quantité 0. **[décidé]**
- **RG-S3** Stock négatif **interdit** : un OUT / TRANSFER est refusé si `Stock.quantity − quantité < 0`, dans la même transaction que la mise à jour de `Stock`. À la synchro, un mouvement déjà réalisé physiquement n'est pas rejeté : il est accepté et signalé par une `Notification` de régularisation. **[décidé]**
- **RG-S4** Un transfert = 2 `StockMovement` (OUT source + IN destination) ; dépôt source ≠ dépôt destination. **[décidé]** Depuis le 10/12 ces deux mouvements sont portés par le document `Transfer` et ont lieu à deux moments différents (RG-S10).
- **RG-S10** Transfert entre dépôts = document `Transfer` à statut `PREPARATION → SENT → RECEIVED` (ou `CANCELLED`, **seulement avant envoi**). Préparation : lignes modifiables, aucun mouvement. Envoi : référence `TR-` sans trou, sortie au dépôt source au CMUP (figé sur la ligne), garde de stock négatif (RG-S3), notification `TRANSFER_SENT`. Réception : quantité reçue ≤ envoyée (défaut = envoyée) ; entrée au dépôt destination au coût figé ; tout écart est une **perte en transit** (`ADJUST_OUT` à motif obligatoire, RG-S7). Privilèges : `transfer.send` (préparer, modifier, envoyer, annuler — depuis le dépôt source affecté) et `transfer.receive` (réceptionner — au dépôt destination affecté, RG-X6). **[décidé 10/12]**
- **RG-S5** Alerte (`Notification` `LOW_STOCK`) quand `quantity ≤ Product.minStock`, si `minStock` est renseigné. **[décidé]**
- **RG-S6** Inventaire : un seul `StockCount` `DRAFT` par dépôt ; la quantité théorique est relue à la **validation** (les ventes faites pendant le comptage sont prises en compte) ; les produits non comptés ne sont pas modifiés ; chaque écart génère un `ADJUST_IN` (surplus) ou `ADJUST_OUT` (manque), `sourceType='COUNT'`. **[legacy]**
- **RG-S7** Une perte (casse, péremption, vol) est un `ADJUST_OUT` (`sourceType='MANUAL'`) avec **motif obligatoire** (`note`) ; un surplus trouvé est un `ADJUST_IN`. **[legacy]**
- **RG-S8** Réappro : une `ReplenishmentRequest` n'est satisfaite que par un transfert depuis `supplierStorageId` ; quantité approuvée ≤ stock disponible du dépôt fournisseur. **[décidé]** Satisfaire crée le `Transfer` en préparation (RG-S10) ; son annulation rouvre la demande (`APPROVED`).
- **RG-S9** Valorisation au **CMUP** (coût moyen unitaire pondéré) par dépôt et produit : `Stock.avgCost`, recalculé à chaque entrée ; `StockMovement.unitCost` = prix d'achat à l'entrée, CMUP du moment à la sortie ; `SaleLine.unitCost` = CMUP figé à la vente. Le stock initial est un mouvement `IN` `sourceType='OPENING'` avec son coût. Le coût définitif est calculé par le serveur à la synchro. Détail en §5. **[décidé 18/11]**

### 12.5 Achats
- **RG-A1** Cycle : `DRAFT → ORDERED → PURCHASED → LABELED → DELIVERED → RECEIVED` (ou `CANCELLED`) ; une date par étape. **[décidé]**
- **RG-A2** **Pas de livraison partielle** : une commande = une seule réception. **[décidé]**
- **RG-A3** Le stock n'est touché qu'à `RECEIVED` : un `IN` par ligne, `quantity = quantityReceived`, sur `Purchase.storageID`. **[décidé]**
- **RG-A4** `quantityReceived` peut différer de `quantityOrdered` (manquants, casse) ; c'est la quantité reçue qui entre en stock. **[décidé]**
- **RG-A5** Seule une commande `DRAFT` est modifiable ; annulation possible tant que rien n'est reçu. **[legacy]**
- **RG-A6** Paiement fournisseur : `SupplierPayment` ≤ reste à payer (`totalAmount − Σ paiements`) ; un acompte est un paiement avant `RECEIVED`. Source : caisse ouverte ou coffre, solde suffisant. **[décidé]**
- **RG-A7** Retour fournisseur : quantités ≤ reçu − déjà retourné ; sortie de stock `PURCHASE_RETURN` ; la dette diminue de la valeur retournée. **[legacy]**
- **RG-A8** Le prix d'achat est figé sur la ligne (`PurchaseLine.unitPrice`). **[MCD]**

### 12.6 Ventes
- **RG-V1** Le type de vente (`retail` par défaut / `wholesale`) est choisi au début et ne change plus après la première ligne. **[legacy]**
- **RG-V2** Prix appliqué : détail = `retailSalesAmount`, gros = `wholesalePrice` (`ProductParameters` en cours) ; copié dans `SaleLine.unitPrice` (prix figé). **[décidé]**
- **RG-V3** Seuls les produits en stock dans le dépôt du point de vente sont proposés à la vente. **[legacy]**
- **RG-V4** Une vente ne passe en `paid` que dans une `CashSession` `OPEN` du point de vente ; cette session est enregistrée dans `Sale.cashSessionId` (même pour une vente à crédit). **[décidé 18/11]**
- **RG-V5** Circuit : `init` (vendeur) → `paid` (caisse, `approvedBy`) → `booked` (agent dépôt, `finalisedBy`) ; le stock sort (`OUT`, `sourceType='SALE'`) à la livraison. **[décidé]**
- **RG-V6** Vente à crédit et vente en gros : client enregistré obligatoire (`customerId`) ; vente à crédit refusée si l'encours dépasse `Customer.creditLimit`. **[décidé]**
- **RG-V7** Remise : par ligne (`SaleLine.discountAmount`) et/ou globale (`Sale.discountAmount`) ; au-delà de `DISCOUNT_MAX_PERCENT` (défaut 10 %, `CompanySetting`), validation par le code d'un gérant / propriétaire, tracée dans `AuditLog`. **[décidé 18/11]**
- **RG-V8** Annulation (`cancelled`) : mouvements de stock inverses et remboursement de la caisse, jamais de suppression ; possible tant que la session de caisse de la vente (`Sale.cashSessionId`) est ouverte et sans retour (permission gérant). **[legacy]**
- **RG-V9** Retour (`SaleReturn`) : quantités ≤ vendu − déjà retourné ; motif obligatoire ; articles remis en stock ; remboursement espèces / mobile money (caisse ouverte) ou avoir (`CREDIT_NOTE`) déduit du crédit du client. **[legacy]**
- **RG-V10** Reste dû d'un crédit = (`totalAmount` − `paidAmount`) des ventes à crédit ou mixtes − avoirs − `CreditRepayment`, imputés de la plus ancienne vente à la plus récente ; retard au-delà de 30 jours, impayés par ancienneté (0-30, 31-60, 61-90, > 90 j). **[legacy]**
- **RG-V11** Téléphone client : numéro malgache valide (10 chiffres commençant par 0, ou +261 + 9 chiffres), normalisé `+261XXXXXXXXX`. **[legacy]**
- **RG-V12** Marge d'une vente = `unitPrice − unitCost` par ligne (`unitCost` = CMUP figé, RG-S9). **[décidé 18/11]**
- **RG-V13** Règlement d'une vente : `CASH` ⇒ `paidAmount = totalAmount` ; `CREDIT` ⇒ `paidAmount = 0` (client enregistré obligatoire) ; `MIXED` ⇒ `0 < paidAmount < totalAmount` (client enregistré obligatoire). L'encaissement en caisse (`CashOperation` IN, `sourceType='SALE'`) est égal à `paidAmount`. **[décidé 18/11]**

### 12.7 Caisse & trésorerie
- **RG-C1** Une seule `CashSession` `OPEN` par caisse ; aucune opération sur une session `CLOSED`. **[décidé]**
- **RG-C2** Solde théorique = `initialFloat` + encaissements − décaissements ; `difference = countedAmount − theoreticalAmount`. **[décidé]**
- **RG-C3** À l'ouverture, le fond de caisse sort du coffre (`CoffreOperation` OUT) ; à la clôture, espèces comptées et mobile money encaissé sont reversés au coffre (`CASH_SESSION`). **[décidé]**
- **RG-C4** Suivi séparé par mode de paiement ; seules les espèces sont comptées à la clôture. **[legacy]**
- **RG-C5** Un décaissement d'espèces ne peut pas dépasser les espèces en caisse ; le solde du coffre, par mode, ne peut jamais être négatif. **[legacy]**
- **RG-C6** Un écart de caisse non nul génère une `Notification` `CASH_DIFFERENCE` et une écriture comptable. **[décidé]**
- **RG-C7** `CapitalInjection` alimente le coffre (`CoffreOperation` IN, `sourceType='CAPITAL'`) ; un prêt (`BANK_LOAN`) génère son échéancier `LoanInstallment` ; une échéance non payée après `dueDate` passe `LATE` (+ `Notification`). **[décidé]**
- **RG-C8** Rapprochement bancaire : les opérations `mode='BANK'` sont pointées (`reconciledAt`) avec le relevé. **[décidé]**

### 12.8 Charges & dépenses
- **RG-D1** Toute dépense a une catégorie liée à un compte de charge (classe 6). **[décidé]**
- **RG-D2** `Expense.source` : `CASH_REGISTER` (décaissement dans la session ouverte), `COFFRE` (opération coffre) ou `OFF` (hors caisse : banque, argent du propriétaire, aucune opération de caisse). Solde insuffisant ⇒ refus. **[décidé]**
- **RG-D3** Au-delà de `ExpenseCategory.approvalThreshold`, la dépense est `PENDING` jusqu'à validation d'un responsable (`approvedBy`) ; `REJECTED` ne génère aucune opération. **[décidé]**
- **RG-D4** Budget mensuel : alerte quand Σ `Expense` du mois > `monthlyBudget`. **[décidé]**
- **RG-D5** Justificatif (photo) recommandé, obligatoire au-delà de `EXPENSE_PROOF_MIN_AMOUNT` (défaut 50 000 Ar, `CompanySetting`). **[décidé 18/11]**
- **RG-D6** Annulation d'une dépense (avec motif) : l'argent revient à sa source par une opération inverse. **[legacy]**

### 12.9 Comptabilité
- **RG-K1** Partie double : `Σ debit = Σ credit` par `glEntryId`. **[décidé]**
- **RG-K2** Les écritures sont **générées automatiquement** à partir des documents validés (vente, achat, paiement, dépense, apport, inventaire, clôture de caisse) via `GlAccountTransactionType` / `GlAccountTransactionTypeParameters` ; `GlEntry.sourceType` / `sourceId` pointent le document. **[décidé]**
- **RG-K3** Une écriture n'est jamais modifiée ni supprimée : correction par contre-passation (extourne). **[legacy]**
- **RG-K4** Aucune écriture dans une `AccountingPeriod` `CLOSED`. **[décidé]**
- **RG-K5** Plan comptable PCG 2005 Madagascar, pré-chargé ; le marchand ajoute des sous-comptes sans modifier les comptes de base. **[décidé]** (plan confirmé ; numéros de comptes à faire valider par un comptable)
- **RG-K6** Les écritures sont passées dans la transaction du document (refus de l'écriture = refus du document). **[legacy]**

Schémas d'écritures types (comptes PCG 2005, **à faire valider par un comptable malgache**) — **[legacy]** :

| Opération | Débit | Crédit |
|---|---|---|
| Vente comptant (espèces) | 531 Caisse | 707 Ventes de marchandises |
| Vente mobile money | 517 Mobile money | 707 Ventes de marchandises |
| Vente à crédit | 411 Clients | 707 Ventes de marchandises |
| Encaissement client | 531 Caisse | 411 Clients |
| Retour client | 707 Ventes de marchandises | 531 Caisse / 411 Clients |
| Réception fournisseur | 607 Achats de marchandises | 401 Fournisseurs |
| Paiement fournisseur | 401 Fournisseurs | 531 Caisse / 532 Coffre / 512 Banque |
| Dépense | 6x Charge correspondante | 531 Caisse ou 532 Coffre |
| Écart de caisse négatif | 658 Charges diverses | 531 Caisse |
| Écart de caisse positif | 531 Caisse | 758 Produits divers |
| Apport du propriétaire | 531 Caisse ou 532 Coffre | 108 Compte de l'exploitant |

### 12.10 Points soulevés par ces règles — tranchés le 18/11
| # | Point | Décision | Règle |
|---|---|---|---|
| 1 | Numérotation sans trou hors ligne | Séquence par appareil (`DocumentSequence`), un appareil par point de vente | RG-X10 |
| 2 | Conflits de synchronisation | Un seul appareil par point de vente ; conflit résolu selon `SYNC_CONFLICT_POLICY` (`DEVICE_WINS` / `SERVER_WINS` / `ASK`) | RG-X8, RG-X9 |
| 3 | Photo produit | Facultative en base, obligatoire à l'écran si `REQUIRE_PRODUCT_PHOTO = 1` | RG-P8 |
| 4 | Valorisation du stock | CMUP (`Stock.avgCost`, `StockMovement.unitCost`, `SaleLine.unitCost`) | RG-S9, RG-V12 |
| 5 | Seuils paramétrables | Table `CompanySetting` (clé / valeur par société) | RG-X11, RG-V7, RG-D5 |
| 6 | Lien vente ↔ session de caisse | Colonne `Sale.cashSessionId` | RG-V4 |
| 7 | Unicité code / code-barres produit | `Product.companyId` + `UNIQUE(companyId, code)` et `(companyId, barcode)` | RG-P4 |
| 8 | Protocole de synchro et PK | Serveur = vérité sur les PK ; `uuid` ; pull incrémental ; `updatedAt` sur les documents modifiables ; `SyncCursor` local | RG-X12 |
| 9 | Type des montants et arrondi | `bigint` (Ariary entier) ; arrondi à l'Ariary, ligne par ligne ; mêmes formules sur mobile et serveur | RG-M1 à RG-M10 |

Complément du 18/11 : `ADJUST` scindé en `ADJUST_IN` / `ADJUST_OUT` (RG-S6, RG-S7).

### 12.11 Montants et arrondis

Tous les montants sont des entiers en Ariary (`bigint`). Mobile (Kotlin) et serveur (Python) appliquent **exactement les mêmes formules** et la **même fonction d'arrondi**, testées des deux côtés. Aucun `float` / `double` n'est utilisé pour l'argent.

- **RG-M1** Un montant d'argent est un entier d'Ariary (`bigint`). Les quantités et les coûts unitaires (CMUP) restent des `double`. **[décidé 18/11]**
- **RG-M2** **Arrondi** : à l'Ariary le plus proche, la moitié arrondie vers le haut (0,5 → 1), appliqué **ligne par ligne** (jamais sur le total seul). **[décidé 18/11]**
- **RG-M3** Ligne de vente : `lineAmount = arrondi(quantity × unitPrice) − discountAmount` (remise de ligne, entière, ≥ 0 et ≤ `arrondi(quantity × unitPrice)`). **[décidé 18/11]**
- **RG-M4** Vente : `totalAmount = Σ lineAmount − Sale.discountAmount` (remise globale, entière, ≥ 0 ; `totalAmount ≥ 0`). **[décidé 18/11]**
- **RG-M5** Pourcentage de remise (contrôle de `DISCOUNT_MAX_PERCENT`) : `(Σ remises de ligne + remise globale) / Σ arrondi(quantity × unitPrice) × 100`. **[décidé 18/11]**
- **RG-M6** Coût et marge : coût d'une ligne = `arrondi(quantity × unitCost)` ; marge d'une ligne = `lineAmount − coût`. **[décidé 18/11]**
- **RG-M7** Achat : si l'utilisateur saisit le **montant de la ligne**, `PurchaseLine.unitPrice = lineAmount / quantity` (non arrondi, `double`) ; s'il saisit le **prix unitaire**, `lineAmount = arrondi(quantity × unitPrice)`. La quantité retenue est `quantityReceived` si elle est connue, sinon `quantityOrdered`. `Purchase.totalAmount = Σ lineAmount`. **[décidé 18/11]**
- **RG-M8** Retour client : la ligne reprend le prix de la vente d'origine ; `SaleReturnLine.lineAmount = arrondi(quantité retournée × SaleLine.lineAmount / SaleLine.quantity)` (donc au prorata de la remise de ligne). `SaleReturn.totalAmount = Σ lignes − part de la remise globale`, cette part étant `arrondi(Sale.discountAmount × Σ lignes retournées / Σ lineAmount de la vente)`. **[décidé 18/11]**
- **RG-M9** Tous les contrôles de somme sont des **égalités exactes** sur des entiers : écart de caisse (`difference = countedAmount − theoreticalAmount`), solde du coffre, équilibre `Σ debit = Σ credit`, reste dû d'un crédit. **[décidé 18/11]**
- **RG-M10** Prêt : intérêts et échéances sont des entiers ; la somme des `principalAmount` d'un échéancier est égale à `loanPrincipal` (le dernier terme absorbe l'écart d'arrondi). `CapitalInjection.interestRate` reste un taux (`double`). **[décidé 18/11]**
- **RG-M11** **Précision des quantités et chemin monétaire entier.** `quantity` est borné à **3 décimales** (le millième : g, ml, mm) ; unité `PIECE` = entier. Tout montant calculé à partir d'un **prix** (`unitPrice`, entier Ariary) se fait en **arithmétique entière** via les millièmes : `quantityMilli = quantity × 1000`, puis `arrondi(quantity × unitPrice) = divHalfUp(quantityMilli × unitPrice, 1000)` — aucun flottant, donc résultat identique sur mobile (`Long`) et serveur (`int`) ; s'applique à RG-M3 et RG-M8. Le chemin **coût** (RG-M6, `unitCost` = CMUP `double`) garde le calcul flottant arrondi half-up (tolérance 1e-6, non exact). Le `double` de `quantity` en base reste pour le stockage / l'affichage. Spec et vecteurs de test : `shared/`. **[décidé 22/11]**

### 12.12 Points restants — à traiter avant l'étape concernée

Aucun ne bloque le schéma de base de données. Chacun doit être réglé **avant l'étape** indiquée.

| # | Point | Bloque quoi | À régler avant |
|---|---|---|---|
| A | **Comptabilité : coût des ventes avec le CMUP.** Le tableau d'écritures du §12.9 (hérité du legacy) part d'achats passés en charge (607) et d'une variation de stock (6037 / 37). Avec le CMUP, il faut choisir la méthode : stock permanent (sortie de stock à chaque vente) ou variation de stock périodique. Les numéros de comptes sont à faire valider par un comptable malgache. | Seulement le module comptable (`GlEntry`, `GlAccountTransactionTypeParameters`). Rien ne se perd : `SaleLine.unitCost` conserve le coût de chaque vente, les écritures pourront être générées plus tard, même sur des ventes passées. | La construction du module comptabilité |
| B | ~~**Matrice « qui peut faire quoi ».**~~ **Tranché le 10/12** : rôles définis par le propriétaire, chacun = un ensemble de privilèges (§2, RG-X6). Ancien énoncé : les rôles existent (`Role` / `UserRole`) mais leurs droits ne sont pas définis. Actions à décider par rôle : valider une remise au-delà du seuil (RG-V7), annuler une vente (RG-V8), approuver un retour (RG-V9), approuver une dépense (RG-D3), valider un inventaire (RG-S6), valider une réception d'achat (RG-A3), ouvrir / clôturer une caisse (RG-C1), gérer le coffre (RG-C3, RG-C5), clôturer une période comptable (RG-K4), modifier les paramètres `CompanySetting` (dont `SYNC_CONFLICT_POLICY`). | Le code des permissions et les écrans qui dépendent du rôle. Pas le schéma. | Le premier sprint qui touche l'authentification |
| C | **Règles reprises du legacy, « à confirmer »** (22 règles marquées **[legacy]**) : RG-X2, X6 · P2, P3, P5, P7 · L4 · S6, S7 · A5, A7 · V1, V3, V8, V9, V10, V11 · C4, C5 · D6 · K3, K6, plus le tableau d'écritures du §12.9. | Rien : ce sont des hypothèses de travail. Le risque est de coder une règle que vous ne souhaitez pas. | Chaque module, juste avant son implémentation (validation par oui / non) |
| D | **Journaux techniques (`AuditLog`, `BusinessEventLog`, `SyncLog`) propres à chaque base** : hypothèse du protocole de synchro, jamais discutée (§11). | Le protocole de synchro (liste des tables envoyées). | La construction de la synchro |
| E | **Mineurs du §10** : faute de frappe `ProductParameters.retailPrice_max_prince`, placeholder `Company.signature`, PK sans `autoincrement`, colonnes nullables à reconsidérer. | Rien. | La génération des modèles Django / Room |

---

## 13. API du backend **[proposé]**

Toutes les routes sont préfixées par `/api/v1` et protégées par un jeton JWT, sauf la connexion et `/health`. Chaque route appelle un **service** Django : la même règle s'exécute que la donnée arrive par l'API REST (backoffice, en ligne) ou par la synchro (mobile, hors ligne).

### 13.1 Conventions

- **Deux canaux d'écriture.** Le **mobile** écrit uniquement via `/sync/push` : les documents créés hors ligne arrivent déjà dans leur état final (ex. une vente `booked`) et le serveur rejoue les contrôles. Le **backoffice** utilise les routes REST ci-dessous, en ligne. Le mobile peut aussi lire certaines routes REST quand il a du réseau (encours client, rapports).
- **Identifiants** : les routes acceptent l'`id` serveur ou l'`uuid` (`/sales/{id}` ou `/sales/uuid:{uuid}`).
- **Transitions métier** : une action = `POST /{ressource}/{id}/{action}` (`pay`, `deliver`, `receive`, `validate`, `close`…). Aucune route ne modifie directement un statut par `PATCH`.
- **Ledgers** : pas de `PUT` / `PATCH` / `DELETE` sur `StockMovement`, `CashOperation`, `CoffreOperation`, `GlEntryLine` (RG-X3). Une correction = un mouvement inverse.
- **Suppression** : `DELETE` sur un référentiel = suppression logique (`isDeleted = 1`). Un document validé ne se supprime pas, il s'annule (`/cancel`).
- **Liste** : pagination `?page=&pageSize=` (défaut 50, max 500), tri `?ordering=`, filtres par paramètres nommés, recherche `?search=`.
- **Format** : JSON, noms de champs identiques au MCD (camelCase), montants entiers, quantités décimales, horodatages ISO 8601 UTC, dates `AAAA-MM-JJ`.
- **Erreurs** : `{"code": "STOCK_NEGATIVE", "rule": "RG-S3", "message": "...", "details": {...}}`. HTTP 400 (saisie invalide), 401 (non connecté), 403 (droit insuffisant), 404, 409 (conflit de version ou d'unicité), 422 (règle métier refusée).
- **Idempotence** : toute création accepte un `uuid` fourni par le client ; un second envoi du même `uuid` renvoie la ressource existante (HTTP 200 au lieu de 201).
- **Concurrence** : les modifications de référentiels et de documents envoient l'`updatedAt` lu ; s'il a changé, réponse 409 (même principe que la synchro).
- **Accès** (colonne des tableaux, d'après l'ancienne matrice — c'est désormais le **privilège** de chaque action qui fait foi, et ces abréviations désignent les rôles de départ qui l'ont) : `PRO` propriétaire, `GER` gérant, `CAI` caissier, `VEN` vendeur, `DEP` agent dépôt, `APP` agent d'approvisionnement, `tous` = tout utilisateur connecté. Les données sont toujours filtrées par la société de l'utilisateur, et par son point de vente pour `VEN` / `CAI` (RG-X6).

### 13.2 Authentification et appareils

| Méthode | Route | Rôle | Accès | Règles |
|---|---|---|---|---|
| POST | `/auth/token` | Connexion (identifiant, mot de passe, `deviceId`) → jeton d'accès + jeton de renouvellement | public | |
| POST | `/auth/token/refresh` | Renouveler le jeton d'accès | tous | |
| POST | `/auth/logout` | Révoquer le jeton de renouvellement | tous | |
| GET | `/auth/me` | Utilisateur courant : société, rôles, **privilèges**, `mustChangePassword`, points de vente et dépôts autorisés, paramètres | tous | RG-X6 |
| PUT | `/auth/me/password` | Changer son mot de passe (lève l'obligation de changement) | tous | |
| GET, POST | `/auth/activate` | Lien d'invitation : vérifier `?uid=&token=` / activer le compte `{uid, token, password}` (usage unique, 48 h) | public | |
| POST | `/auth/password/forgot` | Mot de passe oublié `{email}` → toujours 200 `{status:"ok"}` ; lien par email si le compte existe ; 429 si trop de demandes | public | RG-X15 |
| GET, POST | `/auth/password/reset` | Lien « mot de passe oublié » : vérifier `?uid=&token=` / poser `{uid, token, password}` (usage unique, 2 h) | public | RG-X15 |
| POST | `/auth/signup` | Inscription gratuite d'une entreprise `{companyName, firstName, lastName, email, phone, legalStatus}` + `FORMAL` : `{nif, stat, address, legalForm, rcsNumber?}` ou `INFORMAL` : `{cinNumber, cinIssueDate, birthDate, birthPlace, activityAddress}` (RG-X16) → 201 `{status:"pending", email, emailSent}` ; lien d'activation par email ; 409 si l'email a déjà un compte actif ; 429 si trop de tentatives | public | RG-X14 |
| PUT | `/users/{id}/pin` | Définir le code PIN d'un gérant ; le mobile ne reçoit qu'un hash | PRO | RG-V7 |
| GET | `/devices` | Appareils enregistrés et date de dernière synchro | PRO, GER | RG-X8 |
| POST | `/devices` | Enregistrer l'appareil d'un point de vente ; refusé si le point de vente en a déjà un actif | PRO | RG-X8 |
| POST | `/devices/{id}/revoke` | Révoquer un appareil (perdu, remplacé) | PRO | RG-X8 |

### 13.3 Socle : société, utilisateurs, rôles, paramètres

| Méthode | Route | Rôle | Accès | Règles |
|---|---|---|---|---|
| GET, PUT | `/company` | Lire / modifier la société courante | PRO | |
| GET, POST | `/users` | Lister / **créer** un utilisateur `{email, firstName, lastName, phone, jobTitle, note, roleIds[], password?}` : sans `password`, email d'activation envoyé ; avec `password`, mot de passe provisoire à changer à la 1re connexion (aucun email) | `user.manage` | |
| GET, PATCH, DELETE | `/users/{id}` | Lire / modifier la fiche `{firstName, lastName, phone, jobTitle, note, email}` et `{isActive, password}` / désactiver ; changer l'email change l'identifiant ; un mot de passe posé par l'administrateur devra être changé ; requête refusée = rien d'enregistré | `user.manage` | RG-X2 |
| POST | `/users/{id}/invite` | Renvoyer l'invitation (les liens précédents ne valent plus) | `user.manage` | |
| PUT | `/users/{id}/places` | Remplacer les lieux affectés | `user.manage` | RG-X6 |
| POST | `/users/{id}/roles` | Attribuer un rôle `{roleId}` (pas d'escalade) | `user.manage` | RG-X6 |
| DELETE | `/users/{id}/roles/{roleId}` | Retirer un rôle | `user.manage` | RG-X6 |
| GET | `/privileges` | Catalogue des privilèges `{code, module, label}` | tous | RG-X6 |
| GET, POST | `/roles` | Lister les rôles de la société (tous) / créer `{name, description, privileges[]}` | `user.manage` | RG-X6 |
| GET, PATCH, DELETE | `/roles/{id}` | Lire / modifier / supprimer un rôle (ni le rôle système, ni un rôle attribué) | `user.manage` | RG-X6 |
| GET | `/settings` | Paramètres de la société (`CompanySetting`) | tous | RG-X11 |
| PUT | `/settings/{key}` | Modifier un paramètre | PRO | RG-X11 |
| GET | `/audit-logs` | Journal d'audit (`?tableName=&rowId=&userId=&from=&to=`) | PRO | RG-X4 |
| GET | `/business-events` | Évènements métier (`?eventType=&entityType=&entityId=`) | PRO, GER | RG-X4 |

### 13.4 Catalogue

| Méthode | Route | Rôle | Accès | Règles |
|---|---|---|---|---|
| GET, POST | `/product-types` | Lister (arbre) / créer une catégorie | tous / PRO, GER | RG-P3 |
| GET, PATCH, DELETE | `/product-types/{id}` | Lire / modifier / supprimer une catégorie (refusé si elle contient des produits ou crée un cycle) | tous / PRO, GER | RG-P3 |
| GET, POST | `/products` | Lister (`?search=&productTypeId=&barcode=&belowMinStock=`) / créer un produit **avec son prix** (`prices: {initPrice, retailSalesAmount, retailPriceMax, wholesalePrice}`) | tous / `catalog.manage` | RG-P1, P4, P9 |
| GET, PATCH, DELETE | `/products/{id}` | Lire / modifier / désactiver un produit (jamais supprimé physiquement) | tous / PRO, GER | RG-P2, P4 |
| GET | `/products/by-barcode/{barcode}` | Retrouver un produit par code-barres | tous | RG-P4 |
| PUT, GET | `/products/{id}/photo` | Envoyer / lire la photo (fichier nommé d'après l'`uuid`) | PRO, GER / tous | RG-P8 |
| GET, POST | `/products/{id}/prices` | Historique des versions (`current` = en vigueur) / nouveau prix daté (`effectiveDate` ≥ aujourd'hui) qui clôt la version en cours ; `/product-parameters` est en **lecture seule** | tous / `catalog.manage` | RG-P6, P7, P9 |
| GET | `/products/{id}/current-price` | Prix détail et gros en vigueur à une date (`?date=`) | tous | RG-P6 |

### 13.5 Lieux

| Méthode | Route | Rôle | Accès | Règles |
|---|---|---|---|---|
| GET, POST | `/storages` | Lister (`?level=&parentId=`) / créer un dépôt | tous / PRO | RG-L2, L3 |
| GET, PATCH, DELETE | `/storages/{id}` | Lire / modifier / désactiver un dépôt (refusé s'il alimente un point de vente actif) | tous / PRO | RG-L3, L4 |
| GET | `/storages/tree` | Hiérarchie complète des dépôts | tous | RG-L3 |
| GET, POST | `/stores` | Lister / créer un point de vente | tous / PRO | RG-L1 |
| GET, PATCH, DELETE | `/stores/{id}` | Lire / modifier / désactiver un point de vente | tous / PRO | RG-L1 |

### 13.6 Stock

| Méthode | Route | Rôle | Accès | Règles |
|---|---|---|---|---|
| GET | `/stocks` | Stock courant et CMUP (`?storageId=&productId=&belowMinStock=`) | tous | RG-S1, S9 |
| GET | `/stocks/valuation` | Stock valorisé au CMUP par dépôt (`?storageId=&date=`) | PRO, GER | RG-S9 |
| GET | `/stock-movements` | Historique (`?storageId=&productId=&type=&sourceType=&from=&to=`) | PRO, GER, DEP | RG-S1 |
| POST | `/stock-movements/opening` | Stock initial avec coût (`IN`, `OPENING`) | PRO, GER | RG-S9 |
| POST | `/stock-movements/adjustments` | Ajustement manuel `ADJUST_IN` / `ADJUST_OUT` avec motif obligatoire | PRO, GER | RG-S3, S7 |
| GET, POST | `/transfers` | Lister (`?status=`, visibles si source **ou** destination affectée) / créer un transfert `PREPARATION` (`sourceStorageId`, `destinationStorageId`, `lines: [{productId, quantity}]`, `note`) | `transfer.send` | RG-S4, S10 |
| GET, PUT | `/transfers/{id}` | Lire / remplacer les lignes d'un transfert en préparation | `transfer.send` | RG-S10 |
| POST | `/transfers/{id}/send` | `PREPARATION` → `SENT` : sorties au dépôt source (CMUP figé), référence `TR-` | `transfer.send` | RG-S3, S10 |
| POST | `/transfers/{id}/receive` | `SENT` → `RECEIVED` (`receivedQuantities: {lineId: qté}`, `lossReason` si écart) | `transfer.receive` | RG-S7, S10 |
| POST | `/transfers/{id}/cancel` | Annuler un transfert en préparation (`reason`) | `transfer.send` | RG-S10 |
| GET, POST | `/stock-counts` | Lister / démarrer un inventaire (un seul `DRAFT` par dépôt) | PRO, GER, DEP | RG-S6 |
| GET | `/stock-counts/{id}` | Inventaire et ses lignes | PRO, GER, DEP | |
| PUT | `/stock-counts/{id}/lines` | Saisir ou corriger les quantités comptées (`DRAFT` seulement) | PRO, GER, DEP | RG-S6 |
| POST | `/stock-counts/{id}/validate` | Valider : relit le stock théorique et génère les ajustements | PRO, GER | RG-S6 |
| POST | `/stock-counts/{id}/cancel` | Annuler un inventaire `DRAFT` | PRO, GER | |
| GET, POST | `/replenishments` | Lister / créer une demande de réappro | PRO, GER, DEP | RG-S8 |
| GET, PUT | `/replenishments/{id}` | Lire / modifier une demande `DRAFT` | PRO, GER, DEP | |
| POST | `/replenishments/{id}/submit` | `DRAFT` → `REQUESTED` (+ notification au dépôt fournisseur) | PRO, GER, DEP | RG-S8 |
| POST | `/replenishments/{id}/approve` | Approuver avec les quantités accordées (≤ stock disponible) | PRO, GER | RG-S8 |
| POST | `/replenishments/{id}/reject` | Refuser | PRO, GER | |
| POST | `/replenishments/{id}/fulfill` | Créer le transfert `PREPARATION` des quantités approuvées → `FULFILLED` (réponse : `transferId`) | PRO, GER, DEP | RG-S8, S10 |
| POST | `/replenishments/{id}/cancel` | Annuler | PRO, GER | |

### 13.7 Ventes et clients

| Méthode | Route | Rôle | Accès | Règles |
|---|---|---|---|---|
| GET, POST | `/customers` | Lister (`?search=&overdue=`) / créer un client (téléphone normalisé) | tous | RG-V11 |
| GET, PATCH, DELETE | `/customers/{id}` | Lire / modifier / désactiver un client, plafond de crédit | tous / PRO, GER | RG-V6 |
| GET | `/customers/{id}/balance` | Encours, reste dû par vente, ancienneté (0-30, 31-60, 61-90, > 90 j) | tous | RG-V10 |
| GET | `/customers/{id}/statement` | Relevé : ventes, retours, avoirs, remboursements | PRO, GER, CAI | RG-V10 |
| GET, POST | `/sales` | Lister (`?storeId=&status=&customerId=&from=&to=`) / créer une vente `init` | tous / PRO, GER, CAI, VEN | RG-V1, V2, V3 |
| GET | `/sales/{id}` | Vente, lignes, paiements, retours | tous | |
| PUT | `/sales/{id}` | Modifier lignes et remises (statut `init` seulement) | PRO, GER, CAI, VEN | RG-V1, V7, M3, M4 |
| POST | `/sales/{id}/pay` | Encaisser : session ouverte, `paymentType`, `paidAmount`, validation de remise ; attribue la référence | PRO, GER, CAI | RG-V4, V6, V7, V13, X10 |
| POST | `/sales/{id}/deliver` | Livrer : sortie de stock au CMUP → `booked` | PRO, GER, DEP | RG-V5, S3, V12 |
| POST | `/sales/{id}/cancel` | Annuler avec motif : stock remis, caisse remboursée | PRO, GER | RG-V8 |
| GET, POST | `/sale-returns` | Lister / créer un retour (`DRAFT`) sur une vente | PRO, GER, CAI | RG-V9, M8 |
| GET | `/sale-returns/{id}` | Retour et ses lignes | PRO, GER, CAI | |
| POST | `/sale-returns/{id}/validate` | Valider : stock remis, remboursement ou avoir | PRO, GER | RG-V9 |
| POST | `/sale-returns/{id}/cancel` | Annuler un retour `DRAFT` | PRO, GER | |
| GET, POST | `/credit-repayments` | Lister / enregistrer un remboursement client (imputé de la plus ancienne vente à la plus récente) | PRO, GER, CAI | RG-V10 |

### 13.8 Achats et fournisseurs

| Méthode | Route | Rôle | Accès | Règles |
|---|---|---|---|---|
| GET, POST | `/suppliers` | Lister / créer un fournisseur | PRO, GER, APP | |
| GET, PATCH, DELETE | `/suppliers/{id}` | Lire / modifier / désactiver un fournisseur | PRO, GER, APP | |
| GET | `/suppliers/{id}/balance` | Dette fournisseur par achat | PRO, GER, APP | RG-A6 |
| GET, POST | `/purchases` | Lister (`?supplierId=&storageId=&status=`) / créer une commande `DRAFT` | PRO, GER, APP | RG-A1 |
| GET | `/purchases/{id}` | Commande, lignes, paiements, retours | PRO, GER, APP, DEP | |
| PUT | `/purchases/{id}` | Modifier lignes et prix (`DRAFT` seulement) | PRO, GER, APP | RG-A5, M7 |
| POST | `/purchases/{id}/order` | `DRAFT` → `ORDERED` | PRO, GER, APP | RG-A1 |
| POST | `/purchases/{id}/mark-purchased` | → `PURCHASED` | PRO, GER, APP | RG-A1 |
| POST | `/purchases/{id}/label` | → `LABELED` | PRO, GER, APP | RG-A1 |
| POST | `/purchases/{id}/deliver` | → `DELIVERED` | PRO, GER, APP | RG-A1 |
| POST | `/purchases/{id}/receive` | Réception avec `quantityReceived` par ligne : entrée en stock, CMUP → `RECEIVED` | PRO, GER, DEP | RG-A2, A3, A4, S9 |
| POST | `/purchases/{id}/cancel` | Annuler (tant que rien n'est reçu) | PRO, GER | RG-A5 |
| GET, POST | `/purchases/{id}/payments` | Lister / enregistrer un paiement ou un acompte (≤ reste à payer) | PRO, GER / PRO | RG-A6 |
| GET, POST | `/purchase-returns` | Lister / créer un retour fournisseur | PRO, GER, APP | RG-A7 |
| GET | `/purchase-returns/{id}` | Retour et ses lignes | PRO, GER, APP | |
| POST | `/purchase-returns/{id}/validate` | Valider : sortie de stock, dette diminuée | PRO, GER | RG-A7 |
| POST | `/purchase-returns/{id}/cancel` | Annuler un retour `DRAFT` | PRO, GER | |

### 13.9 Caisse, coffre et trésorerie

| Méthode | Route | Rôle | Accès | Règles |
|---|---|---|---|---|
| GET, POST | `/cash-registers` | Lister / créer une caisse | tous / PRO | |
| GET, PATCH, DELETE | `/cash-registers/{id}` | Lire / modifier / désactiver une caisse | tous / PRO | |
| GET, POST | `/cash-sessions` | Lister (`?cashRegisterId=&status=`) / ouvrir une session avec fond de caisse | PRO, GER, CAI | RG-C1, C3 |
| GET | `/cash-sessions/{id}` | Session et ses opérations | PRO, GER, CAI | |
| GET | `/cash-sessions/{id}/summary` | Solde théorique par mode, ventes rattachées, dépenses | PRO, GER, CAI | RG-C2, C4 |
| POST | `/cash-sessions/{id}/close` | Clôturer : espèces comptées, écart, reversement au coffre | PRO, GER, CAI | RG-C2, C3, C6, M9 |
| GET | `/cash-operations` | Opérations de caisse (`?cashSessionId=&sourceType=&mode=`) | PRO, GER, CAI | |
| POST | `/cash-operations` | Opération manuelle (`CASH_DROP`, `ADJUST`) avec motif | PRO, GER | RG-C5 |
| GET, POST | `/coffres` | Lister / créer un coffre | PRO | |
| GET | `/coffres/{id}/balance` | Solde par mode (espèces, mobile money, banque) | PRO, GER | RG-C5 |
| GET, POST | `/coffre-operations` | Lister / opération manuelle (dont transfert entre modes) | PRO / PRO | RG-C5 |
| POST | `/coffre-operations/{id}/reconcile` | Pointer une opération bancaire (`reconciledAt`, `bankReference`) | PRO | RG-C8 |
| GET, POST | `/capital-injections` | Lister / enregistrer un apport ou un prêt (génère l'échéancier) | PRO | RG-C7, M10 |
| GET | `/capital-injections/{id}/installments` | Échéancier du prêt | PRO | RG-C7 |
| POST | `/loan-installments/{id}/pay` | Payer une échéance (totalement ou partiellement) | PRO | RG-C7 |
| GET, POST | `/expense-categories` | Lister / créer une catégorie (compte, budget, seuil) | tous / PRO | RG-D1, D4 |
| GET, PATCH, DELETE | `/expense-categories/{id}` | Lire / modifier / désactiver une catégorie | tous / PRO | |
| GET, POST | `/expenses` | Lister (`?status=&categoryId=&from=&to=`) / saisir une dépense | PRO, GER, CAI | RG-D2, D3, D5 |
| PUT | `/expenses/{id}/proof` | Envoyer le justificatif photo | PRO, GER, CAI | RG-D5 |
| POST | `/expenses/{id}/approve` | Approuver une dépense `PENDING` : génère la sortie d'argent | PRO, GER | RG-D3 |
| POST | `/expenses/{id}/reject` | Rejeter (aucune opération) | PRO, GER | RG-D3 |
| POST | `/expenses/{id}/cancel` | Annuler avec motif : l'argent revient à sa source | PRO, GER | RG-D6 |

### 13.10 Comptabilité

| Méthode | Route | Rôle | Accès | Règles |
|---|---|---|---|---|
| GET, POST | `/gl-accounts` | Plan comptable / ajouter un sous-compte | PRO | RG-K5 |
| GET, PATCH | `/gl-accounts/{id}` | Lire / modifier un compte (comptes de base non modifiables) | PRO | RG-K5 |
| GET, POST | `/gl-transaction-types` | Types d'opération comptable | PRO | RG-K2 |
| GET, POST, PATCH | `/gl-transaction-types/{id}/parameters` | Comptes de débit / crédit d'un type | PRO | RG-K2 |
| GET | `/gl-entries` | Écritures (`?from=&to=&sourceType=&accountId=&periodId=`) | PRO | |
| GET | `/gl-entries/{id}` | Écriture et ses lignes | PRO | |
| POST | `/gl-entries` | Écriture manuelle (équilibrée, période ouverte) | PRO | RG-K1, K4 |
| POST | `/gl-entries/{id}/reverse` | Extourne d'une écriture | PRO | RG-K3, K4 |
| POST | `/gl-entries/regenerate` | Régénérer les écritures depuis les documents (`?from=&to=`) | PRO | RG-K2 |
| GET, POST | `/accounting-periods` | Lister / créer une période | PRO | RG-K4 |
| POST | `/accounting-periods/{id}/close` | Clôturer une période | PRO | RG-K4 |
| GET | `/accounting/trial-balance` | Balance (`?from=&to=`) | PRO | RG-K1 |
| GET | `/accounting/general-ledger` | Grand livre d'un compte | PRO | |
| GET | `/accounting/journal` | Journal chronologique | PRO | |

### 13.11 Notifications et rapports

| Méthode | Route | Rôle | Accès | Règles |
|---|---|---|---|---|
| GET | `/notifications` | Notifications de l'utilisateur (`?isRead=&type=`) | tous | |
| POST | `/notifications/{id}/read` | Marquer comme lue | tous | |
| POST | `/notifications/read-all` | Tout marquer comme lu | tous | |
| GET | `/reports/dashboard` | Indicateurs du jour : ventes, marge, caisse, alertes | PRO, GER | |
| GET | `/reports/sales` | Ventes par période, point de vente, produit, vendeur | PRO, GER | |
| GET | `/reports/margin` | Marge par produit et par période (coût CMUP définitif) | PRO, GER | RG-V12, M6 |
| GET | `/reports/stock` | Stock, stock valorisé, produits sous le seuil | PRO, GER, DEP | RG-S5, S9 |
| GET | `/reports/cash` | Sessions, écarts de caisse, soldes du coffre | PRO, GER | RG-C2, C6 |
| GET | `/reports/receivables` | Encours clients et ancienneté des impayés | PRO, GER | RG-V10 |
| GET | `/reports/payables` | Dettes fournisseurs | PRO, GER | RG-A6 |
| GET | `/reports/expenses` | Dépenses par catégorie et comparaison au budget | PRO, GER | RG-D4 |
| GET | `/reports/{report}/export` | Export CSV / PDF d'un rapport (`?format=`) | PRO, GER | |

### 13.12 Synchronisation, fichiers et système

| Méthode | Route | Rôle | Accès | Règles |
|---|---|---|---|---|
| POST | `/sync/push` | Envoi d'un lot `{deviceId, table, rows[]}` : lignes sans PK, FK en `uuid` ; réponse = correspondances `uuid → id`, rejets, conflits ; option `resolution` pour un renvoi après conflit | appareil enregistré | RG-X9, X12 |
| GET | `/sync/pull` | `?table=&sinceId=&sinceUpdatedAt=&limit=` : lignes, nouveau curseur, page suivante | appareil enregistré | RG-X12 |
| GET | `/sync/manifest` | Ordre des tables, tables autorisées pour l'appareil, version de schéma attendue | appareil enregistré | RG-X12 |
| GET | `/sync/status` | Dernière synchro et lignes en attente par appareil (backoffice) | PRO, GER | |
| GET | `/sync/logs` | Historique des synchros (`SyncLog`) | PRO | |
| PUT, GET | `/media/{entity}/{uuid}` | Envoyer / lire une photo ou un justificatif (`entity` = `product`, `expense`) | tous | RG-P8, D5 |
| GET | `/health` | État du service (base, stockage) | public | |
| GET | `/schema`, `/docs` | Schéma OpenAPI et documentation interactive | PRO (prod) | |

### 13.13 Points ouverts liés à l'API

- **Table des appareils** : `/devices` suppose une table serveur des appareils (identifiant, point de vente, utilisateur, statut, dernière synchro), absente du MCD. Elle permettrait d'appliquer « un appareil par point de vente » (RG-X8) et de révoquer un téléphone perdu. À ajouter au MCD si la route est retenue (table serveur seulement, non synchronisée).
- **Rôle propriétaire** : la colonne Accès utilise `PRO`, qui n'existe pas encore dans `Role.code` (`OWNER` à ajouter). Les droits dépendent du point B (§12.12).
