"""这个文件测 Assistant 页怎么画一张有空格子的卡片。

页面用收卡片的演示账本（现在真账本也是这样收的）和假模型。
空着的格子显示「none」，卡片说要去账本页填哪些格子。
三个对不上的数显示三个可疑格子，成交金额按你说的写。
卡片上没有能改这笔买卖的输入框和按钮。用到的话和数字都是编的。
"""

from __future__ import annotations

from ledger_hand.core.marks import MarkKind
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ui.assistant_tables import IN_THE_LEDGER
from ledger_hand.ui.assistant_trade_cards import (
    TAGS,
    TO_FILL_IN,
    card_key,
    cell_key,
)
from tests.flows.scripted_flow import row
from tests.ui.assistant_harness import texts_of
from tests.ui.test_page_assistant_marks import markdown_of, said_on_page

SUSPICIOUS_TAG = TAGS[MarkKind.SUSPICIOUS]
NO_FEE = "今天上午10点买了0.1个ETH，价格2600 USDT"
NO_FEE_ROW = row(
    side="buy", coin="ETH", quantity="0.1个ETH", price="2600 USDT", time="今天上午10点"
)
SOL_200 = "今天上午8:25花了200 USDT买入了0.094326个SOL，均价212.03 USDT，手续费0"
SOL_200_ROW = row(
    side="buy",
    coin="SOL",
    quantity="0.094326个SOL",
    price="212.03 USDT",
    total="200 USDT",
    fee="0",
    time="今天上午8:25",
)


def test_a_fee_not_said_shows_none_and_what_to_fill_in() -> None:
    """买 0.1 个 ETH、成交价 2600 USDT、没说手续费，卡片上 Fee 一行是「Fee: none」。

    卡片最后一行说要填手续费和手续费的币种，回复里也说；卡片上没有输入框、按钮，页面无异常。
    """
    page = said_on_page(NO_FEE, NO_FEE_ROW, demo_ledger().taking_cards())

    assert texts_of(page, cell_key(1, 1, "Fee")) == ["Fee: none"]
    lines = texts_of(page, card_key(1, 1))
    assert lines[-1] == TO_FILL_IN + "the fee and the fee's money"
    reply = texts_of(page, "assistant_exchange_1")[0]
    assert "with empty fields: the fee and the fee's money" in reply
    card = page.container(key=card_key(1, 1))
    for kind in ("text_input", "number_input", "selectbox", "text_area", "button", "checkbox"):
        assert len(getattr(card, kind)) == 0, kind
    assert not page.exception


def test_the_table_of_what_was_sent_says_the_card_waits_to_be_filled_in() -> None:
    """同一笔买入，发出的表里「In the ledger」那一格以「waiting (proposal-1); fill in」开头。

    后面接着空着的格子「the fee and the fee's money」。
    """
    page = said_on_page(NO_FEE, NO_FEE_ROW, demo_ledger().taking_cards())

    (table,) = [one for one in page.dataframe if IN_THE_LEDGER in one.value.columns]
    (cell,) = list(table.value[IN_THE_LEDGER])
    assert cell.startswith("waiting (proposal-1); fill in the fee and the fee's money")


def test_three_figures_that_disagree_show_three_suspicious_cells_and_the_total_said() -> None:
    """说花 200 USDT 买 0.094326 个 SOL、成交价 212.03，三个数对不上。

    数量、成交价、成交金额三个格子都带可疑标记；成交金额写你说的 200 USDT，并说程序不判断哪个错。
    """
    page = said_on_page(SOL_200, SOL_200_ROW, demo_ledger().taking_cards())

    for label in ("Quantity", "Price", "Total"):
        assert markdown_of(page, cell_key(1, 1, label)) == [SUSPICIOUS_TAG], label
    total = texts_of(page, cell_key(1, 1, "Total"))
    assert total[0] == "Total: 200 USDT"
    assert "200 USDT" in total[1] and "does not guess which is wrong" in total[1]
