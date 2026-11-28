"""0% installment split of a quote's one-time setup fee - never the recurring monthly charge.

A real cash-flow problem for a small business isn't the steady Rs X/month, it's a single
Rs 40,000+ upfront setup charge (Chain Connect, Plant Connect). Splitting just that one-time
amount into 3 or 6 equal (0% interest) installments needs no new pricing logic - it's pure
division of core.engine's own computed setup_total, with GST applied per-installment exactly as
the engine applies it to the whole figure elsewhere.

EMI is only offered once setup_total is at or above MIN_SETUP_FOR_EMI - below that it isn't a real
cash-flow problem worth splitting (Dukaan Starter's ~Rs 2,500 setup, or Office Pro's Rs 0, would
split into awkward sub-Rs-1,000 installments that solve nothing)."""
from core.engine import GST_RATE

OFFERED_MONTHS = (1, 3, 6)  # 1 = pay the full setup fee upfront, same as today
MIN_SETUP_FOR_EMI = 5000


def setup_emi_plan(setup_total: int, months: int) -> list[int]:
    """`months` equal (0% interest) installments, each incl. GST, summing in pre-tax terms to
    exactly setup_total (any remainder from integer division goes on the first installments, not
    invented or dropped)."""
    if months <= 1:
        return [round(setup_total * (1 + GST_RATE))]
    base = setup_total // months
    remainder = setup_total - base * months
    pretax = [base + (1 if i < remainder else 0) for i in range(months)]
    return [round(p * (1 + GST_RATE)) for p in pretax]


def emi_options(quote: dict) -> dict:
    """Every offered plan for this quote's setup fee, keyed by number of months - used to preview
    the choice on the checkout screen before an order even exists. Only the "1" (pay upfront)
    option is offered below MIN_SETUP_FOR_EMI - there's nothing to split, so no 3/6-month plan is
    ever returned for a small setup fee."""
    setup_total = quote.get("setup_total", 0)
    monthly_incl_gst = quote.get("monthly_incl_gst", 0)
    months_offered = OFFERED_MONTHS if setup_total >= MIN_SETUP_FOR_EMI else (1,)
    options = {}
    for months in months_offered:
        plan = setup_emi_plan(setup_total, months)
        options[str(months)] = {
            "months": months,
            "installments_incl_gst": plan,
            "first_month_total": monthly_incl_gst + plan[0],
        }
    return options
