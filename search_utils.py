"""Pure utility functions for search result filtering."""

_JUNK_TITLE_PATTERNS = [
    "boxed set", "box set", "dramatized adaptation", "summary", "study guide",
    "collection", "volume ",
]


def pick_best_match(results: list[dict], query: str) -> list[dict]:
    """
    Return a single-element list with the best matching result, or empty list.

    Filters out box sets, dramatized adaptations, summaries, study guides, and
    collections. Prefers exact title matches over partial matches.
    """
    if not results:
        return []

    query_lower = query.lower()

    def score(r: dict) -> tuple[int, int]:
        title = (r.get("title") or "").lower()
        junk = any(pat in title for pat in _JUNK_TITLE_PATTERNS)
        exact = title == query_lower
        return (0 if junk else 1, 1 if exact else 0)

    ranked = sorted(results, key=score, reverse=True)
    best = ranked[0]
    title = (best.get("title") or "").lower()
    if any(pat in title for pat in _JUNK_TITLE_PATTERNS):
        return []
    return [best]
