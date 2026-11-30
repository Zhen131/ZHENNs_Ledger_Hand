"""这个文件测「模型回的一行变成一份草稿」。
测的是数后面的单位怎么用，币怎么认，原话自己的字怎么放。
成交价、成交金额和手续费后面的单位能填货币那一格，对不上就提醒。
数量后面的单位只用来查，不拿来填。
它存在是为了防止单位被悄悄用错，或原话被改写。原话和行都是编的。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.coins import BUILT_IN_TABLE
from ledger_hand.core.trade import Side
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.passage import Passage
from ledger_hand.extraction.reply_parser import ReplyRow
from ledger_hand.extraction.reply_table import Field
from ledger_hand.extraction.row_draft import RowDraft, Surroundings, draft_from_row
from tests.extraction.scripted_runs import NOW, ZONE


def made(passage: str, side: Side | None = Side.BUY, **cells: str) -> RowDraft:
    """这个函数用 `passage` 这句原话，和 `cells` 里写的各格，造出一行草稿。"""
    row = ReplyRow(side, {Field(name): text for name, text in cells.items()})
    return draft_from_row(row, 0, Surroundings(Passage(passage), BUILT_IN_ASSETS, NOW, ZONE))


def kinds(result: RowDraft) -> list[IssueKind]:
    """这个函数列出这一行草稿带的提醒种类，按先后。"""
    return [issue.kind for issue in result.issues]


# --- 成交价和成交金额后面的单位 -------------------------------------------


@pytest.mark.parametrize(
    ("passage", "price", "quote"),
    [
        ("6万刀买的 ETH", "6万刀", "刀"),
        ("price 3,420 USDT", "3,420 USDT", "USDT"),
        ("price $3,420", "$3,420", "$"),
        ("0.05 BTC 一个", "0.05 BTC", "BTC"),
        ("价格 3420u", "3420u", "u"),
    ],
)
def test_the_unit_of_the_price_fills_an_empty_pricing_currency(
    passage: str, price: str, quote: str
) -> None:
    """成交价后面带单位、计价货币那一格又空着时，用这个单位填上，没有提醒。
    五组，例如「6万刀」填「刀」，「3,420 USDT」填 USDT，「$3,420」填 $。
    """
    result = made(passage, price=price)

    assert result.draft.quote == quote
    assert result.issues == ()


def test_the_unit_of_the_total_fills_an_empty_pricing_currency() -> None:
    """成交金额「200U」后面的单位也填计价货币：成交金额 200，计价货币「U」。"""
    result = made("花了 200U 买 DOGE", coin="DOGE", total="200U")

    assert result.draft.total == Decimal("200")
    assert result.draft.quote == "U"


def test_a_unit_that_agrees_with_the_pricing_currency_raises_nothing() -> None:
    """成交价单位是 USDT，计价货币写的是「U」，两个说法指同一种币时，没有提醒。
    计价货币仍是「U」。
    """
    result = made("3,420 USDT，用 U 算", price="3,420 USDT", price_currency="U")

    assert result.draft.quote == "U"
    assert result.issues == ()


def test_a_unit_that_names_another_pricing_currency_is_noted_and_the_field_kept() -> None:
    """成交价单位是 BTC，计价货币写的是 USDT，对不上时提醒，成交价仍然留着。
    计价货币仍是 USDT，成交价 0.05，提醒里指出的片段是「BTC」。
    """
    result = made("价格 0.05 BTC，按 USDT 记", price="0.05 BTC", price_currency="USDT")

    assert result.draft.quote == "USDT"
    assert result.draft.price == Decimal("0.05")
    assert result.issues == (
        Issue(
            kind=IssueKind.UNIT_NOT_THE_PRICE_CURRENCY,
            draft=0,
            field=Field.PRICE,
            phrase="BTC",
        ),
    )


def test_the_price_and_the_total_must_agree_on_their_currency() -> None:
    """成交价「6万刀」填了计价货币「刀」，成交金额却是「0.5 BTC」，两个币对不上。
    这时提醒在成交金额这一栏。
    """
    result = made("价格 6万刀，一共 0.5 BTC", price="6万刀", total="0.5 BTC")

    assert result.draft.quote == "刀"
    assert kinds(result) == [IssueKind.UNIT_NOT_THE_PRICE_CURRENCY]
    assert result.issues[0].field is Field.TOTAL


def test_a_unit_that_names_two_currencies_is_not_used() -> None:
    """成交价单位同时说了两种币（「3 BTC USDT」）时，单位不用。
    成交价读成 3，计价货币留空，提醒是「单位说了好几种币」。
    """
    result = made("price 3 BTC USDT", price="3 BTC USDT")

    assert result.draft.price == Decimal("3")
    assert result.draft.quote is None
    assert kinds(result) == [IssueKind.UNIT_NAMES_SEVERAL]


def test_a_counter_on_the_price_names_no_currency() -> None:
    """成交价后面的量词「个」不是币：计价货币留空，也没有提醒。"""
    result = made("3,420 个", price="3,420 个")

    assert result.draft.quote is None
    assert result.issues == ()


# --- 手续费后面的单位 ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("passage", "fee", "fee_coin"),
    [
        ("手续费 2 USDT", "2 USDT", "USDT"),
        ("fee 0.0005 BNB", "0.0005 BNB", "BNB"),
        ("手续费 1 刀", "1 刀", "刀"),
        ("fee 3 DOGE", "3 DOGE", "DOGE"),
    ],
)
def test_the_unit_of_the_fee_fills_an_empty_fee_currency(
    passage: str, fee: str, fee_coin: str
) -> None:
    """手续费后面带单位、手续费货币那一格空着时，用这个单位填上，没有提醒。
    四组：USDT、BNB、「刀」、DOGE。
    """
    result = made(passage, fee=fee)

    assert result.draft.fee_coin == fee_coin
    assert result.issues == ()


def test_a_fee_unit_that_names_another_currency_is_noted() -> None:
    """手续费单位是 USDT，手续费货币写的是 BNB，对不上时提醒。
    手续费货币仍是 BNB。
    """
    result = made("fee 付的 BNB，0.1 USDT", fee="0.1 USDT", fee_currency="BNB")

    assert result.draft.fee_coin == "BNB"
    assert kinds(result) == [IssueKind.UNIT_NOT_THE_FEE_CURRENCY]


def test_a_fee_in_a_coin_outside_the_table_is_read_with_that_coin_as_its_unit() -> None:
    """手续费是资产表里没有的币 BONK（「100 BONK」）时，也读得出。
    手续费 100，手续费货币 BONK，没有提醒。
    """
    result = made("fee 付的 BONK 100 BONK", fee="100 BONK", fee_currency="BONK")

    assert result.draft.fee == Decimal("100")
    assert result.draft.fee_coin == "BONK"
    assert result.issues == ()


# --- 数量后面的单位 -------------------------------------------------------------


@pytest.mark.parametrize(
    ("passage", "coin", "quantity"),
    [
        ("买了 0.02 个比特币", "比特币", "0.02 个比特币"),
        ("买了 0.02 BTC", "BTC", "0.02 BTC"),
        ("买了 0.02 BTC 大饼", "大饼", "0.02 BTC"),
        ("买了 200 个 ARB", "ARB", "200 个 ARB"),
        ("买了 500 BONK", "BONK", "500 BONK"),
        ("买了 3 枚 ETH", "ETH", "3 枚 ETH"),
        ("买了 3 个", "ETH", "3 个"),
    ],
)
def test_a_quantity_unit_that_is_the_trades_coin_raises_nothing(
    passage: str, coin: str, quantity: str
) -> None:
    """数量后面的单位就是这笔买卖的币时，没有提醒，七组。
    例如「0.02 个比特币」配币「比特币」，「0.02 BTC」配「大饼」，「3 个」配 ETH。
    """
    passage = passage if coin in passage else passage + " " + coin

    result = made(passage, coin=coin, quantity=quantity)

    assert result.draft.quantity is not None
    assert result.issues == ()


@pytest.mark.parametrize(
    ("passage", "coin", "quantity"),
    [
        ("ETH 买了 0.5 BTC", "ETH", "0.5 BTC"),
        ("花 100U 买 ETH", "ETH", "100U"),
        ("买了 0.5 BTC", None, "0.5 BTC"),
    ],
)
def test_a_quantity_unit_that_is_not_the_trades_coin_is_noted_and_never_used(
    passage: str, coin: str | None, quantity: str
) -> None:
    """数量后面的单位不是这笔买卖的币时，提醒「单位不是这个币」，三组。
    币是 ETH 而数量写 BTC，币是 ETH 而数量写「100U」，币没填而数量写 BTC。
    数量后面的单位只查不填，所以币没填时仍是空。
    """
    cells = {"quantity": quantity} | ({"coin": coin} if coin else {})

    result = made(passage, **cells)

    assert kinds(result) == [IssueKind.UNIT_NOT_THE_COIN]
    assert result.draft.coin == (None if coin is None else BUILT_IN_TABLE.find(coin).symbol)  # type: ignore[union-attr]


# --- 币 ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("比特币", "BTC"),
        ("btc", "BTC"),
        ("姨太", "ETH"),
        ("ＥＴＨ", "ETH"),
        ("pepe2", "PEPE2"),
        ("Ｂｏｎｋ", "BONK"),
        ("邦克", "邦克"),
        ("USDT", "USDT"),
    ],
)
def test_the_coin_goes_in_by_its_symbol_or_as_a_capital_candidate(
    written: str, expected: str
) -> None:
    """币名放进草稿时，表里认得的换成它的符号，八组。
    例如「比特币」和「btc」都是 BTC，「姨太」是 ETH，全角「ＥＴＨ」是 ETH。
    表里认不得的，英文写法转成大写半角（「pepe2」是 PEPE2），中文写法照原样（「邦克」）。
    """
    assert made(f"买了 {written}", coin=written).draft.coin == expected


# --- 原话自己的字 ---------------------------------------------------------------


def test_free_text_goes_in_as_the_passage_writes_it() -> None:
    """平台和看法这两处，放进草稿的是原话自己的字，不是模型抄的整理后的样子。
    平台是原话的全角「ＯＫＸ」，看法保留原话里的两个空格。
    """
    passage = "在　ＯＫＸ 买的，觉得  还会涨"

    result = made(passage, platform="OKX", opinion="觉得 还会涨")

    assert result.draft.platform == "ＯＫＸ"
    assert result.draft.note == "觉得  还会涨"


def test_the_side_is_taken_as_chosen() -> None:
    """买卖方向照模型选的收：选卖就是卖，没选就是空。"""
    assert made("x", side=Side.SELL).draft.side is Side.SELL
    assert made("x", side=None).draft.side is None


def test_the_numbers_a_rows_phrases_hold_are_handed_back() -> None:
    """这一行的片段里用到的数都交回来。
    时间「9:40」里有 9 和 40，数量里有 0.1，成交价是「6万」。
    """
    result = made("9:40 买 0.1 BTC 价格 6万", quantity="0.1 BTC", time="9:40", price="6万")

    assert sorted(result.numbers) == ["0.1", "40", "6万", "9"]


def test_a_phrase_not_in_the_passage_holds_no_numbers() -> None:
    """片段不在原话里时，不算用上它的数：数量「0.2 BTC」不在「买 0.1 BTC」里，没有数。"""
    assert made("买 0.1 BTC", quantity="0.2 BTC").numbers == ()
