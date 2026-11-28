"""Demo runner.  python demo.py bundles | advisor | kyc [K06] [--save] | insights | report [--cached]"""
import os, sys, json, html, datetime as dt
from engine import *
import engine

def money(x): return f"Rs {int(x):,}"

def print_bundle(name, r):
    print(f"\n=== {name}: {r['template']} ===")
    for i in r["items"]: print(f"  {i['id']} x{i['qty']:<3} {i['name']:<34} {money(i['line_monthly']):>10}/mo   {i['reason']}")
    for e in r["excluded"]: print(f"  EXCLUDED {e['id']} {e['name']}: {', '.join(e['reasons'])}" + (f"  -> {e['unlock'][0]}" if e["unlock"] else ""))
    if r["dropped_for_budget"]: print("  Dropped to fit budget:", ", ".join(r["dropped_for_budget"]))
    print(f"  Monthly {money(r['monthly_before_gst'])} + GST {money(r['gst'])} = {money(r['monthly_incl_gst'])} | setup {money(r['setup_total'])} | contract {r['contract_months']} months | first month {money(r['first_month_total'])}")
    print(f"  Catalogue range {money(r['catalogue_range'][0])}-{money(r['catalogue_range'][1])} | expected activation {r['expected_activation']}")

def cmd_bundles():
    cat = load_catalogue()
    for n, p in PERSONAS.items(): print_bundle(n, build_bundle(p, cat=cat))
    print("\n--- Edge cases the advisor must handle ---")
    print_bundle("Clinic with a Rs 4,500 budget (incl. GST)", build_bundle(Profile("clinic", "prof", 6, 1, "Delhi", 1, True, budget_inr=4500), cat=cat))
    print_bundle("Clinic, fibre not feasible at pincode", build_bundle(Profile("clinic", "prof", 6, 1, "Delhi", 1, True, fibre_feasible=False), cat=cat))
    print_bundle("Clinic without a GSTIN (WhatsApp API needs one)", build_bundle(Profile("clinic", "prof", 6, 1, "Delhi", 1, False), cat=cat))

def ask(q, default, cast=str):
    v = input(f"{q} [{default}]: ").strip() or str(default)
    try: return cast(v)
    except ValueError: return cast(default)

def cmd_advisor():
    print("Rule-based advisor (type answers; Enter accepts the default)")
    seg = {"1": "micro", "2": "prof", "3": "multi", "4": "mfg"}[ask("Business: 1 shop/salon  2 clinic/office  3 multi-site chain  4 factory", "2")]
    p = Profile(segment=seg, employees=ask("How many employees", 5, int), sites=ask("How many sites", 1, int),
                city_tier=ask("City tier (1 metro, 2 smaller city)", 1, int), has_gstin=ask("Do you have a GSTIN (y/n)", "y").lower().startswith("y"))
    b = ask("Monthly budget incl. GST in Rs (0 = none)", 0, float); p.budget_inr = b or None
    print_bundle("Your recommendation", build_bundle(p))

def run_kyc(only=None):
    import kyc
    reg = kyc.Registries(); folder = os.path.join(DATA_DIR, "kyc_documents")
    ids = [only] if only else [f"K{n:02d}" for n in range(1, 13)]
    out = []
    for k in ids:
        r = kyc.validate_applicant(folder, k, reg); out.append(r)
        print(f"\n{k}: {r['verdict']}")
        for sev, code, msg in r["findings"]:
            if sev != "info": print(f"   [{sev}] {msg}")
    return out

def cmd_kyc(args):
    only = next((a for a in args if a.startswith("K")), None)
    res = run_kyc(only)
    if "--save" in args or not only:
        json.dump({"saved": dt.datetime.now().isoformat(timespec="seconds"), "results": res}, open("kyc_cache.json", "w"), indent=1)
        print("\nsaved kyc_cache.json")

def cmd_insights():
    import insights as I
    out, l = I.insights()
    for k, v in out.items(): print(f"\n{k}\n{v}")
    print("\nPropensity model (20 random 70/30 splits):", I.propensity(l))
    print("Impact base case:", I.impact(), "| half the recoveries:", I.impact(0.5))

