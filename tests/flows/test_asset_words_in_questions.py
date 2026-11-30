"""这个文件测追问怎么称呼那笔买卖的资产。分两种情况：用账本自己的资产表，和用程序内置的币表。
用账本的表，股票叫 share，币叫 coin，认不出的叫 asset，程序自己的话里不出现「币」字。
模型写的句子把股票或认不出的资产叫成 coin，就不用。用内置的币表，说法照旧。
用的是假模型，话都是编的。
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from ledger_hand.asking.question_text import Fallback, QuestionFacts, write_question
from ledger_hand.asking.templates import template_sentence
from ledger_hand.core.asset_words import (
    LEDGER_CELL_NAMES,
    LEDGER_PROBLEM_WORDS,
    AssetWord,
    cell_name,
    problem_words,
    word_for,
)
from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.followup import AskCell, Cell
from ledger_hand.core.ledger_table import table_of
from ledger_hand.core.validation import Missing, Violation
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.questions import ADD_IN_LEDGER_FIRST
from ledger_hand.flows.recorded import RecordEnding
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_ASSETS, INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import ScriptedModel, Step, scripted_record
from tests.flows.scripted_flow import row, screened, table, worded

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
LEDGER_TABLE = table_of(INVENTED_ASSETS)
assert LEDGER_TABLE is not None

SHARE_NO_FEE = "今天15:30在IBKR买了2股MSFT，410美元一股"
SHARE_NO_FEE_ROW = row(
    side="buy", coin="MSFT", quantity="2股", price="410美元", time="今天15:30", platform="IBKR"
)
COIN_NO_QUANTITY = "今天上午9:40在币安买了BTC，价格94900 USDT，手续费0 USDT"
COIN_NO_QUANTITY_ROW = row(
    side="buy",
    coin="BTC",
    price="94900 USDT",
    fee="0 USDT",
    time="今天上午9:40",
    platform="币安",
)
UNKNOWN = "今天15:30在IBKR买了2股宝洁，150美元一股，手续费1美元"
UNKNOWN_ROW = row(
    side="buy",
    coin="宝洁",
    quantity="2股",
    price="150美元",
    fee="1美元",
    time="今天15:30",
    platform="IBKR",
)


def talk(said: str, rows: Sequence[dict[str, str]], questions: Sequence[Step] = ()) -> Said:
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", said.split("，")[0]))],
        extraction=[table(*rows)],
        questions=questions,
    )
    return say(
        AssistantChat(),
        said,
        model=model,
        ledger=FakeLedger(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
        # 程序自带的公司名表会先认出「宝洁」，这里把它关掉。
        name_table=False,
    )


def asked(said: Said) -> str:
    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING
    return said.reply


# --- 每种资产用哪个词 ---------------------------------------------------------


def test_the_ledgers_table_calls_a_stock_a_share_a_coin_a_coin_and_the_rest_an_asset() -> None:
    """用账本的表：MSFT、msft、Microsoft 称作股票，BTC 和「比特币」称作币。
    认不出的「微软」，和没给名字，称作资产。
    """
    assert word_for(LEDGER_TABLE, "MSFT") is AssetWord.SHARE
    assert word_for(LEDGER_TABLE, "msft") is AssetWord.SHARE
    assert word_for(LEDGER_TABLE, "Microsoft") is AssetWord.SHARE
    assert word_for(LEDGER_TABLE, "BTC") is AssetWord.COIN
    assert word_for(LEDGER_TABLE, "比特币") is AssetWord.COIN
    assert word_for(LEDGER_TABLE, "微软") is AssetWord.ASSET
    assert word_for(LEDGER_TABLE, None) is AssetWord.ASSET


def test_the_built_in_table_has_no_word_of_its_own() -> None:
    """用内置的币表时，BTC 和 MSFT 都没有自己的称呼。"""
    assert word_for(BUILT_IN_ASSETS, "BTC") is None
    assert word_for(BUILT_IN_ASSETS, "MSFT") is None


def test_the_ledgers_table_knows_each_assets_kind_and_the_built_in_one_none() -> None:
    """账本的表里 MSFT 是股票（stock），ADA 是加密币（crypto），USD 没有种类。
    内置的币表一个种类也没有。
    """
    assert LEDGER_TABLE.kind_of("MSFT") == "stock"
    assert LEDGER_TABLE.kind_of("ADA") == "crypto"
    assert LEDGER_TABLE.kind_of("USD") is None
    assert BUILT_IN_ASSETS.kinds == ()


@pytest.mark.parametrize("problem", [*Missing, *Violation])
def test_every_reason_that_says_coin_has_the_ledgers_own_words(
    problem: Missing | Violation,
) -> None:
    """对每一个缺什么、什么不合规矩的原因：用账本的表说出来，不含 coin 和「币」。
    不用账本的表就是原来的话。原话里本来没有 coin 的，也不在账本的改写表里。
    """
    said = problem_words(problem, ledger=True)

    assert "coin" not in said.casefold()
    assert "币" not in said
    assert problem_words(problem, ledger=False) == problem.value
    if "coin" not in problem.value.casefold():
        assert problem not in LEDGER_PROBLEM_WORDS


@pytest.mark.parametrize("cell", list(Cell))
def test_every_cell_name_that_says_coin_has_the_ledgers_own_name(cell: Cell) -> None:
    """对每一个格子：用账本的表，格名里不含 coin。不用就是原名。
    原名里有 coin 的格子，正好是账本表里改了名的那几个。
    """
    assert "coin" not in cell_name(cell, ledger=True)
    assert cell_name(cell, ledger=False) == cell.value
    assert ("coin" in cell.value) == (cell in LEDGER_CELL_NAMES)


@pytest.mark.parametrize("cell", list(Cell))
@pytest.mark.parametrize("word", [AssetWord.SHARE, AssetWord.ASSET])
def test_no_sentence_of_the_program_says_coin_of_a_share_or_an_unknown_asset(
    cell: Cell, word: AssetWord
) -> None:
    """对每个格子和每个原因，用股票或认不出的资产这两种称呼写程序自己的追问句。
    句子里都不含 coin 和「币」。
    """
    problems: list[Missing | Violation] = [*Missing, *Violation]
    for because in problems:
        sentence = template_sentence(AskCell(cell, because), None, "USD", word)

        assert "coin" not in sentence.casefold(), (cell, because, sentence)
        assert "币" not in sentence


def test_a_coin_is_still_asked_about_as_a_coin() -> None:
    """问币的数量时，不给称呼，和称呼给成 coin，程序的句子是同一句：
    「How much of the coin was bought or sold?」。
    """
    sentence = template_sentence(AskCell(Cell.QUANTITY, Missing.TWO_OF_QUANTITY_PRICE_TOTAL), None)
    ledger_s = template_sentence(
        AskCell(Cell.QUANTITY, Missing.TWO_OF_QUANTITY_PRICE_TOTAL), None, "USDT", AssetWord.COIN
    )

    assert sentence == ledger_s == "How much of the coin was bought or sold?"


# --- 整个助手走一遍，用户被问到什么 -----------------------------


def test_a_share_whose_fee_is_missing_is_asked_about_without_coin() -> None:
    """用户说今天 15:30 在 IBKR 买了 2 股 MSFT、410 美元一股，没说手续费。
    应该追问手续费，开头是「[Trade 1 of 1: fee]」，回复里没有 coin 和「币」。
    """
    reply = asked(talk(SHARE_NO_FEE, [SHARE_NO_FEE_ROW]))

    assert reply.startswith("[Trade 1 of 1: fee] What was the fee for this trade?")
    assert "coin" not in reply.casefold()
    assert "币" not in reply


def test_a_coin_whose_quantity_is_missing_may_still_be_called_a_coin() -> None:
    """用户说在币安买了 BTC，成交价 94900 USDT、手续费 0 USDT，没说数量。
    应该追问数量，句子里照旧称作 coin。
    """
    reply = asked(talk(COIN_NO_QUANTITY, [COIN_NO_QUANTITY_ROW]))

    assert reply.startswith("[Trade 1 of 1: quantity] How much of the coin was bought or sold?")


def test_an_asset_not_recognised_is_asked_about_as_an_asset_with_the_ledger_named() -> None:
    """用户说买了 2 股「宝洁」，150 美元一股，账本里没有这个名字。
    应该问是哪个资产，并提醒先去账本添加，回复里没有 coin 和「币」。
    """
    reply = asked(talk(UNKNOWN, [UNKNOWN_ROW]))

    assert reply.startswith(
        "[Trade 1 of 1: asset] The ledger lists no asset by that name; which asset was it?"
    )
    assert ADD_IN_LEDGER_FIRST in reply
    assert "coin" not in reply.casefold()
    assert "币" not in reply


def test_the_facts_handed_to_the_model_name_the_asset_by_its_kind() -> None:
    """问手续费用的资产，交给模型的提示里，交易的资产写成「a share」，没有 coin。
    提示里要问的是「the fee asset」，问题的标签是「[Trade 1 of 1: fee asset]」。
    """
    model = ScriptedModel([worded("What was the fee for these shares?")])
    facts = QuestionFacts(
        trade=1,
        trades=1,
        asked=AskCell(Cell.FEE_COIN, Missing.FEE_COIN),
        known=(("asset", "MSFT"),),
        money="USD",
        asset=AssetWord.SHARE,
    )

    written = write_question(facts, model, LEDGER_TABLE.coins)

    given = model.calls[0].messages[1].content
    assert "Ask for: the fee asset" in given
    assert "Why: the asset or currency the fee was paid in" in given
    assert "The asset traded is called: a share" in given
    assert "coin" not in given.casefold()
    assert written.label == "[Trade 1 of 1: fee asset]"


@pytest.mark.parametrize(
    ("sentence", "word"),
    [
        ("How many coins did you buy?", AssetWord.SHARE),
        ("Which coin did you buy?", AssetWord.ASSET),
        ("Which 币 was the fee paid in?", AssetWord.COIN),
    ],
)
def test_a_models_sentence_with_the_wrong_word_gives_way_to_the_programs(
    sentence: str, word: AssetWord
) -> None:
    """模型的句子用错了称呼：对股票说 coins，对认不出的资产说 coin，第三句带中文的「币」字。
    三句都不用，改用程序自己那句「Which asset was bought or sold in this trade?」。
    """
    model = ScriptedModel([worded(sentence)])
    # 用户那段话里本来就有「币」字，所以只有对资产的称呼是错的。
    facts = QuestionFacts(
        trade=1,
        trades=1,
        asked=AskCell(Cell.COIN, Missing.COIN),
        quoted="狗狗币",
        money="USD",
        asset=word,
    )

    written = write_question(facts, model, LEDGER_TABLE.coins)

    assert written.fallback is Fallback.WRONG_ASSET_WORD
    assert written.sentence == "Which asset was bought or sold in this trade?"


def test_a_models_sentence_may_call_a_coin_a_coin() -> None:
    """问币的数量时，模型写「How much of the coin did you buy?」，可以用，不换成程序的句子。"""
    model = ScriptedModel([worded("How much of the coin did you buy?")])
    facts = QuestionFacts(
        trade=1,
        trades=1,
        asked=AskCell(Cell.QUANTITY, Missing.TWO_OF_QUANTITY_PRICE_TOTAL),
        money="USDT",
        asset=AssetWord.COIN,
    )

    written = write_question(facts, model, LEDGER_TABLE.coins)

    assert written.fallback is None
    assert written.sentence == "How much of the coin did you buy?"


def test_with_the_built_in_table_a_models_coin_stands() -> None:
    """用内置的币表时，模型写「Which coin did you buy?」可以用，标签是「[Trade 1 of 1: coin]」。
    交给模型的提示里原因还是「the coin」。
    """
    model = ScriptedModel([worded("Which coin did you buy?")])
    facts = QuestionFacts(trade=1, trades=1, asked=AskCell(Cell.COIN, Missing.COIN))

    written = write_question(facts, model, BUILT_IN_ASSETS.coins)

    assert written.fallback is None
    assert written.label == "[Trade 1 of 1: coin]"
    assert "Why: the coin" in model.calls[0].messages[1].content


def test_a_share_with_a_question_of_the_models_that_says_coin_is_asked_in_the_programs_words() -> (
    None
):
    """用户说的是股票，模型却把追问写成「What fee did this coin cost?」。
    回复不用这句，改用程序自己的手续费追问。
    """
    reply = asked(
        talk(SHARE_NO_FEE, [SHARE_NO_FEE_ROW], questions=[worded("What fee did this coin cost?")])
    )

    assert reply.startswith("[Trade 1 of 1: fee] What was the fee for this trade?")
