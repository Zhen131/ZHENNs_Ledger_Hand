"""这个文件测助手怎么拿用户的话，去核对模型给查询工具填的资产和买卖方向。

用户说过的才用来收窄查询；没说过的不收窄，表头里会说明。
它存在是为了防模型自作主张。用户没限定的查询，不能被悄悄收窄成某个币或某个方向，否则会漏掉别的买卖。
"""

from __future__ import annotations

import pytest

from ledger_hand.assistant.narrowing import (
    AssetDropped,
    AssetUsed,
    NoSuchAsset,
    SideDropped,
    SideUsed,
    assets_named,
    check_asset,
    check_side,
)
from ledger_hand.core.trade import Side
from ledger_hand.ledger.invented_book import INVENTED_ASSETS

ASSETS = INVENTED_ASSETS  # 虚构账本的六个资产：USDT、USD、BTC、ETH、ADA、MSFT。


@pytest.mark.parametrize(
    ("said", "named"),
    [
        ("我上个月买了多少比特币", {"BTC"}),
        ("大饼今年花了多少", {"BTC"}),
        ("以太坊10月的买入", {"ETH"}),
        ("How much ETH did I buy?", {"ETH"}),
        ("how much eth", {"ETH"}),
        ("Bitcoin and Cardano", {"BTC", "ADA"}),
        ("something method", set()),
        ("somethingETH", set()),
        ("比特币现金涨了吗", set()),
        ("Bitcoin Cash", set()),
        ("我10月一共买了多少钱的币？", set()),
    ],
)
def test_the_assets_named_are_found_by_whole_word_and_longest_name(
    said: str, named: set[str]
) -> None:
    """从用户的话里找出点到的资产：认中文名、别名和英文名，不分大小写，英文要整词。

    更长的名字盖住里面的短名字：「比特币现金」不是比特币。泛指的「币」不算点名。
    """
    assert assets_named(said, ASSETS) == named


def test_another_name_of_a_coin_counts_only_for_a_code_the_ledger_has() -> None:
    """账本里只有 BTC 时，「以太坊和比特币」只认出 BTC，因为账本没有 ETH。"""
    only_btc = [asset for asset in ASSETS if asset.code == "BTC"]

    assert assets_named("以太坊和比特币", only_btc) == {"BTC"}


def test_the_users_bitcoin_and_the_models_btc_are_the_same_asset() -> None:
    """用户说「比特币」，模型填 BTC 或「比特币」；用户说 BTC，模型填小写 btc。

    三种都指同一个资产，收窄成 BTC。
    """
    assert check_asset("BTC", ASSETS, "我上个月买了多少比特币", None) == AssetUsed(code="BTC")
    assert check_asset("比特币", ASSETS, "我上个月买了多少比特币", None) == AssetUsed(code="BTC")
    assert check_asset("btc", ASSETS, "BTC 10月", None) == AssetUsed(code="BTC")


def test_an_asset_the_user_did_not_name_is_dropped() -> None:
    """用户没提任何币，模型却填 BTC，就不收窄，并说明「你没提它」。"""
    checked = check_asset("BTC", ASSETS, "上个月哪几笔卖出最赚钱", None)

    assert isinstance(checked, AssetDropped)
    assert checked.why == "Not narrowed to BTC: you did not name it."


def test_an_asset_named_the_time_before_is_kept_when_nothing_is_named_now() -> None:
    """用户这一句「那上个月呢」没提币，上一句提了比特币，就沿用 BTC。"""
    assert check_asset("BTC", ASSETS, "那上个月呢", "我10月买了多少比特币") == AssetUsed(code="BTC")


def test_an_asset_named_the_time_before_is_dropped_when_another_is_named_now() -> None:
    """这一句提了 ETH，上一句才提比特币，模型填的 BTC 就不用。"""
    checked = check_asset("BTC", ASSETS, "那ETH呢", "我10月买了多少比特币")

    assert isinstance(checked, AssetDropped)


def test_a_coin_the_ledger_lacks_named_now_also_stops_the_one_before() -> None:
    """这一句提了账本没有的狗狗币，也算「这一句点了名」，不再沿用上一句的比特币。"""
    checked = check_asset("BTC", ASSETS, "那狗狗币呢", "我10月买了多少比特币")

    assert isinstance(checked, AssetDropped)


