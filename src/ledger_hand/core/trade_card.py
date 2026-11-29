"""这个文件管一件事：一张牌，也就是提给账本的一笔买卖，其中有些格子可能空着。

2026-11-25 起账本收下带空格子的买卖（``allowUnfinished``，账本的
``assistant-link/README.md`` 里「Unfinished trades and field marks」一节）。
这样的买卖在账本的待确认清单上等着，用户在账本页面填完空格子才能保存。
``TradeCard`` 就是这边的这笔买卖：``TradeFacts`` 的各格，加上跟着它的标记（``SentMark``）。
账本允许空着的有七格：日期、数量、成交价、成交金额、用的钱、手续费、手续费的币。
资产和买卖方向永远有值，账本不收空的。

空格子是 ``None``，不是 0，也不是空文字。没人说过的手续费是空，不是 0
（产品负责人的规矩，81A，2026-11-24）。

``TradeFacts`` 不动，因为读买卖也用它。格子全齐的牌能给出一个（``facts``），
也能从 ``TradeFacts`` 做出一张牌（``card_of``）。
这个文件不管牌怎么发给账本。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ledger_hand.core.ledger_records import TradeFacts
from ledger_hand.core.marks import SentMark
from ledger_hand.core.trade import Side

# 账本允许空着的七个格子在账本里的名字，顺序和账本一样。
# 出处是账本 proposalTypes.ts 里的 UNFINISHED_ALLOWED_FIELDS（dev 分支，2026-11-26）。
EMPTY_ALLOWED = (
    "occurredDate",
    "quantity",
    "price",
    "totalValue",
    "quoteAssetId",
    "fee",
    "feeAssetId",
)


def _require_positive_or_none(name: str, value: object) -> None:
    if value is None:
        return
    if not isinstance(value, Decimal) or not value.is_finite():
        raise TypeError(f"a card's {name} is an exact, finite decimal or none")
    if value <= 0:
        raise ValueError(f"a card's {name} is above 0, or left empty")


@dataclass(frozen=True, kw_only=True)
class TradeCard:
    """一笔提给账本的买卖：各个格子（空着的是 ``None``），加上它的标记。

    ``occurred`` 是成交的时刻；只知道哪一天的买卖（``date_only``）是那天的 00:00；
    日期空着就是 ``None``。``quote`` 和 ``fee_asset`` 是资产代码，程序不替人猜。
    ``platform`` 和 ``note`` 没发时是空文字。``marks`` 是经过守卫
    （``marks.sent_marks``）、真正发给账本的那些标记。
    举例：买 0.1 个 ETH，成交价 2600 USDT，没人说手续费 → ``fee`` 和 ``fee_asset`` 是 ``None``。

    什么时候出错：资产是空的，数量、成交价、成交金额不大于 0，抛 ValueError。
    手续费小于 0、代码是空文字、时间自相矛盾，也抛 ValueError。
    方向不是 Side，或类型不对，抛 TypeError。
    """

    occurred: datetime | None
    side: Side
    asset: str
    quantity: Decimal | None
    price: Decimal | None
    total: Decimal | None
    quote: str | None
    fee: Decimal | None
    fee_asset: str | None
    platform: str
    note: str
    raw_text: str | None
    zone: str | None
    date_only: bool
    cost_rate: Decimal | None = None
    marks: tuple[SentMark, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.side, Side):
            raise TypeError("a card's side is a Side")
        if not isinstance(self.asset, str) or not self.asset.strip():
            raise ValueError("a card always names its asset")
        for name in ("quantity", "price", "total"):
            _require_positive_or_none(name, getattr(self, name))
        if self.fee is not None and (not self.fee.is_finite() or self.fee < 0):
            raise ValueError("a card's fee is 0 or more, or left empty")
        for name in ("quote", "fee_asset"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"a card's {name} is a code, or left empty; never empty text")
        self._require_time_fits()
        if not isinstance(self.platform, str) or not isinstance(self.note, str):
            raise TypeError("a card's platform and note are text")

    def _require_time_fits(self) -> None:
        """这个方法检查：没有日期就没有时间和时区；有时刻就带偏移；只知道日期的话是那天 00:00。"""
        moment = self.occurred
        if moment is None:
            if self.date_only or self.zone is not None:
                raise ValueError("a card with no day says no time and no time zone")
            return
        if moment.utcoffset() is None:
            raise ValueError("a card's moment carries an offset")
        if self.date_only and (moment.hour, moment.minute) != (0, 0):
            raise ValueError("a card known only to its day holds the start of that day")

    @property
    def missing(self) -> tuple[str, ...]:
        """这个方法给出空着的格子在账本里的名字，按账本的顺序。"""
        empty = {
            "occurredDate": self.occurred is None,
            "quantity": self.quantity is None,
            "price": self.price is None,
            "totalValue": self.total is None,
            "quoteAssetId": self.quote is None,
            "fee": self.fee is None,
            "feeAssetId": self.fee_asset is None,
        }
        return tuple(name for name in EMPTY_ALLOWED if empty[name])

    @property
    def complete(self) -> bool:
        """这个方法回答：是不是一个格子都没空着，账本同意的话就能原样保存。"""
        return not self.missing

    @property
    def day(self) -> date | None:
        """这个方法给出这笔买卖的日期，按它自己的偏移算；日期空着就是 ``None``。"""
        return self.occurred.date() if self.occurred is not None else None

    @property
    def facts(self) -> TradeFacts | None:
        """这个方法在格子全齐时，把牌换成 ``TradeFacts``；有空格子就返回 ``None``。"""
        if (
            self.occurred is None
            or self.quantity is None
            or self.price is None
            or self.total is None
            or self.quote is None
            or self.fee is None
            or self.fee_asset is None
        ):
            return None
        return TradeFacts(
            occurred=self.occurred,
            side=self.side,
            asset=self.asset,
            quantity=self.quantity,
            price=self.price,
            total=self.total,
            quote=self.quote,
            fee=self.fee,
            fee_asset=self.fee_asset,
            platform=self.platform,
            note=self.note,
            raw_text=self.raw_text,
            zone=self.zone,
            date_only=self.date_only,
            cost_rate=self.cost_rate,
        )


def card_of(facts: TradeFacts, marks: tuple[SentMark, ...] = ()) -> TradeCard:
    """这个函数把格子全齐的 ``facts`` 做成一张牌，带上 ``marks``。"""
    return TradeCard(
        occurred=facts.occurred,
        side=facts.side,
        asset=facts.asset,
        quantity=facts.quantity,
        price=facts.price,
        total=facts.total,
        quote=facts.quote,
        fee=facts.fee,
        fee_asset=facts.fee_asset,
        platform=facts.platform,
        note=facts.note,
        raw_text=facts.raw_text,
        zone=facts.zone,
        date_only=facts.date_only,
        cost_rate=facts.cost_rate,
        marks=marks,
    )
