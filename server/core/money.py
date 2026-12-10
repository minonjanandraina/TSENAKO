"""Implémentation de référence des règles de montants (RG-M1…M8).

Contrat partagé avec le mobile (Kotlin) — voir ``shared/spec/money-and-cmup.md``.
Tous les montants sont des entiers d'Ariary. L'arrondi est half-up, ligne par ligne.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


QUANTITY_SCALE = 1000  # 3 décimales : la quantité est portée en millièmes (RG-M11).


def round_ar(value: float | int | Decimal) -> int:
    """Arrondi à l'Ariary le plus proche, moitié vers le haut (RG-M2).

    La conversion passe par ``Decimal(str(value))`` : un demi exact (``499.5``)
    est arrondi vers le haut de façon déterministe, identique au mobile.
    Réservé au chemin **coût** (CMUP en ``double``). Pour un montant issu d'un
    **prix** entier, utiliser ``amount_from_price`` (arithmétique entière).
    """
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def quantity_to_milli(quantity: float) -> int:
    """Quantité (≤ 3 décimales) → entier de millièmes (RG-M11).

    Refuse une quantité dont la 4e décimale est significative : la précision
    au-delà du millième n'est pas définie par la conception.
    """
    scaled = Decimal(str(quantity)) * QUANTITY_SCALE
    if scaled != scaled.to_integral_value():
        raise ValueError(f"quantité {quantity} : plus de 3 décimales, non supporté")
    return int(scaled)


def _div_half_up(numerator: int, denominator: int) -> int:
    """Division entière arrondie à l'entier le plus proche, moitié vers le haut.

    Entiers uniquement → résultat identique en Python (``int``) et Kotlin (``Long``).
    Les montants et quantités étant positifs, on traite le cas ``numerator ≥ 0``.
    """
    if numerator < 0 or denominator <= 0:
        raise ValueError("numérateur ≥ 0 et dénominateur > 0 attendus")
    quotient, remainder = divmod(numerator, denominator)
    if remainder * 2 >= denominator:
        quotient += 1
    return quotient


def amount_from_price(quantity: float, unit_price: int) -> int:
    """``arrondi(quantity × unitPrice)`` par arithmétique entière pure (RG-M11).

    ``unit_price`` est un entier d'Ariary ; la quantité passe en millièmes.
    Aucun flottant : garantit l'égalité serveur (Python) / mobile (Kotlin).
    """
    return _div_half_up(quantity_to_milli(quantity) * unit_price, QUANTITY_SCALE)


def sale_line_amount(quantity: float, unit_price: int, discount_amount: int = 0) -> int:
    """RG-M3 : ``arrondi(quantity × unitPrice) − discountAmount``."""
    gross = amount_from_price(quantity, unit_price)
    if not (0 <= discount_amount <= gross):
        raise ValueError(f"discountAmount {discount_amount} hors de [0, {gross}]")
    return gross - discount_amount


def sale_total_amount(line_amounts: list[int], sale_discount: int = 0) -> int:
    """RG-M4 : ``Σ lineAmount − Sale.discountAmount`` (≥ 0)."""
    total = sum(line_amounts) - sale_discount
    if total < 0:
        raise ValueError("totalAmount négatif")
    return total


def discount_percent(
    line_gross: list[int], line_discounts: list[int], sale_discount: int
) -> float:
    """RG-M5 : pourcentage de remise global pour le contrôle DISCOUNT_MAX_PERCENT."""
    base = sum(line_gross)
    if base == 0:
        return 0.0
    return (sum(line_discounts) + sale_discount) / base * 100


def line_cost(quantity: float, unit_cost: float) -> int:
    """RG-M6 : coût d'une ligne = ``arrondi(quantity × unitCost)``.

    Chemin **coût** : ``unitCost`` est le CMUP (``double``), recalculé par le
    serveur. Comparaison avec tolérance, pas un invariant entier exact.
    """
    return round_ar(Decimal(str(quantity)) * Decimal(str(unit_cost)))


def line_margin(line_amount: int, quantity: float, unit_cost: float) -> int:
    """RG-M6 : marge = ``lineAmount − coût``."""
    return line_amount - line_cost(quantity, unit_cost)


def purchase_line_amount(quantity: float, unit_price: float) -> int:
    """RG-M7 : ``arrondi(quantity × unitPrice)`` pour une ligne d'achat.

    Chemin **coût** : le prix d'achat unitaire est un ``double`` (comme le CMUP),
    arrondi half-up à l'Ariary. ``Purchase.totalAmount = Σ lineAmount`` reste une
    somme d'entiers exacte.
    """
    return round_ar(Decimal(str(quantity)) * Decimal(str(unit_price)))


def unit_price_from_amount(line_amount: int, quantity: float) -> float:
    """RG-M7 : si l'utilisateur saisit le montant de ligne, ``unitPrice = lineAmount / quantity``
    (non arrondi, ``double``)."""
    if quantity <= 0:
        raise ValueError("quantité strictement positive attendue")
    return line_amount / quantity


def sale_return_line_amount(
    returned_qty: float, sale_line_amount: int, sale_line_qty: float
) -> int:
    """RG-M8 : montant d'une ligne de retour, au prorata de la ligne de vente.

    Chemin **prix** : arithmétique entière (millièmes), identique mobile/serveur.
    """
    return _div_half_up(
        quantity_to_milli(returned_qty) * sale_line_amount,
        quantity_to_milli(sale_line_qty),
    )
