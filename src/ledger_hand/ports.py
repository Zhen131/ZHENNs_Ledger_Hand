"""这个文件说明程序可以向模型、小账、账本三样东西要什么，只写形状，不做事。

程序别处只认三个接口：ModelPort（问模型）、StoragePort（存小账）、LedgerPort（找账本）。
接口后面接的是哪个插头，由 wiring.py 按设置接上；测试里接的是演示用的假插头。
三个接口各自出错，都只抛一种错：ModelError、StorageError、LedgerError。
每种错有一个 kind，说明是哪一类失败。

这个文件不发请求、不存东西、不读设置、不放提示词。
模型回的文字是不是合法 JSON、合不合格式，由调用方查：模型的回复不可信。
用哪个插头、默认值是多少，是在 wiring.py 按设置造插头时定的。
买卖、小账、账本的数据形状，分别在 core.book、core.ledger_records、core.proposals 里定义，
这里只点名。没有特别的决定。
"""

from __future__ import annotations

import enum
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from ledger_hand.core.book import (
    ConfirmedCoin,
    EarlierSave,
    ExportMark,
    ListedTrade,
    Listing,
    PassageSave,
)
from ledger_hand.core.ledger_rate import RateList, RateRequest
from ledger_hand.core.ledger_records import (
    Asset,
    CashBalances,
    MarketPrice,
    PeriodRequest,
    PeriodSummary,
    Position,
    TradeFacts,
    TradeFilter,
    TradeList,
)
from ledger_hand.core.proposals import ProposalResult, ProposalState
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.trade_card import TradeCard


class Role(enum.Enum):
    """这个类说明一条消息是谁说的，值就是模型服务器用的名字。"""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


@dataclass(frozen=True)
class Message:
    """这个类是对话里的一条消息：谁说的，说了什么。"""

    role: Role
    content: str

    def __post_init__(self) -> None:
        if not isinstance(self.role, Role):
            raise TypeError(f"a message role is a Role, not {type(self.role).__name__}")
        if not isinstance(self.content, str):
            raise TypeError(f"a message's content is text, not {type(self.content).__name__}")


type JsonSchema = Mapping[str, object]
"""A JSON schema, as plain JSON values, that a reply's text has to follow."""


class PictureKind(enum.Enum):
    """这个类是能给模型看的图片种类，值是它们的媒体类型。"""

    PNG = "image/png"
    JPEG = "image/jpeg"


# 每一种图片文件开头的固定字节。
_SIGNATURES = {
    PictureKind.PNG: b"\x89PNG\r\n\x1a\n",
    PictureKind.JPEG: b"\xff\xd8\xff",
}


def picture_kind(data: bytes) -> PictureKind | None:
    """这个函数按开头的几个字节，认出 data 是哪种图片，两种都不是就返回 None。

    举例：data 以 b"\x89PNG\r\n\x1a\n" 开头，答 PictureKind.PNG。
    举例：data 以 b"\xff\xd8\xff" 开头，答 PictureKind.JPEG。

    什么时候出错：data 不是 bytes，抛 TypeError。
    """
    if not isinstance(data, bytes):
        raise TypeError(f"a picture is bytes, not {type(data).__name__}")
    for kind, signature in _SIGNATURES.items():
        if data.startswith(signature):
            return kind
    return None


@dataclass(frozen=True)
class Picture:
    """这个类是给模型看的一张图片：文件的字节，和它是哪一种。

    字节必须以那一种文件该有的开头开头。
    这里只查开头，不查后面是不是一张完整的图，后面由模型服务器去读。

    什么时候出错：data 不是 bytes、kind 不是 PictureKind，抛 TypeError。
    data 是空的，或开头对不上 kind，抛 ValueError。
    """

    data: bytes
    kind: PictureKind

    def __post_init__(self) -> None:
        if not isinstance(self.data, bytes):
            raise TypeError(f"a picture is bytes, not {type(self.data).__name__}")
        if not isinstance(self.kind, PictureKind):
            raise TypeError(f"a picture's kind is a PictureKind, not {type(self.kind).__name__}")
        if not self.data:
            raise ValueError("a picture cannot be empty")
        if picture_kind(self.data) is not self.kind:
            raise ValueError(f"the bytes do not start as a file of {self.kind.value} does")

    def __repr__(self) -> str:
        return f"Picture({self.kind.name}, {len(self.data)} bytes)"


