import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import CountUp from "./CountUp";
import { money } from "../format";
import type { Quote } from "../api/types";

interface Props {
  // label -> quote, in display order; a null quote renders the card in a loading state.
  entries: Array<{ label: string; quote: Quote | null }>;
}

const CYCLE_MS = 4000;

export default function HeroQuotePreview({ entries }: Props) {
  const [i, setI] = useState(0);
  const ready = entries.filter((e) => e.quote);

  useEffect(() => {
    if (ready.length < 2) return;
    const id = setInterval(() => setI((n) => (n + 1) % ready.length), CYCLE_MS);
    return () => clearInterval(id);
  }, [ready.length]);

  const current = ready[i % Math.max(ready.length, 1)];

  return (
    <div className="hero-quote-card">
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 14 }}>
        <div className="row" style={{ gap: 8 }}>
          <span className="pulse-dot" />
          <span style={{ fontSize: 12, fontWeight: 700, letterSpacing: "0.04em", textTransform: "uppercase", color: "var(--muted)" }}>
            Live pricing engine
          </span>
        </div>
      </div>

      {!current ? (
        <div className="stack">
          <div className="skeleton" style={{ height: 22, width: "60%" }} />
          <div className="skeleton" style={{ height: 40 }} />
          <div className="skeleton" style={{ height: 16, width: "80%" }} />
        </div>
      ) : (
        <AnimatePresence mode="wait">
          <motion.div
            key={current.label}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -10 }}
            transition={{ duration: 0.4 }}
          >
            <div className="muted" style={{ fontSize: 13, marginBottom: 2 }}>{current.label}</div>
            <div style={{ fontWeight: 700, fontSize: 17, marginBottom: 12 }}>{current.quote!.template}</div>

            <ul style={{ fontSize: 13, margin: "0 0 16px", paddingLeft: 18, color: "var(--near-black)" }}>
              {current.quote!.items.slice(0, 3).map((it) => (
                <li key={it.id} style={{ marginBottom: 4 }}>{it.name}</li>
              ))}
            </ul>

            <div style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
              <div className="money" style={{ fontSize: 30, fontWeight: 700 }}>
                <CountUp value={current.quote!.monthly_incl_gst} format={money} />
                <span style={{ fontSize: 13, fontWeight: 400, color: "var(--muted)" }}> /mo incl. GST</span>
              </div>
              <div className="muted" style={{ fontSize: 12, marginTop: 2 }}>
                Setup {money(current.quote!.setup_total)} &middot; {current.quote!.contract_months} mo contract
              </div>
            </div>

            {ready.length > 1 && (
              <div className="row" style={{ gap: 4, marginTop: 16, justifyContent: "center" }}>
                {ready.map((_, idx) => (
                  <span
                    key={idx}
                    style={{
                      width: 6, height: 6, borderRadius: "50%",
                      background: idx === i % ready.length ? "var(--red)" : "var(--border)",
                      transition: "background 200ms ease",
                    }}
                  />
                ))}
              </div>
            )}
          </motion.div>
        </AnimatePresence>
      )}
    </div>
  );
}
