# make init (once) | make backend (terminal 1) | make frontend (terminal 2)
# On Windows without make, run the same commands by hand (see README.md).
# WeasyPrint (PDFs) loads pango from Homebrew on macOS; harmless on Linux.
# Always run `python -m <tool>`: the .venv/bin/<tool> launchers start via /bin/sh when the
# project path has a space, and macOS strips DYLD_* variables from /bin/sh.
export DYLD_FALLBACK_LIBRARY_PATH := /opt/homebrew/lib:$(DYLD_FALLBACK_LIBRARY_PATH)
PY := .venv/bin/python
# backend/ and frontend/ are folders too: without .PHONY, make says "up to date" and does nothing
.PHONY: backend frontend init superadmin seed schema test

backend:
	cd backend && $(PY) -m uvicorn app.main:app --reload

frontend:
	cd frontend && npm run dev

# One-time: create the tables in DATABASE_URL (default: backend/cargonex.db, SQLite).
init:
	cd backend && $(PY) -m app.cli init-db

# The platform owner (super admin). Prompts for the password.
superadmin:
	cd backend && $(PY) -m app.cli create-superadmin --email "$(EMAIL)" --name "$(NAME)"

# Demo client company with four users and loads in every stage. Prints the logins once.
seed:
	cd backend && $(PY) -m app.cli seed-demo

# Regenerate db-setup.sql (the PostgreSQL schema) after changing a model.
schema:
	cd backend && $(PY) -m app.cli schema-sql > ../db-setup.sql

test:
	cd backend && $(PY) -m pytest -q
	cd frontend && npm test
