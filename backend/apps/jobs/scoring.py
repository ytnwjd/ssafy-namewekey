"""Integer equivalent of jobs_match_daily.calculate_scores for one profile."""


def score_posting(skills, roles, levels, desired):
    matched, missing = [], []
    total = earned = 0
    for slug, required in sorted(skills):
        weight = 2 if required else 1
        level = levels.get(slug, 0)
        total += weight
        earned += weight * level
        (matched if level else missing).append(slug)
    role = bool(desired.intersection(roles))
    # Non-negative round-half-up, including exact halves.
    points = (80 * earned + total) // (2 * total) if total else 0
    return dict(
        score=points + 20 * role,
        matched_skill_slugs=matched,
        missing_skill_slugs=missing,
        is_role_matched=role,
    )
