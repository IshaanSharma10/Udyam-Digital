import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import ProgressBar from "../../components/ProgressBar";
import { useJourney } from "../../journey/JourneyContext";
import { createOrder, getEmiOptions } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import { money } from "../../format";
import { gstFormatOk, gstChecksumOk } from "../../gstin";
import type { EmiOptions } from "../../api/types";

const DEMO_OTP = "123456";

export default function Checkout() {
  const nav = useNavigate();
  const { state, setOrderId, setGstin } = useJourney();
  const [gstinInput, setGstinInput] = useState(state.gstin ?? "");
  const [signature, setSignature] = useState("");
  const [upi, setUpi] = useState(true);
  const [otp, setOtp] = useState("");
  const [placing, setPlacing] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [emiOptions, setEmiOptions] = useState<EmiOptions | null>(null);
  const [emiMonths, setEmiMonths] = useState(1);

  const quote = state.quote;
  const cleanedGstin = gstinInput.replace(/\s+/g, "").toUpperCase();
  const gstinEntered = cleanedGstin.length > 0;
  const gstinValid = !gstinEntered || (gstFormatOk(cleanedGstin) && gstChecksumOk(cleanedGstin));
  const canConfirm = signature.trim().length > 2 && otp === DEMO_OTP && !!quote && gstinValid;

  useEffect(() => {
    if (quote && quote.setup_total > 0) {
      getEmiOptions(quote.quote_id).then(setEmiOptions).catch(() => setEmiOptions(null));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const selectedOption = emiOptions?.[String(emiMonths)];
  const firstMonthTotal = selectedOption ? selectedOption.first_month_total : quote?.first_month_total ?? 0;

  const confirm = async () => {
    if (!quote || !state.consentId || !state.kycVerdict) return;
    setPlacing(true);
    setError(null);
    try {
      await new Promise((r) => setTimeout(r, 500));
      const order = await createOrder(quote.quote_id, state.consentId, state.kycVerdict, emiMonths, cleanedGstin || undefined);
      if (gstinEntered) setGstin(cleanedGstin);
      setOrderId(order.order_id);
      setConfirmed(true);
      await new Promise((r) => setTimeout(r, 700));
      nav("/tracker");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not place the order.");
    } finally {
      setPlacing(false);
    }
  };

  if (!quote) {
    return (
      <div className="page">
        <p>No quote found. <button className="btn-ghost" onClick={() => nav("/quote")}>Go back</button></p>
      </div>
    );
  }

  return (
    <div className="page">
      <ProgressBar step={3} />
      <h1 style={{ fontSize: 22, marginBottom: 4 }}>Checkout</h1>
      <p className="muted" style={{ marginTop: 0 }}>First month total {money(firstMonthTotal)}, then {money(quote.monthly_incl_gst)}/mo.</p>

      {/* EMI (splitting the setup fee) is only offered above a minimum setup fee - see
          MIN_SETUP_FOR_EMI in app/services/emi.py. Below that, emiOptions only ever has a "1"
          (pay upfront) key, so there's no real choice to show - the whole card is skipped rather
          than showing a set of "3 months"/"6 months" chips that do nothing. */}
      {quote.setup_total > 0 && emiOptions && (Object.keys(emiOptions).length > 1) && (
        <div className="card">
          <div style={{ fontWeight: 600, marginBottom: 4 }}>Setup fee: pay upfront or split it</div>
          <p className="muted" style={{ fontSize: 13, marginTop: 0, marginBottom: 12 }}>
            {money(quote.setup_total)} one-time setup fee (incl. GST: {money(emiOptions["1"].installments_incl_gst[0])}).
            Split it into installments at 0% - no interest added.
          </p>
          <div className="row">
            {[1, 3, 6].filter((m) => emiOptions[String(m)]).map((m) => (
              <button
                key={m}
                className={`chip ${emiMonths === m ? "selected" : ""}`}
                onClick={() => setEmiMonths(m)}
              >
                {m === 1 ? "Pay upfront" : `${m} months`}
              </button>
            ))}
          </div>
          {emiMonths > 1 && emiOptions[String(emiMonths)] && (
            <p className="muted" style={{ fontSize: 13, marginTop: 10, marginBottom: 0 }}>
              {emiOptions[String(emiMonths)].installments_incl_gst.length} installments of{" "}
              {money(emiOptions[String(emiMonths)].installments_incl_gst[0])} each, on top of your regular monthly bill.
            </p>
          )}
        </div>
      )}

      <div className="card stack">
        <div>
          <div className="row">
            <span style={{ fontWeight: 600 }}>E-signature</span>
            <span className="sim-label">Simulated</span>
          </div>
          <input
            className="field"
            style={{ marginTop: 8 }}
            placeholder="Type your full name to sign"
            value={signature}
            onChange={(e) => setSignature(e.target.value)}
          />
        </div>

        <div>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span className="row">
              <span style={{ fontWeight: 600 }}>UPI autopay</span>
              <span className="sim-label">Simulated</span>
            </span>
            <label style={{ cursor: "pointer" }}>
              <input type="checkbox" checked={upi} onChange={(e) => setUpi(e.target.checked)} /> Enable
            </label>
          </div>
        </div>

        <div>
          <div className="row">
            <span style={{ fontWeight: 600 }}>OTP verification</span>
            <span className="sim-label">Simulated</span>
          </div>
          <p className="muted" style={{ fontSize: 13, margin: "4px 0" }}>Demo OTP: {DEMO_OTP}</p>
          <input
            className="field"
            style={{ marginTop: 4, maxWidth: 160 }}
            placeholder="Enter OTP"
            value={otp}
            onChange={(e) => setOtp(e.target.value)}
            maxLength={6}
          />
        </div>

        <div>
          <div className="row">
            <span style={{ fontWeight: 600 }}>GST number (optional)</span>
          </div>
          <p className="muted" style={{ fontSize: 13, margin: "4px 0" }}>
            Add it to find this order again anytime in your business dashboard.
          </p>
          <input
            className="field"
            style={{ marginTop: 4, maxWidth: 260, letterSpacing: "0.04em" }}
            placeholder="15-digit GSTIN"
            value={gstinInput}
            maxLength={15}
            onChange={(e) => setGstinInput(e.target.value.toUpperCase())}
          />
          {gstinEntered && !gstinValid && (
            <div className="muted" style={{ fontSize: 12, marginTop: 4, color: "var(--review)" }}>
              That doesn't look like a valid GSTIN.
            </div>
          )}
        </div>
      </div>

      {error && <div className="error-box" style={{ marginTop: 16 }}>{error}</div>}

      <motion.button
        className="btn btn-primary"
        style={{ marginTop: 24, minWidth: 220 }}
        disabled={!canConfirm || placing}
        whileTap={{ scale: 0.95 }}
        onClick={confirm}
      >
        {confirmed ? (
          <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            &#10003; Confirmed
          </motion.span>
        ) : placing ? (
          "Placing order..."
        ) : (
          "Confirm & pay"
        )}
      </motion.button>
    </div>
  );
}
