"""这个文件测怎么认出问现金的话，和模型在钱旁边编出来的数。
它存在是为了防止两种出错。
一是把问持仓、问买卖金额的话当成问现金。
二是让模型编的数被当成现金余额说出去。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.cash_words import (
    BASE_MONEY_WORDS,
    CashAsk,
    cash_question,
    figures_in,
    held_names,
    may_ask_what_is_left,
    money_words,
    unsaid_cash_figure,
)
from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing

EURO = Asset(id="e", code="EUR", name="Euro", kind=AssetKind.CASH, pricing=Pricing.CAN_PRICE)
COIN = Asset(
    id="u", code="UNI", name="Uniswap", kind=AssetKind.CRYPTO, pricing=Pricing.CANNOT_PRICE
)


@pytest.mark.parametrize(
    ("said", "kind"),
    [
        ("现金还有多少", CashAsk.CASH),
        ("USDT余额", CashAsk.CASH),
        ("my USDT balance please", CashAsk.CASH),
        ("what's my buying power", CashAsk.CASH),
        ("我有多少钱", CashAsk.LEFT),
        ("USDT还剩多少", CashAsk.LEFT),
        ("ＵＳＤＴ还剩多少", CashAsk.LEFT),
        ("how many dollars do I have", CashAsk.LEFT),
        ("do I have any USDT", CashAsk.LEFT),
        ("money left?", CashAsk.LEFT),
        ("上个月入金多少", CashAsk.DEPOSIT),
        ("充值了几次", CashAsk.DEPOSIT),
        ("deposits this year", CashAsk.DEPOSIT),
        ("I topped up last week, how much?", CashAsk.DEPOSIT),
        ("出了多少金", CashAsk.WITHDRAWAL),
        ("提现记录", CashAsk.WITHDRAWAL),
        ("how much did I withdraw", CashAsk.WITHDRAWAL),
    ],
)
def test_each_kind_of_question_about_cash_is_told(said: str, kind: CashAsk) -> None:
    """问现金、问还剩多少、问入金、问出金这四种问法，各认成对应的一种。
    例：「现金还有多少」是问现金，「上个月入金多少」是问入金。
    """
    assert cash_question(said) is kind


@pytest.mark.parametrize(
    "said",
    [
        "买入金额是多少",
        "卖出金额一共多少",
        "支出金额",
        "收入金额",
        "rebalance my coins",
        "a balanced portfolio",
        "我还有多少BTC",
        "我还有多少UNI",
        "how much UNI do I have left",
        "花了500U买ETH",
        "上个月花了多少USDT",
        "How much USDT did I spend on ETH?",
        "how much do I have left",
    ],
)
def test_what_is_not_a_question_about_cash_is_not_caught(said: str) -> None:
    """下面这些话都不是问现金，四种问法一种也认不出。
    例如「买入金额是多少」「rebalance my coins」「我还有多少BTC」。
    """
    assert cash_question(said, money_words((EURO, COIN))) is None


def test_a_cash_asset_of_the_ledger_is_a_word_for_a_money_and_a_coin_is_not() -> None:
    """账本里的现金资产（EUR、Euro）算钱的词，币（UNI）不算。
    带上这些词，「我还剩多少EUR」才认成问还剩多少。
    """
    words = money_words((EURO, COIN))

    assert "EUR" in words and "Euro" in words
    assert "UNI" not in words
    assert set(BASE_MONEY_WORDS) <= set(words)
    assert cash_question("我还剩多少EUR", words) is CashAsk.LEFT
    assert cash_question("我还剩多少EUR") is None


def test_the_shape_of_what_is_still_had_holds_whatever_is_named() -> None:
    """「我还有多少BTC」这种句式，不管点的是什么，都像在问还剩多少。
    「上个月花了多少USDT」不像。
    """
    assert may_ask_what_is_left("我还有多少BTC")
    assert may_ask_what_is_left("How much ETH do I have left?")
    assert not may_ask_what_is_left("上个月花了多少USDT")


@pytest.mark.parametrize(
    ("reply", "found"),
    [
        ("你的 USDT 余额是 50", "50"),
        ("Your cash balance is 50.", "50"),
        ("你还有1万美元", "1万"),
        ("You still have fifty dollars.", "fifty"),
        ("USDT 还剩 50 个", "50"),
        ("你账上还有五十刀。", "五十"),
        ("You have $1,200 left.", "1,200"),
    ],
)
def test_a_number_never_said_in_words_that_name_a_money_is_found(reply: str, found: str) -> None:
    """模型的话里点了钱，又出现用户没说过的数，就把这个数找出来。
    例：用户只说「帮我看看账户」，模型说「USDT 余额是 50」，找出 50。
    """
    assert unsaid_cash_figure(reply, BASE_MONEY_WORDS, ["帮我看看账户"]) == found


@pytest.mark.parametrize(
    ("said", "reply"),
    [
        ("手续费 1 USDT 记上", "手续费是 1 USDT 吗？"),
        ("the fee was 1 USDT", "Is the fee 1.0 USDT?"),
        ("花了 1000 USDT 买 ETH", "你是说一千 USDT 吗？"),
        ("花了 1000 USDT 买 ETH", "你是说 1,000 USDT 吗？"),
        ("手续费 50 刀", "手续费是五十刀吗？"),
        ("手续费五十刀", "Was the fee 50 dollars?"),
        ("10月10号那笔 950 USDT", "Do you mean the trade on 10 October for 950 USDT?"),
    ],
)
def test_a_number_the_user_said_is_let_through_whatever_its_writing(said: str, reply: str) -> None:
    """模型话里的数是用户自己说过的，就放行；数按值比，写法不同也算。
    例如用户说「花了 1000 USDT」，模型问「你是说一千 USDT 吗」。
    """
    assert unsaid_cash_figure(reply, BASE_MONEY_WORDS, [said]) is None


@pytest.mark.parametrize(
    "reply", ["可以问我 10 月的交易", "我可以帮你记用 USDT 付的交易", "You hold 2 UNI"]
)
def test_words_with_no_money_or_no_number_unsaid_are_let_through(reply: str) -> None:
    """话里没点钱，或点了钱却没有数，都放行。
    例如「我可以帮你记用 USDT 付的交易」点了 USDT 但没有数。
    「You hold 2 UNI」的 UNI 是币不是钱，也放行。
    """
    words = money_words((COIN,))
    assert unsaid_cash_figure(reply, words, ["10月"]) is None


def test_numbers_are_read_in_digits_chinese_and_english_words() -> None:
    """数字、中文数字、英文单词写的数，都能读出值。
    例：「1万」读成 10000，「twenty-five」读成 25。
    """
    values = [value for _, value in figures_in("1万、一千、1,000.5、twenty-five、a hundred")]
    assert values == [10000, 1000, Decimal("1000.5"), 25, 100]


NVIDIA = Asset(
    id="n", code="NVDA", name="英伟达", kind=AssetKind.STOCK, pricing=Pricing.CANNOT_PRICE
)
BITCOIN = Asset(
    id="b", code="BTC", name="Bitcoin", kind=AssetKind.CRYPTO, pricing=Pricing.CANNOT_PRICE
)
HELD = held_names((EURO, NVIDIA, BITCOIN))


@pytest.mark.parametrize(
    "said",
    [
        "余额里 BTC 还有几个",
        "微软股票的余额还有多少",
        "what is the balance on my bitcoin",
        "我的 BTC 余额还有多少个",
        "英伟达的余额",
        "比特币余额是多少",
        "What's my BTC balance?",
        "my bitcoin's balance",
        "the balance of BTC please",
        "balance for NVDA",
    ],
)
def test_a_balance_attached_to_an_asset_that_is_not_cash_is_a_holding(said: str) -> None:
    """句子点了持仓里的资产，余额问的是它，不当成问现金，例如「What's my BTC balance?」。
    带「股」「个」这类数资产的词也不算，例如「微软股票的余额还有多少」。
    微软不在持仓里，不算现金是因为有「股」字。
    """
    assert cash_question(said, money_words((EURO, NVIDIA, BITCOIN)), HELD) is None


@pytest.mark.parametrize(
    "said",
    [
        "我的余额还够不够再买一手英伟达",
        "余额够买0.1个BTC吗",
        "Is my balance enough to buy 0.1 BTC?",
        "EUR 余额",
        "my balance",
    ],
)
def test_a_balance_attached_to_no_asset_held_is_cash(said: str) -> None:
    """余额没点任何持仓的资产，或点的是现金（EUR），当成问现金。
    问余额够不够买某个资产，也是问现金。
    例如「my balance」「余额够买0.1个BTC吗」。
    """
    assert cash_question(said, money_words((EURO, NVIDIA, BITCOIN)), HELD) is CashAsk.CASH


def test_the_names_held_are_those_of_assets_that_are_not_cash_with_their_lent_names() -> None:
    """持仓名字表只含不是现金的资产：EUR、Euro 不在表里。
    NVDA、英伟达、BTC、Bitcoin，和借来的叫法「比特币」都在。
    """
    assert "EUR" not in HELD and "Euro" not in HELD
    assert {"NVDA", "英伟达", "BTC", "Bitcoin", "比特币"} <= set(HELD)


def test_a_chinese_numeral_in_a_word_counts_as_a_number_too() -> None:
    # 「一笔」里的「一」算一个数。
    """「一笔」里的中文数字「一」也算一个数。
    话里点了 USDT、用户又没说过，就把「一」找出来。
    """
    assert unsaid_cash_figure("我可以帮你记一笔用 USDT 付的交易") == "一"
