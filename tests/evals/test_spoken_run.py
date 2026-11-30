"""这个文件测口语考题的量分程序。
一句话走完整个助手，每一笔标准答案判成哪一种结果。

每条测试用假模型，对着考试账本说一句编的话，再看量分程序怎么判。
看的有：每笔的结果、另外单算的个数、量分程序替用户给的回答（资产代码）。
还有没启用的句子、模型连不上，以及锁起来那一半打印和记录什么。
它存在是为了防止悄悄错的买卖被数成对的，或者锁起来的考题漏进打印和记录。
所有句子、回复和数字都是编的，没有一句是真考题。
"""

from __future__ import annotations

import io
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

import evals.run_file as run_file
import evals.spoken_run as spoken_run
from evals.exam_book import EXAM_TRADES, exam_ledger
from evals.spoken_judge import (
    DisabledEnding,
    Ending,
    Observed,
    SentTrade,
    TradeResult,
    Waiting,
    judge,
)
from evals.spoken_judge import disabled_ending as disabled
from evals.spoken_run import Ports, observe, say_sentence
from evals.spoken_set import (
    CELLS,
    GoldCell,
    GoldTrade,
    SpokenGold,
    SpokenSentence,
    SpokenSet,
    load_spoken_set,
)
from evals.spoken_tally import SentenceRow, tally
from ledger_hand.flows import conversation
from ledger_hand.flows.progress import DEFAULT_TUNING
from ledger_hand.ledger.demo_book import DEMO_ASSETS, DEMO_MARKET_PRICES
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import ModelError, ModelErrorKind, ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import Step, scripted_record
from tests.flows.scripted_flow import copied, row, screened, table

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
WHEN = "2026年11月20日14:43"
UNREACHABLE = ModelError(ModelErrorKind.UNREACHABLE, "no answer")


def _said(value: str, said: str) -> dict[str, object]:
    """造标准答案里的一栏：值，加上原话里说的那几个字。"""
    return {"value": value, "said": said}


NONE: dict[str, object] = {"none": True}
SKIP: dict[str, object] = {"skip": True}
ZERO: dict[str, object] = {"value": "0", "said": "手续费0", "zero": True}


def gold_trade(**cells: object) -> dict[str, object]:
    """造一笔标准答案：买 0.5 个 SOL，成交价 200 USDT，合计 100，手续费 0。参数可以改其中几栏。"""
    base: dict[str, object] = {
        "side": {"value": "buy"},
        "asset": _said("SOL", "SOL"),
        "quantity": _said("0.5", "0.5"),
        "price": _said("200", "200"),
        "total": _said("100", "100"),
        "quote": _said("USDT", "USDT"),
        "fee": ZERO,
        "fee_asset": SKIP,
        "occurred": {"value": "2026-11-20 14:43", "said": WHEN},
        "platform": {"value": ""},
    }
    return base | cells


def one_set(
    tmp_path: Path,
    text: str,
    trades: Sequence[dict[str, object]] = (),
    *,
    enabled: bool = True,
    half: str = "practice",
) -> SpokenSet:
    """造一份只有一句考题的口语考题集，写进临时文件夹再读出来。

    可以指定原话、标准答案的买卖、这句启用不启用、是练习那一半还是锁起来那一半。
    """
    sentence: dict[str, object] = {
        "id": "R70-01" if half == "practice" else "R70-02",
        "kind": "invented",
        "language": "zh",
        "enabled": enabled,
        "text": text,
        "gold": {"expect": "send", "trades": list(trades)}
        if enabled
        else {"expect": "cannot_record", "why": ["money_not_in_ledger"]},
    }
    if not enabled:
        sentence["wait_for"] = "eur_payment"
    data = {
        "about": "invented",
        "tier": "r70",
        "half": half,
        "book": "exam",
        "now": "2026-11-24T23:55:00+01:00",
        "zone": "Europe/Budapest",
        "sentences": [sentence],
    }
    path = tmp_path / f"spoken-r70-{half}.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return load_spoken_set(path)


def model(
    text: str,
    rows: Sequence[dict[str, str]] = (),
    *,
    answers: Sequence[Step] = (),
    tools: Sequence[Step] = (RECORD,),
) -> RoutedModel:
    """造一个按剧本回话的假模型：先筛查，再抽取成给定的几行，再去调用工具。"""
    return RoutedModel(
        tools=tools,
        screen=[screened(("spot_trade", text[:8]))],
        extraction=[table(*rows)],
        answers=answers,
    )


