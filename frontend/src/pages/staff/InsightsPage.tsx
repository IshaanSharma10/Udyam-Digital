import { useEffect, useState } from "react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import { motion } from "framer-motion";
import { staffInsights } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import { money } from "../../format";
import type { Insights } from "../../api/types";

export default function InsightsPage() {
  const [data, setData] = useState<Insights | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    staffInsights()
      .then(setData)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Could not load insights."));
  }, []);

  if (error) return <div className="error-box">{error}</div>;
  if (!data) return <div className="stack">{[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 140 }} />)}</div>;

  const funnelData = Object.entries(data.funnel).map(([stage, count]) => ({ stage, count }));
  const sourceData = Object.entries(data.cost_per_lead_by_source).map(([source, cost]) => ({ source, cost }));

  return (
    <div className="stack">
      <h1 style={{ fontSize: 22, marginBottom: 0 }}>Insights</h1>

      <div className="card">
        <div style={{ fontWeight: 600, marginBottom: 8 }}>Funnel</div>
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={funnelData} margin={{ left: 0, right: 16 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border)" />
            <XAxis dataKey="stage" tick={{ fontSize: 12 }} />
            <YAxis tick={{ fontSize: 12 }} />
            <Tooltip />
            <Bar dataKey="count" fill="var(--red)" radius={[6, 6, 0, 0]} isAnimationActive />
          </BarChart>
        </ResponsiveContainer>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 16 }}>
        <motion.div className="card" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
          <div className="muted" style={{ fontSize: 13 }}>Activation with vs without GSTIN</div>
          <div style={{ fontSize: 22, fontWeight: 700 }}>{data.gstin_effect.with_gstin_pct}% vs {data.gstin_effect.without_gstin_pct}%</div>
        </motion.div>
        <motion.div className="card" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
          <div className="muted" style={{ fontSize: 13 }}>Ineligible asks</div>
          <div style={{ fontSize: 22, fontWeight: 700 }}>{data.ineligible_asks.pct}%</div>
          <div className="muted" style={{ fontSize: 12 }}>
            {data.ineligible_asks.activation_if_ineligible_pct}% vs {data.ineligible_asks.activation_if_eligible_pct}% activation
          </div>
        </motion.div>
        <motion.div className="card" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
          <div className="muted" style={{ fontSize: 13 }}>Blended cost per lead</div>
          <div style={{ fontSize: 22, fontWeight: 700 }}>{money(data.blended_cost_per_lead)}</div>
        </motion.div>
        <motion.div className="card" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
          <div className="muted" style={{ fontSize: 13 }}>Churn: &le;2 vs &ge;4 follow-up calls</div>
          <div style={{ fontSize: 22, fontWeight: 700 }}>{data.churn_by_followups.le_2_calls_pct}% vs {data.churn_by_followups.ge_4_calls_pct}%</div>
        </motion.div>
      </div>

      <div className="card">
        <div style={{ fontWeight: 600, marginBottom: 8 }}>Segments</div>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
          <thead>
            <tr style={{ textAlign: "left", color: "var(--muted)" }}>
              <th>Segment</th><th>Leads</th><th>Activated</th><th>Activation %</th><th>Cost per lead</th><th>Avg bundle</th>
            </tr>
          </thead>
          <tbody>
            {data.segments.map((s) => (
              <tr key={s.segment} style={{ borderTop: "1px solid var(--border)" }}>
                <td style={{ padding: "6px 0" }}>{s.segment}</td>
                <td>{s.leads.toLocaleString()}</td>
                <td>{s.act}</td>
                <td>{s["activation_%"]}%</td>
                <td>{money(s.cost_per_lead)}</td>
                <td>{money(s.avg_bundle_inr)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <div style={{ fontWeight: 600, marginBottom: 8 }}>Cost per lead by source</div>
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={sourceData} layout="vertical" margin={{ left: 24 }}>
            <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="var(--border)" />
            <XAxis type="number" tick={{ fontSize: 12 }} />
            <YAxis dataKey="source" type="category" width={140} tick={{ fontSize: 12 }} />
            <Tooltip />
            <Bar dataKey="cost" fill="var(--near-black)" radius={[0, 6, 6, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>

      <p className="muted" style={{ fontSize: 12 }}>Cost per customer is shown in the deck.</p>
    </div>
  );
}
