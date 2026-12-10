"""Rôles propres à chaque société + privilèges (RG-X6, point B tranché le 10/12).

Les rôles globaux d'avant deviennent, pour chaque société, des rôles de départ porteurs des
privilèges de l'ancienne matrice : chaque utilisateur garde exactement ses droits.
"""
import uuid

import django.db.models.deletion
from django.db import migrations, models


def to_company_roles(apps, schema_editor):
    from accounts.privileges import install_default_roles

    Company = apps.get_model("company", "Company")
    Role = apps.get_model("company", "Role")
    RolePrivilege = apps.get_model("company", "RolePrivilege")
    UserRole = apps.get_model("company", "UserRole")
    Account = apps.get_model("accounts", "Account")

    per_company = {
        c.pk: install_default_roles(c, role_model=Role, privilege_model=RolePrivilege)
        for c in Company.objects.all()
    }
    for link in UserRole.objects.filter(role__company__isnull=True).select_related("role"):
        account = Account.objects.filter(anchor_id=link.user_id).first()
        if account is None:  # ancre sans compte : aucun accès possible, lien sans objet
            link.delete()
            continue
        roles = per_company[account.company_id]
        old = link.role
        if old.code not in roles:  # rôle global hors matrice : recopié, sans privilège
            roles[old.code] = Role.objects.create(
                company_id=account.company_id, code=old.code, name=old.name,
                description=old.description, is_active=old.is_active,
            )
        link.role = roles[old.code]
        link.save(update_fields=["role"])
    Role.objects.filter(company__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("company", "0001_initial"),
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="role", name="code", field=models.CharField(max_length=30),
        ),
        migrations.AddField(
            model_name="role", name="company",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE,
                                    related_name="roles", to="company.company"),
        ),
        migrations.AddField(
            model_name="role", name="is_system", field=models.BooleanField(default=False),
        ),
        migrations.CreateModel(
            name="RolePrivilege",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False,
                                           verbose_name="ID")),
                ("uuid", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("synced_at", models.DateTimeField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("privilege_code", models.CharField(max_length=50)),
                ("insert_date", models.DateField(blank=True, null=True)),
                ("insert_by", models.ForeignKey(blank=True, null=True,
                                                on_delete=django.db.models.deletion.SET_NULL,
                                                related_name="+", to="company.user")),
                ("role", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                           related_name="privileges", to="company.role")),
            ],
            options={
                "constraints": [models.UniqueConstraint(fields=("role", "privilege_code"),
                                                        name="unq_roleprivilege_role_privilege")],
            },
        ),
        migrations.RunPython(to_company_roles, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="role", name="company",
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                    related_name="roles", to="company.company"),
        ),
        migrations.AddConstraint(
            model_name="role",
            constraint=models.UniqueConstraint(fields=("company", "code"), name="unq_role_company_code"),
        ),
    ]
