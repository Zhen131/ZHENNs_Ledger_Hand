"""这个文件测口语考题新加的一项：用欧元付钱买股票时，换汇汇率对不对。

一句考题可以指定带欧元的考试账本（`"book": "exam-euro"`），然后拿它去问。
一笔标准答案可以写明应该带的汇率，和这个汇率由哪个口头报的成交价算出；检查程序会把它重算一遍。
发出去的汇率，和标准答案相差不到标准答案的万分之一算对；标准答案没写汇率的那一笔，不判汇率。
所有句子和数字都是编的，没有一句是真考题。
"""

from __future__ import annotations

import json
from pathlib import Path

from evals.spoken_judge import RATE_CELL, Ending, Observed, SentTrade, judge
from evals.spoken_run import observe, say_sentence
from evals.spoken_set import GoldRate, SpokenSet, gold_problems, load_spoken_set
from tests.evals.test_spoken_run import _said, gold_trade, model, ports
from tests.flows.scripted_flow import row

TEXT = "2026年11月20日14:43花了128欧元买了2股KO，一股69.5美元，换汇费0.19欧元"
KO = gold_trade(
    asset=_said("KO", "KO"),
    quantity=_said("2", "2"),
    price={"computed": True},
    total=_said("128", "128"),
    quote=_said("EUR", "欧元"),
    fee=_said("0.19", "0.19"),
    fee_asset=_said("EUR", "欧元"),
)
RATE = {"value": "1.0859375", "from": "69.5"}
ROW = row(
    side="buy",
    coin="KO",
    quantity="2股",
    price="69.5美元",
    total="128欧元",
    fee="0.19欧元",
    time="2026年11月20日14:43",
)


def euro_set(tmp_path: Path, rate: dict[str, str] | None = RATE, *, book: bool = True) -> SpokenSet:
    """造一份只有一句考题的口语考题集：128 欧元买 2 股 KO，一股 69.5 美元。

    可以指定标准答案的汇率，也可以指定这句用不用带欧元的账本；返回读出来的考题集。
    """
    trade = KO | ({"cost_rate": rate} if rate is not None else {})
    sentence: dict[str, object] = {
        "id": "R70-01",
        "kind": "invented",
        "language": "zh",
        "enabled": True,
        "text": TEXT,
        "gold": {"expect": "send", "trades": [trade]},
    }
    if book:
        sentence["book"] = "exam-euro"
    data = {
        "about": "invented",
        "tier": "r70",
        "half": "practice",
        "book": "exam",
        "now": "2026-11-24T23:55:00+01:00",
        "zone": "Europe/Budapest",
        "sentences": [sentence],
    }
    path = tmp_path / "spoken-r70-practice.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return load_spoken_set(path)


def test_a_gold_rate_is_read_with_the_price_it_comes_from(tmp_path: Path) -> None:
    """标准答案的汇率 1.0859375 连同它依据的成交价 69.5 一起读出来，这句用的是带欧元的账本。

    2 股乘 69.5 美元再除以 128 欧元，正好是 1.0859375，所以检查不报问题。
    """
    spoken = euro_set(tmp_path)

    (sentence,) = spoken.sentences
    assert sentence.book == "exam-euro"
    assert sentence.gold.trades[0].cost_rate == GoldRate(value="1.0859375", said_price="69.5")
    assert gold_problems(spoken) == []


def test_a_gold_rate_that_is_not_worked_out_from_the_gold_figures_is_a_problem(
    tmp_path: Path,
) -> None:
    """标准答案写的汇率是 1.09，不等于 2 股乘 69.5 除以 128 的结果，检查要报一条问题。"""
    spoken = euro_set(tmp_path, {"value": "1.09", "from": "69.5"})

    assert [words for _, words in gold_problems(spoken)] == [
        "trade 1: cost_rate: is not quantity × the price said ÷ total, to ten places"
    ]


def test_said_against_the_euro_book_the_rate_sent_is_the_gold_one(tmp_path: Path) -> None:
    """拿带欧元的账本去问，发出去的买卖计价币是 EUR、汇率是 1.0859375，判分不挑出汇率这一栏。

    这一句判「存对了」（每栏都对、没有错栏）。
    """
    spoken = euro_set(tmp_path)
    (sentence,) = spoken.sentences

    saids, answered = say_sentence(sentence, spoken, ports(model(TEXT, [ROW])))
    observed = observe([said for _, said in saids], answered, spoken.zone)

    (sent,) = observed.sent
    assert (sent.values["quote"], sent.cost_rate) == ("EUR", "1.0859375")
    (result,) = judge(sentence, observed, spoken.zone)
    assert RATE_CELL not in result.wrong
    assert result.ending is Ending.CLEAN


def _judged(spoken: SpokenSet, cost_rate: str | None, marked: frozenset[str] = frozenset()):  # type: ignore[no-untyped-def]
    """手造一笔发出去的 KO 买卖（汇率、标记按参数给），按这套考题判一次分，返回判分结果。"""
    (sentence,) = spoken.sentences
    values = {
        "side": "buy",
        "asset": "KO",
        "quantity": "2",
        "price": "64",
        "total": "128",
        "quote": "EUR",
        "fee": "0.19",
        "fee_asset": "EUR",
        "occurred": "2026-11-20 14:43",
        "platform": "",
    }
    sent = SentTrade(number=1, values=values, marked=marked, cost_rate=cost_rate)
    (result,) = judge(sentence, Observed(sent=(sent,)), spoken.zone)
    return result


def test_no_rate_sent_where_the_gold_holds_one_is_a_wrong_figure_with_no_mark(
    tmp_path: Path,
) -> None:
    """标准答案有汇率，发出去的买卖没带汇率：汇率一栏判错。

    程序没做标记，所以算「悄悄错」。
    """
    result = _judged(euro_set(tmp_path), None)

    assert result.wrong == {RATE_CELL}
    assert result.ending is Ending.SILENT


def test_a_rate_within_a_ten_thousandth_is_right_and_beyond_it_is_wrong(tmp_path: Path) -> None:
    """标准答案的汇率是 1.0859375，差距按占标准答案的比例算。

    发出去 1.0860（约差万分之 0.6）判「存对了」，发出去 1.0861（约差万分之 1.5）判错。
    """
    spoken = euro_set(tmp_path)

    assert _judged(spoken, "1.0860").ending is Ending.CLEAN
    assert _judged(spoken, "1.0861").wrong == {RATE_CELL}


def test_a_wrong_rate_with_its_own_mark_is_marked_not_silent(tmp_path: Path) -> None:
    """汇率发成 10.859375（错了），但程序在汇率这一栏做了标记：判成「有标记」，不是悄悄错。"""
    result = _judged(euro_set(tmp_path), "10.859375", marked=frozenset({RATE_CELL}))

    assert result.ending is Ending.MARKED


def test_a_trade_whose_gold_holds_no_rate_has_none_judged(tmp_path: Path) -> None:
    """标准答案没写汇率，这句也不用带欧元的账本，发出去的买卖也没带汇率。

    汇率一栏不判，这一句判「存对了」。
    """
    result = _judged(euro_set(tmp_path, None, book=False), None)

    assert RATE_CELL not in result.wrong
    assert result.ending is Ending.CLEAN
