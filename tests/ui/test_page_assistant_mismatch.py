"""这个文件测 Assistant 页怎么画三个数对不上的卡片。

页面用收卡片的演示账本和假模型。
成交金额照你说的写出来。
卡片下面一行说，保存前要去账本页把这几个数改对。
表格那一格也这么说，不会写成没东西可填的「fill in」。
用到的话和数字都是编的。
"""

from __future__ import annotations

from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ui.assistant_tables import IN_THE_LEDGER
from ledger_hand.ui.assistant_trade_cards import FIX_FIGURES, TO_FILL_IN, card_key, cell_key
from tests.ui.assistant_harness import texts_of
from tests.ui.test_page_assistant_empty_cells import SOL_200, SOL_200_ROW
from tests.ui.test_page_assistant_marks import said_on_page


def test_the_card_says_to_put_the_figures_right_and_shows_the_total_said() -> None:
    """说花 200 USDT 买 0.094326 个 SOL、成交价 212.03，成交金额写「Total: 200 USDT」。

    卡片最后一行是 `FIX_FIGURES`，没有「要填」那一行，页面无异常。
    """
    page = said_on_page(SOL_200, SOL_200_ROW, demo_ledger().taking_cards())

    assert texts_of(page, cell_key(1, 1, "Total"))[0] == "Total: 200 USDT"
    lines = texts_of(page, card_key(1, 1))
    assert lines[-1] == FIX_FIGURES
    assert not any(line.startswith(TO_FILL_IN) for line in lines)
    assert not page.exception


def test_the_table_says_to_fix_the_figures_not_to_fill_in_nothing() -> None:
    """同一笔买入，表里「In the ledger」那一格说数量乘成交价对不上成交金额，不含「fill in」。"""
    page = said_on_page(SOL_200, SOL_200_ROW, demo_ledger().taking_cards())

    (table,) = [one for one in page.dataframe if IN_THE_LEDGER in one.value.columns]
    (cell,) = list(table.value[IN_THE_LEDGER])
    assert cell.startswith("waiting (proposal-1); quantity × price does not match the total")
    assert "fill in" not in cell
