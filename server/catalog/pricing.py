"""Prix produit versionnés — ``ProductParameters`` (RG-P6, RG-P7, RG-P9 ; décidé le 10/12).

- **Création** : un produit naît avec son prix (RG-P9) — prix détail, prix détail max et prix
  d'achat de référence obligatoires ; prix de gros facultatif (sans lui, pas de vente en gros,
  RG-P7). Prix détail ≤ prix détail max.
- **Modification = nouvelle version** : on ne réécrit jamais un prix. Le changement crée une
  ligne datée (``date_valid_from`` = date d'effet, aujourd'hui ou plus tard) et clôt la version
  en vigueur (``date_valid_to`` = veille de la date d'effet, ou ``is_active = False`` si elle
  commençait le même jour). L'historique se lit en relisant les versions.
- Les ventes ont déjà figé leur prix sur la ligne (RG-V2) : un changement ne touche pas le passé.
"""
from __future__ import annotations

import datetime as dt

from django.db import transaction
from django.db.models import Q

from .models import ProductParameters

_REQUIRED = {
    "retail_sales_amount": "prix de vente détail",
    "retail_price_max": "prix détail maximum",
    "init_price": "prix d'achat de référence",
}


def clean_prices(values: dict) -> dict:
    """Contrôle et normalise un prix (clés snake_case). Lève ``ValueError`` si invalide."""
    out = {}
    for key, label in _REQUIRED.items():
        raw = values.get(key)
        if raw in (None, ""):
            raise ValueError(f"{label} obligatoire (RG-P9)")
        out[key] = raw
    try:
        out["retail_sales_amount"] = int(out["retail_sales_amount"])
        out["retail_price_max"] = int(out["retail_price_max"])
        out["init_price"] = float(out["init_price"])
        wholesale = values.get("wholesale_price")
        out["wholesale_price"] = None if wholesale in (None, "") else int(wholesale)
    except (TypeError, ValueError) as exc:
        raise ValueError("montant de prix invalide") from exc
    if out["retail_sales_amount"] <= 0 or out["retail_price_max"] <= 0 or out["init_price"] <= 0:
        raise ValueError("les prix doivent être strictement positifs (RG-P9)")
    if out["wholesale_price"] is not None and out["wholesale_price"] <= 0:
        raise ValueError("le prix de gros doit être strictement positif")
    if out["retail_sales_amount"] > out["retail_price_max"]:
        raise ValueError("le prix détail ne peut pas dépasser le prix détail maximum (RG-P9)")
    return out


def current_price(product, on_date: dt.date | None = None) -> ProductParameters | None:
    """Version en vigueur à ``on_date`` (RG-P6) — même règle que la résolution du prix de vente."""
    on_date = on_date or dt.date.today()
    return (
        ProductParameters.objects.filter(product=product, is_active=True)
        .filter(Q(date_valid_from__isnull=True) | Q(date_valid_from__lte=on_date))
        .filter(Q(date_valid_to__isnull=True) | Q(date_valid_to__gte=on_date))
        .order_by("-date_valid_from", "-id")
        .first()
    )


@transaction.atomic
def set_initial_price(product, values: dict, *, insert_by=None) -> ProductParameters:
    """Premier prix d'un produit, en vigueur dès aujourd'hui (RG-P9)."""
    data = clean_prices(values)
    today = dt.date.today()
    return ProductParameters.objects.create(
        product=product, insert_by=insert_by, insert_date=today, date_valid_from=today,
        is_active=True, **data,
    )


@transaction.atomic
def change_price(product, values: dict, *, effective_date: dt.date | None = None,
                 insert_by=None) -> ProductParameters:
    """Nouvelle version de prix à ``effective_date`` (défaut : aujourd'hui) ; clôt la précédente.

    Pas d'effet rétroactif : la date d'effet ne peut pas être passée. Une version future déjà
    programmée à la même date ou après est remplacée (désactivée).
    """
    data = clean_prices(values)
    today = dt.date.today()
    effective_date = effective_date or today
    if effective_date < today:
        raise ValueError("la date d'effet d'un prix ne peut pas être passée (RG-P6)")

    versions = (ProductParameters.objects.select_for_update()
                .filter(product=product, is_active=True))
    for pp in versions:
        starts = pp.date_valid_from
        ends = pp.date_valid_to
        if starts is not None and starts >= effective_date:
            pp.is_active = False                       # remplacée avant d'avoir servi
            pp.save(update_fields=["is_active", "updated_at"])
        elif ends is None or ends >= effective_date:
            pp.date_valid_to = effective_date - dt.timedelta(days=1)
            pp.save(update_fields=["date_valid_to", "updated_at"])
    return ProductParameters.objects.create(
        product=product, insert_by=insert_by, insert_date=today, date_valid_from=effective_date,
        is_active=True, **data,
    )
