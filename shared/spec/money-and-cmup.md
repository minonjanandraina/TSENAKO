# Spec partagée — montants, arrondis et CMUP

> Contrat de calcul **commun au serveur (Python) et au mobile (Kotlin)**. Les deux
> implémentations doivent produire des résultats **identiques** sur les vecteurs de
> `shared/fixtures/`. Source : `conception/NOTES_CONCEPTION.md` §5 et §12.11 (RG-M1…M10, RG-S9).

## 1. Montants (entiers Ariary)

- **RG-M1** Un montant d'argent est un entier d'Ariary (`bigint` / `Long`). Les quantités et les coûts unitaires (CMUP) restent des `double`. Aucun `float`/`double` pour un montant.
- **RG-M2** **Arrondi** : à l'Ariary le plus proche, **moitié vers le haut** (`0,5 → 1`), appliqué **ligne par ligne**, jamais sur le total seul.
- **RG-M3** Ligne de vente : `lineAmount = arrondi(quantity × unitPrice) − discountAmount`.
  `discountAmount` entier, `0 ≤ discountAmount ≤ arrondi(quantity × unitPrice)`.
- **RG-M4** Vente : `totalAmount = Σ lineAmount − Sale.discountAmount` ; `Sale.discountAmount` entier ≥ 0 ; `totalAmount ≥ 0`.
- **RG-M5** Pourcentage de remise (contrôle `DISCOUNT_MAX_PERCENT`) :
  `(Σ remises de ligne + remise globale) / Σ arrondi(quantity × unitPrice) × 100`.
- **RG-M6** Coût d'une ligne = `arrondi(quantity × unitCost)` ; marge = `lineAmount − coût`.
- **RG-M8** Retour client : `SaleReturnLine.lineAmount = arrondi(quantité_retournée × SaleLine.lineAmount / SaleLine.quantity)`.
- **RG-M11** **Précision des quantités et chemin monétaire entier** (décidé — voir §4).
  - `quantity` est borné à **3 décimales** (millième). Unité `PIECE` → 0 décimale. Une saisie plus fine est refusée.
  - Tout montant issu d'un **prix** (`unitPrice`, entier Ariary) se calcule en **arithmétique entière** : `quantityMilli = quantity × 1000` (entier), puis `arrondi(quantity × unitPrice) = divHalfUp(quantityMilli × unitPrice, 1000)`. Aucun flottant → résultat identique `Long` (Kotlin) / `int` (Python). S'applique à RG-M3, M8 (et au prorata des retours).
  - Le chemin **coût** (RG-M6, `unitCost` = CMUP `double`) garde le calcul flottant arrondi half-up, avec tolérance `1e-6` ; il n'est pas un invariant exact (le serveur recalcule le CMUP).

## 2. CMUP — coût moyen unitaire pondéré (RG-S9, §5)

Par **dépôt × produit**. Le CMUP (`Stock.avgCost`) est un `double`.

- **Entrée** (`IN`, `ADJUST_IN`, `OPENING`) : `unitCost` = prix d'achat (ou coût saisi).
  - Stock courant > 0 : `avgCost = (quantity × avgCost + quantityIn × unitCost) / (quantity + quantityIn)`.
  - Stock ≤ 0 : `avgCost = unitCost` (le coût d'entrée devient directement le CMUP).
- **Sortie** (`OUT`, `TRANSFER`, `ADJUST_OUT`) : `unitCost` du mouvement = `avgCost` du moment ; le CMUP **ne change pas**.
- Un **transfert** passe au CMUP du dépôt source, qui devient le coût d'entrée du dépôt destination (2 mouvements).
- **Vente** : `SaleLine.unitCost` = CMUP figé au moment de la vente ; un retour client reprend ce coût figé.

## 3. Règles de comparaison des tests

- **Montants** : égalité stricte d'entiers (RG-M9).
- **Arrondi — sûreté flottante** : les vecteurs de `fixtures/money_vectors.json` sont choisis pour que `quantity × unitPrice` tombe sur un entier exact ou un demi/quart exact (représentable sans erreur binaire), afin que `Double` (Kotlin) et la référence (Python) donnent le même arrondi half-up. La définition normative reste « réel arrondi half-up » ; les vecteurs n'en sont qu'un échantillon non ambigu.
- **CMUP** (`double`) : comparaison avec tolérance `|attendu − obtenu| ≤ 1e-6`.

## 4. Décisions tranchées

- **Précision des quantités — TRANCHÉ (2026-11-22).** `quantity` est borné à **3 décimales (millième)** ; `PIECE` = entier. Les montants issus d'un prix se calculent en **arithmétique entière** via les millièmes (RG-M11), ce qui supprime toute dérive flottante et garantit l'égalité serveur/mobile. Le `double` en base reste pour le stockage et l'affichage. Reste à répercuter côté schéma (validation `quantity`) et côté UI (clavier limité à 3 décimales, 0 pour `PIECE`).
