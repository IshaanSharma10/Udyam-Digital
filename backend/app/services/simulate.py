"""Recovery-rate simulator for the staff dashboard. Mirrors core.insights.impact's funnel
formula (same fixed base counts) but exposes one recovery rate per stage instead of a single
multiplier, so each slider in the UI maps to a real funnel stage."""
from core.insights import insights, load_leads

BASELINE_ACTIVATIONS = 368
BLENDED_COST_PER_LEAD = 1107.93


def _avg_bundle_value():
    l = load_leads()
    return float(l[l.outcome == "Activated"].monthly_bundle_value_inr.mean())


def simulate(
    contact: float = 0.05,
    visits: float = 0.15,
    quote: float = 0.20,
    price: float = 0.03,
    paperwork: float = 0.35,
    install_and_payment: float = 0.25,
    cost_per_lead_cut: float = 0.25,
):
    contact_add = contact * 1124
    needs_add = visits * 827
    quote_add = quote * 385 + price * 621
    kyc_add = paperwork * 273
    act_add = install_and_payment * 179

    ratios = [
        (3406 + contact_add) / 5000,
        (1974 + needs_add) / 3406,
        (861 + quote_add) / 1974,
        (588 + kyc_add) / 861,
        (368 + act_add) / 588,
    ]
    activations = 5000.0
    for r in ratios:
        activations *= r

    rate_pct = round(activations / 5000 * 100, 1)
    cost_per_customer = round(BLENDED_COST_PER_LEAD * (1 - cost_per_lead_cut) * 5000 / activations)
    avg_bundle = _avg_bundle_value()
    added_monthly_revenue = round((activations - BASELINE_ACTIVATIONS) * avg_bundle)

    return {
        "activations": round(activations),
        "rate_pct": rate_pct,
        "cost_per_customer_inr": cost_per_customer,
        "added_monthly_revenue_inr": added_monthly_revenue,
    }
