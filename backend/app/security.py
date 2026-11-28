"""HTTP Basic auth for the staff-only API surface (back office, insights, simulator, paused
orders). The customer-facing flow deliberately needs no account ("no account needed to see a
quote"), but the staff views expose business analytics and every customer's order/pause history,
so they shouldn't be reachable by anyone who just has the URL.

Credentials are compared with secrets.compare_digest (constant-time) to avoid a timing side
channel. Defaults are documented demo credentials, not a real secret - set STAFF_USERNAME /
STAFF_PASSWORD in backend/.env for anything beyond a local demo."""
import os
import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

_security = HTTPBasic()

STAFF_USERNAME = os.getenv("STAFF_USERNAME", "staff")
STAFF_PASSWORD = os.getenv("STAFF_PASSWORD", "udyam-staff-demo")


def require_staff(credentials: HTTPBasicCredentials = Depends(_security)) -> str:
    username_ok = secrets.compare_digest(credentials.username, STAFF_USERNAME)
    password_ok = secrets.compare_digest(credentials.password, STAFF_PASSWORD)
    if not (username_ok and password_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid staff credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username
