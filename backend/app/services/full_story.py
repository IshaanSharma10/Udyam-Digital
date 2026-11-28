"""One Number, Full Story: turn a single GSTIN into business details, a digital-readiness score,
peer insights, a recommended bundle, a KYC prefill and a shareable summary.

Nothing here invents a price, an eligibility rule or a KYC verdict - every number in step 4
(the bundle) comes straight from core.engine.build_bundle, called with a Profile inferred from the
registry record and from core.insights-style aggregates over smb_leads.csv. core.engine, core.kyc
and core.insights are not modified."""
import hashlib
import os
import re

import pandas as pd

from core import kyc
from core.engine import DATA_DIR, Profile
from app.services.advisor import fibre_feasible_for
from app.services.quotes import catalogue as get_catalogue, make_quote

TIER1_CITIES = {"mumbai", "delhi", "bangalore", "bengaluru", "chennai", "hyderabad", "kolkata", "pune", "ahmedabad"}

SEGMENT_LABELS = {
    "micro": "Micro retail & services",
    "prof": "Professional offices",
    "multi": "Small multi-site businesses",
    "mfg": "Small manufacturers",
}

#  Deliberately broader than the spec's representative sample ("shop/store/kirana/salon/
# pharmacy", etc.) - the mock registry's fictional trade names use many more words for the same
# kind of business (e.g. "Stationers", "Hardware", "Opticals" are all single-site shops; "Design
# Studio", "Realty", "Advisors" are all professional offices), and the narrow sample list sent
# nearly everything to the "prof" default. See DECISIONS.md.
MICRO_KW = [
    "shop", "store", "kirana", "salon", "pharmacy", "pharma", "stationers", "hardware", "bakers",
    "boutique", "opticals", "sweets", "general store", "mobile care", "mobile repair", "electronics",
    "unisex",
]
PROF_KW = [
    "clinic", "hospital", "ca", "law", "coaching", "academy", "dental", "physio", "diagnostics",
    "medicals", "legal", "advisors", "associates", "design studio", "studio", "realty", "insurance",
    "classes",
]
MULTI_KW = ["chain", "restaurant", "retail", "tours", "travels", "stays", "kitchens"]
MFG_KW = ["manufacturing", "factory", "industries", "textiles", "auto", "packaging"]

CONNECTIVITY_SCORE_BY_INTERNET = {
    "Mobile hotspot": 4,
    "Home broadband": 8,
    "Mixed per site": 10,
    "Business broadband": 12,
    "Leased line": 16,
}

# core.engine's product catalogue "category" column -> one of our five readiness categories.
CATALOGUE_CATEGORY_TO_READINESS = {
    "Connectivity": "connectivity",
    "Communication": "communication",
    "Cloud & Productivity": "operations",
    "Security": "security",
    "IoT & Physical": "operations",
}
POINTS_PER_PRODUCT = 6
GST_BILLING_COMPLIANCE_BONUS = 5  # P19 Cloud POS & Billing: GST-ready billing improves compliance

_leads_cache = None


def _leads():
    global _leads_cache
    if _leads_cache is None:
        _leads_cache = pd.read_csv(os.path.join(DATA_DIR, "smb_leads.csv"))
    return _leads_cache


def _registries():
    return kyc.Registries()


def normalize_gstin(raw: str) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", raw or "").upper()


def _nearest_match_masked(raw: str):
    reg = _registries()
    best = reg.nearest_gstin(raw)
    if not best:
        return None
    gstin, _distance = best
    return kyc.mask(gstin)


def _parse_city(address: str) -> str:
    parts = [p.strip() for p in (address or "").split(",")]
    return parts[-2] if len(parts) >= 2 else ""


def city_tier_for(city: str) -> int:
    return 1 if city.strip().lower() in TIER1_CITIES else 2


