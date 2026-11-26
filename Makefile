# make db-setup (once) | make backend (terminal 1) | make frontend (terminal 2)
# WeasyPrint (PDFs) loads pango from Homebrew on macOS; harmless on Linux.
# Always run `python -m <tool>`: the .venv/bin/<tool> launchers start via /bin/sh when the
# project path has a space, and macOS strips DYLD_* variables from /bin/sh.
export DYLD_FALLBACK_LIBRARY_PATH := /opt/homebrew/lib:$(DYLD_FALLBACK_LIBRARY_PATH)
PY := .venv/bin/python
# backend/ and frontend/ are folders too: without .PHONY, make says "up to date" and does nothing
.PHONY: backend frontend db-setup admin seed test

backend:
	cd backend && $(PY) -m alembic upgrade head && $(PY) -m uvicorn app.main:app --reload

frontend:
	cd frontend && npm run dev

# One-time: create DB + tables with your system Postgres (asks for the postgres password).
db-setup:
	psql -U postgres -h localhost -f db-setup.sql
	cd backend && $(PY) -m alembic upgrade head

admin:
	cd backend && $(PY) -m app.cli create-admin --email "$(EMAIL)" --name "$(NAME)"

# Fake demo data (development/demo only). Prints three demo logins once.
seed:
	cd backend && $(PY) -m app.cli seed-demo

test:
	cd backend && $(PY) -m pytest -q
	cd frontend && npm test
