"""这个文件管一件事：一笔买卖长什么样。有可能带空的草稿，和填齐了的记录。

``TradeDraft`` 是还在拼的买卖，每一项都可以空。
它的数已经是精确的小数，时间已经是确定的 ``OccurredTime``，口语在这之前就换好了。
草稿还记着三个数里哪个是程序自己算的，这样算出来的值不会被当成用户说的。

``TradeRecord`` 是必填项都填了、通过了所有规矩的买卖。
只有 ``validation.check_draft`` 造得出它，造出来就不能改。

这个文件只写形状，和一个值要存在至少得满足的条件。买卖的规矩在 validation.py。
记录的编号、创建时间和导出格式，这里不管。

一笔买卖可以用一种钱付，买账本里用另一种钱定价的资产。
这时成交价和成交金额用付出去的钱，用户说的「一股 69.5 美元」单独存在 ``SaidPrice`` 里。
它绝不放进成交价、成交金额、数量和手续费（2026-11-26 定）。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from ledger_hand.core.zones import NOT_ZONE_NAMES as NOT_ZONE_NAMES
from ledger_hand.core.zones import zone_named


class Side(enum.Enum):
    """买入还是卖出；枚举的值是账本里对应的词。"""

    BUY = "buy"
    SELL = "sell"


class TimePrecision(enum.Enum):
    """买卖的时间知道到多细；枚举的值是账本里对应的词。"""

    DAY = "day"
    MINUTE = "minute"
    SECOND = "second"


class Amount(enum.Enum):
    """一笔买卖的三个数：数量、成交价、成交金额，知道任意两个就能算出第三个。

    成交金额是数量乘以成交价，不含手续费。
    举例：买 0.004 个 BTC，成交价 63250 → 成交金额 253。
    """

    QUANTITY = "quantity"
    PRICE = "price"
    TOTAL = "total"


@dataclass(frozen=True)
class OccurredTime:
    """一笔买卖发生的时间，用它记下时所用的时区。

    ``value`` 在精度是「天」时是 ``date``，精度是「分」或「秒」时是带偏移的 ``datetime``。
    ``time_zone`` 是 IANA 时区名，如 ``Europe/Budapest``。

    时刻一律换成普通的固定偏移再存，不管它原来带的是哪种时区对象。
    原因：Python 比较共用同一个时区对象的两个时刻，只看墙上时间。
    拨回时钟那一小时出现两次，这样比会把两次弄混。固定偏移就总是按真正的时刻比和减。

    什么时候出错：时区名不对、精度和值的种类对不上，抛 ValueError。
    时刻带了比精度更细的部分，或者偏移不是那个时区那一刻的偏移，也抛 ValueError。
    值不是日期，抛 TypeError。
    """

    value: date | datetime
    precision: TimePrecision
    time_zone: str

    def __post_init__(self) -> None:
        zone = zone_named(self.time_zone)
        if not isinstance(self.value, date):
            raise TypeError(f"a time must be a date or a datetime, not {self.value!r}")
        if self.precision is TimePrecision.DAY:
            if isinstance(self.value, datetime):
                raise ValueError("day precision holds a date, not a moment")
        elif isinstance(self.value, datetime):
            _require_nothing_finer(self.value, self.precision)
            object.__setattr__(self, "value", _with_fixed_offset(self.value, zone))
        else:
            raise ValueError(f"{self.precision.value} precision holds a moment, not a bare date")

    @property
    def calendar_date(self) -> date:
        """这个方法给出买卖那一天，按买卖自己时区的墙上时钟算。"""
        return self.value.date() if isinstance(self.value, datetime) else self.value

    def is_in_the_future(self, now: datetime, grace: timedelta) -> bool:
        """这个方法回答：从 ``now`` 看，这个时间是不是在将来。

        时刻比 ``now`` 晚了超过 ``grace`` 才算将来。
        举例：现在 11:50，grace 5 分钟，时刻 12:00 → 答 True；时刻 11:54 → 答 False。
        天，则晚于这个时间自己时区的今天才算将来，``grace`` 不起作用。

        什么时候出错：``now`` 没带时区偏移，抛 ValueError。
        """
        if now.utcoffset() is None:
            raise ValueError("the current moment must carry a time zone offset")
        if isinstance(self.value, datetime):
            # 换成 UTC 再比，这样加 grace 挪的是真正的时刻，不是墙上时钟。
            return self.value > now.astimezone(timezone.utc) + grace
        return self.value > now.astimezone(zone_named(self.time_zone)).date()


def _with_fixed_offset(moment: datetime, zone: ZoneInfo) -> datetime:
    """这个函数把同一个墙上时间和偏移，换成固定偏移存；时区对不上就拒绝。"""
    offset = moment.utcoffset()
    if offset is None:
        raise ValueError("a moment needs a time zone offset")
    # 经过 UTC 绕一圈再回来。时区跳过的墙上时间，或者别的时区的偏移，
    # 回来时偏移就和进去时不一样。
    if moment.astimezone(timezone.utc).astimezone(zone).utcoffset() != offset:
        raise ValueError(f"the offset of {moment.isoformat()} is not that of {zone.key} then")
    return moment.replace(tzinfo=timezone(offset), fold=0)


def _require_nothing_finer(moment: datetime, precision: TimePrecision) -> None:
    finer = moment.microsecond or (precision is TimePrecision.MINUTE and moment.second)
    if finer:
        raise ValueError(f"{moment.isoformat()} is finer than {precision.value} precision")


class Inferred(enum.Enum):
    """程序猜的钱：用户只说了含糊的词（比如「美金」），程序替他猜了是哪种钱。

    猜的是这个资产在账本里最近一笔买卖用的钱，并且会告诉用户这是猜的。
    """

    QUOTE = "the money the trade is priced in"
    FEE_COIN = "the money the fee was taken in"


@dataclass(frozen=True, kw_only=True)
class InferredFrom:
    """猜出来的那种钱是取自账本的哪一笔买卖。

    ``trade_id`` 是那笔买卖在账本里的编号，``occurred`` 是它的时间，
    ``money`` 是它用的钱的代码，``asset`` 是它的资产的代码。
    举例：2026-08-03 买 ETH 的 "trade-7"，用 USDT 定价。

    ``own_money`` 是账本里记的资产自己的钱。
    最近一笔用的钱既不是 USDT 也不是美元时，猜的就是它（产品负责人 2026-11-27 就「美金」定的）。
    猜的是最近一笔的钱，它就是 ``None``。
    举例：KO 最近一笔是用欧元买的，KO 用美元定价 → ``money`` 是 EUR，``own_money`` 是 USD。
    """

    trade_id: str
    occurred: datetime
    money: str
    asset: str
    own_money: str | None = None

    @property
    def guessed(self) -> str:
        """这个方法给出猜的那种钱：取了资产自己的钱就是它，否则是最近一笔的钱。"""
        return self.own_money if self.own_money is not None else self.money


@dataclass(frozen=True, kw_only=True)
class MoneysSaid:
    """一行里每个数旁边写的那个钱的词，照用户说的样子；没写就是 ``None``。

    提取这一步把它们放在草稿旁边（``Extracted.moneys_said``）。
    只在用账本清单做的表、并且总数点了钱时才有。
    记录的流程靠它认出用一种钱付、买用另一种钱定价的资产。
    举例：用户说 "花了128欧元买了2股KO，一股69.5美元，换汇费0.19欧元"。
    这时成交价的词是 "美元"，总数和手续费的词都是 "欧元"。
    """

    price: str | None = None
    total: str | None = None
    fee: str | None = None


@dataclass(frozen=True, kw_only=True)
class SaidPrice:
    """用户用资产自己的钱说的每个单位的成交价，用在用另一种钱付的买卖里。

    ``amount`` 是这个价，``money`` 是资产自己的钱的代码，``paid`` 是付出去的钱的代码。
    ``guessed_from`` 是含糊的词（"美金"）取自账本的哪笔买卖；用户明说了钱就是 ``None``。
    ``dropped`` 是用户用付出去的钱说的成交价，没有采用，因为成交价永远是总数除以数量。
    举例：KO 每股 69.5 美元，用欧元付。

    什么时候出错：``amount`` 不是有限的精确小数，抛 TypeError。
    ``amount`` 不大于 0，或者 ``money`` 和 ``paid`` 相同，抛 ValueError。
    """

    amount: Decimal
    money: str
    paid: str
    guessed_from: InferredFrom | None = None
    dropped: Decimal | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Decimal) or not self.amount.is_finite():
            raise TypeError("a price said is an exact, finite decimal")
        if self.amount <= 0:
            raise ValueError("a price said is above 0")
        if self.money == self.paid:
            raise ValueError("a price said apart is in a money other than the one paid")


def _require_guess_and_source(inferred: frozenset[Inferred], source: InferredFrom | None) -> None:
    """猜的钱和它取自的那笔买卖必须同时有，或同时没有。"""
    if bool(inferred) != (source is not None):
        raise ValueError("a guessed money and the trade it came from go together")


_NUMBER_FIELDS = ("quantity", "price", "total", "fee")


class PickedBy(enum.Enum):
    """程序按什么认出一个资产的名字（不是模型认的时候）。

    枚举的值就是话本身，写在牌上的原因里用。
    """

    TABLE = "the program's table of common company names"
    ANSWER = "your answer"


@dataclass(frozen=True, kw_only=True)
class PickedFrom:
    """程序是从哪里取到一个名字对应的资产的（不是模型对上的时候）。

    ``by`` 说是怎么取的。``day`` 是用户回答的那一天，只有记下的回答才有，表给的是 ``None``。
    举例："小可" 被当成 KO，取自 2026-11-20 那天用户的回答。

    什么时候出错：回答有日期、表没有日期，对不上就抛 ValueError。
    """

    by: PickedBy
    day: date | None = None

    def __post_init__(self) -> None:
        if (self.by is PickedBy.ANSWER) != (self.day is not None):
            raise ValueError("an answer remembered has its day, and only an answer has one")


@dataclass(frozen=True, kw_only=True)
class TradeDraft:
    """可能还有空项的一笔买卖。

    ``coin``、``quote`` 和 ``fee_coin`` 存的是用户说的原样的词，
    检查草稿时，资产表才把它们换成符号和代码。
    ``quote`` 是用户说的成交价所用的钱的词，没说就是 ``None``。
    ``derived`` 是程序算出来填上的那几个数。
    ``picked`` 是用户对资产说的原话。
    模型从账本清单里把它对上了 ``coin``（"微软" 对 MSFT），它才有值。
    程序用公司名表或用户以前的回答对上了，它也有值（记录里会写是哪种）。
    没有这种情况就是 ``None``。

    什么时候出错：数不是精确小数抛 TypeError，不是有限数抛 ValueError。
    猜的钱和它取自的买卖没有同时有，也抛 ValueError。
    """

    side: Side | None = None
    coin: str | None = None
    quantity: Decimal | None = None
    price: Decimal | None = None
    total: Decimal | None = None
    quote: str | None = None
    fee: Decimal | None = None
    fee_coin: str | None = None
    occurred: OccurredTime | None = None
    platform: str | None = None
    note: str | None = None
    raw_text: str | None = None
    derived: frozenset[Amount] = frozenset()
    inferred: frozenset[Inferred] = frozenset()
    inferred_from: InferredFrom | None = None
    picked: str | None = None

    def __post_init__(self) -> None:
        _require_guess_and_source(self.inferred, self.inferred_from)
        for name in _NUMBER_FIELDS:
            number = getattr(self, name)
            if number is None:
                continue
            if not isinstance(number, Decimal):
                raise TypeError(f"{name} must be an exact decimal, not {type(number).__name__}")
            if not number.is_finite():
                raise ValueError(f"{name} must be a finite number, not {number}")

    def stated(self, amount: Amount) -> Decimal | None:
        """这个方法给出用户说出口的那个数；空着，或者是程序算的，就返回 ``None``。"""
        if amount in self.derived:
            return None
        values = {
            Amount.QUANTITY: self.quantity,
            Amount.PRICE: self.price,
            Amount.TOTAL: self.total,
        }
        return values[amount]


@dataclass(frozen=True, kw_only=True)
class TradeRecord:
    """一笔填齐了、通过所有规矩的买卖，不能再改。

    ``coin`` 是账本符号。``quote`` 是成交价所用的钱的代码，必须是资产表允许用来定价的钱。
    它没有默认值，所以每条记录都说明它。``fee_coin`` 是账本符号或某种钱的代码。
    ``derived`` 是程序从另外两个数算出来的那一个，用户三个都给了就是 ``None``。
    ``inferred``、``inferred_from``、``picked`` 照草稿原样带过来。
    ``picked_from`` 说程序是从哪里取到 ``picked`` 对应的资产的（不是模型对上的时候）。
    可能是公司名表，或用户以前的回答，由记录的流程填入。
    ``said_price`` 是用另一种钱付的买卖里，用资产自己的钱说的成交价，也由记录的流程填入。

    什么时候出错：猜的钱和它取自的买卖没有同时有，抛 ValueError。
    """

    side: Side
    coin: str
    quantity: Decimal
    price: Decimal
    total: Decimal
    quote: str
    derived: Amount | None
    fee: Decimal
    fee_coin: str
    occurred: OccurredTime
    raw_text: str
    platform: str | None = None
    note: str | None = None
    inferred: frozenset[Inferred] = frozenset()
    inferred_from: InferredFrom | None = None
    picked: str | None = None
    picked_from: PickedFrom | None = None
    said_price: SaidPrice | None = None

    def __post_init__(self) -> None:
        _require_guess_and_source(self.inferred, self.inferred_from)
