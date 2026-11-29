"""这个文件测用账本的资产清单做资产表：什么能买卖、用哪种钱定价、钱怎么叫。
它存在是为了防止助手认错资产，或把含糊的钱的词读成某一种钱。
账本里没有的内置币，只用名字遮盖，不当资产。资产都是编的。
"""

from __future__ import annotations

import dataclasses

import pytest

from ledger_hand.core.assets import (
    BUILT_IN_ASSETS,
    AssetTable,
    Money,
    MoneyFound,
    MoneyReading,
    MoneyUse,
    UnknownAssets,
)
from ledger_hand.core.cash_words import BASE_MONEY_WORDS
from ledger_hand.core.coins import BUILT_IN_TABLE
from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing
from ledger_hand.core.ledger_table import (
    MONEY_WORDS,
    SHARE_UNITS,
    SPOKEN_MONEYS,
    VAGUE_MONEY_CODES,
    VAGUE_MONEY_WORDS,
    names_of,
    table_of,
    words_naming,
)
from ledger_hand.ledger.invented_book import INVENTED_ASSETS
from tests.fakes.usdt_only import USDT_ONLY_ASSETS


def asset(code: str, name: str, kind: AssetKind, pricing: Pricing = Pricing.CANNOT_PRICE) -> Asset:
    return Asset(id=f"asset-{code.lower()}", code=code, name=name, kind=kind, pricing=pricing)


def made(assets: tuple[Asset, ...]) -> AssetTable:
    table = table_of(assets)
    assert table is not None
    return table


def test_the_invented_book_prices_in_usdt_and_usd_and_trades_its_other_assets() -> None:
    """虚构账本用 USDT 和 USD 定价，可买卖 BTC、ETH、ADA、MSFT。
    不认识的资产一律拒绝；它也不只说 USDT。
    """
    table = made(INVENTED_ASSETS)

    assert table.pricing_codes == ("USDT", "USD")
    assert {coin.symbol for coin in table.coins.coins} == {"BTC", "ETH", "ADA", "MSFT"}
    assert table.unknown is UnknownAssets.REFUSE
    assert table.extra_units == SHARE_UNITS
    assert table.from_ledger
    assert not table.speaks_of_usdt_only()


@pytest.mark.parametrize(
    ("word", "found"),
    [
        ("U", MoneyFound(MoneyReading.ONE, "USDT")),
        ("usdt", MoneyFound(MoneyReading.ONE, "USDT")),
        ("Tether", MoneyFound(MoneyReading.ONE, "USDT")),
        ("泰达币", MoneyFound(MoneyReading.ONE, "USDT")),
        ("USD", MoneyFound(MoneyReading.ONE, "USD")),
        ("$", MoneyFound(MoneyReading.VAGUE)),
        ("dollars", MoneyFound(MoneyReading.ONE, "USD")),
        ("美元", MoneyFound(MoneyReading.ONE, "USD")),
        ("美金", MoneyFound(MoneyReading.VAGUE)),
        ("US dollar", MoneyFound(MoneyReading.ONE, "USD")),
        ("刀", MoneyFound(MoneyReading.VAGUE)),
        ("美刀", MoneyFound(MoneyReading.VAGUE)),
        ("BTC", MoneyFound(MoneyReading.NOT_MONEY)),
    ],
)
def test_each_word_for_money_names_the_money_the_ledger_has(word: str, found: MoneyFound) -> None:
    """每个钱的说法，读成账本里有的那种钱。
    例：「U」是 USDT，「美元」是 USD，「美金」「$」含糊，「BTC」不是钱。
    """
    assert made(INVENTED_ASSETS).money(word) == found


def test_with_usd_pricing_nothing_dollars_name_no_money_to_price_in_and_dao_is_usdt() -> None:
    """账本只用 USDT 定价时，「美元」是钱但不能定价。
    「$」「刀」仍然含糊，「U」仍是 USDT。
    """
    table = made(USDT_ONLY_ASSETS)

    assert table.pricing_codes == ("USDT",)
    assert table.money("美元") == MoneyFound(MoneyReading.CANNOT_PRICE, "USD")
    assert table.money("$") == MoneyFound(MoneyReading.VAGUE)
    assert table.money("刀") == MoneyFound(MoneyReading.VAGUE)
    assert table.money("U") == MoneyFound(MoneyReading.ONE, "USDT")
    assert not table.speaks_of_usdt_only()


def test_a_word_for_a_money_the_ledger_lacks_names_no_money() -> None:
    """账本里没有 USD 时，「美元」不是钱，「刀」仍然含糊。"""
    table = made(tuple(one for one in INVENTED_ASSETS if one.code != "USD"))

    assert table.money("美元").reading is MoneyReading.NOT_MONEY
    assert table.money("刀") == MoneyFound(MoneyReading.VAGUE)


def test_usd_is_never_usdt_and_usdt_never_usd() -> None:
    """指 USDT 的说法只读成 USDT，指 USD 的说法只读成 USD，从不混。"""
    table = made(INVENTED_ASSETS)
    usdt_words = {word for word, code in MONEY_WORDS if code == "USDT"}
    usd_words = {word for word, code in MONEY_WORDS if code == "USD"}

    assert all(table.money(word).code == "USDT" for word in usdt_words)
    assert all(table.money(word).code == "USD" for word in usd_words)


