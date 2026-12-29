"""Invitation par email et activation de compte.

L'administrateur crée l'utilisateur avec son email : le compte n'a **pas de mot de passe
utilisable** tant que l'utilisateur n'a pas suivi le lien reçu et choisi le sien.

Le jeton (dérivé de ``PasswordResetTokenGenerator``) dépend du mot de passe et de
``is_active`` : il devient caduc dès l'activation (usage unique), dès que le compte est
désactivé, et dès qu'une invitation est renvoyée. Validité : ``PASSWORD_RESET_TIMEOUT``.
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

log = logging.getLogger(__name__)


class InvitationTokenGenerator(PasswordResetTokenGenerator):
    key_salt = "tsenako.accounts.invitation"

    def _make_hash_value(self, user, timestamp):
        return f"{user.pk}{user.password}{timestamp}{user.is_active}{user.email}"


invitation_token = InvitationTokenGenerator()


def is_pending(auth_user) -> bool:
    """Invité mais pas encore activé : aucun mot de passe utilisable."""
    return not auth_user.has_usable_password()


def activation_link(auth_user) -> str:
    uid = urlsafe_base64_encode(force_bytes(auth_user.pk))
    token = invitation_token.make_token(auth_user)
    return f"{settings.WEB_BASE_URL}/activate?uid={uid}&token={token}"


def send_invitation(account, *, signup: bool = False) -> bool:
    """(Ré)envoie le lien d'activation ; invalide les liens précédents. Vrai si envoyé.

    ``signup`` : message de bienvenue d'une inscription en libre-service (RG-X14) au lieu
    de l'invitation par un administrateur."""
    auth_user = account.auth_user
    auth_user.set_unusable_password()  # nouveau sel → les anciens liens ne valent plus
    auth_user.save(update_fields=["password"])
    hours = settings.PASSWORD_RESET_TIMEOUT // 3600
    site = settings.SITE_NAME
    if signup:
        subject = f"{site} — confirmez votre inscription"
        intro = (f"Bienvenue sur {site} ! L'espace de {account.company.name} est prêt.\n"
                 f"Pour confirmer votre adresse et choisir votre mot de passe, ouvrez ce lien "
                 f"(valable {hours} h) :")
    else:
        subject = f"{site} — activez votre compte"
        intro = (f"Un compte {site} a été créé pour vous chez {account.company.name}.\n"
                 f"Pour l'activer et choisir votre mot de passe, ouvrez ce lien (valable {hours} h) :")
    body = (
        f"Bonjour,\n\n{intro}\n\n"
        f"{activation_link(auth_user)}\n\n"
        f"Votre identifiant de connexion est : {auth_user.username}\n\n"
        f"Si vous n'attendiez pas ce message, ignorez-le."
    )
    try:
        send_mail(subject, body, None, [auth_user.email])
    except Exception:  # SMTP indisponible : le compte existe, l'invitation pourra être renvoyée
        log.exception("échec d'envoi de l'invitation à %s", auth_user.email)
        return False
    return True


def resolve(uid: str, token: str):
    """``auth.User`` invité correspondant au lien, ou ``None`` (lien invalide ou périmé)."""
    from django.contrib.auth.models import User as AuthUser

    try:
        pk = int(force_str(urlsafe_base64_decode(uid or "")))
    except (TypeError, ValueError, OverflowError):
        return None
    user = AuthUser.objects.filter(pk=pk).first()
    if user is None or not user.is_active or not is_pending(user):
        return None
    return user if invitation_token.check_token(user, token or "") else None
