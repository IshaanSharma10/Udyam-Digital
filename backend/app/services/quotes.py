"""Wraps core.engine.build_bundle and keeps an in-memory quote_id -> result map for orders.

Also supports removing one of the *optional* items from a quote ("Chain Connect" etc. each have
a fixed set of core items plus a short list of optional add-ons - core.engine.TEMPLATES already
names that list as its "drop order for budget fit"). Removing one re-prices the remaining items
with core.engine.price_position itself - the exact same per-item pricing rule the engine would
use for that bundle size - so no price here is invented outside the engine; we only decide which
items are in the bundle, never what any of them costs.
"""
import datetime as dt
import uuid

from core.engine import GST_RATE, TODAY, Profile, TEMPLATES, build_bundle, load_catalogue, price_position

_CATALOGUE = None
_QUOTES: dict[str, dict] = {}
_PROFILES: dict[str, Profile] = {}


def catalogue():
    global _CATALOGUE
    if _CATALOGUE is None:
        _CATALOGUE = load_catalogue()
    return _CATALOGUE


def _dropped_detail(dropped_ids: list[str], cat):
    return [{"id": pid, "name": cat.loc[pid].product_name} for pid in dropped_ids if pid in cat.index]


def make_quote(profile: Profile) -> dict:
    cat = catalogue()
    result = build_bundle(profile, cat=cat)
    quote_id = f"Q-{uuid.uuid4().hex[:10].upper()}"
    template = result["template"]
    optional_ids = TEMPLATES[template][2]
    result = {
        **result,
        "quote_id": quote_id,
        "dropped_for_budget_detail": _dropped_detail(result["dropped_for_budget"], cat),
        "optional_item_ids": optional_ids,
        "removed_by_user": [],
    }
    _QUOTES[quote_id] = result
    _PROFILES[quote_id] = profile
    return result


def get_quote(quote_id: str):
    return _QUOTES.get(quote_id)


def _reprice(items_raw: list[dict], cat) -> list[dict]:
    """Same per-item pricing rule as core.engine.build_bundle's own price() closure: unit price
    depends only on how many items end up in the bundle, via the engine's own price_position."""
    n = len(items_raw)
    out = []
    for it in items_raw:
        r = cat.loc[it["id"]]
        unit_price = round(price_position(n, r.price_min_inr_per_month, r.price_max_inr_per_month))
        out.append({
            **it,
            "unit_price": unit_price,
            "line_monthly": unit_price * it["qty"],
            "setup": int(r.one_time_setup_inr) * it["qty"],
            "min_contract": int(r.min_contract_months),
            "install_days": int(r.typical_install_days),
        })
    return out


def customize_quote(quote_id: str, remove_item_ids: list[str]):
    """Rebuild the quote from the same profile, with the given optional item ids removed, and
    everything else re-priced exactly as the engine would price that smaller bundle. Returns a
    new quote (new quote_id) or None if quote_id is unknown."""
    profile = _PROFILES.get(quote_id)
    if profile is None:
        return None
    cat = catalogue()
    base = build_bundle(profile, cat=cat)
    template = base["template"]
    optional_ids = set(TEMPLATES[template][2])
    remove_set = set(remove_item_ids) & optional_ids  # only ever remove items the engine itself
    # flagged as optional for this template - core items can't be removed this way.

    raw_items = [{"id": it["id"], "name": it["name"], "qty": it["qty"], "unit": it["unit"], "reason": it["reason"]}
                 for it in base["items"] if it["id"] not in remove_set]

    # Safety net: drop any item whose dependency requirement is no longer met by what's left
    # (none of the current templates' optional items depend on each other, but future catalogue
    # changes might add one - this mirrors the engine's own dependency check, never adds a
    # replacement, since the user explicitly chose to remove something).
    changed = True
    while changed:
        changed = False
        ids = {i["id"] for i in raw_items}
        for it in list(raw_items):
            need = [x for x in cat.loc[it["id"]].requires_one_of.split("|") if x]
            if need and not (ids & set(need)):
                raw_items.remove(it)
                changed = True

    priced = _reprice(raw_items, cat)
    monthly = sum(x["line_monthly"] for x in priced)
    lo = sum(cat.loc[x["id"]].price_min_inr_per_month * x["qty"] for x in priced)
    hi = sum(cat.loc[x["id"]].price_max_inr_per_month * x["qty"] for x in priced)
    install = max((x["install_days"] for x in priced), default=0)
    monthly_incl_gst = round(monthly * (1 + GST_RATE))
    setup_total = sum(x["setup"] for x in priced)

    new_quote_id = f"Q-{uuid.uuid4().hex[:10].upper()}"
    removed_detail = [
        {"id": it["id"], "name": it["name"], "reason": it["reason"], "unit_price": it["unit_price"]}
        for it in base["items"] if it["id"] in remove_set
    ]
    result = {
        **base,
        "items": priced,
        "monthly_before_gst": monthly,
        "gst": round(monthly * GST_RATE),
        "monthly_incl_gst": monthly_incl_gst,
        "setup_total": setup_total,
        "catalogue_range": (int(lo), int(hi)),
        "contract_months": max((x["min_contract"] for x in priced), default=0),
        "install_days": install,
        "expected_activation": (TODAY + dt.timedelta(days=install + 1)).isoformat(),
        "within_budget": (profile.budget_inr is None) or (monthly_incl_gst <= profile.budget_inr),
        "first_month_total": monthly_incl_gst + round(setup_total * (1 + GST_RATE)),
        "quote_id": new_quote_id,
        "dropped_for_budget_detail": _dropped_detail(base["dropped_for_budget"], cat),
        "optional_item_ids": list(optional_ids),
        "removed_by_user": removed_detail,
    }
    _QUOTES[new_quote_id] = result
    _PROFILES[new_quote_id] = profile
    return result
