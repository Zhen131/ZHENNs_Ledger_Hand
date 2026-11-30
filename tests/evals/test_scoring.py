"""这个文件测抽取量分的得分：一句话里的草稿，和标准答案对出多少对、漏多少、多多少。

每条测试都是手算好的小例子，说明里写明从标准答案和草稿算出来的个数。
它存在是为了防止漏记、多记、栏数对错算错，或者草稿顺序一换得分就变。
所有句子都是编的。
"""

from __future__ import annotations

import itertools
from datetime import date

import pytest

from evals.cells import CellOutcome, EmptyReason
from evals.scoring import Produced, ResultKind, Scores, add_up, score_sentence
from ledger_hand.core.trade import TradeDraft
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.reply_table import Field
from tests.evals.builders import draft, on_day, sentence

ONE = "昨天在 OKX 买了 0.5 ETH，价格 3,200，手续费 1U"
ONE_GOLD = {
    "side": "buy",
    "coin": ["ETH", "ETH"],
    "quantity": ["0.5 ETH", "0.5"],
    "price": ["3,200", "3200"],
    "fee": ["1U", "1"],
    "fee_currency": ["U", "USDT"],
    "time": ["昨天", "2026-10-04", "day"],
    "platform": ["OKX", "OKX"],
}
YESTERDAY = on_day(date(2026, 10, 4))
TODAY = on_day(date(2026, 10, 5))


def one_right() -> TradeDraft:
    """造一份和 `ONE` 的标准答案每一栏都对得上的草稿。"""
    return draft(
        ONE,
        side="buy",
        coin="ETH",
        quantity="0.5",
        price="3200",
        fee="1",
        fee_currency="U",
        time=YESTERDAY,
        platform="OKX",
    )


def one_all_wrong() -> TradeDraft:
    """造一份每一栏都和 `ONE` 的标准答案对不上的草稿。"""
    return draft(
        ONE,
        side="sell",
        coin="BTC",
        quantity="2",
        price="100",
        total="5",
        price_currency="BTC",
        fee="9",
        fee_currency="BNB",
        time=on_day(date(2026, 10, 3)),
        platform="Kraken",
        opinion="随便买的",
    )


THREE = (
    "今天先买了 1 SOL，150 一个，又买了 2 ETH，价格 3,000，"
    "最后卖了 0.1 BTC，价格 60,000，手续费都是 0"
)
THREE_GOLD = [
    {
        "side": "buy",
        "coin": ["SOL", "SOL"],
        "quantity": ["1 SOL", "1"],
        "price": ["150", "150"],
        "fee": ["0", "0"],
        "time": ["今天", "2026-10-05", "day"],
    },
    {
        "side": "buy",
        "coin": ["ETH", "ETH"],
        "quantity": ["2 ETH", "2"],
        "price": ["3,000", "3000"],
        "fee": ["0", "0"],
        "time": ["今天", "2026-10-05", "day"],
    },
    {
        "side": "sell",
        "coin": ["BTC", "BTC"],
        "quantity": ["0.1 BTC", "0.1"],
        "price": ["60,000", "60000"],
        "fee": ["0", "0"],
        "time": ["今天", "2026-10-05", "day"],
    },
]


def three_right() -> list[TradeDraft]:
    """造三份和 `THREE` 的三笔标准答案都对得上的草稿，顺序和标准答案一样。"""
    return [
        draft(THREE, side="buy", coin="SOL", quantity="1", price="150", fee="0", time=TODAY),
        draft(THREE, side="buy", coin="ETH", quantity="2", price="3000", fee="0", time=TODAY),
        draft(THREE, side="sell", coin="BTC", quantity="0.1", price="60000", fee="0", time=TODAY),
    ]


def extracted(*drafts: TradeDraft, issues: tuple[Issue, ...] = ()) -> Produced:
    """把几份草稿包成「抽取成功」的结果。"""
    return Produced(ResultKind.EXTRACTED, tuple(drafts), issues)


def every_field(count: int) -> dict[Field, int]:
    """造一张每个栏位都是同一个数的表。"""
    return dict.fromkeys(Field, count)


def test_all_right() -> None:
    """1 句话、1 笔标准答案、1 份草稿，每一栏都对。

    标准答案里空着的栏有 3 个（合计、计价币种、看法），一个也没被编出来。
    """
    score = score_sentence(sentence(ONE, ONE_GOLD), extracted(one_right()))
    total = add_up([score])

    assert (total.sentences, total.well_formed, total.gold_trades, total.pairs) == (1, 1, 1, 1)
    assert (total.whole_right, total.missed, total.extra) == (1, 0, 0)
    assert dict(total.field_right) == every_field(1)
    assert (total.made_up_fields, total.gold_empty_fields) == (0, 3)
    assert dict(total.outcomes) == {CellOutcome.RIGHT: 11}


