import pytest

from customers.phone import normalize_malagasy_phone


@pytest.mark.parametrize("raw,expected", [
    ("0341234567", "+261341234567"),
    ("+261341234567", "+261341234567"),
    ("261341234567", "+261341234567"),
    ("034 12 345 67", "+261341234567"),
    ("034-12-345-67", "+261341234567"),
])
def test_normalize_valid(raw, expected):
    assert normalize_malagasy_phone(raw) == expected


# RG-V11 définit « 10 chiffres commençant par 0 » (sans restreindre le préfixe opérateur).
@pytest.mark.parametrize("raw", ["12345", "034123456", "+33123456789", "", "abcdefghij"])
def test_normalize_invalid(raw):
    with pytest.raises(ValueError):
        normalize_malagasy_phone(raw)
