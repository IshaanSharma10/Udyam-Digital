import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import ProgressBar from "../../components/ProgressBar";
import { useJourney } from "../../journey/JourneyContext";
import { createOrder } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import { money } from "../../format";

const DEMO_OTP = "123456";

export default function Checkout() {
  const nav = useNavigate();
  const { state, setOrderId } = useJourney();
  const [signature, setSignature] = useState("");
  const [upi, setUpi] = useState(true);
  const [otp, setOtp] = useState("");
  const [placing, setPlacing] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const quote = state.quote;
  const canConfirm = signature.trim().length > 2 && otp === DEMO_OTP && !!quote;

  const confirm = async () => {
    if (!quote || !state.consentId || !state.kycVerdict) return;
    setPlacing(true);
    setError(null);
    try {
      await new Promise((r) => setTimeout(r, 500));
      const order = await createOrder(quote.quote_id, state.consentId, state.kycVerdict);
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
      <p className="muted" style={{ marginTop: 0 }}>First month total {money(quote.first_month_total)}, then {money(quote.monthly_incl_gst)}/mo.</p>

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
