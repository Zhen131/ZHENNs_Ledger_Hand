"""这个文件管一件事：模型判断一段话时要填的清单，和怎么读它的回答。

模型拿到一张固定的类别表（Kind），回答一个平的报告列表。
每条报告是一个类别，加它从原话抄来的一小段当证据。
SCREEN_TABLE 是这个回答写成的 JSON schema，随调用发给模型。
read_screen_reply 按它读回答，交回各条报告；形状不对就交回 ScreenReplyUnreadable，说明差在哪。
它不会替模型改错，也不会因为模型写了什么而抛错。

形状只有这些：模型自己说完，字数不超上限，是合法 JSON，没有键写了两遍或 NaN。
是个有 reports 键的对象，里面是不超过上限条数的列表。
每条是对象，kind 是类别表里的一个，evidence 有的话是合法文字。
这个文件不管证据是不是原话的一部分，那是 screening.py 的事。
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass

from ledger_hand.extraction.strict_json import RepeatedKeyError, is_text, strict_json
from ledger_hand.ports import FinishReason, ModelReply

# 一段话最长 16384 字，关于它的报告列表远不会这么长。超过 10 万字的回答不读。
MAX_SCREEN_REPLY_CHARACTERS = 100_000
# 报告条数上限 100 条，比一段话装得下的多得多。
MAX_REPORTS = 100

_REPORTS_KEY = "reports"
_KIND_KEY = "kind"
_EVIDENCE_KEY = "evidence"


class Kind(enum.Enum):
    """这个类列出一段话可能报告的几类事，值是模型用的那个词。"""

    SPOT_TRADE = "spot_trade"
    FUTURES_OR_LEVERAGE = "futures_or_leverage"
    COIN_FOR_COIN = "coin_for_coin"
    OPEN_ORDER = "open_order"
    PLAN = "plan"


# 账本不记的那几类。
NOT_TO_RECORD: frozenset[Kind] = frozenset(Kind) - {Kind.SPOT_TRADE}

SCREEN_TABLE: Mapping[str, object] = {
    "type": "object",
    "properties": {
        _REPORTS_KEY: {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    _KIND_KEY: {"type": "string", "enum": [kind.value for kind in Kind]},
                    _EVIDENCE_KEY: {"type": "string"},
                },
                "required": [_KIND_KEY, _EVIDENCE_KEY],
                "additionalProperties": False,
            },
        }
    },
    "required": [_REPORTS_KEY],
    "additionalProperties": False,
}


class ScreenProblem(enum.Enum):
    """这个类列出回答没合上清单形状的各种原因。"""

    CUT_OFF = "the model stopped at the length limit, so the reply is not whole"
    TOO_LONG = "the reply is longer than any list of reports about one passage"
    NOT_JSON = "the reply is not valid JSON"
    REPEATED_KEY = "the reply writes the same key twice in one object"
    NO_REPORTS_LIST = "the reply is not an object with a list under 'reports'"
    TOO_MANY_REPORTS = "the reply lists more reports than one passage can hold"
    REPORT_NOT_AN_OBJECT = "a report of the reply is not an object"
    KIND_NOT_ALLOWED = "the kind of a report is not one of the list"
    EVIDENCE_NOT_TEXT = "the evidence of a report is not valid text"


@dataclass(frozen=True)
class ScreenReport:
    """这个类是模型写的一条报告：一个类别，和照原样写的证据（可以是空的）。"""

    kind: Kind
    evidence: str


@dataclass(frozen=True)
class ScreenReplyUnreadable:
    """这个类表示回答不合清单的形状，problem 说明差在哪。"""

    problem: ScreenProblem


class _NotTheListError(Exception):
    def __init__(self, problem: ScreenProblem) -> None:
        super().__init__(problem)
        self.problem = problem


_KINDS = {kind.value: kind for kind in Kind}


def read_screen_reply(reply: ModelReply) -> tuple[ScreenReport, ...] | ScreenReplyUnreadable:
    """这个函数按写的先后取出 reply 里的报告；不合清单就说明原因。

    什么时候出错：不抛错。被截断、太长、不是 JSON、形状不对，一律返回 ScreenReplyUnreadable。
    """
    if reply.record.finish is FinishReason.LENGTH_LIMIT:
        return ScreenReplyUnreadable(ScreenProblem.CUT_OFF)
    if len(reply.text) > MAX_SCREEN_REPLY_CHARACTERS:
        return ScreenReplyUnreadable(ScreenProblem.TOO_LONG)
    try:
        parsed = strict_json(reply.text)
    except RepeatedKeyError:
        return ScreenReplyUnreadable(ScreenProblem.REPEATED_KEY)
    except (ValueError, RecursionError):
        return ScreenReplyUnreadable(ScreenProblem.NOT_JSON)
    try:
        return _reports(parsed)
    except _NotTheListError as error:
        return ScreenReplyUnreadable(error.problem)


def _reports(parsed: object) -> tuple[ScreenReport, ...]:
    if not isinstance(parsed, dict) or not isinstance(parsed.get(_REPORTS_KEY), list):
        raise _NotTheListError(ScreenProblem.NO_REPORTS_LIST)
    listed: list[object] = parsed[_REPORTS_KEY]
    if len(listed) > MAX_REPORTS:
        raise _NotTheListError(ScreenProblem.TOO_MANY_REPORTS)
    return tuple(_report(item) for item in listed)


def _report(item: object) -> ScreenReport:
    if not isinstance(item, dict):
        raise _NotTheListError(ScreenProblem.REPORT_NOT_AN_OBJECT)
    kind = item.get(_KIND_KEY)
    if not isinstance(kind, str) or kind not in _KINDS:
        raise _NotTheListError(ScreenProblem.KIND_NOT_ALLOWED)
    evidence = item.get(_EVIDENCE_KEY, "")
    if not is_text(evidence):
        raise _NotTheListError(ScreenProblem.EVIDENCE_NOT_TEXT)
    return ScreenReport(_KINDS[kind], evidence)
