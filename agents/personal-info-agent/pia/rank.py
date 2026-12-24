"""Order documents by relevance to the question plus the user's stated preferences."""
from .models import dot

PREFERENCE_WEIGHT = 1.0
# Cosine range for nomic-embed-text, set on development data: unrelated pages mostly fall below the low end.
# Using absolute similarity means an unrelated page is never described as matching a preference.
MATCH_LOW, MATCH_HIGH = 0.55, 0.70


def match(similarity):
    return min(max((similarity - MATCH_LOW) / (MATCH_HIGH - MATCH_LOW), 0.0), 1.0)


def _scale(values):
    lo, hi = min(values), max(values)
    return [(v - lo) / (hi - lo) if hi > lo else 0.0 for v in values]


def rank(question, docs, preferences, model):
    """Return [(doc, score, reason)] best first. With no preferences this is relevance only."""
    if not docs:
        return []
    vecs = model.embed([d.title + ". " + d.summary for d in docs], "document")
    q = model.embed([question], "query")[0]
    score = _scale([dot(q, v) for v in vecs])
    reasons = [("relevance to the question", 0.0)] * len(docs)
    for pref in preferences:
        p = model.embed([pref["text"]], "query")[0]
        for i, v in enumerate(vecs):
            effect = PREFERENCE_WEIGHT * pref["weight"] * match(dot(p, v))
            score[i] += effect
            if abs(effect) > abs(reasons[i][1]):
                verb = "matches" if effect > 0 else "lowered by"
                reasons[i] = (f"{verb} your preference: {pref['text']}", effect)
    order = sorted(range(len(docs)), key=lambda i: -score[i])
    return [(docs[i], round(score[i], 3), reasons[i][0]) for i in order]


def by_popularity(docs):
    return sorted(docs, key=lambda d: -d.popularity)
