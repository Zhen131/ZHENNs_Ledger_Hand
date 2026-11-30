"""这个文件测 Assistant 页给一笔「用另一种钱付」的买卖画的卡片。

页面用带欧元的演示账本（「现在」是它的固定时刻）和假模型。
买 2 股 KO，股价按美元算，一共付了 128 欧元，每股 69.5 美元。
卡片上成交价和成交金额用欧元写。
手续费后面多一个汇率格子，带标记和原因。
卡片里另有一行，写你说的美元成交价。
用到的话和数字都是编的。
"""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from ledger_hand.core.marks import MarkKind
from ledger_hand.ledger.demo_euro import demo_ledger_with_euro
from ledger_hand.ui.assistant_trade_cards import SAID_PRICE, TAGS, card_key, cell_key
from ledger_hand.ui.assistant_view import exchange_key
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import row, screened, table
from tests.flows.test_paid_apart_examples import E1, E1_ROW, RECORD
from tests.ui.assistant_harness import open_assistant, say_on_page, texts_of


def said_on_page() -> AppTest:
    """这个函数在 Assistant 页发那句买 2 股 KO 的话，交回发完后的页面。"""
    model = RoutedModel(
        tools=[RECORD], screen=[screened(("spot_trade", "KO"))], extraction=[table(row(**E1_ROW))]
    )
    return say_on_page(open_assistant(model, ledger=demo_ledger_with_euro().taking_cards()), E1)


def markdown_of(page: AppTest, key: str) -> list[str]:
    """这个函数读出键为 `key` 的那块区域里每段 Markdown 的原文。"""
    return [str(one.value) for one in page.container(key=key).markdown]


def test_the_card_shows_the_euro_price_the_rate_and_the_dollar_price_said() -> None:
    """卡片上成交价写「64 EUR」，成交金额写「128 EUR」，汇率格写 1 EUR 合 1.0859375 USD。
    汇率格注明由每股 69.5 美元算出（2 × 69.5 ÷ 128），带算出来的标记。
    卡片里另有一行写你说的美元成交价。
    """
    page = said_on_page()

    assert texts_of(page, cell_key(1, 1, "Price"))[0] == "Price: 64 EUR"
    assert texts_of(page, cell_key(1, 1, "Total"))[0] == "Total: 128 EUR"
    rate = cell_key(1, 1, "Rate")
    assert texts_of(page, rate) == [
        "Rate: 1.0859375 USD for 1 EUR",
        "worked out from the 69.5 USD a share you said: 2 × 69.5 ÷ 128",
    ]
    assert markdown_of(page, rate) == [TAGS[MarkKind.COMPUTED]]
    assert f"{SAID_PRICE}69.5 USD a share" in texts_of(page, card_key(1, 1))


def test_the_reply_says_the_amount_paid_is_taken_without_any_fx_fee() -> None:
    """回答里说付的钱按原数收下，不含换汇手续费，并带「(USD for 1 EUR)」。

    原文里的词是「without any FX fee」。
    """
    page = said_on_page()

    reply = texts_of(page, exchange_key(1))[0]
    assert "without any FX fee" in reply
    assert "(USD for 1 EUR)" in reply
