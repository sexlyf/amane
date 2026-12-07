"""Helpers for extracting shared streaming actor identities from movie JSON."""

from __future__ import annotations

from typing import Any


def actor_identities_from_json(actor: Any, actor_ids: Any) -> list[dict[str, str]]:
    """Pair the comma-separated Actor display names with ActorID in source order.

    A malformed or incomplete pair is rejected as a whole so IDs can never drift
    onto the wrong displayed actor name.
    """
    if not isinstance(actor, str) or not isinstance(actor_ids, list):
        return []

    names = [name.strip() for name in actor.split(",")]
    if not names or any(not name for name in names) or len(names) != len(actor_ids):
        return []

    identities: list[dict[str, str]] = []
    for name, raw_id in zip(names, actor_ids, strict=True):
        if isinstance(raw_id, bool):
            return []
        if isinstance(raw_id, int):
            identifier = str(raw_id)
        elif isinstance(raw_id, str):
            identifier = raw_id.strip()
        else:
            return []
        if not identifier.isdecimal():
            return []
        identities.append({"name": name, "id": identifier})
    return identities
