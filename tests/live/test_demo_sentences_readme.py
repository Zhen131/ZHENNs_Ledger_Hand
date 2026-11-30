"""这个文件测手册里「Sentences for a demo」那一节：
列出的演示句子，要和 `demo_sentences.json` 里的一字不差。
手册是 `docs/manual.md`（代码里叫 `README`）。每条句子是一行带编号的、句子放在代码段里，
下一行以 `Gets:` 开头，写它会得到什么。这个文件不调模型，不带 `live_model` 标记，平时的快档就会跑。
它存在是防手册和文件各改各的：改了一边忘了另一边，演示时的话就和手册对不上。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
README = REPO_ROOT / "docs" / "manual.md"
SENTENCES_FILE = Path(__file__).with_name("demo_sentences.json")
HEADING = "## Sentences for a demo"
ITEM = re.compile(r"^(\d+)\. `(?P<said>[^`]+)`$")
GETS = "   Gets: "


def section() -> list[str]:
    lines = README.read_text(encoding="utf-8").splitlines()
    assert lines.count(HEADING) == 1, f"the README has no single {HEADING!r}"
    start = lines.index(HEADING) + 1
    end = next(
        (i for i in range(start, len(lines)) if lines[i].startswith("## ")),
        len(lines),
    )
    return lines[start:end]


def listed() -> list[tuple[str, str]]:
    """这个函数给出手册那一节列的每条句子，连同它下一行 `Gets:` 后面的话。"""
    lines = section()
    found = []
    for number, line in enumerate(lines):
        match = ITEM.match(line)
        if match is None:
            continue
        under = lines[number + 1] if number + 1 < len(lines) else ""
        assert under.startswith(GETS), f"no 'Gets:' line under {line!r}"
        found.append((match["said"], under[len(GETS) :]))
    return found


def in_the_file() -> list[tuple[str, str]]:
    sentences = json.loads(SENTENCES_FILE.read_text(encoding="utf-8"))["sentences"]
    return [(sentence["said"], sentence["shows"]) for sentence in sentences]


def test_the_readme_lists_the_files_sentences_word_for_word_in_order() -> None:
    """手册那一节列的演示句子，和文件里的句子一字不差、顺序一样；这一条只比句子本身。"""
    assert [said for said, _ in listed()] == [said for said, _ in in_the_file()]


def test_under_each_sentence_the_readme_says_what_the_file_says_it_gets() -> None:
    """每条句子的下一行以 `Gets:` 开头，其后的话和文件里这条的 `shows` 一字不差。"""
    assert listed() == in_the_file()


def test_the_items_are_numbered_from_one_without_a_gap() -> None:
    """手册里带编号的演示句子，编号从 1 起连续，个数等于文件的句子数（现有 16 条）。"""
    numbers = [int(match[1]) for line in section() if (match := ITEM.match(line))]
    assert numbers == list(range(1, len(in_the_file()) + 1))


def test_every_numbered_line_of_the_section_is_a_sentence_in_its_code_span() -> None:
    """这一节里以数字加 `.` 或 `)` 开头的行，都得是「编号加代码段里的句子」。
    这样的行数等于文件的句子数。"""
    numbered = [line for line in section() if re.match(r"^\s*\d+[.)]", line)]
    assert all(ITEM.match(line) for line in numbered), numbered
    assert len(numbered) == len(in_the_file())


def test_the_section_has_no_other_list() -> None:
    """这一节里没有以 `-`、`*`、`+` 加空格开头的列表行（前面可以有空格）。"""
    assert not [line for line in section() if re.match(r"^\s*[-*+] ", line)]


def test_every_sentence_in_a_code_span_or_a_command_is_one_of_the_files() -> None:
    """这一节里带空格的代码段，不是命令（以 `.venv/` 或 `scripts/` 开头）就算句子。
    句子要正好是文件里的那些，每条一次、顺序一样；命令里双引号括起来的话，也得是文件里的句子。
    所以多出的句子，只要写在代码段里或命令的双引号里，就会被发现。"""
    text = "\n".join(section())
    spans = re.findall(r"`([^`]+)`", text)
    commands = [span for span in spans if span.startswith((".venv/", "scripts/"))]
    sentences = [span for span in spans if " " in span and span not in commands]
    said = [said for said, _ in in_the_file()]
    assert sentences == said
    for command in commands:
        for quoted in re.findall(r'"([^"]+)"', command):
            assert quoted in said, quoted


def test_the_file_holds_between_eight_and_sixteen_sentences_of_every_kind() -> None:
    """文件里的句子有 8 到 16 条，`id` 不重复，每种 `kind` 的条数也有范围。
    `record` 加 `held_back` 至少 3 条，`held_back` 最多 1 条，`ask` 至少 3 条，`change` 至少 2 条。
    文件现有 16 条：11 条 `record`，3 条 `ask`，2 条 `change`，没有 `held_back`。"""
    sentences = json.loads(SENTENCES_FILE.read_text(encoding="utf-8"))["sentences"]
    kinds = [sentence["kind"] for sentence in sentences]
    assert 8 <= len(sentences) <= 16
    assert kinds.count("record") + kinds.count("held_back") >= 3
    assert kinds.count("held_back") <= 1
    assert kinds.count("ask") >= 3
    assert kinds.count("change") >= 2
    assert len({sentence["id"] for sentence in sentences}) == len(sentences)
