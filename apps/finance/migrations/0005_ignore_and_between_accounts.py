"""Plainer names for money that is not profit or loss.

* "EXCLUDE" becomes "Ignore": not business money, or money that went out and
  came back. Its ``legacy_name`` stays "EXCLUDE" so spreadsheet imports and the
  spreadsheet comparison still recognise it.
* A new "Between my accounts" category for transfers to and from her own
  savings, investment or personal accounts. Like "Ignore" it is left out of
  profit, but it says what the money was.

No transaction is re-filed here; existing rows keep their category.
"""

from django.db import migrations


def forwards(apps, schema_editor):
    Category = apps.get_model("finance", "Category")
    SeededDefault = apps.get_model("finance", "SeededDefault")

    old = Category.objects.filter(name="EXCLUDE").first()
    if old is not None and not Category.objects.filter(name="Ignore").exists():
        old.name = "Ignore"
        old.description = "Not business money, or money that went out and came back. Left out of profit."
        old.legacy_name = old.legacy_name or "EXCLUDE"
        old.save(update_fields=["name", "description", "legacy_name", "updated_at"])
        SeededDefault.objects.get_or_create(key="category:Ignore")

    # Only add the new category to a database that has already been seeded;
    # a fresh one gets it from seed_finance after migrating.
    if Category.objects.exists() and not Category.objects.filter(name="Between my accounts").exists():
        Category.objects.create(
            name="Between my accounts",
            kind="TRANSFER",
            description=(
                "Money moved to or from your own savings, investment or personal accounts and pots. "
                "Not income or spending."
            ),
            colour="#94A3B8",
            sort_order=49,
            is_active=True,
        )
        SeededDefault.objects.get_or_create(key="category:Between my accounts")


def backwards(apps, schema_editor):
    Category = apps.get_model("finance", "Category")
    ignore = Category.objects.filter(name="Ignore", legacy_name="EXCLUDE").first()
    if ignore is not None and not Category.objects.filter(name="EXCLUDE").exists():
        ignore.name = "EXCLUDE"
        ignore.save(update_fields=["name", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("finance", "0004_refile_shopify_payouts_and_pots")]
    operations = [migrations.RunPython(forwards, backwards)]
