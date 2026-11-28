import { useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { gstFormatOk, gstChecksumOk } from "../../gstin";

// Same simulated-OTP convention already used at checkout - no real SMS gateway in this prototype,
// just a fixed demo code. The GSTIN itself is the organization's identity (see
// backend/app/services/orders.py's orders_for_gstin) - typing it back in here is "logging in".
const DEMO_OTP = "123456";

export default function BusinessLogin() {
  const nav = useNavigate();
  const [gstin, setGstin] = useState("");
  const [otp, setOtp] = useState("");
  const [touched, setTouched] = useState(false);

  const cleaned = gstin.replace(/\s+/g, "").toUpperCase();
  const formatOk = cleaned.length === 15 && gstFormatOk(cleaned) && gstChecksumOk(cleaned);
  const canContinue = formatOk && otp === DEMO_OTP;

  const submit = () => {
    setTouched(true);
    if (!canContinue) return;
    nav(`/business/${cleaned}`);
  };

  return (
    <div className="page">
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 16 }}>
        <Link to="/" className="muted" style={{ fontSize: 14 }}>&larr; Home</Link>
        <span className="sim-label">Simulated OTP</span>
      </div>

      <div className="card card-lg" style={{ maxWidth: 480, margin: "40px auto" }}>
        <h1 style={{ fontSize: 22, marginBottom: 6, textAlign: "center" }}>Your business dashboard</h1>
        <p className="muted" style={{ textAlign: "center", marginTop: 0, marginBottom: 24 }}>
          Enter the GST number you used when placing an order, to see every order, its progress,
          and manage setup-fee installments or add a new site.
        </p>

        <div className="stack" style={{ gap: 12 }}>
          <input
            className="field"
            style={{ fontSize: 16, padding: "14px 16px", letterSpacing: "0.04em" }}
            placeholder="15-digit GSTIN"
            value={gstin}
            maxLength={15}
            onChange={(e) => setGstin(e.target.value.toUpperCase())}
          />
          <div>
            <input
              className="field"
              style={{ maxWidth: 160 }}
              placeholder="Enter OTP"
              value={otp}
              maxLength={6}
              onChange={(e) => setOtp(e.target.value)}
            />
            <p className="muted" style={{ fontSize: 12, margin: "6px 0 0" }}>Demo OTP: {DEMO_OTP}</p>
          </div>
        </div>

        {touched && !canContinue && (
          <div className="error-box" style={{ marginTop: 16 }}>
            {!formatOk ? "Enter a valid 15-digit GSTIN." : "That OTP doesn't match."}
          </div>
        )}

        <button className="btn btn-primary" style={{ width: "100%", marginTop: 20 }} onClick={submit}>
          View my dashboard
        </button>
      </div>
    </div>
  );
}
