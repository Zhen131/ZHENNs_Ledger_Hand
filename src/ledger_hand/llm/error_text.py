"""这个文件把服务器回的文字洗干净，才放进报错信息。

服务器回的话、连接失败的话，都可能进报错信息被打印出来。
打印前先截短，不能显示的字符写成转义，密钥换成占位符。
先藏密钥再截短，免得密钥正好卡在截断处，露出半截。
服务器回的密钥不一定原样：可能被转义、百分号编码或写成 HTML 实体。
key_forms.py 负责把这些写法都找出来，整段藏掉。多藏一点是安全的一边。

这个文件只改写文字，不管失败属于哪一种。
没有特别的决定。
"""

from __future__ import annotations

from ledger_hand.llm.key_forms import key_spans
from ledger_hand.settings import Secret

# 服务器回话最多留 200 个字符：够看出是什么，一行读得完。
SNIPPET_CHARACTERS = 200
# 连接报错最多留 300 个字符：够看出原因。
DETAIL_CHARACTERS = 300
HIDDEN = "<hidden>"


def hide(text: str, secret: Secret | None) -> str:
    """这个函数把文字里的密钥全藏起来，不管它是哪种写法。"""
    if secret is None or not secret.reveal():
        return text
    pieces: list[str] = []
    after = 0
    for begin, end in key_spans(text, secret.reveal()):
        pieces += [text[after:begin], HIDDEN]
        after = end
    pieces.append(text[after:])
    return "".join(pieces)


def snippet(body: bytes, secret: Secret | None) -> str | None:
    """这个函数取服务器回话的开头并洗干净，回话是空的就返回 None。"""
    if not body:
        return None
    return _shorten(hide(body.decode("utf-8", errors="replace"), secret), SNIPPET_CHARACTERS)


def detail(text: str, secret: Secret | None) -> str:
    """这个函数把连接或服务器给的一句报错洗干净，能放心显示。"""
    return _shorten(hide(text, secret), DETAIL_CHARACTERS)


def _shorten(text: str, limit: int) -> str:
    cut = text[:limit]
    return _printable(cut) + ("..." if len(text) > limit else "")


def _printable(text: str) -> str:
    return "".join(
        character if character.isprintable() else _escape(character) for character in text
    )


def _escape(character: str) -> str:
    code = ord(character)
    if code <= 0xFF:
        return f"\\x{code:02x}"
    if code <= 0xFFFF:
        return f"\\u{code:04x}"
    return f"\\U{code:08x}"
