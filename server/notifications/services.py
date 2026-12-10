"""Émission des notifications (§9). Chaque générateur est **idempotent par défaut** : il ne
recrée pas une notification non lue déjà présente pour la même entité (évite le spam).

Appelé depuis les services métier (stock, caisse, dépenses, réappro, prêts), en import local
pour éviter toute dépendance au chargement.
"""
from __future__ import annotations

from django.db import transaction

from .models import Notification, NotificationType


@transaction.atomic
def notify(*, company, type, title, message=None, user=None, entity_type=None, entity_id=None,
           dedupe=True) -> Notification | None:
    """Crée une notification. Si ``dedupe`` (défaut), ne recrée pas une non lue identique."""
    if dedupe and entity_type is not None and entity_id is not None:
        exists = Notification.objects.filter(
            company=company, type=type, entity_type=entity_type, entity_id=entity_id, is_read=False
        ).exists()
        if exists:
            return None
    return Notification.objects.create(
        company=company, user=user, type=type, title=title, message=message,
        entity_type=entity_type, entity_id=entity_id,
    )


# --- Générateurs métier -------------------------------------------------------

def low_stock(stock):
    """RG-S5 : stock ``quantity ≤ Product.minStock`` (si le seuil est renseigné)."""
    product = stock.product
    if product.min_stock is None or stock.quantity > product.min_stock:
        return None
    return notify(
        company=product.company, type=NotificationType.LOW_STOCK,
        title=f"Stock bas : {product.name}",
        message=f"{stock.quantity} en stock (seuil {product.min_stock}) au dépôt {stock.storage_id}.",
        entity_type="STOCK", entity_id=stock.pk,
    )


def cash_difference(session):
    """RG-C6 : écart de caisse non nul à la clôture."""
    if not session.difference:
        return None
    sign = "excédent" if session.difference > 0 else "manque"
    return notify(
        company=session.coffre.company, type=NotificationType.CASH_DIFFERENCE,
        title=f"Écart de caisse ({sign})",
        message=f"Session {session.pk} : {session.difference} Ar (compté − théorique).",
        entity_type="CASH_SESSION", entity_id=session.pk, dedupe=False,
    )


def expense_pending(expense):
    """RG-D3 : dépense au-delà du seuil, en attente de validation."""
    return notify(
        company=expense.category.company, type=NotificationType.EXPENSE_PENDING,
        title="Dépense à valider",
        message=f"Dépense de {expense.amount} Ar ({expense.category.name}) en attente.",
        entity_type="EXPENSE", entity_id=expense.pk,
    )


def replenishment_request(request):
    """RG-S8 : demande de réappro soumise au dépôt fournisseur."""
    return notify(
        company=request.supplier_storage.company, type=NotificationType.REPLENISHMENT_REQUEST,
        title="Demande de réappro",
        message=f"Le dépôt {request.requester_storage_id} demande un réapprovisionnement "
                f"au dépôt {request.supplier_storage_id}.",
        entity_type="REPLENISHMENT_REQUEST", entity_id=request.pk,
    )


def transfer_sent(transfer):
    """RG-S10 : transfert envoyé, à réceptionner au dépôt destination."""
    return notify(
        company=transfer.destination_storage.company, type=NotificationType.TRANSFER_SENT,
        title="Transfert à réceptionner",
        message=f"Le transfert {transfer.reference} est parti du dépôt "
                f"{transfer.source_storage.name} vers {transfer.destination_storage.name}.",
        entity_type="TRANSFER", entity_id=transfer.pk,
    )


def loan_installment(installment, *, late: bool):
    """RG-C7 : échéance de prêt proche (``LOAN_DUE``) ou dépassée (``LOAN_LATE``)."""
    kind = NotificationType.LOAN_LATE if late else NotificationType.LOAN_DUE
    company = installment.capital_injection.company
    label = "en retard" if late else "à échéance proche"
    return notify(
        company=company, type=kind,
        title=f"Échéance de prêt {label}",
        message=f"Échéance n°{installment.installment_number} de {installment.total_amount} Ar "
                f"le {installment.due_date}.",
        entity_type="LOAN_INSTALLMENT", entity_id=installment.pk,
    )
