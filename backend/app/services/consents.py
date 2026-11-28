"""Consent storage: timestamp + SHA-256 of the consent text, never the text itself."""
import hashlib
import uuid

from app.store import get_conn, now_iso


def create_consent(purpose: str, text: str, text_version: str) -> str:
    consent_id = f"C-{uuid.uuid4().hex[:10].upper()}"
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    conn = get_conn()
    conn.execute(
        "INSERT INTO consents (consent_id, purpose, text_version, text_sha256, created_at) VALUES (?, ?, ?, ?, ?)",
        (consent_id, purpose, text_version, digest, now_iso()),
    )
    conn.commit()
    conn.close()
    return consent_id


def consent_exists(consent_id: str) -> bool:
    conn = get_conn()
    row = conn.execute("SELECT 1 FROM consents WHERE consent_id = ?", (consent_id,)).fetchone()
    conn.close()
    return row is not None
