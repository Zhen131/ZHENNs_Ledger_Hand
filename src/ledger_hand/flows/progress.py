"""这个文件管一件事：说明记账走到哪一步的整份状态长什么样。这个状态是一个不会变的值。

Progress 装着命令行或界面要显示的一切，它们不用自己再去算。
它的属性回答下一步能做什么：能不能删买卖，能不能保存，能不能整段放弃。
还回答是不是每笔买卖都定下来了，这段话是不是已经结束。

这个文件只写出各种状态的形状，不生成它们。
生成 Progress 的只有 recording，以及从截图开始记账的 screenshot。
没有特别的决定。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from ledger_hand.asking.question_text import Writer
from ledger_hand.core.assets import AssetTable
from ledger_hand.core.book import EarlierSave
from ledger_hand.core.card_record import CardRecord
from ledger_hand.core.followup import (
    AskCell,
    AskSaidPrice,
    AskWhichCell,
    Cell,
    ConfirmCoin,
    Problem,
)
from ledger_hand.core.other_zone import other_zone_words, own_zone_names
from ledger_hand.core.stock_names import NameOutcome
from ledger_hand.core.trade import MoneysSaid, OccurredTime, SaidPrice, TradeDraft, TradeRecord
from ledger_hand.extraction.asset_picking import AssetPick
from ledger_hand.extraction.extractor import DEFAULT_ASKS_AGAIN, PassageProblem
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.screening import Report
from ledger_hand.flows.last_money import LastMoney
from ledger_hand.ports import ModelError, ModelErrorKind, ModelParameters, ReplyRecord

type Asked = AskCell | ConfirmCoin | AskWhichCell | AskSaidPrice


class Stage(enum.Enum):
    """这段话现在走到哪个阶段，枚举的值就是那句话。"""

    REFUSED = "the passage was not sent: it is empty, too long or not valid text"
    STOPPED = "the passage reports only things the ledger does not record"
    NO_TRADE = "no trade was found in the passage"
    FAILED = "the model failed, or its replies could not be read; nothing is kept"
    ASKING = "a question is waiting for its answer"
    REVIEWING = "every trade is settled; a trade may be removed, or the passage dropped"
    CANCELLED = "the whole passage was dropped; nothing is kept"
    DONE = "the records are final"


# 到了这些阶段，就不会再有变化。
_OVER = frozenset(
    {Stage.REFUSED, Stage.STOPPED, Stage.NO_TRADE, Stage.FAILED, Stage.CANCELLED, Stage.DONE}
)


class TradeStatus(enum.Enum):
    """一笔买卖的结局。"""

    OPEN = "still being asked about"
    RECORDED = "complete"
    SKIPPED = "left out"
    CANNOT_RECORD = "cannot be recorded"
    UNFINISHED = "to be sent as a card, cells not said or wrong left empty and marked"


class Step(enum.Enum):
    """一次调用模型是为了做什么。"""

    READING = "reading the screenshot"
    SCREENING = "judging the passage"
    EXTRACTION = "extracting the trades"
    QUESTION = "wording a question"
    ANSWER = "reading an answer"
    ASSET_PICK = "picking the asset from the ledger's list"


# 抽取提出的问题里，属于「要记在心里」的提醒，而不是留空后由追问去问的格。
REMINDER_KINDS = frozenset(
    {
        IssueKind.NUMBER_CAUTION,
        IssueKind.TIME_CAUTION,
        IssueKind.UNIT_NOT_THE_COIN,
        IssueKind.UNIT_NOT_THE_PRICE_CURRENCY,
        IssueKind.UNIT_NOT_THE_FEE_CURRENCY,
        IssueKind.UNIT_NAMES_SEVERAL,
        IssueKind.EMPTY_ROW,
        IssueKind.SAME_AS_ANOTHER,
        IssueKind.NUMBERS_LEFT_OVER,
    }
)


@dataclass(frozen=True)
class Tuning:
    """这个类说怎么调用模型：写追问用的参数，和模型回答读不出来时再问几次。

    question_parameters 是 None 就用插头的默认值。
    判断一段话、抽取、读回答，永远用插头的默认值。
    asks_again 是回答不合表时再问模型几次，默认 1 次，最多 5 次。
    """

    question_parameters: ModelParameters | None = None
    asks_again: int = DEFAULT_ASKS_AGAIN


DEFAULT_TUNING = Tuning()


@dataclass(frozen=True)
class Setting:
    """这个类放一段话的每一步共用的东西。

    now 和 zone 是这段话开始时给的当前时刻和时区。
    assets 是资产表，带着本次运行里人确认过的所有币。
    unfinished 表示账本收有空格的买卖，助手在账本支持时这样用。
    这时只问资产和买卖方向，别的空格都做成牌。
    """

    now: datetime
    zone: str
    assets: AssetTable
    tuning: Tuning = DEFAULT_TUNING
    unfinished: bool = False


@dataclass(frozen=True)
class TradeState:
    """一笔买卖：现在的草稿，以及它的结局。

    记录完整时有 record。reason 说明为什么不能记。
    买卖要做成牌送出（UNFINISHED）时有 card，里面有空着或标了记号的格。
    """

    draft: TradeDraft
    status: TradeStatus
    record: TradeRecord | None = None
    reason: Problem | None = None
    card: CardRecord | None = None


@dataclass(frozen=True)
class Question:
    """等着回答的那道追问。

    trade 是它问的那笔买卖的位置，从 0 数起。
    label（哪一笔、哪一格）和 notes（原话、有疑问的值、能怎么答）是程序写的。
    sentence 是模型写的。模型的句子不能用时是程序的，由 writer 说明是谁写的。
    choices 是让人选的答案。candidates 是这些答案背后的两个时刻，问时间时才有。
    again 说明为什么同一道题又问一遍。
    model_failure 是模型出错的类型。上一个回答读不出，是因为没法请模型去读时才有，否则是 None。
    """

    trade: int
    asked: Asked
    label: str
    sentence: str
    writer: Writer
    notes: tuple[str, ...] = ()
    choices: tuple[str, ...] = ()
    candidates: tuple[OccurredTime, ...] = ()
    again: str | None = None
    model_failure: ModelErrorKind | None = None

    @property
    def text(self) -> str:
        """这个属性返回显示出来的那句话：标签加上句子。"""
        return f"{self.label} {self.sentence}"


@dataclass(frozen=True)
class Failure:
    """没法继续的原因：哪一步，以及模型的错或它的回复的毛病。"""

    step: Step
    error: ModelError | None
    problems: tuple[str, ...] = ()


@dataclass(frozen=True)
class Call:
    """一次调用模型，以及它是为了做什么。"""

    step: Step
    record: ReplyRecord


@dataclass(frozen=True, kw_only=True)
class MoneyClash:
    """这个类表示一个回答里的钱和买卖原来的钱不一样，这时要问人是哪种钱。

    trade 是买卖的位置，从 0 数起。
    cell 是答的那一格（价、成交金额或手续费），value 是那个数，还没填进去。
    said 是回答里说的钱词，said_code 是它指的钱。
    before 是买卖（或手续费）原来的钱，guessed 说明原来的钱是不是程序猜的。
    举例：花了「30 USDT」，后来价格回答成「2400美元」→ before 是 USDT，said_code 是 USD。
    """

    trade: int
    cell: Cell
    value: Decimal
    said: str
    said_code: str
    before: str
    guessed: bool


@dataclass(frozen=True)
class Progress:
    """这个类是一段话记账走到哪一步的整份状态。它不会变，每走一步给出一个新的。

    阶段、每笔买卖的草稿和结局、等着回答的追问，都在里面。
    还有为什么停下、被放到一边的东西，和抽取留下的提醒。
    传了小账时，还有这段话以前的保存。
    模型出错时，有为什么没法继续。再加用了哪些提示词版本，和每次调用模型的记录。
    它的属性说明下一步能做什么。每个字段的含义见下面各组字段上方的注释。
    """

    # stage 是现在的阶段，passage 是送进来的那段话，setting 是各步共用的设置。
    stage: Stage
    passage: str
    setting: Setting
    trades: tuple[TradeState, ...] = ()
    question: Question | None = None
    # stopped 是这段话只报告了账本不记的事时，那些事。
    # set_aside 是同样的事，但话里还有买卖时放在这里。
    # issues 是抽取提出的全部问题，reminders 是其中要记在心里的。
    stopped: tuple[Report, ...] = ()
    set_aside: tuple[Report, ...] = ()
    issues: tuple[Issue, ...] = ()
    refused: PassageProblem | None = None
    failure: Failure | None = None
    # note 说明全都定下来之后给的回答为什么没法用。
    # prompts 记每一步用的提示词版本，按第一次用的顺序。
    note: str | None = None
    prompts: tuple[tuple[Step, str], ...] = ()
    calls: tuple[Call, ...] = ()
    # seen_before 是这段话以前的保存，最旧的在前。
    # 差别只在空格或字符宽窄的话也算。只在传了小账时才有，而且只是提醒，不拦着。
    seen_before: tuple[EarlierSave, ...] = ()
    # raw_text 是人原样说的话。passage 是从它整理出来的时候才有（助手的做法）。
    # passage 就是原话本身时（Record 页、截图）是 None。
    # 每份草稿自己的 raw_text 放整理后的话。送给账本的买卖有 raw_text 就带它。
    raw_text: str | None = None
    # picks 是一开始交给模型、从账本列表里选资产的每个名字的结果，按第一次遇到的顺序。
    # names 是程序按人以前的回答和公司名表查的每个名字的结果（stock_names.find_name）。
    picks: tuple[AssetPick, ...] = ()
    names: tuple[NameOutcome, ...] = ()
    # last_moneys 按资产代码存账本说的每个资产最后一笔买卖，一段话里一个资产只问一次。
    # clash 是回答里的钱和买卖的不一样、正在问人是哪种钱时的那个冲突，否则是 None。
    last_moneys: tuple[tuple[str, LastMoney], ...] = ()
    clash: MoneyClash | None = None
    # totals_from_units 存数量用钱说、被当成成交金额的买卖位置和原话。
    totals_from_units: tuple[tuple[int, str], ...] = ()
    # moneys_said 按顺序存每笔买卖的数是带着哪些钱词写的（MoneysSaid），都没有就是空。
    # said_prices 按买卖位置存「用另一种钱付的买卖」里，用资产自己的钱说的一个单位的价。
    moneys_said: tuple[MoneysSaid | None, ...] = ()
    said_prices: tuple[tuple[int, SaidPrice], ...] = ()
    # fees_said_none 按买卖位置存人说「没有手续费」的原话，账本收牌时手续费就按 0 记。
    # 这时手续费和它的钱标成「假设」，带着这些原话（marks.no_fee_marks）。没有就是空。
    fees_said_none: tuple[tuple[int, str], ...] = ()

    @property
    def records(self) -> tuple[TradeRecord, ...]:
        """这个属性返回已经完整的买卖，按话里的顺序。整段话被放弃后一笔也没有。"""
        if self.stage is Stage.CANCELLED:
            return ()
        return tuple(
            trade.record
            for trade in self.trades
            if trade.status is TradeStatus.RECORDED and trade.record is not None
        )

    @property
    def reminders(self) -> tuple[Issue, ...]:
        """这个属性返回抽取留下、要记在心里的问题：小心的数、单位、被去掉的行、多出来的数。"""
        return tuple(issue for issue in self.issues if issue.kind in REMINDER_KINDS)

    @property
    def settled(self) -> bool:
        """这个属性判断是不是每笔买卖都定下来了，也就是没有追问在等回答。"""
        return self.stage is not Stage.ASKING

    @property
    def over(self) -> bool:
        """这个属性判断这段话是不是已经结束，不会再有变化。"""
        return self.stage in _OVER

    @property
    def can_remove(self) -> bool:
        """这个属性判断现在能不能去掉一笔已记录的买卖，去掉后算作跳过。"""
        return self.stage is Stage.REVIEWING and bool(self.records)

    @property
    def can_cancel(self) -> bool:
        """这个属性判断现在能不能放弃整段话。"""
        return self.stage in (Stage.ASKING, Stage.REVIEWING)

    @property
    def removable(self) -> tuple[int, ...]:
        """这个属性返回现在能去掉的买卖的编号，从 1 数起，按话里的顺序。

        举例：第 1、3 笔已记录，第 2 笔跳过 → 答 (1, 3)。现在不能去掉就答空。
        """
        if not self.can_remove:
            return ()
        return tuple(
            number
            for number, trade in enumerate(self.trades, start=1)
            if trade.status is TradeStatus.RECORDED and trade.record is not None
        )

    @property
    def can_save(self) -> bool:
        """这个属性判断现在能不能把记录定稿并保存：全都定下来了，而且至少有一条记录。"""
        return self.stage is Stage.REVIEWING and bool(self.records)

    @property
    def other_zone(self) -> str | None:
        """这个属性返回人点名的、不同于设置时区的另一个时区，按人说的原样，没有就是 None。

        从人的原话读出（有 raw_text 就用它，否则用 passage），读法在 core/other_zone.py。
        账本自己的拉丁文名字，取 Setting.now 那一年的。
        话里有时间的每一笔买卖，都会标上这个时区。
        2026-11-27 定：分不出这个时区是对哪一笔说的，所以全标。
        以后的回答不读，也不存在这里。
        """
        said = self.raw_text if self.raw_text is not None else self.passage
        zone = self.setting.zone
        return other_zone_words(said, zone, own_zone_names(zone, self.setting.now.year))
