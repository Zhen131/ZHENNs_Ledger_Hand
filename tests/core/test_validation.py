"""这个文件测 `check_draft`：检查一份草稿，把它变成一笔记录，或者变成缺什么、
哪里违规的两张清单。
它用程序自带的资产表（只用 USDT 计价）来测。
测必填项、三个数互相算、手续费、币、时间、自由文字。
也测几个问题一起出现时的报法，和几项可调的设置。
它存在是为了防记录收进不该收的东西，或者该拦的没拦住。
因为记录会直接记进账本。
所有买卖都是编的；「现在」总是传进去，所以结果和哪天跑测试无关。
"""

from __future__ import annotations

import dataclasses
import decimal
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS, AssetTable
from ledger_hand.core.trade import (
    Amount,
    OccurredTime,
    Side,
    TimePrecision,
    TradeDraft,
    TradeRecord,
)
from ledger_hand.core.validation import (
    DEFAULT_DERIVED_PLACES,
    DEFAULT_FUTURE_GRACE,
    DEFAULT_SETTINGS,
    CheckSettings,
    DraftProblems,
    Missing,
    Violation,
    check_draft,
)

BUDAPEST = "Europe/Budapest"
SHANGHAI = "Asia/Shanghai"
NOW = datetime(2026, 10, 4, 12, 0, tzinfo=ZoneInfo(BUDAPEST))
RAW_TEXT = "今天 9:40 买了 0.02 BTC，94900，手续费 2 USDT，我觉得要涨"
GRINNING_FACE = "\N{GRINNING FACE}"


def at(hour: int, minute: int, second: int = 0, *, zone: str = BUDAPEST) -> OccurredTime:
    """这个函数造一个编出来的「今天」（2026-10-04）上的时刻，钟点按 `zone` 的墙上钟点读。
    带秒的精度是秒，否则是分钟。
    """
    precision = TimePrecision.SECOND if second else TimePrecision.MINUTE
    moment = datetime(2026, 10, 4, hour, minute, second, tzinfo=ZoneInfo(zone))
    return OccurredTime(moment, precision, zone)


def on(day: date, *, zone: str = BUDAPEST) -> OccurredTime:
    """这个函数造一个只记到天的发生时间。"""
    return OccurredTime(day, TimePrecision.DAY, zone)


def complete(**changes: object) -> TradeDraft:
    """这个函数造一份样样合格的草稿：买入 0.02 个 BTC，成交价 94900，手续费 2 USDT。
    `changes` 里的字段再覆盖。"""
    draft = TradeDraft(
        side=Side.BUY,
        coin="BTC",
        quantity=Decimal("0.02"),
        price=Decimal("94900"),
        fee=Decimal("2"),
        fee_coin="USDT",
        occurred=at(9, 40),
        raw_text=RAW_TEXT,
    )
    return dataclasses.replace(draft, **changes)  # type: ignore[arg-type]


def amounts(
    quantity: str | None = None, price: str | None = None, total: str | None = None
) -> dict[str, Decimal | None]:
    """这个函数把数量、成交价、成交金额写成可以覆盖草稿的字段；没给的那个留空。"""
    stated = {"quantity": quantity, "price": price, "total": total}
    return {name: None if text is None else Decimal(text) for name, text in stated.items()}


def written(value: Decimal) -> str:
    """这个函数把一个数写成完整的数字，不用科学计数法，和写进账本文件的样子一样。"""
    return format(value, "f")


def record_of(outcome: TradeRecord | DraftProblems) -> TradeRecord:
    """这个函数要求检查结果是一笔记录，并把它返回。"""
    assert isinstance(outcome, TradeRecord), outcome
    return outcome


def problems_of(outcome: TradeRecord | DraftProblems) -> DraftProblems:
    """这个函数要求检查结果是问题清单，并把它返回。"""
    assert isinstance(outcome, DraftProblems), outcome
    return outcome


def amount_of(built: TradeRecord, amount: Amount) -> Decimal:
    """这个函数取出记录里数量、成交价、成交金额中指定的那一个。"""
    values = {
        Amount.QUANTITY: built.quantity,
        Amount.PRICE: built.price,
        Amount.TOTAL: built.total,
    }
    return values[amount]


def check(
    draft: TradeDraft,
    assets: AssetTable = BUILT_IN_ASSETS,
    now: datetime = NOW,
    settings: CheckSettings = DEFAULT_SETTINGS,
) -> TradeRecord | DraftProblems:
    """这个函数检查草稿，资产表、现在的时刻、设置都有默认值。"""
    return check_draft(draft, assets, now, settings)


def missing(draft: TradeDraft, **options: object) -> tuple[Missing, ...]:
    """这个函数检查草稿，要求没通过，返回缺的那张清单。"""
    return problems_of(check(draft, **options)).missing  # type: ignore[arg-type]


def violations(draft: TradeDraft, **options: object) -> tuple[Violation, ...]:
    """这个函数检查草稿，要求没通过，返回违规的那张清单。"""
    return problems_of(check(draft, **options)).violations  # type: ignore[arg-type]


# --- 完整又没毛病的草稿变成记录 ---------------------------------------------


def test_complete_sound_draft_becomes_a_record_with_the_same_values() -> None:
    """买入 0.02 个 BTC、成交价 94900、成交金额 1898 USDT、手续费 2 USDT 的完整草稿，
    变成一笔记录，各项和草稿里的一样。
    成交金额是用户自己说的，所以不标成算出来的。
    """
    draft = TradeDraft(
        side=Side.BUY,
        coin="BTC",
        quantity=Decimal("0.02"),
        price=Decimal("94900"),
        total=Decimal("1898"),
        quote="USDT",
        fee=Decimal("2"),
        fee_coin="USDT",
        occurred=at(9, 40),
        platform="OKX",
        note="我觉得要涨",
        raw_text=RAW_TEXT,
    )

    assert check(draft) == TradeRecord(
        side=Side.BUY,
        coin="BTC",
        quantity=Decimal("0.02"),
        price=Decimal("94900"),
        total=Decimal("1898"),
        quote="USDT",
        derived=None,
        fee=Decimal("2"),
        fee_coin="USDT",
        occurred=at(9, 40),
        raw_text=RAW_TEXT,
        platform="OKX",
        note="我觉得要涨",
    )


