import { useEffect, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  RadarChart, PolarGrid, PolarAngleAxis, PolarRadiusAxis, Radar, ResponsiveContainer, Legend,
} from "recharts";
import CountUp from "./CountUp";
import type { ReadinessCategoryScore } from "../api/types";

const CATEGORIES: Array<{ key: keyof Omit<ReadinessCategoryScore, "total">; label: string }> = [
  { key: "connectivity", label: "Connectivity" },
  { key: "communication", label: "Communication" },
  { key: "security", label: "Security" },
  { key: "operations", label: "Operations" },
  { key: "compliance", label: "Compliance" },
];

const SPARKLES = Array.from({ length: 10 }, (_, i) => ({
  angle: (i / 10) * 2 * Math.PI,
  delay: i * 0.03,
}));

export default function DigitalTwin({
  readiness,
  peerCount,
}: {
  readiness: { current: ReadinessCategoryScore; bundle: ReadinessCategoryScore; current_internet: string; current_provider: string };
  peerCount: number;
}) {
  const [revealed, setRevealed] = useState(false);
  const [celebrate, setCelebrate] = useState(false);
  const pointGain = readiness.bundle.total - readiness.current.total;
  const categoriesImproved = CATEGORIES.filter((c) => readiness.bundle[c.key] > readiness.current[c.key]).length;

  useEffect(() => {
    const t1 = window.setTimeout(() => setRevealed(true), 600);
    const t2 = window.setTimeout(() => setCelebrate(true), 1500);
    const t3 = window.setTimeout(() => setCelebrate(false), 2500);
    return () => { window.clearTimeout(t1); window.clearTimeout(t2); window.clearTimeout(t3); };
  }, []);

  const data = CATEGORIES.map((c) => ({
    category: c.label,
    "You today": readiness.current[c.key],
    "With this bundle": readiness.bundle[c.key],
  }));

  return (
    <div>
      <div style={{ fontWeight: 700, fontSize: 17, marginBottom: 4 }}>Your digital twin</div>
      <p className="muted" style={{ fontSize: 13, marginTop: 0, marginBottom: 12 }}>
        How your business runs today, versus with this bundle &mdash; based on what businesses like
        yours typically use ({readiness.current_internet} via {readiness.current_provider}).
      </p>

      <div style={{ position: "relative" }}>
        <ResponsiveContainer width="100%" height={300}>
          <RadarChart data={data} outerRadius="72%">
            <PolarGrid stroke="var(--border)" />
            <PolarAngleAxis dataKey="category" tick={{ fontSize: 12, fill: "var(--muted)" }} />
            <PolarRadiusAxis angle={90} domain={[0, 20]} tick={{ fontSize: 10, fill: "var(--muted)" }} tickCount={3} />
            <Radar
              name="You today"
              dataKey="You today"
              stroke="var(--muted)"
              fill="var(--muted)"
              fillOpacity={0.15}
              isAnimationActive
              animationDuration={900}
            />
            <Radar
              name="With this bundle"
              dataKey="With this bundle"
              stroke="var(--red)"
              fill="var(--red)"
              fillOpacity={0.28}
              isAnimationActive
              animationDuration={900}
              animationBegin={300}
            />
            <Legend wrapperStyle={{ fontSize: 12 }} />
          </RadarChart>
        </ResponsiveContainer>

        <AnimatePresence>
          {celebrate && (
            <div style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
              {SPARKLES.map((s, i) => (
                <motion.span
                  key={i}
                  initial={{ opacity: 0, scale: 0, x: 0, y: 0 }}
                  animate={{
                    opacity: [0, 1, 0],
                    scale: [0, 1, 0.6],
                    x: Math.cos(s.angle) * 120,
                    y: Math.sin(s.angle) * 120,
                  }}
                  transition={{ duration: 0.9, delay: s.delay, ease: "easeOut" }}
                  style={{
                    position: "absolute", left: "50%", top: "50%", fontSize: 16,
                    translateX: "-50%", translateY: "-50%", color: "var(--red)",
                  }}
                >
                  &#10022;
                </motion.span>
              ))}
            </div>
          )}
        </AnimatePresence>
      </div>

      <AnimatePresence>
        {revealed && (
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4 }}
            style={{
              display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 12,
              marginTop: 8,
            }}
          >
            <div className="card" style={{ padding: 14, textAlign: "center" }}>
              <div className="muted" style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: "0.04em" }}>Readiness score</div>
              <div style={{ fontSize: 26, fontWeight: 700, marginTop: 4 }}>
                <CountUp value={readiness.bundle.total} /> <span className="muted" style={{ fontSize: 14, fontWeight: 400 }}>/ 100</span>
              </div>
              <div className="badge badge-pass" style={{ marginTop: 6, fontSize: 11 }}>+{pointGain} points</div>
            </div>
            <div className="card" style={{ padding: 14, textAlign: "center" }}>
              <div className="muted" style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: "0.04em" }}>Areas improved</div>
              <div style={{ fontSize: 26, fontWeight: 700, marginTop: 4 }}>
                <CountUp value={categoriesImproved} /> <span className="muted" style={{ fontSize: 14, fontWeight: 400 }}>/ {CATEGORIES.length}</span>
              </div>
              <div className="muted" style={{ marginTop: 6, fontSize: 11 }}>of 5 tracked areas</div>
            </div>
            <div className="card" style={{ padding: 14, textAlign: "center" }}>
              <div className="muted" style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: "0.04em" }}>Segment context</div>
              <div style={{ fontSize: 26, fontWeight: 700, marginTop: 4 }}>
                <CountUp value={peerCount} />
              </div>
              <div className="muted" style={{ marginTop: 6, fontSize: 11 }}>similar businesses already activated</div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
