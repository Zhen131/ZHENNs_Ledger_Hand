"""这个文件给界面测试准备一台没有设置的机器，供走真建零件流程的测试用。

`bare_machine` 就是上一层 `tests/conftest.py` 里的 `machine`：没有任何模型设置，
数据文件夹在临时文件夹里，机器时区是 Europe/Budapest。
这样建零件的那段程序在每台电脑上造出的零件都一样。
自己交进零件的测试用不着它。
"""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def bare_machine(machine: Path) -> Path:
    """这个夹具交回假机器的数据文件夹路径：机器没有模型设置，文件夹还没建出来。"""
    return machine
