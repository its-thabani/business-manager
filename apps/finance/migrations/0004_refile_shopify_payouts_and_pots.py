"""Re-file bank rows the rules got wrong, once.

1. Since September 2026 Shopify Payments deposits arrive as "SHOPIFY INC"
   and the ported "Shopify" rule filed them as Store Hosting. Money *in*
   from Shopify is a payout.
2. Monzo pot transfers ("Ad Spend Pot") were left uncategorised; they are
   her own money moving, like the existing Reserve Pot rule (EXCLUDE).

Only rows set by a rule or never categorised are touched. Anything chosen
by hand (locked) is left exactly as it is.
"""

from django.db import migrations


def refile(apps, schema_editor):
    Category = apps.get_model("finance", "Category")
    BankTransaction = apps.get_model("finance", "BankTransaction")

    payout = Category.objects.filter(name="Shopify Payout").first()
    if payout is not None:
        rows = BankTransaction.objects.filter(amount__gt=0, is_category_locked=False).filter(
            category_source__in=["RULE", "UNCATEGORISED"]
        )
        for txn in rows.iterator():
            text = f"{txn.counterparty} {txn.description}".lower()
            if "shopify" in text and (txn.category_id is None or txn.category_id != payout.pk):
                txn.category_id = payout.pk
                txn.category_source = "RULE"
                txn.matched_rule_id = None
                txn.save(update_fields=["category", "category_source", "matched_rule", "updated_at"])

    exclude = Category.objects.filter(name="EXCLUDE").first()
    if exclude is not None:
        rows = BankTransaction.objects.filter(category__isnull=True, is_category_locked=False)
        for txn in rows.iterator():
            if " ".join(txn.counterparty.split()).lower().endswith(" pot"):
                txn.category_id = exclude.pk
                txn.category_source = "RULE"
                txn.save(update_fields=["category", "category_source", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("finance", "0003_seeded_default")]
    operations = [migrations.RunPython(refile, migrations.RunPython.noop)]
