"""Integer equivalent of jobs_match_daily.calculate_scores for one profile."""


def score_posting(skills, roles, levels, desired):
    """Accept legacy (slug, required) or (slug, required, alternative_group)."""
    groups = {}
    for item in skills:
        slug, required = item[:2]
        group = item[2] if len(item) == 3 else None
        key = ("group", group) if group is not None else ("skill", slug)
        groups.setdefault(key, []).append((slug, required))

    matched, missing = [], []
    total = earned = 0
    for options in groups.values():
        weight = 2 if options[0][1] else 1
        if any(required != options[0][1] for _, required in options):
            raise ValueError("mixed required/preferred alternative group")
        owned = [slug for slug, _ in options if levels.get(slug, 0)]
        total += weight
        earned += weight * max(levels.get(slug, 0) for slug, _ in options)
        matched.extend(owned)
        if not owned:
            # One deterministic learning option, not every alternative.
            missing.append(min(slug for slug, _ in options))
    role = bool(desired.intersection(roles))
    points = (80 * earned + total) // (2 * total) if total else 0
    return dict(
        score=points + 20 * role,
        matched_skill_slugs=sorted(matched),
        missing_skill_slugs=sorted(missing),
        is_role_matched=role,
    )
