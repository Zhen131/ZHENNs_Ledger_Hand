"""这个文件测 `stock_names`：用户说公司名（「微软的股票」）时，怎么对上账本里的股票代码。
它测程序自带的公司名表，和名字末尾要去掉的词（「的股票」「公司」）。
还测查名字的先后顺序，和什么名字可以记下来下次用。
它存在是为了防名字乱对：账本里没有的名字，不许硬对到别的资产上。
用户以前的回答排在表前面。所有数额都是编的。
"""

from __future__ import annotations

from datetime import date

import pytest

from ledger_hand.core.coins import BUILT_IN_COINS, USDT_WORDS, spoken_key
from ledger_hand.core.ledger_limits import is_symbol
from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing
from ledger_hand.core.ledger_table import MONEY_WORDS, VAGUE_MONEY_WORDS, table_of
from ledger_hand.core.stock_names import (
    COMPANY_NAMES,
    GENERAL_WORDS,
    LEAST_NAME_LENGTH,
    TAIL_WORDS,
    NameAbsent,
    NameMatched,
    NameSeveral,
    RememberedName,
    bare_name,
    can_remember,
    codes_named,
    find_name,
    worth_remembering,
)
from ledger_hand.core.trade import PickedBy, PickedFrom
from ledger_hand.ledger.demo_book import DEMO_ASSETS
from ledger_hand.ledger.invented_book import INVENTED_ASSETS

DEMO = table_of(DEMO_ASSETS)
NAMES = [name for name, _ in COMPANY_NAMES]


def demo():  # type: ignore[no-untyped-def]
    """这个函数返回演示账本的资产表。"""
    assert DEMO is not None
    return DEMO


def stock(code: str, name: str) -> Asset:
    """这个函数造一只股票资产，代码和名字由传进来的值给出。"""
    return Asset(
        id=f"asset-{code.lower()}",
        code=code,
        name=name,
        kind=AssetKind.STOCK,
        pricing=Pricing.CANNOT_PRICE,
    )


def ledger_with(*codes: str):  # type: ignore[no-untyped-def]
    """这个函数造一张账本资产表：两个编好的资产，加上传进来代码的这几只股票。"""
    table = table_of((*INVENTED_ASSETS[:2], *(stock(code, code.title()) for code in codes)))
    assert table is not None
    return table


# --- 公司名表 ----------------------------------------------------------------------------


def test_the_table_holds_forty_to_eighty_rows_and_every_code_can_be_a_ledger_code() -> None:
    """表里有 40 到 80 行，每行都有代码，每个代码都能写成账本里的代码。
    表里没有「通用电气」。
    """
    assert 40 <= len(COMPANY_NAMES) <= 80
    assert codes_named("通用电气") == ()
    for name, codes in COMPANY_NAMES:
        assert codes, name
        assert all(is_symbol(code) for code in codes), name


def test_no_two_rows_read_the_same_once_looked_up() -> None:
    """表里任意两行的名字，转成查表的写法后都不一样。"""
    keys = [spoken_key(name) for name in NAMES]
    assert len(keys) == len(set(keys))


def test_no_name_is_a_coins_name_a_word_for_money_or_a_word_for_a_kind_of_asset() -> None:
    """表里的名字，没有一个是内置币的名字、钱的说法，或者指一类资产的词。"""
    coins = {
        spoken_key(form)
        for coin in BUILT_IN_COINS
        for form in (coin.symbol, coin.name, *coin.aliases)
    }
    money = {spoken_key(word) for word, _ in MONEY_WORDS} | {
        spoken_key(word) for word in VAGUE_MONEY_WORDS
    }
    general = {spoken_key(word) for word in GENERAL_WORDS}
    for name in NAMES:
        key = spoken_key(name)
        assert key not in coins, name
        assert key not in money and key not in USDT_WORDS, name
        assert key not in general, name


def test_no_name_is_a_product_rather_than_a_company() -> None:
    """「雪碧」「IPHONE」「百事可乐」「可乐」「WINDOWS」「芬达」这 6 个产品名，表里查不到代码。"""
    for product in ("雪碧", "IPHONE", "百事可乐", "可乐", "WINDOWS", "芬达"):
        assert codes_named(product) == ()


