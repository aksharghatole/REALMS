"""Resolve observed journal text to people already known by the character."""

import re


def mentioned_known_people(events: list[str], relationships: list[dict]) -> list[dict]:
    """Return known relationship records whose names occur in observed event text.

    Matching uses whole-name boundaries so short names do not accidentally
    match longer, unrelated words. Only the caller's character-scoped
    relationship records are considered; this function never queries the world.
    """
    text = "\n".join(str(event) for event in events if event)
    if not text:
        return []

    matches = []
    for person in relationships:
        name = str(person.get("name") or "").strip()
        if not name:
            continue
        if re.search(rf"(?<!\\w){re.escape(name)}(?!\\w)", text, re.IGNORECASE):
            matches.append(person)
    return matches
