"""Orders: creation, stage timeline, the demo 'advance' stepper, and the post-activation
retention flow ("pause, don't cancel" - see DECISIONS.md). The pre-activation pipeline (`stage`)
and the post-activation lifecycle (`status`) are deliberately separate columns: an order reaches
"Activation" exactly once, but can be paused and resumed many times after that."""
import datetime as dt
import json
import uuid

from core.engine import GST_RATE, TODAY
from app.store import get_conn, now_iso, ORDER_STAGES
from app.services import quotes as quotes_service
from app.services import seasonal as seasonal_service
from app.services.emi import MIN_SETUP_FOR_EMI, setup_emi_plan
from app.services.full_story import normalize_gstin

# The hold fee is a documented, fixed business rule (like GST_RATE) - not computed per-request by
# an LLM or invented ad hoc. It is intentionally NOT routed through core.engine: core.engine prices
# *products*, and a pause is not a product, it's a servicing decision this app makes on top of it.
PAUSE_HOLD_RATE = 0.2
MAX_PAUSE_MONTHS = 3


def create_order(quote_id: str, consent_id: str, kyc_verdict: str, quote: dict, setup_emi_months: int = 1,
                  gstin: str | None = None) -> dict:
    order_id = f"O-{uuid.uuid4().hex[:10].upper()}"
    setup_total = quote.get("setup_total", 0)
    # Never trust the client's own setup_emi_months alone - emi_options() (what checkout actually
    # offers) already hides 3/6-month plans below MIN_SETUP_FOR_EMI, but a request could still ask
    # for one directly. Silently fall back to paying upfront rather than splitting a setup fee
    # that was never meant to be split.
    if setup_total < MIN_SETUP_FOR_EMI:
        setup_emi_months = 1
    plan = setup_emi_plan(setup_total, setup_emi_months)
    normalized_gstin = normalize_gstin(gstin) if gstin else None
    conn = get_conn()
    conn.execute(
        "INSERT INTO orders (order_id, quote_id, consent_id, kyc_verdict, quote_json, stage, "
        "expected_activation, created_at, setup_emi_months, setup_emi_plan_json, gstin) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (order_id, quote_id, consent_id, kyc_verdict, json.dumps(quote), ORDER_STAGES[0],
         quote.get("expected_activation"), now_iso(), setup_emi_months, json.dumps(plan), normalized_gstin),
    )
    if setup_emi_months > 1:
        conn.execute(
            "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
            (order_id, ORDER_STAGES[0],
             f"Setup fee split into {setup_emi_months} installments of {_money(plan[0])} "
             f"(0% - no interest added)",
             now_iso()),
        )
    conn.execute(
        "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
        (order_id, ORDER_STAGES[0], "Order placed", now_iso()),
    )
    conn.commit()
    conn.close()
    return get_order(order_id)


def get_order(order_id: str):
    conn = get_conn()
    o = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
    if not o:
        conn.close()
        return None
    events = conn.execute(
        "SELECT stage, message, created_at FROM events WHERE order_id = ? ORDER BY id", (order_id,)
    ).fetchall()
    conn.close()
    active_boost = None
    if o["active_boost_json"]:
        boost = json.loads(o["active_boost_json"])
        # Lazily treat a lapsed boost as gone the moment TODAY passes its end date - a pure read-time
        # filter, no write here, so get_order() never has a side effect.
        if dt.date.fromisoformat(boost["until"]) >= TODAY:
            active_boost = boost

    return {
        "order_id": o["order_id"],
        "quote_id": o["quote_id"],
        "consent_id": o["consent_id"],
        "kyc_verdict": o["kyc_verdict"],
        "stage": o["stage"],
        "stages": ORDER_STAGES,
        "expected_activation": o["expected_activation"],
        "created_at": o["created_at"],
        "status": o["status"],
        "paused_until": o["paused_until"],
        "pause_reason": o["pause_reason"],
        "active_boost": active_boost,
        "gstin": o["gstin"],
        # The order's own priced snapshot, straight from the DB - so a page can render the full
        # plan (items, totals) from this one call alone, without depending on client-side session
        # state that only exists in the browser tab that originally placed the order.
        "quote": json.loads(o["quote_json"]),
        "setup_emi_months": o["setup_emi_months"],
        "setup_emi_plan": json.loads(o["setup_emi_plan_json"]) if o["setup_emi_plan_json"] else None,
        "setup_emi_paid_count": o["setup_emi_paid_count"],
        "events": [dict(e) for e in events],
    }


def _order_row(order_id: str):
    conn = get_conn()
    o = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
    conn.close()
    return o


