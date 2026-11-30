"""这个文件是守卫：真包 `src/ledger_hand` 必须守分层表。

它用 `layering.py` 扫真包，防止有人在某一层里悄悄引用了不该引用的层。
同一遍也查别的规矩，有一处违反就变红。
例如不读时钟的几层读了时钟、`core` 用了浮点数、别处读了环境变量。
扫描程序自己是否可靠，由 `test_layering*.py` 测。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.guardrails.layering import check_package

PACKAGE_DIR = Path(__file__).resolve().parents[2] / "src" / "ledger_hand"


def test_package_obeys_the_layering_table() -> None:
    """对真包跑一遍分层检查，一处违规都没有；有，就让测试失败，并列出每一处。"""
    violations = check_package(PACKAGE_DIR)

    if violations:
        report = "\n".join(str(violation) for violation in violations)
        pytest.fail(f"{len(violations)} layering violation(s):\n{report}", pytrace=False)