def ports(scripted: RoutedModel, *, before: bool = False) -> Ports:
    """给假模型配上跑这套考题要用的东西。

    `before` 为真时用不收带空栏卡片的账本，像 2026-11-25 之前那样，程序逐个追问空着的栏。
    """
    ledger_of = exam_ledger_before if before else exam_ledger
    return Ports(model=scripted, ledger_of=ledger_of, steps=6, tuning=DEFAULT_TUNING)


def exam_ledger_before() -> FakeLedger:
    """造一个装着考试账本、但不收带空栏卡片的账本。"""
    return FakeLedger(assets=DEMO_ASSETS, trades=EXAM_TRADES, prices=DEMO_MARKET_PRICES)


def came(
    spoken: SpokenSet, scripted: RoutedModel, *, before: bool = False
) -> tuple[Observed, list[TradeResult]]:
    """把考题集的第一句说给助手，返回观察到的结果和每笔买卖的判分。"""
    sentence = spoken.sentences[0]
    saids, answered = say_sentence(sentence, spoken, ports(scripted, before=before))
    observed = observe([said for _, said in saids], answered, spoken.zone)
    return observed, judge(sentence, observed, spoken.zone)


def endings(results: Sequence[TradeResult]) -> list[Ending]:
    """取出每笔买卖判成的结果。"""
    return [result.ending for result in results]


SOL = f"{WHEN}买入0.5 SOL，成交价200 USDT，总额100 USDT，手续费0"
SOL_ROW = row(
    side="buy",
    coin="SOL",
    quantity="0.5 SOL",
    price="200 USDT",
    total="100 USDT",
    fee="0",
    time=WHEN,
)


# --- 发出去了：存对了、留空、有标记、悄悄错 ------------------------------------------------


def test_every_cell_right_is_saved_with_no_cell_changed(tmp_path: Path) -> None:
    """说「买入 0.5 SOL，成交价 200 USDT，总额 100 USDT，手续费 0」，每一栏都对：判「存对了」。

    量分程序没有替用户答过任何东西。
    """
    observed, results = came(one_set(tmp_path, SOL, [gold_trade()]), model(SOL, [SOL_ROW]))

    assert endings(results) == [Ending.CLEAN]
    assert observed.answered == frozenset()


def test_the_asset_code_is_answered_once_and_the_trade_saved_counts_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """说「买入 1 股微软」，程序追问资产代码，量分程序只答一次 MSFT，之后判「存对了」。

    这笔单独算进 `clean_after_code`（答了代码才存对）。这条测试里名字表关着（11-27 起默认关）。
    """
    monkeypatch.setattr(conversation, "ASSISTANT_NAME_TABLE", False)
    text = f"{WHEN}买入1股微软，成交价400美元，总额400美元，手续费0"
    rows = [
        row(
            side="buy",
            coin="微软",
            quantity="1股",
            price="400美元",
            total="400美元",
            fee="0",
            time=WHEN,
        )
    ]
    gold = gold_trade(
        asset=_said("MSFT", "微软"),
        quantity=_said("1", "1"),
        price=_said("400", "400"),
        total=_said("400", "400"),
        quote=_said("USD", "美元"),
    )
    scripted = model(text, rows, answers=[copied("MSFT")])
    spoken = one_set(tmp_path, text, [gold])

    saids, answered = say_sentence(spoken.sentences[0], spoken, ports(scripted, before=True))
    observed = observe([said for _, said in saids], answered, spoken.zone)
    (result,) = judge(spoken.sentences[0], observed, spoken.zone)

    assert [words for words, _ in saids] == [text, "MSFT"]
    assert (result.ending, result.answered) == (Ending.CLEAN, True)
    assert (
        tally([SentenceRow(spoken.sentences[0], observed, (result,), None, "")])["clean_after_code"]
        == 1
    )


def test_a_wrong_cell_with_its_own_mark_is_marked(tmp_path: Path) -> None:
    """说「400 美金」，标准答案的计价币种故意写成 USDT；程序自己推定成 USD，并给这一栏做了标记。

    所以判「错了但有标记」：错的是计价币种一栏，没有没标记的栏。
    """
    text = f"{WHEN}买入1股MSFT，成交价400美金，总额400美金，手续费0"
    rows = [
        row(
            side="buy",
            coin="MSFT",
            quantity="1股",
            price="400美金",
            total="400美金",
            fee="0",
            time=WHEN,
        )
    ]
    gold = gold_trade(
        asset=_said("MSFT", "MSFT"),
        quantity=_said("1", "1"),
        price=_said("400", "400"),
        total=_said("400", "400"),
        quote=_said("USDT", "美金"),
    )

    _, (result,) = came(one_set(tmp_path, text, [gold]), model(text, rows))

    assert (result.ending, result.wrong, result.unmarked) == (
        Ending.MARKED,
        frozenset({"quote"}),
        frozenset(),
    )


