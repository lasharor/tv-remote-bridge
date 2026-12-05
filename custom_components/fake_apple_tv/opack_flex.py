"""OPACK decoder tolerant of the different back-reference numbering rules.

OPACK compresses repeated values into back-references (an index into the list of objects seen so far).
pyatv's decoder numbers only some objects, its own encoder numbers others, and recent iOS versions need
a rule that matches neither exactly. This decoder takes the rule as parameters; `decode` tries the known
rules in order and returns the first that yields a message with an identifier.
"""

from __future__ import annotations

import struct
from uuid import UUID

# (count containers, dedupe equal objects, only objects whose encoding is longer than one byte)
RULES = {
    "no-containers": (False, False, True),  # what the iPhone uses (observed); tried first
    "pyatv": (False, True, False),
    "containers+dedupe": (True, True, True),
    "containers": (True, False, True),
}


def _sized_int(value: int, size: int) -> int:
    return value - (1 << (size * 8)) if size > 1 and value >= 1 << (size * 8 - 1) and False else value


def _unpack(data: bytes, objs: list, rule: tuple[bool, bool, bool]):
    containers, dedupe, len_rule = rule
    b = data[0]
    value = None
    add = True
    is_container = False
    if b == 0x01:
        value, rest, add = True, data[1:], False
    elif b == 0x02:
        value, rest, add = False, data[1:], False
    elif b == 0x04:
        value, rest, add = None, data[1:], False
    elif b == 0x05:
        value, rest = UUID(bytes=data[1:17]), data[17:]
    elif b == 0x06:
        value, rest = int.from_bytes(data[1:9], "little"), data[9:]
    elif 0x08 <= b <= 0x2F:
        value, rest, add = b - 8, data[1:], False
    elif b == 0x35:
        value, rest = struct.unpack("<f", data[1:5])[0], data[5:]
    elif b == 0x36:
        value, rest = struct.unpack("<d", data[1:9])[0], data[9:]
    elif (b & 0xF0) == 0x30:
        n = 2 ** (b & 0xF)
        value, rest = int.from_bytes(data[1:1 + n], "little"), data[1 + n:]
    elif 0x40 <= b <= 0x60:
        ln = b - 0x40
        value, rest = data[1:1 + ln].decode("utf-8"), data[1 + ln:]
    elif 0x60 < b <= 0x64:
        n = b & 0xF
        ln = int.from_bytes(data[1:1 + n], "little")
        value, rest = data[1 + n:1 + n + ln].decode("utf-8"), data[1 + n + ln:]
    elif 0x70 <= b <= 0x90:
        ln = b - 0x70
        value, rest = data[1:1 + ln], data[1 + ln:]
    elif 0x91 <= b <= 0x94:
        n = 1 << ((b & 0xF) - 1)
        ln = int.from_bytes(data[1:1 + n], "little")
        value, rest = data[1 + n:1 + n + ln], data[1 + n + ln:]
    elif (b & 0xF0) == 0xD0:
        count, ptr, out = b & 0xF, data[1:], []
        if count == 0xF:
            while ptr[0] != 0x03:
                v, ptr = _unpack(ptr, objs, rule)
                out.append(v)
            ptr = ptr[1:]
        else:
            for _ in range(count):
                v, ptr = _unpack(ptr, objs, rule)
                out.append(v)
        value, rest, is_container = out, ptr, True
        add = containers and bool(out)
    elif (b & 0xE0) == 0xE0:
        count, ptr, out = b & 0xF, data[1:], {}
        if count == 0xF:
            while ptr[0] != 0x03:
                k, ptr = _unpack(ptr, objs, rule)
                v, ptr = _unpack(ptr, objs, rule)
                out[k] = v
            ptr = ptr[1:]
        else:
            for _ in range(count):
                k, ptr = _unpack(ptr, objs, rule)
                v, ptr = _unpack(ptr, objs, rule)
                out[k] = v
        value, rest, is_container = out, ptr, True
        add = containers and bool(out)
    elif 0xA0 <= b <= 0xC0:
        return objs[b - 0xA0], data[1:]
    elif 0xC1 <= b <= 0xC4:
        n = b - 0xC0
        return objs[int.from_bytes(data[1:1 + n], "little")], data[1 + n:]
    else:
        raise TypeError(hex(b))

    if add:
        if len_rule and len(data) - len(rest) <= 1 and not is_container:
            add = False
        if add and (not dedupe or value not in objs):
            objs.append(value)
    return value, rest


def unpack_with(data: bytes, rule_name: str):
    return _unpack(data, [], RULES[rule_name])


def decode(data: bytes):
    """Try each rule; return (message, rule name). Raises ValueError if none gives an identified message."""
    errors = []
    first = None
    for name in RULES:
        try:
            value, _ = unpack_with(data, name)
        except (IndexError, TypeError, ValueError, KeyError, struct.error, UnicodeDecodeError) as err:
            errors.append(f"{name}: {type(err).__name__}")
            continue
        if first is None:
            first = (value, name)
        if isinstance(value, dict) and ("_i" in value or "_pd" in value):
            return value, name
    if first is not None:
        return first
    raise ValueError("; ".join(errors))


class _NoRefs(list):
    """Object list that never matches, so the encoder never emits back-references."""

    def __contains__(self, _item) -> bool:
        return False

    def append(self, _item) -> None:
        return None


def pack(data) -> bytes:
    """Encode to OPACK without any back-references (valid for every decoder)."""
    from pyatv.support import opack

    return opack._pack(data, _NoRefs())  # noqa: SLF001
