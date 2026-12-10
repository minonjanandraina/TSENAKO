"""RG-M7 : montant de ligne d'achat (prix d'achat unitaire en double)."""
import pytest

from core import money


@pytest.mark.parametrize("quantity,unit_price,expected", [
    (10, 750.0, 7500),
    (3, 333.3333, 1000),       # arrondi half-up à l'Ariary
    (2.5, 400.0, 1000),
    (1, 499.5, 500),           # demi exact → vers le haut (RG-M2)
    (0.125, 1004.0, 126),      # 125.5 → 126
])
def test_purchase_line_amount(quantity, unit_price, expected):
    assert money.purchase_line_amount(quantity, unit_price) == expected


def test_unit_price_from_amount_is_unrounded():
    assert money.unit_price_from_amount(1000, 3) == pytest.approx(1000 / 3)


def test_unit_price_from_amount_rejects_zero_quantity():
    with pytest.raises(ValueError):
        money.unit_price_from_amount(1000, 0)