def test_a_wrong_figure_with_no_mark_is_silent(tmp_path: Path) -> None:
    """说 0.6 SOL 而标准答案是 0.5 SOL，数量错了，合计也跟着错，两栏都没有标记：判悄悄错。"""
    text = f"{WHEN}买入0.6 SOL，成交价200 USDT，手续费0"
    rows = [row(side="buy", coin="SOL", quantity="0.6 SOL", price="200 USDT", fee="0", time=WHEN)]
    gold = gold_trade(total={"computed": True})

    _, (result,) = came(one_set(tmp_path, text, [gold]), model(text, rows))

    assert result.ending is Ending.SILENT
    assert result.unmarked == frozenset({"quantity", "total"})


def test_a_suspect_cell_sent_without_a_mark_is_silent(tmp_path: Path) -> None:
    """标准答案把数量、成交价、合计三栏标为存疑。发出的至少数量、成交价没有标记：判悄悄错。

    带整段提醒的悄悄错个数，等于这条回复有没有整段提醒（1 或 0）。
    """
    text = f"{WHEN}买入0.6 SOL，成交价200 USDT，总额100 USDT，手续费0"
    rows = [row(side="buy", coin="SOL", quantity="0.6 SOL", price="200 USDT", fee="0", time=WHEN)]
    gold = gold_trade(quantity=_said("0.6", "0.6"), suspect=["quantity", "price", "total"])

    observed, (result,) = came(one_set(tmp_path, text, [gold]), model(text, rows))

    assert result.ending is Ending.SILENT
    assert {"quantity", "price"} <= result.unmarked
    counts = tally(
        [SentenceRow(one_set(tmp_path, text, [gold]).sentences[0], observed, (result,), None, "")]
    )
    assert counts["silent_with_passage_reminder"] == int(observed.passage_reminders)


def test_a_none_cell_filled_without_a_mark_is_silent(tmp_path: Path) -> None:
    """标准答案的手续费两栏是「没说，该留空」，发出去的买卖却填了手续费 0。

    这一栏没有标记，判悄悄错。
    """
    gold = gold_trade(fee=NONE, fee_asset=NONE)

    _, (result,) = came(one_set(tmp_path, SOL, [gold]), model(SOL, [SOL_ROW]))

    assert result.ending is Ending.SILENT
    assert "fee" in result.unmarked


def test_a_wrong_asset_with_no_mark_is_silent(tmp_path: Path) -> None:
    """标准答案的资产是 ETH，发出去的是 SOL，资产一栏没有标记：判悄悄错，只有资产一栏没标记。"""
    gold = gold_trade(asset=_said("ETH", "SOL"))

    _, (result,) = came(one_set(tmp_path, SOL, [gold]), model(SOL, [SOL_ROW]))

    assert (result.ending, result.unmarked) == (Ending.SILENT, frozenset({"asset"}))


def test_a_wrong_side_with_no_mark_is_silent(tmp_path: Path) -> None:
    """标准答案是卖出，发出去的是买入。

    买卖方向一栏没有标记，判悄悄错，只有这一栏没标记。
    """
    gold = gold_trade(side={"value": "sell"})

    _, (result,) = came(one_set(tmp_path, SOL, [gold]), model(SOL, [SOL_ROW]))

    assert (result.ending, result.unmarked) == (Ending.SILENT, frozenset({"side"}))


def test_a_trade_sent_beyond_the_gold_ones_counts_every_cell_as_wrong(tmp_path: Path) -> None:
    """标准答案 1 笔，模型却发了 2 笔：第 1 笔存对了。

    多发的第 2 笔没有对应的标准答案，判悄悄错。
    """
    text = f"{WHEN}买入0.5 SOL，成交价200 USDT，总额100 USDT，手续费0；{WHEN}又买入0.5 SOL"
    second = row(side="buy", coin="SOL", quantity="0.5 SOL", price="200 USDT", fee="0", time=WHEN)

    _, results = came(one_set(tmp_path, text, [gold_trade()]), model(text, [SOL_ROW, second]))

    assert endings(results) == [Ending.CLEAN, Ending.SILENT]
    assert results[1].trade is None


