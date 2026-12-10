"""Gestion d'exceptions DRF (§13.1).

DRF ne génère pas de validateur pour les ``UniqueConstraint`` déclarées dans ``Meta.constraints``
(seulement pour ``unique_together``) : une violation d'unicité remonte donc en ``IntegrityError``
non catchée → 500. Ce handler la traduit en **409** au format du contrat
``{"code","rule","message"}``, avec un message précis selon la contrainte reconnue.
"""
from __future__ import annotations

from django.db import IntegrityError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

# Message lisible selon la contrainte violée. On reconnaît aussi bien le **nom** de contrainte
# (PostgreSQL en prod) que la **signature de colonnes** (SQLite en dev : « table.colonne »).
# L'ordre compte : « barcode » avant « code » (« barcode » contient « code »).
_UNIQUE_RULES = [
    (("unq_product_company_barcode", "product.barcode"), "Code-barres déjà utilisé par un autre produit."),
    (("unq_product_company_code", "product.code"), "Code produit déjà utilisé dans cette société."),
    (("unq_storage_company_code", "storage.code"), "Code dépôt déjà utilisé dans cette société."),
    (("unq_purchase_storage_reference", "purchase.reference"), "Référence d'achat déjà utilisée."),
]


def custom_exception_handler(exc, context):
    """Complète le handler DRF : traduit ``IntegrityError`` (unicité) en 409 conforme."""
    response = drf_exception_handler(exc, context)
    if response is not None:
        return response

    if isinstance(exc, IntegrityError):
        text = str(exc)
        message = "Conflit : contrainte d'unicité violée."
        for fragments, msg in _UNIQUE_RULES:
            if any(f in text for f in fragments):
                message = msg
                break
        return Response({"code": "CONFLICT", "message": message}, status=409)

    return None
