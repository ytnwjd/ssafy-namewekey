"""Validate disjoint optional alternative groups in job export records.

Legacy flat candidates retain their original semantics. Group ids are local
to a posting and are deterministic regardless of export ordering.
"""


def skill_memberships(record):
    def slugs(value):
        if not isinstance(value, list) or any(
            not isinstance(item, str) or not item or item != item.strip() for item in value
        ):
            raise ValueError("invalid skill slug array")
        return set(value)

    required = slugs(record.get("required_skill_candidates") or [])
    preferred = slugs(record.get("preferred_skill_candidates") or []) - required
    memberships = {slug: (False, None) for slug in preferred}
    memberships.update({slug: (True, None) for slug in required})
    groups = record.get("alternative_skill_groups", [])
    if not isinstance(groups, list):
        raise ValueError("invalid alternative_skill_groups")
    if groups and record.get("skill_review_required"):
        raise ValueError("unreviewed alternative groups cannot be imported")
    normalized = []
    seen = set(memberships)
    for group in groups:
        if not isinstance(group, dict) or set(group) != {"skills", "is_required"}:
            raise ValueError("invalid alternative group")
        if type(group["is_required"]) is not bool:
            raise ValueError("invalid group requirement")
        members = slugs(group["skills"])
        if len(members) < 2 or len(members) != len(group["skills"]) or members & seen:
            raise ValueError("alternative groups must be disjoint and contain distinct skills")
        seen.update(members)
        normalized.append((tuple(sorted(members)), group["is_required"]))
    for group_id, (members, required_flag) in enumerate(sorted(normalized), 1):
        for slug in members:
            memberships[slug] = (required_flag, group_id)
    return memberships
