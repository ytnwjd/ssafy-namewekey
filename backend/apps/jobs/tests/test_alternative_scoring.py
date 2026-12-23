import pytest

from apps.jobs.scoring import score_posting
from apps.jobs.skill_requirements import skill_memberships


def test_group_max_and_missing_representation():
    skills = [("java", True, 1), ("kotlin", True, 1), ("python", True, None)]
    roles = ["backend"]
    desired = {"backend"}
    result = score_posting(skills, roles, {"java": 2, "python": 2}, desired)
    assert result["score"] == 100
    assert result["missing_skill_slugs"] == []
    assert (
        score_posting(skills, roles, {"java": 1, "kotlin": 2, "python": 2}, desired)["score"] == 100
    )
    result = score_posting(skills, roles, {"python": 2}, desired)
    assert result["score"] == 60
    assert result["missing_skill_slugs"] == ["java"]
    assert score_posting(skills, roles, {"kotlin": 1, "python": 1}, desired)["score"] == 60


def test_preferred_group_and_legacy_formula():
    old = [("java", True), ("python", False)]
    assert score_posting(old, ["backend"], {"java": 1}, {"backend"})["score"] == 47
    new = [("java", True, None), ("python", False, 1), ("kotlin", False, 1)]
    assert score_posting(new, ["backend"], {"java": 1}, {"backend"})["score"] == 47


@pytest.mark.parametrize(
    "group",
    [
        {"skills": ["java"], "is_required": True},
        {"skills": ["java", "java"], "is_required": True},
        {"skills": ["java", "python"], "is_required": True},
        {"skills": ["java", "kotlin"], "is_required": "true"},
        {"skills": ["java", None], "is_required": True},
    ],
)
def test_invalid_memberships_rejected(group):
    with pytest.raises(ValueError):
        skill_memberships(
            {"required_skill_candidates": ["python"], "alternative_skill_groups": [group]}
        )


def test_group_contract_and_review_gate():
    record = {
        "required_skill_candidates": ["python"],
        "alternative_skill_groups": [{"skills": ["kotlin", "java"], "is_required": True}],
    }
    assert skill_memberships(record) == {
        "python": (True, None),
        "java": (True, 1),
        "kotlin": (True, 1),
    }
    with pytest.raises(ValueError):
        skill_memberships({**record, "skill_review_required": True})
