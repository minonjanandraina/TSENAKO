"""Inscription en libre-service d'une entreprise (RG-X14) — ``POST /auth/signup``, public.

Gratuit, sans validation manuelle : le formulaire (entreprise, prénom, nom, email, téléphone)
crée la société et son propriétaire **sans mot de passe utilisable**, installe le minimum pour
vendre (``company.bootstrap``) et envoie un lien d'activation. Le propriétaire choisit son
mot de passe sur la page d'activation (même lien et même jeton que les invitations) : tant
qu'il ne l'a pas fait, personne ne peut se connecter au compte.

- Email déjà inscrit **et en attente** (propriétaire jamais activé) : le lien est renvoyé,
  rien d'autre ne change (formulaire resoumis après un email perdu).
- Email déjà utilisé par un compte actif ou par un invité d'une autre société : 409.
- **Statut légal (RG-X16)** : ``legalStatus`` = ``FORMAL`` (NIF 10 chiffres, STAT 17 chiffres,
  adresse du siège, forme juridique, RCS facultatif → ``Company`` + ``FormalRegistration``) ou
  ``INFORMAL`` (sans NIF/STAT : CIN 12 chiffres, date de délivrance, date et lieu de naissance,
  adresse de l'activité → ``InformalIdentity``). Le responsable doit être majeur (18 ans).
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
from company.models import Company, FormalRegistration, InformalIdentity, LegalForm, User

OBJ = OpenApiTypes.OBJECT
PHONE_RE = re.compile(r"^[0-9+()./ -]{6,30}$")
RULE = "RG-X14"
LEGAL_RULE = "RG-X16"
ADULT_AGE = 18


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


def _digits(value: str) -> str:
    """Numéro saisi avec espaces, points ou tirets → chiffres seuls."""
    return re.sub(r"[\s.\-/]", "", value)


def _date(data, key, label):
    raw = _text(data, key, 10)
    try:
        return dt.date.fromisoformat(raw), None
    except ValueError:
        return None, _legal_err(f"{label} : date invalide (AAAA-MM-JJ attendu)", key)


def _legal_err(message, field):
    body = {"code": "BAD_REQUEST", "rule": LEGAL_RULE, "message": message,
            "details": {"field": field}}
    return Response(body, status=400)


def _years_between(start: dt.date, end: dt.date) -> int:
    return end.year - start.year - ((end.month, end.day) < (start.month, start.day))


def _legal(data, today: dt.date):
    """Identification légale validée (RG-X16) : ``(dict, None)`` ou ``(None, réponse 400)``."""
    status = _text(data, "legalStatus", 10).upper()
    if status == "FORMAL":
        nif, stat = _digits(_text(data, "nif", 40)), _digits(_text(data, "stat", 60))
        if not re.fullmatch(r"\d{10}", nif):
            return None, _legal_err("NIF : 10 chiffres attendus", "nif")
        if not re.fullmatch(r"\d{17}", stat):
            return None, _legal_err("STAT : 17 chiffres attendus", "stat")
        address = _text(data, "address", 100)
        if not address:
            return None, _legal_err("adresse du siège obligatoire", "address")
        if len(address) > 100:
            return None, _legal_err("adresse : 100 caractères maximum", "address")
        legal_form = _text(data, "legalForm", 10).upper()
        if legal_form not in LegalForm.values:
            return None, _legal_err("forme juridique invalide", "legalForm")
        rcs = _text(data, "rcsNumber", 50)
        if len(rcs) > 50:
            return None, _legal_err("RCS : 50 caractères maximum", "rcsNumber")
        return {"status": status, "nif": nif, "stat": stat, "address": address,
                "legal_form": legal_form, "rcs_number": rcs}, None
    if status == "INFORMAL":
        cin = _digits(_text(data, "cinNumber", 30))
        if not re.fullmatch(r"\d{12}", cin):
            return None, _legal_err("numéro CIN : 12 chiffres attendus", "cinNumber")
        issued, err = _date(data, "cinIssueDate", "date de délivrance de la CIN")
        if err:
            return None, err
        born, err = _date(data, "birthDate", "date de naissance")
        if err:
            return None, err
        if issued > today:
            return None, _legal_err("la date de délivrance de la CIN ne peut pas être future",
                                    "cinIssueDate")
        if born >= issued:
            return None, _legal_err("la date de naissance doit précéder la délivrance de la CIN",
                                    "birthDate")
        if _years_between(born, today) < ADULT_AGE:
            return None, _legal_err(f"le responsable doit avoir au moins {ADULT_AGE} ans",
                                    "birthDate")
        place = _text(data, "birthPlace", 100)
        if not place or len(place) > 100:
            return None, _legal_err("lieu de naissance obligatoire (100 caractères maximum)",
                                    "birthPlace")
        address = _text(data, "activityAddress", 100)
        if not address or len(address) > 100:
            return None, _legal_err("adresse de l'activité obligatoire (100 caractères maximum)",
                                    "activityAddress")
        return {"status": status, "cin_number": cin, "cin_issue_date": issued,
                "birth_date": born, "birth_place": place, "activity_address": address}, None
    return None, _legal_err("indiquez si l'entreprise est formelle (NIF/STAT) ou informelle",
                            "legalStatus")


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

    today = dt.date.today()
    legal, err = _legal(data, today)
    if err:
        return err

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
        formal = legal["status"] == "FORMAL"
        company = Company.objects.create(
            name=values["companyName"], code=_company_code(values["companyName"]), owner=anchor,
            nif=legal["nif"] if formal else "", stat=legal["stat"] if formal else "",
            address=legal["address"] if formal else legal["activity_address"],
            creation_date=today,
        )
        if formal:
            FormalRegistration.objects.create(company=company, legal_form=legal["legal_form"],
                                              rcs_number=legal["rcs_number"])
        else:
            InformalIdentity.objects.create(
                company=company, cin_number=legal["cin_number"],
                cin_issue_date=legal["cin_issue_date"], birth_date=legal["birth_date"],
                birth_place=legal["birth_place"], activity_address=legal["activity_address"],
            )
        auth_user = AuthUser.objects.create(
            username=email, email=email,
            first_name=values["firstName"], last_name=values["lastName"],
        )
        auth_user.set_unusable_password()
        auth_user.save(update_fields=["password"])
        account = Account.objects.create(auth_user=auth_user, anchor=anchor, company=company,
                                         phone=values["phone"], job_title="Propriétaire")
        bootstrap_company(company, anchor, address=company.address)
    # Hors transaction : un SMTP en panne n'annule pas l'inscription (formulaire à resoumettre).
    return _sent_response(email, invitations.send_invitation(account, signup=True))