@dataclass(frozen=True, kw_only=True)
class ModelParameters:
    """这个类说明模型怎么写回复，以及调用方肯等多久。

    temperature 是模型有多爱冒险：0 表示同一段话永远得到同一个回答。
    top_p 只留最可能的那些词，它们的概率加起来到这个数为止：1 表示全留。
    max_reply_tokens 限制回复多长，context_tokens 限制模型一次读多长。
    两个都用 token 数，token 是模型数数用的词块。
    timeout_seconds 是调用方等整个回复多少秒，不发给模型。

    举例：temperature 是 0、top_p 是 1、max_reply_tokens 是 2048、timeout_seconds 是 120，
    这是一组合法的值。
    什么时候出错：类型不对抛 TypeError；temperature 小于 0、top_p 不在 0 到 1 之间（含 1）、
    两个 token 数小于 1、timeout_seconds 不大于 0，抛 ValueError。
    """

    temperature: float
    top_p: float
    max_reply_tokens: int
    context_tokens: int
    timeout_seconds: float

    def __post_init__(self) -> None:
        _require_number("temperature", self.temperature)
        _require_number("top_p", self.top_p)
        _require_number("timeout_seconds", self.timeout_seconds)
        _require_whole_number("max_reply_tokens", self.max_reply_tokens)
        _require_whole_number("context_tokens", self.context_tokens)
        if self.temperature < 0:
            raise ValueError("temperature must be 0 or more")
        if not 0 < self.top_p <= 1:
            raise ValueError("top_p must be more than 0 and at most 1")
        if self.max_reply_tokens < 1 or self.context_tokens < 1:
            raise ValueError("max_reply_tokens and context_tokens must be 1 or more")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be more than 0")


