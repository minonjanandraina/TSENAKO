# Tsenako — Suivi des sprints (frontend web)

Source de conception : `conception/conception_front.md` (+ `NOTES_CONCEPTION.md` §13 pour le
contrat API). Le backend est **déjà fonctionnellement complet** (voir `SPRINTS.md`, 228 tests,
API REST + JWT + OpenAPI sur `/api/v1`). Le web consomme cette API **en ligne** et couvre
**toutes** les fonctionnalités, y compris vente et dépense (le mobile est un autre client).

Chaque sprint livre quelque chose qui tourne, typé depuis l'OpenAPI, avec des tests.
Emplacement du code : `web/` (à créer ; cf. structure monorepo proposée).

## ✅ Sprint 0 — Socle & client API (terminé le 2026-11-24)

Le squelette qui rend tous les sprints suivants mécaniques. Code dans `web/`.

- [x] Projet **Vite + React 18 + TypeScript (strict)**, ESLint/Prettier, alias `@/`, structure de dossiers
- [x] **Génération du client API** depuis `GET /api/v1/schema` (`npm run gen:api` → `src/types/api.ts`, versionné)
- [x] Wrapper `fetch` (`src/lib/api.ts`) : base `/api/v1`, `Authorization: Bearer`, **refresh silencieux unique sur 401**, mapping d'erreurs `{code, rule, message}` → `ApiError` + libellés i18n par `RG-*`
- [x] **Auth** : page de connexion (`/auth/token`), store de session (zustand), `GET /auth/me` → contexte, déconnexion (`/auth/logout` + blacklist)
- [x] **Routing** protégé (`ProtectedRoute`) + garde par rôle (`RoleGuard`, RG-X6), layout avec nav filtrée par rôle
- [x] Transversaux : `MoneyDisplay` (Ariary entiers), `StatusBadge`, `ErrorBanner` ; helpers `money`/`uuid` ; tableau de bord branché sur `/reports/dashboard`
- [x] i18n (français par défaut), styles de socle repris de l'identité de la maquette
- [x] Outillage de test : **Vitest + Testing Library + MSW** (5 tests verts : money + flux login) ; `npm run build` OK
- [x] Proxy Vite `/api` → `http://127.0.0.1:8000` (dev sans CORS)

**Décisions restées ouvertes** (notées) : persistance du `refresh` (jetons en mémoire au Sprint 0, perdus au rechargement — sécurité XSS à trancher) ; librairie de styles (CSS simple pour l'instant, Tailwind proposé). `MoneyInput`/`QuantityInput`/`DataTable`/toasts : au premier sprint qui en a besoin (1–2).

## ✅ Sprint 1 — Référentiels (terminé le 2026-11-26)

CRUD en ligne sur les référentiels, en appliquant toutes les conventions §13.1. Le socle est
une **couche CRUD générique** (`lib/crud.ts` → `Resource`, hooks `useList/useSave/useRemove`)
et un **écran générique** `ResourceManager` (liste paginée + recherche + modale CRUD + rôles) :
chaque référentiel devient une page déclarative (colonnes + champs).

- [x] Produits (`/products`), prix (`/product-parameters`), catégories (`/product-types`)
- [x] Photo produit via `/media/product/{uuid}` (RG-P8, upload multipart), code-barres unique
  (409 remonté comme erreur via le modèle `{code,rule,message}`)
- [x] Lieux : dépôts (`/storages`, hiérarchie via `parent`), points de vente (`/stores`, dépôt
  par défaut) — écran à onglets
- [x] Clients (`/customers`, téléphone `+261…`, plafond de crédit), fournisseurs (`/suppliers`)
- [x] Conventions transverses prouvées : **création idempotente** (`uuid` v4 client → 200 si
  existant), **409** concurrence (renvoi d'`updatedAt`), **suppression logique** (`DELETE`),
  lookup `id`/`uuid:`
- [x] Transversaux ajoutés : `DataTable`, `Modal`, `CrudForm` (piloté par schéma de champs :
  argent entier Ar / quantité ≤ 3 déc.), `Toast`/`Toaster`
- [x] Tests : **11 verts** (+6) — unités CRUD (uuid, concurrence) + parcours MSW complet sur
  Clients (liste / création + toast / 409 / suppression logique) ; `lint` + `build` OK

**Décisions / limites notées** :
- **Recherche & tri côté client** sur la page chargée : le serveur ne filtre pas encore les
  référentiels (`PageNumberPagination` fixe à 50, pas de `SearchFilter`/`OrderingFilter`).
  Pagination serveur via `?page`. À déplacer côté serveur si les volumes l'exigent.
- **Prix** : la modale produit liste l'historique et **ajoute** un prix (le serveur applique le
  prix actif) ; l'édition d'un prix passé n'est pas exposée.
- **Aperçu photo** différé (le `GET /media` exige le Bearer, non transmissible par `<img>`).

## ✅ Sprint 2 — Ventes & caisse (POS web) (terminé le 2026-11-26)

Le cœur de l'usage quotidien. Couche POS `lib/pos.ts` (ventes + sessions, écriture par **actions**
`/{id}/pay|deliver|cancel|close`, jamais par PATCH de statut) ; écrans Caisse, Ventes, Nouvelle vente.

