"""这个文件测问现金时，页面上「这个回答是怎么得来的」那几行怎么说。
第一行只说这是程序自己答的现金问题。「账本里的现金余额」那一行说问账本的结果。
结果有几种：读到并摆出来；读到但问入金出金所以不摆；读到但一分钱都没有；
账本没有这个工具；问不了账本。摆持仓表、合计表，或扣下模型自己的话时，只说账本有这个工具。
试跑脚本说的话和页面一致，回复本身不变。用的是假模型，数字都是编的。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing
from ledger_hand.flows.cash_answers import BALANCES_WORDS, NO_CASH_ROWS, NO_DETAIL_WORDS
from ledger_hand.flows.cash_question import CASH_WORDS
from ledger_hand.flows.conversation import Route, Said
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_ASSETS
from ledger_hand.ports import LedgerError, LedgerErrorKind
from ledger_hand.ui.assistant_how import how_lines
from scripts import try_assistant
from tests.flows.test_cash_balances_examples import calls, k1, said_once, words

WAY = "Way: answered by the program itself: a question about cash"
TOOL = "Cash balances in the ledger: the ledger has a tool for them"
COINS_ONLY = tuple(asset for asset in INVENTED_ASSETS if asset.kind is not AssetKind.CASH)


def no_cash() -> FakeLedger:
    """这个函数造一本有查现金余额的工具、却一种现金也没有的账。"""
    return FakeLedger(assets=COINS_ONLY, trades=(), cash={})


def cash_line(said: Said) -> str:
    (line,) = [one for one in how_lines(said, 6) if one.startswith("Cash balances in")]
    return line


def test_6a_balances_read_and_laid_out() -> None:
    """账本有现金余额，用户问「我还有多少USDT」。第一行说是程序自己答的现金问题。
    余额那一行说读到了、算到 2026-11-24。回复第一行是带这个日期的余额开场话。
    """
    said = said_once("我还有多少USDT", k1())

    assert how_lines(said, 6)[0] == WAY
    assert cash_line(said) == (
        "Cash balances in the ledger: read from the ledger, counted up to 2026-11-24"
    )
    assert said.reply.splitlines()[0] == BALANCES_WORDS.format(day="2026-11-24")


@pytest.mark.parametrize("text", ["我一共入了多少金", "我一共出了多少金"])
def test_6b_a_deposit_or_withdrawal_asked_is_read_and_not_laid_out(text: str) -> None:
    """用户问入了多少金，或出了多少金（两句各跑一次）。余额那一行说读到了但没摆，
    原因是账本只给每种钱的余额，不给一笔笔入金出金。回复就是固定的「查不了明细」那句话。
    """
    said = said_once(text, k1())

    assert how_lines(said, 6)[0] == WAY
    assert cash_line(said) == (
        "Cash balances in the ledger: read from the ledger but not shown: the ledger gives "
        "each money's balance, not each deposit or withdrawal"
    )
    assert said.reply == NO_DETAIL_WORDS


@pytest.mark.parametrize("text", ["现金余额是多少", "我还有多少USDT"])
def test_6c_no_cash_money_at_all_is_said_to_be_none(text: str) -> None:
    """账本有查余额的工具，但一种现金也没有；用户问「现金余额是多少」或「我还有多少USDT」。
    余额那一行说读到了、算到 2026-11-24，并说账本里没有现金。回复第一行是「一种现金也没有」。
    """
    said = said_once(text, no_cash())

    assert how_lines(said, 6)[0] == WAY
    assert cash_line(said) == (
        "Cash balances in the ledger: read from the ledger, counted up to 2026-11-24: "
        "the ledger holds no cash"
    )
    assert said.reply.splitlines()[0] == NO_CASH_ROWS


def test_6d_a_ledger_with_no_tool() -> None:
    """账本没有查现金的工具，用户问「我还有多少USDT」。
    余额那一行说账本没有这个工具，回复是程序固定的那段现金话。
    """
    said = said_once("我还有多少USDT", FakeLedger())

    assert how_lines(said, 6)[0] == WAY
    assert cash_line(said) == "Cash balances in the ledger: the ledger has no tool for them"
    assert said.reply == CASH_WORDS


def test_6e_a_ledger_that_cannot_be_asked() -> None:
    """账本出错（原因是链接断了，错误码 `LINK_GONE`），用户问「我还有多少USDT」。
    余额那一行说问不了账本，并带上这个错误码。
    """
    failure = LedgerError(LedgerErrorKind.UNREACHABLE, "LINK_GONE", "The ledger page is gone.")
    said = said_once("我还有多少USDT", FakeLedger(failure=failure, cash={"USDT": Decimal("1")}))

    assert how_lines(said, 6)[0] == WAY
    assert (
        cash_line(said) == "Cash balances in the ledger: the ledger could not be asked (LINK_GONE)"
    )


@pytest.mark.parametrize("ledger", [k1, no_cash], ids=["with cash", "no cash at all"])
def test_f2_holdings_asked_say_only_that_the_ledger_has_the_tool(ledger: object) -> None:
    """用户问现在持有哪些币，模型查了持仓再回答。
    账本有现金和一点现金也没有，各跑一次。
    第一行说是模型选的工具，余额那一行只说账本有这个工具。
    """
    said = said_once(
        "Which coins and shares am I holding at the moment?",
        ledger(),  # type: ignore[operator]
        tools=[calls("get_positions"), words("Here they are.")],
    )

    assert said.route is Route.MODEL and said.cash is None
    assert how_lines(said, 6)[0] == "Way: the model chose the tools"
    assert cash_line(said) == TOOL


def test_f2b_the_models_cash_figure_held_back_says_only_that_the_ledger_has_the_tool() -> None:
    """用户说「帮我看看账户」，模型回答「你账上还有 50 USDT」，这个数用户没说过，被扣下。
    余额那一行只说账本有这个工具，这一轮不算现金问题。
    """
    said = said_once("帮我看看账户", k1(), tools=[words("你账上还有 50 USDT。")])

    assert said.route is Route.MODEL and said.cash is None
    assert cash_line(said) == TOOL


def test_the_script_says_the_pages_words_and_a_money_named_by_its_code_once() -> None:
    """账本有 USDT 1200.5 和 EUR 250，用户问「我还有多少EUR」，看试跑脚本怎么说。
    脚本的话和页面一致：开头是读到的日期，后面每种钱一行。
    没给余额的 USD 说成 0，名字就是代码的 EUR 只说一遍代码。
    """
    euro = Asset(
        id="asset-eur", code="EUR", name="EUR", kind=AssetKind.CASH, pricing=Pricing.CAN_PRICE
    )
    ledger = FakeLedger(
        assets=(*INVENTED_ASSETS, euro), cash={"USDT": Decimal("1200.5"), "EUR": Decimal("250")}
    )

    said = said_once("我还有多少EUR", ledger)

    assert try_assistant.cash_lines(said) == [
        "cash balances: read from the ledger, counted up to 2026-11-24",
        "  USDT (Tether): 1200.5 USDT",
        "  USD (US dollar): 0 USD",
        "  EUR: 250 EUR",
    ]


def test_the_script_says_no_cash_money_as_the_page_does() -> None:
    """账本一种现金也没有，用户问「现金余额是多少」。
    试跑脚本只说一行：读到了、算到 2026-11-24，账本里没有现金。
    """
    said = said_once("现金余额是多少", no_cash())

    assert try_assistant.cash_lines(said) == [
        "cash balances: read from the ledger, counted up to 2026-11-24: the ledger holds no cash"
    ]
