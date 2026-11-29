"""这个文件测「牌」（有格子空着的买卖）：牌自己、发给假账本、发给真账本的插头。
牌自己：空着的格按账本的顺序列出，不合规矩的牌造不出来。
假账本照真账本 `propose_trade_add` 从 2026-11-25 起的做法收牌。
整张的照旧检查；有空格的留着、不能存，并说出空着哪几格。
牌上的标记按账本的规则检查，按账本的分法拒绝整个调用或只拒一张。
真插头：看发出去的参数、读回账本的答复，并从工具清单看账本收不收牌。
真插头的答复照账本 `assistant-link/README.md` 写，因为没抓到过。
没有测试去连账本页面。数字都是编的。
"""

from __future__ import annotations

import dataclasses
from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.marks import SentMark
from ledger_hand.core.proposals import CheckOutcome, ProposalStatus
from ledger_hand.core.trade import Side
from ledger_hand.core.trade_card import EMPTY_ALLOWED, TradeCard
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.link_client import AnswerKind, ToolAnswer
from ledger_hand.ledger.link_ledger import LinkLedger
from ledger_hand.ports import LedgerError
from tests.ledger.test_link_ledger import ASSETS, MODEL, SAID, TODAY, SampleLink, plug

_BUDAPEST = ZoneInfo("Europe/Budapest")
TEN = datetime(2026, 11, 24, 10, 0, tzinfo=_BUDAPEST)


def eth(**changes: object) -> TradeCard:
    """这个函数造一张买 0.1 个 ETH 的牌：成交价 2600 USDT，成交金额 260，手续费 0，
    时间是 2026-11-24 10:00。`changes` 里给的格会换掉原来的值。
    """
    values: dict[str, object] = {
        "occurred": TEN,
        "side": Side.BUY,
        "asset": "ETH",
        "quantity": Decimal("0.1"),
        "price": Decimal("2600"),
        "total": Decimal("260"),
        "quote": "USDT",
        "fee": Decimal("0"),
        "fee_asset": "USDT",
        "platform": "",
        "note": "",
        "raw_text": "invented",
        "zone": "Europe/Budapest",
        "date_only": False,
    }
    values.update(changes)
    return TradeCard(**values)  # type: ignore[arg-type]


def mark(field: str, kind: str, reason: str | None = None) -> SentMark:
    """这个函数造一个标记：标在哪一格、是哪一种、理由是什么。"""
    return SentMark(field, kind, reason)


def taking() -> FakeLedger:
    """这个函数造一本收牌的演示账本。"""
    return demo_ledger().taking_cards()


# --- 牌自己 ---


def test_a_card_names_its_empty_cells_in_the_ledgers_order_and_is_never_0() -> None:
    """一张日期、数量、手续费、手续费币种都空着的牌，缺的格按账本的顺序排：
    `occurredDate`、`quantity`、`fee`、`feeAssetId`；它还没有 `facts`。
    三种不合规矩的牌都报 `ValueError`：币种是空文本，成交价是 0，没有日期却带着时区。
    """
    card = eth(quantity=None, fee=None, fee_asset=None, occurred=None, zone=None)

    assert card.missing == ("occurredDate", "quantity", "fee", "feeAssetId")
    assert set(card.missing) <= set(EMPTY_ALLOWED)
    assert card.facts is None
    with pytest.raises(ValueError, match="empty text"):
        eth(quote="")
    with pytest.raises(ValueError, match="above 0"):
        eth(price=Decimal(0))
    with pytest.raises(ValueError, match="no time"):
        eth(occurred=None)


# --- 假账本 ---


def test_a_whole_card_is_taken_ready_and_its_marks_kept_as_they_came() -> None:
    """一张整张的牌，带一个「成交金额是算出来的」标记：收下，备齐，不缺格。
    标记原样留着；`calls` 里记了一次 `propose_add`。
    """
    ledger = taking()
    marks = (mark("totalValue", "computed", "worked out"),)

    (check,) = ledger.propose_cards((eth(marks=marks),), SAID).checks

    assert check.outcome is CheckOutcome.PASSED and check.ready is True and check.missing == ()
    assert check.proposal_id is not None
    assert ledger.marks_of(check.proposal_id) == marks
    assert ledger.calls == ["propose_add"]


