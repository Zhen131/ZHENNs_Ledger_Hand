"""这个文件测数量、成交价、成交金额三个数对不上时，助手怎么把卡送给账本。
三个数照用户说的原样送出，三项都带标记，三个数都不留空。
账本收下这样的卡但存不了，回错误码 `TOTAL_VALUE_MISMATCH`。
助手只按错误码，先说自己固定的一句，再引账本的原话，账本用什么语言说都一样。
另有两条：同时卖出超过持有时整张卡被退回；账本不收卡时照旧追问。
它存在是为了防助手说错话，或把成交金额清空后再送一遍。句子和数字都是编的。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.proposals import CheckOutcome, LedgerProblem, ProposalResult, TradeCheck
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.flows.record_words import FIX_FIGURES_WORDS, MISMATCH_CODE
from ledger_hand.flows.recorded import RecordEnding
from ledger_hand.ledger.demo_book import (
    DEMO_ASSETS,
    DEMO_MARKET_PRICES,
    DEMO_TRADES,
    demo_ledger,
)
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ui.assistant_tables import IN_THE_LEDGER, proposed_rows
from tests.flows.scripted_flow import row
from tests.flows.test_cards_examples import SOL_200, card, one, talk

WORDS = "今天上午8:25花了200 USDT买入了0.094326个SOL，均价212.03 USDT，手续费0"
SAID_AS = "All three were sent as you said"

# 账本对这个错误码说的话：中文一句、英文一句，以及中文后面接上第二句。
CHINESE = "成交金额与数量 × 成交均价不一致"
ENGLISH = "The execution amount does not match quantity × average execution price"
JOINED = "成交金额与数量 × 成交均价不一致；卖出数量超过该时间点的可用持仓"


class SaysInOtherWords(FakeLedger):
    """这个类是收卡的演示账本：它对卡指出的问题，原话换成 `words`，错误码换成 `code`。"""

    def __init__(self, words: str, code: str = MISMATCH_CODE) -> None:
        """这个方法造出这本账本；`code` 默认是三个数对不上的错误码。"""
        super().__init__(
            assets=DEMO_ASSETS,
            trades=DEMO_TRADES,
            prices=DEMO_MARKET_PRICES,
            takes_unfinished=True,
        )
        self.words = words
        self.code = code

    def propose_cards(self, cards: tuple[TradeCard, ...], said: str) -> ProposalResult:
        """这个方法照常检查卡，再把每个问题的错误码和原话换掉。"""
        result = super().propose_cards(cards, said)
        return ProposalResult(checks=tuple(self._reworded(check) for check in result.checks))

    def _reworded(self, check: TradeCheck) -> TradeCheck:
        if check.problem is None:
            return check
        problem = LedgerProblem(
            code=self.code,
            message=self.words,
            category=check.problem.category,
            field=check.problem.field,
        )
        return TradeCheck(
            outcome=check.outcome,
            proposal_id=check.proposal_id,
            ready=check.ready,
            missing=check.missing,
            problem=problem,
        )


def test_the_three_figures_are_sent_as_said_none_empty_all_three_marked() -> None:
    """用户说 200 USDT 买 0.094326 个 SOL、均价 212.03，三个数对不上。
    三个数应该原样送出（0.094326、212.03、200），没有留空的格子，三项都带标记。
    回话说三个都按用户说的送了，没有「留空」的话。
    """
    said = one(WORDS, SOL_200)

    sent, marked = card(said)
    assert (sent.quantity, sent.price, sent.total) == (
        Decimal("0.094326"),
        Decimal("212.03"),
        Decimal("200"),
    )
    assert sent.missing == ()
    assert {mark.field for mark in sent.marks} >= {"quantity", "price", "totalValue"}
    assert SAID_AS in said.reply and "left empty" not in said.reply


@pytest.mark.parametrize("words", [CHINESE, ENGLISH, JOINED])
def test_the_programs_own_sentence_is_the_same_whatever_the_ledger_says(words: str) -> None:
    """账本对错误码说中文、英文、或中文后面再接一句时，回话都应该一样排。
    程序自己的固定那句出现 1 次，紧挨着后面是引账本原话的那一行，也只出现 1 次。
    回话里没有「补填」的话；表里「在账本里」那一格写着去改数字，不写补填。
    """
    said = one(WORDS, SOL_200, SaysInOtherWords(words))

    sent, _ = card(said)
    recorded = said.recorded
    assert recorded is not None
    (check,) = recorded.checks
    assert (check.ready, check.missing) == (False, ())
    fixed = FIX_FIGURES_WORDS.format(number=1)
    ledgers = f"Trade 1: the ledger says: {words}"
    lines = said.reply.splitlines()
    assert lines.count(fixed) == 1 and lines.count(ledgers) == 1
    assert lines.index(fixed) + 1 == lines.index(ledgers)
    assert "fill in" not in said.reply and "with empty fields" not in said.reply
    (shown,) = proposed_rows(recorded.numbers, recorded.trades, recorded.checks)
    cell = shown[IN_THE_LEDGER]
    assert "fix the figures" in cell and "fill in" not in cell


def test_the_fixed_sentence_goes_by_the_code_never_by_the_words() -> None:
    """账本的话不变，错误码换成 `SOME_OTHER_CODE` 时，
    回话里不应该有程序固定的那一句，只引账本的原话。
    """
    said = one(WORDS, SOL_200, SaysInOtherWords(CHINESE, code="SOME_OTHER_CODE"))

    assert FIX_FIGURES_WORDS.format(number=1) not in said.reply
    assert f"Trade 1: the ledger says: {CHINESE}" in said.reply


def test_the_fixed_sentence_is_said_for_a_card_with_an_empty_cell_too() -> None:
    """用户没说手续费、卡上有空格时，账本仍因三个数对不上给出同一个错误码。
    回话里既写有空格的是手续费和手续费的币种，也有程序固定的那一句。
    """
    no_fee = SOL_200 | {"fee": ""}
    said = one("今天上午8:25花了200 USDT买入了0.094326个SOL，均价212.03 USDT", no_fee)

    recorded = said.recorded
    assert recorded is not None
    (check,) = recorded.checks
    assert check.problem is not None and check.problem.code == MISMATCH_CODE
    assert "with empty fields: the fee and the fee's money" in said.reply
    assert FIX_FIGURES_WORDS.format(number=1) in said.reply


def test_a_sell_of_more_than_held_as_well_is_turned_down_and_never_sent_again() -> None:
    """卖 1000 个 SOL、一共 300 USDT，三个数对不上，又卖出超过持有。
    结局应该是「账本拒绝」，错误码是对不上的那个；回话引账本原话，账本只收到 1 次提议。
    送出的成交金额一直是 300，没有清空后再送。
    """
    cells = SOL_200 | {"side": "sell", "quantity": "1000个SOL", "total": "300 USDT"}
    (said,), ledger = talk("今天上午8:25卖了1000个SOL，均价212.03 USDT，一共300 USDT，手续费0",
                           rows=[row(**cells)])  # fmt: skip

    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.LEDGER_REFUSED
    (check,) = recorded.checks
    assert check.outcome is CheckOutcome.FAILED and check.code == MISMATCH_CODE
    assert check.message is not None and check.message in said.reply
    assert ledger.calls.count("propose_add") == 1
    (sent,) = recorded.trades
    assert sent.total == Decimal("300")


def test_a_ledger_that_takes_no_card_is_asked_as_before() -> None:
    """账本不收卡时，助手应该像以前一样追问用户。
    回话和下面记下的那段旧回话逐字一样。
    """
    said = one(WORDS, SOL_200, demo_ledger())

    assert said.recorded is not None
    assert said.recorded.ending is RecordEnding.ASKING
    assert said.reply == START_REPLY_OLD_LEDGER


# 账本不收卡时，对上面那句 `WORDS` 的回话，逐字写在这里。
START_REPLY_OLD_LEDGER = (
    "[Trade 1 of 1: quantity or price or total] Quantity times price does not match the total; "
    "which of the three is wrong, and what is its right value?\n"
    "Now: quantity 0.094326, price 212.03, total 200.\n"
    "Answer with the one that is wrong and its right value (such as 'price <value>'), or say "
    "the passage did not say it (such as 'price not said').\n"
    "Say 'skip' to leave this trade out, or 'cancel' to drop the whole passage."
)
