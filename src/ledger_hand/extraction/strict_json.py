"""Reading a model's reply as strict JSON, the same way for every table.

``strict_json`` parses text as JSON and refuses what Python's reader takes
by default: one key written twice in an object (``RepeatedKeyError``, a
``ValueError``) and NaN or Infinity (a ``ValueError``). ``is_text`` says
whether a value is a string of valid Unicode, with no lone surrogate.
"""

from __future__ import annotations

import json
from collections.abc import Callable


class RepeatedKeyError(ValueError):
    """An object in the reply writes one key twice."""


def strict_json(
    text: str,
    *,
    parse_int: Callable[[str], object] | None = None,
    parse_float: Callable[[str], object] | None = None,
) -> object:
    """``text`` parsed as JSON; ``parse_int`` and ``parse_float`` are handed on as given."""
    return json.loads(
        text,
        object_pairs_hook=_without_repeated_keys,
        parse_constant=_refuse_constant,
        parse_int=parse_int,
        parse_float=parse_float,
    )


def is_text(value: object) -> bool:
    """Whether ``value`` is a string that is valid Unicode, with no lone surrogate."""
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _without_repeated_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise RepeatedKeyError
    return found


def _refuse_constant(name: str) -> object:
    # NaN and Infinity are not JSON, though Python's reader takes them by default.
    raise ValueError(f"{name} is not JSON")
