"""这个文件测「资产表认不出一个名字时，让模型从账本清单里挑资产」。
测什么时候才交给模型，交给它什么，以及程序对模型回复的每一道核对。
它存在是为了防挑错。
例如模型挑的代码不在清单里，或原话比模型抄出的字多出别的字，也被收下。
用假模型代替每次调用。名字和清单都是编的，或来自示范账本。
"""

from __future__ import annotations

import json

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing
from ledger_hand.core.ledger_table import table_of
from ledger_hand.extraction.asset_picking import (
    FILLER_WORDS,
    MOST_LISTED,
    PICK_TABLE,
    PickMiss,
    only_filler,
    pick_asset,
    picking_list,
    should_pick,
)
from ledger_hand.extraction.prompts.asset_pick import ASSET_PICK_PROMPT, ListedAsset
from ledger_hand.ledger.demo_book import DEMO_ASSETS
from ledger_hand.ledger.invented_book import INVENTED_ASSETS
from ledger_hand.ports import (
    FinishReason,
    ModelError,
    ModelErrorKind,
    ModelReply,
    ReplyRecord,
    Role,
)
from tests.fakes.scripted_model import ScriptedModel

DEMO = table_of(DEMO_ASSETS)
assert DEMO is not None


def reply(said: str, code: str) -> str:
    """这个函数造一条模型回复，抄出的字是 `said`，挑的代码是 `code`。"""
    return json.dumps({"said": said, "code": code}, ensure_ascii=False)


def picked(word: str, *steps: str | ModelReply | ModelError) -> tuple[str | None, PickMiss | None]:
    """这个函数用假模型为 `word` 挑资产，交回挑中的代码和没挑中的原因。"""
    found = pick_asset(word, DEMO, ScriptedModel(steps))
    return found.code, found.miss


# --- 什么时候交给模型 -------------------------------------------------------


@pytest.mark.parametrize("word", ["微软", "微软的股票", "COCA COLA", "APPLE STOCK", "以太坊经典"])
def test_a_name_the_table_does_not_find_and_cannot_be_a_code_is_handed_over(word: str) -> None:
    """表认不出、又写不成代码的名字，要交给模型，例如「微软」「微软的股票」`COCA COLA`。"""
    assert should_pick(word, DEMO)


@pytest.mark.parametrize(
    "word",
    [
        "TSLA",  # 写得成代码：直接告诉用户账本里没有
        "狗狗币",  # 内置币表认得、账本里没有的币
        "USDT",  # 钱
        "美元",  # 钱
        "Microsoft",  # 账本自己的名字
        "MSFT",  # 账本自己的代码
        "波卡",  # 内置币表借给 DOT 的名字
        "",
        "  ",
    ],
)
def test_a_name_found_money_shielded_or_writable_as_a_code_is_not_handed_over(word: str) -> None:
    """这几种不交给模型：写得成代码的 `TSLA`，钱（`USDT`、「美元」），账本自己的名字和代码。
    内置币表认得而账本没有的「狗狗币」，也不交。
    内置币表借给 DOT 的名字「波卡」，和空串、空格，也不交。
    """
    assert not should_pick(word, DEMO)


def test_with_the_built_in_table_nothing_is_handed_over() -> None:
    """用内置资产表时，「微软」也不交给模型；没有资产格（`None`）时，用账本的表也不交。"""
    assert not should_pick("微软", BUILT_IN_ASSETS)
    assert not should_pick(None, DEMO)


def test_the_list_holds_the_assets_traded_with_their_names_and_kinds_and_no_money() -> None:
    """示范账本的清单里有代码、名字、种类：`MSFT` 股票，`SOL` 加密币，`PEP` 股票。
    没有 `USD`、`USDT` 这样的钱，一共 11 项。
    """
    listing = picking_list(DEMO)

    assert ListedAsset("MSFT", "Microsoft", "stock") in listing
    assert ListedAsset("SOL", "Solana", "crypto") in listing
    assert ListedAsset("PEP", "PepsiCo", "stock") in listing
    assert {asset.code for asset in listing} & {"USD", "USDT"} == set()
    assert len(listing) == 11