def test_a_card_with_an_empty_cell_waits_unready_and_cannot_be_saved() -> None:
    """手续费和手续费币种空着的牌：收下但没备齐，缺 `fee`、`feeAssetId`，没有问题。
    存它会被拒，错误里点出这两格；它的状态仍是等着，持仓没变。
    """
    ledger = taking()
    before = ledger.positions()

    (check,) = ledger.propose_cards((eth(fee=None, fee_asset=None),), SAID).checks

    assert check.ready is False and check.missing == ("fee", "feeAssetId")
    assert check.problem is None
    assert check.proposal_id is not None
    with pytest.raises(LedgerError, match="fee, feeAssetId"):
        ledger.save(check.proposal_id)
    assert ledger.proposal_status(check.proposal_id).status is ProposalStatus.PENDING
    assert ledger.positions() == before


def test_a_card_with_an_empty_cell_says_a_total_that_does_not_agree() -> None:
    """手续费空着，成交金额写 200（0.1 个乘 2600 应是 260）：
    收下的同时，问题的错误码是 `TOTAL_VALUE_MISMATCH`。
    """
    ledger = taking()

    (check,) = ledger.propose_cards(
        (eth(total=Decimal("200"), fee=None, fee_asset=None),), SAID
    ).checks

    assert check.problem is not None and check.problem.code == "TOTAL_VALUE_MISMATCH"


def test_selling_more_than_held_is_found_only_when_day_figures_and_money_are_given() -> None:
    """两张牌都卖 500 个 ETH、手续费空着。第一张日期、数量、成交价、成交金额、币都给了：
    查出持仓不够，问题是 `INSUFFICIENT_HOLDINGS`。
    第二张成交价和成交金额也空着：查不出持仓，没有问题，没备齐。
    """
    ledger = taking()
    sell = eth(side=Side.SELL, quantity=Decimal("500"), total=Decimal("1300000"))

    found, not_found = ledger.propose_cards(
        (
            dataclasses.replace(sell, fee=None, fee_asset=None),
            dataclasses.replace(sell, price=None, total=None, fee=None, fee_asset=None),
        ),
        SAID,
    ).checks

    assert found.problem is not None and found.problem.code == "INSUFFICIENT_HOLDINGS"
    assert not_found.problem is None and not_found.ready is False


def test_a_ledger_from_before_takes_no_card() -> None:
    """不收牌的演示账本：`takes_unfinished()` 是假，发牌报错，信息里提到 `allowUnfinished`。
    对它调 `taking_cards()` 造出来的账本，`takes_unfinished()` 是真。
    """
    ledger = demo_ledger()

    assert not ledger.takes_unfinished()
    with pytest.raises(LedgerError, match="allowUnfinished"):
        ledger.propose_cards((eth(),), SAID)
    assert ledger.takes_unfinished() is False and taking().takes_unfinished() is True


# 账本把标记的毛病分成两种（72C1）。
# 下面这几种，整个调用都被拒。
WHOLE_CALL = {
    "an unknown cell": mark("colour", "suspicious", "why"),
    "an unknown kind": mark("price", "guessed", "why"),
    "a reason over 256": mark("price", "suspicious", "x" * 257),
    "a reason of 129 emoji": mark("price", "suspicious", "😀" * 129),
}


@pytest.mark.parametrize("bad", WHOLE_CALL.values(), ids=WHOLE_CALL.keys())
def test_a_mark_the_ledger_cannot_read_refuses_the_whole_call(bad: SentMark) -> None:
    """四种标记各让整个调用被拒，报 `INVALID_ARGUMENTS`：
    不认识的格；不认识的种类；理由 257 个字符；理由是 129 个表情符号（按 UTF-16 算 258）。
    同一次发来的前一张好牌也不成提议，再查 `proposal-1` 报「没有这条提议」。
    """
    ledger = taking()

    with pytest.raises(LedgerError) as raised:
        ledger.propose_cards((eth(), eth(marks=(bad,))), SAID)
    assert raised.value.code == "INVALID_ARGUMENTS"
    with pytest.raises(LedgerError, match="no proposal"):
        ledger.proposal_status("proposal-1")


