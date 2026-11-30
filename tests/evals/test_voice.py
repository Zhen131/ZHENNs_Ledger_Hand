"""这个文件测 voice 考题集（10 句，写的是产品负责人自己记账的写法，是打出来的字，不是语音）。
这套考题当作单独一套读出来，不和别的重复，标准答案守规矩。

没有一句和 debug 集、期末考集、writings 集的句子，或提示词里的例子、冒烟测试句子重复。
整句和它的每个分句，都不出现在任何提示词里，切段提示词也算。
标准答案要过的检查，和 50 句那套（`test_sets`）是同类的。
运行时要用 `--set` 单独选这一套，它的文件用指纹钉死，不许改。
这里只读考题集，不调用任何模型。
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pytest

from evals import run as runner
from evals.cells import tidy_text
from evals.coverage import feature_holds
from evals.gold import DEBUG_SET, FINAL_SET, GoldTrade, Group, Sentence, Split, gold_draft, load_set
from evals.voice import VOICE_SET
from evals.writings import WRITINGS_SET
from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.numbers import NotANumber, Recognised, Unsure, read_number
from ledger_hand.core.timeparse import TimeRecognised, read_time
from ledger_hand.core.trade import OccurredTime, TradeRecord
from ledger_hand.core.validation import DraftProblems, check_draft
from ledger_hand.extraction.prompts.first_examples import FIRST_EXAMPLES
from ledger_hand.extraction.prompts.split import SPLIT_PROMPT
from ledger_hand.extraction.reply_table import Field
from ledger_hand.extraction.split_table import example_split_reply
from ledger_hand.extraction.unit_currency import currencies_in_unit, word_identity
from tests.evals.test_sets import allowed_units
from tests.evals.test_writings import clauses, every_prompt_text
from tests.extraction.scripted_runs import table
from tests.fakes.scripted_model import ScriptedModel
from tests.live.test_live_extraction import PASSAGES as SMOKE_PASSAGES

# 考题集文件的指纹；这套考题永远不改。
VOICE_SHA256 = "884e678672d4fcedc2d36da18e96e7e70261785936b4fc48cd2a3259d2b35196"
VOICE = load_set(VOICE_SET, Split.VOICE)
OTHERS = (
    load_set(DEBUG_SET, Split.DEBUG)
    + load_set(FINAL_SET, Split.FINAL)
    + load_set(WRITINGS_SET, Split.WRITINGS)
)
TRADES = [
    pytest.param(sentence, trade, id=f"{sentence.id}-{at}")
    for sentence in VOICE
    for at, trade in enumerate(sentence.trades)
]
NUMBER_FIELDS = (Field.QUANTITY, Field.PRICE, Field.TOTAL, Field.FEE)


def split_prompt_text() -> str:
    """切段提示词里的每一个字：说明、重问的话、例子和例子的回复。"""
    texts = [SPLIT_PROMPT.instructions, SPLIT_PROMPT.ask_again]
    texts += [example.passage for example in SPLIT_PROMPT.examples]
    texts += [example_split_reply(example) for example in SPLIT_PROMPT.examples]
    return tidy_text("\n".join(texts))


def test_the_set_file_is_the_one_pinned() -> None:
    """考题集文件的 SHA-256 指纹，等于这里钉死的值。"""
    assert hashlib.sha256(VOICE_SET.read_bytes()).hexdigest() == VOICE_SHA256


def test_the_set_is_read_as_the_voice_set_in_its_order() -> None:
    """这套考题读出来都标成 voice 集，句子编号依次是 u01 到 u10。"""
    assert {s.split for s in VOICE} == {Split.VOICE}
    assert [s.id for s in VOICE] == [f"u{number:02d}" for number in range(1, 11)]


def test_scored_sentences_have_gold_trades_and_the_others_none_and_a_kind() -> None:
    """要计分的句子都有标准答案里的买卖；不该记录的句子没有买卖，并写明是哪一类。两种句子都有。"""
    scored = [s for s in VOICE if s.group is Group.SCORED]
    apart = [s for s in VOICE if s.group is Group.NOT_TO_RECORD]

    assert scored and apart
    assert all(s.trades for s in scored)
    assert all(not s.trades and s.kind is not None for s in apart)


def test_ids_and_texts_repeat_no_other_sentence_example_or_smoke_passage() -> None:
    """句子编号和整理过的原话在这套里各不相同，也不和别的三套考题的编号、原话重复。

    原话也不和提示词里的例子、冒烟测试句子重复。
    """
    texts = [tidy_text(s.text) for s in VOICE]
    others = {tidy_text(s.text) for s in OTHERS}
    examples = {tidy_text(example.passage) for example in FIRST_EXAMPLES}
    smoke = {tidy_text(str(param.values[0])) for param in SMOKE_PASSAGES}

    assert len(set(texts)) == len(texts)
    assert len({s.id for s in VOICE}) == len(VOICE)
    assert not {s.id for s in VOICE} & {s.id for s in OTHERS}
    for text in texts:
        assert text not in others
        assert text not in examples
        assert text not in smoke


@pytest.mark.parametrize("sentence", VOICE, ids=lambda s: s.id)
def test_no_sentence_nor_any_of_its_clauses_stands_in_a_prompt(sentence: Sentence) -> None:
    """每一句，整句和它的每个分句，都不出现在任何提示词里，也不出现在切段提示词里。"""
    prompts = every_prompt_text()
    split = split_prompt_text()

    for piece in [tidy_text(sentence.text), *clauses(sentence.text)]:
        assert piece not in prompts, piece
        assert piece not in split, piece


@pytest.mark.parametrize("sentence", VOICE, ids=lambda s: s.id)
def test_every_hand_given_label_is_borne_out(sentence: Sentence) -> None:
    """每一句手工标的写法标签，这句话本身都确实具备。"""
    for feature in sentence.features:
        assert feature_holds(sentence, feature), feature


@pytest.mark.parametrize(("sentence", "trade"), TRADES)
def test_the_check_of_a_draft_finds_missing_exactly_what_the_gold_answer_says(
    sentence: Sentence, trade: GoldTrade
) -> None:
    """把每一笔标准答案当成草稿去做检查，缺什么栏正好和标准答案写的「缺」一致。

    标准答案写了缺哪几栏的，检查报的缺栏相同且没有别的违规；没写缺的，检查通过。
    """
    result = check_draft(gold_draft(trade, sentence.text), BUILT_IN_ASSETS, sentence.now)

    if trade.missing:
        assert isinstance(result, DraftProblems)
        assert result.missing == trade.missing
        assert result.violations == ()
    else:
        assert isinstance(result, TradeRecord), result


@pytest.mark.parametrize(("sentence", "trade"), TRADES)
def test_every_gold_number_is_the_core_reading_of_its_phrase(
    sentence: Sentence, trade: GoldTrade
) -> None:
    """数量、成交价、合计、手续费四栏里，标准答案的数字等于读数字函数对原话的读法。

    原话写了、标准答案的值却是空的，则读数字函数读出「拿不准」或「不是数字」。
    """
    for field in NUMBER_FIELDS:
        cell = trade.cell(field)
        if cell.phrase is None:
            continue
        reading = read_number(cell.phrase, extra_units=allowed_units(trade))
        if cell.value is None:
            assert isinstance(reading, Unsure | NotANumber), (field, reading)
        else:
            assert isinstance(reading, Recognised), (field, reading)
            assert reading.value == cell.value, field


@pytest.mark.parametrize(("sentence", "trade"), TRADES)
def test_every_gold_time_is_the_core_reading_of_its_phrase(
    sentence: Sentence, trade: GoldTrade
) -> None:
    """标准答案的时间等于读时间函数对原话的读法；原话没说时间的那笔不检查。

    原话写了、标准答案的值却是空的，则读时间函数没能读出确定的时间。
    """
    cell = trade.cell(Field.TIME)
    if cell.phrase is None:
        return
    reading = read_time(cell.phrase, sentence.now, sentence.zone)
    if cell.value is None:
        assert not isinstance(reading, TimeRecognised)
    else:
        assert isinstance(reading, TimeRecognised), reading
        assert isinstance(cell.value, OccurredTime)
        assert reading.time == cell.value


@pytest.mark.parametrize(("sentence", "trade"), TRADES)
def test_every_gold_coin_and_currency_is_what_its_phrase_names(
    sentence: Sentence, trade: GoldTrade
) -> None:
    """币、计价币种、手续费币种三栏，标准答案是原话指的那个币。

    平台和看法两栏，标准答案就是原话本身。
    """
    for field in (Field.COIN, Field.PRICE_CURRENCY, Field.FEE_CURRENCY):
        cell = trade.cell(field)
        if cell.phrase is not None:
            assert word_identity(cell.phrase, BUILT_IN_ASSETS) == cell.value, field
    for field in (Field.PLATFORM, Field.OPINION):
        cell = trade.cell(field)
        if cell.phrase is not None:
            assert cell.value == cell.phrase, field


@pytest.mark.parametrize(("sentence", "trade"), TRADES)
def test_a_currency_written_with_a_number_is_in_the_gold_answer(
    sentence: Sentence, trade: GoldTrade
) -> None:
    """成交价、合计或手续费的数字带着币种时，标准答案对应的币种栏要正是这个币种。"""
    for number_field, currency_field in (
        (Field.PRICE, Field.PRICE_CURRENCY),
        (Field.TOTAL, Field.PRICE_CURRENCY),
        (Field.FEE, Field.FEE_CURRENCY),
    ):
        phrase = trade.cell(number_field).phrase
        if phrase is None:
            continue
        reading = read_number(phrase, extra_units=allowed_units(trade))
        if not isinstance(reading, Recognised) or reading.unit is None:
            continue
        named = currencies_in_unit(reading.unit, BUILT_IN_ASSETS, allowed_units(trade))
        if named:
            assert trade.value(currency_field) == named[0].identity, number_field


@pytest.mark.parametrize("sentence", VOICE, ids=lambda s: s.id)
def test_every_gold_phrase_stands_in_the_passage(sentence: Sentence) -> None:
    """标准答案里每一栏写的原话，都真的出现在这句考题里。"""
    for trade in sentence.trades:
        for field, cell in trade.cells.items():
            if cell.phrase is not None:
                assert cell.phrase in sentence.text, field


def test_the_set_needs_its_own_switch_and_cannot_go_with_the_final_exam() -> None:
    """用 `--set voice` 才选到这套考题；同时再加 `--final-exam`，命令行参数不合法，程序退出。"""
    assert runner.set_for(runner._arguments(["--set", "voice"])) == (Split.VOICE, VOICE_SET)
    with pytest.raises(SystemExit):
        runner._arguments(["--set", "voice", "--final-exam"])


def test_a_run_of_the_voice_set_is_named_and_recorded_as_such(tmp_path: Path) -> None:
    """用假模型量 voice 集的 u01，成绩文件名以 `-voice-first.jsonl` 结尾。

    第一行写明考题集是 voice、期末考开关是关、考题集文件是 `evals/sets/voice.json`。
    """
    chosen = runner.Backend(
        model=ScriptedModel([table()]),
        name="scripted",
        fingerprint="a" * 64,
        server_version="0.0.0",
        base_url="http://127.0.0.1:59999",
        parameters={"temperature": 0.0},
    )
    out = io.StringIO()

    status = runner.main(
        ["--set", "voice", "--only", "u01"],
        out=out,
        backend=lambda _: chosen,
        results_dir=tmp_path,
    )

    assert status == 0, out.getvalue()
    (path,) = tmp_path.glob("*.jsonl")
    assert path.name.endswith("-voice-first.jsonl")
    head = path.read_text(encoding="utf-8").splitlines()[0]
    assert '"set": "voice"' in head
    assert '"final_exam_switch": false' in head
    assert '"set_file": "evals/sets/voice.json"' in head