def test_sell_known_to_the_day_with_platform_note_and_chinese_text_passes() -> None:
    """只记到天的卖出：以太 0.5 个、成交价 3000 刀、手续费 1.5 刀，带平台「币安」和备注，通过。
    记录里币种是 ETH，计价的钱和手续费币种是 USDT，成交金额 1500 标成算出来的。
    """
    raw_text = "昨天在币安卖了 0.5 个以太，3000 刀一个，手续费 1.5 刀，先落袋"
    draft = TradeDraft(
        side=Side.SELL,
        coin="以太",
        quantity=Decimal("0.5"),
        price=Decimal("3000"),
        quote="刀",
        fee=Decimal("1.5"),
        fee_coin="刀",
        occurred=on(date(2026, 10, 3)),
        platform="币安",
        note="先落袋",
        raw_text=raw_text,
    )

    assert check(draft) == TradeRecord(
        side=Side.SELL,
        coin="ETH",
        quantity=Decimal("0.5"),
        price=Decimal("3000"),
        total=Decimal("1500"),
        quote="USDT",
        derived=Amount.TOTAL,
        fee=Decimal("1.5"),
        fee_coin="USDT",
        occurred=on(date(2026, 10, 3)),
        raw_text=raw_text,
        platform="币安",
        note="先落袋",
    )


@pytest.mark.parametrize("spoken", ["btc", " BTC ", "比特币", "大饼", "Bitcoin", "ＢＴＣ"])
def test_coin_is_recorded_under_its_symbol_however_it_was_said(spoken: str) -> None:
    """同一个币，不管怎么说（`btc`、带空格的 ` BTC `、比特币、大饼、`Bitcoin`、
    全角的 `ＢＴＣ`），
    记录里都写成 `BTC`。"""
    assert record_of(check(complete(coin=spoken))).coin == "BTC"


def test_platform_and_note_are_optional() -> None:
    """平台和备注都可以不给，记录里就是 `None`。"""
    built = record_of(check(complete(platform=None, note=None)))

    assert built.platform is None
    assert built.note is None


def test_original_text_is_kept_character_for_character() -> None:
    """原话一个字一个字原样保留，前后的空格和换行也不去掉。"""
    raw_text = "  bought 0.02 BTC \n at 94900  "

    assert record_of(check(complete(raw_text=raw_text))).raw_text == raw_text


# --- 必须有的东西 -----------------------------------------------------------


@pytest.mark.parametrize(
    ("blank", "expected"),
    [
        ("side", Missing.SIDE),
        ("coin", Missing.COIN),
        ("fee", Missing.FEE),
        ("occurred", Missing.OCCURRED),
        ("raw_text", Missing.RAW_TEXT),
    ],
)
def test_blank_required_field_is_listed_as_missing(blank: str, expected: Missing) -> None:
    """买卖方向、币、手续费、发生时间、原话，任何一项留空，就只缺这一项，没有违规。"""
    problems = problems_of(check(complete(**{blank: None})))

    assert problems == DraftProblems(missing=(expected,), violations=())


@pytest.mark.parametrize("spoken", ["", "   ", "\N{IDEOGRAPHIC SPACE}"])
def test_coin_made_of_whitespace_counts_as_blank(spoken: str) -> None:
    """币只有空白（空字符串、空格、全角空格）等于没说，缺「币」。"""
    assert missing(complete(coin=spoken)) == (Missing.COIN,)


def test_empty_draft_lists_everything_that_is_missing_and_nothing_else() -> None:
    """什么都没填的草稿，缺的六项一次列齐。
    六项是买卖方向、币、数量成交价成交金额里的两个、手续费、发生时间、原话；没有违规。
    """
    assert check(TradeDraft()) == DraftProblems(
        missing=(
            Missing.SIDE,
            Missing.COIN,
            Missing.TWO_OF_QUANTITY_PRICE_TOTAL,
            Missing.FEE,
            Missing.OCCURRED,
            Missing.RAW_TEXT,
        ),
        violations=(),
    )


# --- 数量、成交价、成交金额，有两个就能算出第三个 ---------------------------


def test_quantity_and_price_give_the_total() -> None:
    """只说了数量 0.02 和成交价 94900，成交金额算出来是 1898，并标成算出来的。"""
    built = record_of(check(complete(**amounts(quantity="0.02", price="94900"))))

    assert (built.quantity, built.price, built.total) == (
        Decimal("0.02"),
        Decimal("94900"),
        Decimal("1898"),
    )
    assert built.derived is Amount.TOTAL


def test_quantity_and_total_give_the_price() -> None:
    """只说了数量 0.02 和成交金额 1898，成交价算出来是 94900，并标成算出来的。"""
    built = record_of(check(complete(**amounts(quantity="0.02", total="1898"))))

    assert built.price == Decimal("94900")
    assert built.derived is Amount.PRICE


def test_price_and_total_give_the_quantity() -> None:
    """只说了成交价 94900 和成交金额 1898，数量算出来是 0.02，并标成算出来的。"""
    built = record_of(check(complete(**amounts(price="94900", total="1898"))))

    assert built.quantity == Decimal("0.02")
    assert built.derived is Amount.QUANTITY


@pytest.mark.parametrize(
    ("total", "price", "quantity"),
    [
        ("100", "3", "33.33333333"),
        ("2", "3", "0.66666667"),
        ("100", "94900", "0.00105374"),
    ],
)
def test_quotient_that_does_not_come_out_even_is_rounded_half_up_to_eight_places(
    total: str, price: str, quantity: str
) -> None:
    """除不尽的商四舍五入到 8 位小数：成交价 3、成交金额 100 得数量 33.33333333；
    成交价 3、成交金额 2 得 0.66666667；成交价 94900、成交金额 100 得 0.00105374。
    """
    built = record_of(check(complete(**amounts(price=price, total=total))))

    assert written(built.quantity) == quantity
    assert built.derived is Amount.QUANTITY
    assert (built.price, built.total) == (Decimal(price), Decimal(total))


def test_price_that_does_not_come_out_even_is_rounded_the_same_way() -> None:
    """算成交价除不尽，也同样四舍五入到 8 位：数量 3、成交金额 100 得 33.33333333。"""
    built = record_of(check(complete(**amounts(quantity="3", total="100"))))

    assert written(built.price) == "33.33333333"
    assert built.derived is Amount.PRICE


def test_number_of_places_for_a_rounded_quotient_can_be_set() -> None:
    """除不尽时保留几位小数可以调：改成 4 位，成交价 3、成交金额 100 得数量 33.3333。"""
    settings = CheckSettings(derived_places=4)

    built = record_of(check(complete(**amounts(price="3", total="100")), settings=settings))

    assert written(built.quantity) == "33.3333"


def test_quotient_that_comes_out_even_is_kept_whole_even_past_the_usual_places() -> None:
    """除得尽的商整个留着，哪怕超过 8 位。
    成交价 1024、成交金额 1，得数量 0.0009765625（10 位）。
    """
    built = record_of(check(complete(**amounts(price="1024", total="1"))))

    assert written(built.quantity) == "0.0009765625"


