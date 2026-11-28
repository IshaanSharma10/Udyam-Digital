"""JSON-friendly wrapper around core.insights: I1-I6 plus the propensity model."""
from core import insights as I


def get_insights():
    out, l = I.insights()
    seg_df = out["I4 segments"].reset_index().rename(
        columns={"segment": "segment", "cost_per_activation": "cost_per_lead"}
    )
    segments = seg_df.to_dict(orient="records")

    ineligible = out["I3 ineligible asks"]
    gstin_effect = out["I2 activation with / without GSTIN %"]
    churn = out["I5 churn by chases (<=2 vs >=4)"]

    prop = I.propensity(l)

    return {
        "funnel": out["I1 funnel"],
        "fixable_dropoffs": {
            "fixable": out["I1 fixable drop-offs"][0],
            "total_dropped": out["I1 fixable drop-offs"][1],
            "pct": out["I1 fixable drop-offs"][2],
        },
        "gstin_effect": {"with_gstin_pct": gstin_effect[0], "without_gstin_pct": gstin_effect[1]},
        "registry_status": out["I2 registry status"],
        "ineligible_asks": {
            "count": ineligible[0], "pct": ineligible[1],
            "activation_if_ineligible_pct": ineligible[2], "activation_if_eligible_pct": ineligible[3],
        },
        "segments": segments,
        "churn_by_followups": {"le_2_calls_pct": churn[0], "ge_4_calls_pct": churn[1]},
        "cost_per_lead_by_source": out["I6 cost per activation by source"],
        "activation_by_language_pct": out["I6 activation by language %"],
        "blended_cost_per_lead": out["blended cost per activation"],
        "propensity": prop,
    }
