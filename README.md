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

```powershell
python -m uvicorn app.main:app --reload
python -m pytest tests\unit -q
```

Implemented endpoints:

- `POST /auth/login`
- `POST /auth/logout`
- `GET /me`

Sessions use HttpOnly, SameSite cookies, idle/absolute expiry, revocation on
logout, generic authentication failures, Argon2id password hashes, failed-login
backoff, centralized policy evaluation, and append-only audit events.
Official submission and approval are not implemented.
