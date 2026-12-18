"""Where every page sits in the sidebar, and which pages share a tab strip.

Five groups instead of seventeen equal links: the things checked often
(Overview, Cash & profit, Payouts, Pricing) are near the top, and setup
pages sit under Settings.
"""

from __future__ import annotations

SECTIONS: list[tuple[str, list[tuple[str, str, str]]]] = [
    ("", [("overview", "Overview", "/")]),
    (
        "Money",
        [
            ("money", "Cash & profit", "/money/"),
            ("transactions", "Transactions", "/money/transactions/"),
            ("payouts", "Shopify payouts", "/payouts/"),
            ("reconciliation", "Printer bills", "/reconciliation/"),
        ],
    ),
    (
        "Products",
        [
            ("pricing", "Pricing", "/pricing/"),
            ("products", "Products", "/products/"),
            ("groups", "Groups", "/groups/"),
        ],
    ),
    (
        "Shop",
        [
            ("shop", "Visitors", "/shop/"),
            ("orders", "Orders", "/orders/"),
            ("customers", "Customers", "/customers/"),
        ],
    ),
    (
        "Settings",
        [
            ("integrations", "Data & sync", "/integrations/"),
            ("categories", "Categories", "/categories/"),
            ("mapping", "Product mapping", "/mapping/"),
            ("guide", "Help", "/guide/"),
        ],
    ),
]

# Pages reached by a tab rather than the sidebar, and the sidebar item they belong to.
PARENT = {
    "cash": "money",
    "insights": "overview",
    "price": "pricing",
    "simulate": "pricing",
    "discounts": "orders",
    "refunds": "orders",
    "shipping": "orders",
    "blanks": "mapping",
    "uncategorised": "transactions",
    "expenses": "transactions",
}

TABS: dict[str, list[tuple[str, str, str]]] = {
    "pricing": [
        ("pricing", "Margins", "/pricing/"),
        ("price", "Price a new product", "/price/"),
        ("simulate", "What if…", "/simulate/"),
    ],
    "orders": [
        ("orders", "Orders", "/orders/"),
        ("discounts", "Discounts", "/discounts/"),
        ("refunds", "Refunds", "/refunds/"),
        ("shipping", "Shipping", "/shipping/"),
    ],
    "mapping": [
        ("mapping", "Products", "/mapping/"),
        ("blanks", "Blanks", "/mapping/blanks/"),
    ],
    "transactions": [
        ("transactions", "All transactions", "/money/transactions/"),
        ("expenses", "Spending by category", "/expenses/"),
    ],
}

# Tabs that keep the chosen date range when switching.
RANGED_TABS = {"orders", "discounts", "refunds", "shipping", "expenses", "transactions"}

# Sidebar names win over tab names ("Pricing", not its first tab "Margins").
TITLES = {key: label for tabs in TABS.values() for key, label, _ in tabs}
TITLES.update({key: label for _, items in SECTIONS for key, label, _ in items})
TITLES.update({"price": "Price a new product", "simulate": "What if…", "blanks": "Blanks"})
TITLES.update({"cash": "Cash & profit", "insights": "Overview", "uncategorised": "Needs a category"})
TITLES.update({"expenses": "Spending by category"})


def section_for(nav: str | None) -> str | None:
    if not nav:
        return None
    return PARENT.get(nav, nav)
