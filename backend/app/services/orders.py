"""Orders: creation, stage timeline, the demo 'advance' stepper, and the post-activation
retention flow ("pause, don't cancel" - see DECISIONS.md). The pre-activation pipeline (`stage`)
and the post-activation lifecycle (`status`) are deliberately separate columns: an order reaches
"Activation" exactly once, but can be paused and resumed many times after that."""
import datetime as dt
import json
import uuid

from core.engine import TODAY
from app.store import get_conn, now_iso, ORDER_STAGES
from app.services import quotes as quotes_service
from app.services import seasonal as seasonal_service

# The hold fee is a documented, fixed business rule (like GST_RATE) - not computed per-request by
# an LLM or invented ad hoc. It is intentionally NOT routed through core.engine: core.engine prices
# *products*, and a pause is not a product, it's a servicing decision this app makes on top of it.
PAUSE_HOLD_RATE = 0.2
MAX_PAUSE_MONTHS = 3


def create_order(quote_id: str, consent_id: str, kyc_verdict: str, quote: dict) -> dict:
    order_id = f"O-{uuid.uuid4().hex[:10].upper()}"
    conn = get_conn()
    conn.execute(
        "INSERT INTO orders (order_id, quote_id, consent_id, kyc_verdict, quote_json, stage, expected_activation, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (order_id, quote_id, consent_id, kyc_verdict, json.dumps(quote), ORDER_STAGES[0],
         quote.get("expected_activation"), now_iso()),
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
        conn.commit()
    conn.close()
    return get_order(order_id)