# 下面这几种，只拒绝带它的那一张牌。
ONE_CARD = {
    "suspicious with no reason": (mark("price", "suspicious"),),
    "suspicious with a blank reason": (mark("price", "suspicious", "  "),),
    "two marks on one cell": (mark("price", "computed"), mark("price", "inferred")),
    "worked out on an empty cell": (mark("fee", "computed", "why"),),
    "assumed on an empty cell": (mark("feeAssetId", "inferred", "why"),),
}


@pytest.mark.parametrize("bad", ONE_CARD.values(), ids=ONE_CARD.keys())
def test_a_mark_against_the_rules_turns_down_that_card_alone(bad: tuple[SentMark, ...]) -> None:
    """五种标记各只拒绝带它的那一张牌，另一张整张的牌照常收下。
    被拒的报 `INVALID_ARGUMENTS`：可疑标记没有理由，或理由是空格；同一格有两个标记；
    空着的手续费上标「算出来的」；空着的手续费币种上标「推断的」。
    """
    ledger = taking()

    good, wrong = ledger.propose_cards(
        (eth(), eth(fee=None, fee_asset=None, marks=bad)), SAID
    ).checks

    assert good.outcome is CheckOutcome.PASSED
    assert wrong.outcome is CheckOutcome.FAILED and wrong.code == "INVALID_ARGUMENTS"


def test_an_empty_cell_marked_suspicious_is_taken() -> None:
    """成交价和成交金额空着，成交价上标了「可疑」并写了理由：收下，缺 `price`、`totalValue`。"""
    ledger = taking()
    marks = (mark("price", "suspicious", "you said the price was 0, which is not above zero"),)

    (check,) = ledger.propose_cards((eth(price=None, total=None, marks=marks),), SAID).checks

    assert check.outcome is CheckOutcome.PASSED and check.missing == ("price", "totalValue")


# --- 真账本的插头 ---


def taken(
    missing: list[str], problem: dict[str, Any] | None = None, *, ready: bool = False
) -> ToolAnswer:
    """这个函数造账本对一张牌的 `propose_trade_add` 答复，写法照账本的说明文档。
    `missing` 是缺的格，`problem` 是账本说的问题，`ready` 是备齐没有。
    """
    return ToolAnswer(
        kind=AnswerKind.RESULT,
        content={
            "results": [
                {
                    "ok": True,
                    "proposalId": "p-1",
                    "readyToSave": ready,
                    "missingFields": missing,
                    "ledgerProblem": problem,
                }
            ]
        },
    )


def sent_trade(link: SampleLink) -> tuple[dict[str, Any], dict[str, Any]]:
    """这个函数返回最近发给账本的 `propose_trade_add` 的整个参数，和里面唯一的那笔买卖。"""
    name, arguments = link.asked[-1]
    assert name == "propose_trade_add"
    (trade,) = arguments["trades"]
    return arguments, trade


def test_a_card_missing_its_fee_is_sent_with_nulls_and_the_switch() -> None:
    """缺手续费和手续费币种的牌发给真账本的插头：参数里 `allowUnfinished` 是真。
    手续费和手续费币种发空值，数量写成 "0.1"，标价币是 `asset-usdt`。
    回来的结果没备齐，缺 `fee`、`feeAssetId`。
    """
    ledger, link = plug(ASSETS, ("propose_trade_add", taken(["fee", "feeAssetId"])))

    (check,) = ledger.propose_cards((eth(fee=None, fee_asset=None),), SAID).checks

    arguments, trade = sent_trade(link)
    assert arguments["allowUnfinished"] is True
    assert trade["fee"] is None and trade["feeAssetId"] is None
    assert trade["quantity"] == "0.1" and trade["quoteAssetId"] == "asset-usdt"
    assert check.ready is False and check.missing == ("fee", "feeAssetId")


def test_a_card_missing_its_price_carries_its_suspicious_mark() -> None:
    """缺成交价和成交金额、成交价上标了「可疑」的牌：发出去的成交价和成交金额是空值。
    `fieldMarks` 里带着那个标记：格 `price`、种类 `suspicious`、理由原样。
    """
    marks = (mark("price", "suspicious", "you said the price was 0, which is not above zero"),)
    ledger, link = plug(ASSETS, ("propose_trade_add", taken(["price", "totalValue"])))

    ledger.propose_cards((eth(price=None, total=None, marks=marks),), SAID)

    _, trade = sent_trade(link)
    assert trade["price"] is None and trade["totalValue"] is None
    assert trade["fieldMarks"] == [
        {"field": "price", "kind": "suspicious", "reason": marks[0].reason}
    ]


