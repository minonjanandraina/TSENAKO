"""Catégories produit propres à chaque société (multi-sociétés, décidé le 29/12).

Reprise des catégories existantes, jusque-là communes :
- une catégorie utilisée par une seule société (produits, ou sous-catégories) lui est attribuée ;
- utilisée par plusieurs sociétés : la première garde l'original, chaque autre reçoit une copie
  et ses produits y sont rattachés ;
- inutilisée : attribuée à la plus ancienne société (rien n'est perdu) ; s'il n'existe aucune
  société, elle est supprimée (elle ne pourrait appartenir à personne).
"""
import uuid

import django.db.models.deletion
from django.db import migrations, models


def _companies_of(ptype, Product, cache):
    """Sociétés utilisant la catégorie, via ses produits ou ceux de ses sous-catégories."""
    if ptype.pk in cache:
        return cache[ptype.pk]
    cache[ptype.pk] = set()  # garde-fou contre une boucle parent ↔ enfant
    found = set(Product.objects.filter(product_type=ptype).values_list("company_id", flat=True))
    for child in ptype.children.all():
        found |= _companies_of(child, Product, cache)
    cache[ptype.pk] = found
    return found


def assign_companies(apps, schema_editor):
    ProductType = apps.get_model("catalog", "ProductType")
    Product = apps.get_model("catalog", "Product")
    Company = apps.get_model("company", "Company")
    oldest = Company.objects.order_by("pk").first()
    cache = {}
    for ptype in ProductType.objects.order_by("pk"):
        companies = sorted(_companies_of(ptype, Product, cache))
        if not companies:
            if oldest is None:
                continue  # supprimée plus bas
            companies = [oldest.pk]
        ptype.company_id = companies[0]
        ptype.save(update_fields=["company"])
        for company_id in companies[1:]:
            copy = ProductType.objects.create(
                uuid=str(uuid.uuid4()), company_id=company_id, name=ptype.name, code=ptype.code,
                insert_date=ptype.insert_date, parent=None,
            )
            Product.objects.filter(product_type=ptype, company_id=company_id).update(product_type=copy)
    # Sous-catégorie rattachée à une autre société que son parent : on la remonte à la racine.
    for ptype in ProductType.objects.exclude(parent=None).select_related("parent"):
        if ptype.parent.company_id != ptype.company_id:
            ptype.parent = None
            ptype.save(update_fields=["parent"])
    ProductType.objects.filter(company=None).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0001_initial"),
        ("company", "0003_transfer_privileges"),
    ]

    operations = [
        migrations.AddField(
            model_name="producttype",
            name="company",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="product_types", to="company.company",
            ),
        ),
        migrations.RunPython(assign_companies, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="producttype",
            name="company",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="product_types", to="company.company",
            ),
        ),
    ]