def test_a_general_word_for_coins_is_dropped_and_everything_is_looked_up() -> None:
    """模型填泛指的「币」，不收窄，查全部资产，说明里写出这个词。"""
    checked = check_asset("币", ASSETS, "我10月一共买了多少钱的币？", None)

    assert isinstance(checked, AssetDropped)
    assert "币" in checked.why


@pytest.mark.parametrize("word", ["coin", "crypto", "coins"])
def test_english_general_words_are_dropped_too(word: str) -> None:
    """英文的泛指词 `coin`、`crypto`、`coins`，同样不收窄。"""
    assert isinstance(check_asset(word, ASSETS, f"how much {word} did I buy", None), AssetDropped)


def test_a_code_the_ledger_lacks_that_the_user_said_is_no_such_asset() -> None:
    """模型填账本没有的代码 DOGE，用户的话里整词说过它（大小写不论），就判「没有这个资产」。"""
    assert check_asset("DOGE", ASSETS, "10月我买了多少DOGE", None) == NoSuchAsset(word="DOGE")
    assert check_asset("doge", ASSETS, "how much DOGE do I hold", None) == NoSuchAsset(word="doge")


def test_a_code_the_ledger_lacks_that_the_user_never_said_is_dropped() -> None:
    """账本没有的代码，用户没说过就不收窄。

    三种：DOGE 用户没提；单个字母 X 不像代码；全是数字的 12345 不像代码。
    """
    assert isinstance(check_asset("DOGE", ASSETS, "10月我买了多少币", None), AssetDropped)
    assert isinstance(check_asset("X", ASSETS, "X 10月", None), AssetDropped)
    assert isinstance(check_asset("12345", ASSETS, "12345", None), AssetDropped)


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ("buy", "我10月一共买了多少钱的币"),
        ("sell", "上个月哪几笔卖出最赚钱"),
        ("sell", "What did I sell last month?"),
        ("buy", "Show what I bought in October"),
        ("buy", "10月6号我买入了什么"),
    ],
)
def test_a_side_the_user_named_alone_is_used(given: str, said: str) -> None:
    """用户只说了买这一边或卖这一边，模型选的方向对得上，就收窄到这个方向。"""
    assert check_side(given, said) == SideUsed(side=Side(given))


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ("buy", "我10月的买卖赚了多少"),
        ("sell", "最近7天我有没有买卖过东西"),
        ("buy", "my buys and sells in October"),
        ("sell", "I bought and sold ETH"),
        ("buy", "我10月买了什么又卖了什么"),
        ("buy", "10月的交易"),
        ("sell", "我10月买了什么"),
        ("buy", "bestseller buyer"),
        ("sell", "我买的币赚了多少"),
    ],
)
def test_a_side_not_named_alone_is_dropped(given: str, said: str) -> None:
    """用户同时说了买和卖、没说方向，或说的是另一边，模型选的方向就不收窄。

    英文要整词才算：「bestseller」「buyer」不算。说明写「你说的话没有单独点这个方向」。
    """
    checked = check_side(given, said)

    assert isinstance(checked, SideDropped)
    assert checked.why == (f"Not narrowed to {given}s: what you said does not name {given}s alone.")


def test_a_side_said_the_time_before_is_kept_when_none_is_said_now() -> None:
    """这一句没说方向，上一句只说了卖（或只说了买），就沿用，中英文各一例。"""
    assert check_side("sell", "那ETH呢", "10月我卖了哪些BTC") == SideUsed(side=Side.SELL)
    assert check_side("buy", "And ETH?", "What did I buy in October?") == SideUsed(side=Side.BUY)


@pytest.mark.parametrize(
    ("given", "now", "before"),
    [
        ("sell", "那ETH呢", "10月我买了哪些BTC"),
        ("sell", "那ETH呢", "10月我买卖了哪些BTC"),
        ("sell", "那ETH呢", "10月我买了又卖了哪些BTC"),
        ("sell", "那ETH买了哪些", "10月我卖了哪些BTC"),
        ("sell", "那ETH呢", None),
    ],
    ids=["the other side", "both together", "both apart", "a side now", "nothing before"],
)
def test_a_side_said_the_time_before_is_not_kept_otherwise(
    given: str, now: str, before: str | None
) -> None:
    """上一句的方向，在五种情况下不沿用：上一句说的是另一边；买卖两边都说了（两种说法）。

    还有两种：这一句已经点了方向；没有上一句。
    """
    assert isinstance(check_side(given, now, before), SideDropped)
