"""SQLite persistence for consents, orders and events."""
import os
import sqlite3
import datetime as dt

DB_PATH = os.getenv("DB_PATH", os.path.join(os.path.dirname(__file__), "..", "udyam.db"))

ORDER_STAGES = ["Placed", "KYC verified", "Site survey", "Installation", "Activation"]


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS consents (
            consent_id TEXT PRIMARY KEY,
            purpose TEXT NOT NULL,
            text_version TEXT NOT NULL,
            text_sha256 TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            quote_id TEXT NOT NULL,
            consent_id TEXT NOT NULL,
            kyc_verdict TEXT NOT NULL,
            quote_json TEXT NOT NULL,
            stage TEXT NOT NULL,
            expected_activation TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id TEXT NOT NULL,
            stage TEXT NOT NULL,
            message TEXT,
            created_at TEXT NOT NULL
        );
        """
    )
    # Post-activation lifecycle (Active / Paused / Cancelled), added after the original schema -
    # ALTER TABLE rather than CREATE so an existing udyam.db from before this feature still works.
    cols = {r[1] for r in conn.execute("PRAGMA table_info(orders)").fetchall()}
    if "status" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN status TEXT NOT NULL DEFAULT 'Active'")
    if "paused_until" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN paused_until TEXT")
    if "pause_reason" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN pause_reason TEXT")
    if "active_boost_json" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN active_boost_json TEXT")
    if "setup_emi_months" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN setup_emi_months INTEGER NOT NULL DEFAULT 1")
    if "setup_emi_plan_json" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN setup_emi_plan_json TEXT")
    if "setup_emi_paid_count" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN setup_emi_paid_count INTEGER NOT NULL DEFAULT 0")
    if "gstin" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN gstin TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_gstin ON orders(gstin)")
    conn.commit()
    conn.close()


def now_iso():
    return dt.datetime.now().isoformat(timespec="seconds")