- [x] Sessions de caisse : ouvrir (`POST /cash-sessions`), clôturer (`/{id}/close`, **écart affiché**) ;
  bouton d'ouverture désactivé si une session est déjà ouverte (RG-C1)
- [x] Écran de **vente** (`/sales/new`) : catalogue + recherche, panier (qté / remise ligne),
  remise globale, type détail/gros, client ; **total estimé** côté client, total réel = serveur ;
  case « remise exceptionnelle » (RG-V7 → `discountOverride`, visible gérant/propriétaire)
- [x] Encaisser (`/pay` : CASH/CREDIT/MIXED, acompte si mixte, rattachement à une session ouverte,
  moyen CASH/MOBILE), livrer (`/deliver`), annuler (`/cancel` motif obligatoire) — gating par rôle
- [x] Vente à crédit / plafond (RG-V6) : erreurs 422 remontées via `ErrorBanner` / toasts
- [x] Liste des ventes + détail (lignes, statut, `returnableQuantity`, Σ lignes / remise / total)
- [x] Tests : **13 verts** (+2) — flux MSW caisse (ouvrir → clôturer + écart) et vente
  (`init → paid → paid → booked`) ; `lint` + `build` OK. Validé **en live** contre le backend
  (création → encaissement CASH + session → livraison, réf `V-000002`)

**Prérequis backend ajouté** (commit séparé) : `GET /cash-registers` et `GET /coffres` (lecture),
indispensables pour choisir caisse + coffre à l'ouverture d'une session — aucune route ne les
exposait.