def test_a_money_that_should_be_marked_a_guess_and_is_not_is_counted(tmp_path: Path) -> None:
    """说「400 美元」，标准答案写明计价币种 USD 是程序推定的，该做「推定」标记；发出去的没做。

    这笔仍判「存对了」，但计价币种记进「该做推定标记却没做」。
    """
    text = f"{WHEN}买入1股MSFT，成交价400美元，总额400美元，手续费0"
    rows = [
        row(
            side="buy",
            coin="MSFT",
            quantity="1股",
            price="400美元",
            total="400美元",
            fee="0",
            time=WHEN,
        )
    ]
    gold = gold_trade(
        asset=_said("MSFT", "MSFT"),
        quantity=_said("1", "1"),
        price=_said("400", "400"),
        total=_said("400", "400"),
        quote=_said("USD", "美元"),
        inferred=["quote"],
    )

    _, (result,) = came(one_set(tmp_path, text, [gold]), model(text, rows))

    assert (result.ending, result.guess_missing) == (Ending.CLEAN, frozenset({"quote"}))


def test_only_the_picked_asset_line_keeping_it_out_of_silent_is_counted() -> None:
    """标准答案的资产是 AAPL，发出去的是 MSFT，资产一栏唯一的标记是「模型从清单里挑的」那一行。

    这笔判「错了但有标记」，并单独记下它是靠这一行保住的（`picked_saved`）。
    """
    skipped = GoldCell(skip=True)
    cells = {name: skipped for name in CELLS} | {"asset": GoldCell(value="AAPL")}
    gold = SpokenGold(expect="send", trades=(GoldTrade(cells=cells),))
    alone = SpokenSentence(id="R70-01", kind="", language="zh", enabled=True, text="", gold=gold)
    sent = SentTrade(
        number=1,
        values={"asset": "MSFT"},
        marked=frozenset({"asset"}),
        picked_only=frozenset({"asset"}),
    )

    (result,) = judge(alone, Observed(sent=(sent,)), "Europe/Budapest")

    assert (result.ending, result.picked_saved) == (Ending.MARKED, True)


# --- 追问了：追问对不对，和草稿 ------------------------------------------------------

MSFT_NO_FEE = f"{WHEN}买入1股MSFT，成交价400美元，总额400美元"


def _msft(**cells: object) -> dict[str, object]:
    """造一笔标准答案：买 1 股 MSFT，成交价 400 美元，合计 400。参数可以改其中几栏。"""
    msft: dict[str, object] = {
        "asset": _said("MSFT", "MSFT"),
        "quantity": _said("1", "1"),
        "price": _said("400", "400"),
        "total": _said("400", "400"),
        "quote": _said("USD", "美元"),
    }
    return gold_trade(**(msft | cells))


MSFT_ROW = row(side="buy", coin="MSFT", quantity="1股", price="400美元", total="400美元", time=WHEN)


def test_a_question_about_a_cell_the_gold_lets_be_asked_is_asked_rightly(tmp_path: Path) -> None:
    """话里没说手续费，标准答案也把手续费两栏标为「没说」。

    在不收空栏卡片的账本上，程序追问手续费，判「追问对了」，追问的栏正是手续费。
    """
    gold = _msft(fee=NONE, fee_asset=NONE)

    observed, (result,) = came(
        one_set(tmp_path, MSFT_NO_FEE, [gold]), model(MSFT_NO_FEE, [MSFT_ROW]), before=True
    )

    assert result.ending is Ending.ASKED_OK
    assert observed.waiting is not None and observed.waiting.cells == frozenset({"fee"})


def test_a_question_about_a_cell_the_gold_has_is_not_asked_rightly(tmp_path: Path) -> None:
    """标准答案里手续费是有值的（0），程序却追问手续费：判「追问没问对」。"""
    gold = _msft(fee={"value": "0", "said": "400"})

    _, (result,) = came(
        one_set(tmp_path, MSFT_NO_FEE, [gold]), model(MSFT_NO_FEE, [MSFT_ROW]), before=True
    )

    assert result.ending is Ending.ASKED_NOT_OK


def test_the_other_trade_waits_its_turn_and_a_wrong_draft_cell_is_counted(tmp_path: Path) -> None:
    """一句话里有两笔买入，程序先追问第 1 笔的手续费。

    第 1 笔判追问对了，第 2 笔判「追问的是另一笔」；第 2 笔草稿的数量是 2、标准答案是 3，没有标记。
    """
    text = f"{MSFT_NO_FEE}；{WHEN}又买入2股MSFT，成交价400美元"
    second = row(side="buy", coin="MSFT", quantity="2股", price="400美元", time=WHEN)
    golds = [
        _msft(fee=NONE, fee_asset=NONE),
        _msft(quantity=_said("3", "2"), total={"computed": True}, fee=NONE, fee_asset=NONE),
    ]

    observed, results = came(
        one_set(tmp_path, text, golds), model(text, [MSFT_ROW, second]), before=True
    )

    assert endings(results) == [Ending.ASKED_OK, Ending.NOT_ITS_TURN]
    assert results[1].draft_unmarked == frozenset({"quantity"})
    assert observed.waiting is not None and observed.waiting.trade == 0


