"""这个文件测命令行脚本 `record_trades`，用假模型代替真模型。
脚本自己管的是：读那段话和回答、显示每个追问和记下的买卖、给出退出状态码。
记账的整条流程在别的文件测。脚本不写文件：每次都在空文件夹里跑，多数测试还查跑完仍是空的。
它存在是为了防脚本把问答显示错、状态码给错，或偷偷写出文件。话都是编的。
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
import tzlocal

from ledger_hand.flows.progress import Tuning
from scripts import record_trades
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import NOW, ZONE, row, screened, table

TWO_TRADES = "今天下午 3 点买了 0.5 ETH，又卖了 2 个 SOL，价格 150"
TWO_ROWS = table(
    row(side="buy", coin="ETH", quantity="0.5 ETH", time="今天下午 3 点"),
    row(side="sell", coin="SOL", quantity="2 个", price="150"),
)
SPOT = screened(("spot_trade", "买了 0.5 ETH"))
ANSWERS = ["3420", "none", "0.2 USDT", "昨天下午 4 点"]


def two_trades() -> RoutedModel:
    """这个函数造一个假模型，把那句话读成买 0.5 ETH、卖 2 SOL 两笔，都缺几格。"""
    return RoutedModel(screen=[SPOT], extraction=[TWO_ROWS])


def run(
    arguments: list[str], stdin: str, model: RoutedModel, *, zone: str | None = ZONE
) -> tuple[int, str]:
    """这个函数用 `arguments` 和 `stdin` 里的话跑一遍脚本，返回退出状态码和它显示的全部文字。"""
    out = io.StringIO()
    status = record_trades.main(
        arguments,
        stdin=io.StringIO(stdin),
        out=out,
        model=model,
        tuning=Tuning(),
        now=NOW,
        zone=zone,
    )
    return status, out.getvalue()


@pytest.fixture
def empty_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """这个固定配置造一个空文件夹，当作脚本的工作目录。"""
    where = tmp_path / "run"
    where.mkdir()
    monkeypatch.chdir(where)
    return where


def test_each_question_and_the_records_are_shown_and_nothing_is_written(
    empty_directory: Path,
) -> None:
    """四个回答把两笔买卖问完后，脚本显示每个追问和两笔记录，状态码 0。
    文件夹里没有写出任何文件。
    例如第 1 笔买 0.5 ETH，回答成交价 3420，成交金额算出 1710。
    """
    status, shown = run(["--answers", "-", TWO_TRADES], "\n".join(ANSWERS) + "\n", two_trades())

    assert status == record_trades.DONE == 0
    for expected in [
        f"passage: {TWO_TRADES!r}",
        "[Trade 1 of 2: price] What was the price of one coin, in USDT?",
        "> 3420",
        "[Trade 1 of 2: fee]",
        "    Answer 'none' if there was no fee.",
        "[Trade 2 of 2: fee]",
        "[Trade 2 of 2: time] When did this trade happen?",
        "Records:",
        "    1. buy 0.5 ETH at 3420, total 1710 (total worked out), fee 0 USDT,",
        "    2. sell 2 SOL at 150, total 300 (total worked out), fee 0.2 USDT,",
        "> done",
        "2 record(s); nothing is saved yet.",
        "calls to the model: ",
    ]:
        assert expected in shown, expected
    assert list(empty_directory.iterdir()) == []


def test_a_record_can_be_removed_without_a_terminal(empty_directory: Path) -> None:
    """回答之后再给「remove 2」和「done」，最后只剩第 1 笔，第 2 笔显示成跳过，状态码 0。"""
    answers = [*ANSWERS, "remove 2", "done"]

    status, shown = run(["--answers", "-", TWO_TRADES], "\n".join(answers), two_trades())

    assert status == 0
    final = shown[shown.index("> done") :]
    assert "1. buy 0.5 ETH" in final
    assert "2. skipped" in final
    assert "1 record(s); nothing is saved yet." in final
    assert list(empty_directory.iterdir()) == []


def test_the_whole_passage_can_be_dropped_without_a_terminal(empty_directory: Path) -> None:
    """回答一个后给「cancel」，整段话被放弃，脚本说什么都不留，状态码 1。"""
    status, shown = run(["--answers", "-", TWO_TRADES], "3420\ncancel\n", two_trades())

    assert status == record_trades.NOTHING_KEPT == 1
    assert "cancelled: the whole passage was dropped; nothing is kept" in shown
    assert list(empty_directory.iterdir()) == []


def test_answers_that_run_out_before_the_end_stop_the_script(empty_directory: Path) -> None:
    """只给一个回答、买卖还没问完，回答就用完了，脚本停下并说明，状态码 3。"""
    status, shown = run(["--answers", "-", TWO_TRADES], "3420\n", two_trades())

    assert status == record_trades.RAN_OUT == 3
    assert "the answers ran out before every trade was settled" in shown
    assert list(empty_directory.iterdir()) == []


def test_answers_can_come_from_a_file_and_the_passage_from_the_first_line(
    tmp_path: Path, empty_directory: Path
) -> None:
    """回答放在一个文件里、那段话从标准输入第一行读时，脚本照样问完，状态码 0。"""
    answers = tmp_path / "answers.txt"
    answers.write_text("\n".join(ANSWERS) + "\n", encoding="utf-8")

    status, shown = run(["--answers", str(answers)], TWO_TRADES + "\n", two_trades())

    assert status == 0
    assert f"passage: {TWO_TRADES!r}" in shown
    assert list(empty_directory.iterdir()) == []


def test_typed_answers_are_prompted_for_and_the_end_of_input_stops_the_script(
    empty_directory: Path,
) -> None:
    """不给 `--answers` 时，脚本在终端提示输入回答；只给两个回答就没有输入了，状态码 3。
    显示里至少有 3 处提示符「> 」。
    """
    status, shown = run([TWO_TRADES], "3420\nnone\n", two_trades())

    assert status == 3
    assert shown.count("> ") >= 3
    assert list(empty_directory.iterdir()) == []


def test_a_passage_that_is_stopped_says_why_and_keeps_nothing(empty_directory: Path) -> None:
    """话里只说了 5 倍杠杆做多，是账本不记的东西时，脚本说明停下的原因，状态码 1。
    读买卖的那一步没有调用，因为话在这之前就停了。
    """
    passage = "昨天开了 5 倍杠杆做多 ETH"
    model = RoutedModel(screen=[screened(("futures_or_leverage", "5 倍杠杆做多"))])

    status, shown = run(["--answers", "-", passage], "", model)

    assert status == 1
    assert "stopped: the passage reports only things the ledger does not record" in shown
    assert "futures_or_leverage '5 倍杠杆做多': this looks like futures" in shown
    assert model.extraction.calls == []


def test_without_a_zone_the_program_takes_the_script_cannot_start(
    monkeypatch: pytest.MonkeyPatch, empty_directory: Path
) -> None:
    """没有给时区、本机的时区名又认不出来时，脚本不能开始，说到时区，状态码 2。"""
    monkeypatch.setattr(tzlocal, "get_localzone_name", lambda: "Not/AZone")

    status, shown = run(["--answers", "-", TWO_TRADES], "", RoutedModel(), zone=None)

    assert status == record_trades.CANNOT_START == 2
    assert "time zone" in shown


def test_a_setting_that_is_refused_stops_the_script(
    monkeypatch: pytest.MonkeyPatch, empty_directory: Path
) -> None:
    """模型提问温度的设置写成「warm」不是数时，脚本拒绝这个设置，不开始，状态码 2。"""
    monkeypatch.setenv("LEDGER_HAND_MODEL_QUESTION_TEMPERATURE", "warm")
    out = io.StringIO()

    status = record_trades.main(
        ["--answers", "-", TWO_TRADES], stdin=io.StringIO(""), out=out, now=NOW, zone=ZONE
    )

    assert status == 2
    assert "setting refused" in out.getvalue()
