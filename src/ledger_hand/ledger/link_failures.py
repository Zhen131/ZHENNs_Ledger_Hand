"""这个文件说明启动或联系账本的助手连接可能怎么失败，并保管令牌。

助手连接是账本文件夹里的一个 Node.js 小程序，把工具调用转给账本页面（link_client）。
启动不了或联系不上，都算一个 LinkFailure，它的值就是对外说的那句话。
LedgerLinkError 带着一个 LinkFailure，并在 detail 里放看到的东西。
detail 可能是版本号，也可能是连接程序自己的一行英文。两者都不会含令牌。

LinkToken 保管连接和账本页面共用的令牌。
打印它或任何装着它的东西，都只看到占位符。
reveal 把真值只给两处：交给连接的那一处，和摆给用户看的界面。

这个文件只起名字，不启动什么，也不读什么。
"""

from __future__ import annotations

import enum
import re

# 账本对交给它的令牌的规矩（账本的 assistant-link/README.md「令牌」一节）：
# 至少 32 个字符，只能是 A-Z、a-z、0-9、"-"、"_"。
TOKEN_MIN_LENGTH = 32
_TOKEN_CHARACTERS = re.compile(r"[A-Za-z0-9_-]+")


class LinkFailure(enum.Enum):
    """这个枚举列出助手连接启动不了、或回不出有用答复的各种原因。"""

    NODE_MISSING = "Node.js was not found, so the ledger's assistant link cannot start."
    NODE_TOO_OLD = "Node.js is older than the ledger needs, so its assistant link cannot start."
    LEDGER_FOLDER_WRONG = (
        "The folder named as the ledger's is not a ledger with its programs installed."
    )
    PACKAGES_MISSING = (
        "The ledger's folder lacks packages its assistant link needs, so the link cannot start."
    )
    PORT_IN_USE = "The port the assistant link listens on is already used by another program."
    CANNOT_START = "The ledger's assistant link did not start."
    HANDSHAKE_REFUSED = "The ledger's assistant link refused this program's name or version."
    CALL_REFUSED = "The ledger's assistant link refused the call before the ledger saw it."
    TIMED_OUT = "The ledger's assistant link did not answer in time."
    LINK_GONE = "The ledger's assistant link stopped before it answered."
    REPLY_NOT_JSON = "The ledger's assistant link answered something that is not JSON."
    REPLY_UNEXPECTED = "The ledger's assistant link answered in a shape this program does not know."
    NOT_STARTED = "The ledger's assistant link is not running."


class LedgerLinkError(Exception):
    """这个异常表示连接按 failure 所说的失败；detail 是看到的东西，绝不含令牌。"""

    def __init__(self, failure: LinkFailure, detail: str = "") -> None:
        self.failure = failure
        self.detail = detail
        super().__init__(f"{failure.value} {detail}".strip())


class LinkToken:
    """这个类保管连接和账本页面共用的令牌，打印它只看到占位符。"""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if len(value) < TOKEN_MIN_LENGTH or not _TOKEN_CHARACTERS.fullmatch(value):
            raise ValueError(
                f"a link token is at least {TOKEN_MIN_LENGTH} characters of "
                "A-Z, a-z, 0-9, '-' or '_'"
            )
        self._value = value

    def reveal(self) -> str:
        """这个方法返回令牌本身，只供连接的环境变量和摆给用户看。"""
        return self._value

    def hide_in(self, text: str) -> str:
        """这个方法把 text 里每一处令牌换成占位符再返回。"""
        return text.replace(self._value, "<token>")

    def __repr__(self) -> str:
        return "LinkToken('<hidden>')"

    def __str__(self) -> str:
        return "<hidden>"