**Limites notées** :
- **e2e Playwright** non mis en place (couvert par les tests d'intégration MSW du flux) — à ajouter
  quand l'outillage e2e sera installé.
- **Prix du panier** = estimation depuis `product-parameters` actifs (le serveur fige le prix réel) ;
  pas de recalcul live du contrôle de remise (le serveur tranche au `POST /sales`).

## ✅ Sprint 3 — Retours / avoirs & encours client (terminé le 2026-11-26)

- [x] Retours (`/sale-returns`) : choix d'une **vente livrée** (statut `booked`), lignes bornées à
  `returnableQuantity`, motif obligatoire, `refundMode` CASH/MOBILE_MONEY/CREDIT_NOTE (session
  ouverte requise pour un remboursement caisse) ; montants au prorata **affichés par le serveur**
  (RG-M8) ; liste + `POST /{id}/validate` (création CAI/GER/PRO, validation GER/PRO)
- [x] Encours & relevé client (`/reports/receivables`) : total dû, **ancienneté** (0–30 / 31–60 /
  61–90 / +90 j) en tuiles, tableau par client
- [x] Remboursement de crédit (`POST /credit-repayments`) : encaissement en caisse depuis le relevé,
  encours réduit (RG-V10)
- [x] Tests : **16 verts** (+3) — création d'un avoir CREDIT_NOTE (lignes ≤ retournable),
  validation d'un brouillon, encours + remboursement ; `lint` + `build` OK. Validé **en live**
  (retour prorata serveur 2800, `AV-000002`, `returnableQuantity` 2→1)

**Note** : le mode `MOBILE` du plan correspond à `MOBILE_MONEY` côté serveur. Le relevé par client
détaillé (lignes de ventes/paiements) n'est pas exposé par l'API (seul l'agrégat `receivables`) —
différé si besoin.

## ✅ Sprint 4 — Achats & fournisseurs (terminé le 2026-11-26)

Couche `lib/purchases.ts` (document à statut, écriture par actions) + écrans Achats et Dettes fournisseurs.

- [x] Création d'achat (`/purchases`) : fournisseur + dépôt + lignes (produit, qté, **prix unitaire** ;
  montant calculé serveur RG-M7) ; cycle `advance` (DRAFT→ORDERED→PURCHASED→LABELED→DELIVERED),
  `receive` (modale par ligne, qté reçue ≠ commandée possible RG-A4 → **entrée en stock** au CMUP),
  `cancel` (motif, interdit après réception RG-A5)
- [x] Paiement fournisseur (`/purchases/{id}/pay`, depuis le **coffre**, moyen CASH/MOBILE/BANK) ;
  reste à payer et garde de solde coffre vérifiés serveur (RG-A6/C5) ; dettes `GET /reports/payables`
  (écran Dettes fournisseurs, agrégat par fournisseur)
- [x] **Retours fournisseur : différé** — le service existe côté serveur mais **aucune route REST**
  ne l'expose (pas de `/purchase-returns`). À exposer d'abord côté backend.
- [x] Gating par rôle : achat/avancer/payer APP/GER/PRO, réception DEP/GER/PRO, annulation GER/PRO
- [x] Tests : **18 verts** (+2) — création d'achat (ligne prix unitaire) et réception (qté par défaut
  = commandée) ; `lint` + `build` OK. Cycle validé **en live** (créer → avancer ×4 → réceptionner →
  payer après apport → `payables` 7000 → 0)

**Note** : le reste à payer par achat n'est pas dans le payload `/purchases` (ni paiements imbriqués) ;
l'écran affiche le total de l'achat, le serveur valide le montant ≤ reste dû.

## ✅ Évolution — Parcours vente (2026-12-07)

- [x] Vente enregistrée en `init` (« Enregistrer ») puis **modifiable** tant qu'elle n'est pas encaissée :
  écran de saisie réutilisé sur `/sales/:id/edit` → `PUT /sales/{id}` (route §13.6 **ajoutée côté serveur**,
  `init` seulement, lignes remplacées, montants recalculés RG-V1/V7/M3/M4)
- [x] Liste des ventes cliquable → **détail** `/sales/:id` : Encaisser / Modifier (init), Livrer (payée),
  Annuler (GER/PRO)
- [x] Section **Retours / avoirs** dans le détail dès l'encaissement ; action **Retour** (liste et détail)
  uniquement sur vente livrée (RG-V9), dialogue de retour pré-rempli avec la vente
- [x] Tests : parcours liste → détail → encaisser → livrer → retour, modification (PUT), action Retour

## ✅ Sprint 5 — Stock & inventaire (terminé le 2026-12-07)

Couche `lib/stock.ts` (le stock n'est jamais écrit directement : ajustement / transfert / ouverture créent
des mouvements ; inventaire et réappro sont des documents à statut pilotés par actions) + écrans Stock,
Inventaires, Réappro (nav filtrée DEP/GER/PRO).

- [x] Stock courant valorisé au CMUP (`/reports/stock` : valorisation totale, nb sous le seuil) ; onglet
  mouvements (`/stock-movements`, ledger en lecture)
- [x] Ajustements (sens + **motif obligatoire** RG-S7), transferts entre dépôts, stock d'ouverture (coût unitaire)
- [x] Inventaires (`/stock-counts` : création lignes comptées, détail théorique/compté/écart, `validate`/`cancel`) ;
  réappro (`/replenishments` : demande → `submit` → `approve` (qtés approuvées) / `reject` (motif) → `fulfill`)
- [x] Alertes stock bas : badge « seuil » par ligne + filtre **« Sous le seuil uniquement »** porté par l'URL
  (`/stock?low=1`, tuile cliquable) — cible prête pour le lien des notifications (centre de notifications : Sprint 7)