def test_quotient_that_comes_out_even_but_too_long_for_the_ledger_is_rounded() -> None:
    """除得尽但位数超过账本能存的，也要四舍五入到 8 位：成交价 1048576、
    成交金额 1 得数量 0.00000095。"""
    # 1 除以 2 的 20 次方（1048576）除得尽，但要 20 位小数，比账本能存的多 2 位。
    built = record_of(check(complete(**amounts(price="1048576", total="1"))))

    assert written(built.quantity) == "0.00000095"


@pytest.mark.parametrize(
    ("quantity", "price", "total"),
    [
        ("0.000000001", "0.0000000005", "0.000000000000000001"),
        ("2.5", "0.000000000000000001", "0.000000000000000003"),
        ("1.123456789", "1.1234567891", "1.262155156862536200"),
    ],
)
def test_product_with_too_many_decimal_places_is_rounded_half_up_to_the_ledger_s_limit(
    quantity: str, price: str, total: str
) -> None:
    """乘出来的成交金额超过账本能存的 18 位小数，就四舍五入到 18 位。
    例如 2.5 乘 0.000000000000000001，得 2.5×10 的负 18 次方，进成 0.000000000000000003。
    """
    built = record_of(check(complete(**amounts(quantity=quantity, price=price))))

    assert built.total == Decimal(total)
    assert built.derived is Amount.TOTAL


@pytest.mark.parametrize(
    ("stated", "derived", "expected"),
    [
        (amounts(quantity="0.020", price="94900"), Amount.TOTAL, "1898"),
        (amounts(price="0.00000001", total="100"), Amount.QUANTITY, "10000000000"),
        (amounts(quantity="2.50", total="10.00"), Amount.PRICE, "4"),
    ],
)
def test_calculated_amount_is_written_plainly(
    stated: dict[str, Decimal | None], derived: Amount, expected: str
) -> None:
    """算出来的数写成普通数字，不带末尾多余的零，也不用科学计数法。
    例如数量 0.020、成交价 94900，成交金额写成 1898；成交价 0.00000001、成交金额 100，
    数量写成 10000000000。
    """
    built = record_of(check(complete(**stated)))

    assert built.derived is derived
    assert written(amount_of(built, derived)) == expected


def test_stated_amounts_are_kept_exactly_as_they_were_given() -> None:
    """用户说出口的数原样保留：数量 0.020 还是 0.020，成交价 94900.0 还是 94900.0。"""
    built = record_of(check(complete(**amounts(quantity="0.020", price="94900.0"))))

    assert (written(built.quantity), written(built.price)) == ("0.020", "94900.0")


@pytest.mark.parametrize(
    "stated",
    [amounts(quantity="0.02"), amounts(price="94900"), amounts(total="1898")],
)
def test_one_amount_alone_asks_for_one_more(stated: dict[str, Decimal | None]) -> None:
    """三个数里只说了一个（数量、成交价、成交金额各试一次），缺「再来一个」，没有违规。"""
    problems = problems_of(check(complete(**stated)))

    assert problems == DraftProblems(
        missing=(Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL,), violations=()
    )


def test_no_amount_at_all_asks_for_two() -> None:
    """三个数一个也没说，缺「再来两个」，没有违规。"""
    problems = problems_of(check(complete(**amounts())))

    assert problems == DraftProblems(missing=(Missing.TWO_OF_QUANTITY_PRICE_TOTAL,), violations=())


def test_amount_the_program_calculated_earlier_is_worked_out_again() -> None:
    """草稿里的成交金额 5 是程序以前算出来的，已经过时，重新算：
    数量 0.02 乘成交价 94900 得 1898。"""
    stale = complete(**amounts(quantity="0.02", price="94900", total="5"))
    stale = dataclasses.replace(stale, derived=frozenset({Amount.TOTAL}))

    built = record_of(check(stale))

    assert built.total == Decimal("1898")
    assert built.derived is Amount.TOTAL


def test_amounts_the_program_calculated_do_not_count_as_stated() -> None:
    """标成「程序算的」的数不算用户说的。
    三个数都有，但成交价和成交金额是算的，只剩数量算说了的，所以缺「再来一个」。"""
    draft = complete(**amounts(quantity="0.02", price="94900", total="1898"))
    draft = dataclasses.replace(draft, derived=frozenset({Amount.PRICE, Amount.TOTAL}))

    assert missing(draft) == (Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL,)


# --- 三个数都说了：必须对得上 -----------------------------------------------


@pytest.mark.parametrize("total", ["1898", "1898.005", "1897.995", "1898.01", "1897.99"])
def test_three_amounts_within_the_tolerance_pass_and_are_kept_as_stated(total: str) -> None:
    """三个数都说了，数量乘成交价（1898）和成交金额相差不超过 0.01，就通过。
    三个数都原样保留，不标算出来的。成交金额试了 1898、1898.005、1897.995、1898.01、1897.99。
    """
    built = record_of(check(complete(**amounts(quantity="0.02", price="94900", total=total))))

    assert (written(built.quantity), written(built.price), written(built.total)) == (
        "0.02",
        "94900",
        total,
    )
    assert built.derived is None


@pytest.mark.parametrize(
    "total", ["1900", "1898.02", "1897.98", "1898.010000000000000001", "18.98"]
)
def test_three_amounts_beyond_the_tolerance_disagree(total: str) -> None:
    """数量乘成交价（1898）和成交金额相差超过 0.01，就违规「对不上」，没有别的问题。
    成交金额试了 1900、1898.02、1897.98、1898.010000000000000001、18.98。
    """
    problems = problems_of(check(complete(**amounts(quantity="0.02", price="94900", total=total))))

    assert problems == DraftProblems(missing=(), violations=(Violation.AMOUNTS_DISAGREE,))


def test_tolerance_can_be_tightened() -> None:
    """允许的差可以收紧：改成 0 后，成交金额 1898.005 对不上；刚好 1898 照样通过。"""
    exact_only = CheckSettings(total_tolerance=Decimal("0"))
    close = complete(**amounts(quantity="0.02", price="94900", total="1898.005"))
    exact = complete(**amounts(quantity="0.02", price="94900", total="1898"))

    assert violations(close, settings=exact_only) == (Violation.AMOUNTS_DISAGREE,)
    assert record_of(check(exact, settings=exact_only)).derived is None


def test_amounts_the_ledger_s_own_arithmetic_would_refuse_are_refused() -> None:
    """这三个数完整乘开刚好差 0.01，本该通过，但账本只留乘积的 40 位有效数字，自己会拒收。
    所以这里也判「对不上」。
    """
    # 完整乘开，乘积和总数刚好差 0.01。
    # 账本只留乘积的 40 位有效数字。
    # 这里把乘积舍得离总数更远了一点点，所以账本自己会拒收这笔买卖。
    quantity = "5"
    price = "2000000000000000000000.001000000000000001"
    total = "9999999999999999999999.995000000000000005"
    assert Fraction(quantity) * Fraction(price) - Fraction(total) == Fraction(1, 100)

    stated = amounts(quantity=quantity, price=price, total=total)

    assert violations(complete(**stated)) == (Violation.AMOUNTS_DISAGREE,)


