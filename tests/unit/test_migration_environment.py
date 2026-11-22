import pytest

from scripts.migrate import verify_environment
from app.repositories.postgres import PostgresDatabase


class Connection:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.commands = []

    def execute(self, query):
        self.commands.append(query)
        self.value = next(self.responses)
        return self

    def fetchone(self):
        return self.value


@pytest.mark.parametrize("responses", [
    [("environment_marker",), ("production",)],
    [("environment_marker",), None],
    [(None,), ("employees",)],
])
def test_mismatched_or_unmarked_existing_database_is_rejected_before_writes(responses):
    connection = Connection(responses)
    with pytest.raises(SystemExit):
        verify_environment(connection, "simulation")
    assert all(query.startswith("SELECT") for query in connection.commands)


def test_identified_simulation_database_passes_read_only_preflight():
    verify_environment(Connection([("environment_marker",), ("simulation",)]), "simulation")


@pytest.mark.parametrize("responses", [
    [(True, True)], [(False, True)],
    [(False, False), ("production",)],
    [(False, False), ("simulation",), None],
])
def test_runtime_rejects_privileged_wrong_environment_or_unmigrated_database(responses):
    with pytest.raises(RuntimeError):
        PostgresDatabase.check_runtime(Connection(responses), "simulation")


def test_runtime_accepts_scoped_migrated_simulation_database():
    PostgresDatabase.check_runtime(Connection([(False, False), ("simulation",), (1,)]), "simulation")
