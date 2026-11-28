import { useEffect, useState } from "react";
import { useParams, useNavigate, Link } from "react-router-dom";
import { motion } from "framer-motion";
import { getOrdersByGstin, payInstallment } from "../../api/endpoints";
import { useJourney } from "../../journey/JourneyContext";
import { ApiError } from "../../api/client";
import { money } from "../../format";
import type { Order } from "../../api/types";

const STAGES = ["Placed", "KYC verified", "Site survey", "Installation", "Activation"];

function StatusBadge({ order }: { order: Order }) {
  if (order.status === "Cancelled") return <span className="badge badge-reject">Cancelled</span>;
  if (order.status === "Paused") return <span className="badge badge-review">Paused</span>;
  if (order.stage === "Activation") return <span className="badge badge-pass">Live</span>;
  return <span className="sim-label">In progress</span>;
}

function OrderCard({ order, onPaid }: { order: Order; onPaid: (updated: Order) => void }) {
  const nav = useNavigate();
  const { setOrderId } = useJourney();
  const [paying, setPaying] = useState(false);
  const stageIdx = STAGES.indexOf(order.stage);

  const openTracker = () => {
    setOrderId(order.order_id);
    nav("/tracker");
  };

  const payNext = async () => {
    setPaying(true);
    try {
      onPaid(await payInstallment(order.order_id));
    } catch {
      /* surfaced implicitly - the button just stays clickable to retry */
    } finally {
      setPaying(false);
    }
  };

  const emiRemaining = order.setup_emi_plan ? order.setup_emi_plan.length - order.setup_emi_paid_count : 0;

  return (
    <motion.div className="card" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: 16 }}>{order.quote.template}</div>
          <div className="muted" style={{ fontSize: 12 }}>Order {order.order_id} &middot; placed {order.created_at}</div>
        </div>
        <StatusBadge order={order} />
      </div>

      <div className="row" style={{ gap: 2, marginTop: 14, marginBottom: 6 }}>
        {STAGES.map((s, i) => (
          <div
            key={s}
            title={s}
            style={{
              flex: 1, height: 6, borderRadius: 3,
              background: i <= stageIdx ? "var(--red)" : "var(--border)",
            }}
          />
        ))}
      </div>
      <div className="muted" style={{ fontSize: 12, marginBottom: 14 }}>
        {order.stage === "Activation" ? "Activated" : `Stage: ${order.stage}`}
      </div>

      <div className="row" style={{ justifyContent: "space-between", fontSize: 13 }}>
        <span className="muted">Monthly incl. GST</span>
        <span className="money" style={{ fontWeight: 600 }}>{money(order.quote.monthly_incl_gst)}</span>
      </div>

      {order.setup_emi_months > 1 && order.setup_emi_plan && (
        <div style={{ marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
          <div className="row" style={{ justifyContent: "space-between", fontSize: 13 }}>
            <span className="muted">Setup fee installments</span>
            <span>{order.setup_emi_paid_count}/{order.setup_emi_plan.length} paid</span>
          </div>
          {emiRemaining > 0 ? (
            <button className="btn-ghost" style={{ fontSize: 12, padding: 0, marginTop: 6 }} disabled={paying} onClick={payNext}>
              {paying ? "Recording..." : `Pay next installment (${money(order.setup_emi_plan[order.setup_emi_paid_count])})`}
            </button>
          ) : (
            <div className="badge badge-pass" style={{ marginTop: 6, fontSize: 11 }}>Fully paid</div>
          )}
        </div>
      )}

      <button className="btn btn-secondary" style={{ width: "100%", marginTop: 14 }} onClick={openTracker}>
        Open full tracker
      </button>
    </motion.div>
  );
}

export default function BusinessDashboard() {
  const { gstin = "" } = useParams();
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getOrdersByGstin(gstin)
      .then((r) => setOrders(r.orders))
      .catch((e) => setError(e instanceof ApiError ? e.message : "Could not load this business's orders."));
  }, [gstin]);

  const updateOrder = (updated: Order) => {
    setOrders((prev) => prev?.map((o) => (o.order_id === updated.order_id ? updated : o)) ?? prev);
  };

  const totalMonthly = (orders ?? [])
    .filter((o) => o.status === "Active")
    .reduce((sum, o) => sum + o.quote.monthly_incl_gst, 0);

  return (
    <div className="page" style={{ maxWidth: 1000 }}>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 16 }}>
        <Link to="/business/login" className="muted" style={{ fontSize: 14 }}>&larr; Switch business</Link>
        <Link to="/" className="muted" style={{ fontSize: 14 }}>Home</Link>
      </div>

      <h1 style={{ fontSize: 22, marginBottom: 4 }}>Business dashboard</h1>
      <p className="muted" style={{ marginTop: 0 }}>GSTIN {gstin}</p>

      {error && <div className="error-box" style={{ marginTop: 16 }}>{error}</div>}

      {!orders && !error && (
        <div className="stack" style={{ marginTop: 16 }}>
          {[0, 1].map((i) => <div key={i} className="skeleton" style={{ height: 160 }} />)}
        </div>
      )}

      {orders && orders.length === 0 && (
        <div className="card" style={{ marginTop: 16 }}>
          <p className="muted" style={{ margin: 0 }}>
            No orders found for this GSTIN. If you placed an order without entering a GST number,
            it won't show up here - only orders that had a GSTIN entered at checkout are linked to
            a business.
          </p>
        </div>
      )}

      {orders && orders.length > 0 && (
        <>
          <div className="card" style={{ marginTop: 16, marginBottom: 16, background: "var(--near-black)", color: "#fff" }}>
            <div className="row" style={{ gap: 32 }}>
              <div>
                <div style={{ fontSize: 22, fontWeight: 700 }}>{orders.length}</div>
                <div className="muted" style={{ fontSize: 12, color: "#9a9ca1" }}>order{orders.length === 1 ? "" : "s"}</div>
              </div>
              <div>
                <div style={{ fontSize: 22, fontWeight: 700 }}>{money(totalMonthly)}</div>
                <div className="muted" style={{ fontSize: 12, color: "#9a9ca1" }}>combined monthly (active orders)</div>
              </div>
            </div>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 16 }}>
            {orders.map((o) => <OrderCard key={o.order_id} order={o} onPaid={updateOrder} />)}
          </div>
        </>
      )}
    </div>
  );
}
