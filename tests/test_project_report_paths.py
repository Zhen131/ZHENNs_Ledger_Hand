"""这个文件测 `docs/project-report.md` 里提到的路径，都是仓库里真有的文件或文件夹。
报告用行内代码和链接指向文件；这里逐个找出，查它是被 Git 跟踪的文件，或装着这种文件的文件夹。
例外是名单 `NOT_IN_GIT`：故意不进 Git 的路径，各写原因，而且必须仍在报告里出现。
另有几条测试查怎样的行内代码和链接才算要查的路径。
它存在是防文件改名、搬走或根本没有过，报告却还写着。
只查这份报告；README 按包内相对路径写，不在这里查。
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from types import MappingProxyType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
REPORT = REPO_ROOT / "docs" / "project-report.md"

# 仓库里放着被 Git 跟踪文件的几个顶层文件夹。
TOP_LEVEL_FOLDERS = ("src/", "tests/", "evals/", "docs/", "scripts/", ".streamlit/")
# 报告里的路径可能以这些常见文件后缀结尾。
FILE_EXTENSIONS = (
    ".py",
    ".md",
    ".json",
    ".jsonl",
    ".toml",
    ".txt",
    ".sh",
    ".ts",
    ".sql",
    ".sqlite3",
    ".cfg",
    ".ini",
    ".yaml",
    ".yml",
    ".csv",
    ".html",
    ".lock",
)

# 报告里提到、但故意不在 Git 里的几个路径。每个写明原因，而且必须仍在报告里出现，
# 这样名单不会比它要放过的东西活得更久。
NOT_IN_GIT: Mapping[str, str] = MappingProxyType(
    {
        "data/ledger-hand-book.sqlite3": (
            "the book in the default data folder: the ignore file keeps data/ out of Git, "
            "and the book is made the first time a passage is recorded with it"
        ),
    }
)

_FENCED_BLOCK = re.compile(r"^```.*?^```[^\n]*$", re.MULTILINE | re.DOTALL)
_CODE_SPAN = re.compile(r"`([^`]+)`")
_LINK = re.compile(r"\]\(([^)\s]+)\)")


def code_spans(text: str) -> list[str]:
    """这个函数按出现顺序，交回围栏代码块之外的每一段行内代码。"""
    return _CODE_SPAN.findall(_FENCED_BLOCK.sub("", text))


def link_targets(text: str) -> list[str]:
    """这个函数按出现顺序，交回围栏代码块之外每个 Markdown 链接指向的地址。"""
    return _LINK.findall(_FENCED_BLOCK.sub("", text))


def is_path(span: str) -> bool:
    """这个函数判断一段行内代码算不算仓库路径。

    不含 `://` 和空白，而且以顶层文件夹名开头或以常见文件后缀结尾，才算。
    """
    if "://" in span or any(character.isspace() for character in span):
        return False
    return span.startswith(TOP_LEVEL_FOLDERS) or span.endswith(FILE_EXTENSIONS)


def is_checked_link(target: str) -> bool:
    """这个函数判断链接地址要不要查：不是网址、不是页内锚点、不是邮箱，才查。"""
    return "://" not in target and not target.startswith(("#", "mailto:"))


def tracked_files(repo_root: Path) -> frozenset[str]:
    """这个函数交回 Git 跟踪的全部路径，相对 `repo_root`，用正斜杠。"""
    done = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "-z"], capture_output=True, check=True
    )
    return frozenset(name for name in done.stdout.decode("utf-8").split("\0") if name)


def is_in_repository(relative: str, tracked: frozenset[str]) -> bool:
    """这个函数判断 `relative` 是不是被跟踪的文件，或是里面有被跟踪文件的文件夹。"""
    path = PurePosixPath(relative).as_posix()
    if path in tracked:
        return True
    folder = path.rstrip("/") + "/"
    return any(name.startswith(folder) for name in tracked)


def link_path(target: str) -> str | None:
    """这个函数把链接地址换成相对仓库的路径，落在仓库外就交回 `None`。

    地址是从报告所在的文件夹读起的。
    """
    resolved = (REPORT.parent / target.split("#", 1)[0]).resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return None


def missing_paths(text: str, tracked: frozenset[str]) -> list[str]:
    """这个函数交回文字里提到、但仓库里没有的路径，包括行内代码里的和链接里的。

    先是行内代码里的，再是链接里的，各按出现顺序。
    """
    missing = [
        span
        for span in code_spans(text)
        if is_path(span) and span not in NOT_IN_GIT and not is_in_repository(span, tracked)
    ]
    for target in link_targets(text):
        if not is_checked_link(target):
            continue
        path = link_path(target)
        if path is None or not is_in_repository(path, tracked):
            missing.append(target)
    return missing


@pytest.fixture(scope="module")
def tracked() -> frozenset[str]:
    """这个夹具交回仓库里被 Git 跟踪的全部路径。"""
    return tracked_files(REPO_ROOT)


@pytest.fixture(scope="module")
def report() -> str:
    """这个夹具交回项目报告的全文。"""
    return REPORT.read_text(encoding="utf-8")


def test_every_path_the_report_names_is_in_the_repository(
    report: str, tracked: frozenset[str]
) -> None:
    """项目报告里提到的每个路径，仓库里都有；有缺的就连名字一起报出来。"""
    missing = missing_paths(report, tracked)

    assert missing == [], f"the report names what the repository does not hold: {missing}"


def test_the_report_names_paths_at_all(report: str) -> None:
    """报告里至少认出 50 个路径和 20 个要查的链接，免得识别坏了、什么都没查也算通过。"""
    assert sum(is_path(span) for span in code_spans(report)) >= 50
    assert sum(is_checked_link(target) for target in link_targets(report)) >= 20


def test_every_path_excused_is_in_the_report_and_not_in_git(
    report: str, tracked: frozenset[str]
) -> None:
    """`NOT_IN_GIT` 里的每个路径，仍在报告里出现、仍算路径、确实不在 Git 里，原因不是空的。"""
    spans = code_spans(report)
    for path, reason in NOT_IN_GIT.items():
        assert path in spans, f"{path} is excused but the report no longer names it"
        assert is_path(path)
        assert not is_in_repository(path, tracked)
        assert reason.strip()


def test_no_code_span_is_broken_over_two_lines(report: str) -> None:
    """报告里没有跨两行的行内代码：跨行的代码含空白，里面的路径永远不会被查。"""
    assert [span for span in code_spans(report) if "\n" in span] == []


@pytest.mark.parametrize(
    "span",
    [
        "src/ledger_hand/ui/app.py",
        "tests/ui/",
        "evals/RESULTS.md",
        "docs/known-gaps.md",
        "scripts/check.sh",
        ".streamlit/config.toml",
        "pyproject.toml",
        "first.py",
        "data/ledger-hand-book.sqlite3",
    ],
)
def test_these_are_taken_for_paths(span: str) -> None:
    """这九段（顶层文件夹开头的、`pyproject.toml`、`first.py` 这类有后缀的）都被认成路径。"""
    assert is_path(span)


@pytest.mark.parametrize(
    "span",
    [
        "http://127.0.0.1:11434",
        "https://api.example.com/v1",
        "Europe/Budapest",
        "10/2",
        "/chat/completions",
        "qwen2.5:7b",
        "0.02 94900",
        "64.80",
        "1.2k",
        "--final-exam",
        "ABOUT",
        "LEDGER_HAND_MODEL_TEMPERATURE",
        '{"trades": [...]}',
        "data/",
    ],
)
def test_these_are_not_taken_for_paths(span: str) -> None:
    """这十四段都不被认成路径。
    有网址、时区、日期、接口地址、模型名、数字、命令行参数。
    还有环境变量名、单个单词、JSON 片段、`data/`。
    """
    assert not is_path(span)


def test_a_path_that_is_not_there_is_reported(tracked: frozenset[str]) -> None:
    """一段编的文字里，不存在的路径都被报出来：代码里的 `src/ledger_hand/ui/main.py`、`first.py`、
    `tests/nowhere/`，链接里的 `../docs/notes.md`。存在的路径和网址不报，先报代码里的再报链接里的。
    """
    text = (
        "The entry is `src/ledger_hand/ui/app.py`, the old one `src/ledger_hand/ui/main.py`; "
        "see [the record](../evals/RESULTS.md) and [the old notes](../docs/notes.md), "
        "`first.py`, `tests/nowhere/` and `http://127.0.0.1:8501`."
    )

    assert missing_paths(text, tracked) == [
        "src/ledger_hand/ui/main.py",
        "first.py",
        "tests/nowhere/",
        "../docs/notes.md",
    ]


def test_a_link_out_of_the_repository_is_reported(tracked: frozenset[str]) -> None:
    """链接指到仓库外面（`../../somewhere/else.md`）时，原样报出来。"""
    assert missing_paths("[up](../../somewhere/else.md)", tracked) == ["../../somewhere/else.md"]


def test_addresses_and_anchors_are_not_links_to_check(tracked: frozenset[str]) -> None:
    """网址、页内锚点、邮箱链接不用查，一个都不报。"""
    text = "[site](https://example.com/a.md), [above](#2-how-it-works), [mail](mailto:a@b.c)"

    assert missing_paths(text, tracked) == []


def test_spans_in_a_fenced_block_are_left_alone() -> None:
    """围栏代码块里的行内代码不算，只认块外的 `src/ledger_hand/ports.py`。"""
    text = "before\n```text\n`src/nowhere.py`\n```\nafter `src/ledger_hand/ports.py`\n"

    assert code_spans(text) == ["src/ledger_hand/ports.py"]
