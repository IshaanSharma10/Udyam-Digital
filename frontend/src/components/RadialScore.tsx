import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import type { ReadinessCategoryScore } from "../api/types";

const CATEGORY_LABELS: Array<{ key: keyof Omit<ReadinessCategoryScore, "total">; label: string }> = [
  { key: "connectivity", label: "Connectivity" },
  { key: "communication", label: "Communication" },
  { key: "security", label: "Security" },
  { key: "operations", label: "Operations" },
  { key: "compliance", label: "Compliance" },
];

export default function RadialScore({ title, score, color }: { title: string; score: ReadinessCategoryScore; color: string }) {
  const [animated, setAnimated] = useState(0);
  const radius = 54;
  const circumference = 2 * Math.PI * radius;

  useEffect(() => {
    const prefersReduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (prefersReduced) {
      setAnimated(score.total);
      return;
    }
    setAnimated(0);
    const id = requestAnimationFrame(() => setAnimated(score.total));
    return () => cancelAnimationFrame(id);
  }, [score.total]);

  const offset = circumference * (1 - animated / 100);

  return (
    <div style={{ textAlign: "center" }}>
      <div className="muted" style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>{title}</div>
      <svg width={140} height={140} viewBox="0 0 140 140">
        <circle cx={70} cy={70} r={radius} fill="none" stroke="var(--border)" strokeWidth={12} />
        <motion.circle
          cx={70} cy={70} r={radius} fill="none" stroke={color} strokeWidth={12} strokeLinecap="round"
          strokeDasharray={circumference}
          initial={{ strokeDashoffset: circumference }}
          animate={{ strokeDashoffset: offset }}
          transition={{ duration: 1, ease: "easeOut" }}
          transform="rotate(-90 70 70)"
        />
        <text x={70} y={64} textAnchor="middle" fontSize={28} fontWeight={700} fill="var(--near-black)">
          {Math.round(animated)}
        </text>
        <text x={70} y={84} textAnchor="middle" fontSize={11} fill="var(--muted)">/ 100</text>
      </svg>
      <div className="stack" style={{ gap: 6, marginTop: 8, textAlign: "left" }}>
        {CATEGORY_LABELS.map(({ key, label }) => (
          <div key={key}>
            <div className="row" style={{ justifyContent: "space-between", fontSize: 11 }}>
              <span className="muted">{label}</span>
              <span className="tabular">{score[key]}/20</span>
            </div>
            <div style={{ height: 5, background: "var(--off-white)", borderRadius: 3, overflow: "hidden" }}>
              <motion.div
                style={{ height: "100%", background: color, borderRadius: 3 }}
                initial={{ width: 0 }}
                animate={{ width: `${(score[key] / 20) * 100}%` }}
                transition={{ duration: 0.8, delay: 0.2 }}
              />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
