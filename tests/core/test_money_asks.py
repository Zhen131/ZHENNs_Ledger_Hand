"""这个文件测助手不记录的钱的动作（入金、出金、换汇、分红），和问任何一种钱还剩多少。
它存在是为了防止两种出错。
一是把只说了一句的入金、分红当成买卖记下来。
二是把问余额的话读错成别的钱。不问账本也不问模型，句子都是编的。
"""

from __future__ import annotations

import pytest

from ledger_hand.core.ledger_table import names_of
from ledger_hand.core.money_asks import (
    Manual,
    Statement,
    asks_or_requests,
    left_asked,
    may_be_exchange,
    money_named,
    named_money,
    statement,
)

BUILT_IN = tuple(name for name, _ in names_of(()).built_in)
HELD = (*BUILT_IN, "KO", "Coca-Cola", "可口可乐")


@pytest.mark.parametrize(
    ("said", "kinds"),
    [
        ("我今天入金了500 USDT", (Manual.DEPOSIT,)),
        ("我入了500美金", (Manual.DEPOSIT,)),
        ("今天转入了300U", (Manual.DEPOSIT,)),
        ("在币安充值了1000 USDT", (Manual.DEPOSIT,)),
        ("I deposited 500 USDT today", (Manual.DEPOSIT,)),
        ("Topped up 200 USD this morning", (Manual.DEPOSIT,)),
        ("昨天从币安提现了200U", (Manual.WITHDRAWAL,)),
        ("今天出金了800 USDT", (Manual.WITHDRAWAL,)),
        ("Withdrew 300 USD to my bank today", (Manual.WITHDRAWAL,)),
        ("今天把100欧元换成了108美元", (Manual.EXCHANGE,)),
        ("Converted 100 EUR to USD today", (Manual.EXCHANGE,)),
        ("用1000人民币兑换了140美元", (Manual.EXCHANGE,)),
        ("可口可乐今天分红了2.1美元", (Manual.DIVIDEND,)),
        ("Got a 2.1 USD dividend from KO today", (Manual.DIVIDEND,)),
        ("苹果派息0.25美元", (Manual.DIVIDEND,)),
    ],
)
def test_a_statement_of_money_moved_is_read_with_its_kind(
    said: str, kinds: tuple[Manual, ...]
) -> None:
    # 账本里没有可口可乐：话里没点任何币或股票。
    """用户说「已经做了」的入金、出金、换汇、分红，认出是哪一种。
    例：「今天出金了800 USDT」是出金。这时没有同时说买卖。
    """
    assert statement(said, BUILT_IN) == Statement(kinds=kinds, with_trade=False)


@pytest.mark.parametrize(
    "said",
    [
        "入金500U，然后今天上午10点买了0.01个BTC，价格98000 USDT，手续费0",
        "Deposited 500 USDT and bought 0.01 BTC at 98000 USDT, fee 0",
        "提现200U之前卖了0.5个ETH，价格3000 USDT",
    ],
)
def test_a_statement_beside_a_buy_or_a_sell_says_a_trade_was_spoken_of(said: str) -> None:
    """同一句里还说了买卖时，认出的陈述要带上「同时说了买卖」。
    例：入金 500U，又买了 0.01 个 BTC。
    """
    found = statement(said, HELD)

    assert found is not None and found.with_trade


@pytest.mark.parametrize(
    "said",
    [
        # 提问和请求，仍和以前一样，交给问现金的那一步。
        "我一共入了多少金",
        "How much USD did I deposit?",
        "查一下我的入金",
        "看看我的提现记录",
        "我今天入金了500 USDT，现在还有多少？",
        "可口可乐分红了多少",
        # 买入金额、收入金额，以及买入 30 美金的 ETH。
        "今天买入金额500U的BTC",
        "收入金额是多少不重要，今天买了BTC",
        "买入了30美金的ETH",
        "卖出了200美金的ETH",
        # 换汇费是一笔买卖的手续费。
        "今天15:30花了128欧元买了2股KO，一股69.5美元，换汇费0.19欧元",
        "花了0.46欧买了KO，然后有一个 FX fee，这个好像是汇率转换的费用，是0.01欧元",
        # 点了币或股票的，是买入，不是换汇。
        "今天用100 USDT换了0.001个BTC",
        "把100美元换成了可口可乐的股票",
        # 这四种都不是。
        "今天上午10点买了0.01个BTC，价格98000 USDT，手续费0",
        "欧易还有多少币",
    ],
)
def test_no_statement_is_read_where_there_is_none(said: str) -> None:
    """提问和请求、买入金额之类的词、换汇费、用钱换币或股票，都不认成陈述。
    例：「我一共入了多少金」「买入了30美金的ETH」。
    """
    assert statement(said, HELD) is None


