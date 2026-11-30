"""这个文件测「没有用上的数」：话里写了、却没有哪一笔买卖用上的数。
每条测试用假模型回一次话，读出那条「有数没用上」的问题里列的数。
它存在是为了防两种错。
一是该提醒的漏了（可能漏掉一笔买卖），二是把「一共」的「一」也当成数，多提醒。
话是编的，或取自语音集的练习那一半，以及走查（walk-through）用的话。回复都是手写的。
"""

from __future__ import annotations

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS, AssetTable
from ledger_hand.core.ledger_table import table_of
from ledger_hand.extraction.extractor import Extracted
from ledger_hand.extraction.issues import IssueKind
from ledger_hand.ledger.demo_euro import DEMO_EURO_ASSETS
from tests.extraction.scripted_runs import row, run, table

_EURO = table_of(DEMO_EURO_ASSETS)
assert _EURO is not None
# 带欧元的示范账本资产表：有股票，「股」算量词，也有各种钱。
EURO: AssetTable = _EURO


def left(
    passage: str, *rows: dict[str, str], assets: AssetTable = BUILT_IN_ASSETS
) -> tuple[str, ...]:
    """这个函数让模型回 `rows`，交回话里没有哪笔买卖用上的数。"""
    result, _ = run(passage, table(*rows), assets=assets)
    assert isinstance(result, Extracted)
    found = [issue.numbers for issue in result.issues if issue.kind is IssueKind.NUMBERS_LEFT_OVER]
    assert len(found) <= 1
    return tuple(found[0]) if found else ()


# --- 读不出的数量、成交价或成交金额，里面的数都不算用上 ------------------


@pytest.mark.parametrize(
    ("passage", "cells", "expected"),
    [
        ("大概 9 点多买了 1,5 个 ETH", {"quantity": "1,5 个 ETH", "time": "大概 9 点多"}, ("1,5",)),
        ("买了0.1个BTC，价格65000左右", {"quantity": "0.1个BTC", "price": "65000左右"}, ("65000",)),
        ("买了0.1个BTC，总共6000多", {"quantity": "0.1个BTC", "total": "6000多"}, ("6000",)),
    ],
)
def test_the_numbers_of_an_unread_quantity_price_or_total_are_left_over(
    passage: str, cells: dict[str, str], expected: tuple[str, ...]
) -> None:
    """数量、成交价或成交金额读不出时，里面的数不算用上，留在提醒里。
    三种各一例：数量「1,5 个 ETH」留 1,5，成交价「65000左右」留 65000，成交金额「6000多」留 6000。
    """
    coin = "ETH" if "ETH" in passage else "BTC"
    assert left(passage, row(side="buy", coin=coin, **cells)) == expected


def test_a_total_said_in_two_moneys_and_not_read_leaves_both_amounts() -> None:
    """成交金额写成「128欧元（约139美元）」读不出，128 和 139 两个数都留在提醒里。"""
    passage = "2026年9月20号15点30分在IBKR花了128欧元（约139美元）买了2股KO，价格69.5美元"
    cells = row(
        side="buy",
        coin="KO",
        quantity="2股",
        price="69.5美元",
        total="128欧元（约139美元）",
        time="2026年9月20号15点30分",
        platform="IBKR",
    )

    assert left(passage, cells, assets=EURO) == ("128", "139")


@pytest.mark.parametrize(
    ("said", "fee"),
    [
        ("手续费1块多", "1块多"),
        ("零手续费", "零手续费"),
        ("0手续费", "0手续费"),
        ("手续费约1U", "约1U"),
        ("手续费一个U", "一个U"),
        ("手续费1到2U", "1到2U"),
        ("手续费千分之一", "千分之一"),
        ("手续费0.1%", "0.1%"),
    ],
)
def test_the_numbers_of_an_unread_fee_still_count_as_used(said: str, fee: str) -> None:
    """手续费抄成这 8 种写法，里面的数仍算用上，提醒是空的。
    如「1块多」「零手续费」「约1U」「千分之一」「0.1%」。
    """
    passage = f"买了0.1个BTC，价格65000，{said}"
    cells = row(side="buy", coin="BTC", quantity="0.1个BTC", price="65000", fee=fee)

    assert left(passage, cells) == ()