def test_all_wrong() -> None:
    """草稿每一栏都和标准答案不同。

    标准答案空着的 3 栏（合计、计价币种、看法）全被编出来。其余 8 栏都错，也没有提醒。
    """
    score = score_sentence(sentence(ONE, ONE_GOLD), extracted(one_all_wrong()))
    total = add_up([score])

    assert (total.pairs, total.whole_right, total.missed, total.extra) == (1, 0, 0, 0)
    assert dict(total.field_right) == {}
    assert (total.made_up_fields, total.gold_empty_fields) == (3, 3)
    assert dict(total.outcomes) == {CellOutcome.MADE_UP: 3, CellOutcome.WRONG_SILENT: 8}


def test_a_missed_trade_counts_as_wrong() -> None:
    """标准答案 3 笔、草稿对了 2 份：配成 2 对，3 笔里完整对 2 笔，漏 1 笔。

    配对是（第 1 笔，第 1 份）和（第 3 笔，第 2 份）。
    """
    drafts = three_right()
    score = score_sentence(sentence(THREE, *THREE_GOLD), extracted(drafts[0], drafts[2]))
    total = add_up([score])

    assert (total.gold_trades, total.drafts, total.pairs) == (3, 2, 2)
    assert (total.whole_right, total.missed, total.extra) == (2, 1, 0)
    assert dict(total.field_right) == every_field(2)
    assert [(pair.gold_at, pair.draft_at) for pair in score.pairs] == [(0, 0), (2, 1)]


def test_an_extra_draft() -> None:
    """标准答案 1 笔、草稿 2 份：对的那份（第 2 份）配上，多出 1 份。"""
    score = score_sentence(sentence(ONE, ONE_GOLD), extracted(one_all_wrong(), one_right()))

    assert (len(score.pairs), score.whole_right, score.missed, score.extra) == (1, 1, 0, 1)
    assert score.pairs[0].draft_at == 1


def test_a_made_up_opinion() -> None:
    """除了看法一栏都对，而标准答案的看法是空的。

    标准答案空着的 3 栏里编了 1 栏；这一笔不算完整对。
    """
    made_up = draft(
        ONE,
        side="buy",
        coin="ETH",
        quantity="0.5",
        price="3200",
        fee="1",
        fee_currency="USDT",
        time=YESTERDAY,
        platform="OKX",
        opinion="感觉要涨",
    )
    total = add_up([score_sentence(sentence(ONE, ONE_GOLD), extracted(made_up))])

    assert (total.made_up_fields, total.gold_empty_fields) == (1, 3)
    assert total.whole_right == 0
    assert total.field_right[Field.OPINION] == 0
    assert total.field_right[Field.FEE_CURRENCY] == 1


def test_a_passage_with_no_trade() -> None:
    """标准答案没有买卖的句子：没有草稿算对，有 1 份草稿算多出 1 份、不对。"""
    chatter = sentence("今天没交易，只看了看盘")

    right = score_sentence(chatter, extracted())
    wrong = score_sentence(chatter, extracted(one_right()))
    total = add_up([right, wrong])

    assert (total.no_trade_sentences, total.no_trade_right) == (2, 1)
    assert (total.gold_trades, total.extra, total.pairs) == (0, 1, 0)


@pytest.mark.parametrize(
    "kind", [ResultKind.REPLY_UNREADABLE, ResultKind.MODEL_FAILED, ResultKind.PASSAGE_REFUSED]
)
def test_no_table_read(kind: ResultKind) -> None:
    """回复读不出来、模型出错、段落被拒这三种结果，都不算格式正确。

    这句的 1 笔标准答案算漏掉。
    """
    total = add_up([score_sentence(sentence(ONE, ONE_GOLD), Produced(kind))])

    assert (total.sentences, total.well_formed, total.whole_right) == (1, 0, 0)
    assert (total.missed, total.pairs) == (1, 0)


def test_no_table_read_on_a_passage_with_no_trade_is_not_right() -> None:
    """没有买卖的句子，如果回复读不出来，不算「没有买卖这一句对了」。"""
    total = add_up([score_sentence(sentence("今天没交易"), Produced(ResultKind.REPLY_UNREADABLE))])

    assert (total.no_trade_sentences, total.no_trade_right) == (1, 0)


