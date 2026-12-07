"""Helpers for extracting and persisting source-scoped actor identities."""

from __future__ import annotations

from typing import Any, Protocol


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


class ActorIdentityStore(Protocol):
    """Source-scoped persistent mapping store used directly by its crawler."""

    def remember_actor_identities(self, values: list[dict[str, str]]) -> dict[str, Any]: ...


def remember_actor_identities(
    store: ActorIdentityStore | None,
    values: list[dict[str, str]],
    *,
    logger: Any,
    source: str,
) -> None:
    """Persist IDs in the source's own mapping namespace; never return them as metadata."""
    if store is None or not values:
        return
    try:
        result = store.remember_actor_identities(values)
        conflicts = result.get("conflicts")
        if isinstance(conflicts, list) and conflicts:
            logger.warning(
                "actor identity mapping conflicts quarantined",
                source=source,
                conflict_count=len(conflicts),
            )
    except (OSError, ValueError) as exc:
        logger.warning("actor identity mapping update failed", source=source, error=str(exc))