# 含糊的词要对着各种账本读：两种钱都能定价、只有 USDT、只有 USD、
# 没有 USD、再加一个能定价的欧元。
_LEDGERS = {
    "both": INVENTED_ASSETS,
    "usdt only": USDT_ONLY_ASSETS,
    "usd only": tuple(
        dataclasses.replace(one, pricing=Pricing.CANNOT_PRICE) if one.code == "USDT" else one
        for one in INVENTED_ASSETS
    ),
    "no usd": tuple(one for one in INVENTED_ASSETS if one.code != "USD"),
    "with euro": (
        *INVENTED_ASSETS,
        asset("EUR", "Euro", AssetKind.CASH, Pricing.CAN_PRICE),
    ),
}


@pytest.mark.parametrize("ledger", sorted(_LEDGERS))
@pytest.mark.parametrize("word", [*VAGUE_MONEY_WORDS, " 美金 ", "BUCKS", "＄"])
def test_a_vague_word_is_never_read_as_one_money_whatever_the_ledger_has(
    word: str, ledger: str
) -> None:
    """含糊的钱的词（美金、刀、$、bucks 等），不管账本里有什么钱，
    都不读成某一种，也不算账本缺的钱。
    """
    table = made(_LEDGERS[ledger])

    assert table.money(word) == MoneyFound(MoneyReading.VAGUE)
    assert table.money(word).code is None
    assert table.missing_money(word) is None


def test_the_vague_words_are_the_ones_the_rule_names() -> None:
    """含糊的词正好是规矩点名的六个：美金、刀、美刀、$、buck、bucks。
    它们不在只指一种钱的清单里。
    """
    assert set(VAGUE_MONEY_WORDS) == {"美金", "刀", "美刀", "$", "buck", "bucks"}
    assert not {word for word, _ in MONEY_WORDS} & set(VAGUE_MONEY_WORDS)


@pytest.mark.parametrize("word", ["EUR", "euro", "Euros", "€", "欧元", "欧"])
def test_a_word_for_the_euro_names_a_money_the_ledger_lacks_until_it_has_one(word: str) -> None:
    """欧元的各种说法，账本里没有欧元时不是钱，只算账本缺的钱 EUR。
    账本有了能定价的欧元，才读成 EUR。
    """
    lacking = made(INVENTED_ASSETS)
    having = made(_LEDGERS["with euro"])

    assert lacking.money(word).reading is MoneyReading.NOT_MONEY
    assert lacking.missing_money(word) == "EUR"
    assert having.money(word) == MoneyFound(MoneyReading.ONE, "EUR")
    assert having.missing_money(word) is None


@pytest.mark.parametrize(
    ("word", "code"),
    [("人民币", "CNY"), ("RMB", "CNY"), ("福林", "HUF"), ("forints", "HUF"), ("美元", "USD")],
)
def test_other_words_name_a_money_the_ledger_lacks(word: str, code: str) -> None:
    """人民币、福林，以及没有 USD 的账本里的「美元」，不是钱。
    它们是账本缺的钱，查得出缺的是哪种。
    """
    table = made(_LEDGERS["no usd"])

    assert table.money(word).reading is MoneyReading.NOT_MONEY
    assert table.missing_money(word) == code


@pytest.mark.parametrize("word", ["块", "元", "¥", "Ft", "镑", "欧易", "BTC"])
def test_words_left_off_the_lists_name_no_money(word: str) -> None:
    """不在清单上的词（块、元、¥、镑、欧易、BTC），不是钱，
    也不算账本缺的钱。
    """
    table = made(INVENTED_ASSETS)

    assert table.money(word).reading is MoneyReading.NOT_MONEY
    assert table.missing_money(word) is None


def test_the_number_reader_is_given_every_word_for_money_and_the_built_in_table_none() -> None:
    """读数字时，把所有钱的说法交给它当单位，含糊的词也算。
    内置资产表没有这些单位。
    """
    table = made(INVENTED_ASSETS)

    assert set(table.money_units) == {word for word, _ in MONEY_WORDS} | set(VAGUE_MONEY_WORDS)
    assert BUILT_IN_ASSETS.money_units == ()
    assert BUILT_IN_ASSETS.vague_words == frozenset()


def test_the_built_in_names_count_only_for_a_code_the_ledger_has() -> None:
    """内置币的别名（比特币、大饼）只借给账本里有这个代码的币。
    账本没有的币（狗狗币、SOL）查不到，但名字仍被遮住，不会认成别的币。
    """
    table = made(INVENTED_ASSETS)

    assert table.find("比特币") is not None and table.find("比特币").symbol == "BTC"  # type: ignore[union-attr]
    assert table.find("大饼").symbol == "BTC"  # type: ignore[union-attr]
    assert table.find("msft").symbol == "MSFT"  # type: ignore[union-attr]
    assert table.find("Microsoft").symbol == "MSFT"  # type: ignore[union-attr]
    for lacked in ("狗狗币", "DOGE", "比特币现金", "SOL", "索拉纳"):
        assert table.find(lacked) is None
        assert table.is_shielded(lacked)
    assert not table.is_shielded("比特币")
    assert not table.is_shielded("AAPL")


