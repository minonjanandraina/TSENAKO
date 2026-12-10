"""Transferts entre dépôts devenus documents (RG-S10, 10/12) : deux nouveaux privilèges.

Continuité des droits : tout rôle qui pouvait transférer avant (``stock.adjust``) reçoit
``transfer.send`` et ``transfer.receive``. Le rôle système OWNER les a déjà tous (calculé).
"""
from django.db import migrations

NEW = ("transfer.send", "transfer.receive")


def grant(apps, schema_editor):
    RolePrivilege = apps.get_model("company", "RolePrivilege")
    role_ids = RolePrivilege.objects.filter(privilege_code="stock.adjust").values_list("role_id", flat=True)
    for role_id in set(role_ids):
        for code in NEW:
            RolePrivilege.objects.get_or_create(role_id=role_id, privilege_code=code)


def revoke(apps, schema_editor):
    apps.get_model("company", "RolePrivilege").objects.filter(privilege_code__in=NEW).delete()


class Migration(migrations.Migration):
    dependencies = [("company", "0002_role_company_privileges")]
    operations = [migrations.RunPython(grant, revoke)]
