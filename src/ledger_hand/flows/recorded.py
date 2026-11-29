"""这个文件管一件事：说清助手记一笔买卖这一次怎么收场。里面全是不变的数据形状。

助手先把原话交给记账流程（``recording``），买卖都定下后作为一份提议送账本（``proposing``）。
这个文件只说结果是什么，给助手聊天、试跑脚本和以后的界面看，什么都不算。

- ``RecordEnding``：这次怎么收场：有个追问在等、提议送出去了，或者什么都没送以及为什么。
  ``STAGE_ENDINGS`` 给出流程每个在此收场的阶段对应的结局。
  ``SETTLED_STAGES`` 里的阶段不收场，接着去送提议。两边合起来点到每个阶段，有测试盯着。
- ``LeftOut``、``LeftOutTrade``：原话里没送出去的一笔买卖，以及为什么。
- ``Sent``：程序自己说账本收到了什么：账本收下的每笔买卖各一份提议。
- ``MarkedTrade``：程序对一笔送出的买卖留意到什么：格子上的标记和成交价对市场价的比较。
  收牌的账本在守卫之后随牌收到标记，不收牌的账本不给。
- ``Recorded``：以上全部合在一起。有结局和流程当时的进度。
  再加送出的买卖和各自的标记、没送的买卖。
  再加账本拒绝时的检查结果和失败原因。
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType

from ledger_hand.core.cost_rate import RateNote
from ledger_hand.core.marks import TradeMarks
from ledger_hand.core.price_check import PriceCheck
from ledger_hand.core.proposals import TradeCheck
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.flows.progress import Progress, Question, Stage
from ledger_hand.ports import LedgerError


class RecordEnding(enum.Enum):
    """这个枚举说的是：记用户这句话的这一次，是怎么收场的。"""

    ASKING = "asking"
    """某笔买卖有个追问，在等用户回答。"""
    SENT = "sent"
    """送出的买卖都在账本里等确认，每笔各是一份提议。"""
    PARTLY_SENT = "partly_sent"
    """送出的一部分买卖在账本里等确认；账本拒绝了其余的，
    每笔都有原因。"""
    LEDGER_REFUSED = "ledger_refused"
    """账本的检查把每笔买卖都拒绝了：账本里什么都没在等。"""
    MAYBE_SENT = "maybe_sent"
    """账本没及时回答：买卖可能已经在那里等了。不会重送；
    请用户去看账本的待确认清单。"""
    NOTHING_TO_SEND = "nothing_to_send"
    """每笔买卖都没送，每笔有各自的原因。"""
    NO_PRICING_MONEY = "no_pricing_money"
    """账本没有任何一种钱能给买卖定成交价，所以什么都记不了。"""
    CANCELLED = "cancelled"
    """用户放弃了正在记的买卖。"""
    STOPPED = "stopped"
    """原话说的只是账本不记的东西，比如挂着的单。"""
    NO_TRADE = "no_trade"
    """原话里没找到买卖。"""
    REFUSED = "refused"
    """原话没送给模型：空的、太长，或不是合法文字。"""
    MODEL_FAILED = "model_failed"
    """模型在判断或提取时失败了，或它的回答读不懂。"""
    LEDGER_FAILED = "ledger_failed"
    """账本问不了。"""


STAGE_ENDINGS: Mapping[Stage, RecordEnding] = MappingProxyType(
    {
        Stage.ASKING: RecordEnding.ASKING,
        Stage.CANCELLED: RecordEnding.CANCELLED,
        Stage.STOPPED: RecordEnding.STOPPED,
        Stage.NO_TRADE: RecordEnding.NO_TRADE,
        Stage.REFUSED: RecordEnding.REFUSED,
        Stage.FAILED: RecordEnding.MODEL_FAILED,
    }
)

SETTLED_STAGES = frozenset({Stage.REVIEWING, Stage.DONE})


class LeftOut(enum.Enum):
    """这个枚举说的是：原话里的一笔买卖为什么没送给账本。"""

    SKIPPED = "skipped"
    """用户说不要这一笔。"""
    CANNOT_RECORD = "cannot_record"
    """流程发现这一笔记不了，并说出了原因。"""
    DAY_ONLY = "day_only"
    """只说了哪一天，没说几点。现在没有路走到这里，
    这样的买卖只带日子送出。留着它，是为了
    说它的那句话和旧记录还能用。"""
    NOT_IN_LEDGER = "not_in_ledger"
    """它提到的资产，或它手续费的资产，不在账本里。"""
    MONEY_TRADED = "money_traded"
    """它买卖的东西本身就是账本里的钱：这是一笔兑换，
    助手不管。"""
    QUOTE_CANNOT_PRICE = "quote_cannot_price"
    """它定成交价用的钱，是账本不用来给买卖定成交价的那种。"""
    MONEY_NOT_IN_LEDGER = "money_not_in_ledger"
    """它定成交价用的钱（「欧元」）根本不在账本里。"""
    FEE_MONEY_NOT_IN_LEDGER = "fee_money_not_in_ledger"
    """它的手续费用的钱，根本不在账本里。"""
    QUANTITY_IN_OTHER_UNIT = "quantity_in_other_unit"
    """它的数量用了别的单位，不是买卖的那个资产
    （比如 ETH 写成「25U」）。"""
    SAME_CODE = "same_code"
    """账本里有不止一个资产用它说的代码，一个都不挑。"""
    NAME_NOT_IN_LEDGER = "name_not_in_ledger"
    """程序的公司名字表，把说的名字对到账本里没有的代码。"""


@dataclass(frozen=True, kw_only=True)
class LeftOutTrade:
    """这个类是一笔没送出去的买卖：编号（按说的顺序从 1 起）、原因和它提到的东西。

    ``code`` 是原因说的那个资产，没有就是空。
    ``reason`` 在记不了的买卖上，是流程自己的话。
    数量用了别的单位时，``quantity`` 是读出的数，``unit`` 是写在旁边的单位（「25」和「U」）。
    名字账本里没有时，``codes`` 是程序的表给它的代码，``reason`` 是原话里的名字（「特斯拉」）。
    """

    number: int
    why: LeftOut
    code: str | None = None
    reason: str | None = None
    quantity: Decimal | None = None
    unit: str | None = None
    codes: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Sent:
    """这个类是账本里在等的东西：账本收下的每笔买卖各一份提议，按说的顺序。"""

    proposals: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.proposals or not all(isinstance(one, str) for one in self.proposals):
            raise ValueError("what was sent holds at least one proposal's identifier")

    @property
    def trades(self) -> int:
        """账本里在等的买卖有几笔。"""
        return len(self.proposals)

    @property
    def proposal(self) -> str:
        """各份提议的标识，一个接一个，给要点名它们的话用。"""
        return ", ".join(self.proposals)


@dataclass(frozen=True, kw_only=True)
class MarkedTrade:
    """这个类是程序对一笔送出的买卖留意到什么：它的标记，和它的成交价检查。

    ``rate`` 说的是用另一种钱付的买卖后来怎么处理（``RateNote``）。
    里面有送出的汇率、按资产自己的钱说的成交价、拿什么去比的。别的买卖这里是 ``None``。
    """

    marks: TradeMarks
    price: PriceCheck
    rate: RateNote | None = None


@dataclass(frozen=True, kw_only=True)
class Recorded:
    """这个类是记这句话这一次怎么收场，加上它依据的全部东西。

    ``trades`` 是送出的买卖，作为牌，按说的顺序（留空的格子是 ``None``）。
    ``numbers`` 是每笔在原话里的编号。``checks`` 是账本对它们的检查，
    一笔一个，顺序相同：一份提议的标识，或账本拒绝的原因。
    ``marked`` 按同样顺序放每笔的标记和成交价比较的结果。
    ``missing_money`` 是账本缺的那种钱的代码，给要点名它的调用方用；
    记用户对助手说的话时，它是空的。
    """

    ending: RecordEnding
    progress: Progress
    trades: tuple[TradeCard, ...] = ()
    numbers: tuple[int, ...] = ()
    marked: tuple[MarkedTrade, ...] = ()
    left_out: tuple[LeftOutTrade, ...] = ()
    checks: tuple[TradeCheck, ...] = ()
    sent: Sent | None = None
    failure: LedgerError | None = None
    missing_money: str | None = None

    @property
    def question(self) -> Question | None:
        """在等用户回答的追问，有就返回。"""
        return self.progress.question if self.ending is RecordEnding.ASKING else None

    @property
    def well_ended(self) -> bool:
        """这次有没有照问的收场，或说清了为什么没有，且模型和账本都没失败。"""
        if self.ending in (RecordEnding.MODEL_FAILED, RecordEnding.LEDGER_FAILED):
            return False
        question = self.question
        return question is None or question.model_failure is None
