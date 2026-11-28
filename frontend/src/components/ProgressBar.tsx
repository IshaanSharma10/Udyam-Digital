import { motion } from "framer-motion";

const STEPS = ["Advisor", "Quote", "KYC", "Checkout", "Tracker"];

export default function ProgressBar({ step }: { step: number }) {
  return (
    <div style={{ display: "flex", gap: 6, marginBottom: 24 }} aria-label="progress">
      {STEPS.map((label, i) => (
        <div key={label} style={{ flex: 1 }}>
          <div
            style={{
              height: 4,
              borderRadius: 2,
              background: i <= step ? "var(--red)" : "var(--border)",
              overflow: "hidden",
            }}
          >
            <motion.div
              initial={{ scaleX: 0 }}
              animate={{ scaleX: i <= step ? 1 : 0 }}
              style={{ height: "100%", background: "var(--red)", transformOrigin: "left" }}
              transition={{ duration: 0.3 }}
            />
          </div>
          <div
            style={{
              fontSize: 11,
              marginTop: 4,
              color: i <= step ? "var(--near-black)" : "var(--muted)",
              fontWeight: i === step ? 700 : 400,
            }}
          >
            {label}
          </div>
        </div>
      ))}
    </div>
  );
}
