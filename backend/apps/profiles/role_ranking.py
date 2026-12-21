"""Score binary skill presence with Spark multinomial Naive Bayes log weights."""

import math


def rank_roles(model, skills):
    vocabulary, roles = model["vocabulary"], model["roles"]
    pi, theta = model["pi"], model["theta"]
    if (
        not isinstance(vocabulary, list)
        or not isinstance(roles, list)
        or not vocabulary
        or not roles
        or not all(isinstance(slug, str) and slug for slug in vocabulary + roles)
        or len(set(vocabulary)) != len(vocabulary)
        or len(set(roles)) != len(roles)
        or not isinstance(pi, list)
        or not isinstance(theta, list)
        or len(pi) != len(roles)
        or len(theta) != len(roles)
        or any(not isinstance(row, list) or len(row) != len(vocabulary) for row in theta)
        or any(
            not isinstance(value, (float, int)) or not math.isfinite(value)
            for value in pi + [v for row in theta for v in row]
        )
    ):
        raise ValueError("Invalid role model")

    known = set(skills)
    columns = [i for i, token in enumerate(model["vocabulary"]) if token in known]
    if not columns:
        return []
    scores = [
        prior + sum(weights[i] for i in columns)
        for prior, weights in zip(model["pi"], model["theta"], strict=True)
    ]
    if len(scores) != len(model["roles"]):
        raise ValueError("Invalid role model")
    return [
        model["roles"][i] for i in sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
    ]
