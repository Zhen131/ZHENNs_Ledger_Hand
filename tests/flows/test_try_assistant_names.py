"""这个文件测手动试助手的脚本带 `--names-file` 选项：回答记在那个文件里，下次用得上。
不带这个选项时，不读也不写文件。
带了以后，对「是哪个资产」的回答记进指定的文件。
下一次运行一听到那个名字就认出来。
假模型代替真模型，句子都是编的，文件放在临时文件夹里。
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from scripts import try_assistant
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import copied, screened, table
from tests.flows.test_conversation_asset_pick import RECORD, row_of, said_as


def run(arguments: list[str], answers: list[str] = ()) -> str:  # type: ignore[assignment]
    """这个函数说一句话（买 2 股「小可」，资产名是编的），再依次给出 `answers`。
    返回脚本打印的全部文字。
    """
    words = said_as("小可")
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", words.split("，")[0]))],
        extraction=[table(row_of("小可"))],
        answers=[copied(answer) for answer in answers],
    )
    out = io.StringIO()
    try_assistant.main([*arguments, words, *answers], out=out, model=model, max_steps=6)
    return out.getvalue()


def test_an_answer_is_kept_in_the_file_named_and_matched_the_next_time(tmp_path: Path) -> None:
    """第一次运行问是哪个币，回答「KO」，记进指定的文件。
    第二次运行直接认出「小可」是 KO（Coca-Cola），不再追问。
    """
    place = tmp_path / "names.json"

    first = run(["--names-file", str(place)], ["KO"])
    second = run(["--names-file", str(place)])

    assert "asked about: coin" in first
    assert json.loads(place.read_text(encoding="utf-8"))["demo"][0]["code"] == "KO"
    assert 'Took "小可" as KO (Coca-Cola) from your answer on 2026-11-24.' in second
    assert "asked about" not in second


def test_without_the_option_no_file_is_read_or_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """不带选项时，第一次回答过的名字，第二次不记得，还是要问。
    工作目录里也没有写出文件。
    """
    monkeypatch.chdir(tmp_path)
    run([], ["KO"])
    printed = run([])

    assert "asked about: coin" in printed
    assert list(tmp_path.iterdir()) == []


def test_the_option_with_no_path_after_it_is_refused() -> None:
    """`--names-file` 后面没跟文件路径时，脚本说它后面要跟路径，状态码 2。"""
    out = io.StringIO()

    assert try_assistant.main(["--names-file"], out=out) == 2
    assert "--names-file needs the path of a file after it" in out.getvalue()