def test_arithmetic_does_not_depend_on_the_decimal_context_of_the_caller() -> None:
    """检查里的算术不受调用方当时的十进制算术环境影响。
    环境故意设得很粗，三种情况的结果仍对：乘积 1.2621551568625362，三个数都说了时不标算出来的，
    商 33.33333333。
    """
    # 精度这么粗、一舍入就报错的算术环境。
    # 检查要是回头去用它，算出的数会不对，或者算到一半停下。
    hostile = decimal.Context(prec=3, rounding=decimal.ROUND_DOWN)
    hostile.traps[decimal.Inexact] = True
    hostile.traps[decimal.Rounded] = True
    two_given = complete(**amounts(quantity="1.123456789", price="1.1234567891"))
    three_given = complete(**amounts(quantity="0.02", price="94900", total="1898.005"))
    quotient = complete(**amounts(price="3", total="100"))

    with decimal.localcontext(hostile):
        product_built = record_of(check(two_given))
        stated_built = record_of(check(three_given))
        quotient_built = record_of(check(quotient))

    assert written(product_built.total) == "1.2621551568625362"
    assert stated_built.derived is None
    assert written(quotient_built.quantity) == "33.33333333"


# --- 算出来的数也得是一笔没毛病的买卖 ---------------------------------------


def test_rounded_quotient_that_no_longer_matches_the_total_disagrees() -> None:
    """成交价 30000000、成交金额 1，数量舍入到 8 位成了 0.00000003，乘回去是 0.9，
    和成交金额 1 对不上。"""
    stated = amounts(price="30000000", total="1")

    assert violations(complete(**stated)) == (Violation.AMOUNTS_DISAGREE,)


def test_more_places_for_the_quotient_can_make_it_match_again() -> None:
    """把除不尽时保留的位数调到 18，同样的数量算成 0.000000033333333333，就对得上了。"""
    settings = CheckSettings(derived_places=18)

    built = record_of(check(complete(**amounts(price="30000000", total="1")), settings=settings))

    assert written(built.quantity) == "0.000000033333333333"


def test_calculated_amount_that_rounds_to_nothing_is_not_positive() -> None:
    """成交价 94900、成交金额 0.000000001，算出的数量舍入到 8 位成了 0，违规「数量不大于 0」。"""
    stated = amounts(price="94900", total="0.000000001")

    assert violations(complete(**stated)) == (Violation.QUANTITY_NOT_POSITIVE,)


def test_calculated_total_too_large_for_the_ledger_has_too_many_digits() -> None:
    """数量是 40 个 9、成交价 10，算出的成交金额位数超过账本上限，违规「成交金额位数太多」。"""
    stated = amounts(quantity="9" * 40, price="10")

    assert violations(complete(**stated)) == (Violation.TOTAL_TOO_MANY_DIGITS,)


# --- 正负 -------------------------------------------------------------------


@pytest.mark.parametrize("value", ["0", "-1", "-0.02", "0.000"])
@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("quantity", Violation.QUANTITY_NOT_POSITIVE),
        ("price", Violation.PRICE_NOT_POSITIVE),
        ("total", Violation.TOTAL_NOT_POSITIVE),
    ],
)
def test_amount_that_is_not_above_zero_is_a_violation(
    field: str, expected: Violation, value: str
) -> None:
    """数量、成交价、成交金额里有一个是 0、负数或 0.000，就违规「这个数不大于 0」。
    每次只有这一个违规。"""
    stated = {**amounts(quantity="0.02", price="94900", total="1898"), field: Decimal(value)}

    assert violations(complete(**stated)) == (expected,)


@pytest.mark.parametrize("fee", ["-0.01", "-2"])
def test_fee_below_zero_is_a_violation(fee: str) -> None:
    """手续费是负数（-0.01 或 -2），违规「手续费为负」，没有别的问题。"""
    problems = problems_of(check(complete(fee=Decimal(fee))))

    assert problems == DraftProblems(missing=(), violations=(Violation.FEE_NEGATIVE,))


# --- 位数：说出口的数，绝不悄悄舍入 -----------------------------------------

NINETEEN_PLACES = "0.0200000000000000001"
FORTY_ONE_DIGITS = "1" * 41


@pytest.mark.parametrize("value", [NINETEEN_PLACES, FORTY_ONE_DIGITS, "1" * 23 + "." + "1" * 18])
@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("quantity", Violation.QUANTITY_TOO_MANY_DIGITS),
        ("price", Violation.PRICE_TOO_MANY_DIGITS),
        ("total", Violation.TOTAL_TOO_MANY_DIGITS),
    ],
)
def test_stated_amount_with_too_many_digits_is_a_violation_and_nothing_else(
    field: str, expected: Violation, value: str
) -> None:
    """说出口的数位数超过账本上限（小数 19 位，或总共 41 位数字），违规「位数太多」。
    不悄悄舍入，也没有别的问题。数量、成交价、成交金额各试一次。
    """
    stated = {**amounts(quantity="0.02", price="94900", total="1898"), field: Decimal(value)}

    assert check(complete(**stated)) == DraftProblems(missing=(), violations=(expected,))


@pytest.mark.parametrize("fee", ["0.0000000000000000001", FORTY_ONE_DIGITS])
def test_fee_with_too_many_digits_is_a_violation(fee: str) -> None:
    """手续费位数超过账本上限（小数 19 位，或总共 41 位数字），违规「手续费位数太多」。"""
    assert violations(complete(fee=Decimal(fee))) == (Violation.FEE_TOO_MANY_DIGITS,)


def test_numbers_right_at_the_digit_limits_pass() -> None:
    """刚好踩在位数上限上的数能通过：数量 0.000000000000000001（18 位小数），
    成交价是 1 后面 39 个 0。
    成交金额算出来是 1 后面 21 个 0。
    """
    quantity = "0.000000000000000001"
    price = "1" + "0" * 39

    built = record_of(
        check(
            complete(**amounts(quantity=quantity, price=price), fee=Decimal("0." + "0" * 17 + "1"))
        )
    )

    assert built.total == Decimal("1" + "0" * 21)


def test_amount_with_too_many_digits_is_not_used_to_calculate_another() -> None:
    """数量位数太多（19 位小数），不拿它去算成交金额，只报「数量位数太多」这一个问题。"""
    stated = amounts(quantity=NINETEEN_PLACES, price="94900")

    assert check(complete(**stated)) == DraftProblems(
        missing=(), violations=(Violation.QUANTITY_TOO_MANY_DIGITS,)
    )


