"""Normalisation d'un numéro malgache (RG-V11) → format ``+261XXXXXXXXX``."""
import re


def normalize_malagasy_phone(raw: str) -> str:
    """Accepte ``0XXXXXXXXX`` (10 chiffres) ou ``+261XXXXXXXXX`` ; renvoie ``+261XXXXXXXXX``.

    Lève ``ValueError`` si le numéro n'est pas valide.
    """
    digits = re.sub(r"[\s.\-]", "", (raw or "").strip())
    if re.fullmatch(r"0\d{9}", digits):
        return "+261" + digits[1:]
    if re.fullmatch(r"\+261\d{9}", digits):
        return digits
    if re.fullmatch(r"261\d{9}", digits):
        return "+" + digits
    raise ValueError(f"numéro malgache invalide : {raw!r}")
