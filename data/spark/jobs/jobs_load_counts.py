"""Validate the synthetic loader's stdout contract."""

import re

COUNTERS = {
    "INSERTED_JOBS",
    "SKIPPED_JOBS",
    "EXISTING_JOBS",
    "UPDATED_JOB_ROLES",
    "INSERTED_SKILL_RELATIONS",
    "EXPECTED_SKILL_RELATIONS",
}


def parse_load_counts(stdout, input_count):
    counts = {}
    for line in stdout.splitlines():
        key, sep, value = line.partition(":")
        if key not in COUNTERS:
            continue
        if not sep or key in counts or not re.fullmatch(r"[0-9]+", value.strip()):
            raise RuntimeError(f"Invalid load counter: {key}")
        counts[key] = int(value.strip())
    if counts.keys() != COUNTERS:
        raise RuntimeError("Missing load counters")
    if (
        counts["INSERTED_JOBS"] + counts["SKIPPED_JOBS"] + counts["EXISTING_JOBS"]
        != input_count
    ):
        raise RuntimeError("Loaded job count mismatch")
    if counts["UPDATED_JOB_ROLES"] > counts["EXISTING_JOBS"]:
        raise RuntimeError("Updated role count mismatch")
    if counts["INSERTED_SKILL_RELATIONS"] > counts["EXPECTED_SKILL_RELATIONS"]:
        raise RuntimeError("Inserted skill relation count mismatch")
    if counts["EXISTING_JOBS"] == 0 and (
        counts["INSERTED_SKILL_RELATIONS"] != counts["EXPECTED_SKILL_RELATIONS"]
    ):
        raise RuntimeError("Initial skill relation count mismatch")
    return counts