def test_several_sentences_add_up() -> None:
    """三句：1 笔全对的、3 笔里漏 1 笔的、1 笔回复读不出来的。格式正确 2 句。

    标准答案 5 笔，配成 3 对，完整对 3 笔，漏 2 笔。配上的 3 对里标准答案空着的栏共 13 个。
    """
    drafts = three_right()
    scores = [
        score_sentence(sentence(ONE, ONE_GOLD), extracted(one_right())),
        score_sentence(sentence(THREE, *THREE_GOLD), extracted(drafts[1], drafts[2])),
        score_sentence(sentence(ONE, ONE_GOLD), Produced(ResultKind.REPLY_UNREADABLE)),
    ]
    total = add_up(scores)

    assert (total.sentences, total.well_formed, total.gold_trades, total.pairs) == (3, 2, 5, 3)
    assert (total.whole_right, total.missed, total.extra) == (3, 2, 0)
    assert (total.gold_empty_fields, total.made_up_fields) == (13, 0)
    assert dict(total.field_right) == every_field(3)


def test_the_reasons_and_half_copies_are_counted() -> None:
    """成交价一栏被留空，因为模型抄的那句把数字切断了（抄成「200」）。

    手续费一栏填了错的 0.1 却没有提醒；两句抄的话都只是标准答案那句的一部分。
    """
    cut = draft(
        ONE,
        side="buy",
        coin="ETH",
        quantity="0.5",
        fee="0.1",
        fee_currency="U",
        time=YESTERDAY,
        platform="OKX",
    )
    produced = Produced(
        ResultKind.EXTRACTED,
        (cut,),
        (Issue(kind=IssueKind.CUTS_A_NUMBER, draft=0, field=Field.PRICE, phrase="200"),),
        ({Field.PRICE: "200", Field.FEE: "1"},),
    )
    total = add_up([score_sentence(sentence(ONE, ONE_GOLD), produced)])

    assert total.outcomes[CellOutcome.LEFT_EMPTY_WITH_REASON] == 1
    assert total.outcomes[CellOutcome.WRONG_SILENT] == 1
    assert dict(total.empty_reasons) == {EmptyReason.CUTS_A_NUMBER: 1}
    assert dict(total.half_copies) == {
        CellOutcome.LEFT_EMPTY_WITH_REASON: 1,
        CellOutcome.WRONG_SILENT: 1,
    }


def summary(total: Scores) -> tuple[object, ...]:
    """把一份得分的关键个数摊成一个可以直接比较的元组。"""
    return (
        total.pairs,
        total.whole_right,
        total.missed,
        total.extra,
        total.made_up_fields,
        total.gold_empty_fields,
        tuple(sorted((f.value, n) for f, n in total.field_right.items())),
        tuple(sorted((o.value, n) for o, n in total.outcomes.items())),
    )


def test_three_trades_in_any_order_score_the_same() -> None:
    """三份草稿里第 2 份的成交价写错了，把三份草稿排成 6 种顺序，得分都一样。

    每种顺序下，每份草稿都配上自己那一笔标准答案：3 对、完整对 2 笔、不漏不多。
    """
    drafts = three_right()
    drafts[1] = draft(THREE, side="buy", coin="ETH", quantity="2", price="300", fee="0", time=TODAY)
    gold = sentence(THREE, *THREE_GOLD)
    results = set()
    for order in itertools.permutations(drafts):
        score = score_sentence(gold, extracted(*order))
        paired = {pair.gold_at: order[pair.draft_at] for pair in score.pairs}
        assert paired == dict(enumerate(drafts))
        results.add(summary(add_up([score])))

    assert len(results) == 1
    (only,) = results
    assert only[:4] == (3, 2, 0, 0)


def test_a_tie_between_two_pairings_is_settled_the_same_in_any_order() -> None:
    """标准答案买 1 SOL（成交价 150）、买 2 SOL（160）；草稿买 2 SOL（150）、买 1 SOL（160）。

    按成交价配或按数量配，对上的栏数一样多；选哪种不能随两份草稿的先后而变，两种先后得分相同。
    """
    text = "买了 1 SOL，150 一个，又买了 2 SOL，160 一个"
    gold = sentence(
        text,
        {
            "side": "buy",
            "coin": ["SOL", "SOL"],
            "quantity": ["1 SOL", "1"],
            "price": ["150", "150"],
        },
        {
            "side": "buy",
            "coin": ["SOL", "SOL"],
            "quantity": ["2 SOL", "2"],
            "price": ["160", "160"],
        },
    )
    one = draft(text, side="buy", coin="SOL", quantity="2", price="150")
    two = draft(text, side="buy", coin="SOL", quantity="1", price="160")

    forward = summary(add_up([score_sentence(gold, extracted(one, two))]))
    backward = summary(add_up([score_sentence(gold, extracted(two, one))]))

    assert forward == backward
    assert forward[:2] == (2, 0)