def test_the_model_is_handed_the_words_and_the_list_at_temperature_given_and_nothing_else() -> None:
    """问「微软的股票」时，发给模型的第一条是指令，最后一条是「Words: 微软的股票」加清单。
    清单里有 `MSFT | Microsoft | stock`，没有 `USD`。要求的回复格式是 `PICK_TABLE`。
    模型回「微软」和 `MSFT`，挑中 `MSFT`，用的提示词版本是 `asset-pick-1`。
    """
    model = ScriptedModel([reply("微软", "MSFT")])

    found = pick_asset("微软的股票", DEMO, model)

    assert found.code == "MSFT" and found.picked
    (call,) = model.calls
    assert call.reply_schema is PICK_TABLE
    last = call.messages[-1]
    assert last.role is Role.USER
    assert last.content.startswith("Words: 微软的股票\nList:\n")
    assert "MSFT | Microsoft | stock" in last.content
    assert "USD" not in last.content.split("\n")
    assert call.messages[0].content == ASSET_PICK_PROMPT.instructions
    assert found.prompt == "asset-pick-1"


def test_a_list_too_long_is_not_handed_over() -> None:
    """账本有 501 个股票和一个美元现金，超过清单上限 500 项，就不问模型。
    结果没挑中，原因是清单太长。
    """
    many = [
        Asset(
            id="usd", code="USD", name="US dollar", kind=AssetKind.CASH, pricing=Pricing.CAN_PRICE
        )
    ]
    many += [
        Asset(
            id=f"a{number}",
            code=f"A{number}",
            name=f"Company {number}",
            kind=AssetKind.STOCK,
            pricing=Pricing.CANNOT_PRICE,
        )
        for number in range(MOST_LISTED + 1)
    ]
    table = table_of(many)
    assert table is not None
    model = ScriptedModel([])

    found = pick_asset("微软", table, model)

    assert (found.code, found.miss) == (None, PickMiss.LIST_TOO_LONG)
    assert model.calls == []


# --- 对模型回复的核对 ---------------------------------------------------------


def test_a_name_taken_whole() -> None:
    """原话「微软」，模型抄「微软」、代码 `MSFT`，挑中 `MSFT`。"""
    assert picked("微软", reply("微软", "MSFT")) == ("MSFT", None)


def test_a_code_written_in_small_letters_is_taken_in_capitals() -> None:
    """模型回的代码是小写 `msft`，也挑中，写成大写 `MSFT`。"""
    assert picked("微软", reply("微软", "msft")) == ("MSFT", None)


def test_an_english_name_in_the_cells_own_writing_is_taken() -> None:
    """原话是大写的 `COCA COLA`，模型抄成 `Coca Cola`、代码 `KO`，也挑中 `KO`。"""
    assert picked("COCA COLA", reply("Coca Cola", "KO")) == ("KO", None)


def test_the_list_does_not_hold_it() -> None:
    """原话「特斯拉」，模型回代码是空串，表示清单里没有。结果没挑中，原因是清单里没有。"""
    assert picked("特斯拉", reply("特斯拉", "")) == (None, PickMiss.NONE_ON_LIST)


@pytest.mark.parametrize("code", ["TSLA", "USD", "USDT"])
def test_a_code_not_of_the_list_money_among_them_is_not_taken(code: str) -> None:
    """模型回的代码 `TSLA`、`USD`、`USDT` 都不在清单里，钱的代码也算。三种都不收。"""
    assert picked("微软", reply("微软", code)) == (None, PickMiss.CODE_NOT_ON_LIST)


@pytest.mark.parametrize("said", ["苹果", "", "微软公司"])
def test_words_not_in_the_cell_are_not_taken(said: str) -> None:
    """原话「微软」，模型抄出的字是「苹果」、空串、「微软公司」，三种都不收。
    「苹果」「微软公司」不是原话里连着的一段；空串是什么也没抄。
    """
    assert picked("微软", reply(said, "MSFT")) == (None, PickMiss.SAID_NOT_IN_WORDS)


