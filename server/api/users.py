"""Utilisateurs, rôles et privilèges (§13.3, RG-X6 — point B tranché le 10/12).

- **Rôles** propres à la société, chacun = un ensemble de privilèges du catalogue
  (``accounts.privileges``). Le rôle système ``OWNER`` a tout et n'est pas modifiable.
- **Utilisateurs** créés par l'administrateur avec leur **email** (= identifiant) et leur
  fiche (prénom, nom, téléphone, fonction, note interne). Deux modes de création : invitation
  par email (l'utilisateur choisit son mot de passe en activant son compte) ou mot de passe
  provisoire saisi par l'administrateur (utile sans envoi d'email). Un mot de passe posé par
  l'administrateur doit être changé à la connexion suivante.
- **Pas d'escalade** : on ne peut accorder (à un rôle ou, via un rôle, à un utilisateur) que
  des privilèges que l'on détient soi-même ; seul un propriétaire gère le rôle propriétaire
  et les comptes propriétaires.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata

from django.contrib.auth.models import User as AuthUser
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts import invitations
from accounts.models import Account
from accounts.permissions import account_of, forbidden_body, normalize
from accounts.privileges import ALL, CATALOG
from company.models import Role, RolePrivilege, User, UserRole

OBJ = OpenApiTypes.OBJECT


def _err(code, message, status, **details):
    body = {"code": code, "rule": "RG-X6", "message": message}
    if details:
        body["details"] = details
    return Response(body, status=status)


def _manager_or_403(request):
    """Compte connecté détenteur de ``user.manage``, ou réponse 403."""
    account = account_of(request)
    if account is None:
        return None, Response({"code": "NO_ACCOUNT"}, status=403)
    if not account.can("user.manage"):
        return None, Response(forbidden_body("user.manage"), status=403)
    return account, None


# --- Rôles -------------------------------------------------------------------

def _role_privileges(role) -> list[str]:
    if role.is_system:
        return sorted(ALL)
    return sorted(set(role.privileges.filter(is_deleted=False).values_list("privilege_code", flat=True)) & ALL)


def _role_row(role) -> dict:
    return {
        "id": role.pk, "uuid": str(role.uuid), "code": role.code, "name": role.name,
        "description": role.description, "isSystem": role.is_system,
        "privileges": _role_privileges(role),
        "userCount": UserRole.objects.filter(role=role, is_deleted=False).count(),
    }


def _company_roles(company):
    return Role.objects.filter(company=company, is_deleted=False, is_active=True)


def _code_for(company, name: str) -> str:
    """Code stable dérivé du nom (``Caisse soir`` → ``CAISSE_SOIR``), unique dans la société."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Z0-9]+", "_", ascii_name.upper()).strip("_")[:24] or "ROLE"
    code, n = base, 2
    while Role.objects.filter(company=company, code=code).exists():
        code, n = f"{base}_{n}", n + 1
    return code


def _privileges_from(data, actor):
    """Liste de privilèges demandée, validée (catalogue, pas d'escalade) ; ou réponse d'erreur."""
    raw = data.get("privileges", [])
    if not isinstance(raw, list) or not all(isinstance(p, str) for p in raw):
        return None, _err("BAD_REQUEST", "privileges : liste de codes attendue", 400)
    wanted = set(raw)
    unknown = wanted - ALL
    if unknown:
        return None, _err("UNKNOWN_PRIVILEGE", "privilège inconnu", 400, privileges=sorted(unknown))
    return wanted, None


def _escalation(actor, granted: set[str]):
    """Réponse 403 si ``actor`` accorde un privilège qu'il ne détient pas, sinon ``None``."""
    beyond = granted - actor.privileges()
    if beyond:
        return _err("PRIVILEGE_ESCALATION",
                    "vous ne pouvez pas accorder un droit que vous n'avez pas", 403,
                    privileges=sorted(beyond))
    return None


