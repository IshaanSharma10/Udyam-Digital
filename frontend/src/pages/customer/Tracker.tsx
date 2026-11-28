import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import ProgressBar from "../../components/ProgressBar";
import { useJourney } from "../../journey/JourneyContext";
import {
  getOrder, advanceOrder, requestCancel, pauseOrder, resumeOrder, cancelOrder, requestDowngrade,
  getSeasonalBoostOffer, applySeasonalBoost, endSeasonalBoost, payInstallment,
  getAddSiteOffer, applyAddSite,
} from "../../api/endpoints";
import { ApiError } from "../../api/client";
import { money } from "../../format";
import type { Order, RetentionOffer, SeasonalBoost, AddSiteOffer } from "../../api/types";

const STAGE_INFO: Record<string, { desc: string }> = {
  Placed: { desc: "Your order and KYC verdict are recorded; our team has been notified." },
  "KYC verified": { desc: "Documents checked against the GST and Udyam registries; verdict confirmed." },
  "Site survey": { desc: "Field team confirms the installation path and equipment placement at your address." },
  Installation: { desc: "Engineer installs, cables and tests the equipment on site." },
  Activation: { desc: "Your connection and services go live and billing starts." },
};

export default function Tracker() {
  const nav = useNavigate();
  const { state } = useJourney();
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [advancing, setAdvancing] = useState(false);
  const [offer, setOffer] = useState<RetentionOffer | null>(null);
  const [offerLoading, setOfferLoading] = useState(false);
  const [pauseMonths, setPauseMonths] = useState(1);
  const [acting, setActing] = useState(false);
  const [downgradeRequested, setDowngradeRequested] = useState(false);
  const [seasonalOffer, setSeasonalOffer] = useState<SeasonalBoost | null>(null);
  const [seasonalLoading, setSeasonalLoading] = useState(false);
  const [boosting, setBoosting] = useState(false);
  const [payingInstallment, setPayingInstallment] = useState(false);
  const [addSiteOffer, setAddSiteOffer] = useState<AddSiteOffer | null>(null);
  const [addSiteLoading, setAddSiteLoading] = useState(false);
  const [addingSite, setAddingSite] = useState(false);

  const load = async () => {
    if (!state.orderId) return;
    try {
      setOrder(await getOrder(state.orderId));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load your order.");
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A seasonal boost is only worth offering once the connection is live, active, and doesn't
  // already have one applied - re-checked whenever the order's status changes.
  useEffect(() => {
    if (order?.stage !== "Activation" || order.status !== "Active" || order.active_boost) {
      setSeasonalOffer(null);
      return;
    }
    setSeasonalLoading(true);
    getSeasonalBoostOffer(order.order_id)
      .then((r) => setSeasonalOffer(r.offer))
      .catch(() => setSeasonalOffer(null))
      .finally(() => setSeasonalLoading(false));
  }, [order?.order_id, order?.stage, order?.status, order?.active_boost]);

  // An "add a site" offer only makes sense for an active, already-live Chain Connect order -
  // preview_add_site() on the backend returns null for every other template, so this quietly
  // does nothing for a single-site business.
  useEffect(() => {
    if (order?.stage !== "Activation" || order.status !== "Active") {
      setAddSiteOffer(null);
      return;
    }
    setAddSiteLoading(true);
    getAddSiteOffer(order.order_id)
      .then((r) => setAddSiteOffer(r.offer))
      .catch(() => setAddSiteOffer(null))
      .finally(() => setAddSiteLoading(false));
  }, [order?.order_id, order?.stage, order?.status]);

  const doPayInstallment = async () => {
    if (!state.orderId) return;
    setPayingInstallment(true);
    try {
      setOrder(await payInstallment(state.orderId));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not record this installment.");
    } finally {
      setPayingInstallment(false);
    }
  };

  const doAddSite = async () => {
    if (!state.orderId) return;
    setAddingSite(true);
    try {
      const updated = await applyAddSite(state.orderId);
      setOrder(updated);
      // Re-fetch rather than clear - a growing chain may want to add more than one site in a row.
      const next = await getAddSiteOffer(state.orderId);
      setAddSiteOffer(next.offer);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not add a site to this order.");
    } finally {
      setAddingSite(false);
    }
  };

  const doApplyBoost = async () => {
    if (!state.orderId) return;
    setBoosting(true);
    try {
      setOrder(await applySeasonalBoost(state.orderId));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not apply this seasonal boost.");
    } finally {
      setBoosting(false);
    }
  };

  const doEndBoost = async () => {
    if (!state.orderId) return;
    setBoosting(true);
    try {
      setOrder(await endSeasonalBoost(state.orderId));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not end this seasonal boost.");
    } finally {
      setBoosting(false);
    }
  };

  const advance = async () => {
    if (!state.orderId) return;
    setAdvancing(true);
    try {
      setOrder(await advanceOrder(state.orderId));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not advance the order.");
    } finally {
      setAdvancing(false);
    }
  };

  const openRetentionOffer = async () => {
    if (!state.orderId) return;
    setOfferLoading(true);
    setError(null);
    try {
      setOffer(await requestCancel(state.orderId));
      setPauseMonths(1);
      setDowngradeRequested(false);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load a retention offer.");
    } finally {
      setOfferLoading(false);
    }
  };

  const doPause = async () => {
    if (!state.orderId) return;
    setActing(true);
    try {
      setOrder(await pauseOrder(state.orderId, pauseMonths, "customer requested to cancel"));
      setOffer(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not pause this order.");
    } finally {
      setActing(false);
    }
  };

  const doResume = async () => {
    if (!state.orderId) return;
    setActing(true);
    try {
      setOrder(await resumeOrder(state.orderId));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not resume this order.");
    } finally {
      setActing(false);
    }
  };

  const doRequestDowngrade = async () => {
    if (!state.orderId || !offer?.downgrade_offer) return;
    setActing(true);
    try {
      const note = `switch to a ${money(offer.downgrade_offer.monthly_incl_gst)}/mo plan (removing ${offer.downgrade_offer.removed_items.join(", ")})`;
      setOrder(await requestDowngrade(state.orderId, note));
      setDowngradeRequested(true);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not request this downgrade.");
    } finally {
      setActing(false);
    }
  };

  const doCancel = async () => {
    if (!state.orderId) return;
    setActing(true);
    try {
      setOrder(await cancelOrder(state.orderId, "declined retention offer"));
      setOffer(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not cancel this order.");
    } finally {
      setActing(false);
    }
  };

  if (!state.orderId) {
    return (
      <div className="page">
        <p>No order yet. <button className="btn-ghost" onClick={() => nav("/")}>Start over</button></p>
      </div>
    );
  }

  const stages = order?.stages ?? [];
  const currentIdx = order ? stages.indexOf(order.stage) : -1;
  // Prefer the session's own quote, but fall back to the order's own stored snapshot (identical
  // data either way) so this page still renders fully when opened from the business dashboard,
  // possibly in a different browser session than the one that placed the order.
  const quote = state.quote ?? order?.quote;
  const profile = state.profile as Record<string, unknown> | undefined;
  const eventFor = (stage: string) => order?.events.find((e) => e.stage === stage);
  const activated = order?.stage === "Activation";

  return (
    <div className="page" style={{ maxWidth: 1240 }}>
      <ProgressBar step={4} />
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start", marginBottom: 16 }}>
        <div>
          <h1 style={{ fontSize: 22, marginBottom: 4 }}>Order tracker</h1>
          <p className="muted" style={{ margin: 0 }}>Order {order?.order_id}</p>
        </div>
        {activated ? (
          <span className="badge badge-pass" style={{ fontSize: 14, padding: "6px 16px" }}>Activated</span>
        ) : (
          <span className="sim-label">In progress &middot; expected {order?.expected_activation}</span>
        )}
      </div>

      {error && <div className="error-box">{error}</div>}

      <div className="tracker-grid">
        <div className="stack">
          {order && (
            <div className="card" style={{ position: "relative", paddingLeft: 36 }}>
              <div style={{ position: "absolute", left: 17, top: 10, bottom: 10, width: 2, background: "var(--border)" }} />
              <motion.div
                style={{ position: "absolute", left: 17, top: 10, width: 2, background: "var(--red)", transformOrigin: "top" }}
                initial={{ height: 0 }}
                animate={{ height: `${(currentIdx / (stages.length - 1)) * 100}%` }}
                transition={{ duration: 0.6 }}
              />
              <div className="stack" style={{ gap: 20 }}>
                {stages.map((stage, i) => {
                  const done = i < currentIdx;
                  const active = i === currentIdx;
                  const ev = eventFor(stage);
                  return (
                    <div key={stage} style={{ position: "relative" }}>
                      <div
                        style={{
                          position: "absolute", left: -36, top: 1, width: 20, height: 20, borderRadius: "50%",
                          background: done || active ? "var(--red)" : "#fff",
                          border: `2px solid ${done || active ? "var(--red)" : "var(--border)"}`,
                          display: "flex", alignItems: "center", justifyContent: "center", color: "#fff", fontSize: 11,
                        }}
                      >
                        {done && "✓"}
                        {active && (
                          <motion.div
                            style={{ position: "absolute", inset: -4, borderRadius: "50%", border: "2px solid var(--red)" }}
                            animate={{ scale: [1, 1.4], opacity: [0.7, 0] }}
                            transition={{ duration: 1.2, repeat: Infinity }}
                          />
                        )}
                      </div>
                      <div className="row" style={{ justifyContent: "space-between" }}>
                        <span style={{ fontWeight: active ? 700 : 600, color: done || active ? "var(--near-black)" : "var(--muted)" }}>
                          {stage}
                        </span>
                        {ev && <span className="muted" style={{ fontSize: 12 }}>{ev.created_at}</span>}
                      </div>
                      <div className="muted" style={{ fontSize: 13, marginTop: 2 }}>{STAGE_INFO[stage]?.desc}</div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          <div className="card">
            <div style={{ fontWeight: 600, marginBottom: 8 }}>Notifications</div>
            <AnimatePresence initial={false}>
              {order?.events.slice().reverse().map((ev, i) => (
                <motion.div
                  key={ev.created_at + i}
                  initial={{ opacity: 0, x: -16 }}
                  animate={{ opacity: 1, x: 0 }}
                  style={{ fontSize: 13, padding: "8px 0", borderBottom: "1px solid var(--border)" }}
                >
                  <b>{ev.stage}</b> &middot; {ev.message} <span className="muted">({ev.created_at})</span>
                </motion.div>
              ))}
            </AnimatePresence>
          </div>
        </div>

        <div className="stack">
          {quote && (
            <div className="card">
              <div className="muted" style={{ fontSize: 12, textTransform: "uppercase", letterSpacing: "0.04em", marginBottom: 8 }}>
                Your plan
              </div>
              <div style={{ fontWeight: 700, fontSize: 18 }}>{quote.template}</div>
              {typeof profile?.city === "string" && (
                <div className="muted" style={{ fontSize: 13, marginBottom: 10 }}>{profile.city}</div>
              )}
              <div style={{ borderTop: "1px solid var(--border)", paddingTop: 10 }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span className="muted">Monthly incl. GST</span>
                  <span className="money" style={{ fontWeight: 700 }}>{money(quote.monthly_incl_gst)}</span>
                </div>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span className="muted">Setup paid</span>
                  <span className="money">{money(quote.setup_total)}</span>
                </div>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span className="muted">Contract</span>
                  <span>{quote.contract_months} months</span>
                </div>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span className="muted">Items</span>
                  <span>{quote.items.length} products</span>
                </div>
              </div>
            </div>
          )}

          {order && order.setup_emi_months > 1 && order.setup_emi_plan && (
            <div className="card">
              <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
                <span style={{ fontWeight: 600, fontSize: 14 }}>Setup fee installments</span>
                <span className="muted" style={{ fontSize: 13 }}>
                  {order.setup_emi_paid_count}/{order.setup_emi_plan.length} paid
                </span>
              </div>
              {order.setup_emi_paid_count < order.setup_emi_plan.length ? (
                <>
                  <p className="muted" style={{ fontSize: 13, margin: "0 0 10px" }}>
                    Next installment: <b>{money(order.setup_emi_plan[order.setup_emi_paid_count])}</b>
                  </p>
                  <button className="btn btn-secondary" disabled={payingInstallment} onClick={doPayInstallment}>
                    <span className="sim-label" style={{ marginRight: 8 }}>Demo</span>
                    {payingInstallment ? "Recording..." : "Pay next installment"}
                  </button>
                </>
              ) : (
                <div className="badge badge-pass">Setup fee fully paid</div>
              )}
            </div>
          )}

          {!addSiteOffer && addSiteLoading && (
            <div className="card"><div className="skeleton" style={{ height: 48 }} /></div>
          )}
          {addSiteOffer && (
            <motion.div className="card" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
              <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 6 }}>&#127970; Opening another branch?</div>
              <p className="muted" style={{ fontSize: 13, margin: "0 0 8px" }}>
                Add a site to this plan &mdash; {addSiteOffer.current_sites} &rarr; {addSiteOffer.new_sites} sites,
                the same bundle scaled up and re-priced.
              </p>
              <p style={{ fontSize: 13, margin: "0 0 10px" }}>
                <b>+{money(addSiteOffer.added_monthly_incl_gst)}/mo</b>
                {addSiteOffer.added_setup_total > 0 && <> &middot; +{money(addSiteOffer.added_setup_total)} setup</>}
              </p>
              <button className="btn btn-secondary" disabled={addingSite} onClick={doAddSite}>
                {addingSite ? "Adding site..." : "Add this site"}
              </button>
            </motion.div>
          )}

          {order?.active_boost && (
            <motion.div className="card" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
              <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
                <span style={{ fontWeight: 600, fontSize: 14 }}>&#127881; {order.active_boost.label}</span>
                <span className="badge badge-pass">Active</span>
              </div>
              <p className="muted" style={{ fontSize: 13, margin: "0 0 8px" }}>
                +{order.active_boost.added_units} {order.active_boost.product_name} &mdash; <b>+{money(order.active_boost.added_monthly_incl_gst)}/mo</b>{" "}
                until <b>{order.active_boost.until}</b>.
              </p>
              <button className="btn-ghost" style={{ fontSize: 12 }} disabled={boosting} onClick={doEndBoost}>
                {boosting ? "Ending..." : "End boost now"}
              </button>
            </motion.div>
          )}

          {!order?.active_boost && (seasonalOffer || seasonalLoading) && order?.status === "Active" && (
            <motion.div className="card" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
              {seasonalLoading && !seasonalOffer ? (
                <div className="skeleton" style={{ height: 48 }} />
              ) : seasonalOffer ? (
                <>
                  <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 6 }}>&#127881; {seasonalOffer.label}</div>
                  <p className="muted" style={{ fontSize: 13, margin: "0 0 8px" }}>{seasonalOffer.reason}</p>
                  <p style={{ fontSize: 13, margin: "0 0 10px" }}>
                    Add {seasonalOffer.added_units} {seasonalOffer.product_name} for{" "}
                    <b>+{money(seasonalOffer.added_monthly_incl_gst)}/mo</b>.
                  </p>
                  <button className="btn btn-secondary" disabled={boosting} onClick={doApplyBoost}>
                    {boosting ? "Adding..." : "Add seasonal boost"}
                  </button>
                </>
              ) : null}
            </motion.div>
          )}

          <div className="card">
            <div className="muted" style={{ fontSize: 12, textTransform: "uppercase", letterSpacing: "0.04em", marginBottom: 8 }}>
              Order status
            </div>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <span className="muted">KYC verdict</span>
              <span className={`badge ${order?.kyc_verdict === "PASS" ? "badge-pass" : order?.kyc_verdict === "REJECT" ? "badge-reject" : "badge-review"}`}>
                {order?.kyc_verdict}
              </span>
            </div>
            <div className="row" style={{ justifyContent: "space-between", marginTop: 8 }}>
              <span className="muted">Placed on</span>
              <span style={{ fontSize: 13 }}>{order?.created_at}</span>
            </div>
            <div className="row" style={{ justifyContent: "space-between", marginTop: 8 }}>
              <span className="muted">Expected activation</span>
              <span style={{ fontSize: 13 }}>{order?.expected_activation}</span>
            </div>
          </div>

          <div className="card">
            {!activated ? (
              <>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>Fast-forward the demo</div>
                <p className="muted" style={{ fontSize: 13, marginTop: 0 }}>
                  In real life each stage can take a few days. Skip ahead to see what happens next.
                </p>
                <button className="btn btn-secondary" style={{ width: "100%" }} disabled={advancing} onClick={advance}>
                  <span className="sim-label" style={{ marginRight: 8 }}>Demo</span>
                  {advancing ? "Fast-forwarding..." : "Time fast-forwarded"}
                </button>
              </>
            ) : order?.status === "Cancelled" ? (
              <>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>Connection cancelled</div>
                <p className="muted" style={{ fontSize: 13, marginTop: 0, marginBottom: 0 }}>
                  This connection has been cancelled and is no longer billed.
                </p>
              </>
            ) : order?.status === "Paused" ? (
              <>
                <div className="badge badge-review" style={{ marginBottom: 8 }}>Paused</div>
                <p className="muted" style={{ fontSize: 13, marginTop: 0 }}>
                  Your line is on hold until <b>{order.paused_until}</b>
                  {order.pause_reason ? ` (${order.pause_reason})` : ""}. No regular billing while paused.
                </p>
                <button className="btn btn-primary" style={{ width: "100%" }} disabled={acting} onClick={doResume}>
                  {acting ? "Resuming..." : "Resume my connection now"}
                </button>
              </>
            ) : (
              <>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>You&rsquo;re live</div>
                <p className="muted" style={{ fontSize: 13, marginTop: 0, marginBottom: 12 }}>
                  Your connection is active. Billing starts from today; the next invoice date is shown in your account.
                </p>
                {!offer ? (
                  <button className="btn-ghost" style={{ fontSize: 13 }} disabled={offerLoading} onClick={openRetentionOffer}>
                    {offerLoading ? "Loading..." : "Thinking of cancelling?"}
                  </button>
                ) : (
                  <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="stack" style={{ gap: 12 }}>
                    <div style={{ fontWeight: 600, fontSize: 14 }}>Before you go &mdash; a couple of options</div>

                    <div className="card" style={{ padding: 12 }}>
                      <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Pause instead</div>
                      <p className="muted" style={{ fontSize: 12, margin: "0 0 8px" }}>
                        Hold your line and number for up to {offer.pause_offer.max_months} months at{" "}
                        <b>{money(offer.pause_offer.monthly_hold_fee)}/mo</b> instead of {money(offer.pause_offer.normal_monthly_fee)}/mo.
                        No installation needed to come back.
                      </p>
                      <div className="row" style={{ gap: 8 }}>
                        <select className="field" style={{ width: "auto" }} value={pauseMonths} onChange={(e) => setPauseMonths(Number(e.target.value))}>
                          {Array.from({ length: offer.pause_offer.max_months }, (_, i) => i + 1).map((m) => (
                            <option key={m} value={m}>{m} month{m > 1 ? "s" : ""}</option>
                          ))}
                        </select>
                        <button className="btn btn-secondary" disabled={acting} onClick={doPause}>
                          {acting ? "Pausing..." : "Pause my connection"}
                        </button>
                      </div>
                    </div>

                    {offer.downgrade_offer && (
                      <div className="card" style={{ padding: 12 }}>
                        <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Or switch to a lighter plan</div>
                        <p className="muted" style={{ fontSize: 12, margin: "0 0 8px" }}>
                          Drop {offer.downgrade_offer.removed_items.join(", ")} and pay{" "}
                          <b>{money(offer.downgrade_offer.monthly_incl_gst)}/mo</b> &mdash; save {money(offer.downgrade_offer.monthly_savings)}/mo.
                        </p>
                        <button className="btn btn-secondary" disabled={acting || downgradeRequested} onClick={doRequestDowngrade}>
                          {downgradeRequested ? "Requested ✓" : acting ? "Requesting..." : "Request this downgrade"}
                        </button>
                      </div>
                    )}

                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <button className="btn-ghost" style={{ fontSize: 12 }} onClick={() => setOffer(null)}>
                        Never mind, keep my plan
                      </button>
                      <button className="btn-ghost" style={{ fontSize: 12, color: "var(--reject)" }} disabled={acting} onClick={doCancel}>
                        {acting ? "Cancelling..." : "No thanks, cancel anyway"}
                      </button>
                    </div>
                  </motion.div>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
