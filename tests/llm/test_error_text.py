"""这个文件测把服务端回的话洗干净再显示：截短、不能显示的字符写成转义、藏掉密钥。

它存在是为了防止服务端回的话原样进了报错信息。
太长会刷屏，带清屏这类控制码会弄乱屏幕，也可能把我们发过去的密钥带回来。
密钥是编的。
"""

from __future__ import annotations

import pytest

from ledger_hand.llm.error_text import (
    DETAIL_CHARACTERS,
    HIDDEN,
    SNIPPET_CHARACTERS,
    detail,
    hide,
    snippet,
)
from ledger_hand.settings import Secret

KEY = Secret("sk-invented-abcdef0123456789")


def test_the_key_is_hidden_wherever_it_occurs() -> None:
    """文字里密钥出现两次时，两次都换成占位符 `<hidden>`，别的文字保留。"""
    text = f"Bearer {KEY.reveal()} and again {KEY.reveal()}"

    assert hide(text, KEY) == f"Bearer {HIDDEN} and again {HIDDEN}"


def test_without_a_key_nothing_is_hidden() -> None:
    """没有密钥（`None`）或密钥是空串时，文字原样不动。"""
    assert hide("plain text", None) == "plain text"
    assert hide("plain text", Secret("")) == "plain text"


def test_no_body_gives_no_snippet() -> None:
    """服务端回的内容是空的时，取不出回话开头，结果是 `None`。"""
    assert snippet(b"", KEY) is None


def test_a_short_body_is_shown_whole() -> None:
    """内容很短时，整段原样显示。"""
    assert snippet(b'{"error": "busy"}', None) == '{"error": "busy"}'


def test_a_long_body_is_cut_short_and_says_so() -> None:
    """内容比开头上限（200 个字符）长 50 个时，只留前 200 个，后面加「...」表示被截了。"""
    shown = snippet(b"a" * (SNIPPET_CHARACTERS + 50), None)

    assert shown == "a" * SNIPPET_CHARACTERS + "..."


def test_a_key_straddling_the_cut_leaves_nothing_of_itself() -> None:
    """前面 190 个字符，再接上密钥，密钥的前 10 个字符正好落在 200 个字符的上限内。
    先藏密钥再截短，所以显示的文字里没有整把密钥，也没有它的前 10 个字符。"""
    value = KEY.reveal()
    body = ("x" * (SNIPPET_CHARACTERS - 10) + value + "y" * 50).encode("ascii")

    shown = snippet(body, KEY)

    assert shown is not None
    assert value[:10] not in shown
    assert value not in shown


@pytest.mark.parametrize(
    ("body", "shown"),
    [
        (b"clear\x1b[2Jscreen", "clear\\x1b[2Jscreen"),
        (b"line\nbreak\ttab\r", "line\\x0abreak\\x09tab\\x0d"),
        (b"bell\x07", "bell\\x07"),
        ("nul\x00".encode(), "nul\\x00"),
        ("right‮left".encode(), "right\\u202eleft"),
        ("中文 ok".encode(), "中文 ok"),
    ],
)
def test_characters_that_are_not_printable_are_written_as_escapes(body: bytes, shown: str) -> None:
    """不能显示的字符写成转义：清屏码、换行、制表、回车、响铃、空字符、从右到左的控制符。
    中文和普通空格原样保留。"""
    assert snippet(body, None) == shown


def test_bytes_that_are_not_utf8_are_replaced_not_refused() -> None:
    """内容里有不是 UTF-8 的字节时，换成替代字符，不报错，后面的文字照常留着。"""
    shown = snippet(b"\xff\xfe broken", None)

    assert shown is not None
    assert shown.endswith(" broken")


def test_a_detail_is_cut_and_hides_the_key() -> None:
    """连接报错那句话比上限（300 个字符）长，又带着密钥时，密钥被藏掉，
    文字被截短，末尾加「...」。"""
    message = f"Illegal header value b'Bearer {KEY.reveal()}' " + "z" * DETAIL_CHARACTERS

    shown = detail(message, KEY)

    assert KEY.reveal() not in shown
    assert shown.endswith("...")
    assert HIDDEN in shown
