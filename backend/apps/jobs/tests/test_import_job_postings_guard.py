"""Wanted importer database isolation contract."""

from unittest.mock import MagicMock, patch

import pytest
from django.core.management.base import CommandError

from apps.jobs.management import jobs_import_isolated as importer


@pytest.fixture
def database_connection():
    connection = MagicMock()
    connection.vendor = "postgresql"
    connection.settings_dict = {
        "NAME": "wekey_jobs_demo",
        "USER": "wekey_jobs",
    }

    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (
        "wekey_jobs_demo",
        "wekey_jobs",
    )

    return connection


def test_accepts_expected_isolated_database(database_connection):
    with patch.object(importer, "connection", database_connection):
        importer.ensure_isolated_database()

    cursor = database_connection.cursor.return_value.__enter__.return_value
    cursor.execute.assert_called_once_with("SELECT current_database(), current_user")


@pytest.mark.parametrize(
    ("vendor", "name", "user"),
    [
        ("sqlite", "wekey_jobs_demo", "wekey_jobs"),
        ("postgresql", "wekey", "wekey_jobs"),
        ("postgresql", "wekey_verify", "wekey_jobs"),
        ("postgresql", "wekey_jobs_demo", "wekey"),
    ],
)
def test_rejects_invalid_database_configuration(database_connection, vendor, name, user):
    database_connection.vendor = vendor
    database_connection.settings_dict = {
        "NAME": name,
        "USER": user,
    }

    with (
        patch.object(importer, "connection", database_connection),
        pytest.raises(CommandError, match="격리 DB 설정"),
    ):
        importer.ensure_isolated_database()

    database_connection.cursor.assert_not_called()


@pytest.mark.parametrize(
    ("name", "user"),
    [
        ("wekey", "wekey_jobs"),
        ("wekey_jobs_demo", "wekey"),
    ],
)
def test_rejects_unexpected_connected_database(database_connection, name, user):
    cursor = database_connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (name, user)

    with (
        patch.object(importer, "connection", database_connection),
        pytest.raises(CommandError, match="실제 PostgreSQL 연결"),
    ):
        importer.ensure_isolated_database()


@pytest.mark.parametrize("save", [False, True])
def test_guard_failure_stops_import_before_processing(save):
    command = importer.Command()

    with (
        patch.object(
            importer,
            "ensure_isolated_database",
            side_effect=CommandError("database guard rejected"),
        ) as guard,
        patch.object(importer, "read_records") as read_records,
        patch.object(command, "load") as load,
        pytest.raises(CommandError, match="database guard rejected"),
    ):
        command.handle(
            path="unused.txt",
            save=save,
            isolated=True,
            expect_jobs=None,
            expect_relations=None,
        )

    guard.assert_called_once_with()
    read_records.assert_not_called()
    load.assert_not_called()
