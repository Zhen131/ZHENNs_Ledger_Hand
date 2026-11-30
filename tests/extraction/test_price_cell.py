"""这个文件测「数字格子怎么读」，分两块。
一块是成交价带「一个」「一股」的说法：「一个65000」读成 65000。
另一块是有两种读法的说法：「30万一个」可能是 301000，也可能是一个 30 万。
先直接测 `read_amount`，再经 `extract` 用假模型测。
它存在是为了防两种错：把有歧义的数读成其中一个值，把成交价里的「一个」读歪。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS, AssetTable
from ledger_hand.core.ledger_table import table_of
from ledger_hand.core.numbers import (
    AmountReading,
    Doubt,
    NotANumber,
    Recognised,
    Unsure,
    read_amount,
    read_number,
)
from ledger_hand.extraction.extractor import Extracted
from ledger_hand.extraction.issues import IssueKind
from ledger_hand.extraction.reply_table import Field
from ledger_hand.ledger.demo_euro import DEMO_EURO_ASSETS
from tests.extraction.scripted_runs import row, run, table

_EURO = table_of(DEMO_EURO_ASSETS)
assert _EURO is not None
# 带欧元的示范账本资产表：有股票，「股」算量词，也有各种钱。
EURO: AssetTable = _EURO


def read(text: str, assets: AssetTable = BUILT_IN_ASSETS) -> object:
    """这个函数按 `assets` 里的单位词和量词，把一段文字当成交价读，交回读法。"""
    units = (*assets.extra_units, *assets.money_units)
    return read_amount(text, units, tuple(assets.extra_units), price=True).reading


@pytest.mark.parametrize(
    ("text", "assets", "value", "unit"),
    [
        ("一个65000", BUILT_IN_ASSETS, "65000", None),
        ("65000一个", BUILT_IN_ASSETS, "65000", None),
        ("412.5美元一股", EURO, "412.5", "美元"),
        ("一股70.5美元", EURO, "70.5", "美元"),
        ("每股69.5美元", EURO, "69.5", "美元"),
        ("2650 USDT一个", BUILT_IN_ASSETS, "2650", "USDT"),
        ("412.5 USD each", EURO, "412.5", "USD"),
        ("0.5一个", BUILT_IN_ASSETS, "0.5", None),
        ("六万五一个", BUILT_IN_ASSETS, "65000", None),
    ],
)
def test_a_price_said_with_a_piece_is_read_as_the_price_of_one(
    text: str, assets: AssetTable, value: str, unit: str | None
) -> None:
    """成交价带「一个」「一股」「each」这种说法时，读成一个的成交价，九组。
    例如「一个65000」→ 65000，「412.5美元一股」→ 412.5 美元，「六万五一个」→ 65000。
    """
    assert read(text, assets) == Recognised(Decimal(value), unit)


@pytest.mark.parametrize(
    ("text", "assets"),
    [
        ("30万一个", BUILT_IN_ASSETS),
        ("两万一个", BUILT_IN_ASSETS),
        ("一万一个", BUILT_IN_ASSETS),
        ("一千一个", BUILT_IN_ASSETS),
        ("三千一个", BUILT_IN_ASSETS),
        ("十一个", BUILT_IN_ASSETS),
        ("一百一十一个", BUILT_IN_ASSETS),
        ("一百一十一股", EURO),
    ],
)
def test_a_price_that_reads_two_ways_is_not_read_either_way(text: str, assets: AssetTable) -> None:
    """成交价有两种读法时，两种都不取，答「说法定不下来」，八组。
    例如「30万一个」（301000，或一个 30 万）、「十一个」（11，或一个 10）。
    """
    assert read(text, assets) == Unsure(Doubt.UNCLEAR_WORDING)


@pytest.mark.parametrize("text", ["一个", "一 个", "一个ETH", "一个65000一个"])
def test_a_piece_with_no_price_beside_it_is_not_a_price(text: str) -> None:
    """成交价里有「一个」，去掉它后剩下的读不出数时，不算数，四组。
    例如「一个」「一 个」「一个ETH」，还有两头都带「一个」的「一个65000一个」。
    """
    assert read(text) == NotANumber()


def test_a_piece_beside_an_approximate_price_keeps_the_readers_reason() -> None:
    """「一个65000左右」是大概的数，成交价读不出，原因保留为「大概」，不是「说法对不上」。"""
    assert read("一个65000左右") == Unsure(Doubt.APPROXIMATE)


@pytest.mark.parametrize(
    ("text", "assets", "value", "unit"),
    [
        ("30万一", BUILT_IN_ASSETS, "301000", None),
        ("三千一", BUILT_IN_ASSETS, "3100", None),
        ("一", BUILT_IN_ASSETS, "1", None),
        ("一万", BUILT_IN_ASSETS, "10000", None),
        ("1个", BUILT_IN_ASSETS, "1", "个"),
        ("1 share", EURO, "1", "share"),
    ],
)
def test_a_price_without_a_piece_is_read_as_before(
    text: str, assets: AssetTable, value: str, unit: str | None
) -> None:
    """成交价里没有「一个」这种说法时，照原来的读法，六组。
    例如「30万一」→ 301000，「三千一」→ 3100，「1个」→ 1 个，「1 share」→ 1 share。
    """
    assert read(text, assets) == Recognised(Decimal(value), unit)


def test_a_coin_name_is_no_counter_for_a_price() -> None:
    """币名不当「一个」的量词：成交价「一BTC」读成 1，单位 BTC。"""
    units = ("BTC",)

    assert read_amount("一BTC", units, price=True).reading == Recognised(Decimal("1"), "BTC")


def test_where_the_price_was_read_from_leaves_the_a_piece_out() -> None:
    """成交价读出的位置不含「一个」（从 0 数）。
    「一个65000」起点 2、终点 7，「65000」起点 0、终点 5。"""
    one_piece = read_amount("一个65000", price=True)
    whole = read_amount("65000", price=True)
    assert (one_piece.start, one_piece.end) == (2, 7)
    assert (whole.start, whole.end) == (0, 5)


# --- 有两种读法的说法，在哪个格子都一样 -----------------------------------


def amount(text: str, assets: AssetTable = BUILT_IN_ASSETS) -> object:
    """这个函数按 `assets` 里的词，把一段文字当数量、成交金额或手续费读，交回读法。"""
    units = (*assets.extra_units, *assets.money_units, "BTC")
    return read_amount(text, units, tuple(assets.extra_units))


@pytest.mark.parametrize(
    ("text", "assets"),
    [
        ("30万一个", BUILT_IN_ASSETS),
        ("30 万一个", BUILT_IN_ASSETS),
        ("三十万一个", BUILT_IN_ASSETS),
        ("30万一 个", BUILT_IN_ASSETS),
        ("30万 一 个", BUILT_IN_ASSETS),
        ("30万1个", BUILT_IN_ASSETS),
        ("30 万 1 个", BUILT_IN_ASSETS),
        ("30万１个", BUILT_IN_ASSETS),
        ("30万一个BTC", BUILT_IN_ASSETS),
        ("两万一个", BUILT_IN_ASSETS),
        ("一千一个", BUILT_IN_ASSETS),
        ("三万一个", BUILT_IN_ASSETS),
        ("三千一股", EURO),
    ],
)
def test_a_one_after_a_place_with_a_counter_after_it_reads_two_ways_in_any_cell(
    text: str, assets: AssetTable
) -> None:
    """万、千、百、亿后面接「一」或「1」再接量词时，数量、成交金额、手续费也有两种读法。
    十三组，例如「30万一个」「三十万一个」「30万1个」「三千一股」，都读不定，整段都算。
    这里不按成交价读，没有「一个」的拆法。
    """
    read_as = amount(text, assets)

    assert read_as == AmountReading(Unsure(Doubt.UNCLEAR_WORDING), 0, len(text), two_ways=True)


@pytest.mark.parametrize(
    "text",
    [
        "30万一",
        "三万一U",
        "十一个",
        "二十一个",
        "两万零一个",
        "一百一十一个",
        "零点零一五二六三九一个",
        "3万一千",
        "一万一",
        "一万一个月",
        "千一个",
        "30萬一個",
    ],
)
def test_any_other_wording_of_a_cell_is_read_whole(text: str) -> None:
    """不属于两种读法的说法，整段照 `read_number` 读，十二组。
    例如「30万一」「十一个」「一万一」「3万一千」「30萬一個」。
    """
    units = (*BUILT_IN_ASSETS.extra_units, *BUILT_IN_ASSETS.money_units, "BTC")

    assert amount(text) == AmountReading(read_number(text, extra_units=units), 0, len(text))


@pytest.mark.parametrize("text", ["30万一个BTC", "30万1个"])
def test_a_price_with_a_counter_and_more_after_it_reads_two_ways(text: str) -> None:
    """成交价「30万一个BTC」「30万1个」，量词后面还有字或「一」写成 1 时，也读不定。"""
    assert read(text) == Unsure(Doubt.UNCLEAR_WORDING)


def test_a_prices_counter_is_a_unit_of_the_whole_even_when_not_passed_as_one() -> None:
    """成交价「三千一股」，「股」只当量词传进去、没当单位词传时，也读成两种读法。"""
    reading = read_amount("三千一股", counters=("股",), price=True)

    assert reading.two_ways


# --- 经过 extract 抽取 ------------------------------------------------------------


def extracted(passage: str, cells: dict[str, str], assets: AssetTable) -> Extracted:
    """这个函数让假模型回 `cells` 这一行，交回抽取的结果。"""
    result, _ = run(passage, table(cells), assets=assets)
    assert isinstance(result, Extracted)
    return result


def issue_kinds(result: Extracted) -> list[IssueKind]:
    """这个函数列出抽取结果里成交价这一栏的提醒种类。"""
    return [issue.kind for issue in result.issues if issue.field is Field.PRICE]


def test_a_copied_price_with_a_piece_fills_the_price_and_its_money() -> None:
    """模型抄的成交价是「一股70.5美元」时，草稿的成交价是 70.5，币种是美元，没有成交价的提醒。"""
    passage = "2026年9月24号15点30分在IBKR买了2股KO，一股70.5美元"
    cells = row(side="buy", coin="KO", quantity="2股", price="一股70.5美元")

    result = extracted(passage, cells, EURO)

    assert result.drafts[0].price == Decimal("70.5")
    assert result.drafts[0].quote == "美元"
    assert issue_kinds(result) == []


def test_the_three_numbers_said_are_kept_when_the_price_had_a_piece() -> None:
    """成交价带「一个65000」时，数量、成交价和成交金额三个数都留着。
    数量 0.1，成交价 65000，成交金额 6000。
    """
    passage = "2026年9月20号11点在Binance买了0.1个BTC，一个65000，一共6000 USDT，手续费5 USDT"
    cells = row(
        side="buy",
        coin="BTC",
        quantity="0.1个BTC",
        price="一个65000",
        total="6000 USDT",
        fee="5 USDT",
        time="2026年9月20号11点",
        platform="Binance",
    )

    draft = extracted(passage, cells, EURO).drafts[0]

    assert (draft.quantity, draft.price, draft.total) == (
        Decimal("0.1"),
        Decimal("65000"),
        Decimal("6000"),
    )


@pytest.mark.parametrize(
    ("field", "passage"),
    [
        ("quantity", "买了30万一个BTC，价格70"),
        ("price", "买了0.1个BTC，30万一个"),
        ("total", "买了0.1个BTC，一共30万一个"),
        ("fee", "买了0.1个BTC，价格70，手续费30万一个"),
    ],
)
def test_a_cell_that_reads_two_ways_is_left_empty_and_its_number_named(
    field: str, passage: str
) -> None:
    """哪个格子写「30万一个」，那一栏就留空，并提醒这个数读不定。
    四组：数量、成交价、成交金额、手续费。还会提醒没用上的数是「30万一」。
    """
    cells = {"quantity": "0.1个BTC", "price": "70", field: "30万一个"}
    if field == "total":
        del cells["price"]

    result = extracted(passage, row(side="buy", coin="BTC", **cells), BUILT_IN_ASSETS)

    assert getattr(result.drafts[0], field) is None
    unsure = [issue.field for issue in result.issues if issue.kind is IssueKind.NUMBER_UNSURE]
    assert unsure == [Field(field)]
    left = [issue.numbers for issue in result.issues if issue.kind is IssueKind.NUMBERS_LEFT_OVER]
    assert left == [("30万一",)]


def test_a_quantity_cell_is_not_read_as_a_price() -> None:
    """数量格子写「一个BTC」，读成数量 1，不按成交价来读。"""
    passage = "买了一个BTC，价格65000"
    cells = row(side="buy", coin="BTC", quantity="一个BTC", price="65000")

    assert extracted(passage, cells, BUILT_IN_ASSETS).drafts[0].quantity == Decimal("1")
