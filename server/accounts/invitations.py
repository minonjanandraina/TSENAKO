"""Invitation par email, activation de compte et mot de passe oublié.

L'administrateur crée l'utilisateur avec son email : le compte n'a **pas de mot de passe
utilisable** tant que l'utilisateur n'a pas suivi le lien reçu et choisi le sien.

Le jeton (dérivé de ``PasswordResetTokenGenerator``) dépend du mot de passe et de
``is_active`` : il devient caduc dès l'activation (usage unique), dès que le compte est
désactivé, et dès qu'une invitation est renvoyée. Validité : ``PASSWORD_RESET_TIMEOUT``.

**Mot de passe oublié** (compte déjà actif) : lien distinct (``/reset-password``, autre sel),
valable ``RESET_LINK_HOURS`` heures, caduc dès que le mot de passe change ou après une
connexion. Un compte jamais activé reçoit à la place un nouveau lien d'activation.

Tous les emails sont signés du nom de la plateforme (``SITE_NAME``).
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes, force_str
from django.utils.http import base36_to_int, urlsafe_base64_decode, urlsafe_base64_encode

log = logging.getLogger(__name__)


class InvitationTokenGenerator(PasswordResetTokenGenerator):
    key_salt = "tsenako.accounts.invitation"

    def _make_hash_value(self, user, timestamp):
        return f"{user.pk}{user.password}{timestamp}{user.is_active}{user.email}"


invitation_token = InvitationTokenGenerator()

RESET_LINK_HOURS = 2


class PasswordResetToken(PasswordResetTokenGenerator):
    """Lien « mot de passe oublié » : caduc après changement du mot de passe ou connexion."""

    key_salt = "tsenako.accounts.password-reset"

    def _make_hash_value(self, user, timestamp):
        login = "" if user.last_login is None else user.last_login.replace(microsecond=0, tzinfo=None)
        return f"{user.pk}{user.password}{login}{timestamp}{user.is_active}{user.email}"

    def check_token(self, user, token):
        if not super().check_token(user, token):
            return False
        try:  # durée plus courte que celle des invitations
            ts = base36_to_int(token.split("-")[0])
        except ValueError:
            return False
        return self._num_seconds(self._now()) - ts <= RESET_LINK_HOURS * 3600


reset_token = PasswordResetToken()


def _signature() -> str:
    return f"\n\n—\nL'équipe {settings.SITE_NAME}"


def _send(to: str, subject: str, body: str, what: str) -> bool:
    try:
        send_mail(subject, body + _signature(), None, [to])
    except Exception:  # SMTP indisponible : l'action pourra être relancée
        log.exception("échec d'envoi (%s) à %s", what, to)
        return False
    return True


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
    return _send(auth_user.email, subject, body, "invitation")


def send_password_reset(auth_user) -> bool:
    """Envoie le lien « mot de passe oublié » d'un compte actif. Vrai si envoyé."""
    uid = urlsafe_base64_encode(force_bytes(auth_user.pk))
    link = f"{settings.WEB_BASE_URL}/reset-password?uid={uid}&token={reset_token.make_token(auth_user)}"
    site = settings.SITE_NAME
    body = (
        f"Bonjour,\n\n"
        f"Une demande de réinitialisation du mot de passe de votre compte {site} a été faite.\n"
        f"Pour choisir un nouveau mot de passe, ouvrez ce lien (valable {RESET_LINK_HOURS} h) :\n\n"
        f"{link}\n\n"
        f"Votre identifiant de connexion est : {auth_user.username}\n\n"
        f"Si vous n'avez rien demandé, ignorez ce message : votre mot de passe reste inchangé."
    )
    return _send(auth_user.email, f"{site} — réinitialisez votre mot de passe", body, "réinitialisation")


def _user_from_uid(uid: str):
    from django.contrib.auth.models import User as AuthUser

    try:
        pk = int(force_str(urlsafe_base64_decode(uid or "")))
    except (TypeError, ValueError, OverflowError):
        return None
    return AuthUser.objects.filter(pk=pk).first()


def resolve_reset(uid: str, token: str):
    """``auth.User`` actif correspondant au lien « mot de passe oublié », ou ``None``."""
    user = _user_from_uid(uid)
    if user is None or not user.is_active or is_pending(user):
        return None
    return user if reset_token.check_token(user, token or "") else None


def resolve(uid: str, token: str):
    """``auth.User`` invité correspondant au lien, ou ``None`` (lien invalide ou périmé)."""
    user = _user_from_uid(uid)
    if user is None or not user.is_active or not is_pending(user):
        return None
    return user if invitation_token.check_token(user, token or "") else None
