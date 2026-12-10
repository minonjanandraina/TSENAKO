"""RG-X6 (décidé 08/12) : un utilisateur limité sans affectation ne voit aucun lieu.

Pour ne rien casser à l'introduction de la règle, les utilisateurs **existants** des rôles
limités sont affectés à tous les lieux de leur société : vendeur / caissier → tous les points
de vente, agent dépôt / approvisionnement → tous les dépôts. Le propriétaire restreint
ensuite depuis l'administration. Les nouveaux utilisateurs partent sans affectation.
"""
import datetime as dt

from django.db import migrations

STORE_ROLES = {"SELLER", "CASHIER"}
STORAGE_ROLES = {"STORAGE_AGENT", "PURCHASING_AGENT"}


def assign(apps, schema_editor):
    Account = apps.get_model("accounts", "Account")
    UserRole = apps.get_model("company", "UserRole")
    Store = apps.get_model("places", "Store")
    Storage = apps.get_model("places", "Storage")
    UserStore = apps.get_model("places", "UserStore")
    UserStorage = apps.get_model("places", "UserStorage")
    today = dt.date.today()
    for acc in Account.objects.all():
        codes = set(
            UserRole.objects.filter(user_id=acc.anchor_id, is_deleted=False, role__is_active=True)
            .values_list("role__code", flat=True)
        )
        if codes & STORE_ROLES:
            for store in Store.objects.filter(company_id=acc.company_id, is_deleted=False):
                UserStore.objects.get_or_create(user_id=acc.anchor_id, store=store,
                                                defaults={"insert_date": today})
        if codes & STORAGE_ROLES:
            for storage in Storage.objects.filter(company_id=acc.company_id, is_deleted=False):
                UserStorage.objects.get_or_create(user_id=acc.anchor_id, storage=storage,
                                                  defaults={"insert_date": today})


class Migration(migrations.Migration):
    dependencies = [
        ("places", "0002_user_places"),
        ("accounts", "0001_initial"),
        ("company", "0001_initial"),
    ]
    operations = [migrations.RunPython(assign, migrations.RunPython.noop)]