def test_asking_and_requesting_have_their_own_shapes() -> None:
    """提问和请求有各自的句式。
    例：「我还有多少USDT」「Show me my deposits」是，「我今天入金了500 USDT」不是。
    """
    assert asks_or_requests("我还有多少USDT")
    assert asks_or_requests("Show me my deposits")
    assert not asks_or_requests("我今天入金了500 USDT")


def test_an_exchange_needs_its_verb_and_a_money_before_the_ledger_is_asked() -> None:
    """换汇要有「换」的动词和一种钱，才值得去问账本。
    例：「换了300欧元」可能是；「今天换了个手机」、说「换汇费」的不是。
    """
    assert may_be_exchange("今天把100欧元换成了108美元")
    assert may_be_exchange("换了300欧元")
    # 问了账本之后发现点的是币：这是买入，不是换汇。
    assert may_be_exchange("今天用100 USDT换了0.001个BTC")
    assert statement("今天用100 USDT换了0.001个BTC", BUILT_IN) is None
    assert not may_be_exchange("换汇费0.19欧元，花了128欧元买了2股KO，一股69.5美元")
    assert not may_be_exchange("今天换了个手机")


@pytest.mark.parametrize(
    ("said", "code"),
    [
        ("我还有多少欧元", "EUR"),
        ("我还剩多少EUR", "EUR"),
        ("我还有多少福林", "HUF"),
        ("我还有多少人民币", "CNY"),
        ("我还有多少欧", "EUR"),
        ("欧还剩多少", "EUR"),
        ("How much euro do I have left?", "EUR"),
        ("我还有多少美金", None),
        ("我还有多少刀", None),
        ("我还有多少$", None),
    ],
)
def test_how_much_of_any_money_is_still_had_is_read_with_the_money_named(
    said: str, code: str | None
) -> None:
    """问任何一种钱还剩多少，读出点的是哪种钱。
    例：「我还有多少欧元」是 EUR；「我还有多少美金」含糊，读不出是哪一种。
    """
    assert left_asked(said)
    assert named_money(said) == code


@pytest.mark.parametrize(
    "said",
    ["欧易还有多少币", "我还有多少BTC", "我现在持有哪些币", "欧洲的股票还有多少"],
)
def test_no_balance_is_read_where_no_money_is_named(said: str) -> None:
    """话里没点任何钱，就不当成问余额。
    例：「欧易还有多少币」（欧易是平台）、「我还有多少BTC」。
    """
    assert not left_asked(said)


def test_the_moneys_named_are_read_in_order_a_vague_word_as_vague() -> None:
    """按先后顺序读出话里点到的钱，含糊的词记成「含糊」。
    例：「把100欧元换成了108美元」读成 EUR、USD。
    """
    assert money_named("把100欧元换成了108美元") == ("EUR", "USD")
    assert money_named("100U换成美金") == ("USDT", "vague")
    assert money_named("花了0.46欧") == ("EUR",)
    assert money_named("欧易") == ()
    assert money_named("100 GBP", extra=(("GBP", "GBP"),)) == ("GBP",)


@pytest.mark.parametrize(
    "said",
    [
        # 点了币或股票，就算同时说了一笔买卖（2026-11-26 返工）。
        "股息再投资了0.1股KO，一股70美元",
        "Dividend reinvested into 0.1 KO at 70 USD today",
        "今天分红到账，又补了0.1股KO，一股70美元",
        "Topped up my ETH position with 0.2 ETH at 2500 USDT today",
        "Topped up 0.1 BTC at 98000 USDT today",
        "今天入金后入了0.01个BTC，价格98000 USDT",
        "今天充值500U，上车了0.01个BTC，价格98000 USDT",
        "今天入金500U，梭哈了0.005个BTC，价格98000 USDT",
        "Deposited 500 USDT and went long 0.01 BTC at 98000 today",
        "Deposited 500 USDT, got 0.01 BTC at 98000 today",
        "Got a 2.1 USD dividend from KO today",
    ],
)
def test_a_statement_naming_a_coin_or_share_has_a_trade_beside_it(said: str) -> None:
    """话里点了币或股票，就算同时说了买卖。
    例：「股息再投资了0.1股KO」「入金后入了0.01个BTC」。
    """
    found = statement(said, HELD)

    assert found is not None and found.with_trade


@pytest.mark.parametrize(
    "said",
    ["我今天入金了500 USDT", "昨天分红到账2.1美元", "换了300欧元", "出金200 USDT"],
)
def test_a_pure_statement_names_no_coin_or_share(said: str) -> None:
    """话里没点币或股票的陈述，是纯陈述，没有同时说买卖。"""
    found = statement(said, HELD)

    assert found is not None and not found.with_trade