# --- 手续费 -----------------------------------------------------------------


def test_fee_that_was_never_stated_is_missing_even_when_its_coin_was() -> None:
    """没说手续费的数额，哪怕说了手续费币种 USDT，也缺「手续费」。"""
    assert missing(complete(fee=None, fee_coin="USDT")) == (Missing.FEE,)


@pytest.mark.parametrize("fee", ["0", "0.00", "-0"])
@pytest.mark.parametrize("fee_coin", [None, "", "USDT", "BTC", "NOSUCHCOIN", "某某币"])
def test_fee_of_zero_passes_and_is_recorded_in_usdt_whatever_coin_was_said(
    fee: str, fee_coin: str | None
) -> None:
    """手续费是 0（`0`、`0.00`、`-0`）时，不管手续费币种说成什么（没说、BTC、不存在的币、
    写不成代码的词），都通过。
    记录里手续费币种一律是 USDT（买卖计价的钱），数额不带负号。
    """
    built = record_of(check(complete(fee=Decimal(fee), fee_coin=fee_coin)))

    assert built.fee.is_zero()
    assert not built.fee.is_signed()
    assert built.fee_coin == "USDT"


@pytest.mark.parametrize("fee_coin", [None, "", "  "])
def test_fee_above_zero_without_its_coin_asks_for_the_coin(fee_coin: str | None) -> None:
    """手续费大于 0 却没说币种（`None`、空字符串、空格），缺「手续费币种」。"""
    problems = problems_of(check(complete(fee=Decimal("2"), fee_coin=fee_coin)))

    assert problems == DraftProblems(missing=(Missing.FEE_COIN,), violations=())


@pytest.mark.parametrize("fee_coin", ["BTC", "btc", "比特币"])
def test_fee_paid_in_the_traded_coin_passes(fee_coin: str) -> None:
    """手续费 0.0001 用买卖的币 BTC 付（`BTC`、`btc`、比特币），通过，手续费币种记成 `BTC`。"""
    built = record_of(check(complete(fee=Decimal("0.0001"), fee_coin=fee_coin)))

    assert (built.fee, built.fee_coin) == (Decimal("0.0001"), "BTC")


@pytest.mark.parametrize("fee_coin", ["USDT", "usdt", "U", "刀", "美元", "$"])
def test_fee_paid_in_any_word_for_usdt_is_recorded_in_usdt(fee_coin: str) -> None:
    """手续费用 USDT 的六种说法（`USDT`、`usdt`、`U`、刀、美元、`$`）付，都记成 USDT。"""
    assert record_of(check(complete(fee_coin=fee_coin))).fee_coin == "USDT"


def test_fee_paid_in_another_known_coin_passes() -> None:
    """手续费 0.003 用另一个已知的币 `bnb` 付，通过，记成 `BNB`。"""
    built = record_of(check(complete(fee=Decimal("0.003"), fee_coin="bnb")))

    assert built.fee_coin == "BNB"


def test_fee_paid_in_an_unseen_coin_needs_that_coin_confirmed() -> None:
    """手续费用没见过的币（`feecoin`）付，缺「确认手续费币种」；用户确认后通过，
    记成 `FEECOIN`。"""
    draft = complete(fee=Decimal("3"), fee_coin="feecoin")

    assert check(draft) == DraftProblems(missing=(Missing.FEE_COIN_CONFIRMATION,), violations=())
    assert record_of(check(draft, BUILT_IN_ASSETS.with_confirmed("FEECOIN"))).fee_coin == "FEECOIN"


@pytest.mark.parametrize("fee_coin", ["某某币", "FEE-COIN", "X" * 33])
def test_fee_coin_that_cannot_be_a_symbol_is_a_violation(fee_coin: str) -> None:
    """手续费币种写不成账本代码（「某某币」、`FEE-COIN`、33 个 `X`），
    违规「手续费币种写不成代码」。
    """
    problems = problems_of(check(complete(fee_coin=fee_coin)))

    assert problems == DraftProblems(missing=(), violations=(Violation.FEE_COIN_NOT_A_SYMBOL,))


def test_fee_in_the_same_unseen_coin_as_the_trade_asks_for_one_confirmation() -> None:
    """买卖的币和手续费币种是同一个没见过的币（`newcoin`），只要确认一次，缺的是「确认币」。
    确认后，币和手续费币种都记成 `NEWCOIN`。
    """
    draft = complete(coin="newcoin", quantity=Decimal("500"), fee=Decimal("1"), fee_coin="NEWCOIN")

    assert check(draft) == DraftProblems(missing=(Missing.COIN_CONFIRMATION,), violations=())
    built = record_of(check(draft, BUILT_IN_ASSETS.with_confirmed("newcoin")))
    assert (built.coin, built.fee_coin) == ("NEWCOIN", "NEWCOIN")


# --- 用买进的币付手续费 -----------------------------------------------------


@pytest.mark.parametrize("fee", ["0.02", "0.03", "5"])
def test_buy_fee_in_the_bought_coin_must_be_below_the_quantity(fee: str) -> None:
    """买入时，用买进的币付手续费，必须比数量少。数量 0.02，手续费 0.02、0.03、
    5 都违规「手续费不小于数量」。"""
    draft = complete(quantity=Decimal("0.02"), fee=Decimal(fee), fee_coin="BTC")

    assert check(draft) == DraftProblems(missing=(), violations=(Violation.FEE_NOT_BELOW_QUANTITY,))


def test_buy_fee_in_the_bought_coin_just_below_the_quantity_passes() -> None:
    """买入数量 0.02，用买进的币付 0.019999 的手续费，比数量少，通过。"""
    draft = complete(quantity=Decimal("0.02"), fee=Decimal("0.019999"), fee_coin="BTC")

    assert record_of(check(draft)).fee == Decimal("0.019999")


def test_fee_is_compared_with_a_quantity_the_program_calculated() -> None:
    """数量是算出来的（成交价 94900、成交金额 1898 得 0.02）时，手续费 0.02 BTC 也和它比，
    违规。"""
    stated = amounts(price="94900", total="1898")

    draft = complete(**stated, fee=Decimal("0.02"), fee_coin="BTC")

    assert violations(draft) == (Violation.FEE_NOT_BELOW_QUANTITY,)


def test_sell_fee_in_the_sold_coin_may_reach_the_quantity() -> None:
    """卖出时，用卖掉的币付手续费，可以等于数量（都是 0.02），通过。"""
    draft = complete(side=Side.SELL, quantity=Decimal("0.02"), fee=Decimal("0.02"), fee_coin="BTC")

    assert record_of(check(draft)).fee_coin == "BTC"