- [x] Tests : **25 verts** (+5 sur le sprint) — ajustement, inventaire (créer / valider), filtre seuil via URL,
  cycle réappro complet ; `lint` + `build` OK

## ✅ Sprint 6 — Dépenses, trésorerie & comptabilité (terminé le 2026-12-07)

Couches `lib/treasury.ts` et `lib/accounting.ts` + écrans Dépenses, Catégories de dépense, Trésorerie,
Comptabilité (nav : Dépenses CAI/GER/PRO, Trésorerie et Comptabilité GER/PRO).

- [x] Dépenses (`/expenses`) : saisie caisse / coffre / hors caisse (RG-D2), moyen, date, libellé ;
  filtre Toutes / À valider / Validées ; validation `PENDING` (`/{id}/approve`, choix session ou coffre, RG-D3)
- [x] Justificatif (RG-D5) : exigé côté client à partir de `EXPENSE_PROOF_MIN_AMOUNT` ; **uuid client** →
  `justificationPhoto = expense/{uuid}` à la création puis envoi `PUT /media/expense/{uuid}` ; consultation
  (fichier authentifié, `api.blob`) et « Joindre / Remplacer » depuis la liste
- [x] Catégories de dépense (`/expense-categories`, écriture PRO) : compte de charge classe 6, budget, seuil
- [x] Trésorerie (`/reports/cash`) : soldes coffre par mode (espèces / mobile / banque) + total, écarts des
  sessions ; apports (`/capital-injections`, PRO) fonds propre ou prêt (durée + 1re échéance, RG-C7/M10)
- [x] Comptabilité en lecture : balance avec filtre de dates et **contrôle Σdébit = Σcrédit** (RG-K1),
  journal (lignes par écriture, comptes résolus), plan de comptes (recherche), périodes (ouvrir / clôturer
  avec confirmation, OWNER, RG-K4)
- [x] **Backend complété** (manques face à §13) : route `/expense-categories` ; `GET /expenses` filtrable
  (`status`, `categoryId`, `from`, `to`) ; `POST /expenses` idempotent par `uuid` fourni ; l'envoi d'un
  justificatif rattache le fichier à la dépense ; création d'apport **atomique** (un prêt incomplet ne
  laisse plus d'apport orphelin). Serveur : **239 tests verts** (+4)
- [x] Tests web : **30 verts** (+5) — dépense avec justificatif (refus sans, puis envoi après création),
  validation d'une dépense, soldes + apport, refus d'un prêt incomplet, balance équilibrée + clôture de
  période ; `lint` + `build` OK

## ✅ Sprint 7 — Tableau de bord, rapports & notifications (terminé le 2026-12-08)

Couches `lib/reports.ts` et `lib/notifications.ts` + écrans Rapports et Notifications, cloche dans la
barre du haut. Tous les agrégats viennent du serveur : le web affiche et exporte, il n'additionne rien.

- [x] Tableau de bord (`/reports/dashboard`) : choix du jour, tuiles cliquables vers le détail (ventes et
  marge → rapports, caisse, coffre → trésorerie, stock bas → `/stock?low=1`, non lues → notifications) ;
  les rôles sans droit (vendeur, caissier, dépôt…) voient un accueil + leurs notifications, sans 403