def test_the_names_split_into_the_ledger_s_sayings_and_the_names_that_only_cover() -> None:
    """叫法分两种：账本资产的叫法，和只用来遮盖的名字。
    例：「比特币」属于 BTC；账本没有的「狗狗币」只遮盖。
    """
    names = names_of(INVENTED_ASSETS)

    sayings = dict(names.sayings())
    shields = dict(names.shields())
    assert sayings["比特币"] == "BTC"
    assert sayings["Microsoft"] == "MSFT"
    assert sayings["US dollar"] == "USD"
    assert "狗狗币" not in sayings and shields["狗狗币"] == "DOGE"
    assert "比特币现金" in shields
    assert "U" not in sayings and "刀" not in sayings
    assert set(names.in_lookup_order()) == set(names.sayings()) | set(names.shields())


def test_a_stock_whose_code_is_a_word_for_money_is_left_out_and_the_rest_kept() -> None:
    """股票代码恰好是钱的说法（U）时，这只股票不收，查不到。
    其他资产照收，「U」仍读成 USDT。
    """
    listed = (*INVENTED_ASSETS, asset("U", "Unity Software", AssetKind.STOCK))

    table = made(listed)

    assert table.find("U") is None
    assert table.find("Unity Software") is None
    assert table.money("U") == MoneyFound(MoneyReading.ONE, "USDT")
    assert {coin.symbol for coin in table.coins.coins} == {"BTC", "ETH", "ADA", "MSFT"}


def test_a_code_with_a_dot_cannot_be_a_symbol_and_is_left_out() -> None:
    """股票代码带点（BRK.B）不能当符号，不收。
    别的股票（MSFT）照收。
    """
    table = made((*INVENTED_ASSETS, asset("BRK.B", "Berkshire Hathaway B", AssetKind.STOCK)))

    assert table.find("BRK.B") is None
    assert table.find("MSFT") is not None


def test_a_ledger_that_prices_in_no_money_makes_no_table() -> None:
    """账本里没有一种钱能定价，或清单是空的，就做不出资产表。"""
    unpriced = tuple(
        dataclasses.replace(one, pricing=Pricing.CANNOT_PRICE) for one in INVENTED_ASSETS
    )

    assert table_of(unpriced) is None
    assert table_of(()) is None


def test_without_a_stock_no_share_word_is_read() -> None:
    """账本里没有股票时，不认「股」这类股数单位。"""
    table = made(tuple(one for one in INVENTED_ASSETS if one.kind is not AssetKind.STOCK))

    assert table.extra_units == ()


def test_money_the_ledger_prices_nothing_in_is_money_not_an_asset() -> None:
    """账本里不能定价的钱（EUR）是钱，不是资产。
    定价用的钱仍然只有 USDT 和 USD。
    """
    euro = asset("EUR", "Euro", AssetKind.CASH)
    table = made((*INVENTED_ASSETS, euro))

    assert table.money("EUR") == MoneyFound(MoneyReading.CANNOT_PRICE, "EUR")
    assert table.find("EUR") is None
    assert table.pricing_codes == ("USDT", "USD")


def test_a_table_that_confirms_assets_holds_no_money_it_cannot_price_in() -> None:
    """资产表允许用户当场确认新资产时，里面放了不能定价的钱（EUR），
    建表会报错。
    """
    with pytest.raises(ValueError, match="could never be confirmed"):
        AssetTable(
            coins=BUILT_IN_TABLE,
            moneys=(
                Money("USDT", ("U",), MoneyUse.CAN_PRICE),
                Money("EUR", ("Euro",), MoneyUse.CANNOT_PRICE),
            ),
            unknown=UnknownAssets.CONFIRM_ON_THE_SPOT,
            extra_units=(),
        )


_CASH_QUESTION_S_MONEYS = {
    "U",
    "USDT",
    "Tether",
    "泰达币",
    "USD",
    "$",
    "dollar",
    "dollars",
    "美元",
    "美金",
    "刀",
    "美刀",
    "buck",
    "bucks",
}


def test_the_cash_question_s_words_for_money_stay_as_they_were() -> None:
    """问现金的话认的钱的词没变：
    含糊词仍指 USDT 和 USD 两种钱，另加「钱」「money」「cash」。
    """
    # 问现金的话，从钱的说法表里取「一种钱」的词。
    # 含糊词的规矩，不能改变它认出哪些词。顺序不要紧：它先对最长的词。
    taken = {word for word in BASE_MONEY_WORDS if word in words_naming(VAGUE_MONEY_CODES)}
    assert taken == _CASH_QUESTION_S_MONEYS
    assert set(BASE_MONEY_WORDS) == _CASH_QUESTION_S_MONEYS | {"钱", "money", "cash"}
    for word in VAGUE_MONEY_WORDS:
        assert dict(SPOKEN_MONEYS)[word] == frozenset({"USDT", "USD"})
