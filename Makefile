.PHONY: setup setup-backend setup-frontend dev dev-backend dev-frontend test test-backend test-e2e

PY := backend/.venv/bin/python
ifeq ($(OS),Windows_NT)
PY := backend/.venv/Scripts/python
endif

setup: setup-backend setup-frontend

setup-backend:
	python -m venv backend/.venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r backend/requirements.txt

setup-frontend:
	cd frontend && npm install
	cd frontend && npx playwright install --with-deps chromium

dev:
	$(MAKE) -j2 dev-backend dev-frontend

dev-backend:
	cd backend && TODAY=$$(date +%%Y-%%m-%%d) ../$(PY) -m uvicorn app.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm run dev -- --port 5173

test: test-backend test-e2e

test-backend:
	cd backend && ../$(PY) -m pytest -q

# Starts the backend for the duration of the Playwright run, then stops it.
test-e2e:
	cd backend && TODAY=$$(date +%%Y-%%m-%%d) ../$(PY) -m uvicorn app.main:app --port 8000 & echo $$! > .backend.pid
	sleep 2
	cd frontend && npm run build
	-cd frontend && npx playwright test
	kill `cat backend/.backend.pid` 2>/dev/null || true
	rm -f backend/.backend.pid
