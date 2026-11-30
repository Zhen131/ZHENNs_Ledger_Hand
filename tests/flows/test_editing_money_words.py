"""这个文件测改买卖时，新值里表示钱的词怎么读，读法和记账时一样。
「美元」是 USD，「U」是 USDT，「欧元」是 EUR。
改手续费、成交价时，「美金」「刀」这类含糊词当成这一项现在用的钱，回复里单独说一句。
这两项写成另一种钱就不改，回复说读成了什么、这一项现在是什么。
改币种那一项时，含糊词不改，请用户直接说 USDT 或 USD。
它存在是为了防止改手续费、成交价时悄悄换了币种。
演示账本里 8月12号的 MSFT（t-16）用 USD、手续费 1 USD，10月6号的 ETH（t-06）手续费用 USDT。
改动直接交给程序，不问模型。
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
    """这个函数对一笔演示账本里的买卖，按给定的一项和新值发起修改，返回修改的结果。"""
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
    """MSFT 那笔的手续费本来用 USD。
    新值写「2美元」「2 USD」「2 dollars」「2 dollar」「2USD」或只写「2」，都应该发出。
    手续费是 2 USD，回复里没有含糊词那一句。
    """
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
    """MSFT 的手续费本来用 USD，新值用含糊词写：美金、刀、美刀、$、bucks、buck。
    应该发出，手续费 2 USD，回复末尾说这个词可能指 USDT 或美元，已按 USD 处理。
    """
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
    """MSFT 的手续费本来用 USD，新值写成别的钱：USDT、泰达币、欧元、人民币、福林等。
    应该不改，回复说这个词是哪种钱，并说一次只改一项。
    两种演示账本（有欧元和没欧元）结果相同。
    """
    # 演示账本没有欧元，页面用的演示账本有。「欧元」在两个账本里都读成 EUR。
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
    """ETH 那笔的手续费本来用 USDT。
    新值写「0.5U」「0.5 USDT」或「0.5泰达币」，应该发出，手续费 0.5 USDT。
    """
    edited = change("fee", value, ETH)

    assert edited.ending is EditEnding.SENT
    assert edited.after is not None
    assert (edited.after.fee, edited.after.fee_asset) == (D("0.5"), "USDT")


@pytest.mark.parametrize(("value", "word"), [("0.5美元", "美元"), ("0.5 USD", "USD")])
def test_us_dollars_for_a_fee_in_usdt_change_nothing(value: str, word: str) -> None:
    """ETH 的手续费本来用 USDT，新值写「0.5美元」或「0.5 USD」。
    应该不改，回复说这个词是 USD、手续费现在用 USDT，并说一次只改一项。
    """
    edited = change("fee", value, ETH)

    assert edited.ending is EditEnding.TOLD
    assert edited.reply.startswith(f"'{word}' is USD, but the fee is in USDT now.")
    assert ONE_AT_A_TIME in edited.reply


def test_a_vague_word_for_a_fee_in_usdt_is_taken_as_usdt_and_said() -> None:
    """ETH 的手续费本来用 USDT，新值写「0.5刀」。
    应该发出，手续费 0.5 USDT，回复末尾说这个词含糊，已按 USDT 处理。
    """
    edited = change("fee", "0.5刀", ETH)

    assert edited.ending is EditEnding.SENT
    assert edited.after is not None
    assert (edited.after.fee, edited.after.fee_asset) == (D("0.5"), "USDT")
    assert edited.reply.endswith(
        '"刀" may mean USDT or the US dollar; it was taken as USDT, what the fee is in now.'
    )


def test_a_price_in_us_dollars_goes_on_to_ask_which_amount_follows() -> None:
    """MSFT 的成交价改成「410美元」，币种与现在相同。
    应该接着追问成交金额和数量里哪一个跟着改，回复里没有含糊词那一句。
    """
    edited = change("price", "410美元")

    assert edited.ending is EditEnding.CHOOSING
    assert VAGUE not in edited.reply


def test_usdt_for_a_price_in_us_dollars_says_to_change_the_money_it_is_priced_in() -> None:
    """MSFT 的成交价本来用 USD，新值写「410 USDT」。
    应该不改，回复说这样要同时改两样，请单独说改定价的钱，回复里不提手续费。
    """
    edited = change("price", "410 USDT")

    assert edited.ending is EditEnding.TOLD
    assert edited.reply == (
        "'USDT' is USDT, but the price is in USD now. That would change two things, the number "
        "and what it is in, and I change one at a time, so nothing was changed. To change the "
        "money it is priced in, say that alone."
    )
    assert "fee" not in edited.reply


def test_a_vague_word_with_a_price_is_said_when_asked_and_again_when_sent() -> None:
    """MSFT 的成交价改成「410刀」。
    追问跟着改哪一个时，回复末尾已说含糊词按 USD 处理。
    用户答「总额」后发出，成交价 410、成交金额 20500、币种 USD，回复末尾再说一次。
    """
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
    """数量写成「60股」「60 MSFT」「60个」。
    「60股」应该得到说明、不改，另外两种应该接着问跟着改哪一个。
    """
    # 和这次改动之前一样：「60股」得到说明，另外两种接着问跟着改哪一个。
    expected = EditEnding.TOLD if value == "60股" else EditEnding.CHOOSING
    assert change("quantity", value).ending is expected


@pytest.mark.parametrize("field", ["quote_currency", "fee_currency"])
@pytest.mark.parametrize(("value", "code"), [("U", "USDT"), ("USDT", "USDT"), ("Tether", "USDT")])
def test_a_word_for_usdt_changes_what_the_money_or_the_fee_is_in(
    field: str, value: str, code: str
) -> None:
    """MSFT 那笔的计价币种或手续费币种，新值写「U」「USDT」或「Tether」。
    应该发出，计价币种或手续费币种变成 USDT。
    """
    edited = change(field, value)

    assert edited.ending is EditEnding.SENT
    assert edited.after is not None
    assert (edited.after.quote if field == "quote_currency" else edited.after.fee_asset) == code


@pytest.mark.parametrize("field", ["quote_currency", "fee_currency"])
@pytest.mark.parametrize("value", ["美元", "USD", "dollars"])
def test_a_word_for_the_us_dollar_is_the_money_the_msft_trade_has_already(
    field: str, value: str
) -> None:
    """MSFT 那笔的计价币种或手续费币种，新值写「美元」「USD」或「dollars」。
    它本来就是 USD，应该不改，回复说已经是这个值。
    """
    edited = change(field, value)

    assert edited.ending is EditEnding.TOLD
    assert "already has that value" in edited.reply


@pytest.mark.parametrize("field", ["quote_currency", "fee_currency"])
@pytest.mark.parametrize("value", ["美金", "刀"])
def test_a_vague_word_for_what_a_money_is_in_changes_nothing_and_asks_for_usdt_or_usd(
    field: str, value: str
) -> None:
    """计价币种或手续费币种改成「美金」或「刀」。
    应该不改，回复说这个词可能指 USDT 或美元，请用户直接说 USDT 或 USD。
    """
    edited = change(field, value)

    assert edited.ending is EditEnding.TOLD
    assert edited.reply == (
        f"'{value}' may mean USDT or the US dollar, so nothing was changed. Please say USDT or USD."
    )


def test_a_coin_that_cannot_price_is_still_not_the_money_it_is_priced_in() -> None:
    """计价币种改成「BTC」，BTC 不能用来定价。
    应该不改，回复说 BTC 不能当计价的钱。
    """
    edited = change("quote_currency", "BTC")

    assert edited.ending is EditEnding.TOLD
    assert edited.reply == "BTC cannot be the money a trade is priced in, so nothing was changed."


def test_a_money_the_ledger_lacks_is_named_and_nothing_changed() -> None:
    """计价币种改成「欧元」，演示账本里没有 EUR。
    应该不改，回复说「欧元」是 EUR、账本里没有 EUR。
    """
    edited = change("quote_currency", "欧元")

    assert edited.ending is EditEnding.TOLD
    assert edited.reply == "'欧元' is EUR, and the ledger has no EUR, so nothing was changed."