@pytest.mark.parametrize("fee_coin", ["USDT", "BNB"])
def test_buy_fee_in_some_other_coin_may_exceed_the_quantity(fee_coin: str) -> None:
    """买入时，用别的币（USDT、BNB）付手续费，数额 5 比数量 0.02 大也可以。"""
    draft = complete(quantity=Decimal("0.02"), fee=Decimal("5"), fee_coin=fee_coin)

    assert record_of(check(draft)).fee == Decimal("5")


# --- 币 ---------------------------------------------------------------------


@pytest.mark.parametrize(("spoken", "symbol"), [("PEPE2", "PEPE2"), (" pepe2 ", "PEPE2")])
def test_unseen_coin_needs_confirming_and_passes_once_confirmed(spoken: str, symbol: str) -> None:
    """没见过的币（`PEPE2`，前后带空格也一样）缺「确认币」；用户确认后通过，记成 `PEPE2`。"""
    draft = complete(coin=spoken)

    assert check(draft) == DraftProblems(missing=(Missing.COIN_CONFIRMATION,), violations=())
    assert record_of(check(draft, BUILT_IN_ASSETS.with_confirmed(spoken))).coin == symbol


@pytest.mark.parametrize("spoken", ["USDT", "usdt", "U", "刀", "美元"])
def test_usdt_cannot_be_the_coin_that_is_traded(spoken: str) -> None:
    """买卖的币本身不能是 USDT（`USDT`、`usdt`、`U`、刀、美元），违规「币是 USDT」。"""
    problems = problems_of(check(complete(coin=spoken)))

    assert problems == DraftProblems(missing=(), violations=(Violation.COIN_IS_USDT,))


@pytest.mark.parametrize("spoken", ["某某币", "BT-C", "BTC/USDT", "X" * 33])
def test_coin_that_cannot_be_a_ledger_symbol_is_a_violation(spoken: str) -> None:
    """写不成账本代码的币（「某某币」、`BT-C`、`BTC/USDT`、33 个 `X`），违规「币写不成代码」。"""
    problems = problems_of(check(complete(coin=spoken)))

    assert problems == DraftProblems(missing=(), violations=(Violation.COIN_NOT_A_SYMBOL,))


# --- 计价的钱 ---------------------------------------------------------------


@pytest.mark.parametrize("quote", [None, "", "USDT", "usdt", "U", "刀", "美元", "美金", "$", "USD"])
def test_no_quote_word_or_a_word_for_usdt_passes(quote: str | None) -> None:
    """没说计价的钱，或说的是 USDT 的各种说法（`U`、刀、美元、美金、`$`、`USD`），都通过。"""
    assert isinstance(check(complete(quote=quote)), TradeRecord)


@pytest.mark.parametrize("quote", ["BTC", "ETH", "USDC", "CNY", "EUR", "元", "块", "人民币"])
def test_any_other_quote_word_is_not_supported(quote: str) -> None:
    """计价的钱是 USDT 以外的（`BTC`、`ETH`、`USDC`、`CNY`、`EUR`、元、块、人民币），
    违规「不支持这种计价」。"""
    problems = problems_of(check(complete(quote=quote)))

    assert problems == DraftProblems(missing=(), violations=(Violation.UNSUPPORTED_QUOTE,))


# --- 时间：不能是将来 -------------------------------------------------------


@pytest.mark.parametrize("occurred", [at(9, 40), at(11, 59, 59), at(12, 0), at(0, 0)])
def test_moment_up_to_now_passes(occurred: OccurredTime) -> None:
    """现在是 2026-10-04 12:00。9:40、11:59:59、12:00、0:00 都不晚于现在，通过，
    记录里的时间不变。"""
    assert record_of(check(complete(occurred=occurred))).occurred == occurred


@pytest.mark.parametrize("occurred", [at(12, 0, 30), at(12, 1)])
def test_moment_within_the_grace_after_now_passes(occurred: OccurredTime) -> None:
    """比现在晚、但在默认允许的 1 分钟以内（12:00:30、12:01），通过。"""
    assert isinstance(check(complete(occurred=occurred)), TradeRecord)


@pytest.mark.parametrize("occurred", [at(12, 1, 1), at(12, 2), at(23, 59)])
def test_moment_beyond_the_grace_is_in_the_future(occurred: OccurredTime) -> None:
    """比现在晚超过 1 分钟（12:01:01、12:02、23:59），违规「在将来」，没有别的问题。"""
    problems = problems_of(check(complete(occurred=occurred)))

    assert problems == DraftProblems(missing=(), violations=(Violation.IN_THE_FUTURE,))


def test_grace_can_be_set() -> None:
    """允许比现在晚多久可以调：改成 0，12:00:01 是将来，12:00 不是。
    改成 10 分钟，12:10 通过，12:11 是将来。
    """
    none_at_all = CheckSettings(future_grace=timedelta(0))
    ten_minutes = CheckSettings(future_grace=timedelta(minutes=10))

    assert violations(complete(occurred=at(12, 0, 1)), settings=none_at_all) == (
        Violation.IN_THE_FUTURE,
    )
    assert isinstance(check(complete(occurred=at(12, 0)), settings=none_at_all), TradeRecord)
    assert isinstance(check(complete(occurred=at(12, 10)), settings=ten_minutes), TradeRecord)
    assert violations(complete(occurred=at(12, 11)), settings=ten_minutes) == (
        Violation.IN_THE_FUTURE,
    )


@pytest.mark.parametrize("day", [date(2026, 10, 4), date(2026, 10, 3), date(2020, 1, 1)])
def test_day_up_to_today_passes(day: date) -> None:
    """只记到天的时间，不晚于今天（10 月 4 日、10 月 3 日、2020-01-01）都通过。"""
    assert isinstance(check(complete(occurred=on(day))), TradeRecord)


def test_day_after_today_is_in_the_future_whatever_the_grace() -> None:
    """只记到天的时间，晚于今天（10 月 5 日）就是将来；允许的时间设成 3 天也一样。"""
    generous = CheckSettings(future_grace=timedelta(days=3))
    tomorrow = complete(occurred=on(date(2026, 10, 5)))

    assert violations(tomorrow) == (Violation.IN_THE_FUTURE,)
    assert violations(tomorrow, settings=generous) == (Violation.IN_THE_FUTURE,)


def test_today_is_the_date_in_the_zone_of_the_trade() -> None:
    """「今天」按买卖自己的时区算。现在是布达佩斯 10 月 4 日 23:30，
    布达佩斯的 10 月 5 日是将来；
    上海的 10 月 5 日（这时已是 5 日早上）不是。
    """
    late_evening = datetime(2026, 10, 4, 23, 30, tzinfo=ZoneInfo(BUDAPEST))
    fifth = date(2026, 10, 5)

    assert violations(complete(occurred=on(fifth)), now=late_evening) == (Violation.IN_THE_FUTURE,)
    assert isinstance(
        check(complete(occurred=on(fifth, zone=SHANGHAI)), now=late_evening), TradeRecord
    )