@pytest.mark.parametrize(
    ("word", "said", "code"),
    [
        ("以太坊经典", "以太坊", "ETH"),
        ("比特币ETF", "比特币", "BTC"),
        ("微博", "微", "MSFT"),
        ("微软和英特尔", "微软", "MSFT"),
        ("苹果期货", "苹果", "AAPL"),
        ("可口可乐装瓶公司", "可口可乐", "KO"),
        ("微软的期权", "微软", "MSFT"),
    ],
)
def test_words_left_over_that_are_not_filler_are_not_taken(word: str, said: str, code: str) -> None:
    """原话比模型抄出的字多出了不是陪衬词的字，就不收。共 7 组。
    例如「以太坊经典」抄成「以太坊」，剩「经典」；「微博」抄成「微」，剩「博」。
    """
    assert picked(word, reply(said, code)) == (None, PickMiss.WORDS_LEFT_OVER)


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        json.dumps({"said": "微软"}),
        json.dumps({"said": "微软", "code": "MSFT", "why": "x"}),
        json.dumps({"said": 1, "code": "MSFT"}),
        json.dumps(["微软", "MSFT"]),
    ],
)
def test_a_reply_not_of_the_agreed_shape_is_not_taken(text: str) -> None:
    """模型回复不合约定的形状，就不收：不是 JSON，缺了 `code`，多了 `why`。
    `said` 不是字符串，或整个回复是数组，也一样。五种都算回复读不了。
    """
    assert picked("微软", text) == (None, PickMiss.REPLY_UNREADABLE)


def test_a_reply_cut_off_is_not_taken() -> None:
    """回复因长度限制被截断，内容再对也不收，原因是回复读不了。"""
    record = ReplyRecord(
        model="scripted",
        elapsed_seconds=0.0,
        prompt_tokens=None,
        reply_tokens=None,
        finish=FinishReason.LENGTH_LIMIT,
    )
    cut = ModelReply(text=reply("微软", "MSFT"), record=record)

    assert picked("微软", cut) == (None, PickMiss.REPLY_UNREADABLE)


@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_a_model_that_fails_is_a_miss(kind: ModelErrorKind) -> None:
    """模型调用出错，不管是哪一种出错，都算没挑中，原因是模型出错，也没有调用记录。"""
    found = pick_asset("微软", DEMO, ScriptedModel([ModelError(kind, "failed")]))

    assert (found.code, found.miss, found.calls) == (None, PickMiss.MODEL_FAILED, ())


# --- 陪衬词 -------------------------------------------------------------------


@pytest.mark.parametrize(("word", "why"), FILLER_WORDS)
def test_each_filler_word_alone_twice_and_beside_another_is_filler(word: str, why: str) -> None:
    """陪衬词表里的每个词，单独写、连写两遍、后面跟「的」，都算陪衬词。每个词都附了原因。"""
    assert why
    assert only_filler(word)
    assert only_filler(word + word)
    assert only_filler(f"{word} 的")


@pytest.mark.parametrize(("word", "_why"), FILLER_WORDS)
def test_each_filler_word_left_round_a_name_still_takes_it(word: str, _why: str) -> None:
    """原话是「英特尔」加上陪衬词表里的任何一个词，模型抄「英特尔」、`INTC`，仍然挑中 `INTC`。"""
    assert picked(f"英特尔{word}", reply("英特尔", "INTC")) == ("INTC", None)


@pytest.mark.parametrize("rest", ["", " ", "的股票", "公司", "这只", " SHARES"])
def test_nothing_left_or_only_filler_is_filler(rest: str) -> None:
    """剩下的是空串、空格，或只有「的股票」「公司」「这只」` SHARES`，都算陪衬词。"""
    assert only_filler(rest)


@pytest.mark.parametrize(
    "rest", ["经典", "ETF", "博", "和英特尔", "期权", "期货", "装瓶公司", "A股"]
)
def test_anything_else_left_is_not_filler(rest: str) -> None:
    """剩下的是「经典」`ETF`「博」「和英特尔」「期权」「期货」「装瓶公司」「A股」，都不是陪衬词。"""
    assert not only_filler(rest)


def test_the_invented_book_lists_four_assets_to_pick_from() -> None:
    """编出来的账本（`INVENTED_ASSETS`），清单里按顺序有 `BTC`、`ETH`、`ADA`、`MSFT`。"""
    table = table_of(INVENTED_ASSETS)
    assert table is not None

    assert [asset.code for asset in picking_list(table)] == ["BTC", "ETH", "ADA", "MSFT"]