def test_every_name_is_matched_whole_and_ends_in_no_tail_word() -> None:
    """表里每个名字末尾都没有要去掉的词，去掉尾词后还是它自己。
    用它查表，得到的就是它那一行的代码。
    """
    for name, codes in COMPANY_NAMES:
        assert bare_name(name) == spoken_key(name), name
        assert codes_named(name) == codes


# --- 名字末尾去掉的词 --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "bare"),
    [
        ("微软的股票", "微软"),
        ("苹果股票", "苹果"),
        ("英特尔的股份", "英特尔"),
        ("英特尔股份", "英特尔"),
        ("苹果的公司", "苹果"),
        ("百事公司", "百事"),
        ("阿里巴巴集团", "阿里巴巴"),
        ("微软公司的股票", "微软"),
        ("  微软的股票 ", "微软"),
    ],
)
def test_each_tail_word_is_cut_off_the_end(said: str, bare: str) -> None:
    """名字末尾表示股票或公司的词要去掉，例如「微软的股票」剩「微软」。
    前后有空格不影响；「微软公司的股票」连去两个词，也剩「微软」。
    """
    assert bare_name(said) == bare


def test_every_tail_word_is_tested_above() -> None:
    """要去掉的词恰好是这 7 个。
    它们是「的股票」「股票」「的股份」「股份」「的公司」「公司」「集团」。
    """
    assert set(TAIL_WORDS) == {"的股票", "股票", "的股份", "股份", "的公司", "公司", "集团"}


def test_at_most_two_words_are_cut() -> None:
    """最多去掉两个词，不去第三个。
    「微软公司的股份的股票」去掉「的股票」「的股份」后，剩「微软公司」。
    """
    assert bare_name("微软公司的股份的股票") == "微软公司"


@pytest.mark.parametrize("said", ["公司", "股票", "的股票", "微的股票", "币"])
def test_what_is_left_must_be_two_characters_or_more(said: str) -> None:
    """去掉尾词后剩下不足两个字，就不当名字，返回 `None`。
    例如「微的股票」只剩「微」，「公司」什么也不剩，「币」本来就一个字。
    """
    assert LEAST_NAME_LENGTH == 2
    assert bare_name(said) is None


def test_gu_and_de_alone_are_never_cut() -> None:
    """末尾单独的「股」「的」不去：「微软股」「微软的」原样返回。"""
    assert bare_name("微软股") == "微软股"
    assert bare_name("微软的") == "微软的"


# --- 什么说法对得上 ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "said",
    [
        "可口可乐装瓶公司",
        "雪碧的股票",
        "微软的期权",
        "微软A股",
        "英伟达两倍做多ETF",
        "以太坊经典",
        "微软和英特尔",
        "可乐",
    ],
)
def test_the_ways_of_saying_that_must_not_be_matched_are_not(said: str) -> None:
    """这 8 种说法都查不到，返回 `None`，例如「微软的期权」「微软和英特尔」。
    它们去掉尾词后，都不是表里某一行的整个名字。
    """
    assert find_name(said, demo(), (), table=True) is None


def test_a_name_the_table_holds_and_the_ledger_has_is_matched_from_the_table() -> None:
    """表里有、账本里也有的名字，从表里对上：「微软的股票」对上账本里的 MSFT，来源记为「表」。"""
    found = find_name("微软的股票", demo(), (), table=True)

    assert found is not None
    assert found.word == "微软的股票"
    assert found.name == "微软"
    assert found.found == NameMatched("MSFT", PickedFrom(by=PickedBy.TABLE))


def test_a_name_whose_codes_the_ledger_lacks_is_absent() -> None:
    """表里有这个名字，但账本里没有它的代码：「特斯拉」得「账本里没有」，
    并带上表给的代码 TSLA。"""
    found = find_name("特斯拉", demo(), (), table=True)

    assert found is not None and found.found == NameAbsent(("TSLA",))


