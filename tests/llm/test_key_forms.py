"""这个文件测在一段文字里找出密钥的位置，服务器换了写法写回来时也要找到。
这把密钥里的字符，本身就是转义的开头（`%41`、`&`、字母前的反斜杠），
读多了或读少了就会漏掉。每种写法要整段找到，旁边的字保持原样。
它存在是为了防密钥换了写法就漏藏、露在报错里。密钥都是编的。
"""

from __future__ import annotations

import html
import json
import re
import urllib.parse

import pytest

from ledger_hand.llm.key_forms import WAYS, key_spans

KEY = "sk-inv\"ent\\QZXJ7%41&<b>/'end~"


def json_string(text: str) -> str:
    """把一段文字写成 JSON 字符串里的样子，去掉两头的引号。"""
    return json.dumps(text)[1:-1]


FORMS = {
    "as sent": KEY,
    "json": json_string(KEY),
    "json with escaped slashes": json_string(KEY).replace("/", "\\/"),
    "json in json": json_string(json_string(KEY)),
    "json in json in json": json_string(json_string(json_string(KEY))),
    "percent-encoded": urllib.parse.quote(KEY, safe=""),
    "percent-encoded, lower case": re.sub(
        "%[0-9A-F]{2}", lambda escape: escape.group().lower(), urllib.parse.quote(KEY, safe="")
    ),
    "percent-encoded for a form": urllib.parse.quote_plus(KEY),
    "html": html.escape(KEY),
    "html, numbered": "".join(f"&#{ord(c)};" for c in KEY),
    "html, numbered in hexadecimal": "".join(f"&#x{ord(c):x};" for c in KEY),
    "html, numbered in upper-case hexadecimal": "".join(f"&#X{ord(c):X};" for c in KEY),
    "every character as \\u": "".join(f"\\u{ord(c):04x}" for c in KEY),
    "every character as \\U, upper case": "".join(f"\\U{ord(c):04X}" for c in KEY),
}


@pytest.mark.parametrize("form", list(FORMS))
def test_each_form_is_found_whole_and_nothing_around_it(form: str) -> None:
    """密钥按 14 种写法之一夹在「before」和「after」之间。
    找到的位置恰好是这一整段写法，前后的字不算在内。
    例如原样、JSON、百分号编码、HTML 实体。"""
    text = f"before {FORMS[form]} after"

    assert key_spans(text, KEY) == [(len("before "), len(text) - len(" after"))]


def test_a_key_mixing_characters_as_they_are_with_one_ways_escapes_is_found() -> None:
    """密钥前半段原样，后半段换成百分号编码、HTML 转义或逐字符的 Unicode 转义。
    这 3 种混写各自整段找到，前后的方括号不算在内。"""
    middle = len(KEY) // 2
    for written in (
        KEY[:middle] + urllib.parse.quote(KEY[middle:], safe=""),
        KEY[:middle] + html.escape(KEY[middle:]),
        KEY[:middle] + "".join(f"\\u{ord(c):04x}" for c in KEY[middle:]),
    ):
        assert key_spans(f"[{written}]", KEY) == [(1, 1 + len(written))]


def test_two_places_are_both_found_and_kept_apart() -> None:
    """同一段文字里，一处是原样的密钥，一处是 JSON 写法，两处都找到，
    各是一个位置，不合成一个。"""
    text = f"{KEY} and {json_string(KEY)}"

    assert key_spans(text, KEY) == [(0, len(KEY)), (len(KEY) + 5, len(text))]


def test_a_key_of_backslashes_only_is_looked_for_only_as_it_was_sent() -> None:
    """密钥只有 3 个反斜杠时，只找原样出现的那一处，
    旁边只有 2 个反斜杠的一处不算。"""
    assert key_spans("a \\\\\\ b \\\\ c", "\\\\\\") == [(2, 5)]


def test_nothing_is_found_in_a_text_without_the_key() -> None:
    """文字里只有密钥的零星片段、没有整把密钥时，什么都找不到。
    密钥是空字符串时，也什么都找不到。"""
    text = "%41 &amp; \\u0041 \\\\ sk-inv ent QZXJ7"

    assert key_spans(text, KEY) == []
    assert key_spans(text, "") == []


def test_the_ways_are_these_four() -> None:
    """找法清单 `WAYS` 里有 4 种，名字依次是 escaped、json、percent、html。"""
    assert [way.name for way in WAYS] == ["escaped", "json", "percent", "html"]