def _require_number(name: str, value: object) -> None:
    """这个函数只收有限的 int 或 float，别的都拒绝，布尔值不算数。

    举例：传 float("inf") 或 NaN，抛 ValueError。传 True，抛 TypeError。
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{name} must be a number, not {type(value).__name__}")
    # 无穷大减自己、NaN 减任何数，结果都是 NaN，不等于 0。
    if value - value != 0:
        raise ValueError(f"{name} must be a finite number")


def _require_whole_number(name: str, value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be a whole number, not {type(value).__name__}")


class FinishReason(enum.Enum):
    """这个类说明模型为什么停笔。

    STOPPED：模型自己写完了回复。
    LENGTH_LIMIT：回复到了 max_reply_tokens 上限被截断，文字不完整。
    NOT_REPORTED：服务器没说原因，或说的原因这个程序不认识。
    """

    STOPPED = "stopped"
    """The model ended the reply itself."""
    LENGTH_LIMIT = "length_limit"
    """The reply reached ``max_reply_tokens`` and was cut off; its text is incomplete."""
    NOT_REPORTED = "not_reported"
    """The server gave no reason, or one this program does not know."""


@dataclass(frozen=True, kw_only=True)
class ReplyRecord:
    """这个类是一次调用的简短记录。

    model 是回答的模型，用服务器报的名字。
    elapsed_seconds 由调用方这边量，从发出去量到整个回复到齐。
    两个 token 数是模型读了多少、写了多少，服务器没说就是 None。
    service_fingerprint 是云端服务说的「这个名字背后是哪个模型」，服务说了才有。
    本机模型服务器从不说这个，它就是 None。
    """

    model: str
    elapsed_seconds: float
    prompt_tokens: int | None
    reply_tokens: int | None
    finish: FinishReason
    service_fingerprint: str | None = None


@dataclass(frozen=True, kw_only=True)
class ModelReply:
    """这个类是模型写的文字，加上这次调用的记录。"""

    text: str
    record: ReplyRecord


class ModelErrorKind(enum.Enum):
    """这个类是六种失败。每个插头都把每种失败归到其中一种。

    UNREACHABLE：地址上没有东西回话，比如服务没开、拒绝连接、地址解析不了。
    TIMED_OUT：在允许的时间内没收到完整的回复。
    MODEL_NOT_FOUND：服务器回话说，它没有要的那个模型。
    RATE_LIMITED：服务器因为被调得太勤而拒绝。
    SERVER_ERROR：服务器说它内部出错，或失败的样子不属于别的种类，这时错误里带着原始状态码。
    MALFORMED_REPLY：回话来了但不是约好的格式，比如不是 JSON、缺字段、文字为空、太长。
    """

    UNREACHABLE = "unreachable"
    """Nothing answered at the address: the server is not running, refused the
    connection, or the address cannot be resolved."""
    TIMED_OUT = "timed_out"
    """No complete reply within the time allowed."""
    MODEL_NOT_FOUND = "model_not_found"
    """The server answered that it does not have the model asked for."""
    RATE_LIMITED = "rate_limited"
    """The server refused because it was called too often."""
    SERVER_ERROR = "server_error"
    """The server reported an internal error, or failed in a way that fits no
    other kind; then the error carries the raw status and the start of the reply."""
    MALFORMED_REPLY = "malformed_reply"
    """An answer came back but not in the agreed shape: not JSON, a field
    missing, empty text, too long, or not valid text."""


class ModelError(Exception):
    """这个类是「调用模型失败了」的错误，kind 说明是哪一种。

    message 用话说发生了什么。
    status 是服务器回了状态码时的 HTTP 状态码。
    snippet 是服务器回的内容的开头，已处理成能打印的，有助于看出哪里错了。
    这几样里都不会有密钥。
    retry_after_seconds 是服务器叫我们等多久再调，被限流的调用可能有。
    它是 0 或更大的有限数。

    举例：服务器回 429 并说等 2 秒，retry_after_seconds 是 2.0。
    什么时候出错：retry_after_seconds 不是数，抛 TypeError；是负数，抛 ValueError。
    """

    def __init__(
        self,
        kind: ModelErrorKind,
        message: str,
        *,
        status: int | None = None,
        snippet: str | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        if retry_after_seconds is not None:
            _require_number("retry_after_seconds", retry_after_seconds)
            if retry_after_seconds < 0:
                raise ValueError("retry_after_seconds must be 0 or more")
        super().__init__(kind, message)
        self.kind = kind
        self.message = message
        self.status = status
        self.snippet = snippet
        self.retry_after_seconds = retry_after_seconds

    def __str__(self) -> str:
        text = f"{self.kind.value}: {self.message}"
        if self.status is not None:
            text += f" (status {self.status})"
        if self.snippet is not None:
            text += f"; the reply began {self.snippet!r}"
        if self.retry_after_seconds is not None:
            text += f"; the server asked to wait {self.retry_after_seconds:g} seconds"
        return text

    def __repr__(self) -> str:
        shown = f"ModelError({self.kind.name}, {self.message!r}, status={self.status!r}"
        if self.retry_after_seconds is not None:
            shown += f", retry_after_seconds={self.retry_after_seconds!r}"
        return shown + ")"


@dataclass(frozen=True, kw_only=True)
class ToolSpec:
    """这个类是模型可以要的一个工具：名字、它做什么、它收的参数的格式。

    什么时候出错：name 不是非空文字，抛 ValueError。
    description 不是文字、parameters 不是映射，抛 TypeError。
    """

    name: str
    description: str
    parameters: JsonSchema

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("a tool's name is text that is not empty")
        if not isinstance(self.description, str):
            raise TypeError("a tool's description is text")
        if not isinstance(self.parameters, Mapping):
            raise TypeError("a tool's parameters are a JSON schema, a mapping")


@dataclass(frozen=True, kw_only=True)
class ToolCall:
    """这个类是模型要的一次工具调用：工具名，和它给的参数，都是普通的 JSON 值。

    两样都还没对过工具清单，那是调用方的事。

    什么时候出错：name 不是文字、arguments 不是键为文字的映射，抛 TypeError。
    """

    name: str
    arguments: Mapping[str, object]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            raise TypeError(f"a tool call's name is text, not {type(self.name).__name__}")
        if not isinstance(self.arguments, Mapping) or not all(
            isinstance(key, str) for key in self.arguments
        ):
            raise TypeError("a tool call's arguments are a mapping with text keys")


@dataclass(frozen=True, kw_only=True)
class ToolCallTurn:
    """这个类是模型要工具的那一轮：它写的文字，和它要的几个调用。

    什么时候出错：text 不是文字、calls 里有不是 ToolCall 的，抛 TypeError。
    calls 不是元组或是空的，抛 ValueError。
    """

    text: str
    calls: tuple[ToolCall, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("a tool-call turn's text is text")
        if not isinstance(self.calls, tuple) or not self.calls:
            raise ValueError("a tool-call turn holds a tuple of at least one call")
        if not all(isinstance(call, ToolCall) for call in self.calls):
            raise TypeError("a tool-call turn's calls are ToolCall values")


@dataclass(frozen=True, kw_only=True)
class ToolResult:
    """这个类是程序为一次工具调用交回去的东西：工具名，和结果文字。

    什么时候出错：name 或 content 不是文字，抛 TypeError。
    """

    name: str
    content: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not isinstance(self.content, str):
            raise TypeError("a tool result's name and content are text")


type ChatItem = Message | ToolCallTurn | ToolResult
"""One item of a conversation that may use tools."""


@dataclass(frozen=True, kw_only=True)
class ToolReply:
    """这个类是模型拿到工具后的回答：文字、工具调用、或两者都有，加上调用记录。

    没有工具调用时，文字不能是空白。

    什么时候出错：类型不对抛 TypeError。没有调用而文字是空白，抛 ValueError。
    """

    text: str
    calls: tuple[ToolCall, ...]
    record: ReplyRecord

    def __post_init__(self) -> None:
        if not isinstance(self.text, str) or not isinstance(self.calls, tuple):
            raise TypeError("a tool reply holds text and a tuple of calls")
        if not all(isinstance(call, ToolCall) for call in self.calls):
            raise TypeError("a tool reply's calls are ToolCall values")
        if not self.calls and not self.text.strip():
            raise ValueError("a tool reply with no call has text that is not blank")


class ModelPort(Protocol):
    """这个类是程序能向它要回复的任何东西：三种问法，聊天、带图片聊天、带工具聊天。

    不带 parameters 时，插头用造它时定的默认值。
    """

    def chat(
        self,
        messages: Sequence[Message],
        *,
        reply_schema: JsonSchema | None = None,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        """这个方法发出 messages 并返回回复，失败抛 ModelError。

        给了 reply_schema，就要求模型写出照它格式的 JSON。
        """
        ...

    def chat_with_pictures(
        self,
        messages: Sequence[Message],
        pictures: Sequence[Picture],
        *,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        """这个方法发出 messages，并把 pictures 挂在最后一条上，返回回复。

        最后一条消息必须是用户说的，图片至少一张。
        形状不对是调用方的错，在发出任何东西之前抛 TypeError 或 ValueError。
        回复的读法和失败的样子，都和 chat 一样，失败抛 ModelError。
        """
        ...

    def chat_with_tools(
        self,
        items: Sequence[ChatItem],
        tools: Sequence[ToolSpec],
        *,
        parameters: ModelParameters | None = None,
    ) -> ToolReply:
        """这个方法发出 items 和模型可以要的 tools，返回它写的文字或它要的工具调用。

        items 里可以有模型以前要过的工具调用，和为它们交回去的结果。
        回来的格式读不了（工具名不是文字、参数不是 JSON 对象），抛 MALFORMED_REPLY，和 chat 一样。
        插头不会发工具，就在发出任何东西之前抛 ValueError，这是调用方的错。
        """
        ...


class StorageErrorKind(enum.Enum):
    """这个类是八种小账失败。每个插头都把每种失败归到其中一种。

    NEWER_VERSION：小账是这个程序更新的版本写的，不往里面写任何东西。
    NOT_A_DATABASE：这个文件根本不是数据库，不往里面写任何东西。
    NOT_THIS_PROGRAMS：是数据库，但不是这个程序的小账，或表和这个版本该有的不一样。
    上面三种有同一个例外：SQLite 先撤销了一次写到一半断掉的写入时，信息里会说明。
    DAMAGED：小账坏了，比如被截短，或里面有读不回来的东西。
    LOCKED：别人正在用小账，忙的时间超过了允许等的时间。
    INACCESSIBLE：小账或它的文件夹建不了、读不了或写不了，比如没权限、磁盘满了。
    CONFLICT：要做的事和小账里已有的对不上，比如标识符已经存过，或要标记的买卖已导出过。
    UNEXPECTED：不属于别的种类的失败，信息里说明存储方报了什么。
    """

    NEWER_VERSION = "newer_version"
    """The book was written by a newer version of this program. Nothing is written to
    it, unless SQLite first rolled back a write to it that had been cut off part
    way; the message then says so."""
    NOT_A_DATABASE = "not_a_database"
    """The file is not a database at all. Nothing is written to it, unless SQLite
    first rolled back a write to it that had been cut off part way; the message
    then says so."""
    NOT_THIS_PROGRAMS = "not_this_programs"
    """The file is a database, but not this program's book, or its tables are not
    the ones its version has. Nothing is written to it, unless SQLite first rolled
    back a write to it that had been cut off part way; the message then says so."""
    DAMAGED = "damaged"
    """The book is damaged: cut short, or holding what cannot be read back."""
    LOCKED = "locked"
    """Someone else is using the book and it stayed busy for longer than the wait allowed."""
    INACCESSIBLE = "inaccessible"
    """The book or its folder cannot be made, read or written: no permission, a
    folder that is read-only or not a folder, a full disk, or an input or output error."""
    CONFLICT = "conflict"
    """What was asked does not fit what the book holds: an identifier already
    saved, or a trade to mark that is not there or was exported already."""
    UNEXPECTED = "unexpected"
    """A failure that fits no other kind; the message says what the store reported."""


class StorageError(Exception):
    """这个类是「操作小账失败了」的错误，kind 说明是哪一种，message 用话说出来。

    失败的操作不改动任何东西：一次保存、一次标记，要么全做，要么全不做。
    """

    def __init__(self, kind: StorageErrorKind, message: str) -> None:
        super().__init__(kind, message)
        self.kind = kind
        self.message = message

    def __str__(self) -> str:
        return f"{self.kind.value}: {self.message}"

    def __repr__(self) -> str:
        return f"StorageError({self.kind.name}, {self.message!r})"


class StoragePort(Protocol):
    """这个类是存买卖记录的地方，每个方法失败都抛 StorageError。

    时间都以 UTC 返回，和交进来的是同一个时刻。
    """

    def save(self, passage: PassageSave) -> tuple[StoredTrade, ...]:
        """这个方法把一段话里的买卖和确认过的币一起存下，要么全存，要么全不存。

        返回存好的买卖。小账里已有的币，保留它第一次被确认的时刻。
        有一个标识符小账里已经有了，抛 CONFLICT，什么也不存。
        """
        ...

    def earlier_saves(self, fingerprint: str) -> tuple[EarlierSave, ...]:
        """这个方法列出同一指纹的那段话以前的每次保存，最旧的在前，没存过就是空。"""
        ...

    def trades(self, listing: Listing) -> tuple[ListedTrade, ...]:
        """这个方法按 listing 的要求列出存过的买卖，按存的先后排。"""
        ...

    def mark_exported(self, mark: ExportMark) -> None:
        """这个方法把 mark 点名的每笔买卖标成「在那个时刻导出过」，要么全标，要么全不标。

        有一笔不在小账里，或已经导出过，抛 CONFLICT，什么也不标。
        """
        ...

    def confirmed_coins(self) -> tuple[ConfirmedCoin, ...]:
        """这个方法列出用户确认过、并用它存过买卖的每个币，按代号排序。"""
        ...


class LedgerErrorKind(enum.Enum):
    """这个类是七种账本失败。每个插头都把每种失败归到其中一种。

    UNREACHABLE：联系不上账本，比如没有页面连着、没有打开账本，或页面在回话前就没了。
    UNKNOWN_ASSET：账本不认识被问到的那个资产。
    ASSET_IS_CURRENCY：用一种钱（现金）去查买卖，而账本不按钱列买卖。
    NOT_FOUND：被问到的买卖或提议，账本里没有。
    TIMED_OUT：账本没有及时回话。提议可能已经到了账本，所以不会再发第二次。
    这时请用户去看账本里的待确认清单。
    RESULT_UNKNOWN：账本已经不认得被问到的提议，页面重新加载会忘掉所有提议。
    这不能说明它有没有被保存。
    OTHER：不属于别的种类的失败，信息里说明账本报了什么。
    """

    UNREACHABLE = "unreachable"
    """The ledger could not be reached: no page connected, no ledger open, or the page
    gone before it answered."""
    UNKNOWN_ASSET = "unknown_asset"
    """The ledger does not know an asset it was asked about."""
    ASSET_IS_CURRENCY = "asset_is_currency"
    """Trades were asked for by a money (cash), which the ledger does not list trades by."""
    NOT_FOUND = "not_found"
    """The trade or the proposal asked about is not in the ledger."""
    TIMED_OUT = "timed_out"
    """The ledger did not answer in time. A proposal may still have reached it: it is
    never sent again, and the person is asked to look at the ledger's pending list."""
    RESULT_UNKNOWN = "result_unknown"
    """The ledger no longer knows the proposal asked about (its page was reloaded, which
    forgets every proposal). This says nothing of whether it was saved."""
    OTHER = "other"
    """A failure that fits no other kind; the message says what the ledger reported."""


