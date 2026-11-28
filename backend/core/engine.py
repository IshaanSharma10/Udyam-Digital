"""Rules engine: eligibility, bundles, pricing. Pure Python + pandas. No LLM: single source of truth."""
import math, os, datetime as dt
from dataclasses import dataclass, field
import pandas as pd

TODAY = dt.date.fromisoformat(os.getenv("TODAY", "2026-07-15"))
GST_RATE = float(os.getenv("GST_RATE", "0.18"))
DATA_DIR = os.getenv("DATA_DIR", "data")

def load_catalogue(path=None):
    df = pd.read_csv(path or os.path.join(DATA_DIR, "product_catalogue.csv"))
    df["requires_one_of"] = df["requires_one_of"].fillna("")
    return df.set_index("product_id")

@dataclass
class Profile:
    business_type: str = ""
    segment: str = "prof"            # micro | prof | multi | mfg
    employees: int = 5
    sites: int = 1
    city: str = ""
    city_tier: int = 1
    has_gstin: bool = True
    budget_inr: float | None = None  # monthly, INCLUDING GST
    fibre_feasible: bool = True
    devices: int = 10                # machines to monitor (mfg)

TEMPLATES = {
    # name: (segment, builder(profile)->[(pid, qty, reason)], drop order for budget fit)
    "Office Pro": ("prof", lambda p: [
        ("P02", 1, "Fast, reliable 300 Mbps fibre for your whole office"),
        ("P07", max(1, math.ceil(p.employees / 3)), "Business SIMs for the team"),
        ("P16", p.employees, f"Email on your own domain for {p.employees} people"),
        ("P20", p.employees, "Protects PCs and phones from viruses and ransomware"),
        ("P17", 1, "Automatic backup so client records are never lost"),
        ("P15", 1, "WhatsApp channel to reach customers and send reminders"),
    ], ["P15", "P17", "P20"]),
    "Chain Connect": ("multi", lambda p: [
        ("P02", p.sites, "Fibre at every site"),
        ("P09", p.sites, "Automatic failover so billing never stops if the link drops"),
        ("P10", p.sites, "One dashboard to manage all your sites"),
        ("P19", p.sites, "GST-ready billing and UPI at every counter"),
        ("P23", 2 * p.sites, "CCTV you can watch from your phone"),
        ("P07", 2 * p.sites, "Business SIMs for managers"),
    ], ["P23", "P10", "P09"]),
    "Dukaan Starter": ("micro", lambda p: [
        ("P04", 1, "Plug-and-play 5G internet, installed in about 2 days, no GSTIN needed"),
        ("P07", 1, "One business mobile line"),
        ("P19", 1, "GST-ready billing and UPI on a tablet"),
    ], ["P07"]),
    "Plant Connect": ("mfg", lambda p: [
        ("P05", 1, "Dedicated leased line with an uptime guarantee for ERP and orders"),
        ("P21", 1, "Managed firewall to protect the plant network"),
        ("P24", p.devices, f"Sensors to watch uptime on {p.devices} machines"),
        ("P16", p.employees, "Business email for the team"),
        ("P08", 5, "Priority mobile lines for supervisors"),
    ], ["P08", "P16", "P21"]),
}
SEG_TEMPLATE = {v[0]: k for k, v in TEMPLATES.items()}

def eligibility(row, p: Profile):
    """Return list of (reason, unlock_hint) for why this product is NOT sold to this profile."""
    why = []
    tiers = [int(x) for x in str(row.available_city_tiers).split(";")]
    if p.city_tier not in tiers:
        why.append((f"not sold in tier-{p.city_tier} cities", None))
    if p.employees < row.min_employees:
        why.append((f"needs {row.min_employees}+ employees", None))
    if p.sites < row.min_sites:
        why.append((f"needs {row.min_sites}+ sites", None))
    if row.requires_gstin == "Y" and not p.has_gstin:
        why.append(("needs a valid GSTIN", "add your GSTIN to unlock it"))
    return why

def price_position(n_products, lo, hi):
    """4+ products: catalogue minimum; 2-3: min + 25% of range; 1: midpoint."""
    if n_products >= 4: return lo
    if n_products >= 2: return lo + 0.25 * (hi - lo)
    return (lo + hi) / 2

