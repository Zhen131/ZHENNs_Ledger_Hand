"""这个文件管一件事：账本的工具交回、收进的东西的形状。有资产、买卖、合计和持仓。

这些形状是账本接口（``ports.LedgerPort``）用的。它们带时刻和精确的数目，所以放在 core 里，
ports 文件只引用名字。这里不读账本，不算数，不读时钟，由接口后面的人去填。
形状照账本的 assistant-link 真正交回来的样子（账本的 ``assistant-link/README.md``，
样例在 ``tests/ledger/samples/``，2026-11-25）。

两种钱从不加在一起：合计和持仓永远只给一种钱，钱名写在旁边。
数目都是精确的十进制小数，不用浮点数，每个时刻都带时区偏移。
只知道日期的买卖，存的是那天的 00:00，并且明说（``date_only``），永远不能显示成午夜。

每个类管什么，写在类自己的说明里。
这个文件不管怎么向账本要这些东西，那是接口后面的人的事。没有特别的决定。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ledger_hand.core.trade import Side


class AssetKind(enum.Enum):
    """一个资产是什么种类。"""

    CRYPTO = "crypto"
    STOCK = "stock"
    CASH = "cash"
    """平常说的钱，或者代表它的币，比如 USD 或 USDT。"""


class Pricing(enum.Enum):
    """一个资产能不能当买卖定价用的钱。"""

    CAN_PRICE = "can_price"
    CANNOT_PRICE = "cannot_price"


def _require_text(name: str, value: object) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} is text that is not blank, not {value!r}")


def _require_text_or_none(name: str, value: object) -> None:
    if value is not None:
        _require_text(name, value)


def _require_moment(name: str, value: object) -> None:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} is a datetime, not {type(value).__name__}")
    if value.utcoffset() is None:
        raise ValueError(f"{name} must carry an offset")


def _require_day(name: str, value: object) -> None:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise TypeError(f"{name} is a date, not {type(value).__name__}")


def _require_amount(name: str, value: object) -> None:
    """这个函数只收有限的、精确的十进制小数，0 或以上，别的都拒绝。"""
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} is an exact decimal, not {type(value).__name__}")
    if not value.is_finite() or value < 0:
        raise ValueError(f"{name} must be a finite amount, 0 or more, not {value}")


def _require_signed(name: str, value: object) -> None:
    """这个函数只收有限的、精确的十进制小数，盈亏可以小于 0。"""
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} is an exact decimal, not {type(value).__name__}")
    if not value.is_finite():
        raise ValueError(f"{name} must be finite, not {value}")


def _require_count(name: str, value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} is a whole number")
    if value < 0:
        raise ValueError(f"{name} is 0 or more")


def _require_flag(name: str, value: object) -> None:
    if not isinstance(value, bool):
        raise TypeError(f"{name} is True or False, not {value!r}")


@dataclass(frozen=True, kw_only=True)
class Asset:
    """账本认识的一个资产。

    ``price_currency`` 是这个资产自己用哪种钱定价的代码（美股是 USD）。
    钱本身，以及账本没说的，是 ``None``。

    什么时候出错：编号、代码、名字是空白，或者种类类型不对，抛 ValueError 或 TypeError。
    """

    id: str
    code: str
    name: str
    kind: AssetKind
    pricing: Pricing
    price_currency: str | None = None

    def __post_init__(self) -> None:
        _require_text("an asset's identifier", self.id)
        _require_text("an asset's code", self.code)
        _require_text("an asset's name", self.name)
        if not isinstance(self.kind, AssetKind):
            raise TypeError(f"an asset's kind is an AssetKind, not {type(self.kind).__name__}")
        if not isinstance(self.pricing, Pricing):
            raise TypeError(f"an asset's pricing is a Pricing, not {type(self.pricing).__name__}")
        _require_text_or_none("an asset's own money", self.price_currency)


@dataclass(frozen=True, kw_only=True)
class MoneyAmount:
    """某一种钱的一个数目，可以小于 0（亏损）。"""

    currency: str
    amount: Decimal

    def __post_init__(self) -> None:
        _require_text("a money's code", self.currency)
        _require_signed("an amount of money", self.amount)


@dataclass(frozen=True, kw_only=True)
class NotWorkedOut:
    """一个没能算出来的数，和一句白话说为什么。

    账本给了话，就是账本自己的话，用账本页面的语言。
    """

    reason: str

    def __post_init__(self) -> None:
        _require_text("the reason a figure was not worked out", self.reason)


type Figure = MoneyAmount | NotWorkedOut
"""用某一种钱记的一个数，或者它为什么没算出来。"""


def _require_figure(name: str, value: object) -> None:
    if not isinstance(value, MoneyAmount | NotWorkedOut):
        raise TypeError(f"{name} is a MoneyAmount or a NotWorkedOut")


@dataclass(frozen=True, kw_only=True)
class TradeFacts:
    """一笔买卖的各项事实。``quote`` 和 ``fee_asset`` 是资产代码，程序从不替人猜。

    ``zone`` 是买卖记下时用的时区名，如 ``Europe/Budapest``，没有就是 ``None``。
    ``date_only`` 表示只知道日期：``occurred`` 存那天的 00:00，永远不显示成时刻。
    ``cost_rate`` 是一个单位的 ``quote`` 值多少资产自己的钱，只在两种钱不同时才有。
    ``raw_text`` 是用户原话，原样存着，不整理；账本里没有用户的话就是 ``None``。

    什么时候出错：成交金额、数量等小于 0，数量等于 0，抛 ValueError。
    文字是空白，时刻没带偏移，或者只知日期的买卖不是那天的 00:00，也抛 ValueError。
    类型不对抛 TypeError。
    """

    occurred: datetime
    side: Side
    asset: str
    quantity: Decimal
    price: Decimal
    total: Decimal
    quote: str
    fee: Decimal
    fee_asset: str
    platform: str
    note: str
    raw_text: str | None
    zone: str | None
    date_only: bool
    cost_rate: Decimal | None

    def __post_init__(self) -> None:
        _require_moment("a trade's moment", self.occurred)
        if not isinstance(self.side, Side):
            raise TypeError(f"a trade's side is a Side, not {type(self.side).__name__}")
        for name in ("asset", "quote", "fee_asset"):
            _require_text(f"a trade's {name}", getattr(self, name))
        _require_text_or_none("a trade's words", self.raw_text)
        _require_text_or_none("a trade's time zone", self.zone)
        _require_flag("whether only a trade's day is known", self.date_only)
        for name in ("quantity", "price", "total", "fee"):
            _require_amount(f"a trade's {name}", getattr(self, name))
        if self.quantity == 0:
            raise ValueError("a trade's quantity is more than 0")
        if self.cost_rate is not None:
            _require_amount("a trade's rate between moneys", self.cost_rate)
        if not isinstance(self.platform, str) or not isinstance(self.note, str):
            raise TypeError("a trade's platform and note are text")
        if self.date_only and (self.occurred.hour, self.occurred.minute) != (0, 0):
            raise ValueError("a trade known only to its day holds the start of that day")

    @property
    def day(self) -> date:
        """这个方法给出买卖的日期，按它自己的偏移算（账本的算法）。"""
        return self.occurred.date()


@dataclass(frozen=True, kw_only=True)
class LedgerTrade:
    """账本里的一笔买卖。``realized`` 是卖出的盈亏，买入没有。

    卖出的盈亏用资产自己的钱，那不一定是这笔买卖用的钱。
    ``realized_unreliable`` 在盈亏数给了但不精确时，说为什么不精确。
    ``dated_after_today`` 标明这笔买卖的日期在今天之后，账本还没把它算进任何合计。

    什么时候出错：买入带了盈亏，卖出没带盈亏（也没带「没算出来」的原因），抛 ValueError。
    """

    id: str
    facts: TradeFacts
    realized: Figure | None
    realized_unreliable: str | None
    dated_after_today: bool

    def __post_init__(self) -> None:
        _require_text("a trade's identifier", self.id)
        if not isinstance(self.facts, TradeFacts):
            raise TypeError(f"a trade's facts are TradeFacts, not {type(self.facts).__name__}")
        if self.facts.side is Side.BUY and self.realized is not None:
            raise ValueError("a buy makes no profit or loss of its own")
        is_figure = isinstance(self.realized, MoneyAmount | NotWorkedOut)
        if self.facts.side is Side.SELL and not is_figure:
            raise ValueError("a sell carries its profit or loss, or why it was not worked out")
        _require_text_or_none("why a profit is not reliable", self.realized_unreliable)
        if self.realized_unreliable is not None and not isinstance(self.realized, MoneyAmount):
            raise ValueError("only a figure that is given can be said to be not reliable")
        _require_flag("whether a trade is dated after today", self.dated_after_today)


@dataclass(frozen=True, kw_only=True)
class TradeFilter:
    """列出哪些买卖：从 ``first_day`` 到 ``last_day``（两头都算），某个 ``asset``，某个 ``side``。

    空着（``None``）的条件不缩小范围。买卖落在它自己偏移算出的那一天（``TradeFacts.day``）。

    什么时候出错：最后一天早于第一天，抛 ValueError。
    """

    first_day: date | None = None
    last_day: date | None = None
    asset: str | None = None
    side: Side | None = None

    def __post_init__(self) -> None:
        for name in ("first_day", "last_day"):
            if getattr(self, name) is not None:
                _require_day(f"a filter's {name}", getattr(self, name))
        if self.asset is not None:
            _require_text("a filter's asset", self.asset)
        if self.side is not None and not isinstance(self.side, Side):
            raise TypeError(f"a filter's side is a Side, not {type(self.side).__name__}")
        first, last = self.first_day, self.last_day
        if first is not None and last is not None and last < first:
            raise ValueError("a filter's last day is not before its first")

    def holds(self, facts: TradeFacts) -> bool:
        """这个方法回答：``facts`` 这笔买卖，这个条件放不放它过。"""
        if self.first_day is not None and facts.day < self.first_day:
            return False
        if self.last_day is not None and facts.day > self.last_day:
            return False
        if self.asset is not None and facts.asset != self.asset:
            return False
        return self.side is None or facts.side is self.side


@dataclass(frozen=True, kw_only=True)
class PeriodRequest:
    """合计哪一段日期，两头都算，只合计 ``asset`` 或所有资产。

    每项都可以空着，没有日期就是全部时间。"""

    first_day: date | None = None
    last_day: date | None = None
    asset: str | None = None

    def __post_init__(self) -> None:
        TradeFilter(first_day=self.first_day, last_day=self.last_day, asset=self.asset)


@dataclass(frozen=True, kw_only=True)
class AssetRealized:
    """一个资产的卖出在一段时间里的盈亏，用这一组的钱，不精确时说为什么。"""

    asset: str
    realized: MoneyAmount
    unreliable: str | None

    def __post_init__(self) -> None:
        _require_text("an asset's code", self.asset)
        if not isinstance(self.realized, MoneyAmount):
            raise TypeError("an asset's profit or loss is a MoneyAmount")
        _require_text_or_none("why a profit is not reliable", self.unreliable)


@dataclass(frozen=True, kw_only=True)
class CurrencyTotals:
    """一段时间里，一种钱那一组的合计。

    ``buy_count`` 笔买入用这种钱付，``sell_count`` 笔卖出用这种钱收。
    ``spent`` 和 ``received`` 是付出和收进的数，用这种钱付的手续费已经算在里面，
    或者是为什么加不出来。``fees`` 是这一组买卖的手续费，每种付费的资产一个数。
    ``realized`` 是这一组的盈亏，由卖出赚的（``realized_from_sells``）和
    转出资产时带走的成本（``realized_from_transfers``，0 或以下，不会是亏本卖出）合成。
    ``by_asset`` 是每个资产一行。

    什么时候出错：钱名是空白，笔数小于 0，同一种资产的手续费出现两次，抛 ValueError。
    类型不对抛 TypeError。
    """

    currency: str
    buy_count: int
    sell_count: int
    spent: Figure
    received: Figure
    fees: tuple[MoneyAmount, ...]
    realized: Figure
    realized_from_sells: Figure
    realized_from_transfers: Figure
    by_asset: tuple[AssetRealized, ...]

    def __post_init__(self) -> None:
        _require_text("a money's code", self.currency)
        _require_count("a group's count of buys", self.buy_count)
        _require_count("a group's count of sells", self.sell_count)
        for name in (
            "spent",
            "received",
            "realized",
            "realized_from_sells",
            "realized_from_transfers",
        ):
            _require_figure(f"a group's {name}", getattr(self, name))
        for name in ("spent", "received"):
            figure = getattr(self, name)
            if isinstance(figure, MoneyAmount):
                _require_amount(f"a group's {name}", figure.amount)
        if not all(isinstance(fee, MoneyAmount) for fee in self.fees):
            raise TypeError("a group's fees are MoneyAmount values")
        fee_assets = [fee.currency for fee in self.fees]
        if len(set(fee_assets)) != len(fee_assets):
            raise ValueError("the fees taken in one asset are summed once, not twice")
        if not all(isinstance(row, AssetRealized) for row in self.by_asset):
            raise TypeError("a group's rows by asset are AssetRealized values")

    @property
    def trade_count(self) -> int:
        """这个方法给出这一组有多少笔买卖：买入加卖出。"""
        return self.buy_count + self.sell_count


@dataclass(frozen=True, kw_only=True)
class PeriodSummary:
    """一段日期的合计：每种钱一组。

    什么时候出错：同一种钱出现两组，抛 ValueError。类型不对抛 TypeError。
    """

    request: PeriodRequest
    by_currency: tuple[CurrencyTotals, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.request, PeriodRequest):
            raise TypeError("a summary's request is a PeriodRequest")
        if not all(isinstance(totals, CurrencyTotals) for totals in self.by_currency):
            raise TypeError("a summary's groups are CurrencyTotals values")
        currencies = [totals.currency for totals in self.by_currency]
        if len(set(currencies)) != len(currencies):
            raise ValueError("one money is summed once, not twice")

    @property
    def trade_count(self) -> int:
        """这个方法给出合计了多少笔买卖：每一组的买入和卖出加起来。"""
        return sum(totals.trade_count for totals in self.by_currency)

    @property
    def fees(self) -> tuple[MoneyAmount, ...]:
        """这个方法给出所有组的手续费，按付费的资产代码加起来。

        手续费是付它的那个资产的数目。所以同一个资产付的手续费，不管哪一组的都能加。
        举例：一组付了 1 BNB、另一组付了 0.5 BNB → 答 1.5 BNB。
        """
        added: dict[str, Decimal] = {}
        for totals in self.by_currency:
            for fee in totals.fees:
                added[fee.currency] = added.get(fee.currency, Decimal(0)) + fee.amount
        return tuple(MoneyAmount(currency=code, amount=added[code]) for code in sorted(added))


@dataclass(frozen=True, kw_only=True)
class Position:
    """手里有多少 ``asset``，每个数都用 ``currency``，也就是资产自己的钱。

    ``cost`` 是还拿着的这些单位花了多少，手续费算在内。
    ``cost_unreliable`` 在成本不精确时说为什么。
    ``unrealized`` 是纸面上的盈亏，或者为什么没算出来。

    什么时候出错：成本或盈亏用的钱不是 ``currency``，抛 ValueError。
    """

    asset: str
    currency: str
    quantity: Decimal
    cost: MoneyAmount
    cost_unreliable: str | None
    unrealized: Figure

    def __post_init__(self) -> None:
        _require_text("a holding's asset", self.asset)
        _require_text("a holding's money", self.currency)
        _require_amount("a holding's quantity", self.quantity)
        if not isinstance(self.cost, MoneyAmount) or self.cost.currency != self.currency:
            raise ValueError("a holding's cost is given in the holding's money")
        _require_text_or_none("why a cost is not reliable", self.cost_unreliable)
        _require_figure("a holding's profit or loss", self.unrealized)
        if isinstance(self.unrealized, MoneyAmount) and self.unrealized.currency != self.currency:
            raise ValueError("a holding's profit or loss is given in the holding's money")


@dataclass(frozen=True, kw_only=True)
class MarketPrice:
    """账本给的 ``asset`` 一个单位的市场价，用 ``price.currency`` 这种钱。

    ``day`` 是这个市场价对应的日期，账本没说就是 ``None``。
    数目照账本给的存着，哪怕是 0 或负数。
    拿成交价和它比的人，要把这样的当成没有市场价。
    举例：BTC 在 2026-11-24 是 64880 USDT。
    """

    asset: str
    price: MoneyAmount
    day: date | None = None

    def __post_init__(self) -> None:
        _require_text("a market price's asset", self.asset)
        if not isinstance(self.price, MoneyAmount):
            raise TypeError("a market price is a MoneyAmount")
        if self.day is not None:
            _require_day("the day of a market price", self.day)


# 一次列出最多交回多少笔买卖：最新的那些。2000 笔约是每周几笔买卖攒十年的量，
# 真账本每页五十笔，也就是列四十页。（68B2，2026-11-25 定，可以改。）
MOST_TRADES_LISTED = 2000


@dataclass(frozen=True, kw_only=True)
class TradeList:
    """列出来的买卖，最老的在前，以及更老的有没有被砍掉。

    匹配的买卖多过 ``MOST_TRADES_LISTED`` 时，``cut`` 为真。
    这时这里只有最新的那么多笔，把它们给用户看的人要说明这一点。
    """

    trades: tuple[LedgerTrade, ...]
    cut: bool

    def __post_init__(self) -> None:
        if not isinstance(self.trades, tuple) or not all(
            isinstance(trade, LedgerTrade) for trade in self.trades
        ):
            raise TypeError("a list of trades holds a tuple of LedgerTrade values")
        _require_flag("whether older trades were left out", self.cut)


# 账本没有读现金余额的工具时，给出的失败代码（它的接口没列这个工具，
# 或者回答 "UNKNOWN_TOOL"）。这表示这个账本做不到，和这次问不到不是一回事。
NO_CASH_TOOL = "NO_CASH_TOOL"


@dataclass(frozen=True)
class CashBalance:
    """账本里一种现金的余额，用那种钱，可以是 0 或负数。

    ``code`` 和 ``name`` 是这种钱自己的，和账本列出的一样。
    举例：USDT，"Tether"，1200.5；或者 USD，"US dollar"，-30。
    """

    code: str
    name: str
    balance: Decimal

    def __post_init__(self) -> None:
        _require_text("a cash money's code", self.code)
        _require_text("a cash money's name", self.name)
        _require_signed("a cash balance", self.balance)


@dataclass(frozen=True)
class CashBalances:
    """每种现金的余额，数到 ``day`` 为止（包含那一天）。

    每种钱一行，余额是 0 的也有，顺序同账本。两种钱的行从不加在一起，也不换算：
    每行用它自己的钱。账本不交回存入、取出、兑换。

    什么时候出错：同一种钱出现两行，抛 ValueError。类型不对抛 TypeError。
    """

    day: date
    balances: tuple[CashBalance, ...]

    def __post_init__(self) -> None:
        _require_day("the day cash balances are counted to", self.day)
        if not isinstance(self.balances, tuple) or not all(
            isinstance(row, CashBalance) for row in self.balances
        ):
            raise TypeError("cash balances are a tuple of CashBalance values")
        codes = [row.code for row in self.balances]
        if len(set(codes)) != len(codes):
            raise ValueError("one money has one balance, not two")
