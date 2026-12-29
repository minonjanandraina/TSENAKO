"""Inscription en libre-service d'une entreprise (RG-X14) — ``POST /auth/signup``, public.

Gratuit, sans validation manuelle : le formulaire (entreprise, prénom, nom, email, téléphone)
crée la société et son propriétaire **sans mot de passe utilisable**, installe le minimum pour
vendre (``company.bootstrap``) et envoie un lien d'activation. Le propriétaire choisit son
mot de passe sur la page d'activation (même lien et même jeton que les invitations) : tant
qu'il ne l'a pas fait, personne ne peut se connecter au compte.

- Email déjà inscrit **et en attente** (propriétaire jamais activé) : le lien est renvoyé,
  rien d'autre ne change (formulaire resoumis après un email perdu).
- Email déjà utilisé par un compte actif ou par un invité d'une autre société : 409.
- Anti-abus : limite par IP (``DEFAULT_THROTTLE_RATES["signup"]``) et champ piège
  ``website`` (invisible pour un humain ; rempli = robot → réponse factice, rien créé).
"""
from __future__ import annotations

import datetime as dt
import re
import secrets
import unicodedata

from django.contrib.auth.models import User as AuthUser
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import (
    api_view, authentication_classes, permission_classes, throttle_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from accounts import invitations
from accounts.models import Account
from company.bootstrap import bootstrap_company
from company.models import Company, User

OBJ = OpenApiTypes.OBJECT
PHONE_RE = re.compile(r"^[0-9+()./ -]{6,30}$")
RULE = "RG-X14"


class SignupThrottle(SimpleRateThrottle):
    """Limite par adresse IP du client (``NUM_PROXIES`` derrière nginx / Caddy)."""

    scope = "signup"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


def _err(code, message, status, field=None):
    body = {"code": code, "rule": RULE, "message": message}
    if field:
        body["details"] = {"field": field}
    return Response(body, status=status)


def _text(data, key, max_len):
    raw = data.get(key)
    return raw.strip()[:max_len + 1] if isinstance(raw, str) else ""


def _company_code(name: str) -> str:
    """Code court et unique dérivé du nom (``Épicerie Soa`` → ``EPICERIESO-3F2A``)."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Z0-9]+", "", ascii_name.upper())[:10] or "SOCIETE"
    while True:
        code = f"{base}-{secrets.token_hex(2).upper()}"
        if not Company.objects.filter(code=code).exists():
            return code


def _sent_response(email, sent):
    return Response({"status": "pending", "email": email, "emailSent": sent}, status=201)


@extend_schema(
    request=OBJ, responses=OBJ,
    description="Inscription gratuite d'une entreprise (companyName, firstName, lastName, email, "
                "phone) : crée la société et envoie un lien d'activation (RG-X14). Public.",
)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([SignupThrottle])
def signup(request):
    data = request.data
    if _text(data, "website", 200):  # champ piège : un robot l'a rempli
        return _sent_response((_text(data, "email", 254) or "").lower(), True)

    values = {
        "companyName": _text(data, "companyName", 100),
        "firstName": _text(data, "firstName", 150),
        "lastName": _text(data, "lastName", 150),
        "phone": _text(data, "phone", 30),
    }
    labels = {"companyName": "nom de l'entreprise", "firstName": "prénom", "lastName": "nom",
              "phone": "téléphone"}
    limits = {"companyName": 100, "firstName": 150, "lastName": 150, "phone": 30}
    for key, value in values.items():
        if not value:
            return _err("BAD_REQUEST", f"{labels[key]} obligatoire", 400, key)
        if len(value) > limits[key]:
            return _err("BAD_REQUEST", f"{labels[key]} : {limits[key]} caractères maximum", 400, key)
    if not PHONE_RE.match(values["phone"]):
        return _err("BAD_REQUEST", "numéro de téléphone invalide", 400, "phone")

    email = _text(data, "email", 254).lower()
    try:
        validate_email(email)
    except ValidationError:
        return _err("BAD_REQUEST", "adresse email invalide", 400, "email")

    existing = (AuthUser.objects.filter(username__iexact=email)
                | AuthUser.objects.filter(email__iexact=email)).first()
    if existing is not None:
        account = Account.objects.filter(auth_user=existing).select_related("company").first()
        if (account is not None and existing.is_active and invitations.is_pending(existing)
                and account.company.owner_id == account.anchor_id):
            # Inscription jamais confirmée : on renvoie le lien, sans rien modifier d'autre.
            return _sent_response(email, invitations.send_invitation(account, signup=True))
        return _err("EMAIL_TAKEN",
                    "un compte existe déjà avec cet email : connectez-vous ou utilisez "
                    "« mot de passe oublié » auprès de votre administrateur", 409, "email")

    with transaction.atomic():
        anchor = User.objects.create()
        company = Company.objects.create(
            name=values["companyName"], code=_company_code(values["companyName"]), owner=anchor,
            nif="", stat="", address="", creation_date=dt.date.today(),
        )
        auth_user = AuthUser.objects.create(
            username=email, email=email,
            first_name=values["firstName"], last_name=values["lastName"],
        )
        auth_user.set_unusable_password()
        auth_user.save(update_fields=["password"])
        account = Account.objects.create(auth_user=auth_user, anchor=anchor, company=company,
                                         phone=values["phone"], job_title="Propriétaire")
        bootstrap_company(company, anchor)
    # Hors transaction : un SMTP en panne n'annule pas l'inscription (formulaire à resoumettre).
    return _sent_response(email, invitations.send_invitation(account, signup=True))
