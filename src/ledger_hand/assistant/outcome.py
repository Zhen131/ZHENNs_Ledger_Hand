"""这个文件管一件事：助手一轮聊天是怎么走的，记成不会再改的值。

从大到小，这里有这几个类：
- TurnResult：一轮的结果。含助手最后的话、为什么结束、每一步、交给下一轮的聊天。
- Step：模型的一次回答，含文字和按顺序排的调用。
- TakenCall、RefusedCall、NotRunCall：一次调用，分别是收下、判错、没执行。
- Chat：到现在为止的整场聊天，下一轮整个交给它。
- Ending：这一轮为什么结束。

TWO_MISSTEPS_REPLY 和 STEP_LIMIT_REPLY 是程序叫停模型时说的话。
这个文件不管一轮怎么跑，那是 flows/assisting.py 的事。
没有特别的决定。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from ledger_hand.assistant.explanation import Withheld
from ledger_hand.assistant.judging import Misstep
from ledger_hand.assistant.lookups import Lookup
from ledger_hand.assistant.tools import ToolName
from ledger_hand.ports import ChatItem, LedgerError, Message, ModelError, Role, ToolCall

TWO_MISSTEPS_REPLY = (
    "Sorry, I could not do that: I went wrong twice in a row. Please say it another way."
)
STEP_LIMIT_REPLY = (
    "Sorry, I could not finish that within the steps allowed. Please say it another way."
)


class Ending(enum.Enum):
    """这一轮为什么结束。

    - ANSWERED：模型写完了回答。
    - STEP_LIMIT：模型问满了一轮允许的次数，还没答。
    - TWO_MISSTEPS：模型连续错了两步。
    - MODEL_FAILED：问不了模型。
    - LEDGER_FAILED：连不上账本，或出了模型修不好的错。
    - RECORDING：模型选了记账，之后由程序接着读用户的原话。
    - EDITING：模型选了改或删一笔，之后由程序接手。
    - ANSWERED_BY_PROGRAM：程序自己答了用户，没问账本。
      比如读不懂的时间，或账本里没有的资产。
    """

    ANSWERED = "answered"
    """The model wrote its answer."""
    STEP_LIMIT = "step_limit"
    """The model was asked as often as one turn allows, and had still not answered."""
    TWO_MISSTEPS = "two_missteps"
    """The model went wrong two steps in a row."""
    MODEL_FAILED = "model_failed"
    """The model could not be asked."""
    LEDGER_FAILED = "ledger_failed"
    """The ledger could not be reached, or failed in a way the model cannot mend."""
    RECORDING = "recording"
    """The model chose to record a trade; the program takes what the user said on from there."""
    EDITING = "editing"
    """The model chose to change or delete a trade; the program takes it on from there."""
    ANSWERED_BY_PROGRAM = "answered_by_program"
    """The program told the user something itself and asked the ledger nothing: a time it
    cannot read, or an asset the ledger does not have."""


@dataclass(frozen=True, kw_only=True)
class Chat:
    """这个类是到现在为止的整场聊天，和聊天里提过的提议，旧的在前。

    proposals 的每一项是发出的一次提议：它在账本里留下的待确认提议的编号，
    每笔买卖一个。
    """

    items: tuple[ChatItem, ...] = ()
    proposals: tuple[tuple[str, ...], ...] = ()

    @property
    def user_said(self) -> tuple[str, ...]:
        """这个属性按顺序给出用户在聊天里说过的每一句话。"""
        return tuple(
            item.content
            for item in self.items
            if isinstance(item, Message) and item.role is Role.USER
        )


@dataclass(frozen=True, kw_only=True)
class TakenCall:
    """这个类是一次被收下的调用。

    call 是模型原样的调用，tool 是它叫的工具，result 是回给模型的话。
    dropped 是没读就丢掉的参数的名字，只有不带参数的工具才有。
    lookup 是读账本的工具查到的东西，别的工具是 None。
    """

    call: ToolCall
    tool: ToolName
    result: str
    dropped: tuple[str, ...] = ()
    lookup: Lookup | None = None


@dataclass(frozen=True, kw_only=True)
class RefusedCall:
    """这个类是一次判错的调用：调用本身、错在哪、回给模型的话。"""

    call: ToolCall
    misstep: Misstep
    result: str


@dataclass(frozen=True, kw_only=True)
class NotRunCall:
    """这个类是一次没执行的调用，加上回给模型的话。

    没执行是因为这一步转去了记账或改账，或者程序已经在这一步里答了用户。
    """

    call: ToolCall
    result: str


@dataclass(frozen=True, kw_only=True)
class Step:
    """这个类是模型的一次回答：文字，加按顺序排的调用，每个调用是收下或判错。"""

    text: str
    calls: tuple[TakenCall | RefusedCall | NotRunCall, ...]

    @property
    def wrong(self) -> bool:
        """这个属性问这一步里有没有判错的调用。"""
        return any(isinstance(call, RefusedCall) for call in self.calls)


@dataclass(frozen=True, kw_only=True)
class TurnResult:
    """这个类是一轮的结果：最后一句话、为什么结束、各步、聊天、失败。

    withheld 说明模型最后的话为什么让位给了程序的话，没让位就是 None。
    让位时，那一步仍留着模型的原话，备查。
    """

    reply: str
    ending: Ending
    steps: tuple[Step, ...]
    chat: Chat
    failure: ModelError | LedgerError | None = None
    withheld: Withheld | None = None

    @property
    def lookups(self) -> tuple[Lookup, ...]:
        """这个属性按顺序给出这一轮每个读工具查到的东西。"""
        return tuple(
            call.lookup
            for step in self.steps
            for call in step.calls
            if isinstance(call, TakenCall) and call.lookup is not None
        )
