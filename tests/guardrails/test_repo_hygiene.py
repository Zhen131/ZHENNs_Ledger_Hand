"""这个文件是守卫：Git 管着的和会新加的文件里，都不许有不该提交的文字。

这类文字有三种：本机绝对路径、私人工作日志编号、AI 助手的名字和署名尾注。
它拿 `hygiene.py` 去扫真仓库，扫描程序自己是否可靠，由 `test_hygiene.py` 测。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.guardrails.hygiene import scan_repository

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_repository_files_are_clean() -> None:
    """扫整个仓库，一处命中都没有；有，就让测试失败，并列出每一处。"""
    findings = scan_repository(REPO_ROOT)

    if findings:
        report = "\n".join(str(finding) for finding in findings)
        pytest.fail(f"{len(findings)} hygiene finding(s):\n{report}", pytrace=False)
