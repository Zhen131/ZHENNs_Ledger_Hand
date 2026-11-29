"""这个文件管一件事：账本自己记的汇率。读它的行、挑一行、拿汇率和它比。

账本 dev 分支的 1b016ec 提交（2026-11-27）起，有个工具能列出账本记的汇率
（``list_exchange_rates``）：有用户手填的（"manual"），有账本在线取的（"online"）。
每行写成「1 base = rate quote」，两个方向都可能有行，所以这里从不假定方向。
也不把缺的汇率当 1。账本取的欧元汇率存成「1 USD = x EUR」，正好反过来。

用钱 P 付、买用钱 Q 定价的资产，汇率 C 是一个 P 值多少 Q（``cost_rate``）。
它要和账本的一行比，这一行由 ``pick`` 挑。规矩是：

- 只看 P 和 Q 之间的行；汇率读不成大于 0 的有限小数的，跳过并计数；
- 日期取 ``rateDate`` 前十个字符，不能晚于买卖的日期，最晚的赢；
- 同一天手填的赢过在线取的，再按列出的先后。

怎么比见 ``rate_gap``。这个文件不读账本，也不读时钟。
"""

from __future__ import annotations

import enum
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from ledger_hand.core.arithmetic import round_half_up, working_context

# 账本里列出汇率的那个工具（它在 dev 分支的 1b016ec 提交）。
RATE_TOOL = "list_exchange_rates"

# 账本没有汇率工具（老账本）时的失败代码，
# 用来和「这次问不到」的账本分开。
NO_RATE_TOOL = "NO_RATE_TOOL"

# 汇率早于买卖多少天，话里就说它隔得远。暂定 7，通常这么取，理由还没定。
# 它只改说的话，不改汇率标不标记。
LONG_AGO_DAYS = 7

# 话里写账本汇率时保留几位小数，和算出来的汇率一样。
_PLACES = 10
_MANUAL = "manual"


@dataclass(frozen=True, kw_only=True)
class RateRow:
    """账本汇率表的一行，照它列出的样子：「1 base = rate quote」。

    每个字段都照账本写的存着，汇率和日期是文字。
    举例：base EUR，quote USD，汇率 "1.08"，日期 "2026-11-20"，来源 "manual"，没有在线来源。
    """

    base_id: str
    base_code: str
    quote_id: str
    quote_code: str
    rate: str
    rate_date: str
    source: str
    online_source: str | None

    def as_listed(self) -> dict[str, str | None]:
        """这个方法给出八个字段，用账本自己的名字，和它列出时一样。"""
        return {
            "baseCurrencyAssetId": self.base_id,
            "baseCurrencyCode": self.base_code,
            "quoteCurrencyAssetId": self.quote_id,
            "quoteCurrencyCode": self.quote_code,
            "rate": self.rate,
            "rateDate": self.rate_date,
            "source": self.source,
            "onlineSourceId": self.online_source,
        }

    @property
    def by_hand(self) -> bool:
        """这个方法回答：这个汇率是不是用户手填的。"""
        return self.source == _MANUAL

    @property
    def where_from(self) -> str:
        """这个方法说汇率从哪儿来：「typed in by hand」（手填的），或者来源的名字。"""
        if self.by_hand:
            return "typed in by hand"
        return self.online_source or self.source


@dataclass(frozen=True, kw_only=True)
class RateRequest:
    """向账本要什么：两种钱之间的行，用账本的编号指明。

    ``last_day`` 是要的最晚日期（最晚那笔买卖的日期）。
    ``enough_day`` 是最早那笔买卖的日期：读到一行不晚于它，那一页就是最后一页。
    """

    currency_id: str
    other_id: str
    last_day: date
    enough_day: date


@dataclass(frozen=True, kw_only=True)
class RateList:
    """账本的行，按它列出的样子，新的在前；``today`` 是读的时候账本自己的今天。

    ``odd`` 是缺了八个字段之一而被跳过的行数。``more`` 是还有页没读。
    """

    today: date | None
    rows: tuple[RateRow, ...]
    odd: int = 0
    more: bool = False


def read_rate(text: str) -> Decimal | None:
    """这个函数把 ``text`` 读成大于 0 的有限小数；读不成就返回 ``None``。

    举例："1.08" → 答 1.08。"NaN"、"Infinity"、"0"、"-1"、"abc" → 答 None。
    """
    try:
        value = Decimal(text.strip())
    except (InvalidOperation, AttributeError):
        return None
    if not value.is_finite() or value <= 0:
        return None
    return value


def row_day(text: str) -> date | None:
    """这个函数把 ``text`` 的前十个字符读成日期；读不成就返回 ``None``。

    举例："2026-11-20" 和 "2026-11-20T10:00:00+01:00" 都答 2026 年 11 月 20 日。
    """
    head = text[:10]
    if len(head) != 10 or head[4] != "-" or head[7] != "-":
        return None
    try:
        return date.fromisoformat(head)
    except ValueError:
        return None


