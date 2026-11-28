import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import ProgressBar from "../../components/ProgressBar";
import { useJourney } from "../../journey/JourneyContext";
import { createConsent, uploadKyc, kycVerdict, kycSpecimen, specimenFileUrl } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import type { KycResult } from "../../api/types";

const CONSENT_TEXT =
  "I consent to Udyam Digital collecting my GST certificate, Udyam certificate, signatory ID and a recent " +
  "address proof solely to verify my business for this order. Documents are checked automatically, retained only " +
  "for the duration of onboarding, and never shared beyond what is needed to activate my connection.";

const SLOTS: Array<{ key: string; label: string }> = [
  { key: "gst_certificate", label: "GST certificate" },
  { key: "udyam_certificate", label: "Udyam certificate" },
  { key: "signatory_id", label: "Signatory ID" },
  { key: "address_proof", label: "Address proof" },
];

type SlotState = { status: "empty" | "uploading" | "scanning" | "done" | "error"; result?: KycResult; error?: string };

function Badge({ verdict }: { verdict: string }) {
  const cls = verdict === "PASS" ? "badge-pass" : verdict === "REJECT" ? "badge-reject" : "badge-review";
  return <span className={`badge ${cls}`}>{verdict}</span>;
}

export default function ConsentKyc() {
  const nav = useNavigate();
  const { state, setConsentId, setKycResult, setKycVerdict } = useJourney();
  const [accepted, setAccepted] = useState(!!state.consentId);
  const [consentLoading, setConsentLoading] = useState(false);
  const [slots, setSlots] = useState<Record<string, SlotState>>(
    () =>
      Object.fromEntries(
        SLOTS.map((s) => [s.key, state.kycResults[s.key] ? { status: "done" as const, result: state.kycResults[s.key] } : { status: "empty" as const }]),
      ),
  );
  const [specimenId, setSpecimenId] = useState("K02");
  const [specimenPreview, setSpecimenPreview] = useState<KycResult | null>(null);
  const [specimenIsCached, setSpecimenIsCached] = useState(true);
  const [specimenBusy, setSpecimenBusy] = useState(false);
  // Hidden by default - the specimen picker is a demo/testing convenience (cached fake documents),
  // not something a real customer or a judge evaluating the live flow should see unprompted. It
  // persists per browser session only (sessionStorage), same convention as the rest of this app's
  // ephemeral demo-session state, so a presenter doesn't have to re-enable it on every page visit
  // mid-demo, but a fresh session always starts with it hidden.
  const [demoMode, setDemoMode] = useState(() => {
    try {
      return sessionStorage.getItem("udyam_demo_mode") === "1";
    } catch {
      return false;
    }
  });
  const toggleDemoMode = () => {
    setDemoMode((prev) => {
      const next = !prev;
      try {
        sessionStorage.setItem("udyam_demo_mode", next ? "1" : "0");
      } catch {
        /* ignore */
      }
      return next;
    });
  };
  const [overallVerdict, setOverallVerdict] = useState<string | null>(state.kycVerdict ?? null);
  const [overallFindings, setOverallFindings] = useState<KycResult["findings"]>([]);
  const [verdictError, setVerdictError] = useState<string | null>(null);

  const acceptConsent = async () => {
    setConsentLoading(true);
    try {
      const res = await createConsent("kyc", CONSENT_TEXT, "v1");
      setConsentId(res.consent_id);
      setAccepted(true);
    } catch {
      setAccepted(false);
    } finally {
      setConsentLoading(false);
    }
  };

  // A replaced document invalidates any verdict already computed from the old one.
  const clearStaleVerdict = () => {
    setOverallVerdict(null);
    setOverallFindings([]);
    setVerdictError(null);
  };

  const resetSlot = (docKey: string) => {
    setSlots((s) => ({ ...s, [docKey]: { status: "empty" } }));
    clearStaleVerdict();
  };

  const doUpload = async (docKey: string, file: File) => {
    if (!state.consentId) return;
    clearStaleVerdict();
    setSlots((s) => ({ ...s, [docKey]: { status: "uploading" } }));
    await new Promise((r) => setTimeout(r, 350));
    setSlots((s) => ({ ...s, [docKey]: { status: "scanning" } }));
    try {
      await new Promise((r) => setTimeout(r, 900));
      const result = await uploadKyc(state.consentId, docKey, file);
      setSlots((s) => ({ ...s, [docKey]: { status: "done", result } }));
      setKycResult(docKey, result);
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : "Upload failed";
      setSlots((s) => ({ ...s, [docKey]: { status: "error", error: msg } }));
    }
  };

  const loadSpecimenPreview = async (id: string) => {
    setSpecimenId(id);
    try {
      const r = await kycSpecimen(id);
      setSpecimenPreview(r);
      setSpecimenIsCached(true);
    } catch {
      setSpecimenPreview(null);
    }
  };

  const rerunSpecimenLive = async () => {
    if (!state.consentId) return;
    setSpecimenBusy(true);
    setSpecimenPreview(null); // clear the stale cached result while the live run is in progress
    try {
      for (const slot of SLOTS) {
        const blob = await fetch(specimenFileUrl(specimenId, slot.key)).then((r) => r.blob());
        const file = new File([blob], `${specimenId}_${slot.key}.png`, { type: "image/png" });
        await doUpload(slot.key, file);
      }
      // Replace the summary box with the verdict from the documents just uploaded, computed the
      // same way "Get combined verdict" does - never the pre-fetched cached result, so the label
      // and the verdict shown here can never disagree with what actually just ran.
      const combined = await kycVerdict(state.consentId);
      setSpecimenPreview({ verdict: combined.verdict as KycResult["verdict"], findings: combined.findings });
      setSpecimenIsCached(false);
    } finally {
      setSpecimenBusy(false);
    }
  };

  const allUploaded = SLOTS.every((s) => slots[s.key]?.status === "done");

  const getVerdict = async () => {
    if (!state.consentId) return;
    setVerdictError(null);
    try {
      const v = await kycVerdict(state.consentId);
      setOverallVerdict(v.verdict);
      setOverallFindings(v.findings);
      setKycVerdict(v.verdict);
    } catch (e) {
      setVerdictError(e instanceof ApiError ? e.message : "Could not compute a verdict.");
    }
  };

  return (
    <div className="page">
      <ProgressBar step={2} />
      <h1 style={{ fontSize: 22, marginBottom: 4 }}>Consent &amp; KYC</h1>
      <p className="muted" style={{ marginTop: 0 }}>Four documents, checked automatically against our registries.</p>

      <div className="card">
        <div style={{ fontWeight: 600, marginBottom: 8 }}>Consent notice</div>
        <p style={{ fontSize: 14, color: "var(--muted)" }}>{CONSENT_TEXT}</p>
        {!accepted ? (
          <button className="btn btn-primary" disabled={consentLoading} onClick={acceptConsent}>
            {consentLoading ? "Recording consent..." : "I consent"}
          </button>
        ) : (
          <div className="badge badge-pass">Consent recorded</div>
        )}
      </div>

      <div style={{ marginTop: 16 }}>
        <button className="btn-ghost" style={{ fontSize: 12, padding: "4px 8px" }} onClick={toggleDemoMode}>
          {demoMode ? "Hide demo tools" : "Demo tools"}
        </button>
      </div>

      {demoMode && (
        <div className="card" style={{ marginTop: 12, opacity: accepted ? 1 : 0.5, pointerEvents: accepted ? "auto" : "none" }}>
          <div style={{ fontWeight: 600, marginBottom: 4 }}>Try a specimen (cached results)</div>
          <div className="row">
            <select className="field" style={{ maxWidth: 140 }} value={specimenId} onChange={(e) => loadSpecimenPreview(e.target.value)}>
              {Array.from({ length: 12 }, (_, i) => `K${String(i + 1).padStart(2, "0")}`).map((id) => (
                <option key={id} value={id}>{id}</option>
              ))}
            </select>
            <button className="btn btn-secondary" onClick={() => loadSpecimenPreview(specimenId)}>Preview cached result</button>
            <button className="btn btn-secondary" disabled={!accepted || specimenBusy} onClick={rerunSpecimenLive}>
              {specimenBusy ? "Re-running live..." : "Re-run live"}
            </button>
          </div>
          {specimenPreview && (
            <div style={{ marginTop: 10 }}>
              <span className="sim-label" style={{ marginRight: 8 }}>
                {specimenIsCached ? "Cached result (re-run live)" : "Live result (just re-run)"}
              </span>
              <Badge verdict={specimenPreview.verdict} />
              <ul style={{ fontSize: 13, marginTop: 8 }}>
                {specimenPreview.findings.filter((f) => f.severity !== "info").map((f, i) => <li key={i}>{f.message}</li>)}
                {specimenPreview.findings.every((f) => f.severity === "info") && <li>All checks passed.</li>}
              </ul>
            </div>
          )}
        </div>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 16, marginTop: 16 }}>
        {SLOTS.map((slot) => {
          const s = slots[slot.key] ?? { status: "empty" as const };
          return (
            <div key={slot.key} className="card" style={{ opacity: accepted ? 1 : 0.5, pointerEvents: accepted ? "auto" : "none" }}>
              <div style={{ fontWeight: 600, marginBottom: 8 }}>{slot.label}</div>
              {s.status === "empty" && (
                <label className="btn btn-secondary" style={{ width: "100%", cursor: "pointer" }}>
                  Upload photo
                  <input
                    type="file"
                    accept="image/png,image/jpeg"
                    style={{ display: "none" }}
                    onChange={(e) => e.target.files?.[0] && doUpload(slot.key, e.target.files[0])}
                  />
                </label>
              )}
              {(s.status === "uploading" || s.status === "scanning") && (
                <div>
                  <div className="skeleton" style={{ height: 10, marginBottom: 8 }} />
                  <motion.div
                    style={{ height: 2, background: "var(--red)" }}
                    animate={{ width: ["0%", "100%"] }}
                    transition={{ duration: 0.9, repeat: Infinity }}
                  />
                  <div className="muted" style={{ fontSize: 13, marginTop: 6 }}>
                    {s.status === "uploading" ? "Uploading..." : "Scanning document..."}
                  </div>
                </div>
              )}
              {s.status === "done" && s.result && (
                <AnimatePresence>
                  <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <Badge verdict={s.result.verdict} />
                      <button className="btn-ghost" style={{ fontSize: 12, padding: "2px 8px" }} onClick={() => resetSlot(slot.key)}>
                        Replace
                      </button>
                    </div>
                    <ul style={{ fontSize: 13, marginTop: 8 }}>
                      {s.result.findings.filter((f) => f.severity !== "info").map((f, i) => <li key={i}>{f.message}</li>)}
                      {s.result.findings.every((f) => f.severity === "info") && <li>Looks good.</li>}
                    </ul>
                  </motion.div>
                </AnimatePresence>
              )}
              {s.status === "error" && (
                <div className="stack" style={{ gap: 8 }}>
                  <div className="error-box">{s.error}</div>
                  <label className="btn btn-secondary" style={{ width: "100%", cursor: "pointer" }}>
                    Try again
                    <input
                      type="file"
                      accept="image/png,image/jpeg"
                      style={{ display: "none" }}
                      onChange={(e) => e.target.files?.[0] && doUpload(slot.key, e.target.files[0])}
                    />
                  </label>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {allUploaded && !overallVerdict && (
        <button className="btn btn-primary" style={{ marginTop: 20 }} onClick={getVerdict}>Get combined verdict</button>
      )}
      {verdictError && <div className="error-box" style={{ marginTop: 12 }}>{verdictError}</div>}
      {overallVerdict && (
        <div className="card" style={{ marginTop: 20 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span style={{ fontWeight: 600 }}>Overall KYC verdict</span>
            <Badge verdict={overallVerdict} />
          </div>
          {/* The per-document cards above only check each file in isolation (OCR quality, GSTIN
              format, ...) - this combined verdict additionally cross-checks all four documents
              against each other and the registries (matching names, stale address proof,
              signatory vs proprietor, ...), so it can differ from what the individual cards show. */}
          <ul style={{ fontSize: 13, marginTop: 10 }}>
            {overallFindings.filter((f) => f.severity !== "info").map((f, i) => <li key={i}>{f.message}</li>)}
            {overallFindings.length > 0 && overallFindings.every((f) => f.severity === "info") && <li>All checks passed.</li>}
          </ul>
        </div>
      )}

      <div style={{ marginTop: 24 }}>
        <button
          className="btn btn-primary"
          disabled={!overallVerdict || overallVerdict === "REJECT"}
          onClick={() => nav("/checkout")}
        >
          Continue to checkout
        </button>
        {overallVerdict === "REJECT" && (
          <p className="muted" style={{ fontSize: 13, marginTop: 8 }}>
            KYC was rejected - fix the flagged document(s) above (use "Replace") and get a new
            combined verdict before continuing.
          </p>
        )}
      </div>
    </div>
  );
}