def retention_offer(order_id: str):
    """What a customer sees before they're allowed to cancel: a pause (hold the line at a fraction
    of the monthly fee) and, when the quote that made this order is still known, a genuine
    re-priced downgrade (every optional item removed) computed by the same engine logic the
    Quote page's "remove item" uses - never a separate, invented number."""
    o = _order_row(order_id)
    if not o:
        return None
    quote = json.loads(o["quote_json"])
    monthly = quote["monthly_incl_gst"]
    pause_offer = {
        "max_months": MAX_PAUSE_MONTHS,
        "monthly_hold_fee": round(monthly * PAUSE_HOLD_RATE),
        "normal_monthly_fee": monthly,
    }
    downgrade_offer = None
    optional_ids = quote.get("optional_item_ids") or []
    still_included = [i["id"] for i in quote["items"] if i["id"] in optional_ids]
    if still_included:
        downgraded = quotes_service.customize_quote(o["quote_id"], still_included)
        if downgraded:
            downgrade_offer = {
                "monthly_incl_gst": downgraded["monthly_incl_gst"],
                "monthly_savings": monthly - downgraded["monthly_incl_gst"],
                "removed_items": [i["name"] for i in downgraded["removed_by_user"]],
            }
    return {
        "order_id": order_id,
        "current_monthly_incl_gst": monthly,
        "pause_offer": pause_offer,
        "downgrade_offer": downgrade_offer,
    }


def pause_order(order_id: str, months: int, reason: str | None):
    o = _order_row(order_id)
    if not o or o["stage"] != "Activation" or o["status"] != "Active":
        return None
    months = max(1, min(MAX_PAUSE_MONTHS, int(months)))
    paused_until = (dt.date.today() + dt.timedelta(days=30 * months)).isoformat()
    conn = get_conn()
    conn.execute(
        "UPDATE orders SET status = 'Paused', paused_until = ?, pause_reason = ? WHERE order_id = ?",
        (paused_until, reason, order_id),
    )
    conn.execute(
        "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
        (order_id, o["stage"], f"Paused until {paused_until}" + (f" ({reason})" if reason else ""), now_iso()),
    )
    conn.commit()
    conn.close()
    return get_order(order_id)


def resume_order(order_id: str):
    o = _order_row(order_id)
    if not o or o["status"] != "Paused":
        return None
    conn = get_conn()
    conn.execute(
        "UPDATE orders SET status = 'Active', paused_until = NULL, pause_reason = NULL WHERE order_id = ?",
        (order_id,),
    )
    conn.execute(
        "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
        (order_id, o["stage"], "Resumed", now_iso()),
    )
    conn.commit()
    conn.close()
    return get_order(order_id)


def cancel_order(order_id: str, reason: str | None):
    o = _order_row(order_id)
    if not o or o["status"] == "Cancelled":
        return None
    conn = get_conn()
    conn.execute("UPDATE orders SET status = 'Cancelled' WHERE order_id = ?", (order_id,))
    conn.execute(
        "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
        (order_id, o["stage"], "Cancelled" + (f" ({reason})" if reason else ""), now_iso()),
    )
    conn.commit()
    conn.close()
    return get_order(order_id)


def log_downgrade_request(order_id: str, note: str):
    """Downgrades aren't applied instantly here (that would mean swapping a live order's billed
    quote, a bigger change than this feature needs) - the request is logged as an event, visible
    to both the customer's tracker and staff, the same way a real retention team would pick it up."""
    o = _order_row(order_id)
    if not o:
        return None
    conn = get_conn()
    conn.execute(
        "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
        (order_id, o["stage"], f"Downgrade requested: {note}", now_iso()),
    )
    conn.commit()
    conn.close()
    return get_order(order_id)


def suggest_seasonal_boost(order_id: str):
    """What a currently-active order's seasonal boost offer looks like right now, or None if no
    window is active for this business's segment this month. Doesn't change anything - purely a
    quote, same as retention_offer()."""
    o = _order_row(order_id)
    if not o:
        return None
    quote = json.loads(o["quote_json"])
    return seasonal_service.suggest_boost(quote)


def apply_seasonal_boost(order_id: str):
    o = _order_row(order_id)
    if not o or o["status"] != "Active":
        return None
    quote = json.loads(o["quote_json"])
    offer = seasonal_service.suggest_boost(quote)
    if not offer:
        return None
    until = seasonal_service.window_end_date(offer["window_key"]).isoformat()
    record = {**offer, "until": until}
    conn = get_conn()
    conn.execute("UPDATE orders SET active_boost_json = ? WHERE order_id = ?", (json.dumps(record), order_id))
    conn.execute(
        "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
        (order_id, o["stage"],
         f"Seasonal boost applied: +{offer['added_units']} {offer['product_name']} for {offer['label']} "
         f"(+{offer['added_monthly_incl_gst']}/mo until {until})",
         now_iso()),
    )
    conn.commit()
    conn.close()
    return get_order(order_id)