def test_moments_are_compared_as_instants_not_as_wall_clock_readings() -> None:
    """时刻按真正的先后比，不看墙上钟点的数字。现在是布达佩斯 12:00（上海 18:00），
    上海 17:30 通过，上海 18:30 是将来。"""
    earlier_instant = at(17, 30, zone=SHANGHAI)
    later_instant = at(18, 30, zone=SHANGHAI)

    assert isinstance(check(complete(occurred=earlier_instant)), TradeRecord)
    assert violations(complete(occurred=later_instant)) == (Violation.IN_THE_FUTURE,)


def test_the_hour_that_repeats_is_told_apart_by_its_offset() -> None:
    """拨慢那天（2026-10-25）02:30 出现两次，靠偏移分开。现在是第一次的 02:45 时，
    第一次的 02:30 通过；
    第二次出现的 02:30 比现在晚，是将来。
    """
    zone = ZoneInfo(BUDAPEST)
    first_reading = datetime(2026, 10, 25, 2, 30, tzinfo=zone, fold=0)
    second_reading = datetime(2026, 10, 25, 2, 30, tzinfo=zone, fold=1)
    between = datetime(2026, 10, 25, 2, 45, tzinfo=zone, fold=0)

    past = complete(occurred=OccurredTime(first_reading, TimePrecision.MINUTE, BUDAPEST))
    ahead = complete(occurred=OccurredTime(second_reading, TimePrecision.MINUTE, BUDAPEST))

    assert isinstance(check(past, now=between), TradeRecord)
    assert violations(ahead, now=between) == (Violation.IN_THE_FUTURE,)


def test_now_given_in_utc_works_the_same() -> None:
    """「现在」用 UTC 写，结果和用布达佩斯写一样：12:01 通过，12:02 是将来。"""
    now_utc = NOW.astimezone(timezone.utc)

    assert isinstance(check(complete(occurred=at(12, 1)), now=now_utc), TradeRecord)
    assert violations(complete(occurred=at(12, 2)), now=now_utc) == (Violation.IN_THE_FUTURE,)


@pytest.mark.parametrize("draft", [complete(), complete(occurred=None), TradeDraft()])
def test_now_without_an_offset_is_a_mistake_by_the_caller(draft: TradeDraft) -> None:
    """传进去的「现在」不带偏移，是调用方写错了，报 `ValueError`。
    草稿是完整的、缺发生时间的还是空的，都一样。"""
    with pytest.raises(ValueError, match="offset"):
        check(draft, now=datetime(2026, 10, 4, 12, 0))


# --- 自由文字 ---------------------------------------------------------------


@pytest.mark.parametrize("raw_text", ["", "   ", "\n\t", "\N{IDEOGRAPHIC SPACE}"])
def test_original_text_with_nothing_in_it_is_a_violation(raw_text: str) -> None:
    """原话里什么也没有（空字符串、空格、换行制表、全角空格），违规「原话为空」。"""
    problems = problems_of(check(complete(raw_text=raw_text)))

    assert problems == DraftProblems(missing=(), violations=(Violation.RAW_TEXT_EMPTY,))


@pytest.mark.parametrize(
    ("field", "limit", "expected"),
    [
        ("raw_text", 16_384, Violation.RAW_TEXT_TOO_LONG),
        ("note", 4_096, Violation.NOTE_TOO_LONG),
        ("platform", 128, Violation.PLATFORM_TOO_LONG),
    ],
)
def test_text_may_reach_its_limit_but_not_pass_it(
    field: str, limit: int, expected: Violation
) -> None:
    """原话、备注、平台都有长度上限（16384、4096、128 个字符）。刚好到上限通过，
    多一个字符就违规。"""
    at_limit = complete(**{field: "x" * limit})
    one_over = complete(**{field: "x" * (limit + 1)})

    assert getattr(record_of(check(at_limit)), field) == "x" * limit
    assert check(one_over) == DraftProblems(missing=(), violations=(expected,))


@pytest.mark.parametrize(
    ("field", "limit", "expected"),
    [
        ("raw_text", 16_384, Violation.RAW_TEXT_TOO_LONG),
        ("note", 4_096, Violation.NOTE_TOO_LONG),
        ("platform", 128, Violation.PLATFORM_TOO_LONG),
    ],
)
def test_emoji_counts_as_two_toward_the_limit_as_it_does_in_the_ledger(
    field: str, limit: int, expected: Violation
) -> None:
    """一个表情符号算 2 个字符，和账本一样。
    末尾放一个表情，凑满上限的通过；字符串长度刚好等于上限，但算上表情是 2，就超了，违规。
    """
    fits = "x" * (limit - 2) + GRINNING_FACE
    one_over = "x" * (limit - 1) + GRINNING_FACE

    assert len(one_over) == limit
    assert getattr(record_of(check(complete(**{field: fits}))), field) == fits
    assert check(complete(**{field: one_over})) == DraftProblems(missing=(), violations=(expected,))


@pytest.mark.parametrize(
    ("platform", "recorded"),
    [
        ("  OKX ", "OKX"),
        ("\tBinance\n", "Binance"),
        ("\N{IDEOGRAPHIC SPACE}币安\N{IDEOGRAPHIC SPACE}", "币安"),
        ("Gate io", "Gate io"),
        (" " + "p" * 128 + " ", "p" * 128),
    ],
)
def test_platform_is_recorded_without_surrounding_whitespace(platform: str, recorded: str) -> None:
    """平台记下时去掉前后的空白（包括制表、换行、全角空格），中间的空格保留。
    去掉空白后刚好 128 个字符的，也通过。
    """
    assert record_of(check(complete(platform=platform))).platform == recorded


@pytest.mark.parametrize("platform", ["", "   ", "\t\n", "\N{IDEOGRAPHIC SPACE}"])
def test_platform_made_of_whitespace_counts_as_not_given(platform: str) -> None:
    """平台只有空白，等于没给，记录里是 `None`。"""
    assert record_of(check(complete(platform=platform))).platform is None


# --- 几个问题一起出现 -------------------------------------------------------


def test_two_violations_in_one_draft_are_both_reported() -> None:
    """一份草稿同时有两个违规（成交价为负、发生时间在将来），两个都报，不只报第一个。"""
    draft = complete(price=Decimal("-94900"), occurred=at(18, 0))

    assert check(draft) == DraftProblems(
        missing=(), violations=(Violation.PRICE_NOT_POSITIVE, Violation.IN_THE_FUTURE)
    )