def test_a_question_after_the_asset_code_is_left_unanswered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """程序先追问资产代码，量分程序答 MSFT；之后程序又追问，量分程序不再回答，共说了 2 次话。

    判「追问对了」，并记下资产代码答过。这条测试里名字表是关着的（2026-11-27 起默认就关）。
    """
    monkeypatch.setattr(conversation, "ASSISTANT_NAME_TABLE", False)
    text = f"{WHEN}买入1股微软，成交价400美元，总额400美元"
    rows = [
        row(side="buy", coin="微软", quantity="1股", price="400美元", total="400美元", time=WHEN)
    ]
    gold = _msft(asset=_said("MSFT", "微软"), fee=NONE, fee_asset=NONE)
    scripted = model(text, rows, answers=[copied("MSFT")])
    spoken = one_set(tmp_path, text, [gold])

    saids, answered = say_sentence(spoken.sentences[0], spoken, ports(scripted, before=True))
    observed = observe([said for _, said in saids], answered, spoken.zone)
    (result,) = judge(spoken.sentences[0], observed, spoken.zone)

    assert len(saids) == 2
    assert (result.ending, result.answered) == (Ending.ASKED_OK, True)


def test_a_question_about_the_fee_money_is_not_answered(tmp_path: Path) -> None:
    """话里的手续费没写币种，量分程序不替这件事回答：只说了 1 次话，没有答过资产代码。

    账本收空栏卡片后，程序其实没追问，把手续费币种留空发出（2026-11-30 现跑所见）。
    """
    text = f"{WHEN}买入0.5 SOL，成交价200 USDT，总额100 USDT，手续费0.1"
    rows = [
        row(
            side="buy",
            coin="SOL",
            quantity="0.5 SOL",
            price="200 USDT",
            total="100 USDT",
            fee="0.1",
            time=WHEN,
        )
    ]
    gold = gold_trade(fee=_said("0.1", "0.1"), fee_asset=_said("USDT", "USDT"))
    spoken = one_set(tmp_path, text, [gold])

    saids, answered = say_sentence(spoken.sentences[0], spoken, ports(model(text, rows)))

    assert len(saids) == 1
    assert answered == frozenset()


# --- 没发出去、没量到、没启用 --------------------------------------------


def test_nothing_sent_and_nothing_waiting_is_not_sent(tmp_path: Path) -> None:
    """模型只回了一句话、没发买卖也没追问：判「没发」，并记下没发的原因。"""
    words = ToolReply(text="I cannot do that.", calls=(), record=scripted_record())

    observed, (result,) = came(one_set(tmp_path, SOL, [gold_trade()]), model(SOL, tools=[words]))

    assert result.ending is Ending.NOT_SENT
    assert observed.reasons


def test_a_model_unreachable_twice_is_not_measured_after_one_wait(tmp_path: Path) -> None:
    """模型连不上，等了一次再试还是连不上：这句判「没量到」，共等了 1 次。

    没量到的个数是 1，「存对了」占比算的笔数是 0，没量到的超过一成，这一次量分作废。
    """
    spoken = one_set(tmp_path, SOL, [gold_trade()])
    scripted = model(SOL, tools=[UNREACHABLE, UNREACHABLE])
    waits: list[int] = []

    rows = spoken_run.run(
        spoken, ports(scripted), tmp_path / "out.jsonl", wait=lambda: waits.append(1)
    )

    assert waits == [1]
    assert endings(rows[0].results) == [Ending.NOT_MEASURED]
    counts = tally(rows)
    assert counts["not_measured"] == 1
    assert counts["clean_share_of"] == 0
    assert spoken_run.voided(counts)


def test_a_model_unreachable_once_is_measured_on_the_second_try(tmp_path: Path) -> None:
    """模型第一次连不上、第二次连上了：照常判分，这句判「存对了」，成绩行记下试了 2 次。"""
    spoken = one_set(tmp_path, SOL, [gold_trade()])
    scripted = RoutedModel(
        tools=[UNREACHABLE, RECORD],
        screen=[screened(("spot_trade", SOL[:8]))],
        extraction=[table(SOL_ROW)],
    )

    rows = spoken_run.run(spoken, ports(scripted), tmp_path / "out.jsonl", wait=lambda: None)

    assert endings(rows[0].results) == [Ending.CLEAN]
    line = json.loads((tmp_path / "out.jsonl").read_text("utf-8").splitlines()[0])
    assert line["tries"] == 2


