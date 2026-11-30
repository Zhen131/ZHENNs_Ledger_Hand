"""这个文件把「用另一种钱付」的几条硬规矩，对示例表里的每一行核一遍。
第一条：送出的每一笔，成交价和成交金额都用付的那种钱；数量乘成交价和成交金额差不超过 0.01。
只有付的钱不是资产自己定价的钱时，才带汇率。
第二条：成交价和成交金额用了两种钱，又有一个数没说，就不算那个数，要追问。
第三条：没有假定币种的买卖，回话不说「这是假定」；没走这条路的买卖，不提换汇费。
另有几条：E4 现在走这条路；用付的钱说的成交价对不上时，回话说它没用上；
模型把 BTC 抄成付的钱时，不送也不追问。
账本用 `paid_apart_books` 造；句子和数字都是编的。
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from decimal import Decimal

import pytest

from ledger_hand.core.ledger_limits import TOTAL_TOLERANCE
from ledger_hand.flows.conversation import Said
from ledger_hand.flows.recorded import RecordEnding
from ledger_hand.ledger.fake_ledger import FakeLedger
from tests.flows import paid_apart_books as books
from tests.flows.test_paid_apart_examples import (
    E1,
    E1_ROW,
    E3,
    E3_ROW,
    E16,
    E16_ROW,
    E17,
    GUESS,
    KO,
    NO_FX_FEE,
    PEP,
    talk,
)

type Book = Callable[[], FakeLedger]

BTC = {"side": "buy", "coin": "BTC", "quantity": "0.001个BTC", "time": "今天上午10点"}
# 示例表里每一行会送出买卖的：（名字，账本，说的话，模型读到的行）。
SENT: list[tuple[str, Book, tuple[str, ...], list[dict[str, str]]]] = [
    ("E1", books.jia, (E1,), [E1_ROW]),
    (
        "E2",
        books.jia,
        ("今天15:30花了100欧元买了3股KO，一股36.2美元，手续费0",),
        [KO | {"quantity": "3股", "price": "36.2美元", "total": "100欧元", "fee": "0"}],
    ),
    ("E3", books.jia, (E3,), [E3_ROW]),
    (
        "E11",
        books.jia,
        ("今天上午10点花了95欧元买了0.001个BTC，价格98000 USDT，手续费0",),
        [BTC | {"price": "98000 USDT", "total": "95欧元", "fee": "0"}],
    ),
    (
        "E13",
        books.jia,
        ("今天15:30花了128欧元买了2股KO，一股6.95美元，手续费0",),
        [KO | {"price": "6.95美元", "total": "128欧元", "fee": "0"}],
    ),
    (
        "E13b",
        books.jia,
        ("今天15:30花了12.8欧元买了2股KO，一股69.5美元，手续费0",),
        [KO | {"price": "69.5美元", "total": "12.8欧元", "fee": "0"}],
    ),
    ("E16", books.jia, (E16, "69.5"), [E16_ROW]),
    ("E17a", books.jia, (E17,), [KO | {"price": "69.5美元", "total": "128欧元", "fee": "0.19欧"}]),
    (
        "E17b",
        books.jia,
        (E17, "69.5"),
        [KO | {"price": "64欧元", "total": "128欧元", "fee": "0.19欧"}],
    ),
    (
        "E18",
        books.jia,
        ("今天15:30花了128欧元买了2股KO，一股69.5美元",),
        [KO | {"price": "69.5美元", "total": "128欧元"}],
    ),
    (
        "E19",
        books.jia,
        ("今天15:30花了128欧元买了2股KO，一股69.5美元，换汇费0.2美元",),
        [KO | {"price": "69.5美元", "total": "128欧元", "fee": "0.2美元"}],
    ),
    (
        "E23",
        books.jia,
        (E1 + "；又花了160美元买了1股PEP，手续费0",),
        [E1_ROW, PEP | {"time": "今天15:30"}],
    ),
    (
        "E24",
        books.jia,
        ("今天15:30花了160美元买了1股PEP，手续费0；又" + E1[7:],),
        [PEP | {"time": "今天15:30"}, E1_ROW],
    ),
    (
        "E25",
        books.jia,
        ("今天15:30花了1000人民币买了1股KO，一股140美元，手续费0",),
        [KO | {"quantity": "1股", "price": "140美元", "total": "1000人民币", "fee": "0"}],
    ),
]
OWN_MONEY = {"KO": "USD", "PEP": "USD", "AAPL": "USD", "BTC": "USDT", "ETH": "USDT"}


def _last(book: Book, said: tuple[str, ...], rows: list[dict[str, str]]) -> Said:
    """这个函数在新账本上依次说 `said` 里的每一句，返回最后一句的结果。"""
    return talk(*said, rows=rows, ledger=book())[-1]


@pytest.mark.parametrize(("name", "book", "said", "rows"), SENT, ids=[line[0] for line in SENT])
def test_every_trade_sent_is_in_the_money_paid_and_carries_a_rate_only_across_moneys(
    name: str, book: Book, said: tuple[str, ...], rows: list[dict[str, str]]
) -> None:
    """示例表里会送出买卖的 14 行，送出的每张卡都应该合规矩。
    成交价和成交金额用付的钱，数量乘成交价和成交金额差不超过 0.01。
    付的钱不是资产自己的定价币种，才带汇率。用资产自己的钱说的成交价，不在数量、成交价、成交金额、手续费这四格里。
    """
    result = _last(book, said, rows)

    assert result.recorded is not None and result.recorded.ending is RecordEnding.SENT, name
    for card in result.recorded.trades:
        assert card.quote is not None and card.price is not None and card.total is not None
        assert card.quantity is not None
        # 成交价和成交金额用同一种钱：付的那种，也就是这张卡自己的币种。
        assert abs(card.quantity * card.price - card.total) <= TOTAL_TOLERANCE
        across = card.quote != OWN_MONEY[card.asset]
        assert (card.cost_rate is not None) is across, name
    for state, marked in zip(
        (result.recorded.progress.trades[number - 1] for number in result.recorded.numbers),
        result.recorded.marked,
        strict=True,
    ):
        record = state.record or state.card
        assert record is not None
        said_price = record.said_price
        if said_price is None:
            continue
        # 用资产自己的钱说的成交价，不在这四个格子里的任何一个。
        figures = {record.quantity, record.price, record.total, record.fee}
        assert said_price.amount not in figures, name
        assert marked.rate is not None and marked.rate.said == said_price


# 成交价和成交金额用了两种钱，有一个数没说：（名字，账本，说的话，行，追问开头）。
ACROSS: list[tuple[str, Book, str, dict[str, str], str]] = [
    (
        "E14",
        books.jia,
        "今天15:30花了128欧元买了KO，一股69.5美元，手续费0",
        {"side": "buy", "coin": "KO", "price": "69.5美元", "total": "128欧元", "fee": "0"},
        "[Trade 1 of 1: quantity]",
    ),
    (
        "E14 with no money KO is priced in",
        books.ding,
        "今天15:30花了128欧元买了KO，一股69.5美元，手续费0",
        {"side": "buy", "coin": "KO", "price": "69.5美元", "total": "128欧元", "fee": "0"},
        "[Trade 1 of 1: quantity]",
    ),
    (
        "E9 with no quantity",
        books.jia,
        "今天15:30花了128欧元买了KO，一股69.5 USDT",
        {"side": "buy", "coin": "KO", "price": "69.5 USDT", "total": "128欧元"},
        "[Trade 1 of 1: quantity]",
    ),
    (
        "E12 with no quantity",
        books.jia,
        "今天上午10点花了100美元买了BTC，价格98000 USDT，手续费0",
        {"side": "buy", "coin": "BTC", "price": "98000 USDT", "total": "100美元", "fee": "0"},
        "[Trade 1 of 1: quantity]",
    ),
    (
        "E15",
        books.jia,
        "今天15:30用欧元买了2股KO，一股69.5美元，手续费0",
        KO | {"price": "69.5美元", "price_currency": "欧元", "fee": "0"},
        "[Trade 1 of 1: total]",
    ),
    (
        "E4 with no quantity",
        books.jia,
        "今天15:30花了210欧元买了AAPL，一股230美金，换汇费0.3欧元",
        {"side": "buy", "coin": "AAPL", "price": "230美金", "total": "210欧元", "fee": "0.3欧元"},
        "[Trade 1 of 1: quantity]",
    ),
]


@pytest.mark.parametrize(
    ("name", "book", "said", "cells", "label"), ACROSS, ids=[line[0] for line in ACROSS]
)
def test_no_amount_is_worked_out_from_figures_said_in_two_moneys(
    name: str, book: Book, said: str, cells: dict[str, str], label: str
) -> None:
    """成交价和成交金额用了两种钱，而数量或成交金额没说时，应该追问，不送出。
    草稿里没有任何一个数是算出来的，记录和卡都还没有，账本也没收到提议。
    """
    ledger = book()
    (result,) = talk(said, rows=[{"time": "今天15:30"} | cells], ledger=ledger)

    assert result.recorded is not None
    assert result.recorded.ending is RecordEnding.ASKING, (name, result.reply)
    assert result.reply.startswith(label), (name, result.reply)
    for state in result.recorded.progress.trades:
        assert state.record is None and state.card is None
        assert state.draft.derived == frozenset()
    assert "propose_add" not in ledger.calls


NOT_GUESSED = ["E2", "E11", "E13", "E13b", "E16", "E17a", "E17b", "E18", "E19", "E23", "E24", "E25"]


@pytest.mark.parametrize("name", ["E1", *NOT_GUESSED])
def test_no_trade_whose_money_was_named_says_it_is_a_guess(name: str) -> None:
    """E1 和另外 12 行（例如 E2、E11、E25）里，用户明说了币种，回话不应该说「This is a guess」。
    这些回话都说了付的那笔钱不含换汇费。
    """
    (_, book, said, rows) = next(line for line in SENT if line[0] == name)
    result = _last(book, said, rows)

    assert GUESS not in result.reply
    assert NO_FX_FEE in result.reply


# 示例表里不走这条路的行，各说一次：（名字，账本，说的话，行）。
def _aapl_in_cny() -> FakeLedger:
    """这个函数造一本和 `books.jia` 一样的账本，只是 AAPL 的自有币种改成 CNY。"""
    assets = tuple(
        dataclasses.replace(one, price_currency="CNY") if one.code == "AAPL" else one
        for one in books.JIA_ASSETS
    )
    return FakeLedger(
        assets=assets, trades=books.JIA_TRADES, prices=books.JIA_PRICES
    ).taking_cards()


NOT_THIS_WAY: list[tuple[str, Book, str, dict[str, str]]] = [
    ("E4 in CNY", _aapl_in_cny, "今天15:30花了210欧元买了1股AAPL，一股230美金，换汇费0.3欧元",
     {"side": "buy", "coin": "AAPL", "quantity": "1股", "price": "230美金", "total": "210欧元",
      "fee": "0.3欧元", "time": "今天15:30"}),
    ("E5", books.jia, "今天15:30花了150欧元买了1股PEP，一股160美金，手续费0",
     PEP | {"price": "160美金", "total": "150欧元", "time": "今天15:30"}),
    ("E6", books.yi, E1, E1_ROW),
    ("E7", books.bing, E1, E1_ROW),
    ("E8", books.ding, E1, E1_ROW),
    ("E9", books.jia, "今天15:30花了128欧元买了2股KO，一股69.5 USDT",
     KO | {"price": "69.5 USDT", "total": "128欧元"}),
    ("E12", books.jia, "今天上午10点花了100美元买了0.001个BTC，价格98000 USDT，手续费0",
     BTC | {"price": "98000 USDT", "total": "100美元", "fee": "0"}),
    ("E20", books.jia, "今天上午10点在欧易买了0.5个ETH，价格2400 USDT，手续费0",
     {"side": "buy", "coin": "ETH", "quantity": "0.5个ETH", "price": "2400 USDT", "fee": "0",
      "platform": "欧易", "time": "今天上午10点"}),
    ("E21", books.jia, "今天15:30花了128，买了2股KO，一股69.5美元，换汇费0.19欧元",
     KO | {"price": "69.5美元", "total": "128", "fee": "0.19欧元"}),
    ("E22", books.jia, "今天15:30花了128欧元买了2股KO，一股69.5，换汇费0.19欧元",
     KO | {"price": "69.5", "total": "128欧元", "fee": "0.19欧元"}),
]  # fmt: skip


def test_e4_now_goes_this_way_with_its_price_a_guess_from_the_shares_own_currency() -> None:
    """花 210 欧元买 1 股 AAPL，一股 230 美金，而 AAPL 上一笔用的是欧元。
    这笔现在走这条路：回话说不含换汇费，也说「美金」按 AAPL 的自有币种算；每张卡都带汇率。
    """
    said = "今天15:30花了210欧元买了1股AAPL，一股230美金，换汇费0.3欧元"
    cells = {"side": "buy", "coin": "AAPL", "quantity": "1股", "price": "230美金",
             "total": "210欧元", "fee": "0.3欧元", "time": "今天15:30"}  # fmt: skip
    (result,) = talk(said, rows=[cells], ledger=books.jia())

    assert NO_FX_FEE in result.reply
    assert "AAPL's own currency in the ledger (its last trade used EUR)" in result.reply
    assert result.recorded is not None
    assert all(card.cost_rate is not None for card in result.recorded.trades)


@pytest.mark.parametrize(
    ("name", "book", "said", "cells"), NOT_THIS_WAY, ids=[line[0] for line in NOT_THIS_WAY]
)
def test_a_trade_that_does_not_go_this_way_says_nothing_of_an_fx_fee_or_a_rate(
    name: str, book: Book, said: str, cells: dict[str, str]
) -> None:
    """示例表里不走这条路的行（E4 改用 CNY、E5 到 E9、E12、E20 到 E22），各说一次。
    回话里不提换汇费，也没有「（USD for 1…」这样的汇率写法；送出的卡都没有汇率。
    """
    (result,) = talk(said, rows=[cells], ledger=book())

    assert NO_FX_FEE not in result.reply, name
    assert "(USD for 1" not in result.reply and "(USDT for 1" not in result.reply
    assert result.recorded is not None
    assert all(card.cost_rate is None for card in result.recorded.trades)


def test_a_price_said_in_the_money_paid_that_does_not_agree_is_said_not_to_be_used() -> None:
    """用户说花 128 欧元买 2 股、一股 60 欧元，和成交金额 128 对不上。
    先追问美元成交价，用户答 69.5 后，成交价算成 64、汇率 1.0859375。
    回话说用户说的一股 60 欧元没有用上。
    """
    said = "今天15:30花了128欧元买了2股KO，一股60欧元，换汇费0.19欧元"
    cells = KO | {"price": "60欧元", "total": "128欧元", "fee": "0.19欧元"}
    first, then = talk(said, "69.5", rows=[cells], ledger=books.jia())

    assert first.reply.startswith("[Trade 1 of 1: price in USD]")
    assert then.recorded is not None
    (card,) = then.recorded.trades
    assert (card.price, card.cost_rate) == (Decimal(64), Decimal("1.0859375"))
    assert "the 60 EUR a share you said was not used" in then.reply


def test_a_price_said_in_the_money_paid_that_agrees_is_not_said() -> None:
    """用户说一股 64 欧元，和成交金额 128、数量 2 对得上时，回话里不说「没有用上」。"""
    first, then = talk(
        E17,
        "69.5",
        rows=[KO | {"price": "64欧元", "total": "128欧元", "fee": "0.19欧"}],
        ledger=books.jia(),
    )

    assert "was not used" not in then.reply


@pytest.mark.parametrize(
    "cells",
    [
        {"quantity": "0.01526391个BTC", "total": "950U"},
        {"quantity": "0.01526391", "price": "950U"},
    ],
)
def test_a_trade_that_cannot_be_recorded_is_told_so_and_nothing_is_asked(
    cells: dict[str, str],
) -> None:
    """用户说在 OKX 花 950U 买 0.01526391 个 BTC，而模型把 BTC 抄成了付的钱。
    账本不用 BTC 给买卖标价，所以应该什么也不送、不追问，回话说账本不用 BTC 标价。
    两种读法：数量加成交金额，或数量加成交价。
    """
    # 模型把币抄成了成交用的钱：账本没有这样的标价币种。
    said = "今天17:03在OKX，0.01526391个BTC，花了950U，手续费是0。"
    row_cells = {"side": "buy", "coin": "BTC", "price_currency": "BTC", "fee": "0"} | cells
    (result,) = talk(said, rows=[row_cells | {"time": "今天17:03"}], ledger=books.jia())

    assert result.recorded is not None
    assert result.recorded.ending is RecordEnding.NOTHING_TO_SEND, result.reply
    assert "the ledger does not price trades in BTC" in result.reply
