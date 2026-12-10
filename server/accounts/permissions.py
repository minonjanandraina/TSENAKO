"""Contrôle d'accès par privilège (RG-X6) — catalogue dans ``accounts.privileges``.

Une route exige **au moins un** privilège ; les privilèges d'un utilisateur sont l'union de
ceux de ses rôles (``Account.privileges``). Le périmètre par lieu reste dans ``places``.

``ROLE_ALIASES`` accepte encore les abréviations §13 (``PRO``/``GER``/…) quand on désigne
un rôle par son code (attribution d'un rôle de départ).
"""
from __future__ import annotations

from rest_framework.exceptions import PermissionDenied

ROLE_ALIASES = {
    "PRO": "OWNER",
    "GER": "MANAGER",
    "CAI": "CASHIER",
    "VEN": "SELLER",
    "DEP": "STORAGE_AGENT",
    "APP": "PURCHASING_AGENT",
}


def normalize(code: str) -> str:
    return ROLE_ALIASES.get(code, code)


def account_of(request):
    """``Account`` de l'utilisateur connecté, ou ``None`` (ex. token sans compte)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return None
    return getattr(user, "account", None)


FORBIDDEN_MESSAGE = "droit insuffisant pour cette action (RG-X6)"


def forbidden_body(*privileges: str) -> dict:
    return {"code": "FORBIDDEN", "rule": "RG-X6", "message": FORBIDDEN_MESSAGE,
            "details": {"privileges": list(privileges)}}


def require(account, *privileges: str) -> None:
    """Lève 403 RG-X6 si ``account`` ne détient aucun des ``privileges``."""
    if account is None or not account.can(*privileges):
        raise PermissionDenied(forbidden_body(*privileges))