- [x] Rapports (`/reports?r=…`, onglet porté par l'URL) : ventes (par PDV, **vendeur**, produit), marge,
  stock valorisé, caisse, encours clients (ancienneté), dettes fournisseurs, dépenses / budget ; seuls les
  filtres acceptés par le rapport sont proposés et envoyés ; **export CSV** avec les mêmes filtres
  (`api.blob` accepte désormais des paramètres)
- [x] Centre de notifications (`/notifications`, tous rôles) : non lues / toutes, filtre par type, marquer lue,
  tout marquer lu ; « Ouvrir » marque lue et mène à l'écran concerné (stock bas, dépense à valider →
  `/expenses?status=PENDING` désormais porté par l'URL, réappro, trésorerie). Cloche avec compteur
  (rafraîchi toutes les 60 s ; le web reste en ligne, pas de push)
- [x] **Backend complété** (écarts face à §13.1/§13.11) : `/reports/sales` en **camelCase** (`storeId`… au
  lieu de `store_id`) avec libellés + ventilation **`bySeller`** ; `/reports/margin` filtrable par `storeId`
  et libellé produit ; `/reports/stock` avec libellés produit/dépôt (export lisible) ; export CSV du rapport
  **`cash`** ; compteur de non lues du tableau de bord aligné sur le périmètre de `GET /notifications`
  (diffusion + destinataire, plus toute la société). Serveur : **242 tests verts** (+3)
- [x] Tests web : **38 verts** (+8) — tuiles et navigation, rôle sans droit, rapport ventes + filtres +
  export, changement d'onglet et filtres par rapport, cloche, marquer lu / tout lu, « Ouvrir »,
  filtre dépenses par URL ; `lint` + `build` OK

**Points restés ouverts** : export **PDF** (le serveur ne fait que CSV, conception §8) ; pas de filtre
« vendeur » dans l'écran (la liste des utilisateurs arrive avec l'administration, Sprint 8) ; l'ancienneté
des encours reste approximée sur la plus ancienne vente à crédit du client (comportement serveur inchangé).

## ✅ Sprint 8 — Administration & finitions (terminé le 2026-12-08)

Couche `lib/admin.ts` + écran Administration (`/admin?tab=…`) : Société, Utilisateurs, Paramètres
(propriétaire) et Appareils & synchro (propriétaire et gérant, gérant en lecture seule).

