"""Recursively masks GST/Udyam-looking strings in any response payload before it leaves the API."""
import re

from core.kyc import mask as _mask

GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
UDYAM_RE = re.compile(r"\bUDYAM-[A-Z]{2}-\d{2}-\d{7}\b")


def mask_text(s: str) -> str:
    s = GSTIN_RE.sub(lambda m: _mask(m.group(0)), s)
    s = UDYAM_RE.sub(lambda m: _mask(m.group(0)), s)
    return s


def mask_payload(obj):
    if isinstance(obj, str):
        return mask_text(obj)
    if isinstance(obj, list):
        return [mask_payload(x) for x in obj]
    if isinstance(obj, tuple):
        return tuple(mask_payload(x) for x in obj)
    if isinstance(obj, dict):
        return {k: mask_payload(v) for k, v in obj.items()}
    return obj
