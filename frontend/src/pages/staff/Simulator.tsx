import { useEffect, useRef, useState } from "react";
import CountUp from "../../components/CountUp";
import { staffSimulate } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import { money } from "../../format";
import type { SimulateResult } from "../../api/types";

const SLIDERS: Array<{ key: string; label: string; default: number }> = [
  { key: "contact", label: "Contact recovery", default: 0.05 },
  { key: "visits", label: "Visit recovery", default: 0.15 },
  { key: "quote", label: "Quote recovery", default: 0.20 },
  { key: "price", label: "Price objection recovery", default: 0.03 },
  { key: "paperwork", label: "Paperwork recovery", default: 0.35 },
  { key: "install_and_payment", label: "Install & payment recovery", default: 0.25 },
  { key: "cost_per_lead_cut", label: "Cost-per-lead reduction", default: 0.25 },
];

export default function Simulator() {
  const [rates, setRates] = useState<Record<string, number>>(
    () => Object.fromEntries(SLIDERS.map((s) => [s.key, s.default])),
  );
  const [result, setResult] = useState<SimulateResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const debounceRef = useRef<number | undefined>(undefined);

  const run = (next: Record<string, number>) => {
    staffSimulate(next)
      .then(setResult)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Could not run the simulator."));
  };

  useEffect(() => {
    run(rates);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const update = (key: string, value: number) => {
    const next = { ...rates, [key]: value };
    setRates(next);
    window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => run(next), 300);
  };

  return (
    <div>
      <h1 style={{ fontSize: 22 }}>Recovery simulator</h1>
      <p className="muted" style={{ marginTop: 0 }}>Adjust how much of each drop-off stage could be recovered.</p>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24 }}>
        <div className="card stack">
          {SLIDERS.map((s) => (
            <div key={s.key}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <span style={{ fontSize: 14 }}>{s.label}</span>
                <span className="muted tabular">{Math.round(rates[s.key] * 100)}%</span>
              </div>
              <input
                type="range"
                min={0}
                max={1}
                step={0.01}
                value={rates[s.key]}
                onChange={(e) => update(s.key, Number(e.target.value))}
                style={{ width: "100%" }}
              />
            </div>
          ))}
        </div>

        <div className="card" style={{ alignSelf: "flex-start" }}>
          {error && <div className="error-box">{error}</div>}
          {!error && result && (
            <div className="stack">
              <div>
                <div className="muted" style={{ fontSize: 13 }}>Activations per 5,000 leads</div>
                <div style={{ fontSize: 32, fontWeight: 700 }}>
                  <CountUp value={result.activations} /> <span style={{ fontSize: 18, fontWeight: 400 }}>({result.rate_pct}%)</span>
                </div>
              </div>
              <div>
                <div className="muted" style={{ fontSize: 13 }}>Cost per customer</div>
                <div style={{ fontSize: 20, fontWeight: 600 }}><CountUp value={result.cost_per_customer_inr} format={money} /></div>
              </div>
              <div>
                <div className="muted" style={{ fontSize: 13 }}>Added monthly revenue</div>
                <div style={{ fontSize: 20, fontWeight: 600 }}><CountUp value={result.added_monthly_revenue_inr} format={money} /></div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
