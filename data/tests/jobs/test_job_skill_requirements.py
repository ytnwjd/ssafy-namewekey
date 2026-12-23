"""Export membership validation without Spark or PostgreSQL."""

import unittest

from data.common.job_skill_requirements import skill_memberships


class GroupMembershipTests(unittest.TestCase):
    def test_deterministic_group_ids(self):
        groups = [
            {"skills": ["python", "java"], "is_required": True},
            {"skills": ["redis", "kafka"], "is_required": False},
        ]
        first = skill_memberships({"alternative_skill_groups": groups})
        second = skill_memberships({"alternative_skill_groups": groups[::-1]})
        self.assertEqual(first, second)
        self.assertEqual(first["java"], first["python"])
        self.assertEqual(first["redis"][0], False)
        self.assertNotEqual(first["java"][1], first["redis"][1])

    def test_invalid_groups(self):
        for groups in (
            None,
            [{"skills": ["java", "python"], "is_required": True},
             {"skills": ["python", "kotlin"], "is_required": True}],
            [{"skills": ["java", "java"], "is_required": False}],
            [{"skills": "java", "is_required": True}],
        ):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                skill_memberships({"alternative_skill_groups": groups})