def test_one_name_with_two_codes_is_matched_only_when_the_ledger_has_exactly_one() -> None:
    """「谷歌」在表里有 GOOGL 和 GOOG 两个代码。账本里只有一个时对上那一个；
    两个都有就是「不止一个」，要再问；两个都没有就是「账本里没有」。
    """
    one = find_name("谷歌", ledger_with("GOOGL"), (), table=True)
    both = find_name("谷歌", ledger_with("GOOGL", "GOOG"), (), table=True)
    neither = find_name("谷歌", ledger_with("KO"), (), table=True)

    assert one is not None and one.found == NameMatched("GOOGL", PickedFrom(by=PickedBy.TABLE))
    assert both is not None and both.found == NameSeveral(("GOOGL", "GOOG"))
    assert neither is not None and neither.found == NameAbsent(("GOOGL", "GOOG"))


def test_the_table_off_matches_nothing_from_the_table() -> None:
    """不用表时，「微软」查不到，返回 `None`。"""
    assert find_name("微软", demo(), (), table=False) is None


def test_an_answer_comes_before_the_table_and_the_latest_answer_wins() -> None:
    """用户的回答排在表前面。「微软」有 11 月 1 日答 KO、11 月 2 日答 INTC 两条回答，
    取最新的 INTC，不取表里的 MSFT。"""
    answers = (
        RememberedName("微软", "KO", date(2026, 11, 1)),
        RememberedName("微软", "INTC", date(2026, 11, 2)),
    )

    found = find_name("微软", demo(), answers, table=True)

    assert found is not None
    assert found.found == NameMatched("INTC", PickedFrom(by=PickedBy.ANSWER, day=date(2026, 11, 2)))


def test_an_answer_whose_code_the_ledger_no_longer_has_counts_for_nothing() -> None:
    """回答里的代码（TSLA）账本里已经没有了，这条回答不算数，「小可」查不到，返回 `None`。"""
    answers = (RememberedName("小可", "TSLA", date(2026, 11, 1)),)

    assert find_name("小可", demo(), answers, table=True) is None


def test_a_name_the_ledger_finds_money_and_a_coin_it_lacks_are_never_looked_up() -> None:
    """这三种说法不去查名字，都返回 `None`。
    一是账本里本来就有的资产（MSFT）。二是钱的说法（美元）。
    三是账本里没有的内置币名（比特币现金，哪怕有回答记着它）。
    """
    answers = (RememberedName("比特币现金", "KO", date(2026, 11, 1)),)

    assert find_name("MSFT", demo(), (), table=True) is None
    assert find_name("美元", demo(), (), table=True) is None
    assert find_name("比特币现金", demo(), answers, table=True) is None


# --- 什么名字可以记下来 ------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["股票", "这只", "COIN", "美股", "ETF", "可", "美元", "比特币", "MSFT", "期权"]
)
def test_a_general_word_money_a_coins_name_a_code_or_one_character_is_never_remembered(
    name: str,
) -> None:
    """这 10 个说法都不能记成名字，各有各的原因。
    例如「可」只有一个字，「美元」是钱的说法，「比特币」是内置币名，「MSFT」本身是代码，「股票」
    指一类资产。
    """
    assert not can_remember(name)


def test_a_name_said_and_answered_with_a_code_of_the_ledger_is_worth_remembering() -> None:
    """用户说了「小可」，回答账本里有的代码 KO，就记下（小可，KO）。
    回答写成小写 `ko`、名字带「的股票」也一样。
    名字不在原话里、代码账本里没有、代码是钱、名字是泛称，都不记，返回 `None`。
    """
    passage = "2026年11月20号14:30在IBKR买了2股小可，100美元一股"

    assert worth_remembering("小可", "ko", passage, demo()) == ("小可", "KO")
    assert worth_remembering("小可的股票", "KO", passage, demo()) == ("小可", "KO")
    assert worth_remembering("大可", "KO", passage, demo()) is None
    assert worth_remembering("小可", "TSLA", passage, demo()) is None
    assert worth_remembering("小可", "USD", passage, demo()) is None
    assert worth_remembering("股票", "KO", passage, demo()) is None
