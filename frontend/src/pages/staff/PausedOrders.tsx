import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { staffPausedOrders } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import { money } from "../../format";
import type { PausedOrderRow } from "../../api/types";

export default function PausedOrders() {
  const [orders, setOrders] = useState<PausedOrderRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    staffPausedOrders()
      .then((r) => setOrders(r.orders))
      .catch((e) => setError(e instanceof ApiError ? e.message : "Could not load paused orders."));
  }, []);

  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end" }}>
        <div>
          <h1 style={{ fontSize: 22, marginBottom: 2 }}>Paused connections</h1>
          <p className="muted" style={{ margin: 0 }}>
            Customers who chose to pause instead of cancel &mdash; due back, or due a follow-up call.
          </p>
        </div>
        {orders && <div className="muted" style={{ fontSize: 13 }}>{orders.length} paused</div>}
      </div>

      {error && <div className="error-box" style={{ marginTop: 16 }}>{error}</div>}

      {!orders && !error && (
        <div className="stack" style={{ marginTop: 16 }}>
          {[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 56 }} />)}
        </div>
      )}

      {orders && (
        <div className="card" style={{ marginTop: 16, padding: 0, overflow: "hidden" }}>
          {orders.length === 0 ? (
            <div className="muted" style={{ padding: "24px 16px", fontSize: 14 }}>No connections are currently paused.</div>
          ) : (
            <table className="leads-table">
              <colgroup>
                <col style={{ width: "22%" }} />
                <col style={{ width: "26%" }} />
                <col style={{ width: "18%" }} />
                <col style={{ width: "18%" }} />
                <col style={{ width: "16%" }} />
              </colgroup>
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Plan</th>
                  <th>Monthly (normal)</th>
                  <th>Reason</th>
                  <th>Due back</th>
                </tr>
              </thead>
              <tbody>
                {orders.map((o, i) => (
                  <motion.tr
                    key={o.order_id}
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: Math.min(i * 0.02, 0.4) }}
                  >
                    <td data-label="Order" style={{ fontSize: 13, fontWeight: 600 }}>{o.order_id}</td>
                    <td data-label="Plan" style={{ fontSize: 13 }}>{o.template}</td>
                    <td data-label="Monthly (normal)" className="money" style={{ fontSize: 13 }}>{money(o.monthly_incl_gst)}</td>
                    <td data-label="Reason" style={{ fontSize: 13 }}>{o.pause_reason ?? "—"}</td>
                    <td data-label="Due back">
                      <span className="badge badge-review">{o.paused_until}</span>
                    </td>
                  </motion.tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
}