def _set_privileges(role, wanted: set[str], actor) -> None:
    """Remplace les privilèges du rôle (retrait logique, RG-X2 ; réactivation si besoin)."""
    for link in RolePrivilege.objects.filter(role=role):
        keep = link.privilege_code in wanted
        if link.is_deleted == keep:
            link.is_deleted = not keep
            link.save(update_fields=["is_deleted", "updated_at"])
    have = set(RolePrivilege.objects.filter(role=role).values_list("privilege_code", flat=True))
    RolePrivilege.objects.bulk_create([
        RolePrivilege(role=role, privilege_code=code, insert_by=actor.anchor,
                      insert_date=dt.date.today())
        for code in sorted(wanted - have)
    ])
    role.save(update_fields=["updated_at"])


@extend_schema(responses=OBJ, description="Catalogue des privilèges {code, module, label}.")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def privileges(request):
    """GET /privileges — catalogue figé (l'ordre est celui de l'écran d'édition d'un rôle)."""
    return Response({"privileges": [{"code": c, "module": m, "label": lbl} for c, m, lbl in CATALOG]})


@extend_schema(request=OBJ, responses=OBJ,
               description="Lister les rôles (tous) / créer un rôle {name, description, privileges[]} (user.manage).")
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def roles(request):
    """GET / POST /roles."""
    if request.method == "GET":
        account = account_of(request)
        if account is None:
            return Response({"code": "NO_ACCOUNT"}, status=403)
        qs = _company_roles(account.company).order_by("-is_system", "name")
        return Response({"results": [_role_row(r) for r in qs]})

    actor, err = _manager_or_403(request)
    if err:
        return err
    name = (request.data.get("name") or "").strip()
    if not name:
        return _err("BAD_REQUEST", "nom du rôle obligatoire", 400)
    if _company_roles(actor.company).filter(name__iexact=name).exists():
        return _err("CONFLICT", "un rôle porte déjà ce nom", 409)
    wanted, err = _privileges_from(request.data, actor)
    if err:
        return err
    err = _escalation(actor, wanted)
    if err:
        return err
    with transaction.atomic():
        role = Role.objects.create(company=actor.company, code=_code_for(actor.company, name),
                                   name=name[:100], description=request.data.get("description") or "")
        _set_privileges(role, wanted, actor)
    return Response(_role_row(role), status=201)


@extend_schema(request=OBJ, responses=OBJ,
               description="Lire / modifier {name, description, privileges[]} / supprimer un rôle (user.manage).")
@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def role_detail(request, pk):
    """GET / PATCH / DELETE /roles/{id}. Le rôle système n'est ni modifiable ni supprimable."""
    actor, err = _manager_or_403(request)
    if err:
        return err
    role = _company_roles(actor.company).filter(pk=pk).first()
    if role is None:
        return _err("NOT_FOUND", "rôle introuvable", 404)
    if request.method == "GET":
        return Response(_role_row(role))
    if role.is_system:
        return _err("SYSTEM_ROLE", "le rôle propriétaire a tous les droits et ne se modifie pas", 422)

    if request.method == "DELETE":
        if UserRole.objects.filter(role=role, is_deleted=False).exists():
            return _err("ROLE_IN_USE", "retirez d'abord ce rôle aux utilisateurs qui l'ont", 409)
        role.is_deleted = True
        role.save(update_fields=["is_deleted", "updated_at"])
        return Response(status=204)

    data = request.data
    with transaction.atomic():
        if "name" in data:
            name = (data.get("name") or "").strip()
            if not name:
                return _err("BAD_REQUEST", "nom du rôle obligatoire", 400)
            if _company_roles(actor.company).filter(name__iexact=name).exclude(pk=role.pk).exists():
                return _err("CONFLICT", "un rôle porte déjà ce nom", 409)
            role.name = name[:100]
        if "description" in data:
            role.description = data.get("description") or ""
        role.save()
        if "privileges" in data:
            wanted, err = _privileges_from(data, actor)
            if err:
                return err
            err = _escalation(actor, wanted - set(_role_privileges(role)))
            if err:
                return err
            _set_privileges(role, wanted, actor)
    return Response(_role_row(role))


