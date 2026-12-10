"""Authentification JWT avec changement de mot de passe obligatoire.

Après une réinitialisation par l'administrateur (``Account.must_change_password``), le
jeton reste valide mais seules les routes utiles au changement répondent : le reste
renvoie 403 ``PASSWORD_CHANGE_REQUIRED``.
"""
from __future__ import annotations

from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication

ALLOWED_WHILE_PENDING = frozenset({"auth-me", "auth-password", "auth-logout"})


class TsenakoJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        account = getattr(result[0], "account", None)
        if account is not None and account.must_change_password:
            match = getattr(request, "resolver_match", None)
            if match is None or match.url_name not in ALLOWED_WHILE_PENDING:
                raise PermissionDenied({
                    "code": "PASSWORD_CHANGE_REQUIRED",
                    "message": "changez votre mot de passe avant de continuer",
                })
        return result
