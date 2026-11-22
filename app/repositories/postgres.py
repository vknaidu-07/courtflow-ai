from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator


class PostgresDatabase:
    """Small psycopg pool boundary used by application repositories."""

    def __init__(self, database_url: str, *, min_size: int = 1, max_size: int = 5) -> None:
        try:
            from psycopg_pool import ConnectionPool
        except ImportError as error:
            raise RuntimeError(
                "psycopg[binary,pool] is required for PostgreSQL persistence"
            ) from error
        self.pool = ConnectionPool(
            conninfo=database_url,
            min_size=min_size,
            max_size=max_size,
            kwargs={"prepare_threshold": None},
        )

    @contextmanager
    def transaction(self, employee_id: str | None = None) -> Iterator[Any]:
        with self.pool.connection() as connection:
            with connection.transaction():
                if employee_id is not None:
                    connection.execute(
                        """
                        SELECT set_config(
                            'app.employee_id',
                            COALESCE(
                                (SELECT id::text FROM employees WHERE employee_id = %s),
                                ''
                            ),
                            true
                        )
                        """,
                        (employee_id,),
                    )
                yield connection

    def close(self) -> None:
        self.pool.close()

    @staticmethod
    def check_runtime(connection, environment: str) -> None:
        role = connection.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user").fetchone()
        if role is None or any(role):
            raise RuntimeError("Runtime requires a non-superuser, non-BYPASSRLS role")
        marker = connection.execute("SELECT environment FROM environment_marker WHERE id = true").fetchone()
        if marker != (environment,):
            raise RuntimeError("Runtime database environment does not match APP_ENV")
        migration = connection.execute("SELECT 1 FROM schema_migrations WHERE version = '0007_identity_resource_boundaries'").fetchone()
        if migration is None:
            raise RuntimeError("Stage 1 database migration is required")
