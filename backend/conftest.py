import os
os.environ.setdefault("DATA_DIR", os.path.join(os.path.dirname(__file__), "data"))

# Tests must exercise the automatic offline fallback deterministically, regardless of whether the
# machine running them happens to have a GEMINI_API_KEY configured - force it unset so
# llm.is_available() always returns False, the same way it would with no key configured at all.
os.environ["GEMINI_API_KEY"] = ""

# Several test modules build their TestClient without a `with` block, which with this FastAPI
# version doesn't reliably fire the app's startup event - so the orders table migration in
# app.store.init_db() might never run before a test inserts/reads the new columns. Running it here
# once, for every test session, makes that independent of how any individual test file constructs
# its client.
from app.store import init_db  # noqa: E402
init_db()
