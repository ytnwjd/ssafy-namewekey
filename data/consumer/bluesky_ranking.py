"""Bluesky 시간별 기술 언급량으로 급상승 순위를 계산한다."""


def rank_rising(current, previous, limit=10):
    """skill_id별 현재·이전 언급량을 비교한다."""
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be a positive integer")

    for counts in (current, previous):
        for skill_id, count in counts.items():
            if not isinstance(skill_id, str) or not skill_id.strip():
                raise ValueError("invalid skill_id")
            if type(count) is not int or count < 0:
                raise ValueError("invalid mention count")

    results = []

    for skill_id, count in current.items():
        previous_count = previous.get(skill_id, 0)
        change = count - previous_count

        if change <= 0:
            continue

        growth_rate = (
            round(change / previous_count * 100, 2)
            if previous_count
            else None
        )

        results.append({
            "skill_id": skill_id,
            "mention_count": count,
            "previous_count": previous_count,
            "change_count": change,
            "growth_rate": growth_rate,
            "is_new": previous_count == 0,
        })

    results.sort(
        key=lambda row: (
            -row["change_count"],
            -row["mention_count"],
            row["skill_id"],
        )
    )

    return [
        {"rank": rank, **row}
        for rank, row in enumerate(results[:limit], start=1)
    ]
