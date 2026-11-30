"""这个文件测改买卖时，怎么从用户的话读出新值，再放进找到的那笔买卖。

新值里的每个数都是程序读出来的，不是模型写的；读不明白就什么都不改，并说明原因。
它存在是为了防新值读错，让账本被改成用户没说的数。管钱：数量、成交价、成交金额、手续费都在这里。
"""

from __future__ import annotations

import dataclasses
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.assistant.new_values import (
    AssetValue,
    Fix,
    Fixes,
    NotTaken,
    NumberValue,
    SideValue,
    TextValue,
    TimeValue,
    Unchanged,
    changed_trade,
    read_new_value,
)
from ledger_hand.core.ledger_limits import PLATFORM_MAX_LENGTH
from ledger_hand.core.trade import Amount, Side
from ledger_hand.ledger.demo_book import DEMO_TRADES
from ledger_hand.ledger.demo_euro import DEMO_EURO_ASSETS
from ledger_hand.ledger.invented_book import (
    INVENTED_ASSETS,
    INVENTED_NOW,
    INVENTED_TRADES,
    INVENTED_ZONE,
)

BOOK = dict(INVENTED_TRADES)
BTC_BUY = BOOK[
    "t-05"
]  # 买 0.0082 个 BTC，成交价 61940 USDT，成交金额 507.908 USDT，手续费 0.0000082 BTC。
ETH_BUY = BOOK["t-06"]  # 手续费 0.3669 USDT。
D = Decimal


def read(field: str, words: str) -> object:
    """这个函数按「要改的栏」读出一句话里的新值，用虚构账本的资产、现在和时区。"""
    return read_new_value(field, words, INVENTED_ASSETS, now=INVENTED_NOW, zone=INVENTED_ZONE)


@pytest.mark.parametrize(
    ("field", "words", "value"),
    [
        ("quantity", "0.0081", NumberValue(D("0.0081"))),
        ("fee", "0", NumberValue(D("0"))),
        ("fee", "0.3U", NumberValue(D("0.3"), "U")),
        ("price", "6万", NumberValue(D("60000"))),
        ("side", "卖出", SideValue(Side.SELL)),
        ("side", "buy", SideValue(Side.BUY)),
        ("asset", "以太坊", AssetValue("ETH")),
        ("quote_currency", "USD", AssetValue("USD")),
        ("fee_currency", "ada", AssetValue("ADA")),
        ("platform", "Binance", TextValue("Binance")),
        ("note", "  keep  ", TextValue("  keep  ")),
    ],
)
def test_values_read(field: str, words: str, value: object) -> None:
    """11 种新值各读成对应的值。

    例如数量 0.0081；手续费 0；成交价「6万」读成 60000；「0.3U」读成 0.3 带单位 U。
    """
    assert read(field, words) == value


@pytest.mark.parametrize("field", ["quantity", "price", "total", "fee"])
def test_a_new_number_that_reads_two_ways_changes_nothing(field: str) -> None:
    """「30万一个」这样的数，数量、成交价、成交金额、手续费四栏都读不出唯一的意思，什么都不改。"""
    assert read(field, "30万一个") == NotTaken(
        f"I could not take '30万一个' as the new {field}: the number words do not add up to "
        "one reading. Nothing was changed; please say it another way."
    )


@pytest.mark.parametrize("words", ["一个65000", "65000一个"])
def test_a_new_price_said_with_a_piece_is_the_price_of_one(words: str) -> None:
    """成交价写「一个65000」或「65000一个」，读成每一个 65000。"""
    assert read("price", words) == NumberValue(D("65000"))


@pytest.mark.parametrize("words", ["三千一股", "3千一share"])
def test_a_new_share_price_that_reads_two_ways_changes_nothing(words: str) -> None:
    """按演示用的欧元资产表读，成交价「三千一股」「3千一share」读不出唯一的意思，什么都不改。"""
    value = read_new_value("price", words, DEMO_EURO_ASSETS, now=INVENTED_NOW, zone=INVENTED_ZONE)

    assert isinstance(value, NotTaken)
    assert "do not add up to one reading" in value.words


@pytest.mark.parametrize("words", ["70股", "70 share", "1股"])
def test_a_new_share_price_said_in_shares_changes_nothing(words: str) -> None:
    """成交价写成「70股」「70 share」「1股」，放进 KO 那笔买卖时什么都不改。

    因为单位「股」「share」不是这笔记价用的 USD。
    """
    ko_buy = next(trade for trade in dict(DEMO_TRADES).values() if trade.asset == "KO")
    value = read_new_value("price", words, DEMO_EURO_ASSETS, now=INVENTED_NOW, zone=INVENTED_ZONE)

    assert isinstance(changed_trade("price", value, ko_buy, DEMO_EURO_ASSETS), NotTaken)


def test_a_time_with_the_clock_is_a_moment() -> None:
    """说到几点几分的时间，「10月5号14:30」读成布达佩斯时区 2026-10-05 14:30 这个具体时刻。"""
    assert read("time", "10月5号14:30") == TimeValue(
        datetime(2026, 10, 5, 14, 30, tzinfo=ZoneInfo(INVENTED_ZONE)), INVENTED_ZONE
    )


