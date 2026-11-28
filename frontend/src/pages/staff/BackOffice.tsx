import { useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import { staffLeads } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import type { StalledLead } from "../../api/types";

const OWNERS = ["field", "inside sales", "partner"] as const;

const OWNER_STYLE: Record<string, { bg: string; fg: string }> = {
  field: { bg: "#e4ecfd", fg: "#2250c0" },
  "inside sales": { bg: "#fff3d6", fg: "#8a5a00" },
  partner: { bg: "#e3f6e8", fg: "#1b6b2a" },
};

function initials(name: string) {
  return name.split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
}

export default function BackOffice() {
  const [leads, setLeads] = useState<StalledLead[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ownerFilter, setOwnerFilter] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [visible, setVisible] = useState(15);

  useEffect(() => {
    staffLeads()
      .then((r) => setLeads(r.leads))
      .catch((e) => setError(e instanceof ApiError ? e.message : "Could not load leads."));
  }, []);

  const counts = useMemo(() => {
    const c: Record<string, number> = { field: 0, "inside sales": 0, partner: 0 };
    leads?.forEach((l) => { c[l.owner] = (c[l.owner] ?? 0) + 1; });
    return c;
  }, [leads]);

  const filtered = useMemo(() => {
    if (!leads) return [];
    const q = query.trim().toLowerCase();
    return leads.filter((l) => {
      if (ownerFilter && l.owner !== ownerFilter) return false;
      if (q && !`${l.business_name} ${l.city} ${l.reason}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [leads, ownerFilter, query]);

  useEffect(() => setVisible(15), [ownerFilter, query]);
  const visibleRows = filtered.slice(0, visible);

  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end" }}>
        <div>
          <h1 style={{ fontSize: 22, marginBottom: 2 }}>Stalled leads</h1>
          <p className="muted" style={{ margin: 0 }}>Dropped leads with a fixable reason, and who should act next.</p>
        </div>
        {leads && <div className="muted" style={{ fontSize: 13 }}>Showing {visibleRows.length} of {filtered.length} leads</div>}
      </div>

      {error && <div className="error-box" style={{ marginTop: 16 }}>{error}</div>}

      {!leads && !error && (
        <div className="stack" style={{ marginTop: 16 }}>
          <div className="skeleton" style={{ height: 72 }} />
          {[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 56 }} />)}
        </div>
      )}

      {leads && (
        <>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 12, margin: "16px 0" }}>
            <button
              className="card"
              style={{ textAlign: "left", cursor: "pointer", border: !ownerFilter ? "2px solid var(--near-black)" : undefined }}
              onClick={() => setOwnerFilter(null)}
            >
              <div className="muted" style={{ fontSize: 12 }}>All owners</div>
              <div style={{ fontSize: 24, fontWeight: 700 }}>{leads.length}</div>
            </button>
            {OWNERS.map((owner) => (
              <button
                key={owner}
                className="card"
                style={{ textAlign: "left", cursor: "pointer", border: ownerFilter === owner ? `2px solid ${OWNER_STYLE[owner].fg}` : undefined }}
                onClick={() => setOwnerFilter(owner === ownerFilter ? null : owner)}
              >
                <div className="muted" style={{ fontSize: 12, textTransform: "capitalize" }}>{owner}</div>
                <div style={{ fontSize: 24, fontWeight: 700, color: OWNER_STYLE[owner].fg }}>{counts[owner] ?? 0}</div>
              </button>
            ))}
          </div>

          <input
            className="field"
            style={{ maxWidth: 320, marginBottom: 12 }}
            placeholder="Search by business, city or reason..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />

          <div className="card" style={{ padding: 0, overflow: "hidden" }}>
            {filtered.length === 0 ? (
              <div className="muted" style={{ padding: "24px 16px", fontSize: 14 }}>No leads match this filter.</div>
            ) : (
              <table className="leads-table">
                <colgroup>
                  <col style={{ width: "32%" }} />
                  <col style={{ width: "20%" }} />
                  <col style={{ width: "28%" }} />
                  <col style={{ width: "20%" }} />
                </colgroup>
                <thead>
                  <tr>
                    <th>Business</th>
                    <th>Reason</th>
                    <th>Next action</th>
                    <th>Owner</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleRows.map((lead, i) => (
                    <motion.tr
                      key={lead.lead_id}
                      initial={{ opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: Math.min(i * 0.02, 0.4) }}
                    >
                      <td>
                        <div className="row" style={{ gap: 10, flexWrap: "nowrap" }}>
                          <div
                            style={{
                              width: 32, height: 32, borderRadius: "50%", background: "var(--off-white)", color: "var(--muted)",
                              display: "flex", alignItems: "center", justifyContent: "center", fontSize: 12, fontWeight: 700, flexShrink: 0,
                            }}
                          >
                            {initials(lead.business_name)}
                          </div>
                          <div style={{ minWidth: 0 }}>
                            <div style={{ fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{lead.business_name}</div>
                            <div className="muted" style={{ fontSize: 12 }}>{lead.city} &middot; {lead.segment}</div>
                          </div>
                        </div>
                      </td>
                      <td data-label="Reason" style={{ fontSize: 13 }}>{lead.reason}</td>
                      <td data-label="Next action" style={{ fontSize: 13 }}>{lead.next_action}</td>
                      <td data-label="Owner">
                        <span
                          className="badge"
                          style={{ background: OWNER_STYLE[lead.owner]?.bg, color: OWNER_STYLE[lead.owner]?.fg, textTransform: "capitalize" }}
                        >
                          {lead.owner}
                        </span>
                      </td>
                    </motion.tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
          {visible < filtered.length && (
            <button className="btn btn-secondary" style={{ marginTop: 12 }} onClick={() => setVisible((v) => v + 15)}>
              Show 15 more ({filtered.length - visible} remaining)
            </button>
          )}
        </>
      )}
    </div>
  );
}