def infer_segment(constitution: str, trade_name: str) -> str:
    t = (trade_name or "").lower()
    is_prop = constitution == "Proprietorship"
    is_llp_or_pvt = constitution in ("Limited Liability Partnership", "Private Limited Company")
    if is_prop and any(k in t for k in MICRO_KW):
        return "micro"
    if is_llp_or_pvt and any(k in t for k in PROF_KW):
        return "prof"
    if is_llp_or_pvt and any(k in t for k in MULTI_KW):
        return "multi"
    if any(k in t for k in MFG_KW):
        return "mfg"
    return "prof"


def _segment_size_estimate(segment: str, gstin: str):
    """A business size for this GSTIN, inferred from smb_leads.csv. Sampling an actual real lead
    from the segment (deterministically, by hashing the GSTIN) rather than always returning the
    segment's flat median - every business in a segment collapsing to one identical employee/site
    count was making every GSTIN in that segment produce the exact same bundle."""
    l = _leads()
    label = SEGMENT_LABELS[segment]
    sub = l[l.segment == label]
    if len(sub) == 0:
        return 5, 1
    h = int(hashlib.sha256(gstin.encode()).hexdigest(), 16)
    row = sub.iloc[h % len(sub)]
    return max(1, int(row.employee_count)), max(1, int(row.num_sites))


def _segment_typical_current_state(segment: str):
    l = _leads()
    label = SEGMENT_LABELS[segment]
    sub = l[l.segment == label]
    if len(sub) == 0:
        return "Mobile hotspot", "Local ISP"
    internet = sub.current_internet.mode().iloc[0]
    provider = sub.current_provider.mode().iloc[0]
    return internet, provider


def _readiness_score(segment: str, bundle_items: list[dict]):
    current_internet, current_provider = _segment_typical_current_state(segment)
    connectivity = CONNECTIVITY_SCORE_BY_INTERNET.get(current_internet, 4)
    current = {"connectivity": connectivity, "communication": 3, "security": 0, "operations": 2, "compliance": 15}

    cat = get_catalogue()
    bundle = dict(current)
    has_gst_billing = False
    for item in bundle_items:
        row = cat.loc[item["id"]]
        readiness_cat = CATALOGUE_CATEGORY_TO_READINESS.get(row.category)
        if readiness_cat:
            bundle[readiness_cat] = min(20, bundle[readiness_cat] + POINTS_PER_PRODUCT)
        if item["id"] == "P19":
            has_gst_billing = True
    if has_gst_billing:
        bundle["compliance"] = min(20, bundle["compliance"] + GST_BILLING_COMPLIANCE_BONUS)

    return {
        "current": {**current, "total": sum(current.values())},
        "bundle": {**bundle, "total": sum(bundle.values())},
        "current_internet": current_internet,
        "current_provider": current_provider,
    }


def _peer_insights(segment: str, city_tier: int):
    l = _leads()
    label = SEGMENT_LABELS[segment]
    matched = l[(l.segment == label) & (l.city_tier == city_tier) & (l.outcome == "Activated")]
    total = len(matched)
    cat = get_catalogue()
    counts: dict[str, int] = {}
    for bp in matched.bundle_products.dropna():
        pids = {p.split("x")[0] for p in bp.split(";") if p}
        for pid in pids:
            counts[pid] = counts.get(pid, 0) + 1
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:5]
    products = []
    for pid, count in top:
        name = cat.loc[pid].product_name if pid in cat.index else pid
        products.append({
            "product_id": pid,
            "product_name": name,
            "count": count,
            "total": total,
            "percentage": round(count / total * 100, 1) if total else 0.0,
        })
    return {"matched_count": total, "top_products": products}


