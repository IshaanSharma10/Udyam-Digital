import { useEffect, useRef, useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import DigitalTwin from "../../components/DigitalTwin";
import CountUp from "../../components/CountUp";
import { useJourney } from "../../journey/JourneyContext";
import { fullStory, customizeQuote } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import { gstFormatOk, gstChecksumOk } from "../../gstin";
import { money } from "../../format";
import type { FullStoryResponse, FullStoryErrorResponse, Quote, Profile } from "../../api/types";

const LOADING_STEPS = [
  "Reading your registration...",
  "Finding similar businesses...",
  "Building your package...",
  "Checking your documents...",
  "Preparing your summary...",
];

function isError(r: FullStoryResponse | FullStoryErrorResponse): r is FullStoryErrorResponse {
  return "error" in r && !!r.error;
}

export default function FullStory() {
  const nav = useNavigate();
  const { setProfile, setQuote: setJourneyQuote, setGstin: setJourneyGstin } = useJourney();
  const [gstin, setGstin] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [loadingStep, setLoadingStep] = useState(0);
  const [result, setResult] = useState<FullStoryResponse | null>(null);
  const [errorResult, setErrorResult] = useState<FullStoryErrorResponse | null>(null);
  const [networkError, setNetworkError] = useState<string | null>(null);
  const [bundle, setBundle] = useState<Quote | null>(null);
  const [customizing, setCustomizing] = useState<string | null>(null);
  const [showTrace, setShowTrace] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | undefined>(undefined);

  useEffect(() => () => window.clearInterval(timerRef.current), []);

  const cleaned = gstin.replace(/\s+/g, "").toUpperCase();
  const formatOk = cleaned.length === 15 && gstFormatOk(cleaned);
  const checksumOk = formatOk && gstChecksumOk(cleaned);

  const submit = async () => {
    setSubmitting(true);
    setLoadingStep(0);
    setNetworkError(null);
    setResult(null);
    setErrorResult(null);
    timerRef.current = window.setInterval(() => {
      setLoadingStep((s) => Math.min(s + 1, LOADING_STEPS.length - 1));
    }, 700);
    try {
      const r = await fullStory(cleaned);
      if (isError(r)) {
        setErrorResult(r);
      } else {
        setResult(r);
        setBundle(r.step4_bundle);
      }
    } catch (e) {
      setNetworkError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
    } finally {
      window.clearInterval(timerRef.current);
      setSubmitting(false);
    }
  };

  const reset = () => {
    setResult(null);
    setErrorResult(null);
    setNetworkError(null);
    setBundle(null);
    setConfirmed(false);
  };

  const toggleItem = async (itemId: string, nowRemoved: boolean) => {
    if (!bundle) return;
    setCustomizing(itemId);
    const currentlyRemoved = bundle.removed_by_user.map((r) => r.id);
    const nextRemoved = nowRemoved ? [...currentlyRemoved, itemId] : currentlyRemoved.filter((id) => id !== itemId);
    try {
      const updated = await customizeQuote(bundle.quote_id, nextRemoved);
      setBundle(updated);
    } finally {
      setCustomizing(null);
    }
  };

  const continueToKyc = () => {
    if (!result || !bundle) return;
    const p = result.step3_profile;
    const profile: Profile = {
      business_type: p.trade_name,
      segment: p.segment,
      employees: p.employees,
      sites: p.sites,
      city: p.city,
      city_tier: p.city_tier,
      has_gstin: true,
      budget_inr: null,
      fibre_feasible: true,
      devices: p.segment === "mfg" ? 10 : 0,
    };
    setProfile(profile as unknown as Record<string, unknown>, `${p.trade_name} (via GST number)`);
    setJourneyQuote(bundle);
    // The owner just typed this in themselves - the backend only ever hands back a masked copy
    // (by design), so this is the one point the real number is available to carry forward to an
    // order, letting them find it again later in the business dashboard.
    setJourneyGstin(cleaned);
    nav("/kyc");
  };

  const copyMessage = async () => {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(result.step8_share_message);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      /* clipboard not available - Copy button simply won't confirm, no crash */
    }
  };

  const statusBadgeClass = (status: string) =>
    status === "Active" ? "badge-pass" : status === "Suspended" ? "badge-review" : "badge-reject";

  const notActive = result && result.step2_registry.status !== "Active";

  return (
    <div className="page" style={{ maxWidth: 1000 }}>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 16 }}>
        <Link to="/" className="muted" style={{ fontSize: 14 }}>&larr; Home</Link>
        <span className="sim-label">One Number, Full Story</span>
      </div>

      {!result && !errorResult && (
        <div className="card card-lg" style={{ maxWidth: 560, margin: "40px auto" }}>
          <h1 style={{ fontSize: 22, marginBottom: 6, textAlign: "center" }}>Start with your GST number</h1>
          <p className="muted" style={{ textAlign: "center", marginTop: 0, marginBottom: 24 }}>
            One number tells us almost everything we need &mdash; business details, a recommended
            plan, and a head start on KYC.
          </p>
          <div style={{ position: "relative" }}>
            <input
              className="field"
              style={{ fontSize: 18, padding: "16px 44px 16px 16px", textAlign: "center", letterSpacing: "0.04em" }}
              placeholder="Enter your 15-digit GST number"
              value={gstin}
              maxLength={15}
              disabled={submitting}
              onChange={(e) => setGstin(e.target.value.toUpperCase())}
            />
            {formatOk && (
              <span
                style={{ position: "absolute", right: 14, top: "50%", transform: "translateY(-50%)", fontSize: 20 }}
                title={checksumOk ? "Looks valid" : "Format OK, checksum doesn't match"}
              >
                {checksumOk ? <span style={{ color: "var(--pass)" }}>&#10003;</span> : <span style={{ color: "var(--review)" }}>!</span>}
              </span>
            )}
          </div>
          {networkError && <div className="error-box" style={{ marginTop: 16 }}>{networkError}</div>}
          <button
            className="btn btn-primary"
            style={{ width: "100%", marginTop: 16, padding: "14px" }}
            disabled={cleaned.length < 15 || submitting}
            onClick={submit}
          >
            {submitting ? "Working..." : "See my full story"}
          </button>

          {submitting && (
            <div className="stack" style={{ marginTop: 20, gap: 8 }}>
              {LOADING_STEPS.map((label, i) => (
                <div key={label} className="row" style={{ gap: 10, opacity: i <= loadingStep ? 1 : 0.35 }}>
                  <span
                    style={{
                      width: 8, height: 8, borderRadius: "50%", flexShrink: 0,
                      background: i <= loadingStep ? "var(--red)" : "var(--border)",
                    }}
                  />
                  <span style={{ fontSize: 13 }}>{label}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {errorResult && (
        <div className="card card-lg" style={{ maxWidth: 560, margin: "40px auto" }}>
          <div className="error-box">
            <div style={{ fontWeight: 600, marginBottom: 4 }}>{errorResult.error.message}</div>
            {errorResult.error.nearest_match && (
              <div style={{ fontSize: 13 }}>Did you mean a GSTIN close to {errorResult.error.nearest_match}?</div>
            )}
          </div>
          <button className="btn btn-secondary" style={{ marginTop: 16 }} onClick={reset}>Try another number</button>
        </div>
      )}

      {result && (
        <div className="stack" style={{ gap: 20 }}>
          {/* Panel 1: business details */}
          <motion.div className="card card-lg" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3 }}>
            <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
              <div>
                <div style={{ fontWeight: 700, fontSize: 18 }}>{result.step3_profile.trade_name}</div>
                <div className="muted" style={{ fontSize: 13 }}>{result.step3_profile.legal_name}</div>
              </div>
              <span className={`badge ${statusBadgeClass(result.step2_registry.status)}`}>{result.step2_registry.status}</span>
            </div>
            <div className="muted" style={{ fontSize: 13, marginTop: 10 }}>{result.step3_profile.address}</div>
            <div className="row" style={{ marginTop: 10, gap: 16, fontSize: 13 }}>
              <span>GSTIN: {result.masked_gstin}</span>
              <span>&middot;</span>
              <span>{result.step3_profile.constitution}</span>
              <span>&middot;</span>
              <span>Tier {result.step3_profile.city_tier} city</span>
            </div>
            {!confirmed ? (
              <button className="btn btn-secondary" style={{ marginTop: 14 }} onClick={() => setConfirmed(true)}>
                Confirm these details
              </button>
            ) : (
              <div className="badge badge-pass" style={{ marginTop: 14 }}>Confirmed</div>
            )}
          </motion.div>

          {notActive ? (
            <motion.div className="card card-lg" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}>
              <div className="error-box" style={{ marginBottom: 16 }}>{result.step2_registry.next_step_message}</div>
              <div style={{ fontWeight: 600, marginBottom: 8 }}>What you can do</div>
              <ul style={{ fontSize: 14, paddingLeft: 20, margin: 0 }}>
                <li>Resolve the {result.step2_registry.status.toLowerCase()} status with the GST department, then try again here.</li>
                <li>Or continue right now without a GSTIN &mdash; the Dukaan Starter plan needs none.</li>
              </ul>
              <div className="row" style={{ marginTop: 16 }}>
                <button className="btn btn-secondary" onClick={reset}>Try another number</button>
                <Link to="/advisor" className="btn btn-primary">Continue without GST</Link>
              </div>
            </motion.div>
          ) : (
            <>
              {/* Panel 2: digital twin reveal */}
              <motion.div className="card card-lg" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}>
                <DigitalTwin readiness={result.step5_readiness} peerCount={result.step6_peer_insights.matched_count} />
              </motion.div>

              {/* Panel 3: peer insights */}
              <motion.div className="card card-lg" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.4 }}>
                <div style={{ fontWeight: 700, fontSize: 17, marginBottom: 4 }}>What similar businesses chose</div>
                <p className="muted" style={{ fontSize: 13, marginTop: 0, marginBottom: 16 }}>
                  Out of {result.step6_peer_insights.matched_count} activated businesses in your segment and city tier.
                </p>
                {result.step6_peer_insights.top_products.length === 0 ? (
                  <p className="muted" style={{ fontSize: 13 }}>Not enough matching businesses yet to show peer data.</p>
                ) : (
                  <>
                    <div className="stack" style={{ gap: 10, marginBottom: 16 }}>
                      {result.step6_peer_insights.top_products.map((p) => (
                        <div key={p.product_id} className="card" style={{ padding: 12 }}>
                          <div style={{ fontSize: 14 }}>
                            <b>{p.count} out of {p.total}</b> businesses like yours chose <b>{p.product_name}</b> ({p.percentage}%)
                          </div>
                        </div>
                      ))}
                    </div>
                    <ResponsiveContainer width="100%" height={180}>
                      <BarChart data={result.step6_peer_insights.top_products} layout="vertical" margin={{ left: 24 }}>
                        <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="var(--border)" />
                        <XAxis type="number" tick={{ fontSize: 11 }} unit="%" />
                        <YAxis dataKey="product_name" type="category" width={140} tick={{ fontSize: 11 }} />
                        <Tooltip />
                        <Bar dataKey="percentage" fill="var(--red)" radius={[0, 6, 6, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </>
                )}
              </motion.div>

              {/* Panel 4: bundle */}
              {bundle && (
                <motion.div className="card card-lg" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.6 }}>
                  <div className="row" style={{ justifyContent: "space-between", marginBottom: 4 }}>
                    <div style={{ fontWeight: 700, fontSize: 17 }}>{bundle.template}</div>
                    <span className="muted" style={{ fontSize: 13 }}>{bundle.items.length} items</span>
                  </div>
                  <div className="stack" style={{ gap: 12, marginTop: 10 }}>
                    {bundle.items.map((it) => {
                      const isOptional = bundle.optional_item_ids.includes(it.id);
                      return (
                        <div key={it.id} style={{ display: "flex", justifyContent: "space-between", gap: 12, paddingBottom: 10, borderBottom: "1px solid var(--border)" }}>
                          <div>
                            <div className="row" style={{ gap: 8 }}>
                              <span className={`badge ${isOptional ? "badge-review" : "badge-pass"}`} style={{ fontSize: 10, padding: "1px 8px" }}>
                                {isOptional ? "Recommended" : "Included"}
                              </span>
                              <span style={{ fontWeight: 600 }}>{it.name} &times;{it.qty}</span>
                            </div>
                            <div className="muted" style={{ fontSize: 13, marginTop: 2 }}>{it.reason}</div>
                          </div>
                          <div className="row" style={{ gap: 12, flexShrink: 0 }}>
                            <div className="money" style={{ fontWeight: 600, whiteSpace: "nowrap" }}>{money(it.line_monthly)}/mo</div>
                            {isOptional && (
                              <button className="btn-ghost" style={{ fontSize: 12, padding: "4px 10px" }} disabled={customizing === it.id} onClick={() => toggleItem(it.id, true)}>
                                {customizing === it.id ? "..." : "Remove"}
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  {bundle.removed_by_user.length > 0 && (
                    <div className="stack" style={{ gap: 6, marginTop: 12 }}>
                      {bundle.removed_by_user.map((r) => (
                        <div key={r.id} className="row" style={{ justifyContent: "space-between", fontSize: 13 }}>
                          <span><span className="badge badge-review" style={{ fontSize: 10, padding: "1px 8px", marginRight: 6 }}>Removed</span>{r.name}</span>
                          <button className="btn-ghost" style={{ fontSize: 12 }} disabled={customizing === r.id} onClick={() => toggleItem(r.id, false)}>
                            Add back (~{money(r.unit_price)}/mo)
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                  {bundle.excluded.length > 0 && (
                    <div className="stack" style={{ gap: 6, marginTop: 12 }}>
                      {bundle.excluded.map((e) => (
                        <div key={e.id} className="row" style={{ gap: 8, fontSize: 13 }}>
                          <span className="badge badge-reject" style={{ fontSize: 10, padding: "1px 8px" }}>Not eligible</span>
                          <span><b>{e.name}</b> &mdash; {e.reasons.join(", ")}{e.unlock.length > 0 && <span className="muted"> ({e.unlock[0]})</span>}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  <div style={{ marginTop: 16, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
                    <div className="line-item">
                      <span className="muted">Monthly before GST</span>
                      <span className="money"><CountUp value={bundle.monthly_before_gst} format={money} /></span>
                    </div>
                    <div className="line-item">
                      <span className="muted">GST (18%)</span>
                      <span className="money"><CountUp value={bundle.gst} format={money} /></span>
                    </div>
                    <div className="line-item total">
                      <span>Monthly incl. GST</span>
                      <span className="money"><CountUp value={bundle.monthly_incl_gst} format={money} /></span>
                    </div>
                  </div>
                  <div style={{ marginTop: 16, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
                    <div className="line-item">
                      <span className="muted">Setup fee</span>
                      <span className="money">{bundle.setup_total > 0 ? money(bundle.setup_total) : "No setup fee"}</span>
                    </div>
                    <div className="line-item">
                      <span className="muted">Contract length</span>
                      <span>{bundle.contract_months} months</span>
                    </div>
                    <div className="line-item">
                      <span className="muted">First month total</span>
                      <span className="money">{money(bundle.first_month_total)}</span>
                    </div>
                    <div className="line-item" style={{ alignItems: "flex-start" }}>
                      <span className="muted">Activation</span>
                      <span style={{ textAlign: "right" }}>
                        <div style={{ fontWeight: 600 }}>In {bundle.install_days + 1} day{bundle.install_days + 1 === 1 ? "" : "s"}</div>
                        <div className="muted" style={{ fontSize: 12 }}>by {bundle.expected_activation} (demo timeline)</div>
                      </span>
                    </div>
                  </div>
                  <button className="btn-ghost" style={{ marginTop: 8, padding: 0 }} onClick={() => setShowTrace((s) => !s)}>
                    {showTrace ? "Hide" : "Show"} why this price
                  </button>
                  <AnimatePresence>
                    {showTrace && (
                      <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }}
                        style={{ fontSize: 12, fontFamily: "monospace", marginTop: 8 }}>
                        {bundle.trace.map((t, i) => <div key={i}>{t}</div>)}
                      </motion.div>
                    )}
                  </AnimatePresence>
                </motion.div>
              )}

              {/* Panel 5: KYC progress */}
              <motion.div className="card card-lg" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.8 }}>
                <div style={{ fontWeight: 700, fontSize: 17, marginBottom: 10 }}>KYC, already a head start</div>
                <div style={{ height: 6, background: "var(--off-white)", borderRadius: 3, overflow: "hidden", marginBottom: 16 }}>
                  <motion.div style={{ height: "100%", background: "var(--red)" }} initial={{ width: 0 }} animate={{ width: "40%" }} transition={{ duration: 0.8 }} />
                </div>
                <div className="row" style={{ marginBottom: 14 }}>
                  {Object.entries(result.step7_kyc_prefill.prefilled).map(([key, f]) => (
                    <span key={key} className="badge badge-pass" title={f.source}>{key.replace(/_/g, " ")}</span>
                  ))}
                </div>
                <div className="muted" style={{ fontSize: 12, textTransform: "uppercase", letterSpacing: "0.04em", marginBottom: 8 }}>
                  Still needed
                </div>
                <div className="row">
                  {result.step7_kyc_prefill.needed.map((n) => (
                    <span key={n.document} className="tag-neutral">{n.document.replace(/_/g, " ")}</span>
                  ))}
                </div>
                <button className="btn btn-primary" style={{ marginTop: 16 }} onClick={continueToKyc}>
                  Continue to KYC
                </button>
              </motion.div>

              {/* Panel 6: share */}
              <motion.div className="card card-lg" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.0 }}>
                <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
                  <div style={{ fontWeight: 700, fontSize: 17 }}>Share with your partner</div>
                  <span className="sim-label">Simulated share</span>
                </div>
                <div style={{ background: "#dcf8c6", borderRadius: 12, padding: 14, fontSize: 14, maxWidth: 480 }}>
                  {result.step8_share_message}
                </div>
                <div className="row" style={{ marginTop: 14 }}>
                  <button className="btn btn-secondary" onClick={copyMessage}>{copied ? "Copied!" : "Copy"}</button>
                  <a
                    className="btn btn-primary"
                    href={`https://wa.me/?text=${encodeURIComponent(result.step8_share_message)}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Share on WhatsApp
                  </a>
                </div>
              </motion.div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