def end_seasonal_boost(order_id: str):
    o = _order_row(order_id)
    if not o or not o["active_boost_json"]:
        return None
    conn = get_conn()
    conn.execute("UPDATE orders SET active_boost_json = NULL WHERE order_id = ?", (order_id,))
    conn.execute(
        "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
        (order_id, o["stage"], "Seasonal boost ended", now_iso()),
    )
    conn.commit()
    conn.close()
    return get_order(order_id)


# Chain Connect (core/engine.py's only multi-site template) builds every line item as a multiple
# of profile.sites: P02/P04 (fibre), P09, P10, P19 at 1x; P07, P23 at 2x. Adding a site means
# scaling those same multiples up and re-pricing the whole bundle via the engine's own
# price_position formula - never a separately invented per-branch price. Gated to this one
# template by name (like app/services/seasonal.py's SEGMENT_BY_TEMPLATE) rather than inferring it
# structurally, since a structural guess (e.g. "smallest quantity in the bundle") would wrongly
# match single-site templates too (every quantity there is trivially a multiple of 1).
SITE_SCALED_ITEMS = {"P02": 1, "P04": 1, "P09": 1, "P10": 1, "P19": 1, "P07": 2, "P23": 2}


def _chain_connect_current_sites(items: list[dict]):
    anchor = next((i for i in items if i["id"] in ("P02", "P04")), None)
    return anchor["qty"] if anchor else None


def preview_add_site(order_id: str, additional_sites: int = 1):
    """A priced preview of adding another branch to a Chain Connect order - or None if this order
    isn't a multi-site bundle, or has no fibre/AirFiber line item to anchor the current site count
    on (shouldn't happen for a real Chain Connect bundle, but defends against a malformed one)."""
    o = _order_row(order_id)
    if not o:
        return None
    quote = json.loads(o["quote_json"])
    if quote.get("template") != "Chain Connect":
        return None
    cat = quotes_service.catalogue()
    base_raw = [{"id": i["id"], "name": i["name"], "qty": i["qty"], "unit": i["unit"], "reason": i["reason"]}
                for i in quote["items"]]
    current_sites = _chain_connect_current_sites(base_raw)
    if not current_sites:
        return None
    new_sites = current_sites + additional_sites
    updated_raw = [
        {**i, "qty": SITE_SCALED_ITEMS[i["id"]] * new_sites} if i["id"] in SITE_SCALED_ITEMS else i
        for i in base_raw
    ]
    before = quotes_service._reprice(base_raw, cat)
    after = quotes_service._reprice(updated_raw, cat)
    before_monthly = sum(x["line_monthly"] for x in before)
    after_monthly = sum(x["line_monthly"] for x in after)
    added_setup = sum(x["setup"] for x in after) - sum(x["setup"] for x in before)
    return {
        "current_sites": current_sites,
        "new_sites": new_sites,
        "current_monthly_incl_gst": round(before_monthly * (1 + GST_RATE)),
        "new_monthly_incl_gst": round(after_monthly * (1 + GST_RATE)),
        "added_monthly_incl_gst": round((after_monthly - before_monthly) * (1 + GST_RATE)),
        "added_setup_total": added_setup,
    }


def apply_add_site(order_id: str, additional_sites: int = 1):
    o = _order_row(order_id)
    if not o or o["status"] != "Active":
        return None
    offer = preview_add_site(order_id, additional_sites)
    if not offer:
        return None
    quote = json.loads(o["quote_json"])
    cat = quotes_service.catalogue()
    base_raw = [{"id": i["id"], "name": i["name"], "qty": i["qty"], "unit": i["unit"], "reason": i["reason"]}
                for i in quote["items"]]
    updated_raw = [
        {**i, "qty": SITE_SCALED_ITEMS[i["id"]] * offer["new_sites"]} if i["id"] in SITE_SCALED_ITEMS else i
        for i in base_raw
    ]
    priced = quotes_service._reprice(updated_raw, cat)
    monthly = sum(x["line_monthly"] for x in priced)
    new_quote = {
        **quote,
        "items": priced,
        "monthly_before_gst": monthly,
        "gst": round(monthly * GST_RATE),
        "monthly_incl_gst": round(monthly * (1 + GST_RATE)),
        "setup_total": sum(x["setup"] for x in priced),
        "contract_months": max((x["min_contract"] for x in priced), default=quote.get("contract_months", 0)),
        "first_month_total": round(monthly * (1 + GST_RATE)) + round(sum(x["setup"] for x in priced) * (1 + GST_RATE)),
    }
    conn = get_conn()
    conn.execute("UPDATE orders SET quote_json = ? WHERE order_id = ?", (json.dumps(new_quote), order_id))
    conn.execute(
        "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
        (order_id, o["stage"],
         f"Added {additional_sites} site(s) - now {offer['new_sites']} total "
         f"(+{_money(offer['added_monthly_incl_gst'])}/mo, +{_money(offer['added_setup_total'])} setup)",
         now_iso()),
    )
    conn.commit()
    conn.close()
    return get_order(order_id)


