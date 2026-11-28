"""Tests of a figure the program worked out, written without the zeros at its end.

Three amounts that do not agree are sent as said and each doubted with
quantity × price; the reply says the same figures. The product is the
program's, so "6500.0" is written "6500"; the figures the user said keep
the zeros they were said with ("0.10", "6000.00"). The third amount that
does not fit the ledger is the program's too. A scripted model stands in;
every sentence and figure is invented.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from ledger_hand.core.arithmetic import working_context
from ledger_hand.core.card_record import Doubt, disagree_figures
from ledger_hand.core.marks import Field, MarkKind
from ledger_hand.ledger import link_ledger
from tests.core.test_card_record import doubt, draft, made
from tests.flows.test_cards_examples import SOL_200, card, mark_on, one

SAMPLE = Path(__file__).parents[1] / "ledger" / "samples" / "propose-add-card-mismatch-3f4223e.json"
NOT_GUESSED = (
    "All three were sent as you said and all three are marked suspicious; the program does "
    "not guess which is wrong."
)


def btc(quantity: str, total: str) -> dict[str, str]:
    return {
        "side": "buy",
        "coin": "BTC",
        "quantity": quantity,
        "price": "65000",
        "total": total,
        "fee": "1 USDT",
        "time": "2026年11月20号11点",
    }


def disagree_line(reply: str) -> str:
    (line,) = [one for one in reply.splitlines() if "quantity × price is" in one]
    return line


def test_b1_the_walkthroughs_product_is_6500_in_the_reply_the_reasons_and_what_is_sent() -> None:
    said = one(
        "2026年11月20号11点在Binance买了0.1个BTC，一个65000，一共花了6000 USDT，手续费1 USDT",
        btc("0.1个BTC", "6000 USDT"),
    )

    assert disagree_line(said.reply) == (
        "Trade 1: you said 0.1 at 65000 USDT for a total of 6000 USDT, but quantity × price "
        "is 6500 USDT. " + NOT_GUESSED
    )
    sent, marked = card(said)
    reason = (
        "you said the total was 6000 USDT, but quantity × price is 6500 USDT; "
        "the program does not guess which is wrong"
    )
    for field in (Field.QUANTITY, Field.PRICE, Field.TOTAL_VALUE):
        mark = mark_on(marked.marks, field)
        assert (mark.kind, mark.reason) == (MarkKind.SUSPICIOUS, reason)
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    assert reason in json.dumps(sample, ensure_ascii=False)
    written = link_ledger._card_written(sent, [])
    assert not isinstance(written, str) or "6500.0" not in written


def test_b2_figures_said_with_zeros_keep_them_and_the_product_drops_its_own() -> None:
    said = one(
        "2026年11月20号11点在Binance买了0.10个BTC，一个65000，一共花了6000.00 USDT，手续费1 USDT",
        btc("0.10个BTC", "6000.00 USDT"),
    )

    assert disagree_line(said.reply) == (
        "Trade 1: you said 0.10 at 65000 USDT for a total of 6000.00 USDT, but quantity × "
        "price is 6500 USDT. " + NOT_GUESSED
    )
    _, marked = card(said)
    assert mark_on(marked.marks, Field.TOTAL_VALUE).reason == (
        "you said the total was 6000.00 USDT, but quantity × price is 6500 USDT; "
        "the program does not guess which is wrong"
    )


@pytest.mark.parametrize(
    ("quantity", "price", "total", "money", "figures"),
    [
        ("0.1", "65000", "6000", "USDT", ("0.1", "65000 USDT", "6000 USDT", "6500 USDT")),
        ("0.10", "65000", "6000.00", "USDT", ("0.10", "65000 USDT", "6000.00 USDT", "6500 USDT")),
        ("3", "0.50", "2", "USDT", ("3", "0.50 USDT", "2 USDT", "1.5 USDT")),
        (
            "0.094326",
            "212.03",
            "200",
            "USDT",
            ("0.094326", "212.03 USDT", "200 USDT", "19.99994178 USDT"),
        ),
        ("2", "410", "800", "美元", ("2", "410 美元", "800 美元", "820 美元")),
        ("2", "410", "800", None, ("2", "410", "800", "820")),
    ],
)
def test_b3_disagree_figures_keep_what_was_said_and_drop_the_products_ending_zeros(
    quantity: str, price: str, total: str, money: str | None, figures: tuple[str, ...]
) -> None:
    found = disagree_figures(Decimal(quantity), Decimal(price), Decimal(total), money)

    assert (found.quantity, found.price, found.total, found.product) == figures


def test_b4_a_third_amount_that_does_not_fit_is_written_without_its_ending_zeros() -> None:
    big = Decimal("12345678901234567890.10")
    card_made = made(draft(quantity=big, price=big, total=None))

    reason = doubt(card_made, Field.TOTAL_VALUE)

    assert Doubt.of(reason) is Doubt.WORKED_OUT_UNFIT
    product = working_context().multiply(big, big)
    assert format(product, "f").endswith("0100")
    assert f"came to {format(product.normalize(working_context()), 'f')}," in reason
    assert "0100," not in reason and "E+" not in reason


def test_b5_a_product_with_no_ending_zeros_is_as_before() -> None:
    said = one("今天上午8:25花了200 USDT买入了0.094326个SOL，均价212.03 USDT，手续费0", SOL_200)

    _, marked = card(said)
    reason = mark_on(marked.marks, Field.TOTAL_VALUE).reason
    assert reason == (
        "you said the total was 200 USDT, but quantity × price is 19.99994178 USDT; "
        "the program does not guess which is wrong"
    )
    assert Doubt.of(reason) is Doubt.DISAGREE


def test_b6_a_money_said_as_a_word_is_the_word_in_the_reason_and_the_code_in_the_reply() -> None:
    said = one(
        "2026年11月20号11点在IBKR买了2股MSFT，一股410美元，一共800美元，手续费1美元",
        {
            "side": "buy",
            "coin": "MSFT",
            "quantity": "2股",
            "price": "410美元",
            "total": "800美元",
            "fee": "1美元",
            "time": "2026年11月20号11点",
        },
    )

    assert "but quantity × price is 820 USD." in disagree_line(said.reply)
    _, marked = card(said)
    assert mark_on(marked.marks, Field.TOTAL_VALUE).reason == (
        "you said the total was 800 美元, but quantity × price is 820 美元; "
        "the program does not guess which is wrong"
    )


# --- big figures: written in full, never an exponent, never a failure -----------------


def big_btc(quantity: str, price: str, total: str) -> dict[str, str]:
    return {
        "side": "buy",
        "coin": "BTC",
        "quantity": f"{quantity}个BTC",
        "price": price,
        "total": total,
        "fee": "1 USDT",
        "time": "2026年11月20号11点",
    }


def test_a_product_of_29_digits_that_disagrees_is_sent_doubted_and_written_in_full() -> None:
    q = "100000000000000"
    said = one(
        f"2026年11月20号11点在Binance买了{q}个BTC，一个{q}，一共5 USDT，手续费1 USDT",
        big_btc(q, q, "5 USDT"),
    )

    _, marked = card(said)
    product = "1" + "0" * 28
    assert mark_on(marked.marks, Field.TOTAL_VALUE).reason == (
        f"you said the total was 5 USDT, but quantity × price is {product} USDT; "
        "the program does not guess which is wrong"
    )
    assert f"but quantity × price is {product} USDT." in disagree_line(said.reply)
    assert "E+" not in said.reply


def test_a_third_amount_of_41_digits_is_sent_doubted_and_written_in_full() -> None:
    q = "100000000000000000000"
    said = one(
        f"2026年11月20号11点在Binance买了{q}个BTC，一个{q} USDT，手续费1 USDT",
        big_btc(q, f"{q} USDT", ""),
    )

    sent, marked = card(said)
    assert sent.total is None
    reason = mark_on(marked.marks, Field.TOTAL_VALUE).reason
    assert reason == (
        "the total worked out from the other two came to 1" + "0" * 40 + ", which the ledger "
        "cannot hold"
    )
    assert Doubt.of(reason) is Doubt.WORKED_OUT_UNFIT


@pytest.mark.parametrize(
    ("quantity", "price", "product"),
    [
        ("10000000000000", "100000000000000", "1" + "0" * 27),
        ("100000000000000", "100000000000000", "1" + "0" * 28),
        ("1" + "0" * 39, "1" + "0" * 39, "1" + "0" * 78),
        ("12345678901234567890.5", "20", "246913578024691357810"),
        ("12345678901234567890.25", "1.2", "14814814681481481468.3"),
    ],
)
def test_big_products_are_written_in_full_with_no_ending_zeros(
    quantity: str, price: str, product: str
) -> None:
    found = disagree_figures(Decimal(quantity), Decimal(price), Decimal("5"), "USDT")

    assert found.product == f"{product} USDT"
