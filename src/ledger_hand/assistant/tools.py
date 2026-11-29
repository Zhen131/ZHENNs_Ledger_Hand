"""这个文件管给模型的八个工具：每个工具叫什么、带哪些参数。

模型填参数只有两种办法（ArgumentKind）：从固定清单里选一个，
或者原样抄用户说过的一小段话。模型自己从不写数字和日期。
抄来的话由程序之后转成数字或时间，转之前先拿用户原话核对。
所以这里没有一个参数是数字，也没有带格式的日期，有测试一个个查。

八个工具的名字见 ToolName，参数除非标了必填，都可以不给。
每个工具的参数表里，没点名的参数一概不许带。
propose_trade_add 不带参数：买卖由程序从用户原话读出，不由模型交过来。

这个文件不管模型调得合不合规矩，那是 judging.py 的事。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from ledger_hand.ports import JsonSchema, ToolSpec


class ToolName(enum.Enum):
    """八个工具的名字；值就是告诉模型的那个名字。"""

    LIST_ASSETS = "list_assets"
    LIST_TRADES = "list_trades"
    GET_PERIOD_SUMMARY = "get_period_summary"
    GET_POSITIONS = "get_positions"
    PROPOSE_TRADE_ADD = "propose_trade_add"
    PROPOSE_TRADE_UPDATE = "propose_trade_update"
    PROPOSE_TRADE_DELETE = "propose_trade_delete"
    GET_PROPOSAL_STATUS = "get_proposal_status"


class ArgumentKind(enum.Enum):
    """模型填参数的仅有两种办法。"""

    CHOICE = "choice"
    """One of a fixed list of words."""
    COPIED = "copied"
    """A piece of what the user said, copied word for word."""


class Need(enum.Enum):
    """参数是必填还是可以不给。"""

    REQUIRED = "required"
    OPTIONAL = "optional"


@dataclass(frozen=True, kw_only=True)
class Argument:
    """一个工具的一个参数：名字、怎么填、什么意思、可选的清单。"""

    name: str
    kind: ArgumentKind
    description: str
    need: Need = Need.OPTIONAL
    choices: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (self.kind is ArgumentKind.CHOICE) != bool(self.choices):
            raise ValueError("a choice has its choices, and a copied argument has none")


@dataclass(frozen=True, kw_only=True)
class Tool:
    """一个工具：名字、做什么、带哪些参数。"""

    name: ToolName
    description: str
    arguments: tuple[Argument, ...] = ()

    def argument(self, name: str) -> Argument | None:
        """这个方法按名字找参数；工具没有这个名字的参数就返回 None。"""
        return next((argument for argument in self.arguments if argument.name == name), None)


SIDE_CHOICES = ("buy", "sell")
# 一笔买卖里能被改的那些部分。
FIELD_CHOICES = (
    "quantity",
    "price",
    "total",
    "quote_currency",
    "fee",
    "fee_currency",
    "time",
    "platform",
    "note",
    "side",
    "asset",
)
# 新值是数字的那几个部分；抄来的新值要当数字来核对。
NUMBER_FIELDS = frozenset({"quantity", "price", "total", "fee"})

_COPY = "Copy it word for word from the user's message; never convert or rewrite it."
_PERIOD = Argument(
    name="period",
    kind=ArgumentKind.COPIED,
    description=(
        "The time the user named, such as '10月6号' or 'last month', in the user's own "
        f"language: 'last week' stays 'last week', never '上周'. {_COPY}"
    ),
)
_ASSET = Argument(
    name="asset",
    kind=ArgumentKind.COPIED,
    description=f"The asset the user named, such as 'BTC'. {_COPY}",
)
_SIDE = Argument(
    name="side",
    kind=ArgumentKind.CHOICE,
    description="Buys or sells only, when the user said which.",
    choices=SIDE_CHOICES,
)
_TRADE = Argument(
    name="trade",
    kind=ArgumentKind.COPIED,
    description=(
        "Only when the user picks one of the trades just listed: the words they picked it "
        f"with, such as '第二笔'. {_COPY}"
    ),
)
_FIND_ONE = (_PERIOD, _ASSET, _SIDE, _TRADE)
_THE_PROGRAM_FINDS_IT = (
    "Call it straight away: the program finds the trade by the words you copy, and when more "
    "than one trade matches it shows them to the user and asks which one itself."
)

TOOLS = (
    Tool(
        name=ToolName.LIST_ASSETS,
        description="List the assets in the ledger: name, code, kind, whether it prices trades.",
    ),
    Tool(
        name=ToolName.LIST_TRADES,
        description=(
            "List trades already in the ledger, narrowed by time, asset and side. Use it to look "
            "trades up, and to find the trade before changing or deleting it."
        ),
        arguments=(_PERIOD, _ASSET, _SIDE),
    ),
    Tool(
        name=ToolName.GET_PERIOD_SUMMARY,
        description=(
            "Sums for a stretch of time: money spent on buys, money received from sells, fees, "
            "number of trades, realized profit or loss; one set for each currency."
        ),
        arguments=(_PERIOD, _ASSET),
    ),
    Tool(
        name=ToolName.GET_POSITIONS,
        description="What the user holds now: quantity, cost and unrealized profit or loss.",
    ),
    Tool(
        name=ToolName.PROPOSE_TRADE_ADD,
        description=(
            "The user's message tells of one or more trades that have ALREADY been filled, to "
            "record. The program reads the trades from the user's own words; give nothing. "
            "Nothing is written until the user confirms in the ledger."
        ),
    ),
    Tool(
        name=ToolName.PROPOSE_TRADE_UPDATE,
        description=(
            "Change one existing trade. Say which trade the same way as for list_trades, which "
            f"part to change, and the new value. {_THE_PROGRAM_FINDS_IT} Nothing is written "
            "until the user confirms."
        ),
        arguments=(
            *_FIND_ONE,
            Argument(
                name="field",
                kind=ArgumentKind.CHOICE,
                description="Which part of the trade to change.",
                need=Need.REQUIRED,
                choices=FIELD_CHOICES,
            ),
            Argument(
                name="new_value",
                kind=ArgumentKind.COPIED,
                description=f"The value the user wants it changed to. {_COPY}",
                need=Need.REQUIRED,
            ),
        ),
    ),
    Tool(
        name=ToolName.PROPOSE_TRADE_DELETE,
        description=(
            "Delete one existing trade. Say which trade the same way as for list_trades. "
            f"{_THE_PROGRAM_FINDS_IT} Nothing is deleted until the user confirms."
        ),
        arguments=_FIND_ONE,
    ),
    Tool(
        name=ToolName.GET_PROPOSAL_STATUS,
        description=(
            "Where the last proposal of this chat stands: pending, saved, rejected or void."
        ),
    ),
)

_BY_NAME = {tool.name.value: tool for tool in TOOLS}


def tool_named(name: str) -> Tool | None:
    """这个函数找模型叫 ``name`` 的那个工具；没有这个工具就返回 None。"""
    return _BY_NAME.get(name)


def _schema(tool: Tool) -> JsonSchema:
    properties: dict[str, object] = {}
    for argument in tool.arguments:
        described: dict[str, object] = {"type": "string", "description": argument.description}
        if argument.kind is ArgumentKind.CHOICE:
            described["enum"] = list(argument.choices)
        properties[argument.name] = described
    return {
        "type": "object",
        "properties": properties,
        "required": [arg.name for arg in tool.arguments if arg.need is Need.REQUIRED],
        "additionalProperties": False,
    }


def tool_specs() -> tuple[ToolSpec, ...]:
    """这个函数把八个工具整理成模型接口交给模型的样子。"""
    return tuple(
        ToolSpec(name=tool.name.value, description=tool.description, parameters=_schema(tool))
        for tool in TOOLS
    )
