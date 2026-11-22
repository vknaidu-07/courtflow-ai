"""Apply checked-in PostgreSQL migrations without touching application startup."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import psycopg

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "db" / "migrations"
ALLOWED_ENVS = {"simulation", "development", "production"}


def migration_files() -> list[Path]:
    return sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9][0-9]_*.sql"))


def checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_environment(connection, app_env: str) -> None:
    """Check the existing marker before any migration or metadata write."""
    marker_table = connection.execute("SELECT to_regclass('public.environment_marker')").fetchone()[0]
    if marker_table:
        marker = connection.execute("SELECT environment FROM environment_marker WHERE id = true").fetchone()
        if marker is None or marker[0] != app_env:
            raise SystemExit("environment_marker does not match APP_ENV; no migrations applied")
    elif connection.execute("SELECT to_regclass('public.employees')").fetchone()[0]:
        raise SystemExit("Existing employee database has no environment marker; no migrations applied")


def main() -> None:
    database_url = os.environ.get("MIGRATION_DATABASE_URL")
    app_env = os.environ.get("APP_ENV", "development")
    if not database_url:
        raise SystemExit("MIGRATION_DATABASE_URL is required")
    if app_env not in ALLOWED_ENVS:
        raise SystemExit("APP_ENV must be simulation, development, or production")

    with psycopg.connect(database_url) as connection:
        verify_environment(connection, app_env)
        connection.execute(
            """CREATE TABLE IF NOT EXISTS schema_migrations (
                version text PRIMARY KEY,
                checksum text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT now()
            )"""
        )
        pending: list[tuple[Path, str]] = []
        for path in migration_files():
            version = path.stem
            digest = checksum(path)
            row = connection.execute(
                "SELECT checksum FROM schema_migrations WHERE version = %s",
                (version,),
            ).fetchone()
            if row:
                if row[0] != digest:
                    raise SystemExit(f"applied migration changed: {version}")
                continue
            pending.append((path, digest))

        for path, digest in pending:
            version = path.stem
            with connection.transaction():
                connection.execute(path.read_text(encoding="utf-8"))
                connection.execute(
                    "INSERT INTO schema_migrations (version, checksum) VALUES (%s, %s)",
                    (version, digest),
                )

        with connection.transaction():
            marker = connection.execute(
                "SELECT environment FROM environment_marker WHERE id = true"
            ).fetchone()
            if marker and marker[0] != app_env:
                raise SystemExit(
                    "environment_marker does not match APP_ENV; refusing to reuse this database"
                )
            if not marker:
                connection.execute(
                    "INSERT INTO environment_marker (id, environment) VALUES (true, %s)",
                    (app_env,),
                )


if __name__ == "__main__":
    main()
