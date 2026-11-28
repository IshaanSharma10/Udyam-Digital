"""Reproduces the deck's analytics from smb_leads.csv: insights I1-I6 and the propensity model."""
import os, numpy as np, pandas as pd
from .engine import DATA_DIR, load_catalogue, Profile, eligibility

def load_leads(): return pd.read_csv(os.path.join(DATA_DIR, "smb_leads.csv"))

def ineligible_ask(row, cat):
    p = Profile(segment=row.segment, employees=int(row.employee_count), sites=int(row.num_sites),
                city_tier=int(row.city_tier), has_gstin=(row.has_gstin == "Y"))
    for pid in str(row.products_of_interest).split(";"):
        if pid in cat.index and eligibility(cat.loc[pid], p): return True
    return False

def insights():
    l = load_leads(); cat = load_catalogue(); l["act"] = (l.outcome == "Activated").astype(int); out = {}
    stages = ["Lead", "Contacted", "Needs assessed", "Quote accepted", "KYC complete", "Activated"]
    reached = [len(l), l.contacted_date.notna().sum(), l.needs_assessed_date.notna().sum(), l.quote_accepted_date.notna().sum(),
               l.kyc_complete_date.notna().sum(), int(l.act.sum())]
    out["I1 funnel"] = dict(zip(stages, [int(x) for x in reached]))
    d = l[l.outcome == "Dropped"].drop_reason.value_counts()
    fix = ["Owner had no time for a visit", "Visit not scheduled by sales", "Quote too complex to understand", "Quote took too long to arrive",
           "Found paperwork too long", "Missing GST or Udyam document", "Document details did not match", "Authorised signatory not available",
           "Installation delayed beyond 21 days", "Customer cancelled before install", "First payment failed"]
    out["I1 fixable drop-offs"] = (int(d[fix].sum()), int(d.sum()), round(d[fix].sum() / d.sum() * 100, 1))
    g = l.groupby("has_gstin").act.mean() * 100
    out["I2 activation with / without GSTIN %"] = (round(g["Y"], 1), round(g["N"], 1))
    reg = pd.read_csv(os.path.join(DATA_DIR, "mock_gstin_registry.csv")).status.value_counts().to_dict()
    out["I2 registry status"] = reg
    l["inel"] = l.apply(lambda r: ineligible_ask(r, cat), axis=1)
    out["I3 ineligible asks"] = (int(l.inel.sum()), round(l.inel.mean() * 100, 1), round(l[l.inel].act.mean() * 100, 1), round(l[~l.inel].act.mean() * 100, 1))
    s = l.groupby("segment").agg(leads=("lead_id", "count"), act=("act", "sum"), cost=("acquisition_cost_inr", "sum"))
    s["activation_%"] = (s.act / s.leads * 100).round(1); s["cost_per_activation"] = (s.cost / s.act).round(0)
    s["avg_bundle_inr"] = l[l.act == 1].groupby("segment").monthly_bundle_value_inr.mean().round(0)
    out["I4 segments"] = s[["leads", "act", "activation_%", "cost_per_activation", "avg_bundle_inr"]]
    a = l[l.act == 1].copy(); a["churn"] = (a.churned_within_6_months == "Y")
    out["I5 churn by chases (<=2 vs >=4)"] = (round(a[a.customer_follow_up_calls <= 2].churn.mean() * 100, 1), round(a[a.customer_follow_up_calls >= 4].churn.mean() * 100, 1))
    src = l.groupby("lead_source").agg(cost=("acquisition_cost_inr", "sum"), act=("act", "sum")); src["cost_per_activation"] = (src.cost / src.act).round(0)
    out["I6 cost per activation by source"] = src.cost_per_activation.sort_values().to_dict()
    out["I6 activation by language %"] = (l.groupby("preferred_language").act.mean() * 100).round(1).sort_values().to_dict()
    out["blended cost per activation"] = round(l.acquisition_cost_inr.sum() / l.act.sum())
    return out, l

def propensity(l=None, splits=20):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import roc_auc_score
    if l is None: l = insights()[1]
    feat = ["segment", "city_tier", "preferred_language", "annual_turnover_band", "has_gstin", "has_udyam", "current_internet", "current_provider", "lead_source", "contact_role"]
    X = pd.get_dummies(l[feat].astype(str), drop_first=True).astype(float)
    for c in ["employee_count", "num_sites", "monthly_telecom_spend_inr"]: X[c] = l[c]
    X["ineligible_ask"] = l.inel.astype(float); X["n_products"] = l.products_of_interest.fillna("").str.split(";").str.len()
    y = l.act; res = []
    for seed in range(splits):
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.3, random_state=seed, stratify=y)
        sc = StandardScaler().fit(Xtr); m = LogisticRegression(max_iter=3000, C=0.5).fit(sc.transform(Xtr), ytr)
        pr = m.predict_proba(sc.transform(Xte))[:, 1]; yy = yte.values[np.argsort(-pr)]; cum = np.cumsum(yy) / yy.sum(); n = len(yy)
        res.append([roc_auc_score(yte, pr)] + [cum[int(n * f) - 1] for f in (.1, .2, .3, .5)])
    r = np.array(res)
    return {"mean_auc": round(r[:, 0].mean(), 3), "sd_auc": round(r[:, 0].std(), 3), "captured_top_10_20_30_50_%": (r[:, 1:].mean(0) * 100).round(0).tolist()}

def impact(rec=1.0, cost_cut=0.25):
    base = dict(contact=0.05 * 1124, needs=0.15 * 827, quote=0.20 * 385 + 0.03 * 621, kyc=0.35 * 273, act=0.25 * 179)
    r = [(3406 + rec * base["contact"]) / 5000, (1974 + rec * base["needs"]) / 3406, (861 + rec * base["quote"]) / 1974, (588 + rec * base["kyc"]) / 861, (368 + rec * base["act"]) / 588]
    a = 5000
    for v in r: a *= v
    return {"activations": round(a), "rate_%": round(a / 5000 * 100, 1), "cost_per_activation": round(1107.93 * (1 - cost_cut) * 5000 / a)}
