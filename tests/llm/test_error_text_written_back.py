"""这个文件测服务端把密钥换了写法写回来时，手还藏不藏得住。

密钥里可能带引号、反斜杠、斜杠、`&`、`%`、尖括号这类字符，写回来时会换样子。
例如写进 JSON 字符串，写成 Unicode 转义，按百分号编码，或写成 HTML 实体。
这些写法在哪里出现都要藏掉，回话开头和连接报错里也一样，两边的文字要留下。
密钥都是编的。
"""

from __future__ import annotations

import html
import json
import urllib.parse

import pytest

from ledger_hand.llm.error_text import HIDDEN, detail, hide, snippet
from ledger_hand.settings import Secret

# 这把假密钥里放满了换写法时会变样的字符：引号、反斜杠、斜杠、&、<、>、%、单引号。
VALUE = "sk-invented-\"quote\\back/slash&amp<lt>gt%pc'apos"
KEY = Secret(VALUE)


def json_string(text: str) -> str:
    """造出 `text` 放进 JSON 字符串里的写法，不带两头的引号。"""
    return json.dumps(text)[1:-1]


# 同一把密钥的十五种写法：原样、JSON 一层或两层、Unicode 转义、百分号编码、HTML 实体等。
FORMS = {
    "as sent": VALUE,
    "json": json_string(VALUE),
    "json in json": json_string(json_string(VALUE)),
    "json, ascii only": json.dumps(VALUE, ensure_ascii=True)[1:-1],
    "json with escaped slashes": json_string(VALUE).replace("/", "\\/"),
    "every character as \\u, lower case": "".join(f"\\u{ord(c):04x}" for c in VALUE),
    "every character as \\u, upper case": "".join(f"\\u{ord(c):04X}" for c in VALUE),
    "percent-encoded": urllib.parse.quote(VALUE, safe=""),
    "percent-encoded, lower case": urllib.parse.quote(VALUE, safe="").lower(),
    "percent-encoded for a form": urllib.parse.quote_plus(VALUE),
    "percent-encoded but the safe ones": urllib.parse.quote(VALUE),
    "html": html.escape(VALUE),
    "html, quotes left": html.escape(VALUE, quote=False),
    "html, numbered": "".join(f"&#{ord(c)};" for c in VALUE),
    "html, numbered in hexadecimal": "".join(f"&#x{ord(c):X};" for c in VALUE),
}


@pytest.mark.parametrize("form", list(FORMS))
def test_each_form_of_the_key_is_hidden_and_the_text_around_it_stays(form: str) -> None:
    """十五种写法里的每一种，夹在「before」和「after」之间时，都换成占位符。
    前后的文字保留。"""
    written = FORMS[form]

    hidden = hide(f"before {written} after", KEY)

    assert hidden == f"before {HIDDEN} after"


@pytest.mark.parametrize("form", list(FORMS))
def test_each_form_is_hidden_in_a_snippet_and_a_detail(form: str) -> None:
    """每种写法放进一段错误回话里，取回话开头和取连接报错两条路都藏得住。
    结果里既没有这种写法，也没有原样的密钥，而有占位符。"""
    written = FORMS[form]
    body = f'{{"error": {{"message": "Incorrect API key provided: {written}"}}}}'

    shown = [snippet(body.encode("utf-8"), KEY) or "", detail(body, KEY)]

    for text in shown:
        assert written not in text
        assert VALUE not in text
        assert HIDDEN in text


def test_every_form_at_once_in_one_text_is_hidden() -> None:
    """十五种写法用「 | 」连成一段文字时，每一种都换成占位符，个数不差。"""
    text = " | ".join(FORMS.values())

    hidden = hide(text, KEY)

    assert hidden == " | ".join([HIDDEN] * len(FORMS))


def test_forms_mixed_within_the_key_are_hidden_too() -> None:
    """密钥前半段原样、后半段按 JSON 转义写时，也整把藏住。
    结果只剩一个占位符。"""
    middle = len(VALUE) // 2
    mixed = VALUE[:middle] + json_string(VALUE[middle:])

    assert hide(mixed, KEY) == HIDDEN


def test_a_text_without_the_key_is_left_as_it_is() -> None:
    """文字里只有密钥的几个片段、没有整把密钥时，原样不动。"""
    text = 'sk-invented-"quote and %22 and &quot; but never the whole key'

    assert hide(text, KEY) == text


def test_a_plain_key_is_hidden_as_before() -> None:
    """没有特殊字符的普通密钥，照旧藏掉，句末的句号保留。"""
    plain = Secret("sk-invented-abcdef0123456789")

    assert hide("Bearer sk-invented-abcdef0123456789.", plain) == f"Bearer {HIDDEN}."


@pytest.mark.parametrize(
    ("value", "written"),
    [
        ("sk-invented-ends-with-&", "sk-invented-ends-with-&amp;"),
        ("sk-invented-ends-with-\\", "sk-invented-ends-with-\\u005c"),
        ("sk-invented-ends-with-\\", "sk-invented-ends-with-\\\\"),
        ("sk-invented-ends-with-\\", "sk-invented-ends-with-\\\\\\\\"),
        ("sk-invented-ends-with-u", "".join(f"\\u{ord(c):04x}" for c in "sk-invented-ends-with-u")),
        ('sk-invented-ends-with-"', "sk-invented-ends-with-\\\\\\&quot;"),
    ],
)
def test_a_key_ending_in_a_character_written_another_way_leaves_nothing_of_that_way(
    value: str, written: str
) -> None:
    """密钥的最后一个字符有别的写法（`&`、反斜杠、`u`、引号）时，换写法写回来的整段都藏掉。
    占位符前后只剩原来的「before」和「after」，不留半截写法。"""
    assert hide(f"before {written} after", Secret(value)) == f"before {HIDDEN} after"