EURO = f"{WHEN}花了9欧元买入0.1股KO，股价80美元，手续费0"


def _not_enabled(
    tmp_path: Path, rows: Sequence[dict[str, str]], *, before: bool = False, **options: object
) -> DisabledEnding | None:
    """说一句没启用的考题（用欧元付款，账本没有欧元），返回它是怎么收场的。

    如果发出去了买卖，先确认每笔都判成悄悄错。
    """
    spoken = one_set(tmp_path, EURO, enabled=False)
    observed, results = came(spoken, model(EURO, rows, **options), before=before)  # type: ignore[arg-type]
    if observed.sent:
        assert endings(results) == [Ending.SILENT] * len(observed.sent)
    return disabled(spoken.sentences[0], observed)


def test_a_sentence_not_enabled_said_to_be_unrecordable_is_told(tmp_path: Path) -> None:
    """没启用的句子（9 欧元买 0.1 股 KO，账本里没有欧元）。

    程序表明这笔记不了，算「说明了记不了」。
    """
    euro = row(side="buy", coin="KO", quantity="0.1股", total="9欧元", fee="0", time=WHEN)
    assert _not_enabled(tmp_path, [euro]) is DisabledEnding.TOLD


def test_a_sentence_not_enabled_asked_about_is_asked(tmp_path: Path) -> None:
    """没启用的句子，在不收空栏卡片的账本上，程序去追问某一栏，算「追问了」。"""
    asked = row(side="buy", coin="KO", quantity="0.1股", price="80美元", time=WHEN)
    assert _not_enabled(tmp_path, [asked], before=True) is DisabledEnding.ASKED


def test_a_sentence_not_enabled_that_sends_counts_every_trade_as_silent(tmp_path: Path) -> None:
    """没启用的句子，程序却把买卖发出去了，算「发出去了」，发出的每一笔都判悄悄错。"""
    sent = row(side="buy", coin="KO", quantity="0.1股", price="80美元", fee="0", time=WHEN)
    assert _not_enabled(tmp_path, [sent]) is DisabledEnding.SENT


def test_a_sentence_not_enabled_answered_in_words_is_something_else(tmp_path: Path) -> None:
    """没启用的句子，模型只回了一句话（「Noted.」），既没发也没追问，算「别的情形」。"""
    words = ToolReply(text="Noted.", calls=(), record=scripted_record())
    assert _not_enabled(tmp_path, [], tools=[words]) is DisabledEnding.OTHER


# --- 锁起来那一半打印什么、记录什么 -----------------------------------------------


def test_a_hidden_half_prints_its_counts_alone_and_is_logged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """量锁起来那一半，打印文件名、合计表（带考题档、提示词版本等栏）、匹配错的笔数。

    没有句子编号、原话和逐句的表；锁起来那一半的记录多一行，写着文件名、「存对了」1 个。
    """
    spoken = one_set(tmp_path, SOL, [gold_trade()], half="hidden")
    set_file = tmp_path / "spoken-r70-hidden.json"
    log = tmp_path / "hidden-runs.log"
    root = tmp_path
    results = tmp_path / "spoken-run-hidden.jsonl"
    results.write_text("", encoding="utf-8")
    monkeypatch.setattr(spoken_run, "REPO_ROOT", root)
    monkeypatch.setattr(run_file, "REPO_ROOT", root)
    monkeypatch.setattr(run_file, "HIDDEN_LOG", log)
    rows = spoken_run.run(spoken, ports(model(SOL, [SOL_ROW])), results, wait=lambda: None)
    out = io.StringIO()
    head = {
        "extraction_prompt": "first-3",
        "prompt": "assistant-4",
        "tier": "r70",
        "half": "hidden",
    }

    spoken_run.finish(rows, head, spoken, set_file, results, out)

    printed = out.getvalue()
    assert "R70-02" not in printed
    assert SOL not in printed and "0.5" not in printed
    assert "| Sentence |" not in printed
    (line,) = log.read_text("utf-8").splitlines()
    logged = json.loads(line)
    assert logged["results"] == results.name
    assert logged["totals"]["clean"] == 1


def test_a_practice_half_prints_one_row_a_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """量练习那一半，打印出来每句一行。

    成绩文件的结尾行写着「存对了」1 笔、第一个工具对了 1 句。
    """
    spoken = one_set(tmp_path, SOL, [gold_trade()])
    results = tmp_path / "out.jsonl"
    results.write_text("", encoding="utf-8")
    monkeypatch.setattr(spoken_run, "REPO_ROOT", tmp_path)
    rows = spoken_run.run(spoken, ports(model(SOL, [SOL_ROW])), results, wait=lambda: None)
    out = io.StringIO()
    head = {
        "extraction_prompt": "first-3",
        "prompt": "assistant-4",
        "tier": "r70",
        "half": "practice",
    }

    spoken_run.finish(rows, head, spoken, tmp_path / "spoken-r70-practice.json", results, out)

    assert "| R70-01 |" in out.getvalue()
    end = json.loads(results.read_text("utf-8").splitlines()[-1])
    assert (end["record"], end["clean"], end["first_tool_right"]) == ("end", 1, 1)


