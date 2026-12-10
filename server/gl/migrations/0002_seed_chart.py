"""Pré-chargement du plan comptable PCG 2005 Madagascar et des types d'opération (RG-K5/K2).

Les comptes du socle sont marqués ``is_base`` (non modifiables par le marchand). Numéros
à faire valider par un comptable malgache (§12.9/§12.12-A). Migration réversible.
"""
from django.db import migrations

from gl.accounts import CHART, TRANSACTION_TYPES


def seed(apps, schema_editor):
    GlAccount = apps.get_model("gl", "GlAccount")
    GlAccountTransactionType = apps.get_model("gl", "GlAccountTransactionType")
    for code, name, gl_type in CHART:
        GlAccount.objects.update_or_create(
            code=code,
            defaults={"name": name, "gl_account_type": gl_type, "is_base": True, "is_active": True},
        )
    for code, name in TRANSACTION_TYPES:
        GlAccountTransactionType.objects.update_or_create(code=code, defaults={"name": name})


def unseed(apps, schema_editor):
    GlAccount = apps.get_model("gl", "GlAccount")
    GlAccountTransactionType = apps.get_model("gl", "GlAccountTransactionType")
    GlAccount.objects.filter(code__in=[c for c, _, _ in CHART], is_base=True).delete()
    GlAccountTransactionType.objects.filter(code__in=[c for c, _ in TRANSACTION_TYPES]).delete()


class Migration(migrations.Migration):
    dependencies = [("gl", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]
