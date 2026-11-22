# CourtFlow AI

Milestone 2 provides the identity and security foundation for the synthetic
simulation environment. Simulation and production use PostgreSQL; the
in-memory repository is retained only for offline unit tests.

## Local setup

```powershell
python -m pip install -e ".[test]"
$env:APP_ENV = "simulation"
$env:SEED_DEV_PASSWORD = "choose-a-local-password"
```

Never commit a real password, API key, or token. Copy `.env.example` to `.env`
for local configuration and keep `.env` untracked.

Set `DATABASE_URL` to the least-privilege `courtflow_app` session-pooler
connection string for the server. Set `MIGRATION_DATABASE_URL` only when
running migration, seed, or administrative scripts. Migrations are never run
by application startup.

Create the runtime role from the Supabase SQL editor using an administrator
connection:

```sql
CREATE ROLE courtflow_app LOGIN PASSWORD '<APP_PASSWORD>'
  NOSUPERUSER NOBYPASSRLS;
```

Keep both connection strings in local ignored environment configuration.

## Seed synthetic accounts

The seed command refuses to run unless `APP_ENV=simulation`. It creates the 12
fictional employee accounts from the release prompt, including an active
additional charge for `SIM-EMP003`, an expired charge for `SIM-EMP005`, and a
disabled account for `SIM-EMP012`.

```powershell
python scripts\migrate.py
python scripts\seed_simulation.py --reset
```

`SEED_DEV_PASSWORD` gives every synthetic account the same local-only password.
If it is omitted, a random password is generated per account and printed once
to the terminal. Do not use shared passwords outside local simulation.

The V0.1 Digital Test District Court seed is run with:

```powershell
$env:APP_ENV = "simulation"
python scripts\migrate.py
python scripts\seed_test_court.py
python scripts\demo_v01.py
```

`seed_test_court.py` refuses `APP_ENV=production`, requires the migration
database URL, and uses only synthetic records for Sri Venkateswara District
Court.

## Run and test

For the local synthetic demonstration, explicitly set `DEMO_MODE=true` in `.env`.
This uses temporary in-memory metadata/history; it is not durable database storage.
Use `DEMO_MODE=false` and a working `DATABASE_URL` for persistent runtime storage.
Database connection failure stops startup; it never falls back to demo accounts.
Production rejects demo mode and mock AI.

`AI_PROVIDER=live` uses `FREE_LLM_BASE_URL`, `FREE_LLM_API_KEY` and
`FREE_LLM_MODEL`. Missing credentials produce a configuration error when generating
an answer. Explicit `AI_PROVIDER=mock` is permitted only with `DEMO_MODE=true`.
`GET /health` reports storage/provider mode without exposing credentials.

```powershell
python -m uvicorn app.main:app --reload
python -m pytest tests\unit -q
```

Check a running local server with `python -m scripts.verify_runtime`. Add `--live`
to verify real AI output from a synthetic DOCX, separately from offline tests.
The live smoke test refuses nonlocal URLs and requires explicit demo memory
storage. Its temporary conversation is deleted afterward; the synthetic uploaded
file remains in demo storage. It uses the synthetic account SIM-EMP005; override
its password through `COURTFLOW_SMOKE_PASSWORD` if needed, never a CLI argument.

Implemented endpoints:

- `POST /auth/login`
- `POST /auth/logout`
- `GET /me`

Sessions use HttpOnly, SameSite cookies, idle/absolute expiry, revocation on
logout, generic authentication failures, Argon2id password hashes, failed-login
backoff, centralized policy evaluation, and append-only audit events.
Official submission and approval are not implemented.

Stage 1 identity/resource contracts are documented in `docs/PERMISSION_MODEL.md`.
Migration `0007_identity_resource_boundaries` is required before persistent runtime
use. It and the additive function hardening migration 0008 have been verified on
the dedicated CourtFlow Simulation database; the current local runtime uses it.
Runtime preflight rejects privileged database roles and mismatched environment
markers. Put a separate simulation runtime connection in `TEST_DATABASE_URL` for
database tests; they refuse superuser/BYPASSRLS connections and never use the normal
runtime URL as a fallback. Matching migration credentials must target that same
simulation database. See `docs/STAGE1_VERIFICATION.md` for evidence and boundaries.
