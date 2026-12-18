"""Sidebar, tab strip and page title, driven by ``apps.web.navigation``."""

from __future__ import annotations

from django import template

from apps.web import navigation

register = template.Library()


@register.inclusion_tag("web/_sidebar.html", takes_context=True)
def sidebar(context, nav=None):
    current = navigation.section_for(nav)
    return {
        "sections": [
            (title, [{"key": key, "label": label, "url": url, "on": key == current} for key, label, url in items])
            for title, items in navigation.SECTIONS
        ],
        "user": context.get("user"),
        "data_updated_at": context.get("data_updated_at"),
        "csrf_token": context.get("csrf_token"),
    }


@register.inclusion_tag("web/_tabs.html", takes_context=True)
def tabs(context, nav=None):
    current = navigation.section_for(nav)
    strip = navigation.TABS.get(current or "", [])
    if not strip and nav in navigation.TABS:
        strip = navigation.TABS[nav]
    query = context.get("range_query", "")
    items = []
    for key, label, url in strip:
        if key in navigation.RANGED_TABS and query:
            url = f"{url}?{query}"
        items.append({"key": key, "label": label, "url": url, "on": key == nav})
    return {"items": items if len(items) > 1 else []}


@register.simple_tag
def page_title(nav=None):
    return navigation.TITLES.get(nav or "", "")