@dataclass(frozen=True, kw_only=True)
class PickedRate:
    """挑中的那一行读出来的样子：汇率、日期、方向。

    ``inverted`` 为真，表示这行是「1 Q = rate P」。
    ``converted`` 是把账本汇率换成「1 个 P 值多少 Q」后舍入出来给话里用的数
    （反过来的行用 1 ÷ 汇率）。
    举例：「1 USD = 0.925 EUR」对应用欧元付、买用美元定价的资产 → inverted，converted 1.0810810811。
    """

    row: RateRow
    rate: Decimal
    day: date
    inverted: bool
    converted: Decimal


def pick(
    rows: Sequence[RateRow], paid_id: str, own_id: str, day: date
) -> tuple[PickedRate | None, int]:
    """这个函数挑出 ``day`` 那天拿来比的行，并数有多少行因为汇率或日期读不出而被跳过。

    只看 ``paid_id`` 和 ``own_id`` 之间的行。没有合适的行（两种钱之间没有，
    或者只有更晚的）就返回 ``None``。
    """
    found: list[tuple[int, RateRow, Decimal, date, bool]] = []
    passed_over = 0
    for place, row in enumerate(rows):
        if (row.base_id, row.quote_id) == (paid_id, own_id):
            inverted = False
        elif (row.base_id, row.quote_id) == (own_id, paid_id):
            inverted = True
        else:
            continue
        rate = read_rate(row.rate)
        when = row_day(row.rate_date)
        if rate is None or when is None:
            passed_over += 1
            continue
        if when > day:
            continue
        found.append((place, row, rate, when, inverted))
    if not found:
        return None, passed_over
    # 日期最晚的在前；同一天手填的在前；再按列出的先后。
    place, row, rate, when, inverted = min(
        found, key=lambda one: (-one[3].toordinal(), not one[1].by_hand, one[0])
    )
    return PickedRate(
        row=row,
        rate=rate,
        day=when,
        inverted=inverted,
        converted=_converted(rate, inverted=inverted),
    ), passed_over


def _converted(rate: Decimal, *, inverted: bool) -> Decimal:
    context = working_context()
    value = context.divide(Decimal(1), rate) if inverted else rate
    rounded = round_half_up(value, _PLACES)
    normal = rounded.normalize(context=context)
    return normal.quantize(Decimal(1)) if normal == normal.to_integral_value() else normal


def rate_gap(rate: Decimal, picked: PickedRate) -> Decimal:
    """这个函数精确算出 ``rate`` 离账本汇率差多少，占账本汇率的几分之几，不舍入。

    举例：1.08 对「1 EUR = 1.30 USD」→ |1.08 ÷ 1.30 − 1|，约 0.169。
    举例：1.08 对「1 USD = 0.925 EUR」→ |1.08 × 0.925 − 1| = 0.001。
    反过来的行用乘法，和拿汇率去比 1 ÷ 汇率是一回事，但不用先把除法算出来。
    差超过设置里的比例（默认百分之十）算远，刚好等于不算。
    """
    context = working_context()
    if picked.inverted:
        ratio = context.multiply(rate, picked.rate)
    else:
        ratio = context.divide(rate, picked.rate)
    return abs(context.subtract(ratio, Decimal(1)))


def gap_in_a_hundred(gap: Decimal) -> Decimal:
    """这个函数把 ``gap`` 换成百分之几，四舍五入留一位小数。举例：0.16923 → 答 16.9。"""
    return round_half_up(working_context().multiply(gap, Decimal(100)), 1)


class LedgerRateOutcome(enum.Enum):
    """问账本要一笔买卖的汇率，最后怎么了。"""

    COMPARED = "compared with the ledger's exchange rate"
    OLDER_THAN_TRADE = (
        "the ledger's latest exchange rate is older than the last trade paid the same way, "
        "so that trade was compared with instead"
    )
    NONE_FITTING = "the ledger has no exchange rate between the two moneys up to that day"
    NOT_READ = "the ledger's exchange rates could not be read this time"
    REFUSED = "the ledger turned the question for its exchange rates down"
    NO_TOOL = "this ledger has no tool for exchange rates"


@dataclass(frozen=True, kw_only=True)
class LedgerRateNote:
    """一笔用别种钱付的买卖，拿账本的汇率去比，最后怎么了。

    ``day`` 是拿来比的日期，``day_said`` 是这笔买卖有没有说日期（``False`` 就是取了今天）。
    ``picked`` 是挑中的行，``gap`` 是汇率离它差多少（精确值）。
    ``far`` 是差得有没有超过 ``limit``（百分之几，比的时候用的设置）。
    这几项比过才有。
    ``days_apart`` 是这行比 ``day`` 早几天。
    ``passed_over`` 是两种钱之间汇率或日期读不出的行数。
    失败时 ``code`` 和 ``message`` 是账本或这个程序给的。
    ``why`` 是没有账本的话时，这个程序自己的说法。
    """

    outcome: LedgerRateOutcome
    day: date
    day_said: bool = True
    picked: PickedRate | None = None
    gap: Decimal | None = None
    far: bool = False
    limit: Decimal | None = None
    days_apart: int | None = None
    passed_over: int = 0
    code: str | None = None
    message: str | None = None
    why: str | None = None

    @property
    def long_ago(self) -> bool:
        """这个方法回答：拿来比的那一行，是不是比买卖早 ``LONG_AGO_DAYS`` 天或更多。"""
        return self.days_apart is not None and self.days_apart >= LONG_AGO_DAYS