@pytest.mark.parametrize(
    ("field", "words"),
    [
        ("quantity", "0"),
        ("quantity", "1.500"),
        ("quantity", "大概0.1"),
        ("quantity", "abc"),
        ("price", "0.0000000000000000001"),
        ("time", "10月5号"),
        ("time", "昨天3点"),
        ("time", "12月25号10:00"),
        ("time", "某天"),
        ("side", "换一下"),
        ("asset", "DOGE"),
        ("quote_currency", "BTC"),
        ("platform", "x" * (PLATFORM_MAX_LENGTH + 1)),
    ],
)
def test_values_not_taken(field: str, words: str) -> None:
    """13 种新值读不出，原因各不相同，都什么都不改。

    例如数量 0 不大于零；「1.500」的小数点可能是千位分隔；时间只说了日子。
    """
    assert isinstance(read(field, words), NotTaken)


def test_a_fee_with_the_fees_own_asset_is_taken() -> None:
    """手续费原来用 BTC 付，新值 0.000009 BTC 单位对得上，就把手续费改成 0.000009。"""
    changed = changed_trade("fee", NumberValue(D("0.000009"), "BTC"), BTC_BUY, INVENTED_ASSETS)
    assert changed == dataclasses.replace(BTC_BUY, fee=D("0.000009"))


@pytest.mark.parametrize("unit", ["U", "USDT", "ETH", "刀"])
def test_a_unit_that_is_not_what_the_fee_is_in_changes_nothing(unit: str) -> None:
    """手续费原来用 BTC 付，新值 0.3 的单位写成 U、USDT、ETH 或「刀」，都不改。

    因为那等于数和资产两样一起改，程序一次只改一样，说明里写「one at a time」。
    """
    changed = changed_trade("fee", NumberValue(D("0.3"), unit), BTC_BUY, INVENTED_ASSETS)
    assert isinstance(changed, NotTaken)
    assert "one at a time" in changed.words


def test_usdt_written_out_is_what_a_usdt_fee_is_in() -> None:
    """手续费原来用 USDT 付，新值写「0.3 USDT」，单位对得上，改成 0.3。"""
    changed = changed_trade("fee", NumberValue(D("0.3"), "USDT"), ETH_BUY, INVENTED_ASSETS)
    assert changed == dataclasses.replace(ETH_BUY, fee=D("0.3"))


def test_u_is_what_a_usdt_fee_is_in_as_recording_reads_it() -> None:
    """手续费原来用 USDT 付，新值写「0.3U」，按记账时的读法「U」就是 USDT，改成 0.3。"""
    changed = changed_trade("fee", NumberValue(D("0.3"), "U"), ETH_BUY, INVENTED_ASSETS)
    assert changed == dataclasses.replace(ETH_BUY, fee=D("0.3"))


@pytest.mark.parametrize("unit", ["个", "BTC", "比特币", "个BTC"])
def test_a_quantity_with_a_counter_or_its_own_asset_is_taken(unit: str) -> None:
    """数量 0.0082 带「个」「BTC」「比特币」「个BTC」，单位都对得上；数没变，所以结果是「没变」。"""
    changed = changed_trade("quantity", NumberValue(D("0.0082"), unit), BTC_BUY, INVENTED_ASSETS)
    assert isinstance(changed, Unchanged)


def test_a_fee_of_zero_keeps_what_it_is_taken_in() -> None:
    """手续费改成 0（不带单位）可以改，手续费用的资产不变，仍是 BTC。"""
    changed = changed_trade("fee", NumberValue(D("0")), BTC_BUY, INVENTED_ASSETS)
    assert changed == dataclasses.replace(BTC_BUY, fee=D("0"))


def test_a_new_quantity_out_of_step_gives_both_ways_total_first() -> None:
    """数量改成 0.0081 后，数量乘成交价对不上成交金额 507.908，给两个办法让用户选。

    办法一，成交金额跟着变成 501.714，成交价留 61940；办法二，成交价跟着变成 62704.69135802。
    """
    changed = changed_trade("quantity", NumberValue(D("0.0081")), BTC_BUY, INVENTED_ASSETS)
    assert changed == Fixes(
        changed=Amount.QUANTITY,
        fixes=(
            Fix(follows=Amount.TOTAL, quantity=D("0.0081"), price=D("61940"), total=D("501.714")),
            Fix(
                follows=Amount.PRICE,
                quantity=D("0.0081"),
                price=D("62704.69135802"),
                total=D("507.908"),
            ),
        ),
    )


def test_a_new_total_out_of_step_gives_price_then_quantity() -> None:
    """成交金额改成 500 后对不上，给两个办法：先是成交价跟着变，再是数量跟着变。

    成交价变成 60975.6097561（数量仍 0.0082）；或数量变成 0.00807233（成交价仍 61940）。
    """
    changed = changed_trade("total", NumberValue(D("500")), BTC_BUY, INVENTED_ASSETS)
    assert isinstance(changed, Fixes)
    assert [str(fix.price) for fix in changed.fixes] == ["60975.6097561", "61940"]
    assert [str(fix.quantity) for fix in changed.fixes] == ["0.0082", "0.00807233"]


def test_the_same_value_is_unchanged() -> None:
    """新值和原来相同，结果是「没变」：成交价 61940.0 等于 61940，平台 OKX 也没变。"""
    assert isinstance(
        changed_trade("price", NumberValue(D("61940.0")), BTC_BUY, INVENTED_ASSETS), Unchanged
    )
    assert isinstance(
        changed_trade("platform", TextValue("OKX"), BTC_BUY, INVENTED_ASSETS), Unchanged
    )


def test_every_other_part_and_the_words_said_stay_as_they_were() -> None:
    """改备注为「fixed」后，这笔买卖只有备注变了，别的栏都和原来一样。"""
    changed = changed_trade("note", TextValue("fixed"), BTC_BUY, INVENTED_ASSETS)
    assert changed == dataclasses.replace(BTC_BUY, note="fixed")
