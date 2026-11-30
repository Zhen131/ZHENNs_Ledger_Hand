"""这个文件测手动试截图的脚本 `scripts/try_screenshot.py`，两个模型都用假的代替。
只给 `--help` 时，脚本打印说明，什么都不读。
脚本在叫模型之前就以状态码 2 停下的情况：参数不合规矩、文件读不了或不是 PNG、JPEG；
还有设置选了云端插头、本机时区不认。
读了一张图，脚本按顺序打印：读出的文字、备注、接成的那段话、记出的买卖。
然后每次调用一行，读图那次排最后。读图和读买卖都没出错，状态码是 0，没读出买卖也是 0。
图没读成，或读买卖那一步模型出错，状态码是 1。
测试用的文件只有 PNG 或 JPEG 开头的几个字节加编的字，不是真图；另有一条测跑完没留下别的文件。
"""

from __future__ import annotations

import io
import os
from pathlib import Path

import pytest

from ledger_hand.ports import (
    FinishReason,
    ModelError,
    ModelErrorKind,
    ModelReply,
    PictureKind,
    ReplyRecord,
)
from scripts import try_screenshot
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import ScriptedModel
from tests.flows.scripted_flow import NOW, ZONE, row, table

PNG_BYTES = b"\x89PNG\r\n\x1a\n invented words, not a picture"
JPEG_BYTES = b"\xff\xd8\xff\xe0 invented words, not a picture"
READ = "方向: 买入\n成交数量: 0.5 ETH\n成交均价: 3,420 USDT\n时间: 昨天"
NOTE = "手续费 0.2 USDT"
ROWS = table(
    row(side="buy", coin="ETH", quantity="0.5 ETH", price="3,420 USDT", fee="0.2 USDT", time="昨天")
)
READING = ReplyRecord(
    model="invented-vl:8b",
    elapsed_seconds=12.5,
    prompt_tokens=1300,
    reply_tokens=70,
    finish=FinishReason.STOPPED,
)


class Untouched:
    """这个类代替那些不该被碰的东西，每被碰一次就记一笔。"""

    def __init__(self) -> None:
        self.reads: list[str] = []

    def zone(self) -> None:
        """这个方法代替读本机时区，被叫到就记下。"""
        self.reads.append("machine's zone")

    def settings(self) -> None:
        """这个方法代替读设置，被叫到就记下。"""
        self.reads.append("settings")

    def plug(self, *_: object, **__: object) -> None:
        """这个方法代替连模型的插头，被叫到就记下。"""
        self.reads.append("a plug")


@pytest.fixture
def untouched(monkeypatch: pytest.MonkeyPatch) -> Untouched:
    """这个固定配置把脚本里读时区、读设置、连模型的地方换成上面的替身。"""
    seen = Untouched()
    monkeypatch.setattr(try_screenshot, "_machine_zone", seen.zone)
    monkeypatch.setattr(try_screenshot, "load_model_settings", seen.settings)
    monkeypatch.setattr(try_screenshot, "connect_vision_model", seen.plug)
    monkeypatch.setattr(try_screenshot, "connect_model", seen.plug)
    return seen


def picture_file(folder: Path, data: bytes = PNG_BYTES, name: str = "shot.png") -> Path:
    """这个函数在 `folder` 里写一个文件名为 `name`、内容为 `data` 的假图，返回它的路径。"""
    path = folder / name
    path.write_bytes(data)
    return path


def run(arguments: list[str], vision: ScriptedModel, model: RoutedModel) -> tuple[int, list[str]]:
    """这个函数用 `arguments` 和两个假模型跑一遍脚本，返回状态码和打印出来的每一行。"""
    out = io.StringIO()
    status = try_screenshot.main(
        arguments, out=out, vision_model=vision, model=model, now=NOW, zone=ZONE
    )
    return status, out.getvalue().splitlines()


def extraction() -> RoutedModel:
    """这个函数造一个假模型，只管读买卖；脚本和 `try_extraction.py` 一样直接读，不先判断。"""
    return RoutedModel(extraction=[ROWS])


# --- 叫模型之前就让脚本停下的情况 ------------------------------------------


@pytest.mark.parametrize("asking", ["--help", "-h"])
def test_help_alone_prints_the_description_and_reads_nothing(
    asking: str, untouched: Untouched
) -> None:
    """只给 `--help` 或 `-h` 时，脚本打印说明，状态码 0，没有读时区、设置，也没有连模型。"""
    out = io.StringIO()

    status = try_screenshot.main([asking], out=out)

    assert status == 0
    assert untouched.reads == []
    shown = out.getvalue()
    for expected in ("scripts/try_screenshot.py", "--note", "Exit status", "PNG or JPEG"):
        assert expected in shown, expected


