"""Tests of the words for a card's empty cells, the same in the reply, the card, the table and
the try-out script.

A card sent with its fee not said: every place says "the fee and the fee's
money", never the ledger's own names for the cells, and its Fee line reads
"none" once. The demo ledger takes cards; a scripted model stands in. Every
sentence and figure is invented.
"""

from __future__ import annotations

import io

from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ui.assistant_tables import IN_THE_LEDGER
from ledger_hand.ui.assistant_trade_cards import TO_FILL_IN, card_key, cell_key
from scripts import try_assistant
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import row, screened, table
from tests.ui.assistant_harness import texts_of
from tests.ui.test_page_assistant_marks import RECORD, said_on_page

W03 = "2026年11月19号16点在Binance买了1个ETH，成交价2650 USDT"
W03_ROW = row(
    side="buy",
    coin="ETH",
    quantity="1个ETH",
    price="2650 USDT",
    time="2026年11月19号16点",
    platform="Binance",
)
LEDGER_NAMES = (
    "occurredDate",
    "totalValue",
    "quoteAssetId",
    "feeAssetId",
    "occurredTime",
    "assetId",
    "costRate",
)
FEE_CELLS = "the fee and the fee's money"


def test_a_card_with_no_fee_says_its_empty_cells_in_words_in_the_reply_card_and_table() -> None:
    page = said_on_page(W03, W03_ROW, demo_ledger().taking_cards())

    reply = texts_of(page, "assistant_exchange_1")[0]
    assert f"with empty fields: {FEE_CELLS}" in reply
    lines = texts_of(page, card_key(1, 1))
    assert lines[-1] == TO_FILL_IN + FEE_CELLS
    assert texts_of(page, cell_key(1, 1, "Fee")) == ["Fee: none"]
    (table_drawn,) = [one for one in page.dataframe if IN_THE_LEDGER in one.value.columns]
    (cell,) = list(table_drawn.value[IN_THE_LEDGER])
    assert cell.startswith(f"waiting (proposal-1); fill in {FEE_CELLS}")
    rows = [str(value) for value in table_drawn.value.iloc[0]]
    for said in (reply, *lines, *rows):
        assert "none none" not in said, said
        for name in LEDGER_NAMES:
            assert name not in said, (name, said)


def test_the_try_out_script_says_the_same_words_for_the_empty_cells() -> None:
    model = RoutedModel(
        tools=[RECORD], screen=[screened(("spot_trade", "ETH"))], extraction=[table(W03_ROW)]
    )
    out = io.StringIO()

    assert try_assistant.main([W03], out=out, model=model, max_steps=6) == 0

    printed = out.getvalue().splitlines()
    (trade,) = [line for line in printed if " buy 1 ETH at " in line]
    (empty,) = [line for line in printed if line.strip().startswith("empty: ")]
    assert "fee none," in trade
    assert empty.strip() == f"empty: {FEE_CELLS}; the ledger: cannot be saved yet"
    for said in (trade, empty):
        assert "none none" not in said
        for name in LEDGER_NAMES:
            assert name not in said, (name, said)