class LedgerError(Exception):
    """这个类是「调用账本失败了」的错误。

    kind 说明是哪一种，code 是账本给这种失败的固定代号，message 用一句话说出来。
    提议里的买卖没通过账本自己的检查，不算失败，提议的回答里会逐笔说明。
    """

    def __init__(self, kind: LedgerErrorKind, code: str, message: str) -> None:
        super().__init__(kind, code, message)
        self.kind = kind
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return f"{self.kind.value} ({self.code}): {self.message}"

    def __repr__(self) -> str:
        return f"LedgerError({self.kind.name}, {self.code!r}, {self.message!r})"


class LedgerPort(Protocol):
    """这个类是用户的账本，每个方法失败都抛 LedgerError。

    这里没有任何东西会写进账本。
    提议在账本里等着，用户在账本自己的页面上保存或拒绝。
    每个提议都带 said，也就是用户这一次说的原话。
    改一笔或删一笔时，它是现在说的话，不是当初记这笔买卖时的话。
    """

    def list_assets(self) -> tuple[Asset, ...]:
        """这个方法列出账本认识的每个资产。"""
        ...

    def list_trades(self, trade_filter: TradeFilter) -> TradeList:
        """这个方法按 trade_filter 列出买卖，最旧的在前。

        最多 MOST_TRADES_LISTED 笔，取最新的，并说明更旧的有没有被略掉。
        账本不认识的资产，抛 UNKNOWN_ASSET。按钱（现金）查，抛 ASSET_IS_CURRENCY。
        """
        ...

    def period_summary(self, request: PeriodRequest) -> PeriodSummary:
        """这个方法给出 request 点名的那几天的合计。"""
        ...

    def positions(self) -> tuple[Position, ...]:
        """这个方法列出现在手里有什么，每个资产一行，卖光了的不列。"""
        ...

    def market_prices(self) -> tuple[MarketPrice, ...]:
        """这个方法列出账本里每个有市场价的资产的市场价，卖光了的也列。

        只读。同一个资产有两种钱的市场价，就各给一行。
        两个资产共用同一个代号时，哪个都不挑，所以没有它的市场价。
        """
        ...

    def cash_balances(self) -> CashBalances:
        """这个方法给出账本今天每种现金各有多少，一种钱一行，照账本说的。

        只读。老账本没有这个工具，就抛 LedgerError，代号 NO_CASH_TOOL（kind 是 OTHER），
        这样才能分清「这个账本做不到」和「这次没问成」。
        这个数从不靠买卖算出来。
        """
        ...

    def exchange_rates(self, request: RateRequest) -> RateList:
        """这个方法列出账本存的、request 点名的两种钱之间的汇率。

        只读。每行照账本存的样子，最新的在前，从不倒过来、也不自己算。
        老账本没有这个工具，就抛 LedgerError，代号 NO_RATE_TOOL（kind 是 OTHER）。
        这个查询由程序自己发，从不交给模型。
        """
        ...

    def propose_add(self, trades: tuple[TradeFacts, ...], said: str) -> ProposalResult:
        """这个方法提议记下 trades，回答里按顺序带着每笔的检查结果。"""
        ...

    def takes_unfinished(self) -> bool:
        """这个方法问账本收不收有空格的买卖，以及收不收格子上的标记。

        只读，只问一次：问的是账本的工具说它收什么，不是在碰用户的买卖。
        从没说过的账本答 False，那就照老办法，每笔都整笔交过去。
        """
        ...

    def propose_cards(self, cards: tuple[TradeCard, ...], said: str) -> ProposalResult:
        """这个方法提议记下 cards，允许有空格，每张牌带着标记。

        回答里按顺序带每张牌的检查结果。收下的牌会说：能不能原样保存（TradeCheck.ready）、
        哪些格子空着、账本在已填的格子里查出什么。
        格子全填了的牌，检查办法和 propose_add 一样。
        只对 takes_unfinished 的账本用。
        """
        ...

    def propose_update(self, trade_id: str, facts: TradeFacts, said: str) -> ProposalResult:
        """这个方法提议把买卖 trade_id 改成 facts。

        这笔买卖不在账本里，是检查失败（或 NOT_FOUND）。
        """
        ...

    def propose_delete(self, trade_id: str, said: str) -> ProposalResult:
        """这个方法提议删掉买卖 trade_id。

        这笔买卖不在账本里，是检查失败（或 NOT_FOUND）。
        """
        ...

    def proposal_status(self, proposal_id: str) -> ProposalState:
        """这个方法问提议 proposal_id 现在到哪一步。

        账本从没留过的提议，抛 NOT_FOUND。账本忘掉的提议，抛 RESULT_UNKNOWN。
        """
        ...
