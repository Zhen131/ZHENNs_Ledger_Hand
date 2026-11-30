"""这个文件测手工试抽取脚本的 `--help`：单独给出时，只打印用法，什么也不读。
单独写 `--help` 或 `-h` 时，打印怎么给原话、没给时读标准输入、退出码各是什么意思，退出码是 0。
这时不读标准输入、设置和本机时区，也不调用任何模型。
和别的字一起写时，`--help` 只是原话里的一个字。
原话都是编的。
"""

from __future__ import annotations

import io

import pytest

from scripts import try_extraction
from tests.extraction.scripted_runs import NOW, ZONE
from tests.fakes.scripted_model import ScriptedModel


class Untouched:
    """这个类代替「不许去读的东西」：每被读一次，就记下一笔。"""

    def __init__(self) -> None:
        self.reads: list[str] = []

    def read_input(self) -> str:
        """这个方法代替读标准输入，并记下被读过。"""
        self.reads.append("standard input")
        return ""

    def model(self, out: io.StringIO) -> None:
        """这个方法代替建模型（要读设置），并记下被读过。"""
        self.reads.append("settings, to build the model")

    def settings(self) -> None:
        """这个方法代替读模型设置，并记下被读过。"""
        self.reads.append("settings")

    def machine_zone(self) -> None:
        """这个方法代替读本机时区，并记下被读过。"""
        self.reads.append("machine's zone")


@pytest.mark.parametrize("asking", ["--help", "-h"])
def test_help_alone_prints_the_usage_and_reads_nothing(
    asking: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """单独给 `--help` 或 `-h` 时，打印用法，退出码是 0。
    标准输入、设置、本机时区一个都没读。用法里有脚本名、标准输入、退出码这几处说明。
    """
    untouched = Untouched()
    monkeypatch.setattr(try_extraction, "_model", untouched.model)
    monkeypatch.setattr(try_extraction, "_machine_zone", untouched.machine_zone)
    monkeypatch.setattr(try_extraction, "load_model_settings", untouched.settings)
    out = io.StringIO()

    status = try_extraction.main([asking], read_input=untouched.read_input, out=out)

    shown = out.getvalue()
    assert status == 0
    assert untouched.reads == []
    for expected in ["scripts/try_extraction.py", "standard input", "Exit status", "--help"]:
        assert expected in shown, expected


@pytest.mark.parametrize("words", [["--help", "me"], ["-h", "买了", "1", "BTC"], ["买了", "-h"]])
def test_help_with_other_words_is_part_of_the_passage(words: list[str]) -> None:
    """`--help` 或 `-h` 和别的字一起给时，只是原话的一部分，三组。
    例如「--help me」和「买了 -h」。整句原话照原样发给模型，不打印用法。
    """
    model = ScriptedModel(['{"trades": []}'])
    out = io.StringIO()

    status = try_extraction.main(
        words, read_input=lambda: "", out=out, model=model, now=NOW, zone=ZONE
    )

    assert status == 0
    assert model.calls[0].messages[-1].content == " ".join(words)
    assert "Exit status" not in out.getvalue()
