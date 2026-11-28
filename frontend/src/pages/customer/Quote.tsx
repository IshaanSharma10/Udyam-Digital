import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import ProgressBar from "../../components/ProgressBar";
import CountUp from "../../components/CountUp";
import { useJourney } from "../../journey/JourneyContext";
import { getQuote, advisorExplain, customizeQuote } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import { money } from "../../format";
import type { Profile, Quote as QuoteType } from "../../api/types";

// Maps an optional (removable) catalogue item to the advisor's "needs" option that justifies it.
// Only items with a known mapping are ever auto-removed by default - anything we can't
// confidently attribute to a need is left in, so this only ever trims, never guesses.
// Note: this is intentionally partial (not every optional item across every template has a
// corresponding "needs" option, e.g. an extra SIM line has no matching need to pick) - so it is
// used only to decide sensible removal *defaults*, never to label an item "you asked for this",
// which would be wrong for anything outside this map.
const NEEDS_MAP: Record<string, string> = {
  P15: "whatsapp", // WhatsApp Business API Starter
  P17: "security", // Cloud Backup
  P20: "security", // Endpoint Security
  P23: "cctv",     // Cloud CCTV
  P16: "email",    // Cloud Email & Office Suite / Business email
  P21: "security", // Managed Firewall
};

export default function Quote() {
  const nav = useNavigate();
  const { state, setQuote, setProfile } = useJourney();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showTrace, setShowTrace] = useState(false);
  const [explanation, setExplanation] = useState<{ text: string; llmUsed: boolean; translated?: boolean } | null>(null);
  const [explaining, setExplaining] = useState(false);
  const [customizing, setCustomizing] = useState<string | null>(null); // item id currently in flight
  const [customizeError, setCustomizeError] = useState<string | null>(null);

  const profile = state.profile as Profile | undefined;

  const requote = async (
    overrides: Partial<Profile> = {},
    opts: { silent?: boolean } = {},
  ): Promise<QuoteType | undefined> => {
    if (!profile) return undefined;
    if (!opts.silent) setLoading(true);
    setError(null);
    try {
      const merged = { ...profile, ...overrides } as Profile;
      const q = await getQuote(merged);
      setQuote(q);
      setProfile(merged as unknown as Record<string, unknown>, state.personaLabel);
      setExplanation(null);
      return q;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load your quote.");
      return undefined;
    } finally {
      if (!opts.silent) setLoading(false);
    }
  };

  // Uses the advisor's "needs" answers (if any) to pre-remove optional items the owner didn't
  // ask for - still shown under "Removed from your plan" with an "Add back" button, never hidden.
  const applyNeedsDefaults = async (q: QuoteType) => {
    const needs = state.answers?.needs;
    if (!Array.isArray(needs)) return; // no "needs" signal (e.g. jumped here via "See this plan")
    const needSet = new Set(needs as string[]);
    const toRemove = q.optional_item_ids.filter((id) => {
      const need = NEEDS_MAP[id];
      return need && !needSet.has(need);
    });
    if (toRemove.length === 0) return;
    try {
      const updated = await customizeQuote(q.quote_id, toRemove);
      setQuote(updated);
    } catch {
      /* non-critical - keep the full bundle if this fails */
    }
  };

  useEffect(() => {
    if (!profile) {
      nav("/advisor");
      return;
    }
    if (!state.quote) {
      requote().then((q) => q && applyNeedsDefaults(q));
    } else {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // "What-if" simulator: dragging a slider re-quotes live, straight through the same engine call
  // as everything else - nothing here is pre-computed or interpolated client-side. Debounced so a
  // fast drag doesn't fire a request per pixel; "silent" so it never blanks the page with the
  // full-page loading skeleton, only a small inline indicator.
  const [simEmployees, setSimEmployees] = useState(profile?.employees ?? 5);
  const [simSites, setSimSites] = useState(profile?.sites ?? 1);
  const [simBudgetStr, setSimBudgetStr] = useState(profile?.budget_inr ? String(profile.budget_inr) : "");
  const [simLoading, setSimLoading] = useState(false);
  const simMounted = useRef(false);

  useEffect(() => {
    if (!simMounted.current) {
      simMounted.current = true;
      return;
    }
    const t = window.setTimeout(() => {
      setSimLoading(true);
      requote(
        { employees: simEmployees, sites: simSites, budget_inr: simBudgetStr ? Number(simBudgetStr) : null },
        { silent: true },
      ).finally(() => setSimLoading(false));
    }, 400);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [simEmployees, simSites, simBudgetStr]);

  const explain = async () => {
    if (!state.quote) return;
    setExplaining(true);
    try {
      const r = await advisorExplain(state.quote.quote_id, state.lang);
      setExplanation({ text: r.explanation, llmUsed: r.llm_used, translated: r.translated });
    } catch (e) {
      setExplanation({
        text: e instanceof ApiError ? e.message : "Could not generate an explanation right now.",
        llmUsed: false,
      });
    } finally {
      setExplaining(false);
    }
  };

  const quote = state.quote;

  const toggleItem = async (itemId: string, nowRemoved: boolean) => {
    if (!quote) return;
    setCustomizing(itemId);
    setCustomizeError(null);
    const currentlyRemoved = quote.removed_by_user.map((r) => r.id);
    const nextRemoved = nowRemoved
      ? [...currentlyRemoved, itemId]
      : currentlyRemoved.filter((id) => id !== itemId);
    try {
      const updated = await customizeQuote(quote.quote_id, nextRemoved);
      setQuote(updated);
      setExplanation(null);
    } catch (e) {
      setCustomizeError(e instanceof ApiError ? e.message : "Could not update your plan.");
    } finally {
      setCustomizing(null);
    }
  };

  return (
    <div className="page">
      <ProgressBar step={1} />
      <h1 style={{ fontSize: 22, marginBottom: 4 }}>Your recommendation</h1>
      <p className="muted" style={{ marginTop: 0 }}>
        {state.personaLabel ? `Persona: ${state.personaLabel}` : "Based on your answers"}
        {quote ? ` · ${quote.template}` : ""}
      </p>

      {loading && (
        <div className="stack">
          <div className="skeleton" style={{ height: 180 }} />
          <div className="skeleton" style={{ height: 80 }} />
        </div>
      )}

      {error && (
        <div className="error-box">
          {error} <button className="btn-ghost" onClick={() => requote()}>Retry</button>
        </div>
      )}

      {!loading && quote && (
        <div className="split-grid">
          <div className="stack">
            <motion.div className="card card-lg" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3 }}>
              <div className="row" style={{ justifyContent: "space-between", marginBottom: 4 }}>
                <div style={{ fontWeight: 700, fontSize: 17 }}>Your plan</div>
                <span className="muted" style={{ fontSize: 13 }}>{quote.items.length} {quote.items.length === 1 ? "item" : "items"}</span>
              </div>
              <p className="muted" style={{ fontSize: 13, marginTop: 0, marginBottom: 16 }}>
                Everything here comes from the rules engine for your business type.
                <span style={{ color: "var(--near-black)", fontWeight: 600 }}> Included</span> items are
                core to this plan and can't be removed; <span style={{ color: "var(--near-black)", fontWeight: 600 }}>Recommended</span> items
                are optional add-ons you can remove below if you don't want them.
              </p>
              <div className="stack" style={{ gap: 14 }}>
                {quote.items.map((it, i) => {
                  const isOptional = quote.optional_item_ids.includes(it.id);
                  const badgeLabel = isOptional ? "Recommended" : "Included";
                  const badgeClass = isOptional ? "badge-review" : "badge-pass";
                  return (
                    <motion.div
                      key={it.id}
                      initial={{ opacity: 0, y: 8 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: 0.06 * i, duration: 0.25 }}
                      style={{ display: "flex", justifyContent: "space-between", gap: 12, paddingBottom: 14, borderBottom: "1px solid var(--border)" }}
                    >
                      <div>
                        <div className="row" style={{ gap: 8 }}>
                          <span className={`badge ${badgeClass}`} style={{ fontSize: 10, padding: "1px 8px" }}>
                            {badgeLabel}
                          </span>
                          <span style={{ fontWeight: 600 }}>{it.name} &times;{it.qty}</span>
                        </div>
                        <div className="muted" style={{ fontSize: 13, marginTop: 3 }}>{it.reason}</div>
                      </div>
                      <div className="row" style={{ gap: 12, flexShrink: 0 }}>
                        <div className="money" style={{ whiteSpace: "nowrap", fontWeight: 600 }}>{money(it.line_monthly)}/mo</div>
                        {isOptional && (
                          <button
                            className="btn-ghost"
                            style={{ fontSize: 12, padding: "4px 10px" }}
                            disabled={customizing === it.id}
                            onClick={() => toggleItem(it.id, true)}
                          >
                            {customizing === it.id ? "Removing..." : "Remove"}
                          </button>
                        )}
                      </div>
                    </motion.div>
                  );
                })}
              </div>

              {quote.removed_by_user.length > 0 && (
                <div style={{ marginTop: 16 }}>
                  <div className="muted" style={{ fontSize: 12, textTransform: "uppercase", letterSpacing: "0.04em", marginBottom: 8 }}>
                    Removed from your plan
                  </div>
                  <div className="stack" style={{ gap: 10 }}>
                    {quote.removed_by_user.map((r) => (
                      <div key={r.id} className="row" style={{ justifyContent: "space-between", gap: 12, flexWrap: "nowrap" }}>
                        <div style={{ minWidth: 0 }}>
                          <div className="row" style={{ gap: 8 }}>
                            <span className="badge badge-review" style={{ fontSize: 10, padding: "1px 8px", flexShrink: 0 }}>Removed</span>
                            <span style={{ fontWeight: 600, fontSize: 13 }}>{r.name}</span>
                          </div>
                          <div className="muted" style={{ fontSize: 12, marginTop: 2 }}>{r.reason}</div>
                        </div>
                        <button
                          className="btn-ghost"
                          style={{ fontSize: 12, padding: "4px 10px", whiteSpace: "nowrap", flexShrink: 0 }}
                          disabled={customizing === r.id}
                          onClick={() => toggleItem(r.id, false)}
                        >
                          {customizing === r.id ? "Adding back..." : `Add back (~${money(r.unit_price)}/mo)`}
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {customizeError && <div className="error-box" style={{ marginTop: 12 }}>{customizeError}</div>}

              {quote.dropped_for_budget_detail.length > 0 && (
                <div style={{ marginTop: 16 }}>
                  <div className="muted" style={{ fontSize: 12, textTransform: "uppercase", letterSpacing: "0.04em", marginBottom: 8 }}>
                    Removed to fit your budget
                  </div>
                  <div className="stack" style={{ gap: 6 }}>
                    {quote.dropped_for_budget_detail.map((d) => (
                      <div key={d.id} className="row" style={{ gap: 8, fontSize: 13 }}>
                        <span className="badge badge-review" style={{ fontSize: 10, padding: "1px 8px" }}>Removed</span>
                        <span>{d.name}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {quote.excluded.length > 0 && (
                <div style={{ marginTop: 16 }}>
                  <div className="muted" style={{ fontSize: 12, textTransform: "uppercase", letterSpacing: "0.04em", marginBottom: 8 }}>
                    Not recommended for your business
                  </div>
                  <div className="stack" style={{ gap: 8 }}>
                    {quote.excluded.map((e) => (
                      <div key={e.id} className="row" style={{ gap: 8, fontSize: 13, alignItems: "flex-start" }}>
                        <span className="badge badge-reject" style={{ fontSize: 10, padding: "1px 8px", flexShrink: 0 }}>Not eligible</span>
                        <span>
                          <b>{e.name}</b> &mdash; {e.reasons.join(", ")}
                          {e.unlock.length > 0 && <span className="muted"> ({e.unlock[0]})</span>}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </motion.div>

            <div className="row">
              <button className="btn-ghost" onClick={() => setShowTrace((s) => !s)}>
                {showTrace ? "Hide" : "Show"} why this price
              </button>
              <button className="btn-ghost" disabled={explaining} onClick={explain}>
                {explaining ? "Explaining..." : "Explain in plain language"}
              </button>
            </div>
            <AnimatePresence>
              {showTrace && (
                <motion.div
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: "auto" }}
                  exit={{ opacity: 0, height: 0 }}
                  className="card"
                  style={{ fontSize: 13, fontFamily: "monospace" }}
                >
                  {quote.trace.map((t, i) => <div key={i}>{t}</div>)}
                </motion.div>
              )}
              {explanation && (
                <motion.div
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: "auto" }}
                  exit={{ opacity: 0, height: 0 }}
                  className="card"
                  style={{ fontSize: 14 }}
                >
                  <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
                    <span className="muted" style={{ fontSize: 12, textTransform: "uppercase", letterSpacing: "0.04em" }}>
                      Plain-language explanation
                    </span>
                    <span className="sim-label">
                      {explanation.llmUsed ? "Local AI" : "Offline template"}
                      {explanation.translated ? " · translated" : ""}
                    </span>
                  </div>
                  {explanation.text}
                </motion.div>
              )}
            </AnimatePresence>
          </div>

          <div className="stack">
            <div className="card card-lg">
              <div className="muted" style={{ fontSize: 12, textTransform: "uppercase", letterSpacing: "0.04em", marginBottom: 10 }}>
                Price summary
              </div>
              <div className="line-item">
                <span className="muted">Monthly before GST</span>
                <span className="money"><CountUp value={quote.monthly_before_gst} format={money} /></span>
              </div>
              <div className="line-item">
                <span className="muted">GST (18%)</span>
                <span className="money"><CountUp value={quote.gst} format={money} /></span>
              </div>
              <div className="line-item total">
                <span>Monthly incl. GST</span>
                <span className="money"><CountUp value={quote.monthly_incl_gst} format={money} /></span>
              </div>

              {profile?.budget_inr != null && (
                quote.within_budget ? (
                  <div className="badge badge-pass" style={{ marginTop: 10, width: "100%", justifyContent: "center" }}>
                    Within your {money(profile.budget_inr)} budget
                  </div>
                ) : (
                  <div className="error-box" style={{ marginTop: 10, fontSize: 13 }}>
                    This is {money(quote.monthly_incl_gst - profile.budget_inr)} over your {money(profile.budget_inr)} budget.
                    {quote.dropped_for_budget_detail.length > 0
                      ? " We've already removed every optional add-on we can (see below) - the remaining items are all core to this plan for your business size and can't be dropped further."
                      : " Try removing optional add-ons below, or raise your budget."}
                  </div>
                )
              )}

              <div style={{ marginTop: 16, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
                <div className="line-item">
                  <span className="muted">Setup fee</span>
                  <span className="money">{quote.setup_total > 0 ? money(quote.setup_total) : "No setup fee"}</span>
                </div>
                <div className="line-item">
                  <span className="muted">Contract length</span>
                  <span>{quote.contract_months} months</span>
                </div>
                <div className="line-item">
                  <span className="muted">
                    <span className="sim-label">Simulated</span> Address feasibility
                  </span>
                  <span>{profile?.fibre_feasible === false ? "AirFiber swap" : "Fibre feasible"}</span>
                </div>
                <div className="line-item" style={{ alignItems: "flex-start" }}>
                  <span className="muted">Activation</span>
                  <span style={{ textAlign: "right" }}>
                    <div style={{ fontWeight: 600 }}>In {quote.install_days + 1} day{quote.install_days + 1 === 1 ? "" : "s"}</div>
                    <div className="muted" style={{ fontSize: 12 }}>by {quote.expected_activation} (demo timeline)</div>
                  </span>
                </div>
              </div>

              <button className="btn btn-primary" style={{ width: "100%", marginTop: 20 }} onClick={() => nav("/kyc")}>
                Continue to KYC
              </button>
            </div>

            <div className="card">
              <div className="row" style={{ justifyContent: "space-between", marginBottom: 2 }}>
                <div style={{ fontWeight: 600, fontSize: 14 }}>What-if simulator</div>
                {simLoading && <span className="sim-label">Repricing...</span>}
              </div>
              <p className="muted" style={{ fontSize: 12, marginTop: 4, marginBottom: 16 }}>
                Drag to see your plan reprice live &mdash; the real engine, not a preview.
              </p>
              <div className="stack" style={{ gap: 18 }}>
                <div>
                  <div className="row" style={{ justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
                    <span className="muted">Employees</span>
                    <span style={{ fontWeight: 600 }}>{simEmployees}</span>
                  </div>
                  <input
                    type="range" min={1} max={150} value={simEmployees}
                    onChange={(e) => setSimEmployees(Number(e.target.value))}
                    style={{ width: "100%" }}
                  />
                </div>
                <div>
                  <div className="row" style={{ justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
                    <span className="muted">Sites</span>
                    <span style={{ fontWeight: 600 }}>{simSites}</span>
                  </div>
                  <input
                    type="range" min={1} max={10} value={simSites}
                    onChange={(e) => setSimSites(Number(e.target.value))}
                    style={{ width: "100%" }}
                  />
                </div>
                <div>
                  <div className="row" style={{ justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
                    <span className="muted">Monthly budget</span>
                    <span style={{ fontWeight: 600 }}>{simBudgetStr ? money(Number(simBudgetStr)) : "No limit"}</span>
                  </div>
                  <input
                    type="range" min={2000} max={50000} step={500}
                    value={simBudgetStr ? Number(simBudgetStr) : 50000}
                    onChange={(e) => setSimBudgetStr(e.target.value)}
                    style={{ width: "100%" }}
                  />
                  {simBudgetStr && (
                    <button className="btn-ghost" style={{ marginTop: 4, padding: 0, fontSize: 11 }} onClick={() => setSimBudgetStr("")}>
                      Remove budget limit
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
