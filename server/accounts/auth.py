"""Authentification JWT (§13.2). ``/auth/token`` délègue à SimpleJWT ; ``/auth/me`` expose
le contexte (société, rôles, points de vente et dépôts autorisés), ``/auth/logout`` blackliste
le jeton de renouvellement.
"""
from __future__ import annotations

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

OBJ = OpenApiTypes.OBJECT
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from company.models import CompanySetting
from places.models import Storage, Store

from accounts import invitations, places
from .permissions import account_of


@extend_schema(request=OBJ, responses=OBJ, description="Révoque le jeton de renouvellement (blacklist).")
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout(request):
    """POST /auth/logout — révoque le jeton de renouvellement (blacklist)."""
    token = request.data.get("refresh")
    if not token:
        return Response({"code": "BAD_REQUEST", "message": "refresh obligatoire"}, status=400)
    try:
        RefreshToken(token).blacklist()
    except TokenError:
        return Response({"code": "INVALID_TOKEN", "message": "jeton invalide"}, status=400)
    return Response(status=status.HTTP_205_RESET_CONTENT)


@extend_schema(responses=OBJ, description="Société, rôles, points de vente et dépôts, paramètres.")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    """GET /auth/me — société, rôles, points de vente et dépôts, paramètres (RG-X6)."""
    account = account_of(request)
    if account is None:
        return Response(
            {"code": "NO_ACCOUNT", "message": "aucun compte lié à cet utilisateur"}, status=403
        )
    company = account.company
    settings_map = {
        s.setting_key: s.setting_value
        for s in CompanySetting.objects.filter(company=company)
    }
    # Lieux **autorisés** (RG-X6) : tous pour gérant / propriétaire, sinon les lieux affectés.
    stores = places.scope(Store.objects.filter(company=company, is_deleted=False), account, store="pk")
    storages = places.scope(Storage.objects.filter(company=company, is_deleted=False), account,
                            storage="pk")
    return Response({
        "user": {"username": request.user.username, "email": request.user.email,
                 "uuid": str(account.anchor.uuid)},
        "mustChangePassword": account.must_change_password,
        "company": {"id": company.pk, "uuid": str(company.uuid), "name": company.name},
        "roles": sorted(account.role_codes()),
        "privileges": sorted(account.privileges()),
        "stores": [{"id": s.pk, "uuid": str(s.uuid), "name": s.name} for s in stores],
        "storages": [{"id": s.pk, "uuid": str(s.uuid), "name": s.name} for s in storages],
        "settings": settings_map,
    })


@extend_schema(request=OBJ, responses=OBJ, description="Changer son mot de passe (oldPassword, newPassword).")
@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def change_password(request):
    """PUT /auth/me/password — changer son mot de passe."""
    old = request.data.get("oldPassword")
    new = request.data.get("newPassword")
    if not new:
        return Response({"code": "BAD_REQUEST", "message": "newPassword obligatoire"}, status=400)
    if not request.user.check_password(old or ""):
        return Response({"code": "WRONG_PASSWORD", "message": "mot de passe actuel incorrect"}, status=400)
    if len(new) < 8:
        return Response({"code": "WEAK_PASSWORD", "message": "au moins 8 caractères"}, status=400)
    if new == old:
        return Response({"code": "SAME_PASSWORD",
                         "message": "le nouveau mot de passe doit être différent de l'actuel"},
                        status=400)
    request.user.set_password(new)
    request.user.save(update_fields=["password"])
    account = account_of(request)
    if account is not None and account.must_change_password:
        account.must_change_password = False
        account.save(update_fields=["must_change_password"])
    return Response({"status": "ok"})


@extend_schema(request=OBJ, responses=OBJ,
               description="Lien d'invitation : GET ?uid=&token= le vérifie ; POST {uid, token, password} "
                           "active le compte avec le mot de passe choisi (public, usage unique).")
@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def activate(request):
    """GET / POST /auth/activate — activation d'un compte invité par email."""
    data = request.query_params if request.method == "GET" else request.data
    auth_user = invitations.resolve(data.get("uid"), data.get("token"))
    if auth_user is None:
        return Response({"code": "INVALID_LINK",
                         "message": "lien d'activation invalide, déjà utilisé ou expiré"}, status=400)
    if request.method == "GET":
        return Response({"username": auth_user.username, "email": auth_user.email})
    password = data.get("password") or ""
    if len(password) < 8:
        return Response({"code": "WEAK_PASSWORD", "message": "au moins 8 caractères"}, status=400)
    auth_user.set_password(password)
    auth_user.save(update_fields=["password"])
    return Response({"username": auth_user.username})
