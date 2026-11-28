import { useEffect, useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { motion } from "framer-motion";
import { useJourney } from "../../journey/JourneyContext";
import { getQuote, staffInsights } from "../../api/endpoints";
import { money } from "../../format";
import type { Profile, Quote } from "../../api/types";

interface PersonaDef {
  label: string;
  blurb: string;
  answers: Record<string, unknown>;
  profile: Profile;
}

const PERSONAS: PersonaDef[] = [
  {
    label: "Clinic (tier 1, with GSTIN)",
    blurb: "Professional office or clinic, a handful of staff.",
    answers: {
      business_type: "clinic_office", employees: "6", sites: "1", city: "Delhi|1",
      has_gstin: "y", current_internet: "broadband", needs: ["billing", "email"], budget_inr: "",
    },
    profile: { business_type: "clinic", segment: "prof", employees: 6, sites: 1, city: "Delhi", city_tier: 1, has_gstin: true, budget_inr: null, fibre_feasible: true, devices: 0 },
  },
  {
    label: "Kirana store (tier 2, no GSTIN)",
    blurb: "Single-counter shop, no GSTIN yet.",
    answers: {
      business_type: "shop", employees: "2", sites: "1", city: "Ludhiana|2",
      has_gstin: "n", current_internet: "mobile_data", needs: ["billing"], budget_inr: "",
    },
    profile: { business_type: "kirana", segment: "micro", employees: 2, sites: 1, city: "Ludhiana", city_tier: 2, has_gstin: false, budget_inr: null, fibre_feasible: true, devices: 0 },
  },
  {
    label: "Restaurant chain (5 stores)",
    blurb: "Multi-site chain, one dashboard for every location.",
    answers: {
      business_type: "multi_chain", employees: "40", sites: "5", city: "Mumbai|1",
      has_gstin: "y", current_internet: "fibre", needs: ["cctv", "billing"], budget_inr: "",
    },
    profile: { business_type: "restaurant chain", segment: "multi", employees: 40, sites: 5, city: "Mumbai", city_tier: 1, has_gstin: true, budget_inr: null, fibre_feasible: true, devices: 0 },
  },
  {
    label: "Small factory (auto-parts unit)",
    blurb: "Manufacturing unit needing uptime and monitoring.",
    answers: {
      business_type: "factory", employees: "30", sites: "1", city: "Pune|1",
      has_gstin: "y", current_internet: "leased_line", needs: ["monitoring"], budget_inr: "",
    },
    profile: { business_type: "auto-parts manufacturer", segment: "mfg", employees: 30, sites: 1, city: "Pune", city_tier: 1, has_gstin: true, budget_inr: null, fibre_feasible: true, devices: 10 },
  },
];

const STEPS = [
  ["Advisor", "Answer a few questions"],
  ["Quote", "Live-priced bundle, instantly"],
  ["KYC", "GST/Udyam checked automatically"],
  ["Checkout", "Sign, pay, done (simulated)"],
  ["Tracker", "Watch it go live"],
];

interface StatItem { label: string; value: string }

export default function Start() {
  const nav = useNavigate();
  const { setAnswers, setProfile, setQuote, reset } = useJourney();
  const [quotes, setQuotes] = useState<Record<string, Quote | null>>({});
  const [stats, setStats] = useState<StatItem[] | null>(null);

  useEffect(() => {
    PERSONAS.forEach((p) => {
      getQuote(p.profile)
        .then((q) => setQuotes((s) => ({ ...s, [p.label]: q })))
        .catch(() => setQuotes((s) => ({ ...s, [p.label]: null })));
    });
    staffInsights()
      .then((d) => {
        const funnel = d.funnel;
        setStats([
          { label: "leads analysed", value: funnel.Lead.toLocaleString() },
          { label: "activated last quarter", value: funnel.Activated.toLocaleString() },
          { label: "activation rate", value: `${((funnel.Activated / funnel.Lead) * 100).toFixed(1)}%` },
          { label: "blended cost / lead", value: money(d.blended_cost_per_lead) },
        ]);
      })
      .catch(() => setStats(null));
  }, []);

  const startFresh = () => {
    reset();
    nav("/advisor");
  };

  const startWithPersona = (persona: PersonaDef) => {
    setAnswers(persona.answers);
    nav("/advisor");
  };

  const explorePlan = (persona: PersonaDef) => {
    const quote = quotes[persona.label];
    setProfile(persona.profile as unknown as Record<string, unknown>, persona.label);
    if (quote) setQuote(quote);
    nav("/quote");
  };

  return (
    <div>
      <nav className="site-nav">
        <div className="site-nav-inner">
          <div className="row" style={{ gap: 8 }}>
            <div style={{ width: 10, height: 10, borderRadius: 3, background: "var(--red)" }} />
            <span style={{ fontWeight: 700, fontSize: 14 }}>UDYAM DIGITAL</span>
          </div>
          <div className="nav-links">
            <a href="#plans" className="nav-anchor">Plans</a>
            <a href="#how" className="nav-anchor">How it works</a>
            <Link to="/staff/leads">Staff</Link>
            <button className="btn btn-primary" style={{ padding: "8px 16px", fontSize: 14 }} onClick={startFresh}>
              Get started
            </button>
          </div>
        </div>
      </nav>

      <section className="section" style={{ paddingBottom: 24 }}>
        <div className="container" style={{ textAlign: "center", maxWidth: 720 }}>
          <motion.h1
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            style={{ fontSize: 40, lineHeight: 1.15, margin: "0 0 14px" }}
          >
            A connectivity &amp; digital plan, priced live for your business
          </motion.h1>
          <p className="muted" style={{ fontSize: 17, margin: "0 auto 28px", maxWidth: 560 }}>
            Answer a few questions and a rule-based advisor builds a bundle from our real catalogue.
            Every price, eligibility rule and KYC check comes straight from the pricing engine.
          </p>

          <motion.button
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            className="btn btn-primary"
            style={{ padding: "16px 32px", fontSize: 17, marginBottom: 10 }}
            onClick={() => nav("/full-story")}
          >
            Start with your GST number &rarr;
          </motion.button>
          <p className="muted" style={{ fontSize: 13, marginTop: 0, marginBottom: 20 }}>
            One number, your whole business story &mdash; details, bundle and KYC head start, in seconds.
          </p>

          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            className="row"
            style={{ justifyContent: "center", gap: 16 }}
          >
            <button className="btn btn-secondary" style={{ padding: "12px 22px", fontSize: 15 }} onClick={startFresh}>
              Or answer a few questions instead
            </button>
            <a href="#plans" className="btn btn-ghost" style={{ padding: "12px 22px", fontSize: 15 }}>
              See plans
            </a>
          </motion.div>
          <p className="muted" style={{ fontSize: 13, marginTop: 14 }}>Takes about 90 seconds &middot; no account needed to see a quote</p>
        </div>
      </section>

      <section className="section-tight">
        <div className="container">
          <div
            className="card card-lg"
            style={{
              background: "var(--near-black)", color: "#fff",
              display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 24,
            }}
          >
            {(stats ?? [
              { label: "leads analysed", value: "—" },
              { label: "activated last quarter", value: "—" },
              { label: "activation rate", value: "—" },
              { label: "blended cost / lead", value: "—" },
            ]).map((s) => (
              <div key={s.label}>
                <div className="tabular" style={{ fontSize: 26, fontWeight: 700, color: stats ? "#fff" : "#55575c" }}>{s.value}</div>
                <div style={{ fontSize: 13, color: "#9a9ca1", marginTop: 2 }}>{s.label}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section section-alt" id="plans">
        <div className="container">
          <div className="section-head">
            <h2>Plans at a glance</h2>
            <p>Priced live by the engine for four common business types &mdash; pick the closest match or build your own.</p>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 20 }}>
            {PERSONAS.map((p, i) => {
              const q = quotes[p.label];
              return (
                <motion.div
                  key={p.label}
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: 0.05 * i }}
                  className="card card-lg plan-card"
                >
                  <div>
                    <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                      <div style={{ fontWeight: 700, fontSize: 17 }}>{q?.template ?? p.label}</div>
                      <span className="tag-neutral">{p.profile.segment}</span>
                    </div>
                    <div className="muted" style={{ fontSize: 13, margin: "6px 0 14px" }}>{p.blurb}</div>
                    {q ? (
                      <ul style={{ fontSize: 13, margin: "0 0 16px", paddingLeft: 18, color: "var(--near-black)" }}>
                        {q.items.slice(0, 3).map((it) => <li key={it.id} style={{ marginBottom: 4 }}>{it.name}</li>)}
                      </ul>
                    ) : (
                      <div className="skeleton" style={{ height: 66, marginBottom: 16 }} />
                    )}
                  </div>
                  <div>
                    {q && (
                      <div style={{ borderTop: "1px solid var(--border)", paddingTop: 14, marginBottom: 16 }}>
                        <div className="money" style={{ fontSize: 22, fontWeight: 700 }}>
                          {money(q.monthly_incl_gst)}<span style={{ fontSize: 13, fontWeight: 400, color: "var(--muted)" }}> /mo incl. GST</span>
                        </div>
                        <div className="muted" style={{ fontSize: 12, marginTop: 2 }}>
                          Setup {money(q.setup_total)} &middot; {q.contract_months} mo contract
                        </div>
                      </div>
                    )}
                    <div className="row">
                      <button className="btn btn-primary" style={{ flex: 1 }} onClick={() => explorePlan(p)}>See this plan</button>
                      <button className="btn btn-ghost" onClick={() => startWithPersona(p)}>Advisor &rarr;</button>
                    </div>
                  </div>
                </motion.div>
              );
            })}
          </div>
        </div>
      </section>

      <section className="section" id="how">
        <div className="container">
          <div className="section-head">
            <h2>How it works</h2>
            <p>Five steps, end to end &mdash; nothing hidden behind a sales call.</p>
          </div>
          <div className="steps-row">
            {STEPS.map(([title, desc], i) => (
              <div key={title} className="step-item">
                <div className="step-num">{i + 1}</div>
                <div style={{ fontWeight: 600, fontSize: 14 }}>{title}</div>
                <div className="muted" style={{ fontSize: 12 }}>{desc}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <footer style={{ borderTop: "1px solid var(--border)", padding: "24px 0" }}>
        <div className="container" style={{ textAlign: "center" }}>
          <p className="muted" style={{ fontSize: 12, margin: 0 }}>
            The advisor is rule-based &mdash; every answer maps to a field on the pricing engine. No LLM sets a price or a verdict.
          </p>
        </div>
      </footer>
    </div>
  );
}
