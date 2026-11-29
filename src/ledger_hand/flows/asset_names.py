"""这个文件管一件事：把用户答过的资产名字，存在数据文件夹里的一个普通文件中。

助手问过一笔买卖是哪个资产，用户答了一个代码，名字和代码就存在这里。
下次同一个名字直接对上（``core.stock_names``）。这个文件只管读和写。
文件是 ``settings.DataPlaces.asset_names``，人能打开手改。每种账本一个列表::

    {"version": 1, "demo": [{"name": "小可", "code": "KO", "day": "2026-11-20"}], "page": []}

演示账本上答的只在演示用。账本页面上答的只在页面用。所以演示里答的名字不会跑到真账本。
为什么用普通文件、不放进小账：产品负责人要一个用户能打开看的小文件（2026-11-27 定）。

什么时候出错：``read_names`` 永不抛错。文件读不了、版本更新或有一条缺字段，
就能读多少用多少，坏的跳过。这时不写这个文件，免得盖掉手改的内容。
"""

from __future__ import annotations

import json
import os
import uuid
from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from ledger_hand.core.coins import spoken_key
from ledger_hand.core.ledger_limits import is_symbol
from ledger_hand.core.stock_names import RememberedName, can_remember
from ledger_hand.flows.standing import LedgerKind

# 这个文件自己的版本号，和账本的四个版本号都没关系。
NAMES_VERSION = 1

# 每种账本的答案存在哪个键下面。
_KIND_KEYS = {LedgerKind.DEMO: "demo", LedgerKind.PAGE: "page"}


@dataclass(frozen=True)
class NamesFile:
    """这个类是答案文件的位置，加上要读、要存的是哪一种账本的答案。"""

    place: Path
    kind: LedgerKind


@dataclass(frozen=True)
class NamesRead:
    """这个类是某一种账本能用的答案，加上这个文件能不能写。"""

    names: tuple[RememberedName, ...]
    writable: bool


@dataclass(frozen=True)
class _Whole:
    """这个类是读出来的整个文件：整个 JSON 对象（没有文件时是 ``None``）和其中的答案。"""

    data: dict[str, Any] | None
    read: NamesRead


def read_names(names: NamesFile) -> NamesRead:
    """这个函数返回 ``names.kind`` 那种账本的答案，和文件能不能写；永不抛错。"""
    return _read(names).read


def remember(names: NamesFile, name: str, code: str, day: date) -> bool:
    """这个函数把 ``name`` 记成 ``code``，回答日是 ``day``，返回有没有写进去。

    文件不能写（见 ``read_names``），或文件夹写不进去，就什么都不写，返回 False。
    同一种账本上同一个名字的旧答案会被新的换掉。
    写的时候先写一个新文件，再换成原来的名字，不会改一半。
    """
    whole = _read(names)
    if not whole.read.writable:
        return False
    data: dict[str, Any] = whole.data if whole.data is not None else {"version": NAMES_VERSION}
    for kind_key in _KIND_KEYS.values():
        data.setdefault(kind_key, [])
    key = _KIND_KEYS[names.kind]
    kept = [
        entry
        for entry in data[key]
        if not (isinstance(entry.get("name"), str) and spoken_key(entry["name"]) == name)
    ]
    kept.append({"name": name, "code": code, "day": day.isoformat()})
    data[key] = kept
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    try:
        _replace_with(names.place, text.encode("utf-8"))
    except OSError:
        return False
    return True


def _read(names: NamesFile) -> _Whole:
    try:
        raw = names.place.read_bytes()
    except FileNotFoundError:
        return _Whole(None, NamesRead((), writable=True))
    except OSError:
        return _Whole(None, NamesRead((), writable=False))
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return _Whole(None, NamesRead((), writable=False))
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(data, dict) or type(version) is not int or version != NAMES_VERSION:
        return _Whole(None, NamesRead((), writable=False))
    lists = [data.get(key, []) for key in _KIND_KEYS.values()]
    if not all(isinstance(entries, list) for entries in lists):
        return _Whole(None, NamesRead((), writable=False))
    whole = all(_entry(entry) is not None for entries in lists for entry in entries)
    found = (_entry(entry) for entry in data.get(_KIND_KEYS[names.kind], []))
    usable = tuple(entry for entry in found if entry is not None and can_remember(entry.name))
    return _Whole(data, NamesRead(usable, writable=whole))


def _entry(entry: object) -> RememberedName | None:
    """这个函数把一条记录变成一个答案；缺字段或形状不对就返回 ``None``。"""
    if not isinstance(entry, dict):
        return None
    name, code, day = entry.get("name"), entry.get("code"), entry.get("day")
    if not isinstance(name, str) or not isinstance(code, str) or not isinstance(day, str):
        return None
    if not is_symbol(code):
        return None
    try:
        answered = date.fromisoformat(day)
    except ValueError:
        return None
    return RememberedName(name=spoken_key(name), code=code, day=answered)


def _replace_with(place: Path, data: bytes) -> None:
    """这个函数把 ``data`` 写进 ``place`` 旁边的新文件，再换成 ``place`` 的名字。"""
    place.parent.mkdir(parents=True, exist_ok=True)
    temporary = place.with_name(f".{place.name}.{uuid.uuid4().hex}.partial")
    try:
        with temporary.open("xb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, place)
    finally:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)