def test_the_numbers_of_an_unread_time_still_count_as_used() -> None:
    """时间抄成「大概 9 点多」，读不出，里面的 9 仍算用上，提醒是空的。"""
    passage = "大概 9 点多买了 0.5 个 ETH"
    cells = row(side="buy", coin="ETH", quantity="0.5 个 ETH", time="大概 9 点多")

    assert left(passage, cells) == ()


# --- 不算说过的数的「一」：「一共」，和紧挨成交价的「一个」 ---------------

BUILT = BUILT_IN_ASSETS

# 每个例子：名字、原话、模型回的每一行的格子、资产表，和没用上的数。
# 宁可多提醒一次，也不丢掉说过的数：每个可能是数的「一」都留在清单里。
CASES = [
    (
        "W04",
        "2026年11月20号11点在Binance买了0.1个BTC，一个65000，一共花了6000 USDT，手续费1 USDT",
        [
            {
                "side": "buy",
                "coin": "BTC",
                "quantity": "0.1个BTC",
                "price": "65000",
                "total": "6000 USDT",
                "fee": "1 USDT",
                "time": "2026年11月20号11点",
                "platform": "Binance",
            }
        ],
        EURO,
        (),
    ),
    (
        "W05",
        "2026年11月20号15点在OKX卖了5个ETH，一个2700，一共收了12000 USDT，手续费1 USDT",
        [
            {
                "side": "sell",
                "coin": "ETH",
                "quantity": "5个ETH",
                "price": "2700",
                "total": "12000 USDT",
                "fee": "1 USDT",
                "time": "2026年11月20号15点",
                "platform": "OKX",
            }
        ],
        EURO,
        (),
    ),
    (
        "W06",
        "2026年11月21号15点30分在IBKR花了130欧元买了2股KO，一股70.5美元，换汇费0.2欧元",
        [
            {
                "side": "buy",
                "coin": "KO",
                "quantity": "2股",
                "price": "70.5美元",
                "total": "130欧元",
                "fee": "0.2欧元",
                "time": "2026年11月21号15点30分",
                "platform": "IBKR",
            }
        ],
        EURO,
        (),
    ),
    (
        "W07",
        "2026年11月21号16点在IBKR花了100欧元买了2股KO，一股70美元，换汇费0.2欧元",
        [
            {
                "side": "buy",
                "coin": "KO",
                "quantity": "2股",
                "price": "70美元",
                "total": "100欧元",
                "fee": "0.2欧元",
                "time": "2026年11月21号16点",
                "platform": "IBKR",
            }
        ],
        EURO,
        (),
    ),
    (
        "W08",
        "2026年11月24号10点在IBKR买了1股KO，一股70美金，手续费1美金",
        [
            {
                "side": "buy",
                "coin": "KO",
                "quantity": "1股",
                "price": "70美金",
                "fee": "1美金",
                "time": "2026年11月24号10点",
                "platform": "IBKR",
            }
        ],
        EURO,
        (),
    ),
    (
        "W09",
        "2026年11月24号15点30分在IBKR买了1.5股MSFT，412.5美元一股，没有手续费",
        [
            {
                "side": "buy",
                "coin": "MSFT",
                "quantity": "1.5股",
                "price": "412.5美元",
                "time": "2026年11月24号15点30分",
                "platform": "IBKR",
            }
        ],
        EURO,
        (),
    ),
    (
        "W10",
        "2026年11月25号10点在IBKR买了1股MSFT，410美元一股，手续费1美元",
        [
            {
                "side": "buy",
                "coin": "MSFT",
                "quantity": "1股",
                "price": "410美元",
                "fee": "1美元",
                "time": "2026年11月25号10点",
                "platform": "IBKR",
            }
        ],
        EURO,
        (),
    ),
    (
        "T1",
        "2026年11月25号15点在IBKR买了1股MSFT，412美元一股，手续费1美元",
        [
            {
                "side": "buy",
                "coin": "MSFT",
                "quantity": "1股",
                "price": "412美元",
                "fee": "1美元",
                "time": "2026年11月25号15点",
                "platform": "IBKR",
            }
        ],
        EURO,
        (),
    ),
    (
        "T3",
        "2026年11月25号16点在IBKR买了1股MSFT，415美元一股，又买了2股INTC，24美元一股，手续费都是1美元",
        [
            {
                "side": "buy",
                "coin": "MSFT",
                "quantity": "1股",
                "price": "415美元",
                "fee": "1美元",
                "time": "2026年11月25号16点",
                "platform": "IBKR",
            },
            {
                "side": "buy",
                "coin": "INTC",
                "quantity": "2股",
                "price": "24美元",
                "fee": "1美元",
                "time": "2026年11月25号16点",
                "platform": "IBKR",
            },
        ],
        EURO,
        (),
    ),
    (
        "T3-one-row",
        "2026年11月25号16点在IBKR买了1股MSFT，415美元一股，又买了2股INTC，24美元一股，手续费都是1美元",
        [
            {
                "side": "buy",
                "coin": "MSFT",
                "quantity": "1股",
                "price": "415美元",
                "fee": "1美元",
                "time": "2026年11月25号16点",
                "platform": "IBKR",
            }
        ],
        EURO,
        ("2", "24", "一"),
    ),
    (
        "Y1",
        "2026年11月20号11点在Binance买了0.1个BTC，一个65000，一共6000 USDT，手续费5 USDT",
        [
            {
                "side": "buy",
                "coin": "BTC",
                "quantity": "0.1个BTC",
                "price": "一个65000",
                "total": "6000 USDT",
                "fee": "5 USDT",
                "time": "2026年11月20号11点",
                "platform": "Binance",
            }
        ],
        EURO,
        (),
    ),
    (
        "Y2",
        "2026年11月20号11点在Binance买了0.1个BTC，一个65000，一共花了6000 USDT，手续费5 USDT",
        [
            {
                "side": "buy",
                "coin": "BTC",
                "quantity": "0.1个BTC",
                "price": "65000",
                "total": "6000 USDT",
                "fee": "5 USDT",
                "time": "2026年11月20号11点",
                "platform": "Binance",
            }
        ],
        EURO,
        (),
    ),
    (
        "B1",
        "2026年11月20号15点30分在IBKR花了150欧元买了2股 KO，一股54美元",
        [
            {
                "side": "buy",
                "coin": "KO",
                "quantity": "2股",
                "price": "54美元",
                "time": "2026年11月20号15点30分",
                "platform": "IBKR",
            }
        ],
        EURO,
        ("150",),
    ),
    (
        "B2",
        "2026年11月20号15点30分在IBKR花了128欧元买了2股KO，合139美元，换汇费0.19欧元",
        [
            {
                "side": "buy",
                "coin": "KO",
                "quantity": "2股",
                "price": "139美元",
                "fee": "0.19欧元",
                "time": "2026年11月20号15点30分",
                "platform": "IBKR",
            }
        ],
        EURO,
        ("128",),
    ),
    (
        "B3",
        "2026年11月20号15点30分在IBKR花了128欧元（约139美元）买了2股KO，一股69.5美元",
        [
            {
                "side": "buy",
                "coin": "KO",
                "quantity": "2股",
                "price": "69.5美元",
                "total": "128欧元（约139美元）",
                "time": "2026年11月20号15点30分",
                "platform": "IBKR",
            }
        ],
        EURO,
        ("128", "139"),
    ),
    (
        "B4",
        "2026年11月20号15点30分在IBKR花了150欧元买了2股 KO，一股54美元，换汇费0.2欧元",
        [
            {
                "side": "buy",
                "coin": "KO",
                "quantity": "2股",
                "price": "54美元",
                "total": "150欧元",
                "fee": "0.2欧元",
                "time": "2026年11月20号15点30分",
                "platform": "IBKR",
            }
        ],
        EURO,
        (),
    ),
    (
        "R100-07",
        (
            "可口可乐我在2026年的10月6号的晚上20点02分还花了0.46欧买了"
            "0.0061629股。当时的股价是落在一股81.13美金。但是我花的是欧"
            "元啊，请注意。然后好像有一个 FX fee，这个好像是汇率转换的费用，是"
            "0.01欧元。"
        ),
        [
            {
                "side": "buy",
                "coin": "可口可乐",
                "quantity": "0.0061629股",
                "price": "81.13美金",
                "total": "0.46欧",
                "fee": "0.01欧元",
                "time": "2026年的10月6号的晚上20点02分",
            }
        ],
        EURO,
        ("一", "一"),
    ),
    (
        "R100-09",
        (
            "我买了微软，应该是花了100美金买了0.2754311股微软的股票。在2"
            "026年的11月5号的下午14点05分，布达佩斯时间。然后一股当时呢是4"
            "32.05美金。我相当于是买了0.2314547。然后没有手续费。"
        ),
        [
            {
                "side": "buy",
                "coin": "微软",
                "quantity": "0.2754311股微软的股票",
                "price": "432.05美金",
                "total": "100美金",
                "time": "2026年的11月5号的下午14点05分",
            }
        ],
        EURO,
        ("0.2754311", "一", "0.2314547"),
    ),
    (
        "R80-09",
        "我在2026年10月16号下午17点09分，布达佩斯时间，花了250美金买了3.5842294股可口可乐的股票，一股是69.75美金，没有手续费。",
        [
            {
                "side": "buy",
                "coin": "可口可乐",
                "quantity": "3.5842294股",
                "price": "69.75美金",
                "total": "250美金",
                "time": "2026年10月16号下午17点09分",
            }
        ],
        EURO,
        ("一",),
    ),
    (
        "R70-01",
        "2026年11月13日11:35在OKX买入0.1125 SOL，一共花了20 USDT，手续费0。",
        [
            {
                "side": "buy",
                "coin": "SOL",
                "quantity": "0.1125 SOL",
                "total": "20 USDT",
                "fee": "0",
                "time": "2026年11月13日11:35",
                "platform": "OKX",
            }
        ],
        EURO,
        (),
    ),
    (
        "f04",
        "前天卖了 3 个 ETH，2380一个，手续费 2.1U，Bybit 上卖的，那会儿大饼才 6 万出头",
        [
            {
                "side": "sell",
                "coin": "ETH",
                "quantity": "3 个 ETH",
                "price": "2380",
                "fee": "2.1U",
                "time": "前天",
                "platform": "Bybit",
            }
        ],
        BUILT,
        ("6",),
    ),
    (
        "f09",
        "今天早上 7 点半买了 1.5 k 个 XRP，0.59 一个，手续费 0",
        [
            {
                "side": "buy",
                "coin": "XRP",
                "quantity": "1.5 k 个 XRP",
                "price": "0.59",
                "fee": "0",
                "time": "今天早上 7 点半",
            }
        ],
        BUILT,
        ("1.5", "一"),
    ),
    (
        "c01",
        "买了一个BTC，价格65000",
        [{"side": "buy", "coin": "BTC", "quantity": "一个BTC", "price": "65000"}],
        BUILT,
        (),
    ),
    (
        "c02",
        "买了一个BTC，价格65000",
        [{"side": "buy", "coin": "BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c03",
        "买了0.2个BTC，一共花了一万",
        [{"side": "buy", "coin": "BTC", "quantity": "0.2个BTC", "total": "一万"}],
        BUILT,
        (),
    ),
    (
        "c04",
        "买了0.2个BTC，一共花了一万",
        [{"side": "buy", "coin": "BTC", "quantity": "0.2个BTC"}],
        BUILT,
        ("一万",),
    ),
    (
        "c05",
        "MSFT一股都没卖，又买了2股KO，70美元一股",
        [{"side": "buy", "coin": "KO", "quantity": "2股", "price": "70美元"}],
        EURO,
        ("一",),
    ),
    (
        "c06",
        "买了一些BTC，65000一个",
        [{"side": "buy", "coin": "BTC", "price": "65000"}],
        BUILT,
        ("一", "一"),
    ),
    (
        "c07",
        "第一笔买了0.1个BTC，65000一个",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c08",
        "2026年一月一号买了0.1个BTC，价格65000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"}],
        BUILT,
        ("2026", "一", "一"),
    ),
    (
        "c09",
        "2026年一月一号买了0.1个BTC，价格65000",
        [
            {
                "side": "buy",
                "coin": "BTC",
                "quantity": "0.1个BTC",
                "price": "65000",
                "time": "2026年一月一号",
            }
        ],
        BUILT,
        (),
    ),
    (
        "c10",
        "十一点买了0.1个BTC，价格65000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"}],
        BUILT,
        ("十一",),
    ),
    (
        "c11",
        "买了一百一十个ADA，0.5一个",
        [{"side": "buy", "coin": "ADA", "quantity": "一百一十个ADA", "price": "0.5"}],
        BUILT,
        (),
    ),
    (
        "c12",
        "卖了一半BTC，价格65000",
        [{"side": "sell", "coin": "BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c13",
        "买了一点五个ETH，2650一个",
        [{"side": "buy", "coin": "ETH", "quantity": "一点五个ETH", "price": "2650"}],
        BUILT,
        (),
    ),
    (
        "c14",
        "买了一 BTC，价格65000",
        [{"side": "buy", "coin": "BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    ("c15", "再买一个，65000", [{"side": "buy", "coin": "BTC", "price": "65000"}], BUILT, ("一",)),
    ("c16", "BTC再买一个65000", [{"side": "buy", "coin": "BTC", "price": "65000"}], BUILT, ("一",)),
    (
        "c17",
        "BTC再买一个65000",
        [{"side": "buy", "coin": "BTC", "quantity": "一个", "price": "65000"}],
        BUILT,
        (),
    ),
    (
        "c18",
        "买了一个BTC，一个65000",
        [{"side": "buy", "coin": "BTC", "quantity": "一个BTC", "price": "65000"}],
        BUILT,
        (),
    ),
    (
        "c19",
        "一个65000，买了一个BTC",
        [{"side": "buy", "coin": "BTC", "quantity": "一个BTC", "price": "65000"}],
        BUILT,
        (),
    ),
    (
        "c20",
        "买了0.1个BTC，一个65000，又买了一个ETH，一个3000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"}],
        BUILT,
        ("一", "一", "3000"),
    ),
    (
        "c21",
        "买了0.1个BTC，一个65000，又买了一个ETH，一个3000",
        [
            {"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"},
            {"side": "buy", "coin": "ETH", "quantity": "一个ETH", "price": "3000"},
        ],
        BUILT,
        (),
    ),
    (
        "c22",
        "买了0.1个BTC，一个是65000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c23",
        "买了0.1个BTC 一个 65000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c24",
        "买了0.1个BTC，65000一个，一个转到冷钱包",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c25",
        "买了0.1个BTC，65000一个一个",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"}],
        BUILT,
        ("一", "一"),
    ),
    (
        "c26",
        "买了0.2个BTC，一 共花了13000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.2个BTC", "total": "13000"}],
        BUILT,
        ("一",),
    ),
    (
        "c27",
        "唯一一笔：买了0.2个BTC，价格65000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.2个BTC", "price": "65000"}],
        BUILT,
        ("一一",),
    ),
    ("c28", "买了BTC，一共65000", [{"side": "buy", "coin": "BTC", "total": "65000"}], BUILT, ()),
    (
        "c29",
        "BTC再买一个65000",
        [{"side": "buy", "coin": "BTC", "price": "一个65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c30",
        "买了0.1个BTC，一BTC 65000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c31",
        "买了0.1个BTC，每个65000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"}],
        BUILT,
        (),
    ),
    (
        "c32",
        "买了2股XYZ，70一股",
        [{"side": "buy", "coin": "XYZ", "quantity": "2股", "price": "70"}],
        BUILT,
        ("2", "一"),
    ),
    (
        "c33",
        "2026年11月24号15点30分在IBKR买了1.5股MSFT，412.5美元一股",
        [{"side": "buy", "coin": "MSFT", "quantity": "1.5股", "price": "412.5"}],
        EURO,
        ("2026", "11", "24", "15点30"),
    ),
    (
        "c34",
        "2026年11月24号15点30分在IBKR买了1.5股MSFT，412.5美元一股",
        [{"side": "buy", "coin": "MSFT", "quantity": "1.5股", "price": "412.5美元一股"}],
        EURO,
        ("2026", "11", "24", "15点30"),
    ),
    (
        "c35",
        "买了0.1个BTC，一个65000左右",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "一个65000左右"}],
        BUILT,
        ("一", "65000"),
    ),
    (
        "c36",
        "买了0.1个BTC，一个65000一个",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "一个65000一个"}],
        BUILT,
        ("一", "65000", "一"),
    ),
    (
        "c37",
        "卖了5个ETH，一个2700，一共收了12000 USDT",
        [
            {
                "side": "sell",
                "coin": "ETH",
                "quantity": "5个ETH",
                "price": "一个2700",
                "total": "12000 USDT",
            }
        ],
        BUILT,
        (),
    ),
    (
        "c38",
        "大概 9 点多买了 1,5 个 ETH",
        [{"side": "buy", "coin": "ETH", "quantity": "1,5 个 ETH", "time": "大概 9 点多"}],
        BUILT,
        ("1,5",),
    ),
    (
        "c39",
        "买了0.1个BTC，价格65000，手续费1块多",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000", "fee": "1块多"}],
        BUILT,
        (),
    ),
    (
        "c40",
        "买了0.1个BTC，价格65000，零手续费",
        [
            {
                "side": "buy",
                "coin": "BTC",
                "quantity": "0.1个BTC",
                "price": "65000",
                "fee": "零手续费",
            }
        ],
        BUILT,
        (),
    ),
    (
        "c41",
        "买了0.5个BTC，再买一个65000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.5个BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c42",
        "买了0.5个BTC，卖了一个65000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.5个BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c43",
        "BTC买了0.5个，后来又买了一个65000的",
        [{"side": "buy", "coin": "BTC", "quantity": "0.5个", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c44",
        "买了2股KO，又买了一股70美元的",
        [{"side": "buy", "coin": "KO", "quantity": "2股", "price": "70美元"}],
        EURO,
        ("一",),
    ),
    (
        "c45",
        "买了2股KO又买一股，70美元一股",
        [{"side": "buy", "coin": "KO", "quantity": "2股", "price": "70美元"}],
        EURO,
        ("一",),
    ),
    (
        "c46",
        "买了0.5个BTC再买一个，65000一个",
        [{"side": "buy", "coin": "BTC", "quantity": "0.5个BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c47",
        "买了0.5个BTC，65000一个再买一个",
        [{"side": "buy", "coin": "BTC", "quantity": "0.5个BTC", "price": "65000"}],
        BUILT,
        ("一", "一"),
    ),
    (
        "c48",
        "买了0.5个BTC和一个ETH，65000一个",
        [{"side": "buy", "coin": "BTC", "quantity": "0.5个BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c49",
        "0.5个BTC买的，一个65000，另外一个65000卖了",
        [{"side": "buy", "coin": "BTC", "quantity": "0.5个BTC", "price": "65000"}],
        BUILT,
        ("一", "65000"),
    ),
    (
        "c50",
        "买了0.5个BTC 一个65000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.5个BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c51",
        "昨天买了0.5个BTC，今天卖了一个，65000一个",
        [{"side": "buy", "coin": "BTC", "quantity": "0.5个BTC", "price": "65000"}],
        BUILT,
        ("一",),
    ),
    (
        "c52",
        "一共一个BTC，65000一个",
        [{"side": "buy", "coin": "BTC", "quantity": "一个BTC", "price": "65000"}],
        BUILT,
        (),
    ),
    (
        "c53",
        "一共买了一个BTC，一个65000",
        [{"side": "buy", "coin": "BTC", "price": "65000"}],
        BUILT,
        ("一", "一"),
    ),
    (
        "c54",
        "买了2股KO，一美元一股",
        [{"side": "buy", "coin": "KO", "quantity": "2股", "price": "一美元"}],
        EURO,
        (),
    ),
    (
        "c55",
        "买了100个DOGE，一U一个",
        [{"side": "buy", "coin": "DOGE", "quantity": "100个DOGE", "price": "一U"}],
        BUILT,
        (),
    ),
    (
        "c56",
        "一共两笔，一共花了一万，买了0.1个BTC，一个65000",
        [{"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"}],
        BUILT,
        ("两", "一万"),
    ),
    (
        "j6-two",
        "买了0.1个BTC，一个65000，又买了ETH，一个3000",
        [
            {"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"},
            {"side": "buy", "coin": "ETH", "price": "3000"},
        ],
        BUILT,
        ("一",),
    ),
    (
        "j6-two-b",
        "买了ETH，一个3000，又买了0.1个BTC，一个65000",
        [
            {"side": "buy", "coin": "ETH", "price": "3000"},
            {"side": "buy", "coin": "BTC", "quantity": "0.1个BTC", "price": "65000"},
        ],
        BUILT,
        ("一",),
    ),
]


@pytest.mark.parametrize(
    ("name", "passage", "rows", "assets", "expected"), CASES, ids=[case[0] for case in CASES]
)
def test_only_the_one_of_altogether_or_of_a_piece_beside_a_read_price_is_left_out(
    name: str,
    passage: str,
    rows: list[dict[str, str]],
    assets: AssetTable,
    expected: tuple[str, ...],
) -> None:
    """没用上的数照原话留在提醒里。不算的「一」只有「一共」的，和紧挨成交价的「一个」「一股」的。
    后一种要这笔的数量和成交价都读出：「买了0.1个BTC，一个65000」的「一」不算。
    「买了一些BTC，65000一个」没抄数量，两个「一」都留下；「再买一个65000」的「一」也留下。
    """
    assert left(passage, *(row(**cells) for cells in rows), assets=assets) == expected


def test_english_reminders_are_unchanged() -> None:
    """英文话「Bought 0.1 BTC on Binance, 65000 USDT each, fee 1 USDT」，各格都读出，提醒是空的。"""
    passage = "Bought 0.1 BTC on Binance, 65000 USDT each, fee 1 USDT"
    cells = row(side="buy", coin="BTC", quantity="0.1 BTC", price="65000 USDT", fee="1 USDT")

    assert left(passage, cells) == ()


def test_a_one_inside_a_copied_phrase_that_is_not_read_is_kept() -> None:
    """成交价抄成「一个65000左右」，读不出，里面的「一」和 65000 都留在提醒里。"""
    passage = "买了0.1个BTC，一个65000左右"
    cells = row(side="buy", coin="BTC", quantity="0.1个BTC", price="一个65000左右")

    assert left(passage, cells) == ("一", "65000")


def test_a_total_copied_with_altogether_and_not_read_keeps_its_one() -> None:
    """成交金额抄成「一共6000 USDT」，读不出，里面的「一」和 6000 都留在提醒里。"""
    passage = "买了0.1个BTC，一共6000 USDT"
    cells = row(side="buy", coin="BTC", quantity="0.1个BTC", total="一共6000 USDT")

    assert left(passage, cells) == ("一", "6000")


# --- 紧挨在「一共」或「一股」前面的数 ----------------------------------------


def read(
    passage: str, cells: dict[str, str], assets: AssetTable = BUILT_IN_ASSETS
) -> tuple[str | None, str | None, tuple[str, ...], set[str]]:
    """这个函数让模型回一行买入，交回成交价、成交金额、没用上的数，和别的问题的种类。"""
    result, _ = run(passage, table(row(side="buy", **cells)), assets=assets)
    assert isinstance(result, Extracted)
    (draft,) = result.drafts
    issues = {
        f"{issue.kind.name}:{issue.field.value if issue.field else ''}"
        for issue in result.issues
        if issue.kind is not IssueKind.NUMBERS_LEFT_OVER
    }
    price = None if draft.price is None else str(draft.price)
    total = None if draft.total is None else str(draft.total)
    return price, total, left(passage, row(side="buy", **cells), assets=assets), issues


BTC = {"coin": "BTC", "quantity": "0.1个BTC"}
KO = {"coin": "KO", "quantity": "2股"}

FIGURE_BEFORE_A_ONE = [
    (
        "1",
        "买了0.1个BTC，65000一共6500",
        {**BTC, "price": "65000", "total": "6500"},
        BUILT,
        ("65000", "6500", (), set()),
    ),
    (
        "2",
        "买了0.1个BTC，65000一共花了6500 USDT",
        {**BTC, "price": "65000", "total": "6500 USDT"},
        BUILT,
        ("65000", "6500", (), set()),
    ),
    ("3", "买了2股KO，70一股", {**KO, "price": "70"}, EURO, ("70", None, (), set())),
    (
        "4",
        "买了2股KO，70一股，一共140",
        {**KO, "price": "70", "total": "140"},
        EURO,
        ("70", "140", (), set()),
    ),
    ("5", "买了2股KO，1.5一股", {**KO, "price": "1.5"}, EURO, ("1.5", None, (), set())),
    (
        "6",
        "买了0.1个BTC，65000一共一个",
        {**BTC, "price": "65000"},
        BUILT,
        ("65000", None, ("一",), set()),
    ),
    (
        "7",
        "买了2个KO，70一股",
        {"coin": "KO", "quantity": "2个", "price": "70"},
        BUILT,
        ("70", None, ("一",), set()),
    ),
    (
        "8 一直",
        "买了0.1个BTC，价格65000一直没动",
        {**BTC, "price": "65000"},
        BUILT,
        (None, None, ("65000一",), {"CUTS_A_NUMBER:price"}),
    ),
    (
        "8 一下",
        "买了0.1个BTC，价格65000一下就涨了",
        {**BTC, "price": "65000"},
        BUILT,
        (None, None, ("65000一",), {"CUTS_A_NUMBER:price"}),
    ),
    (
        "8 一手",
        "买了2股KO，70一手",
        {**KO, "price": "70"},
        EURO,
        (None, None, ("70一",), {"CUTS_A_NUMBER:price"}),
    ),
    (
        "8 六万五",
        "买了0.1个BTC，六万五一共六千五",
        {**BTC, "price": "六万五", "total": "六千五"},
        BUILT,
        (None, "6500", ("六万五一",), {"CUTS_A_NUMBER:price"}),
    ),
    (
        "9 nothing after",
        "买了0.1个BTC，65000一，手续费1",
        {**BTC, "price": "65000", "fee": "1"},
        BUILT,
        (None, None, ("65000一",), {"CUTS_A_NUMBER:price"}),
    ),
    (
        "9 a space",
        "买了0.1个BTC，65000一 共6500",
        {**BTC, "price": "65000", "total": "6500"},
        BUILT,
        (None, "6500", ("65000一",), {"CUTS_A_NUMBER:price"}),
    ),
    (
        "10 30万一个",
        "买了0.1个BTC，30万一个",
        {**BTC, "price": "30万一个"},
        BUILT,
        (None, None, ("30万一",), {"NUMBER_UNSURE:price"}),
    ),
    (
        "10 六万五千",
        "买了0.1个BTC，六万五千一共六千五",
        {**BTC, "price": "六万五千", "total": "六千五"},
        BUILT,
        (None, "6500", ("六万五千一",), {"CUTS_A_NUMBER:price"}),
    ),
    (
        "10 30万一共",
        "买了1个BTC，30万一共30万",
        {"coin": "BTC", "quantity": "1个BTC", "price": "30万一", "total": "30万"},
        BUILT,
        ("301000", "300000", (), set()),
    ),
    (
        "11 一个65000",
        "买了0.1个BTC，一个65000",
        {**BTC, "price": "65000"},
        BUILT,
        ("65000", None, (), set()),
    ),
    ("11 一股70", "买了2股KO，一股70", {**KO, "price": "70"}, EURO, ("70", None, (), set())),
    (
        "11 一共花了",
        "买了0.1个BTC，价格65000，一共花了6500",
        {**BTC, "price": "65000", "total": "6500"},
        BUILT,
        ("65000", "6500", (), set()),
    ),
    (
        "11 再买一个",
        "买了0.1个BTC价格65000，再买一个 65000",
        {**BTC, "price": "65000"},
        BUILT,
        ("65000", None, ("一", "65000"), set()),
    ),
    (
        "11 十一个",
        "买了十一个DOGE，价格0.1",
        {"coin": "DOGE", "quantity": "十一个", "price": "0.1"},
        BUILT,
        ("0.1", None, (), set()),
    ),
]


@pytest.mark.parametrize(
    ("name", "passage", "cells", "assets", "expected"),
    FIGURE_BEFORE_A_ONE,
    ids=[case[0] for case in FIGURE_BEFORE_A_ONE],
)
def test_a_figure_right_before_a_one_that_begins_a_word_is_read_and_no_other_one_is(
    name: str,
    passage: str,
    cells: dict[str, str],
    assets: AssetTable,
    expected: tuple[str | None, str | None, tuple[str, ...], set[str]],
) -> None:
    """阿拉伯数字后紧跟「一共」「一股」「一个」时「一」和数分开，「65000一共6500」读成两个数。
    「一直」「一下」「一手」的「一」留在数里，「65000一直没动」抄「65000」算切开，成交价留空。
    数以中文数字或「万」结尾时「一」不分开：「30万一共30万」的「30万一」读成 301000。
    """
    assert read(passage, cells, assets) == expected
