"""Operational and isolated import dispatch contracts."""

from unittest.mock import patch

import pytest
from django.core.management import call_command

from apps.jobs.management import (
    jobs_import_isolated,
    jobs_import_operational,
)


@pytest.mark.parametrize("save", [False, True])
@pytest.mark.parametrize("isolated", [False, True])
def test_wanted_dispatches_to_selected_policy(save, isolated):
    args = ["unused.txt", "--source", "wanted"]

    if save:
        args.append("--save")
    if isolated:
        args.append("--isolated")

    with (
        patch.object(
            jobs_import_operational.Command,
            "handle",
        ) as operational,
        patch.object(
            jobs_import_isolated.Command,
            "handle",
        ) as isolated_import,
    ):
        operational.return_value = None
        isolated_import.return_value = None

        call_command("import_job_postings", *args)

    selected = isolated_import if isolated else operational
    unused = operational if isolated else isolated_import

    selected.assert_called_once()
    unused.assert_not_called()

    assert selected.call_args.kwargs["source"] == "wanted"
    assert selected.call_args.kwargs["save"] is save
    assert selected.call_args.kwargs["path"] == "unused.txt"

    if isolated:
        assert selected.call_args.kwargs["isolated"] is True


@pytest.mark.parametrize(
    ("isolated", "expected_source"),
    [
        (False, "synthetic"),
        (True, "wanted"),
    ],
)
def test_default_source_depends_on_policy(isolated, expected_source):
    args = ["unused.txt"]

    if isolated:
        args.append("--isolated")

    module = jobs_import_isolated if isolated else jobs_import_operational

    with patch.object(module.Command, "handle") as handle:
        handle.return_value = None
        call_command("import_job_postings", *args)

    handle.assert_called_once()
    assert handle.call_args.kwargs["source"] == expected_source


def test_operational_replace_synthetic_options_are_preserved():
    with (
        patch.object(
            jobs_import_operational.Command,
            "handle",
        ) as operational,
        patch.object(
            jobs_import_isolated,
            "ensure_isolated_database",
        ) as guard,
    ):
        operational.return_value = None

        call_command(
            "import_job_postings",
            "unused.txt",
            "--source",
            "wanted",
            "--replace-synthetic",
            "--save",
            "--expect-jobs",
            "153",
            "--expect-relations",
            "145",
        )

    operational.assert_called_once()
    guard.assert_not_called()

    options = operational.call_args.kwargs

    assert options["source"] == "wanted"
    assert options["replace_synthetic"] is True
    assert options["save"] is True
    assert options["expect_jobs"] == 153
    assert options["expect_relations"] == 145