# --- Utilisateurs ------------------------------------------------------------

def _status(auth_user) -> str:
    if not auth_user.is_active:
        return "DISABLED"
    return "PENDING" if invitations.is_pending(auth_user) else "ACTIVE"


PHONE_RE = re.compile(r"^[0-9+()./ -]{6,30}$")
MIN_PASSWORD = 8

# Champs de la fiche : clé API → (attribut, objet porteur, longueur max).
IDENTITY_FIELDS = {
    "firstName": ("first_name", "auth", 150),
    "lastName": ("last_name", "auth", 150),
    "phone": ("phone", "account", 30),
    "jobTitle": ("job_title", "account", 100),
    "note": ("note", "account", 2000),
}


def _identity(data):
    """Champs de fiche présents dans ``data``, nettoyés et validés ; ou réponse d'erreur 400."""
    values = {}
    for key, (attr, owner, max_len) in IDENTITY_FIELDS.items():
        if key not in data:
            continue
        raw = data.get(key)
        if raw is not None and not isinstance(raw, str):
            return None, _err("BAD_REQUEST", f"{key} : texte attendu", 400, field=key)
        value = (raw or "").strip()
        if len(value) > max_len:
            return None, _err("BAD_REQUEST", f"{key} : {max_len} caractères maximum", 400, field=key)
        if key == "phone" and value and not PHONE_RE.match(value):
            return None, _err("BAD_REQUEST", "numéro de téléphone invalide", 400, field=key)
        values[key] = value
    return values, None


def _apply_identity(account, values) -> None:
    for key, value in values.items():
        attr, owner, _ = IDENTITY_FIELDS[key]
        setattr(account.auth_user if owner == "auth" else account, attr, value)


def _clean_email(raw):
    email = (raw or "").strip().lower()
    try:
        validate_email(email)
    except DjangoValidationError:
        return None
    return email


def _email_taken(email, exclude_pk=None) -> bool:
    qs = AuthUser.objects.filter(username__iexact=email) | AuthUser.objects.filter(email__iexact=email)
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    return qs.exists()


def _user_row(a: Account) -> dict:
    from places.models import UserStorage, UserStore
    roles = Role.objects.filter(company=a.company, is_deleted=False, is_active=True,
                                user_roles__user=a.anchor, user_roles__is_deleted=False)
    return {
        "id": a.pk, "username": a.auth_user.username, "email": a.auth_user.email,
        "firstName": a.auth_user.first_name, "lastName": a.auth_user.last_name,
        "fullName": a.auth_user.get_full_name(),
        "phone": a.phone, "jobTitle": a.job_title, "note": a.note,
        "uuid": str(a.anchor.uuid), "isActive": a.auth_user.is_active,
        "status": _status(a.auth_user), "mustChangePassword": a.must_change_password,
        "roles": sorted(r.code for r in roles), "roleIds": sorted(r.pk for r in roles),
        # Lieux affectés (RG-X6) — sans effet pour qui a le privilège place.all.
        "allPlaces": a.can("place.all"),
        "storeIds": sorted(UserStore.objects.filter(user=a.anchor, is_deleted=False)
                           .values_list("store_id", flat=True)),
        "storageIds": sorted(UserStorage.objects.filter(user=a.anchor, is_deleted=False)
                             .values_list("storage_id", flat=True)),
    }


def _active_owners(company) -> int:
    return UserRole.objects.filter(
        user__accounts__company=company, user__accounts__auth_user__is_active=True,
        role__company=company, role__is_system=True, is_deleted=False,
    ).count()


def _target(actor, pk):
    return (Account.objects.filter(pk=pk, company=actor.company)
            .select_related("auth_user", "anchor", "company").first())


