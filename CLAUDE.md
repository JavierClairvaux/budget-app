# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Self-hosted family expense tracker: FastAPI + SQLite (SQLAlchemy) backend, React 19 + Vite + Tailwind 4 frontend, deployed with Docker Compose behind nginx, accessed over Tailscale. There are no tests in the repo.

## Commands

Primary workflow is Docker (see README.md for HTTPS/Tailscale/backup details):

```bash
cp .env.example .env                 # set SECRET_KEY
docker compose up --build -d         # rebuild after code changes
docker compose logs -f
docker compose restart frontend      # e.g. after cert renewal
```

Ports: backend `8000` (Swagger at `/docs`). `docker-compose.yml` joins external `budget` and `caddy` networks (Caddy is the front door) and does not publish the frontend ports.

Frontend dev without Docker (from `frontend/`): `npm run dev`, `npm run build`, `npm run lint`. Vite proxies `/api` to `http://localhost:8000`.

Backend has no local-run config: `database.py` hardcodes `sqlite:////data/budget.db`, so running outside Docker requires a writable `/data` directory (or editing the URL). Dependencies are in `backend/requirements.txt`.

## Architecture

- **Backend** (`backend/app`): `main.py` creates tables via `Base.metadata.create_all` at import and then runs hand-written SQLite migrations (`PRAGMA table_info` + `ALTER TABLE`) — there is no Alembic, so add new columns to an existing table by extending that block. Layering is `models/` (SQLAlchemy) → `schemas/` (Pydantic) → `routers/` (one file per resource, all prefixed `/api/...`). Auth is JWT (7-day expiry, `sub` = user id) in `auth.py`; routes use `Depends(get_current_user)` and enforce admin-only actions inline via `current_user.is_admin` → 403.
- **CSV import** (`importer.py`, `routers/imports.py`, `routers/rules.py`, `pages/Import.jsx`): raw RBC CSV is uploaded, parsed, cleaned (account numbers removed, e-Transfers reduced to the first name, store numbers dropped) and classified by `category_rules` (longest substring match wins; a rule only applies if the category type matches the transaction type). `kind="ignore"` rules skip internal transfers. Unmatched rows are saved with `pending=True` and resolved in groups via `/api/transactions/pending/resolve`; only admins can "remember" a rule. `transactions.import_hash` (unique) makes re-imports idempotent. Rows matching a hand-entered transaction (same date, amount, type, no hash) are held back as `possible_duplicate` unless `include_possible=true`. Pending groups can be deleted, and admins can also create a `kind="ignore"` rule from them (`skip_pattern`) so the merchant is skipped on future imports. Default ignore rules and presets are seeded once, when the `category_rules` table is first created. Error messages must never echo row contents. `scripts/scrub_rbc.py` is only for sanitizing sample files before sharing them.
- **Admin model**: the first registered user becomes admin. Admins manage categories and budgets and can delete others' transactions; members can only add transactions and delete their own.
- **Budgets** (`routers/budgets.py`): budgets are keyed by `month` string (`"YYYY-MM"`) + category. `GET /api/budgets?month=` lazily auto-copies the most recent earlier month's budgets if the requested month has none (a read that writes). `spent` is computed per budget from expense transactions in that category/month and attached to the response.
- **Frontend** (`frontend/src`): `api/client.js` is a shared axios instance (`baseURL: /api`) that attaches the `localStorage` token and, on any 401, clears it and hard-redirects to `/login`. `context/AuthContext` and `ThemeContext` hold global state; `pages/` has one component per route, wrapped by `components/Layout.jsx`.
- **Serving**: nginx in the frontend container serves the built SPA and reverse-proxies `/api` to the backend. `docker-entrypoint.sh` picks HTTP-only vs HTTP+HTTPS at startup by checking for `certs/server.crt` + `server.key`, deleting the unused nginx conf (`nginx.http.conf` / `nginx.https.conf`). `renew-cert.sh <tailscale-hostname>` renews certs and restarts the frontend.
- **Data**: SQLite file at `./data/budget.db` on the host (volume-mounted to `/data`); `data/`, `certs/`, and `.env` are not committed.
