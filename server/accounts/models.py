"""Comptes : l'authentification est gérée par Django (``auth.User``), la table ``user`` du
MCD n'est qu'un **point d'ancrage** de synchro (§2, §11).

``Account`` relie un ``auth.User`` (identifiant = email, mot de passe, gérés par Django DRF)
à son ancre de sync (``company.User``) et à sa société. Les rôles vivent dans ``UserRole``
sur l'ancre ; les droits effectifs sont l'union des privilèges de ses rôles (RG-X6).
"""
from django.conf import settings
from django.db import models

from company.models import Company, User


class Account(models.Model):
    auth_user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="account"
    )
    anchor = models.ForeignKey(User, on_delete=models.PROTECT, related_name="accounts")
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="accounts")
    # Posé quand l'administrateur réinitialise le mot de passe : tant qu'il est vrai, seules
    # les routes /auth/me, /auth/me/password et /auth/logout répondent.
    must_change_password = models.BooleanField(default=False)
    # Fiche utilisateur (gérée côté Django, comme le nom et l'email de ``auth.User``) :
    # téléphone, fonction (libellé libre, distinct du rôle qui donne les droits), note interne
    # visible des seuls administrateurs.
    phone = models.CharField(max_length=30, blank=True, default="")
    job_title = models.CharField(max_length=100, blank=True, default="")
    note = models.TextField(blank=True, default="")

    class Meta:
        db_table = "account"

    def __str__(self):
        return f"Account<{self.auth_user_id}→{self.anchor_id}>"

    def _active_roles(self):
        # Un rôle retiré est supprimé logiquement (``isDeleted``, RG-X2) : il ne compte plus.
        from company.models import Role
        return Role.objects.filter(
            company=self.company, is_active=True, is_deleted=False,
            user_roles__user=self.anchor, user_roles__is_deleted=False,
        )

    def role_codes(self) -> set[str]:
        return set(self._active_roles().values_list("code", flat=True))

    def privileges(self) -> frozenset[str]:
        """Privilèges effectifs : union de ceux des rôles actifs ; tous pour le rôle système."""
        cached = getattr(self, "_tsk_privileges", None)
        if cached is not None:
            return cached
        from company.models import RolePrivilege

        from .privileges import ALL
        roles = self._active_roles()
        if roles.filter(is_system=True).exists():
            privs = ALL
        else:
            privs = frozenset(
                RolePrivilege.objects.filter(role__in=roles, is_deleted=False)
                .values_list("privilege_code", flat=True)
            ) & ALL
        self._tsk_privileges = privs
        return privs

    def can(self, *codes: str) -> bool:
        """Vrai si l'utilisateur détient **au moins un** des privilèges."""
        return bool(self.privileges() & set(codes))

    def is_owner(self) -> bool:
        return self._active_roles().filter(is_system=True).exists()