def _owner_guard(actor, target):
    """Seul un propriétaire agit sur le compte d'un propriétaire."""
    if target.is_owner() and not actor.is_owner():
        return _err("FORBIDDEN", "seul un propriétaire peut modifier un compte propriétaire", 403)
    return None


def _resolve_role(actor, ref):
    """Rôle de la société désigné par son id (entier) ou son code ; ``None`` si inconnu."""
    qs = _company_roles(actor.company)
    if isinstance(ref, int):
        return qs.filter(pk=ref).first()
    return qs.filter(code=normalize(str(ref or ""))).first()


def _assign_guard(actor, role):
    """Réponse 403 si ``actor`` ne peut pas attribuer ``role``, sinon ``None``."""
    if role.is_system and not actor.is_owner():
        return _err("FORBIDDEN", "seul un propriétaire peut attribuer le rôle propriétaire", 403)
    return _escalation(actor, set(_role_privileges(role)))


def _grant(actor, target, role) -> None:
    link, created = UserRole.objects.get_or_create(
        user=target.anchor, role=role,
        defaults={"insert_by": actor.anchor, "insert_date": dt.date.today()},
    )
    if not created and link.is_deleted:  # rôle retiré puis réattribué
        link.is_deleted = False
        link.insert_by = actor.anchor
        link.insert_date = dt.date.today()
        link.save(update_fields=["is_deleted", "insert_by", "insert_date", "updated_at"])


@extend_schema(request=OBJ, responses=OBJ,
               description="Lister / créer un utilisateur {email, firstName, lastName, phone, jobTitle, "
                           "note, roleIds[] ou roles[], password?} (user.manage). Sans password : un "
                           "email d'activation est envoyé ; avec password : mot de passe provisoire, "
                           "à changer à la première connexion.")
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def users(request):
    """GET / POST /users."""
    actor, err = _manager_or_403(request)
    if err:
        return err

    if request.method == "GET":
        qs = (Account.objects.filter(company=actor.company)
              .select_related("auth_user", "anchor", "company").order_by("auth_user__username"))
        return Response({"users": [_user_row(a) for a in qs]})

    email = _clean_email(request.data.get("email"))
    if email is None:
        return _err("BAD_REQUEST", "adresse email valide obligatoire", 400)
    if _email_taken(email):
        return _err("CONFLICT", "un compte existe déjà avec cet email", 409)
    identity, err = _identity(request.data)
    if err:
        return err
    password = request.data.get("password") or ""
    if password and len(str(password)) < MIN_PASSWORD:
        return _err("BAD_REQUEST", f"mot de passe : {MIN_PASSWORD} caractères minimum", 400)

    refs = list(request.data.get("roleIds") or []) + list(request.data.get("roles") or [])
    wanted = []
    for ref in refs:
        role = _resolve_role(actor, ref)
        if role is None:
            return _err("NOT_FOUND", "rôle inconnu", 404, role=ref)
        err = _assign_guard(actor, role)
        if err:
            return err
        wanted.append(role)

    with transaction.atomic():
        # Sans mot de passe : actif mais inutilisable tant que l'invitation n'est pas suivie.
        # Avec mot de passe provisoire : connecté tout de suite, changement imposé ensuite.
        auth_user = AuthUser.objects.create_user(username=email, email=email,
                                                 password=str(password) if password else None)
        anchor = User.objects.create()
        account = Account(auth_user=auth_user, anchor=anchor, company=actor.company,
                          must_change_password=bool(password))
        _apply_identity(account, identity)
        account.save()
        auth_user.save()
        for role in wanted:
            _grant(actor, account, role)
    sent = False if password else invitations.send_invitation(account)
    return Response({**_user_row(account), "inviteSent": sent}, status=201)


