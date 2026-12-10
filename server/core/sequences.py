"""Numérotation des documents (RG-X10) — référence sans trou par (appareil, type).

Le numéro est attribué dans la transaction de validation du document, jamais réutilisé.
"""
from django.db import transaction

from .models import DocumentSequence

PREFIXES = {
    "SALE": "V",
    "SALE_RETURN": "AV",
    "PURCHASE": "A",
    "PURCHASE_RETURN": "AR",
    "EXPENSE": "D",
    "STOCK_MOVEMENT": "M",
    "STOCK_COUNT": "INV",
    "REPLENISHMENT": "RA",
    "TRANSFER": "TR",
}


@transaction.atomic
def next_reference(doc_type: str, device_id: str, width: int = 6) -> tuple[str, int]:
    """Incrémente le compteur (appareil, type) et renvoie ``(reference, numero)``.

    Ex. ``("V-000124", 124)``. À appeler dans la transaction du document.
    """
    seq, _ = DocumentSequence.objects.select_for_update().get_or_create(
        device_id=device_id, doc_type=doc_type, defaults={"last_number": 0}
    )
    seq.last_number += 1
    seq.save(update_fields=["last_number"])
    prefix = PREFIXES.get(doc_type, doc_type)
    return f"{prefix}-{seq.last_number:0{width}d}", seq.last_number