@pytest.mark.parametrize(
    "arguments",
    [[], ["a.png", "b.png"], ["--note"], ["a.png", "--note", "x", "--note", "y"], ["-h", "a.png"]],
)
def test_arguments_not_of_the_form_stop_the_script(
    arguments: list[str], untouched: Untouched
) -> None:
    """参数不合规矩时，脚本打印用法，状态码 2，什么都没碰。
    五组：没给图、给了两张图、`--note` 后面没写备注、`--note` 给了两次、`-h` 后面还跟了图。
    """
    out = io.StringIO()

    assert try_screenshot.main(arguments, out=out) == 2
    assert out.getvalue().startswith("usage: scripts/try_screenshot.py")
    assert untouched.reads == []


@pytest.mark.parametrize(
    "data", [b"GIF89a invented", b"plain text", b""], ids=["gif", "text", "empty"]
)
def test_a_file_that_is_neither_png_nor_jpeg_stops_the_script(
    data: bytes, tmp_path: Path, untouched: Untouched
) -> None:
    """文件开头是 GIF、普通文字、或文件是空的，都不是 PNG 或 JPEG：状态码 2，两个模型都没叫。"""
    vision, model = ScriptedModel([READ]), extraction()

    status, lines = run([str(picture_file(tmp_path, data))], vision, model)

    assert status == 2
    assert lines == ["not a picture this script reads: the file is neither PNG nor JPEG"]
    assert vision.calls == [] and model.extraction.calls == []


@pytest.mark.parametrize("missing", ["missing.png", ""], ids=["no such file", "a folder"])
def test_a_file_that_cannot_be_read_stops_the_script(
    missing: str, tmp_path: Path, untouched: Untouched
) -> None:
    """路径指向不存在的文件，或指向一个文件夹时，脚本说读不了这张图。
    状态码 2，两个模型都没叫。
    """
    vision, model = ScriptedModel([READ]), extraction()

    status, lines = run([str(tmp_path / missing)], vision, model)

    assert status == 2
    assert lines[0].startswith("cannot read the picture: ")
    assert vision.calls == [] and model.extraction.calls == []