@extend_schema(request=OBJ, responses=OBJ,
               description="Renvoyer l'email d'activation à un utilisateur pas encore activé (user.manage).")
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def user_invite(request, pk):
    """POST /users/{id}/invite — nouvel email ; les liens précédents ne valent plus."""
    actor, err = _manager_or_403(request)
    if err:
        return err
    target = _target(actor, pk)
    if target is None:
        return _err("NOT_FOUND", "utilisateur introuvable", 404)
    if _status(target.auth_user) != "PENDING":
        return _err("NOT_PENDING", "ce compte n'attend pas d'activation", 422)
    sent = invitations.send_invitation(target)
    return Response({**_user_row(target), "inviteSent": sent})


@extend_schema(request=OBJ, responses=OBJ,
               description="Lire / modifier {email, firstName, lastName, phone, jobTitle, note, isActive, "
                           "password} / désactiver un utilisateur (user.manage, RG-X2). Changer l'email "
                           "change l'identifiant de connexion. Un mot de passe posé par l'administrateur "
                           "devra être changé à la connexion.")
@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def user_detail(request, pk):
    """GET / PATCH / DELETE /users/{id}. DELETE = désactivation (RG-X2) : le compte ne peut
    plus se connecter, mais l'utilisateur reste l'auteur de ses documents."""
    actor, err = _manager_or_403(request)
    if err:
        return err
    target = _target(actor, pk)
    if target is None:
        return _err("NOT_FOUND", "utilisateur introuvable", 404)
    if request.method == "GET":
        return Response(_user_row(target))
    err = _owner_guard(actor, target)
    if err:
        return err

    data = {"isActive": False} if request.method == "DELETE" else request.data
    auth_user = target.auth_user
    identity, err = _identity(data)
    if err:
        return err
    if "email" in data:
        email = _clean_email(data.get("email"))
        if email is None:
            return _err("BAD_REQUEST", "adresse email valide obligatoire", 400)
        if _email_taken(email, exclude_pk=auth_user.pk):
            return _err("CONFLICT", "un compte existe déjà avec cet email", 409)
    # Tous les contrôles avant la moindre écriture : une requête refusée ne change rien.
    active = bool(data["isActive"]) if "isActive" in data else None
    if active is False and target.pk == actor.pk:
        return _err("SELF_LOCKOUT", "vous ne pouvez pas désactiver votre propre compte", 422)
    if (active is False and auth_user.is_active and target.is_owner()
            and _active_owners(actor.company) <= 1):
        return _err("LAST_OWNER", "la société doit garder au moins un propriétaire actif", 422)
    password = data.get("password")
    if password and len(str(password)) < MIN_PASSWORD:
        return _err("BAD_REQUEST", f"mot de passe : {MIN_PASSWORD} caractères minimum", 400)

    with transaction.atomic():
        if "email" in data:
            # L'email est l'identifiant : la connexion se fera désormais avec la nouvelle adresse.
            auth_user.username = auth_user.email = email
        _apply_identity(target, identity)
        if active is not None:
            auth_user.is_active = active
        if password:
            auth_user.set_password(str(password))
            # Mot de passe connu de l'administrateur : l'utilisateur doit le remplacer.
            target.must_change_password = target.pk != actor.pk
        target.save()
        auth_user.save()
    return Response(_user_row(target))


@extend_schema(request=OBJ, responses=OBJ,
               description="Remplacer les lieux affectés {storeIds[], storageIds[]} (user.manage, RG-X6).")
