"""Vérifie l'implémentation de référence Python contre les vecteurs partagés.

Le mobile (Kotlin) devra passer EXACTEMENT les mêmes vecteurs
(``shared/fixtures/money_vectors.json``). Tout écart = divergence serveur/mobile.
"""
import json
from pathlib import Path

import pytest

from core import money

FIXTURES = Path(__file__).resolve().parents[3] / "shared" / "fixtures"
VECTORS = json.loads((FIXTURES / "money_vectors.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", VECTORS["round_half_up"]["cases"])
def test_round_half_up(case):
    assert money.round_ar(case["value"]) == case["expected"]


@pytest.mark.parametrize("case", VECTORS["quantity_to_milli"]["valid"])
def test_quantity_to_milli_valid(case):
    assert money.quantity_to_milli(case["quantity"]) == case["expected"]


@pytest.mark.parametrize("case", VECTORS["quantity_to_milli"]["invalid"])
def test_quantity_to_milli_invalid(case):
    with pytest.raises(ValueError):
        money.quantity_to_milli(case["quantity"])


@pytest.mark.parametrize("case", VECTORS["sale_line_amount"]["cases"])
def test_sale_line_amount(case):
    assert (
        money.sale_line_amount(case["quantity"], case["unitPrice"], case["discountAmount"])
        == case["expected"]
    )


@pytest.mark.parametrize("case", VECTORS["sale_total_amount"]["cases"])
def test_sale_total_amount(case):
    assert money.sale_total_amount(case["lineAmounts"], case["saleDiscount"]) == case["expected"]


@pytest.mark.parametrize("case", VECTORS["discount_percent"]["cases"])
def test_discount_percent(case):
    result = money.discount_percent(
        case["lineGross"], case["lineDiscounts"], case["saleDiscount"]
    )
    assert result == pytest.approx(case["expectedPercent"])


@pytest.mark.parametrize("case", VECTORS["line_cost_and_margin"]["cases"])
def test_line_cost_and_margin(case):
    assert money.line_cost(case["quantity"], case["unitCost"]) == case["expectedCost"]
    assert (
        money.line_margin(case["lineAmount"], case["quantity"], case["unitCost"])
        == case["expectedMargin"]
    )


@pytest.mark.parametrize("case", VECTORS["sale_return_line"]["cases"])
def test_sale_return_line(case):
    assert (
        money.sale_return_line_amount(
            case["returnedQty"], case["saleLineAmount"], case["saleLineQty"]
        )
        == case["expected"]
    )
