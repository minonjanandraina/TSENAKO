"""Vérifie le CMUP de référence contre les séquences partagées.

Même contrat que le mobile : ``shared/fixtures/cmup_vectors.json``.
"""
import json
from pathlib import Path

import pytest

from core.cmup import StockPosition

FIXTURES = Path(__file__).resolve().parents[3] / "shared" / "fixtures"
DATA = json.loads((FIXTURES / "cmup_vectors.json").read_text(encoding="utf-8"))
TOL = DATA["tolerance"]


@pytest.mark.parametrize("seq", DATA["sequences"], ids=[s["name"] for s in DATA["sequences"]])
def test_cmup_sequence(seq):
    pos = StockPosition()
    for i, step in enumerate(seq["steps"]):
        if step["op"] == "IN":
            pos = pos.apply_in(step["quantity"], step["unitCost"])
        elif step["op"] == "OUT":
            pos, unit_cost = pos.apply_out(step["quantity"])
            assert unit_cost == pytest.approx(step["expectedUnitCost"], abs=TOL), (
                f"{seq['name']} step {i}: unitCost"
            )
        else:
            pytest.fail(f"op inconnue: {step['op']}")

        assert pos.quantity == pytest.approx(step["expectedQty"], abs=TOL), (
            f"{seq['name']} step {i}: quantity"
        )
        assert pos.avg_cost == pytest.approx(step["expectedAvgCost"], abs=TOL), (
            f"{seq['name']} step {i}: avgCost"
        )
