"""Score binary skill presence with Spark multinomial Naive Bayes log weights."""


def rank_roles(model, skills):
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
    return [model["roles"][i] for i in sorted(range(len(scores)), key=scores.__getitem__,
                                               reverse=True)]