def test_settings_that_choose_the_cloud_plug_stop_the_script_before_anything_is_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """设置选了云端插头时，脚本说这个设置被拒绝，状态码 2。
    连模型的插头（`connect_model`）没被叫。
    """
    for name in list(os.environ):
        if name.startswith("LEDGER_HAND_MODEL_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("LEDGER_HAND_MODEL_PLUG", "cloud")
    monkeypatch.setenv("LEDGER_HAND_MODEL_URL", "https://api.example.com/v1")
    monkeypatch.setenv("LEDGER_HAND_MODEL_KEY", "sk-invented-0123456789")
    built: list[str] = []
    monkeypatch.setattr(try_screenshot, "connect_model", lambda *_, **__: built.append("plug"))
    out = io.StringIO()

    status = try_screenshot.main([str(picture_file(tmp_path))], out=out, now=NOW, zone=ZONE)

    assert status == 2
    assert out.getvalue().startswith("setting refused: LEDGER_HAND_MODEL_PLUG is cloud")
    assert built == []


def test_a_machine_zone_the_program_does_not_take_stops_the_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """本机时区程序不认时，脚本停下，状态码 2，读图的模型没叫。"""
    monkeypatch.setattr(try_screenshot, "_machine_zone", lambda: None)
    vision, model = ScriptedModel([READ]), extraction()
    out = io.StringIO()

    status = try_screenshot.main(
        [str(picture_file(tmp_path))], out=out, vision_model=vision, model=model, now=NOW
    )

    assert status == 2
    assert vision.calls == []


# --- 读了一张图 ------------------------------------------------------------


def test_the_text_read_the_note_the_passage_the_drafts_and_the_calls_in_order(
    tmp_path: Path,
) -> None:
    """读图并带备注「手续费 0.2 USDT」时，状态码 0。
    打印顺序是读出的文字、备注、接成的话、时区、第 1 笔买卖。
    最后两行是第 1 次调用和读图那次调用；手续费一格是 0.2。
    """
    vision = ScriptedModel([ModelReply(text=READ, record=READING)])

    status, lines = run([str(picture_file(tmp_path)), "--note", NOTE], vision, extraction())

    assert status == 0
    assert lines[:6] == [
        "text read (read-1):",
        "  方向: 买入",
        "  成交数量: 0.5 ETH",
        "  成交均价: 3,420 USDT",
        "  时间: 昨天",
        f"note: {NOTE!r}",
    ]
    assert lines[6] == f"passage: {READ + chr(10) * 2 + NOTE!r}"
    assert lines[7] == f"zone:    {ZONE}"
    assert lines[8] == "trade 1"
    assert lines[-2].startswith("call 1: scripted, ")
    assert lines[-1] == (
        "reading call: invented-vl:8b, 12.50 s, 1300 tokens read, 70 written, stopped"
    )
    fee = next(line for line in lines if line.startswith("  fee "))
    assert fee.split() == ["fee", "0.2"]


def test_the_picture_is_shown_to_the_vision_model_as_it_is_in_the_file(tmp_path: Path) -> None:
    """备注用「--note=…」的写法给，图是 JPEG 文件：读图模型收到的就是文件里的字节，种类是 JPEG。"""
    vision = ScriptedModel([READ])

    run(
        [f"--note={NOTE}", str(picture_file(tmp_path, JPEG_BYTES, "shot.jpg"))],
        vision,
        extraction(),
    )

    (call,) = vision.calls
    (picture,) = call.pictures
    assert picture.data == JPEG_BYTES
    assert picture.kind is PictureKind.JPEG


def test_without_a_note_the_passage_is_the_text_read(tmp_path: Path) -> None:
    """没给备注时，脚本打印「note: none」，接成的那段话就是读出的文字。"""
    status, lines = run([str(picture_file(tmp_path))], ScriptedModel([READ]), extraction())

    assert status == 0
    assert "note: none" in lines
    assert f"passage: {READ!r}" in lines


def test_a_passage_with_no_trade_still_ends_with_status_0(tmp_path: Path) -> None:
    """图读成了，但读不出买卖时，脚本打印「no trade」，状态码仍是 0。"""
    model = RoutedModel(extraction=[table()])

    status, lines = run([str(picture_file(tmp_path))], ScriptedModel([READ]), model)

    assert status == 0
    assert "no trade" in lines


def test_a_model_failure_while_reading_ends_with_status_1(tmp_path: Path) -> None:
    """读图时模型回了空回复（出错），脚本只打印「图没读成」和错误，状态码 1，读买卖的模型没叫。"""
    error = ModelError(
        ModelErrorKind.MALFORMED_REPLY, "the model server's answer has an empty reply"
    )
    model = extraction()

    status, lines = run([str(picture_file(tmp_path))], ScriptedModel([error]), model)

    assert status == 1
    assert lines == [f"picture not read: the model failed: {error}"]
    assert model.extraction.calls == []


def test_a_reading_cut_off_ends_with_status_1_and_its_call(tmp_path: Path) -> None:
    """读图的回复写到最长限度被截断时，脚本说图没读成，并打印读图那次调用，状态码 1。"""
    cut = ReplyRecord(
        model="invented-vl:8b",
        elapsed_seconds=40.0,
        prompt_tokens=1300,
        reply_tokens=1024,
        finish=FinishReason.LENGTH_LIMIT,
    )
    vision = ScriptedModel([ModelReply(text="方向: 买", record=cut)])

    status, lines = run([str(picture_file(tmp_path))], vision, extraction())

    assert status == 1
    assert lines == [
        "picture not read: the reading reached the longest reply and was cut off",
        "reading call: invented-vl:8b, 40.00 s, 1300 tokens read, 1024 written, length_limit",
    ]


def test_a_model_failure_while_extracting_ends_with_status_1(tmp_path: Path) -> None:
    """读图成功，但读买卖那一步模型超时，脚本打印模型失败，状态码 1。"""
    model = RoutedModel(extraction=[ModelError(ModelErrorKind.TIMED_OUT, "slow")])

    status, lines = run([str(picture_file(tmp_path))], ScriptedModel([READ]), model)

    assert status == 1
    assert any(line.startswith("model failed: timed_out") for line in lines)


def test_nothing_is_left_on_disk_but_the_file_made_for_the_test(tmp_path: Path) -> None:
    """跑完以后，文件夹里只有测试自己造的那个假图文件，它的内容也没变。"""
    path = picture_file(tmp_path)
    before = sorted(os.listdir(tmp_path))

    run([str(path), "--note", NOTE], ScriptedModel([READ]), extraction())

    assert sorted(os.listdir(tmp_path)) == before == ["shot.png"]
    assert path.read_bytes() == PNG_BYTES