- [x] Société (`GET/PUT /company`, contexte rechargé : le nom s'affiche en haut) ; utilisateurs : création
  (identifiant, mot de passe ≥ 8, rôles), ajout / retrait de rôle, nouveau mot de passe, désactivation
  avec confirmation et réactivation ; on ne peut ni se retirer le rôle propriétaire ni se désactiver
- [x] Paramètres (RG-X11) : saisie typée des 4 clés connues (remise %, seuil justificatif en Ar, politique
  de conflit, photo obligatoire), valeur par défaut signalée, clés inconnues éditables en texte ; contexte
  de session rechargé après enregistrement (les écrans lisent les paramètres dans `/auth/me`)
- [x] Appareils (RG-X8) : liste + dernier échange de synchro (`/sync/status`), enregistrement sur un PDV
  libre avec **clé affichée une seule fois**, révocation avec confirmation
- [x] Accessibilité / tablette : lien d'évitement, focus visible, cibles tactiles ≥ 40 px, menu latéral
  escamotable sous 860 px, tableaux défilants, `Modal` avec focus initial / piégé / restitué,
  `ConfirmDialog` mutualisé, badges de statut colorés par sens, page 404, **sélecteur du point de vente
  actif** (§5.1, jamais livré jusqu'ici ; utilisé par le POS)
- [x] **Durcissement** :
  - refresh silencieux **unique** (les 401 simultanés partagent une seule tentative) et conservation du
    `refresh` **tourné** par le serveur (`ROTATE` + `BLACKLIST`) — avant, la 2e expiration déconnectait
    l'utilisateur, et des 401 simultanés aussi ;
  - erreurs lisibles par statut (401/403/404/409/422/5xx), réseau coupé, corps non JSON (502 de proxy) ;
    message précis du serveur affiché pour les refus explicites (`LAST_OWNER`, `SELF_LOCKOUT`…) ;
  - retour à la page demandée après reconnexion (chemins internes uniquement) ; refus d'identifiants en
    français ; aucun `console.*` ni jeton journalisé, jetons toujours en mémoire seulement
- [x] **Backend complété / sécurisé** :
  - **`/devices` était ouvert sans authentification** (liste de tous les appareils de toutes les sociétés,
    enregistrement anonyme renvoyant une clé de synchro) : désormais lecture PRO/GER et enregistrement
    PRO, limités à la société, PDV obligatoire, renvoi idempotent (200) ; **`POST /devices/{id}/revoke`** ;
    nouvelle clé à la réactivation d'un appareil révoqué (un téléphone perdu ne récupère pas l'ancienne) ;
  - `/sync/logs` limité à l'historique de l'appareil appelant (il listait celui de tous les appareils) ;
  - `GET /users` réservé au propriétaire (§13.3) ; `GET/PATCH/DELETE /users/{id}` (désactivation RG-X2,
    nouveau mot de passe) ; `DELETE /users/{id}/roles/{roleId}` en **suppression logique** (`isDeleted`,
    désormais ignoré par `role_codes()`) ; garde « dernier propriétaire actif » et anti auto-verrouillage ;
  - `PUT /settings/{key}` valide les clés connues et refuse une valeur vide (`INVALID_SETTING`).
  Serveur : **258 tests verts** (+16 nets ; 2 tests d'appareil déplacés vers `api/tests/test_admin.py`)
- [x] Tests web : **51 verts** (+13) — utilisateurs (création, retrait de rôle, désactivation, 422 serveur),
  paramètres, appareils (clé unique, PDV libres, révocation, gérant en lecture), société, refresh unique +
  rotation, refresh refusé, réseau coupé, 502 non JSON, 409/422, retour après reconnexion ; `lint` + `build` OK

**Points restés ouverts** :
- **PIN gérant** (`PUT /users/{id}/pin`, RG-V7) : non livré — le mécanisme de validation de remise
  (hash envoyé au mobile, vérification) dépend de la matrice de droits (§12.12 point B), toujours ouverte.
- **Persistance du `refresh`** (conception §8) : toujours en mémoire (session perdue au rechargement).
- **e2e Playwright** sur « vente → encaisser → livrer » (conception §7) : non mis en place.
- Filtre « vendeur » des rapports : `GET /users` étant réservé au propriétaire, le gérant n'a pas la liste ;
  la ventilation `bySeller` reste disponible.
- `/audit-logs`, `/business-events` (§13.3) : pas d'écran.

## ✅ Évolution — Affectation des utilisateurs aux lieux (RG-X6, 2026-12-08)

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

## ✅ Achat : prix pré-rempli depuis le paramétrage produit (21/12)

- [x] Prix unitaire d'une ligne d'achat = **prix d'achat de référence** (`initPrice`) de la version de prix en vigueur
  (RG-P6/P9) ; à défaut CMUP du dépôt ; toujours modifiable, origine affichée sous la ligne
- [x] Saisie décimale du prix d'achat (double côté serveur, RG-M7) : `833,33` accepté ; prix courant partagé
  avec l'écran Produits (`lib/prices.ts`)

## ✅ Inscription gratuite d'une entreprise (2026-12-29)

- [x] Page publique `/signup` (entreprise, prénom, nom, email, téléphone, champ piège) → « vérifiez votre boîte
  mail » ; cas email non parti (renvoyer le formulaire) ; lien « Créer un compte entreprise (gratuit) » sur la
  connexion ; message 429 ; page d'activation : renvoi du lien par réinscription

## ✅ Antsenakely : nom, page de connexion, mot de passe oublié (2026-12-29)

- [x] Plateforme renommée **Antsenakely** (`lib/brand.ts`) : onglet, barre latérale, pages publiques
- [x] Connexion : panneau de présentation (accroche, 4 points forts) à côté du formulaire, empilé sur téléphone
- [x] Lien « Mot de passe oublié ? » → `/forgot-password` (demande du lien) et `/reset-password` (nouveau mot de
  passe, confirmation) ; tests `password-reset.test.tsx`

## ✅ Inscription : statut légal (2026-12-30)

- [x] `/signup` : choix « Entreprise formelle (avec NIF et STAT) » / « Activité informelle (sans NIF ni STAT) » ;
  champs NIF, STAT, forme juridique, RCS, siège — ou CIN, délivrance, naissance, lieu, adresse de l'activité ;
  seuls les champs du statut choisi sont envoyés

## Décisions transverses (front)

- **Le serveur tranche.** Le web reflète les droits et anticipe les règles, mais n'est jamais
  l'autorité : tout montant/total/écriture de référence vient de l'API ; le web n'improvise pas
  d'arithmétique monétaire.
- **Contrat généré, pas réécrit.** Les types viennent de l'OpenAPI `/api/v1/schema`.
- **Online-first.** Pas de hors-ligne ni de synchro côté web (c'est le mobile). Une coupure =
  erreur + reprise.
- **camelCase / Ariary entiers / dates ISO**, comme imposé par §13.1.