@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def user_places(request, pk):
    """PUT /users/{id}/places — affectations aux points de vente et dépôts (RG-X6).

    Remplace l'ensemble : ce qui n'est plus listé est retiré **logiquement** (``isDeleted``,
    RG-X2), ce qui est nouveau est créé ou réactivé. Lieux bornés à la société."""
    from places.models import Storage, Store, UserStorage, UserStore

    actor, err = _manager_or_403(request)
    if err:
        return err
    target = _target(actor, pk)
    if target is None:
        return _err("NOT_FOUND", "utilisateur introuvable", 404)

    def ids(key):
        raw = request.data.get(key, [])
        if not isinstance(raw, list) or not all(isinstance(x, int) for x in raw):
            raise ValueError(key)
        return set(raw)

    try:
        store_ids, storage_ids = ids("storeIds"), ids("storageIds")
    except ValueError as exc:
        return Response({"code": "BAD_REQUEST", "message": f"{exc} : liste d'identifiants attendue"},
                        status=400)
    known_stores = set(Store.objects.filter(company=actor.company, is_deleted=False, pk__in=store_ids)
                       .values_list("pk", flat=True))
    known_storages = set(Storage.objects.filter(company=actor.company, is_deleted=False,
                                                pk__in=storage_ids).values_list("pk", flat=True))
    if known_stores != store_ids or known_storages != storage_ids:
        return Response({"code": "NOT_FOUND", "rule": "RG-X6",
                         "message": "lieu inconnu ou d'une autre société",
                         "details": {"storeIds": sorted(store_ids - known_stores),
                                     "storageIds": sorted(storage_ids - known_storages)}}, status=404)

    def sync_links(model, fk, wanted):
        for link in model.objects.filter(user=target.anchor):
            keep = getattr(link, f"{fk}_id") in wanted
            if link.is_deleted == keep:  # à réactiver ou à retirer
                link.is_deleted = not keep
                link.save(update_fields=["is_deleted", "updated_at"])
        have = set(model.objects.filter(user=target.anchor).values_list(f"{fk}_id", flat=True))
        for place_id in wanted - have:
            model.objects.create(user=target.anchor, insert_by=actor.anchor,
                                 insert_date=dt.date.today(), **{f"{fk}_id": place_id})

    with transaction.atomic():
        sync_links(UserStore, "store", store_ids)
        sync_links(UserStorage, "storage", storage_ids)
    return Response(_user_row(target))


@extend_schema(request=OBJ, responses=OBJ,
               description="Attribuer un rôle {roleId} ou {code} à un utilisateur (user.manage).")
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def user_roles(request, pk):
    """POST /users/{id}/roles."""
    actor, err = _manager_or_403(request)
    if err:
        return err
    target = _target(actor, pk)
    if target is None:
        return _err("NOT_FOUND", "utilisateur introuvable", 404)
    ref = request.data.get("roleId", request.data.get("code"))
    role = _resolve_role(actor, ref)
    if role is None:
        return _err("NOT_FOUND", "rôle inconnu", 404)
    err = _assign_guard(actor, role)
    if err:
        return err
    _grant(actor, target, role)
    return Response(_user_row(target), status=201)


@extend_schema(responses=OBJ, description="Retirer un rôle (user.manage) : suppression logique (RG-X2).")
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def user_role_remove(request, pk, role_id):
    """DELETE /users/{id}/roles/{roleId}. Le lien est supprimé logiquement."""
    actor, err = _manager_or_403(request)
    if err:
        return err
    target = _target(actor, pk)
    if target is None:
        return _err("NOT_FOUND", "utilisateur introuvable", 404)
    link = (UserRole.objects.filter(user=target.anchor, role_id=role_id, role__company=actor.company,
                                    is_deleted=False).select_related("role").first())
    if link is None:
        return _err("NOT_FOUND", "rôle non attribué", 404)
    if link.role.is_system:
        if not actor.is_owner():
            return _err("FORBIDDEN", "seul un propriétaire peut retirer le rôle propriétaire", 403)
        if target.pk == actor.pk:
            return _err("SELF_LOCKOUT", "vous ne pouvez pas retirer votre propre rôle propriétaire", 422)
        if target.auth_user.is_active and _active_owners(actor.company) <= 1:
            return _err("LAST_OWNER", "la société doit garder au moins un propriétaire actif", 422)
    link.is_deleted = True
    link.save(update_fields=["is_deleted", "updated_at"])
    return Response(_user_row(target))
