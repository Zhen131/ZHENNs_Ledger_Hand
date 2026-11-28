"""Tests of the words for money a change's new value is said with, read as recording reads them.

A change reads a word for money by the one table recording reads
(``ledger_table``): "美元" is the US dollar, "U" is USDT, "欧元" the euro.
A vague word ("美金", "刀", "bucks") is taken as the money the part is in
now when that is USDT or the US dollar, and the reply says so in a line of
its own; any other money said changes nothing, and the reply says what the
word was read as and what the part is in. No model is asked: the change is
handed in as the model's call would be. The demo ledger's MSFT trade of 12
August (t-16) is priced in USD with a fee of 1 USD; its ETH trade of 6
October (t-06) has its fee in USDT. Every trade is invented.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

import pytest

from ledger_hand.assistant.edit_calls import EditCall
from ledger_hand.assistant.tools import ToolName
from ledger_hand.flows import editing
from ledger_hand.flows.editing import Edited, EditEnding
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ledger.demo_euro import demo_ledger_with_euro_rates
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE

D = Decimal
MSFT = ("8月12号", "MSFT", "把8月12号那笔MSFT的{what}改成{value}")
ETH = ("10月6号", "ETH", "把10月6号那笔ETH买入的{what}改成{value}")
WHAT = {
    "fee": "手续费",
    "price": "价格",
    "total": "总额",
    "quantity": "数量",
    "quote_currency": "计价货币",
    "fee_currency": "手续费币种",
}
ONE_AT_A_TIME = "one at a time"
VAGUE = "may mean USDT or the US dollar"


def change(
    field: str, value: str, trade: tuple[str, str, str] = MSFT, ledger: FakeLedger | None = None
) -> Edited:
    period, asset, sentence = trade
    call = EditCall(
        tool=ToolName.PROPOSE_TRADE_UPDATE,
        period=period,
        asset=asset,
        field=field,
        new_value=value,
    )
    said = sentence.format(what=WHAT[field], value=value)
    return editing.start(
        call, ledger or demo_ledger(), [said], now=INVENTED_NOW, zone=INVENTED_ZONE
    )


@pytest.mark.parametrize("value", ["2美元", "2 USD", "2 dollars", "2 dollar", "2USD", "2"])
def test_a_fee_in_us_dollars_said_any_way_the_table_knows_is_sent(value: str) -> None:
    edited = change("fee", value)

    assert edited.ending is EditEnding.SENT
    assert edited.after is not None
    assert (edited.after.fee, edited.after.fee_asset) == (D("2"), "USD")
    assert VAGUE not in edited.reply


@pytest.mark.parametrize(
    ("value", "word"),
    [
        ("2美金", "美金"),
        ("2刀", "刀"),
        ("2美刀", "美刀"),
        ("2$", "$"),
        ("2 bucks", "bucks"),
        ("2 buck", "buck"),
    ],
)
def test_a_vague_word_for_a_fee_in_us_dollars_is_taken_as_us_dollars_and_said(
    value: str, word: str
) -> None:
    edited = change("fee", value)

    assert edited.ending is EditEnding.SENT
    assert edited.after is not None
    assert (edited.after.fee, edited.after.fee_asset) == (D("2"), "USD")
    assert edited.reply.endswith(
        f'"{word}" may mean USDT or the US dollar; it was taken as USD, what the fee is in now.'
    )


@pytest.mark.parametrize(
    ("value", "word", "code"),
    [
        ("2 USDT", "USDT", "USDT"),
        ("2U", "U", "USDT"),
        ("2 Tether", "Tether", "USDT"),
        ("2泰达币", "泰达币", "USDT"),
        ("2欧元", "欧元", "EUR"),
        ("2 EUR", "EUR", "EUR"),
        ("2 euros", "euros", "EUR"),
        ("2€", "€", "EUR"),
        ("2欧", "欧", "EUR"),
        ("2人民币", "人民币", "CNY"),
        ("2 RMB", "RMB", "CNY"),
        ("2福林", "福林", "HUF"),
        ("2 HUF", "HUF", "HUF"),
    ],
)
@pytest.mark.parametrize("ledger", [demo_ledger, demo_ledger_with_euro_rates])
def test_another_money_for_a_fee_in_us_dollars_changes_nothing_and_says_which_each_is(
    value: str, word: str, code: str, ledger: Callable[[], FakeLedger]
) -> None:
    # The demo ledger has no euro and the page's demo ledger has one: "欧元" is EUR in both.
    edited = change("fee", value, ledger=ledger())

    assert edited.ending is EditEnding.TOLD
    assert edited.after is None
    assert edited.reply == (
        f"'{word}' is {code}, but the fee is in USD now. That would change two things, the "
        "number and what it is in, and I change one at a time, so nothing was changed. To "
        "change the asset the fee is taken in, say that alone."
    )
    assert "not a number" not in edited.reply and "list of units" not in edited.reply


@pytest.mark.parametrize("value", ["0.5U", "0.5 USDT", "0.5泰达币"])
def test_a_fee_in_usdt_said_any_way_the_table_knows_is_sent(value: str) -> None:
    edited = change("fee", value, ETH)

    assert edited.ending is EditEnding.SENT
    assert edited.after is not None
    assert (edited.after.fee, edited.after.fee_asset) == (D("0.5"), "USDT")


@pytest.mark.parametrize(("value", "word"), [("0.5美元", "美元"), ("0.5 USD", "USD")])
def test_us_dollars_for_a_fee_in_usdt_change_nothing(value: str, word: str) -> None:
    edited = change("fee", value, ETH)

    assert edited.ending is EditEnding.TOLD
    assert edited.reply.startswith(f"'{word}' is USD, but the fee is in USDT now.")
    assert ONE_AT_A_TIME in edited.reply


def test_a_vague_word_for_a_fee_in_usdt_is_taken_as_usdt_and_said() -> None:
    edited = change("fee", "0.5刀", ETH)

    assert edited.ending is EditEnding.SENT
    assert edited.after is not None
    assert (edited.after.fee, edited.after.fee_asset) == (D("0.5"), "USDT")
    assert edited.reply.endswith(
        '"刀" may mean USDT or the US dollar; it was taken as USDT, what the fee is in now.'
    )


def test_a_price_in_us_dollars_goes_on_to_ask_which_amount_follows() -> None:
    edited = change("price", "410美元")

    assert edited.ending is EditEnding.CHOOSING
    assert VAGUE not in edited.reply


def test_usdt_for_a_price_in_us_dollars_says_to_change_the_money_it_is_priced_in() -> None:
    edited = change("price", "410 USDT")

    assert edited.ending is EditEnding.TOLD
    assert edited.reply == (
        "'USDT' is USDT, but the price is in USD now. That would change two things, the number "
        "and what it is in, and I change one at a time, so nothing was changed. To change the "
        "money it is priced in, say that alone."
    )
    assert "fee" not in edited.reply


def test_a_vague_word_with_a_price_is_said_when_asked_and_again_when_sent() -> None:
    ledger = demo_ledger()
    line = '"刀" may mean USDT or the US dollar; it was taken as USD, what the price is in now.'

    asked = change("price", "410刀", ledger=ledger)
    assert asked.ending is EditEnding.CHOOSING
    assert asked.reply.endswith(line)
    assert asked.waiting is not None

    sent = editing.answer(asked.waiting, "总额", ledger, now=INVENTED_NOW, zone=INVENTED_ZONE)
    assert sent.ending is EditEnding.SENT
    assert sent.after is not None
    assert (sent.after.price, sent.after.total, sent.after.quote) == (
        D("410"),
        D("20500"),
        "USD",
    )
    assert sent.reply.endswith(line)


@pytest.mark.parametrize("value", ["60股", "60 MSFT", "60个"])
def test_a_quantity_with_its_own_units_ends_as_before(value: str) -> None:
    # Before this change "60股" was told and the other two asked which amount follows.
    expected = EditEnding.TOLD if value == "60股" else EditEnding.CHOOSING
    assert change("quantity", value).ending is expected


@pytest.mark.parametrize("field", ["quote_currency", "fee_currency"])
@pytest.mark.parametrize(("value", "code"), [("U", "USDT"), ("USDT", "USDT"), ("Tether", "USDT")])
def test_a_word_for_usdt_changes_what_the_money_or_the_fee_is_in(
    field: str, value: str, code: str
) -> None:
    edited = change(field, value)

    assert edited.ending is EditEnding.SENT
    assert edited.after is not None
    assert (edited.after.quote if field == "quote_currency" else edited.after.fee_asset) == code


@pytest.mark.parametrize("field", ["quote_currency", "fee_currency"])
@pytest.mark.parametrize("value", ["美元", "USD", "dollars"])
def test_a_word_for_the_us_dollar_is_the_money_the_msft_trade_has_already(
    field: str, value: str
) -> None:
    edited = change(field, value)

    assert edited.ending is EditEnding.TOLD
    assert "already has that value" in edited.reply


@pytest.mark.parametrize("field", ["quote_currency", "fee_currency"])
@pytest.mark.parametrize("value", ["美金", "刀"])
def test_a_vague_word_for_what_a_money_is_in_changes_nothing_and_asks_for_usdt_or_usd(
    field: str, value: str
) -> None:
    edited = change(field, value)

    assert edited.ending is EditEnding.TOLD
    assert edited.reply == (
        f"'{value}' may mean USDT or the US dollar, so nothing was changed. Please say USDT or USD."
    )


def test_a_coin_that_cannot_price_is_still_not_the_money_it_is_priced_in() -> None:
    edited = change("quote_currency", "BTC")

    assert edited.ending is EditEnding.TOLD
    assert edited.reply == "BTC cannot be the money a trade is priced in, so nothing was changed."


def test_a_money_the_ledger_lacks_is_named_and_nothing_changed() -> None:
    edited = change("quote_currency", "欧元")

    assert edited.ending is EditEnding.TOLD
    assert edited.reply == "'欧元' is EUR, and the ledger has no EUR, so nothing was changed."
