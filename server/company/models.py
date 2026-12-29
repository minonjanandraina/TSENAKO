"""Socle et sécurité : société, utilisateur (ancre), rôles, paramètres (§2 des notes)."""
from django.db import models

from core.models import SyncFull


class User(SyncFull):
    """Ancre de l'utilisateur (MCD ``user``). Nom, login, mot de passe sont gérés
    par Django DRF ; cette table ne porte que l'identité de synchro + les rôles."""

    class Meta:
        db_table = "app_user"

    def __str__(self):
        return f"User<{self.uuid}>"


class Company(SyncFull):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=50)
    description = models.TextField(blank=True, default="")
    owner = models.ForeignKey(User, on_delete=models.PROTECT, related_name="owned_companies")
    nif = models.CharField(max_length=200)
    stat = models.CharField(max_length=255)
    address = models.CharField(max_length=100)
    creation_date = models.DateField()
    signature = models.TextField(null=True, blank=True)  # placeholder MCD supprimé (§10)

    def __str__(self):
        return self.name


class Role(SyncFull):
    """Rôle propre à une société = ensemble de privilèges (``RolePrivilege``, RG-X6).

    Rôles de départ : OWNER (système, tous les privilèges), MANAGER, CASHIER, SELLER,
    STORAGE_AGENT, PURCHASING_AGENT — modifiables, comme ceux créés par le propriétaire."""

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="roles")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    is_system = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="unq_role_company_code")
        ]

    def __str__(self):
        return self.code


class RolePrivilege(SyncFull):
    """Privilège accordé à un rôle ; ``privilege_code`` vient de ``accounts.privileges.CATALOG``."""

    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="privileges")
    privilege_code = models.CharField(max_length=50)
    insert_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    insert_date = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role", "privilege_code"],
                                    name="unq_roleprivilege_role_privilege")
        ]


class UserRole(SyncFull):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="roles")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="user_roles")
    insert_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    insert_date = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "role"], name="unq_userrole_user_role")
        ]


class CompanySetting(SyncFull):
    """Paramètres clé/valeur par société (§2). Ajouter un paramètre = aucune migration."""

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="settings")
    setting_key = models.CharField(max_length=50)
    setting_value = models.CharField(max_length=255, null=True, blank=True)
    updated_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "setting_key"], name="unq_companysetting_company_key"
            )
        ]

    def __str__(self):
        return f"{self.setting_key}={self.setting_value}"


# --- Identification légale (inscription, RG-X16) -------------------------------
# Hors MCD et hors synchro (comme la fiche utilisateur ``accounts.Account``) : données
# administratives du backoffice, jamais envoyées aux appareils. Une société a l'une OU
# l'autre : entreprise formelle (NIF/STAT, ``Company.nif/stat/address``) ou activité
# informelle (identité du responsable). Les sociétés antérieures n'ont aucune des deux.


class LegalForm(models.TextChoices):
    EI = "EI", "Entreprise individuelle"
    SARL = "SARL", "SARL"
    SARLU = "SARLU", "SARLU (associé unique)"
    SA = "SA", "SA"
    SAS = "SAS", "SAS"
    SNC = "SNC", "SNC"
    OTHER = "OTHER", "Autre"


class FormalRegistration(models.Model):
    """Entreprise formelle : compléments à ``Company.nif``, ``stat`` et ``address`` (siège)."""

    company = models.OneToOneField(Company, on_delete=models.CASCADE, related_name="formal_registration")
    legal_form = models.CharField(max_length=10, choices=LegalForm.choices)
    rcs_number = models.CharField(max_length=50, blank=True, default="")  # registre du commerce
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "company_formal_registration"


class InformalIdentity(models.Model):
    """Activité informelle (sans NIF/STAT) : identité du responsable, d'après sa CIN."""

    company = models.OneToOneField(Company, on_delete=models.CASCADE, related_name="informal_identity")
    cin_number = models.CharField(max_length=12)
    cin_issue_date = models.DateField()
    birth_date = models.DateField()
    birth_place = models.CharField(max_length=100)
    activity_address = models.CharField(max_length=100)  # recopiée dans Company.address
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "company_informal_identity"
