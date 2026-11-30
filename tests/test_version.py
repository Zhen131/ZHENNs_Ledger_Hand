"""这个文件测装好的包能被导入，并且写明一个版本号。
版本号要是三段数字，形如 `1.2.3`。
"""

from __future__ import annotations

import re

import ledger_hand


def test_package_states_a_three_part_version() -> None:
    """包的版本号是用点隔开的三段数字。"""
    assert re.fullmatch(r"\d+\.\d+\.\d+", ledger_hand.__version__)
