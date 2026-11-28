"""Seasonal capacity boosts: a short, prorated-by-nothing-invented addition to an item relevant to
the business's segment, for a known Indian SMB seasonality window (festive rush, tax season, ...).

Real SMBs don't have flat demand year-round - a sweet shop needs more WhatsApp capacity for two
weeks around Diwali, a CA's client traffic triples in tax season - but every plan here is a flat
12-month commitment. This lets an *existing* order temporarily add units of a catalogue item it
already has (or add a new, already-eligible item), priced by the exact same
core.engine.price_position formula used everywhere else - re-pricing the WHOLE bundle at the new
item count, not inventing a separate "seasonal rate", since adding a brand-new item can shift every
other line's price too (price_position depends on how many distinct items are in the bundle).

The calendar below is our own business-rule data, not core logic - core.engine knows nothing about
seasons. TODAY is core.engine.TODAY (the app's simulated "today"), so which window (if any) is
"active" moves if TODAY is overridden via the TODAY env var, same as every other date in this app.
"""
import datetime as dt

from core.engine import GST_RATE, TODAY
from app.services.quotes import catalogue as get_catalogue, _reprice

# Segment for each template - the same mapping core.engine.SEG_TEMPLATE expresses the other way
# round (segment -> template); kept local since this module only ever goes template -> segment.
SEGMENT_BY_TEMPLATE = {
    "Office Pro": "prof",
    "Chain Connect": "multi",
    "Dukaan Starter": "micro",
    "Plant Connect": "mfg",
}

SEASONAL_WINDOWS = [
    {
        "key": "monsoon_enquiries",
        "label": "Monsoon season",
        "months": (6, 8),
        "segments": {"micro", "prof", "multi", "mfg"},
        "boost_product_id": "P15",  # WhatsApp Business API Starter
        "qty_increment": 1,
        "reason": "Monsoon keeps footfall indoors - extra WhatsApp API capacity helps you catch "
                  "online enquiries instead of losing them.",
    },
    {
        "key": "festive_rush",
        "label": "Festive season rush",
        "months": (10, 11),
        "segments": {"micro", "multi"},
        "boost_product_id": "P07",  # Business Postpaid 299
        "qty_increment": 2,
        "reason": "Festive footfall means extra staff on the floor - add temporary mobile lines for the rush.",
    },
    {
        "key": "tax_season",
        "label": "Tax filing season",
        "months": (1, 3),
        "segments": {"prof"},
        "boost_product_id": "P16",  # Cloud Email & Office Suite
        "qty_increment": 3,
        "reason": "Tax season brings in temporary staff and more client correspondence - add email "
                  "seats for the busy quarter.",
    },
    {
        "key": "dispatch_push",
        "label": "Year-end dispatch push",
        "months": (1, 3),
        "segments": {"mfg"},
        "boost_product_id": "P08",  # Business Postpaid 599
        "qty_increment": 3,
        "reason": "Year-end dispatch targets mean extra supervisors on the floor - add priority mobile lines.",
    },
]

_BY_KEY = {w["key"]: w for w in SEASONAL_WINDOWS}


def _active_window_for_segment(segment: str, today: dt.date):
    for w in SEASONAL_WINDOWS:
        lo, hi = w["months"]
        if segment in w["segments"] and lo <= today.month <= hi:
            return w
    return None


def window_end_date(window_key: str) -> dt.date:
    """The last day of the window's end month, in TODAY's year - when an applied boost lapses."""
    w = _BY_KEY[window_key]
    end_month = w["months"][1]
    year = TODAY.year
    if end_month == 12:
        return dt.date(year, 12, 31)
    return dt.date(year, end_month + 1, 1) - dt.timedelta(days=1)


def suggest_boost(quote: dict):
    """Given an order's stored quote, return a priced seasonal boost offer, or None if no window is
    currently active for this business's segment, or the boost item isn't in the catalogue."""
    segment = SEGMENT_BY_TEMPLATE.get(quote.get("template"))
    if not segment:
        return None
    window = _active_window_for_segment(segment, TODAY)
    if not window:
        return None
    cat = get_catalogue()
    pid = window["boost_product_id"]
    if pid not in cat.index:
        return None
    row = cat.loc[pid]

    base_raw = [{"id": i["id"], "name": i["name"], "qty": i["qty"], "unit": i["unit"], "reason": i["reason"]}
                for i in quote["items"]]
    existing = next((i for i in base_raw if i["id"] == pid), None)
    if existing:
        boosted_raw = [{**i, "qty": i["qty"] + window["qty_increment"]} if i["id"] == pid else i for i in base_raw]
    else:
        boosted_raw = base_raw + [{
            "id": pid, "name": row.product_name, "qty": window["qty_increment"],
            "unit": row.unit, "reason": window["reason"],
        }]

    before_monthly = sum(x["line_monthly"] for x in _reprice(base_raw, cat))
    after_monthly = sum(x["line_monthly"] for x in _reprice(boosted_raw, cat))
    added_monthly = after_monthly - before_monthly

    return {
        "window_key": window["key"],
        "label": window["label"],
        "reason": window["reason"],
        "product_id": pid,
        "product_name": row.product_name,
        "added_units": window["qty_increment"],
        "current_monthly_incl_gst": round(before_monthly * (1 + GST_RATE)),
        "boosted_monthly_incl_gst": round(after_monthly * (1 + GST_RATE)),
        "added_monthly_incl_gst": round(added_monthly * (1 + GST_RATE)),
    }
