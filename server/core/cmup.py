"""Implémentation de référence du CMUP (RG-S9, §5 des notes de conception).

Coût moyen unitaire pondéré par dépôt × produit. ``avg_cost`` est un ``double``.
Contrat partagé avec le mobile — voir ``shared/spec/money-and-cmup.md`` section 2.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class StockPosition:
    """État d'un couple (dépôt, produit) : quantité et CMUP courant."""

    quantity: float = 0.0
    avg_cost: float = 0.0

    def apply_in(self, quantity: float, unit_cost: float) -> "StockPosition":
        """Entrée (IN / ADJUST_IN / OPENING) : recalcule le CMUP.

        Sur un stock nul ou négatif, le coût d'entrée devient directement le CMUP.
        """
        if self.quantity <= 0:
            new_avg = unit_cost
        else:
            new_avg = (
                self.quantity * self.avg_cost + quantity * unit_cost
            ) / (self.quantity + quantity)
        return StockPosition(quantity=self.quantity + quantity, avg_cost=new_avg)

    def apply_out(self, quantity: float) -> tuple["StockPosition", float]:
        """Sortie (OUT / TRANSFER / ADJUST_OUT) : le CMUP ne change pas.

        Renvoie la nouvelle position et le ``unitCost`` du mouvement (= CMUP du moment),
        à figer dans ``SaleLine.unitCost`` pour une vente.
        """
        unit_cost = self.avg_cost
        return (
            StockPosition(quantity=self.quantity - quantity, avg_cost=self.avg_cost),
            unit_cost,
        )