def test_a_whole_card_with_marks_is_ready() -> None:
    """整张牌带一个「成交金额是算出来的」标记：发出去的时间是 "10:00"，标记种类是 `computed`。
    账本答已备齐，回来的结果备齐，不缺格。
    """
    marks = (mark("totalValue", "computed", "worked out as quantity × price"),)
    ledger, link = plug(ASSETS, ("propose_trade_add", taken([], ready=True)))

    (check,) = ledger.propose_cards((eth(marks=marks),), SAID).checks

    _, trade = sent_trade(link)
    assert trade["occurredTime"] == "10:00" and trade["fieldMarks"][0]["kind"] == "computed"
    assert check.ready is True and check.missing == ()


def test_a_card_the_ledger_finds_oversold_carries_the_ledgers_words() -> None:
    """账本答复说卖出超过持仓（`INSUFFICIENT_HOLDINGS`，出在 `quantity`，信息是一句中文）：
    牌的问题里，这三样原样带回来。
    """
    problem = {
        "code": "INSUFFICIENT_HOLDINGS",
        "category": "check-failed",
        "message": "卖出数量超过当时持仓。",
        "field": "quantity",
    }
    ledger, _ = plug(ASSETS, ("propose_trade_add", taken(["fee", "feeAssetId"], problem)))

    (check,) = ledger.propose_cards(
        (eth(side=Side.SELL, quantity=Decimal("500"), total=Decimal("1300000"), fee=None,
             fee_asset=None),),
        SAID,
    ).checks  # fmt: skip

    assert check.problem is not None
    assert (check.problem.code, check.problem.message, check.problem.field) == (
        "INSUFFICIENT_HOLDINGS",
        "卖出数量超过当时持仓。",
        "quantity",
    )


def test_a_card_with_no_day_sends_no_time_and_no_zone() -> None:
    """日期和时区都空着的牌：发出去的买卖里没有
    `occurredDate`、`occurredTime`、`occurredTimeZone` 这三项。
    """
    ledger, link = plug(ASSETS, ("propose_trade_add", taken(["occurredDate"])))

    ledger.propose_cards((eth(occurred=None, zone=None),), SAID)

    _, trade = sent_trade(link)
    assert not {"occurredDate", "occurredTime", "occurredTimeZone"} & set(trade)


def test_a_fee_of_0_with_no_money_has_no_fee_money_either() -> None:
    """手续费是 0，标价币和手续费币种都空着。
    发出去的手续费是 "0"，手续费币种和标价币都是空值。
    """
    ledger, link = plug(ASSETS, ("propose_trade_add", taken(["quoteAssetId", "feeAssetId"])))

    ledger.propose_cards((eth(quote=None, fee_asset=None),), SAID)

    _, trade = sent_trade(link)
    assert trade["fee"] == "0" and trade["feeAssetId"] is None and trade["quoteAssetId"] is None


class ListingLink(SampleLink):
    """这个类是假的连接：除了答调用，还会列出账本的工具。
    `propose_trade_add` 收哪些开关，由造它时给的 `fields` 定。
    """

    def __init__(self, fields: list[str]) -> None:
        super().__init__()
        self.fields = fields

    def tools(self) -> list[dict[str, Any]]:
        """这个方法列出工具清单：只有 `propose_trade_add`，参数里有 `fields` 给的那些开关。"""
        properties = {name: {"type": "boolean"} for name in self.fields}
        schema = {"type": "object", "properties": properties}
        return [{"name": "propose_trade_add", "inputSchema": schema}]


def test_the_plug_reads_once_whether_the_ledger_takes_cards() -> None:
    """账本的 `propose_trade_add` 参数里有 `allowUnfinished`，插头就说收牌。
    只有 `trades` 的说不收；连接里读不到工具清单的，也说不收。
    """
    now = LinkLedger(
        ListingLink(["trades", "allowUnfinished"]), model_name=MODEL, today=lambda: TODAY
    )
    before = LinkLedger(ListingLink(["trades"]), model_name=MODEL, today=lambda: TODAY)
    unlisted, _ = plug()

    assert now.takes_unfinished() is True
    assert before.takes_unfinished() is False
    assert unlisted.takes_unfinished() is False
