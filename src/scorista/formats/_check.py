"""Small combinators that check parsed JSON against a field table.

A checker is a function `(value, where, problems) -> bool`. It appends one message per
problem to `problems` (a list of strings, each starting with `where`) and returns whether
the value passed. `obj(fields)` checks that a JSON object has exactly the listed keys, in
the listed order, and checks each value with its checker; the field tables built from these
are the schemas.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from fractions import Fraction
from typing import Any

Checker = Callable[[Any, str, list], bool]

ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
CLASS_RE = re.compile(r"[a-z][a-z0-9]*(\.[a-z0-9]+)*")
FRACTION_RE = re.compile(r"(0|[1-9][0-9]*)(/([1-9][0-9]*))?")
SHA256_RE = re.compile(r"[0-9a-f]{64}")


def is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def is_num(v) -> bool:
    return is_int(v) or (isinstance(v, float) and math.isfinite(v))


def is_coord(v) -> bool:
    """A finite number with at most two decimals (coordinates are written to 0.01 px)."""
    return is_num(v) and round(v, 2) == v


def show(v) -> str:
    text = repr(v)
    return text if len(text) <= 40 else text[:37] + "..."


def typed(pred: Callable[[Any], bool], desc: str) -> Checker:
    def check(v, where, problems):
        try:
            ok = bool(pred(v))
        except (TypeError, ValueError):
            ok = False
        if not ok:
            problems.append(f"{where}: expected {desc}, got {show(v)}")
        return ok

    return check


def parse_fraction(v) -> Fraction | None:
    """A non-negative exact fraction written "p" or "p/q" in lowest terms, else None."""
    if not isinstance(v, str):
        return None
    m = FRACTION_RE.fullmatch(v)
    if m is None:
        return None
    f = Fraction(int(m[1]), int(m[3] or 1))
    return f if str(f) == v else None


STR = typed(lambda v: isinstance(v, str), "a string")
NONEMPTY = typed(lambda v: isinstance(v, str) and v != "", "a non-empty string")
NORMALISED = typed(
    lambda v: isinstance(v, str) and v == " ".join(v.split()),
    "a string without leading, trailing, repeated or non-space whitespace",
)
ID = typed(lambda v: isinstance(v, str) and ID_RE.fullmatch(v), "an id (1-64 of A-Z a-z 0-9 _ . -)")
CLASS = typed(
    lambda v: isinstance(v, str) and CLASS_RE.fullmatch(v), "a class name (dot-separated a-z 0-9)"
)
INT = typed(is_int, "an integer")
NUM = typed(is_num, "a finite number")
POS = typed(lambda v: is_num(v) and v > 0, "a positive number")
COORD = typed(is_coord, "a number with at most two decimals")
COORD_POS = typed(lambda v: is_coord(v) and v > 0, "a positive number with at most two decimals")
COORD_NONNEG = typed(lambda v: is_coord(v) and v >= 0, "a number >= 0 with at most two decimals")
BOOL = typed(lambda v: isinstance(v, bool), "true or false")
FRACTION = typed(lambda v: parse_fraction(v) is not None, 'an exact fraction "p" or "p/q"')
SHA256 = typed(lambda v: isinstance(v, str) and SHA256_RE.fullmatch(v), "64 lowercase hex digits")
OBJECT = typed(lambda v: isinstance(v, dict), "a JSON object")
UNIT = typed(lambda v: is_num(v) and 0 <= v <= 1, "a number from 0 to 1")
POINT = typed(
    lambda v: isinstance(v, list) and len(v) == 2 and all(map(is_coord, v)),
    "[x, y] with at most two decimals",
)
BOX = typed(
    lambda v: (
        isinstance(v, list)
        and len(v) == 4
        and all(map(is_coord, v))
        and v[0] <= v[2]
        and v[1] <= v[3]
    ),
    "a box [x0, y0, x1, y1] with x0 <= x1, y0 <= y1, at most two decimals",
)


def int_range(lo: int | None = None, hi: int | None = None) -> Checker:
    desc = "an integer" + (f" >= {lo}" if lo is not None else "") + (f" <= {hi}" if hi else "")
    return typed(lambda v: is_int(v) and (lo is None or v >= lo) and (hi is None or v <= hi), desc)


def enum(*values) -> Checker:
    return typed(lambda v: isinstance(v, str) and v in values, "one of " + ", ".join(values))


def const(value) -> Checker:
    return typed(lambda v: type(v) is type(value) and v == value, show(value))


def nullable(inner: Checker) -> Checker:
    def check(v, where, problems):
        return v is None or inner(v, where, problems)

    return check


def _label(where: str, i: int, item) -> str:
    if isinstance(item, dict) and isinstance(item.get("id"), str):
        return f"{where}[{i}] (id {item['id']})"
    return f"{where}[{i}]"


def list_of(inner: Checker, n: int | None = None, min_n: int = 0, max_n: int | None = None):
    def check(v, where, problems):
        if not isinstance(v, list):
            problems.append(f"{where}: expected a list, got {show(v)}")
            return False
        if n is not None and len(v) != n:
            problems.append(f"{where}: expected {n} entries, got {len(v)}")
            return False
        if len(v) < min_n or (max_n is not None and len(v) > max_n):
            problems.append(f"{where}: expected {min_n} to {max_n or 'any'} entries, got {len(v)}")
            return False
        return all([inner(item, _label(where, i, item), problems) for i, item in enumerate(v)])

    return check


def map_of(key: Checker, value: Checker) -> Checker:
    def check(v, where, problems):
        if not isinstance(v, dict):
            problems.append(f"{where}: expected a JSON object, got {show(v)}")
            return False
        oks = [
            key(k, f"{where} key", problems) and value(x, f"{where}[{k}]", problems)
            for k, x in v.items()
        ]
        return all(oks)

    return check


def obj(fields: dict[str, Checker], optional: tuple | dict = ()) -> Checker:
    """A JSON object with exactly the keys of `fields`, in that order, each value passing
    its checker. `optional` (fields added after a file kind was first written) is either a
    tuple of keys of `fields` that may each be absent, the keys present keeping the listed
    order, or a dict of further keys that follow `fields`, all of them or none, in their
    order."""
    extra = optional if isinstance(optional, dict) else {}
    skippable = () if isinstance(optional, dict) else tuple(optional)
    order = {**fields, **extra}

    def check(v, where, problems):
        if not isinstance(v, dict):
            problems.append(f"{where}: expected a JSON object, got {show(v)}")
            return False
        want = order if any(k in v for k in extra) else fields
        missing = [k for k in want if k not in v and k not in skippable]
        unknown = [k for k in v if k not in want]
        if missing or unknown:
            problems.append(f"{where}: missing keys {missing}, unknown keys {unknown}")
            return False
        if list(v) != [k for k in want if k in v]:
            problems.append(f"{where}: keys not in the specified order {list(want)}")
            return False
        return all([want[k](v[k], f"{where}.{k}", problems) for k in want if k in v])

    return check


def tagged(tag_key: str, variants: dict[str, Checker]) -> Checker:
    """A JSON object whose `tag_key` names which of `variants` it must pass."""

    def check(v, where, problems):
        tag = v.get(tag_key) if isinstance(v, dict) else None
        if not isinstance(tag, str) or tag not in variants:
            problems.append(
                f"{where}.{tag_key}: expected one of {', '.join(variants)}, got {show(tag)}"
            )
            return False
        return variants[tag](v, where, problems)

    return check