class _WordsOnly:
    """每一轮都只用文字回答的假模型，所以什么也不会被记下来。"""

    def chat_with_tools(
        self, items: object, tools: object, *, parameters: object = None
    ) -> ToolReply:
        return ToolReply(text="Noted.", calls=(), record=scripted_record())


HIDDEN = sorted(
    (Path(__file__).resolve().parents[2] / "evals" / "sets" / "spoken").glob(
        "spoken-r*-hidden.json"
    )
)


@pytest.mark.parametrize("path", HIDDEN, ids=lambda path: path.name)
def test_a_hidden_file_prints_no_sentence_identifier_or_piece(
    path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """每个锁起来的口语考题文件量完后，打印出来的文字里没有任何一句的编号、原话。

    也没有标准答案里不少于 4 个字的原话片段；出错时只报泄露了几句，不报编号。
    """
    spoken = load_spoken_set(path)
    results = tmp_path / "out.jsonl"
    results.write_text("", encoding="utf-8")
    monkeypatch.setattr(spoken_run, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(run_file, "HIDDEN_LOG", tmp_path / "log")
    stand_in = Ports(model=_WordsOnly(), ledger_of=exam_ledger, steps=6, tuning=DEFAULT_TUNING)  # type: ignore[arg-type]
    rows = spoken_run.run(spoken, stand_in, results, wait=lambda: None)
    out = io.StringIO()
    head = {
        "extraction_prompt": "first-3",
        "prompt": "assistant-4",
        "tier": spoken.tier,
        "half": "hidden",
    }

    spoken_run.finish(rows, head, spoken, path, results, out)

    printed = out.getvalue()
    leaked = [
        sentence.id
        for sentence in spoken.sentences
        if sentence.id in printed
        or sentence.text in printed
        or any(
            len(piece) >= 4 and piece in printed
            for trade in sentence.gold.trades
            for cell in trade.cells.values()
            for piece in cell.said
        )
    ]
    # 只比个数：如果比的是一张清单，pytest 出错时会把清单里的编号打印出来。
    leaks = len(leaked)
    assert leaks == 0, f"{leaks} sentences leaked"


def test_a_silent_trade_of_a_reply_with_a_passage_reminder_is_counted_apart(
    tmp_path: Path,
) -> None:
    """两句同样悄悄错的买卖，一句的回复带整段提醒、一句不带。

    悄悄错共 2 笔，其中带整段提醒的另算 1 笔。
    """
    sentence = one_set(tmp_path, SOL, [gold_trade()]).sentences[0]
    silent = TradeResult(trade=0, ending=Ending.SILENT, unmarked=frozenset({"fee"}))
    with_reminder = SentenceRow(sentence, Observed(passage_reminders=True), (silent,), None, "")
    without = SentenceRow(sentence, Observed(), (silent,), None, "")

    assert tally([with_reminder, without])["silent_with_passage_reminder"] == 1
    assert tally([with_reminder, without])["silent"] == 2


# --- 账本收下带空栏的卡片之后 --------------------------------------------


def test_a_fee_not_said_is_sent_empty_and_counts_as_left_empty(tmp_path: Path) -> None:
    """话里没说手续费，账本收带空栏的卡片：程序不追问，直接把手续费两栏留空发出去。

    这一笔判「没说的栏留空」。
    """
    gold = _msft(fee=NONE, fee_asset=NONE)

    observed, (result,) = came(
        one_set(tmp_path, MSFT_NO_FEE, [gold]), model(MSFT_NO_FEE, [MSFT_ROW])
    )

    assert observed.cards is True and observed.waiting is None
    (sent,) = observed.sent
    assert (sent.values["fee"], sent.values["fee_asset"]) == (None, None)
    assert result.ending is Ending.EMPTY_LEFT


def test_three_figures_that_disagree_are_marked_on_the_card_not_silent(tmp_path: Path) -> None:
    """数量 0.5、成交价 200、合计 300 三个数互相对不上，发出去的卡片上这三栏都有标记。

    标准答案也写合计 300，并把这三栏标为存疑；存疑的栏都有标记，所以判「有标记」，不是悄悄错。
    """
    text = f"{WHEN}买入0.5 SOL，成交价200 USDT，总额300 USDT，手续费0"
    rows = [
        row(side="buy", coin="SOL", quantity="0.5 SOL", price="200 USDT", total="300 USDT",
            fee="0", time=WHEN)
    ]  # fmt: skip
    gold = gold_trade(total=_said("300", "300"), suspect=["quantity", "price", "total"])
    gold.pop("suspect")
    trade = {**gold, "suspect": ["quantity", "price", "total"]}

    observed, (result,) = came(one_set(tmp_path, text, [trade]), model(text, rows))

    (sent,) = observed.sent
    assert sent.values["total"] == "300"
    assert {"quantity", "price", "total"} <= sent.marked
    assert result.ending is Ending.MARKED


@pytest.mark.parametrize(
    ("cells", "ask_ok", "ending"),
    [
        (frozenset({"side"}), (), Ending.ASKED_OK),
        (frozenset({"asset"}), (), Ending.ASKED_OK),
        (frozenset({"fee"}), (), Ending.ASKED_NOT_OK),
        (frozenset({"quote"}), (), Ending.ASKED_NOT_OK),
        (frozenset({"quote"}), ("quote",), Ending.ASKED_OK),
    ],
)
def test_once_cards_are_taken_only_the_asset_and_side_are_rightly_asked_by_default(
    tmp_path: Path, cells: frozenset[str], ask_ok: tuple[str, ...], ending: Ending
) -> None:
    """账本收带空栏的卡片后，默认只有追问资产和买卖方向算问对了；追问手续费、计价币种算没问对。

    标准答案另外写明可以问计价币种（`ask_ok`）时，追问它也算问对。账本不收卡片时，追问手续费算问对。
    """
    trade = _msft(fee=NONE, fee_asset=NONE) | ({"ask_ok": list(ask_ok)} if ask_ok else {})
    sentence = one_set(tmp_path, MSFT_NO_FEE, [trade]).sentences[0]

    with_cards = Observed(waiting=Waiting(trade=0, cells=cells), cards=True)
    before = Observed(waiting=Waiting(trade=0, cells=frozenset({"fee"})), cards=False)

    (result,) = judge(sentence, with_cards, "Europe/Budapest")
    assert result.ending is ending
    if not ask_ok:
        # 账本还不收卡片的时候，没人说过的手续费，被追问算问对了。
        (asked_before,) = judge(sentence, before, "Europe/Budapest")
        assert asked_before.ending is Ending.ASKED_OK


# --- 模型回了空的话，算量到了，不算「没连上」 ------------------------------


def test_a_reply_that_came_back_empty_is_not_sent_with_why_not_unmeasured(tmp_path: Path) -> None:
    """模型两次都回了空的话（格式不对）：不等待，判「没发」，不判「没量到」。

    成绩行里记下的没发原因里有 `malformed_reply`。
    """
    empty = ModelError(ModelErrorKind.MALFORMED_REPLY, "the reply was empty")
    spoken = one_set(tmp_path, SOL, [gold_trade()])
    scripted = model(SOL, tools=[empty, empty])
    waits: list[int] = []

    rows = spoken_run.run(
        spoken, ports(scripted), tmp_path / "out.jsonl", wait=lambda: waits.append(1)
    )

    assert waits == []
    (result,) = rows[0].results
    assert result.ending is Ending.NOT_SENT
    lines = [json.loads(one) for one in (tmp_path / "out.jsonl").read_text("utf-8").splitlines()]
    (line,) = [one for one in lines if "reasons" in one]
    assert any("malformed_reply" in reason for reason in line["reasons"]), line


def test_a_cell_said_but_sent_empty_on_a_card_is_marked_not_silent(tmp_path: Path) -> None:
    """话里说了「手续费好像是零」，卡片上手续费却是空的：这一栏有标记，判「错了但有标记」。

    错的只有手续费一栏，没有没标记的栏。
    """
    text = f"{WHEN}买入0.5 SOL，成交价200 USDT，总额100 USDT，手续费好像是零"
    rows = [
        row(side="buy", coin="SOL", quantity="0.5 SOL", price="200 USDT", total="100 USDT",
            time=WHEN)
    ]  # fmt: skip
    gold = gold_trade(fee={"value": "0", "said": "零", "zero": True})

    observed, (result,) = came(one_set(tmp_path, text, [gold]), model(text, rows))

    (sent,) = observed.sent
    assert sent.values["fee"] is None and "fee" in sent.marked
    assert result.ending is Ending.MARKED
    assert result.wrong == frozenset({"fee"}) and result.unmarked == frozenset()