def _kyc_prefill(record, address: str, city: str, masked_gstin: str):
    prefilled = {
        "gstin": {"value": masked_gstin, "source": "pre-filled from registry"},
        "gstin_status": {"value": record.status, "source": "pre-filled from registry"},
        "legal_name": {"value": record.legal_name, "source": "pre-filled from registry"},
        "trade_name": {"value": record.trade_name, "source": "pre-filled from registry"},
        "address": {"value": address, "source": "pre-filled from registry"},
        "city": {"value": city, "source": "pre-filled from registry"},
        "state": {"value": record.state, "source": "pre-filled from registry"},
    }
    needed = [
        {"document": "udyam_certificate", "status": "needed"},
        {"document": "signatory_id", "status": "needed"},
        {"document": "address_proof", "status": "needed"},
    ]
    return {"prefilled": prefilled, "needed": needed}


def _share_message(template: str, trade_name: str, quote: dict) -> str:
    items = ", ".join(i["name"] for i in quote["items"])
    return (
        f"Hi, I'm looking at {template} from Accel Business for {trade_name}. "
        f"Monthly price: Rs {quote['monthly_incl_gst']:,} incl. GST. "
        f"It includes: {items}. What do you think? [link placeholder]"
    )


def full_story(raw_gstin: str) -> dict:
    gstin = normalize_gstin(raw_gstin)
    format_ok = kyc.gst_format_ok(gstin)
    checksum_ok = format_ok and kyc.gst_valid(gstin)

    if not checksum_ok:
        return {
            "step": "validation",
            "error": {
                "code": "invalid_format" if not format_ok else "invalid_checksum",
                "message": (
                    "That doesn't look like a 15-character GST number."
                    if not format_ok else
                    "That GST number's checksum doesn't match - it may have a typo."
                ),
                "nearest_match": _nearest_match_masked(gstin),
            },
        }

    reg = _registries()
    record = reg.gstin(gstin)
    masked = kyc.mask(gstin)
    if record is None:
        return {
            "step": "registry_lookup",
            "masked_gstin": masked,
            "error": {
                "code": "not_found",
                "message": "This GST number isn't in our registry.",
                "nearest_match": _nearest_match_masked(gstin),
            },
        }

    status = record.status
    next_step_message = None
    if status == "Cancelled":
        next_step_message = (
            "This GSTIN is cancelled and can't be used for KYC. "
            "Reactivate it with the GST department, or continue without a GSTIN using Dukaan Starter."
        )
    elif status == "Suspended":
        next_step_message = (
            "This GSTIN is currently suspended. Resolve the suspension with the GST department before "
            "using it for KYC, or continue without a GSTIN using Dukaan Starter."
        )

    address = record.principal_place_of_business
    city = _parse_city(address)
    city_tier = city_tier_for(city)
    segment = infer_segment(record.constitution, record.trade_name)
    employees, sites = _segment_size_estimate(segment, gstin)
    devices = 10 if segment == "mfg" else 0
    fibre_feasible = fibre_feasible_for(city, city_tier)

    profile = Profile(
        business_type=record.trade_name,
        segment=segment,
        employees=employees,
        sites=sites,
        city=city,
        city_tier=city_tier,
        has_gstin=True,
        budget_inr=None,
        fibre_feasible=fibre_feasible,
        devices=devices,
    )
    quote = make_quote(profile)

    readiness = _readiness_score(segment, quote["items"])
    peers = _peer_insights(segment, city_tier)
    kyc_prefill = _kyc_prefill(record, address, city, masked)
    share_message = _share_message(quote["template"], record.trade_name, quote)

    return {
        "masked_gstin": masked,
        "step2_registry": {"found": True, "status": status, "next_step_message": next_step_message},
        "step3_profile": {
            "legal_name": record.legal_name,
            "trade_name": record.trade_name,
            "constitution": record.constitution,
            "address": address,
            "city": city,
            "state": record.state,
            "city_tier": city_tier,
            "segment": segment,
            "employees": employees,
            "sites": sites,
        },
        "step4_bundle": quote,
        "step5_readiness": readiness,
        "step6_peer_insights": peers,
        "step7_kyc_prefill": kyc_prefill,
        "step8_share_message": share_message,
    }