def test_missing_fields_and_violations_are_reported_together() -> None:
    """缺的和违规的一起报：缺「确认币」「手续费」；违规是计价币不支持、成交价为负、在将来。"""
    draft = complete(
        coin="pepe2", fee=None, price=Decimal("-94900"), occurred=at(18, 0), quote="CNY"
    )

    assert check(draft) == DraftProblems(
        missing=(Missing.COIN_CONFIRMATION, Missing.FEE),
        violations=(
            Violation.UNSUPPORTED_QUOTE,
            Violation.PRICE_NOT_POSITIVE,
            Violation.IN_THE_FUTURE,
        ),
    )


def test_draft_wrong_in_every_way_reports_every_problem_in_the_fixed_order() -> None:
    """一份样样出错的草稿，缺的两项、违规的九项一次报齐，各按枚举里写的顺序排。"""
    draft = TradeDraft(
        coin="某某币",
        quantity=Decimal("-1"),
        quote="块",
        fee=Decimal("-0.0000000000000000001"),
        occurred=on(date(2026, 10, 5)),
        platform="p" * 129,
        note="n" * 4097,
        raw_text="",
    )

    assert check(draft) == DraftProblems(
        missing=(Missing.SIDE, Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL),
        violations=(
            Violation.COIN_NOT_A_SYMBOL,
            Violation.UNSUPPORTED_QUOTE,
            Violation.QUANTITY_NOT_POSITIVE,
            Violation.FEE_NEGATIVE,
            Violation.FEE_TOO_MANY_DIGITS,
            Violation.IN_THE_FUTURE,
            Violation.PLATFORM_TOO_LONG,
            Violation.NOTE_TOO_LONG,
            Violation.RAW_TEXT_EMPTY,
        ),
    )


def test_order_of_the_lists_does_not_depend_on_the_order_problems_were_found_in() -> None:
    """清单的顺序只看枚举里的顺序，和发现问题的先后无关。
    数量位数太多、成交价为负，成交价的毛病排在前面。"""
    # 先看数量、后看成交价，但成交价的毛病在枚举里写得更靠前，所以排在前面。
    stated = amounts(quantity=NINETEEN_PLACES, price="-94900")

    assert violations(complete(**stated)) == (
        Violation.PRICE_NOT_POSITIVE,
        Violation.QUANTITY_TOO_MANY_DIGITS,
    )


def test_problems_are_listed_in_the_order_the_enumerations_are_written() -> None:
    """两张清单的成员和先后顺序恰好是这样：缺的 11 种、违规的 24 种。增减或调顺序，
    这条都会变红。"""
    assert [item.name for item in Missing] == [
        "SIDE",
        "COIN",
        "COIN_CONFIRMATION",
        "TWO_OF_QUANTITY_PRICE_TOTAL",
        "ONE_MORE_OF_QUANTITY_PRICE_TOTAL",
        "FEE",
        "FEE_COIN",
        "FEE_COIN_CONFIRMATION",
        "OCCURRED",
        "RAW_TEXT",
        "QUOTE",
    ]
    assert [item.name for item in Violation] == [
        "COIN_IS_USDT",
        "COIN_NOT_A_SYMBOL",
        "UNSUPPORTED_QUOTE",
        "QUANTITY_NOT_POSITIVE",
        "PRICE_NOT_POSITIVE",
        "TOTAL_NOT_POSITIVE",
        "QUANTITY_TOO_MANY_DIGITS",
        "PRICE_TOO_MANY_DIGITS",
        "TOTAL_TOO_MANY_DIGITS",
        "AMOUNTS_DISAGREE",
        "FEE_NEGATIVE",
        "FEE_TOO_MANY_DIGITS",
        "FEE_COIN_NOT_A_SYMBOL",
        "FEE_NOT_BELOW_QUANTITY",
        "IN_THE_FUTURE",
        "OFFSET_HAS_SECONDS",
        "PLATFORM_TOO_LONG",
        "NOTE_TOO_LONG",
        "RAW_TEXT_EMPTY",
        "RAW_TEXT_TOO_LONG",
        "COIN_IS_PRICING_MONEY",
        "QUOTE_CANNOT_PRICE",
        "ASSET_NOT_IN_LEDGER",
        "FEE_ASSET_NOT_IN_LEDGER",
    ]


def test_checking_a_draft_leaves_it_as_it_was() -> None:
    """检查草稿不改它：平台前后带空格的草稿，检查前后各字段都一样。"""
    draft = complete(platform="  OKX ")
    before = dataclasses.asdict(draft)

    check(draft)

    assert dataclasses.asdict(draft) == before


# --- 可调的设置 -------------------------------------------------------------


def test_default_settings_are_the_named_defaults() -> None:
    """默认设置是：除不尽保留 8 位小数，三个数最多差 0.01，允许比现在晚 1 分钟。"""
    assert DEFAULT_DERIVED_PLACES == 8
    assert timedelta(minutes=1) == DEFAULT_FUTURE_GRACE
    assert CheckSettings() == DEFAULT_SETTINGS
    assert (
        DEFAULT_SETTINGS.derived_places,
        DEFAULT_SETTINGS.total_tolerance,
        DEFAULT_SETTINGS.future_grace,
    ) == (8, Decimal("0.01"), timedelta(minutes=1))


@pytest.mark.parametrize("places", [-1, 19, 100])
def test_places_outside_what_the_ledger_can_hold_are_refused(places: int) -> None:
    """除不尽保留的位数超出 0 到 18（-1、19、100），报 `ValueError`。"""
    with pytest.raises(ValueError, match="derived_places"):
        CheckSettings(derived_places=places)


@pytest.mark.parametrize("places", [0, 18])
def test_places_at_either_end_of_the_range_are_accepted(places: int) -> None:
    """保留 0 位和 18 位，正好是范围的两头，都收下。"""
    assert CheckSettings(derived_places=places).derived_places == places


@pytest.mark.parametrize("tolerance", ["-0.01", "0.02", "1", "NaN", "Infinity"])
def test_tolerance_looser_than_the_ledger_s_or_not_a_number_is_refused(tolerance: str) -> None:
    """三个数允许的差，比账本的 0.01 松（0.02、1）、是负数，或不是数（`NaN`、`Infinity`），
    报 `ValueError`。"""
    with pytest.raises(ValueError, match="total_tolerance"):
        CheckSettings(total_tolerance=Decimal(tolerance))


def test_grace_below_zero_is_refused() -> None:
    """允许比现在晚的时间是负数，报 `ValueError`。"""
    with pytest.raises(ValueError, match="future_grace"):
        CheckSettings(future_grace=timedelta(seconds=-1))
