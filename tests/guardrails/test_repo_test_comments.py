"""这个文件是守卫：`tests/` 下每个测试文件都要保持中文注释。

它拿 `scripts/check_test_comments.py` 去查所有 .py 文件。
要有中文文件头，每条 `test_` 要有中文说明。
不留英文注释，不写超长句子，不用黑话。
它存在是为了防以后新写的测试没有中文注释，让产品负责人又看不懂。
"""

from __future__ import annotations

from pathlib import Path

from scripts.check_test_comments import PROBLEM_KINDS, check_paths

REPO_ROOT = Path(__file__).resolve().parents[2]

GOOD_TEST_FILE = '''"""这个文件测加法：两个数相加，结果要对。"""


def test_add() -> None:
    """一加一应该等于二。"""
    assert 1 + 1 == 2
'''

BAD_TEST_FILE = '''"""Tests for addition."""


def test_add() -> None:
    assert 1 + 1 == 2
'''


def problems_in(folder: Path) -> list[str]:
    """查一个文件夹，返回「文件:行 类别」清单，只含前七类问题。"""
    report, _ = check_paths([str(folder)])
    return [
        f"{p}:{line} {kind}" for p, line, kind, _ in sorted(report.items) if kind in PROBLEM_KINDS
    ]


def test_every_test_file_keeps_its_chinese_comments() -> None:
    """查整个 `tests/` 文件夹，一处问题都没有；有，就列出文件、行号和类别。"""
    found = problems_in(REPO_ROOT / "tests")

    assert not found, f"{len(found)} comment problem(s):\n" + "\n".join(found)


def test_guard_flags_a_test_file_without_chinese_comments(tmp_path: Path) -> None:
    """没有中文文件头、`test_` 也没有说明的假测试文件，要报出这两类问题。"""
    (tmp_path / "test_bad.py").write_text(BAD_TEST_FILE, encoding="utf-8")

    found = problems_in(tmp_path)

    assert any(item.endswith("no-header") for item in found)
    assert any(item.endswith("no-test-doc") for item in found)


def test_guard_accepts_a_test_file_with_chinese_comments(tmp_path: Path) -> None:
    """有中文文件头、`test_` 也有中文说明的假测试文件，一处问题都没有。"""
    (tmp_path / "test_good.py").write_text(GOOD_TEST_FILE, encoding="utf-8")

    assert problems_in(tmp_path) == []