def pay_next_installment(order_id: str):
    """Demo action for the next setup-fee EMI installment - same pattern as the tracker's "Time
    fast-forwarded" stepper: a real payment gateway isn't part of this prototype, so this just
    advances the already-computed plan's paid count and logs it."""
    o = _order_row(order_id)
    if not o or not o["setup_emi_plan_json"]:
        return None
    plan = json.loads(o["setup_emi_plan_json"])
    paid = o["setup_emi_paid_count"]
    if paid >= len(plan):
        return None
    conn = get_conn()
    conn.execute("UPDATE orders SET setup_emi_paid_count = ? WHERE order_id = ?", (paid + 1, order_id))
    remaining = len(plan) - (paid + 1)
    note = (f"Installment {paid + 1}/{len(plan)} paid ({_money(plan[paid])}) - "
            f"{remaining} left" if remaining else f"Installment {paid + 1}/{len(plan)} paid ({_money(plan[paid])}) - setup fee fully paid")
    conn.execute(
        "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
        (order_id, o["stage"], note, now_iso()),
    )
    conn.commit()
    conn.close()
    return get_order(order_id)


def orders_for_gstin(gstin: str):
    """Every order placed under this GSTIN, most recent first - the business dashboard's one query.
    Only orders whose GSTIN was actually captured at checkout show up here (an order placed via
    the rule-based advisor without entering a real GST number has nothing to match on - it was
    never asked for one)."""
    normalized = normalize_gstin(gstin)
    if not normalized:
        return []
    conn = get_conn()
    rows = conn.execute(
        "SELECT order_id FROM orders WHERE gstin = ? ORDER BY created_at DESC", (normalized,)
    ).fetchall()
    conn.close()
    return [get_order(r["order_id"]) for r in rows]


def paused_orders():
    """For staff: every order currently on hold, most recently paused first."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT order_id, quote_json, paused_until, pause_reason, created_at FROM orders "
        "WHERE status = 'Paused' ORDER BY paused_until"
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        quote = json.loads(r["quote_json"])
        out.append({
            "order_id": r["order_id"],
            "template": quote.get("template"),
            "monthly_incl_gst": quote.get("monthly_incl_gst"),
            "paused_until": r["paused_until"],
            "pause_reason": r["pause_reason"],
            "created_at": r["created_at"],
        })
    return out


def _money(n) -> str:
    return f"Rs {round(n):,}"


def _bill_shock_message(quote: dict) -> str:
    """A plain-language preview of the first invoice, shown a stage before Activation - "bill
    shock" (being surprised by a higher-than-expected first bill) is a well-known reason customers
    dispute a charge or churn early. Every figure here is one the engine already computed for this
    quote; nothing new is calculated."""
    if quote.get("setup_total", 0) > 0:
        return (
            f"Heads up: your first bill will be {_money(quote['first_month_total'])} "
            f"({_money(quote['monthly_incl_gst'])}/mo regular charge plus a one-time "
            f"{_money(quote['setup_total'])} setup fee, incl. GST). From the next bill on, "
            f"it's just {_money(quote['monthly_incl_gst'])}/mo."
        )
    return (
        f"Heads up: your first bill will be {_money(quote['first_month_total'])} - "
        f"the same as every month after. No setup fee for this plan."
    )


def advance_order(order_id: str):
    conn = get_conn()
    o = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
    if not o:
        conn.close()
        return None
    idx = ORDER_STAGES.index(o["stage"])
    if idx < len(ORDER_STAGES) - 1:
        next_stage = ORDER_STAGES[idx + 1]
        conn.execute("UPDATE orders SET stage = ? WHERE order_id = ?", (next_stage, order_id))
        conn.execute(
            "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
            (order_id, next_stage, f"Demo: fast-forwarded to {next_stage}", now_iso()),
        )
        if next_stage == "Installation":
            quote = json.loads(o["quote_json"])
            conn.execute(
                "INSERT INTO events (order_id, stage, message, created_at) VALUES (?, ?, ?, ?)",
                (order_id, next_stage, _bill_shock_message(quote), now_iso()),
            )
        conn.commit()
    conn.close()
    return get_order(order_id)
