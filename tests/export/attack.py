"""这个文件造一批批边界上的买卖，专门去找本程序和账本意见不一致的地方。
账本那一档把每一批交给账本。要验的约定是：检查（`validation.check_draft`）收下的买卖。
它们要么导出后被账本收下，要么被导出拒绝并说明原因，不会有第三种。
所以每笔买卖都先过真正的检查，除了故意造来被拒的几批，每一批都应该被收下。
每个函数返回买卖；要用的币表和「今天」不是平常那个的，由旁边的同类函数给。
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.coins import BUILT_IN_TABLE, CoinTable
from ledger_hand.core.ledger_limits import (
    MAX_COINS_PER_FILE,
    MAX_TRADES_PER_FILE,
    RAW_TEXT_MAX_LENGTH,
    text_length,
)
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.trade import OccurredTime, Side, TimePrecision, TradeDraft, TradeRecord
from ledger_hand.core.validation import check_draft
from tests.export.samples import BUDAPEST, CREATED, NOW, saved, zones_taken

GRINNING_FACE = "\N{GRINNING FACE}"
FAMILY = (
    "\N{MAN}\N{ZERO WIDTH JOINER}\N{WOMAN}\N{ZERO WIDTH JOINER}\N{GIRL}\N{ZERO WIDTH JOINER}\N{BOY}"
)
FLAGS = (
    "\N{REGIONAL INDICATOR SYMBOL LETTER H}\N{REGIONAL INDICATOR SYMBOL LETTER U}"
    "\N{REGIONAL INDICATOR SYMBOL LETTER C}\N{REGIONAL INDICATOR SYMBOL LETTER N}"
)
# 一段文字里可能有的各种怪字符：写 JSON 的、读 JSON 的、数长度的程序都可能在这里出错。
# 里面有表情、家庭符号、国旗、带音标的字母、生僻字、阿拉伯字母。
# 还有引号、反斜杠、换行和制表符、控制字符、看不见的字符、替换字符，和半个表情。
AWKWARD = (
    f"{GRINNING_FACE}{FAMILY}{FLAGS}"
    "e\N{COMBINING ACUTE ACCENT} \U00020000 \N{ARABIC LETTER MEEM}\N{ARABIC LETTER REH}"
    ' "quoted" \\back\\slash </script> '
    "\r\n\t\N{LINE SEPARATOR}\N{PARAGRAPH SEPARATOR}\x00\x01\x1f\x7f"
    "\N{ZERO WIDTH NO-BREAK SPACE}\N{ZERO WIDTH JOINER}\N{RIGHT-TO-LEFT MARK}"
    "\N{REPLACEMENT CHARACTER}\ud83d"
)

# 有几批要用更晚的检查时刻，这里是它们的当前时刻和「今天」。
LATE_NOW = datetime(9999, 12, 31, 9, 59, tzinfo=timezone.utc)
LAST_TODAY = date(9999, 12, 31)
ACROSS_NOW = datetime(2026, 10, 5, 6, 46, tzinfo=timezone.utc)
ACROSS_TODAY = date(2026, 10, 5)


def _buy(occurred: OccurredTime, **changes: object) -> TradeDraft:
    """这个函数造一份买入草稿：买 1 个 BTC，成交价 1，手续费 0，`changes` 里的项再覆盖。"""
    draft = TradeDraft(
        side=Side.BUY,
        coin="BTC",
        quantity=Decimal("1"),
        price=Decimal("1"),
        fee=Decimal("0"),
        occurred=occurred,
        raw_text=f"1 BTC at 1 USDT, {occurred.value} in {occurred.time_zone}",
    )
    return dataclasses.replace(draft, **changes)  # type: ignore[arg-type]


def _taken(identifier: str, draft: TradeDraft, now: datetime) -> StoredTrade | None:
    """这个函数在检查于 `now` 收下 `draft` 时，返回存下的买卖；不收就返回 `None`。"""
    result = check_draft(draft, BUILT_IN_ASSETS, now)
    if not isinstance(result, TradeRecord):
        return None
    return StoredTrade(id=identifier, record=result, created_at=CREATED, updated_at=CREATED)


def _cut_to_length(text: str, length: int) -> str:
    """这个函数返回 `text` 开头最长的一段，按账本的数法不超过 `length`。"""
    cut = []
    used = 0
    for character in text:
        size = text_length(character)
        if used + size > length:
            break
        cut.append(character)
        used += size
    return "".join(cut)


def _whole_minute_offset(moment: datetime) -> bool:
    """这个函数回答：`moment` 和 UTC 的偏移是不是整数分钟。"""
    offset = moment.utcoffset()
    return offset is not None and not offset.total_seconds() % 60


# --- 时间的两头 --------------------------------------------------------------


def first_days() -> list[StoredTrade]:
    """这个函数在每个时区各造一笔买入，发生在公元 1 年 1 月 1 日，只记到天。"""
    trades = []
    for place, zone in enumerate(zones_taken()):
        occurred = OccurredTime(date(1, 1, 1), TimePrecision.DAY, zone)
        trade = _taken(f"first-day-{place:04d}", _buy(occurred), NOW)
        assert trade is not None, zone
        trades.append(trade)
    return trades


def earliest_moments() -> list[StoredTrade]:
    """这个函数造公元 1 年 1 月 2 日中午的买入，每个时区各按分钟和按秒记一笔。

    只取那时偏移是整数分钟的时区，其余的会被导出拒绝，那由导出的测试去验。
    """
    trades = []
    for place, zone in enumerate(zones_taken()):
        for second, precision in ((0, TimePrecision.MINUTE), (1, TimePrecision.SECOND)):
            local = datetime(1, 1, 2, 12, 0, second, tzinfo=ZoneInfo(zone))
            if not _whole_minute_offset(local):
                continue
            occurred = OccurredTime(local, precision, zone)
            trade = _taken(f"earliest-{place:04d}-{precision.value}", _buy(occurred), NOW)
            assert trade is not None, zone
            trades.append(trade)
    return trades


def last_days() -> list[StoredTrade]:
    """这个函数造 9999 年 12 月 31 日只记到天的买入，和 12 月 30 日中午按分钟、按秒的买入。

    每个时区各造，只记到天的那笔要检查收下才算。
    """
    trades = []
    for place, zone in enumerate(zones_taken()):
        day = OccurredTime(date(9999, 12, 31), TimePrecision.DAY, zone)
        trade = _taken(f"last-day-{place:04d}", _buy(day), LATE_NOW)
        if trade is not None:
            trades.append(trade)
        for second, precision in ((0, TimePrecision.MINUTE), (59, TimePrecision.SECOND)):
            local = datetime(9999, 12, 30, 12, 0, second, tzinfo=ZoneInfo(zone))
            occurred = OccurredTime(local, precision, zone)
            trade = _taken(f"latest-{place:04d}-{precision.value}", _buy(occurred), LATE_NOW)
            assert trade is not None, zone
            trades.append(trade)
    return trades


# --- 字符 --------------------------------------------------------------------


def characters_coins() -> CoinTable:
    """这个函数造 `characters` 要用的币表：内置的币，加用户确认的 newtoken2026 和 1000。"""
    return BUILT_IN_TABLE.with_confirmed("newtoken2026").with_confirmed("1000")


def characters() -> list[StoredTrade]:
    """这个函数造 10 笔买入：怪字符放进原话、备注、平台和编号，另有两个用户确认的币符号。

    编号里有怪字符、空字符和半个表情，最长的一个按账本的数法是 128。
    原话里有一笔长度凑到账本的上限。
    """
    coins = characters_coins()
    on_day = OccurredTime(date(2026, 9, 20), TimePrecision.DAY, BUDAPEST)
    repeated = AWKWARD * (RAW_TEXT_MAX_LENGTH // len(AWKWARD) + 1)
    long_raw = _cut_to_length(repeated, RAW_TEXT_MAX_LENGTH - 2)
    padded_platform = (
        f"\N{IDEOGRAPHIC SPACE}\N{ZERO WIDTH NO-BREAK SPACE}\t{FAMILY} Ex  change\N{NO-BREAK SPACE}"
    )
    longest_id = "\N{CJK UNIFIED IDEOGRAPH-4E70}" * 120 + GRINNING_FACE * 4
    drafts = {
        "awkward-raw-text": _buy(on_day, raw_text=AWKWARD),
        "awkward-note": _buy(on_day, note=AWKWARD, raw_text="note"),
        "awkward-platform": _buy(
            on_day,
            platform=padded_platform,
            raw_text="platform",
        ),
        "awkward-long": _buy(on_day, raw_text=long_raw + GRINNING_FACE),
        f"id {FAMILY} \N{CJK UNIFIED IDEOGRAPH-4E70}": _buy(on_day, raw_text="identifier"),
        "id-with-\x00-inside": _buy(on_day, raw_text="identifier with a null"),
        "id-with-half-\ud83d": _buy(on_day, raw_text="identifier with half a face"),
        longest_id: _buy(on_day, raw_text="longest"),
        "confirmed-coin-letters": _buy(on_day, coin="newtoken2026", raw_text="NEWTOKEN2026"),
        "confirmed-coin-digits": _buy(on_day, coin="1000", raw_text="1000"),
    }
    return [saved(identifier, draft, coins) for identifier, draft in drafts.items()]


# --- 数字 --------------------------------------------------------------------


def numbers_coins() -> CoinTable:
    """这个函数造 `numbers` 要用的币表：内置的币，加用户确认的 feecoin。"""
    return BUILT_IN_TABLE.with_confirmed("feecoin")


def numbers() -> list[StoredTrade]:
    """这个函数造 11 笔买入：数量或成交价凑满 40 位数字的三笔，成交金额要舍入的一笔。

    还有成交价或数量由程序算出的两笔，三个数差一分钱的一笔。
    手续费刚好比数量小一点的一笔，手续费写 0 却标了币种 BTC 的一笔。
    最后两笔用第三种币付手续费，一个内置币 BNB，一个用户确认的币。
    """
    coins = numbers_coins()
    on_day = OccurredTime(date(2026, 9, 21), TimePrecision.DAY, BUDAPEST)
    tiny = Decimal("0.000000000000000001")

    def amounts(**fields: object) -> TradeDraft:
        draft = _buy(on_day, raw_text=f"amounts {sorted(fields)}")
        stated: dict[str, object] = {"quantity": None, "price": None, "total": None}
        stated.update(fields)
        return dataclasses.replace(draft, **stated)  # type: ignore[arg-type]

    drafts = {
        "forty-digit-quantity": amounts(
            quantity=Decimal("1234567890123456789012.123456789012345678"), price=tiny
        ),
        "forty-digit-whole-quantity": amounts(
            quantity=Decimal("1234567890123456789012345678901234567890"), price=tiny
        ),
        "forty-digit-price": amounts(
            quantity=tiny, price=Decimal("1234567890123456789012.123456789012345678")
        ),
        "total-rounded-half-up": amounts(
            quantity=Decimal("0.000000000000000003"), price=Decimal("0.5")
        ),
        "price-worked-out": amounts(quantity=Decimal("3"), total=Decimal("1000")),
        "quantity-worked-out": amounts(price=Decimal("3"), total=Decimal("100")),
        "all-three-a-cent-apart": amounts(
            quantity=Decimal("1"), price=Decimal("100"), total=Decimal("100.01")
        ),
        "fee-in-coin-just-below": dataclasses.replace(
            _buy(on_day, raw_text="fee just below"),
            quantity=Decimal("1.000000000000000001"),
            fee=Decimal("1"),
            fee_coin="BTC",
        ),
        "zero-fee-said-in-btc": dataclasses.replace(
            _buy(on_day, raw_text="zero fee in BTC"), fee=Decimal("0.000"), fee_coin="BTC"
        ),
        "fee-in-a-third-built-in-coin": dataclasses.replace(
            _buy(on_day, raw_text="fee in BNB"), fee=Decimal("0.001"), fee_coin="BNB"
        ),
        "fee-in-a-third-confirmed-coin": dataclasses.replace(
            _buy(on_day, raw_text="fee in FEECOIN"), fee=Decimal("5"), fee_coin="feecoin"
        ),
    }
    return [saved(identifier, draft, coins) for identifier, draft in drafts.items()]


# --- 同一刻，跨在午夜两边 ----------------------------------------------------


ACROSS_ZONES = (
    BUDAPEST,
    "Asia/Tokyo",
    "Pacific/Kiritimati",
    "America/Los_Angeles",
    "Etc/GMT+12",
    "UTC",
    "Asia/Kathmandu",
)


def across_zones() -> list[StoredTrade]:
    """这个函数造 2026 年 10 月 5 日 05:46 UTC 的买入，在七个时区各记一笔。

    这一刻在有的时区已是 10 月 5 日，在有的还是 10 月 4 日。
    再加两笔只记到天的：基里巴斯 10 月 5 日，和 UTC-12 的 10 月 4 日。
    """
    instant = datetime(2026, 10, 5, 5, 46, tzinfo=timezone.utc)
    trades = []
    for zone in ACROSS_ZONES:
        local = instant.astimezone(ZoneInfo(zone))
        occurred = OccurredTime(local, TimePrecision.MINUTE, zone)
        trade = _taken(f"across-{zone}", _buy(occurred), ACROSS_NOW)
        assert trade is not None, zone
        trades.append(trade)
    for identifier, day, zone in (
        ("across-day-kiritimati", date(2026, 10, 5), "Pacific/Kiritimati"),
        ("across-day-utc-minus-12", date(2026, 10, 4), "Etc/GMT+12"),
    ):
        trade = _taken(identifier, _buy(OccurredTime(day, TimePrecision.DAY, zone)), ACROSS_NOW)
        assert trade is not None, zone
        trades.append(trade)
    return trades


def every_zone_on_the_day() -> list[StoredTrade]:
    """这个函数在每个时区各造一笔买入，发生在 05:46 UTC，比检查的当前时刻早一小时。"""
    instant = datetime(2026, 10, 5, 5, 46, tzinfo=timezone.utc)
    trades = []
    for place, zone in enumerate(zones_taken()):
        occurred = OccurredTime(instant.astimezone(ZoneInfo(zone)), TimePrecision.MINUTE, zone)
        trade = _taken(f"on-the-day-{place:04d}", _buy(occurred), ACROSS_NOW)
        assert trade is not None, zone
        trades.append(trade)
    return trades


# --- 先买后卖 ----------------------------------------------------------------


def full_run_coins() -> CoinTable:
    """这个函数造 `full_run` 要用的币表：内置的币，加用户确认的 newcoin。"""
    return BUILT_IN_TABLE.with_confirmed("newcoin")


def full_run() -> list[StoredTrade]:
    """这个函数造八笔买卖：先买，再卖掉买到的全部或一部分，边界情况掺在其中。

    没有一笔卖的是之前没买过的，所以账本算得出持仓，能一路查到最后一项检查。
    """
    coins = full_run_coins()
    day = OccurredTime(date(2026, 9, 25), TimePrecision.DAY, BUDAPEST)

    def at(hour: int, minute: int, zone: str = BUDAPEST) -> OccurredTime:
        local = datetime(2026, 9, 25, hour, minute, tzinfo=ZoneInfo(zone))
        return OccurredTime(local, TimePrecision.MINUTE, zone)

    def deal(
        side: Side, coin: str, quantity: str, occurred: OccurredTime, **fee: object
    ) -> TradeDraft:
        draft = _buy(
            occurred,
            side=side,
            coin=coin,
            quantity=Decimal(quantity),
            price=Decimal("100"),
            raw_text=f"{side.value} {quantity} {coin} {AWKWARD}",
        )
        return dataclasses.replace(draft, **fee)  # type: ignore[arg-type]

    def fee_in(amount: str, coin: str) -> dict[str, object]:
        return {"fee": Decimal(amount), "fee_coin": coin}

    drafts = [
        # 按天买入，同一天晚些时候按分钟卖出：只记到天的那笔排在前面。
        ("eth-buy", deal(Side.BUY, "ETH", "2.1", day)),
        ("eth-sell-all", deal(Side.SELL, "ETH", "2", at(18, 0), **fee_in("0.1", "ETH"))),
        # 买入时手续费用本币付，之后卖出的 0.99 个，正好是买的 1 个扣掉手续费 0.01 后剩下的。
        ("sol-buy", deal(Side.BUY, "SOL", "1", at(9, 0), **fee_in("0.01", "SOL"))),
        ("sol-sell-rest", deal(Side.SELL, "SOL", "0.99", at(9, 30))),
        # 只卖掉一部分，手续费用第三种币（BNB）付。
        ("btc-buy", deal(Side.BUY, "BTC", "0.5", at(10, 0, "Asia/Tokyo"))),
        ("btc-sell", deal(Side.SELL, "BTC", "0.2", at(11, 0), **fee_in("0.001", "BNB"))),
        # 用户确认的币，买和卖都只记到天。
        ("new-buy", deal(Side.BUY, "newcoin", "1000", day)),
        ("new-sell", deal(Side.SELL, "newcoin", "999.999999999999999999", day, **fee_in("1", "U"))),
    ]
    return [saved(identifier, draft, coins) for identifier, draft in drafts]


# --- 账本对一个文件的上限 ----------------------------------------------------


def coins_at_limit_coins(count: int = MAX_COINS_PER_FILE) -> CoinTable:
    """这个函数造 `count` 个用户确认的币的币表，再加内置的币，符号是 LIM0000 起。"""
    coins = BUILT_IN_TABLE
    for number in range(count):
        coins = coins.with_confirmed(f"LIM{number:04d}")
    return coins


def coins_at_limit(count: int = MAX_COINS_PER_FILE) -> list[StoredTrade]:
    """这个函数给 `count` 个用户确认的币各造一笔买入。"""
    coins = coins_at_limit_coins(count)
    on_day = OccurredTime(date(2026, 9, 22), TimePrecision.DAY, BUDAPEST)
    return [
        saved(f"lim-{number:04d}", _buy(on_day, coin=f"LIM{number:04d}"), coins)
        for number in range(count)
    ]


def with_one_more_coin_card(text: str) -> str:
    """这个函数返回 `text` 的副本，币卡列表末尾多了一张没有买卖用到的币卡。"""
    document = json.loads(text)
    assets = document["ledgerData"]["assets"]
    extra = dict(assets[-1], id="asset-hand-unused", symbol="UNUSED", name="UNUSED")
    assets.append(extra)
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def too_many_trades(count: int = MAX_TRADES_PER_FILE + 1) -> list[StoredTrade]:
    """这个函数造 `count` 笔买入：记录都是同一份，只有编号不同，这样造得快。"""
    record = saved("t", _buy(OccurredTime(date(2026, 9, 23), TimePrecision.DAY, BUDAPEST))).record
    return [
        StoredTrade(id=f"many-{number:06d}", record=record, created_at=CREATED, updated_at=CREATED)
        for number in range(count)
    ]


def file_trades(size: int, measure: Callable[[list[StoredTrade]], int]) -> list[StoredTrade]:
    """这个函数造一批买卖，导出的文件恰好是 `size` 个字节。

    `measure` 把一批买卖导出，返回文件的字节数。
    满的买卖原话取最长，全是单字节的字母。最后一笔把剩下的字节补在原话和备注里。
    """
    on_day = OccurredTime(date(2026, 9, 24), TimePrecision.DAY, BUDAPEST)
    full = saved("t", _buy(on_day, raw_text="a" * RAW_TEXT_MAX_LENGTH)).record

    def fulls(count: int) -> list[StoredTrade]:
        return [
            StoredTrade(id=f"big-{number:06d}", record=full, created_at=CREATED, updated_at=CREATED)
            for number in range(count)
        ]

    def tail(extra: int) -> StoredTrade:
        raw = 1 + min(extra, RAW_TEXT_MAX_LENGTH - 1)
        note = 1 + extra - (raw - 1)
        draft = _buy(on_day, raw_text="b" * raw, note="c" * note)
        return saved("big-tail", draft)

    empty = measure([tail(0)])
    step = measure([*fulls(1), tail(0)]) - empty
    count, extra = divmod(size - empty, step)
    trades = [*fulls(count), tail(extra)]
    assert measure(trades) == size
    return trades
