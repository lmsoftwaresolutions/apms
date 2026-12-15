"""Drop ORM objects created inside a savepoint that just rolled back.

``begin_nested`` restores objects that already belonged to the outer session.
Objects created during the failed day can remain attached and be flushed again
on the next day. Clearing the whole session would also drop punches and days
that the outer transaction still needs.
"""

from sqlalchemy.exc import InvalidRequestError


def tracked_object_ids(session: object) -> set[int]:
    """Identity of every instance the session is already tracking."""
    found: set[int] = set()
    for obj in getattr(session, "new", ()):
        found.add(id(obj))
    identity_map = getattr(session, "identity_map", None)
    values = getattr(identity_map, "values", None)
    if callable(values):
        for obj in values():
            found.add(id(obj))
    return found


def discard_objects_added_since(session: object, before: set[int]) -> None:
    """Expunge instances that appeared after ``before`` was captured."""
    expunge = getattr(session, "expunge", None)
    if not callable(expunge):
        return
    victims: list[object] = []
    for obj in list(getattr(session, "new", ())):
        if id(obj) not in before:
            victims.append(obj)
    identity_map = getattr(session, "identity_map", None)
    values = getattr(identity_map, "values", None)
    if callable(values):
        for obj in list(values()):
            if id(obj) not in before:
                victims.append(obj)
    seen: set[int] = set()
    for obj in victims:
        marker = id(obj)
        if marker in seen:
            continue
        seen.add(marker)
        try:
            expunge(obj)
        except InvalidRequestError:
            continue
