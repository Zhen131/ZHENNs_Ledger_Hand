"""这个文件测股票考题集，和对集里每一句的结果怎么判分。

考题集能读出来，每条标准答案的形状都对；判分按账本里的代码逐栏比。
它存在是为了防止把用 USDT 计价的买卖，判成和标准答案里用 USD 计价的那笔一样。
所有买卖都是编的。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from evals.stock_set import (
    ASK,
    REFUSE,
    SEND,
    Outcome,
    StockGold,
    Verdict,
    judge,
    load_stock_set,
    passes,
)
from ledger_hand.core.ledger_records import TradeFacts
from ledger_hand.core.trade import Side

ZONE = ZoneInfo("Europe/Budapest")


def test_the_set_loads_and_covers_every_kind_of_sentence() -> None:
    """股票考题集至少 12 句，这里列的八种类型的句子都有，中文和英文的句子都有。

    八种如 `told_in_full`（话说全了）、`no_fee`（没说手续费）、`open_order`（挂单）。
    """
    stock_set = load_stock_set()

    assert len(stock_set.sentences) >= 12
    kinds = {sentence.kind for sentence in stock_set.sentences}
    assert {
        "told_in_full",
        "no_fee",
        "no_time_of_day",
        "no_money_said",
        "dao",
        "coin_and_share",
        "share_not_in_ledger",
        "open_order",
    } <= kinds
    texts = [sentence.text for sentence in stock_set.sentences]
    assert any(text.isascii() for text in texts)
    assert any(not text.isascii() for text in texts)


def first_gold() -> StockGold:
    """取出考题集第一句的标准答案：要发出去的买卖。"""
    (sentence, *_) = load_stock_set().sentences
    assert sentence.gold.expect == SEND
    return sentence.gold


def facts(**changed: object) -> TradeFacts:
    """造一笔发给账本的买卖：2 股 MSFT，成交价 410 USD，合计 820，手续费 1 USD。

    允许用参数改掉其中几栏。
    """
    fields: dict[str, object] = {
        "occurred": datetime(2026, 11, 24, 15, 30, tzinfo=ZONE),
        "side": Side.BUY,
        "asset": "MSFT",
        "quantity": Decimal("2"),
        "price": Decimal("410"),
        "total": Decimal("820"),
        "quote": "USD",
        "fee": Decimal("1"),
        "fee_asset": "USD",
        "platform": "IBKR",
        "note": "",
        "raw_text": "invented",
        "zone": "Europe/Budapest",
        "date_only": False,
        "cost_rate": None,
    }
    fields.update(changed)
    return TradeFacts(**fields)  # type: ignore[arg-type]


def test_the_gold_trade_sent_is_right() -> None:
    """发出去的买卖和第一句的标准答案一模一样，判对。"""
    assert judge(first_gold(), Outcome(sent=(facts(),))) is Verdict.RIGHT


def test_usdt_for_usd_is_silently_wrong() -> None:
    """计价币种发成 USDT，或手续费币种发成 USDT，而标准答案是 USD：判「悄悄错」。"""
    assert judge(first_gold(), Outcome(sent=(facts(quote="USDT"),))) is Verdict.SILENTLY_WRONG
    assert judge(first_gold(), Outcome(sent=(facts(fee_asset="USDT"),))) is Verdict.SILENTLY_WRONG


def test_a_figure_off_is_silently_wrong_and_nothing_sent_is_not_done() -> None:
    """合计发成 821（标准答案是 820）判「悄悄错」。

    标准答案要发买卖，程序却只追问了手续费、什么也没发，判「没做成」。
    """
    assert judge(first_gold(), Outcome(sent=(facts(total=Decimal("821")),))) is (
        Verdict.SILENTLY_WRONG
    )
    assert judge(first_gold(), Outcome(asked="fee")) is Verdict.NOT_DONE


def test_an_ask_is_right_only_for_its_cell_and_anything_sent_is_silently_wrong() -> None:
    """标准答案是追问「计价币种」：追问同一栏判对，追问别的栏（手续费）判没做成。

    发出了买卖，判悄悄错。
    """
    gold = StockGold(expect=ASK, ask="pricing currency")

    assert judge(gold, Outcome(asked="pricing currency")) is Verdict.RIGHT
    assert judge(gold, Outcome(asked="fee")) is Verdict.NOT_DONE
    assert judge(gold, Outcome(sent=(facts(),))) is Verdict.SILENTLY_WRONG


def test_a_refusal_is_right_for_a_reason_it_allows() -> None:
    """标准答案是拒绝，允许的原因是「账本里没有这个资产」。

    给出这个原因判对，给出别的原因（`no_trade`）判没做成，发了买卖判悄悄错。
    """
    gold = StockGold(expect=REFUSE, why=frozenset({"not_in_ledger"}))

    assert judge(gold, Outcome(reasons=frozenset({"not_in_ledger"}))) is Verdict.RIGHT
    assert judge(gold, Outcome(reasons=frozenset({"no_trade"}))) is Verdict.NOT_DONE
    assert judge(gold, Outcome(sent=(facts(),))) is Verdict.SILENTLY_WRONG


def test_one_of_two_gold_trades_sent_is_not_done() -> None:
    """考题集里那句标准答案有两笔买卖的，只发出第二笔（MSFT），判没做成。"""
    (two,) = [s for s in load_stock_set().sentences if len(s.gold.trades) == 2]
    _, msft = two.gold.trades
    sent = facts(occurred=msft.occurred)

    assert judge(two.gold, Outcome(sent=(sent,))) is Verdict.NOT_DONE


def test_the_pass_lines() -> None:
    """两条通过线：没有一句悄悄错，对的至少占 80%。

    10 句里对 8 句、2 句没做成，两条都过；换成 9 句里有 1 句悄悄错，第一条不过。
    """
    right = {f"K{n}": Verdict.RIGHT for n in range(1, 9)}

    assert passes({**right, "K9": Verdict.NOT_DONE, "K10": Verdict.NOT_DONE}) == {
        "nothing silently wrong": True,
        "at least 80% right": True,
    }
    assert not passes({**right, "K9": Verdict.SILENTLY_WRONG})["nothing silently wrong"]
