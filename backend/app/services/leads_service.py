"""Derives actionable stalled-lead rows from smb_leads.csv for the staff back office."""
from core.insights import load_leads

ACTION_BY_REASON = {
    "Owner had no time for a visit": ("Reschedule a visit at the owner's convenience", "field"),
    "Visit not scheduled by sales": ("Book a site visit this week", "inside sales"),
    "Quote too complex to understand": ("Call to walk through the quote line by line", "inside sales"),
    "Quote took too long to arrive": ("Send the quote within 24 hours", "inside sales"),
    "Found paperwork too long": ("Offer assisted KYC upload over a call", "inside sales"),
    "Missing GST or Udyam document": ("Follow up for the missing document", "inside sales"),
    "Document details did not match": ("Clarify the document mismatch with the owner", "inside sales"),
    "Authorised signatory not available": ("Schedule a call with the signatory", "field"),
    "Installation delayed beyond 21 days": ("Escalate installation scheduling", "field"),
    "Customer cancelled before install": ("Win-back call to understand concerns", "inside sales"),
    "First payment failed": ("Retry payment or offer an alternate payment method", "partner"),
}


def stalled_leads(limit: int = 100):
    l = load_leads()
    dropped = l[(l.outcome == "Dropped") & (l.drop_reason.isin(ACTION_BY_REASON))].copy()
    dropped = dropped.sort_values("created_date", ascending=False).head(limit)
    rows = []
    for _, r in dropped.iterrows():
        action, owner = ACTION_BY_REASON[r.drop_reason]
        rows.append({
            "lead_id": r.lead_id,
            "business_name": r.business_name,
            "city": r.city,
            "segment": r.segment,
            "stage_reached": r.stage_reached,
            "reason": r.drop_reason,
            "next_action": action,
            "owner": owner,
        })
    return rows
