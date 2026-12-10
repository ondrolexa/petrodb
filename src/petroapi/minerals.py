"""Mineral names are stored as IMA symbols, read by `petroapi.ima`.

Typos are not corrected here: a wrong guess would be stored unnoticed. An
unknown name is rejected with suggestions, unless the caller asks to keep it.
"""

from collections.abc import Callable, Iterable
from functools import lru_cache
from typing import Any

from fastapi import HTTPException, status

from petroapi import ima

# what the names stored before `ima` meant, where it reads them differently
_OLD_MEANINGS = {"gt": "Grt"}


@lru_cache(maxsize=4096)
def _symbol(name: str) -> str | None:
    try:
        return ima.symbol(name)
    except ima.UnknownMineralError:
        return None


def normalize_mineral(name: str | None) -> str | None:
    """The symbol of a known mineral; other text as typed, empty as None."""
    if name is None or not (name := name.strip()):
        return None
    return _symbol(name) or name


def stored_mineral(name: str) -> str | None:
    """`normalize_mineral()` for a name already in the database."""
    return _OLD_MEANINGS.get(name.strip().lower()) or normalize_mineral(name)


def check_minerals(
    items: Iterable[Any],
    allow_custom: bool,
    stored: Callable[[Any], str | None] = lambda item: None,
) -> None:
    """Replace the mineral of each item to be written by its symbol.

    `stored` gives the mineral an item's record already has: a name that does
    not change is left alone, so old records stay editable.

    Raises 422 for unknown names, unless `allow_custom`.
    """
    unknown: dict[str, None] = {}
    for item in items:
        name = item.mineral
        if not name or name == stored(item):
            continue
        if symbol := _symbol(name):
            item.mineral = symbol
        elif not allow_custom:
            unknown[name] = None
    if unknown:
        errors = (
            str(ima.UnknownMineralError(name, ima.suggest(name))) for name in unknown
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="; ".join(errors)
            + " (allow_custom_mineral=true stores unknown names as typed)",
        )