def build_bundle(p: Profile, template=None, cat=None):
    cat = cat if cat is not None else load_catalogue()
    template = template or SEG_TEMPLATE[p.segment]
    _, builder, drop_order = TEMPLATES[template]
    wanted = builder(p)
    trace, excluded, items = [], [], []
    for pid, qty, reason in wanted:
        row = cat.loc[pid]
        if pid in ("P01", "P02", "P03") and not p.fibre_feasible:
            trace.append(f"{pid}: fibre not feasible at pincode, trying P04 AirFiber")
            pid, row, reason = "P04", cat.loc["P04"], "5G AirFiber, because fibre is not available at your address"
        why = eligibility(row, p)
        if why:
            excluded.append({"id": pid, "name": row.product_name, "reasons": [w[0] for w in why],
                             "unlock": [w[1] for w in why if w[1]]})
            trace.append(f"{pid} excluded: " + "; ".join(w[0] for w in why))
            continue
        items.append({"id": pid, "name": row.product_name, "qty": int(qty), "unit": row.unit, "reason": reason})
        trace.append(f"{pid} x{qty} included")
    # dependencies: need at least one of requires_one_of in bundle
    ids = {i["id"] for i in items}
    for it in list(items):
        need = [x for x in cat.loc[it["id"]].requires_one_of.split("|") if x]
        if need and not (ids & set(need)):
            ok = [n for n in need if not eligibility(cat.loc[n], p)]
            if ok:
                add = min(ok, key=lambda n: cat.loc[n].price_min_inr_per_month)
                items.insert(0, {"id": add, "name": cat.loc[add].product_name, "qty": p.sites if cat.loc[add].unit == "per site" else 1,
                                 "unit": cat.loc[add].unit, "reason": f"Needed by {cat.loc[it['id']].product_name}"})
                ids.add(add); trace.append(f"dependency: added {add} for {it['id']}")
            else:
                items.remove(it); ids.discard(it["id"])
                trace.append(f"{it['id']} removed: no eligible base product from {need}")
    dropped = []
    def price(its):
        n = len(its); out = []
        for it in its:
            r = cat.loc[it["id"]]
            unit_price = round(price_position(n, r.price_min_inr_per_month, r.price_max_inr_per_month))
            out.append({**it, "unit_price": unit_price, "line_monthly": unit_price * it["qty"],
                        "setup": int(r.one_time_setup_inr) * it["qty"], "min_contract": int(r.min_contract_months),
                        "install_days": int(r.typical_install_days)})
        return out
    priced = price(items)
    total = lambda pr: sum(x["line_monthly"] for x in pr) * (1 + GST_RATE)
    if p.budget_inr:
        for d in drop_order:
            if total(priced) <= p.budget_inr: break
            if any(i["id"] == d for i in items):
                items = [i for i in items if i["id"] != d]; dropped.append(d); priced = price(items)
                trace.append(f"budget: dropped {d}")
    monthly = sum(x["line_monthly"] for x in priced)
    lo = sum(cat.loc[x["id"]].price_min_inr_per_month * x["qty"] for x in priced)
    hi = sum(cat.loc[x["id"]].price_max_inr_per_month * x["qty"] for x in priced)
    install = max((x["install_days"] for x in priced), default=0)
    res = {
        "template": template, "items": priced, "excluded": excluded, "dropped_for_budget": dropped,
        "monthly_before_gst": monthly, "gst": round(monthly * GST_RATE), "monthly_incl_gst": round(monthly * (1 + GST_RATE)),
        "setup_total": sum(x["setup"] for x in priced), "catalogue_range": (int(lo), int(hi)),
        "contract_months": max((x["min_contract"] for x in priced), default=0),
        "install_days": install, "expected_activation": (TODAY + dt.timedelta(days=install + 1)).isoformat(),
        "within_budget": (p.budget_inr is None) or (round(monthly * (1 + GST_RATE)) <= p.budget_inr),
        "trace": trace,
    }
    res["first_month_total"] = res["monthly_incl_gst"] + round(res["setup_total"] * (1 + GST_RATE))
    return res

PERSONAS = {
    "Clinic (tier 1, GSTIN)": Profile("clinic", "prof", 6, 1, "Delhi", 1, True),
    "Kirana store (tier 2, no GSTIN)": Profile("kirana", "micro", 2, 1, "Ludhiana", 2, False),
    "Restaurant chain (5 stores)": Profile("restaurant chain", "multi", 40, 5, "Mumbai", 1, True),
    "Auto-parts unit": Profile("auto-parts manufacturer", "mfg", 30, 1, "Pune", 1, True, devices=10),
}