def cmd_report(args):
    import insights as I
    cat = load_catalogue()
    if "--cached" in args and os.path.exists("kyc_cache.json"):
        c = json.load(open("kyc_cache.json")); kyc_res, stamp = c["results"], "pre-computed " + c["saved"] + " (CACHED)"
    else:
        kyc_res, stamp = run_kyc(), "run live now"
        json.dump({"saved": dt.datetime.now().isoformat(timespec="seconds"), "results": kyc_res}, open("kyc_cache.json", "w"), indent=1)
    out, l = I.insights(); prop = I.propensity(l)
    E = html.escape
    cards = ""
    for n, p in PERSONAS.items():
        r = build_bundle(p, cat=cat)
        rows = "".join(f"<tr><td>{i['name']} x{i['qty']}</td><td class=r>{money(i['line_monthly'])}</td><td class=m>{E(i['reason'])}</td></tr>" for i in r["items"])
        ex = "".join(f"<div class=ex>Not offered: {E(e['name'])} ({E(', '.join(e['reasons']))})" + (f" - {E(e['unlock'][0])}" if e["unlock"] else "") + "</div>" for e in r["excluded"])
        cards += f"<div class=card><h3>{E(n)}</h3><div class=tag>{E(r['template'])}</div><table>{rows}</table>{ex}<div class=tot>{money(r['monthly_incl_gst'])}/mo incl. GST &middot; setup {money(r['setup_total'])} &middot; {r['contract_months']} mo contract</div></div>"
    krows = ""
    for r in kyc_res:
        cls = {"PASS": "ok", "NEEDS REVIEW": "rev", "REJECT": "bad"}[r["verdict"]]
        msgs = "<br>".join(E(m) for s, c, m in r["findings"] if s != "info") or "All checks passed"
        krows += f"<tr><td><b>{r['app']}</b></td><td><span class='b {cls}'>{r['verdict']}</span></td><td>{msgs}</td></tr>"
    f = out["I1 funnel"]; seg = out["I4 segments"]
    srows = "".join(f"<tr><td>{i}</td><td class=r>{int(r.leads):,}</td><td class=r>{r['activation_%']}%</td><td class=r>Rs {int(r.cost_per_activation):,}</td><td class=r>Rs {int(r.avg_bundle_inr):,}</td></tr>" for i, r in seg.iterrows())
    fr = "".join(f"<tr><td>{k}</td><td class=r>{v:,}</td></tr>" for k, v in f.items())
    ia = out["I3 ineligible asks"]; gs = out["I2 activation with / without GSTIN %"]
    page = f"""<!doctype html><meta charset=utf-8><title>Udyam Digital: working core</title><style>
body{{font:15px/1.45 system-ui,Arial;margin:0;background:#f6f6f7;color:#1c1c1c}}header{{background:#e60000;color:#fff;padding:22px 32px}}h1{{margin:0;font-size:24px}}
main{{max-width:1100px;margin:auto;padding:24px}}h2{{margin:30px 0 10px;border-left:5px solid #e60000;padding-left:10px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}}
.card{{background:#fff;border-radius:10px;padding:16px;box-shadow:0 1px 4px #0002}}.card h3{{margin:0}}.tag{{color:#e60000;font-weight:600;margin-bottom:6px}}table{{border-collapse:collapse;width:100%}}
td,th{{padding:6px 8px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}}td.r{{text-align:right;white-space:nowrap}}td.m{{color:#666;font-size:13px}}.tot{{margin-top:8px;font-weight:700}}.ex{{color:#9a5b00;font-size:13px;margin-top:4px}}
.b{{padding:2px 9px;border-radius:12px;font-weight:700;font-size:12px;white-space:nowrap}}.ok{{background:#d8f3dc;color:#1b6b2a}}.rev{{background:#fff0c2;color:#8a5a00}}.bad{{background:#ffd9d9;color:#a40000}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}}.k{{background:#fff;border-radius:10px;padding:14px;box-shadow:0 1px 4px #0002}}.k b{{display:block;font-size:22px;color:#e60000}}
.note{{color:#666;font-size:13px}}</style><header><h1>Udyam Digital: working core (rules engine, Smart KYC, analytics)</h1><div>All data synthetic. KYC results: {E(stamp)}. Prices come only from the rules engine.</div></header><main>
<h2>Advisor output: bundles from the rules engine</h2><div class=grid>{cards}</div>
<h2>Smart KYC on the 12 specimen applicants (OCR + registry checks)</h2><table style="background:#fff">{krows}</table>
<h2>Analytics reproduced from smb_leads.csv</h2><div class=kpis>
<div class=k><b>{f['Activated']}/{f['Lead']:,}</b>leads activated ({f['Activated']/f['Lead']*100:.1f}%)</div><div class=k><b>{gs[0]}% vs {gs[1]}%</b>activation with vs without GSTIN</div>
<div class=k><b>{ia[1]}%</b>of leads asked for a product they cannot buy ({ia[2]}% vs {ia[3]}% activation)</div><div class=k><b>Rs {out['blended cost per activation']:,}</b>blended cost per activation</div>
<div class=k><b>AUC {prop['mean_auc']}</b>propensity model, 20 random splits; top 30% of leads hold {int(prop['captured_top_10_20_30_50_%'][2])}% of activations</div>
<div class=k><b>{I.impact()['activations']} / {I.impact(0.5)['activations']}</b>activations per 5,000 leads: base case / half the recoveries</div></div>
<div class=grid style="margin-top:16px"><div class=card><h3>Funnel</h3><table>{fr}</table></div><div class=card><h3>Segments</h3><table><tr><th></th><th>Leads</th><th>Activ.</th><th>Cost/activation</th><th>Avg bundle</th></tr>{srows}</table></div></div>
<p class=note>Mocked: registry lookups, payments, e-sign, install progress. The advisor is rule-based; an LLM layer is optional and never sets prices.</p></main>"""
    open("report.html", "w", encoding="utf-8").write(page); print("wrote report.html")

if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else "bundles"; a = sys.argv[2:]
    {"bundles": cmd_bundles, "advisor": cmd_advisor, "insights": cmd_insights}.get(c, lambda: None)() if c in ("bundles", "advisor", "insights") else (cmd_kyc(a) if c == "kyc" else cmd_report(a) if c == "report" else print(__doc__))
