"""这个文件测账本那一档的第二步：连上账本的助手接口，看它列出的工具对不对。

它存在是为了防两种出错。一种是没有账本时这一步没有跳过，反而去乱跑。
另一种是接口没有挑空闲端口、没有关掉 `tsx` 的缓存。
这里不启动账本，也不启动接口；接口真正列出什么，由那一档自己去查。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import ledger_link_check
from scripts.ledger_link_check import Outcome, locate_ledger

VARIABLE = "LEDGER_HAND_LEDGER_DIR"


def ledger(tmp_path: Path) -> Path:
    """这个函数在临时文件夹里造一个假的账本文件夹：有助手接口的入口文件和 `tsx` 的包。"""
    folder = tmp_path / "ledger"
    (folder / "assistant-link").mkdir(parents=True)
    (folder / "assistant-link" / "main.ts").write_text("", encoding="utf-8")
    (folder / "node_modules" / "tsx").mkdir(parents=True)
    return folder


def test_nothing_named_is_skipped_saying_how_to_name_it() -> None:
    """没有指定账本文件夹时，这一步跳过，理由里写明用哪个环境变量来指定。"""
    reason = locate_ledger(None, {})

    assert isinstance(reason, str)
    assert VARIABLE in reason


def test_a_missing_folder_is_skipped(tmp_path: Path) -> None:
    """指定的文件夹不存在时，这一步跳过，并给出一句理由。"""
    assert isinstance(locate_ledger(str(tmp_path / "nowhere"), {}), str)


def test_a_folder_without_the_link_or_its_packages_is_skipped(tmp_path: Path) -> None:
    """文件夹里没有 `tsx` 的包，理由说包没装；再没有入口文件，理由改说缺助手接口。"""
    folder = ledger(tmp_path)
    (folder / "node_modules" / "tsx").rmdir()

    assert "not installed" in str(locate_ledger(str(folder), {}))

    (folder / "assistant-link" / "main.ts").unlink()

    assert "assistant-link" in str(locate_ledger(str(folder), {}))


def test_a_ledger_named_by_the_variable_is_found(tmp_path: Path) -> None:
    """只用环境变量指定一个齐全的账本文件夹时，能找到它，返回它的完整路径。"""
    folder = ledger(tmp_path)

    assert locate_ledger(None, {VARIABLE: str(folder)}) == folder.resolve()


def test_main_skips_with_status_3_without_a_ledger(monkeypatch: pytest.MonkeyPatch) -> None:
    """既没有参数也没有环境变量时，这一步以状态码 3（跳过）结束。"""
    monkeypatch.delenv(VARIABLE, raising=False)

    assert ledger_link_check.main([]) == Outcome.SKIPPED.value == 3


def test_the_link_is_built_on_a_free_port_with_the_cache_off(tmp_path: Path) -> None:
    """造出的接口指向指定的账本文件夹，`tsx` 的缓存是关的，端口不用默认的 47651。"""
    link = ledger_link_check.link_for(tmp_path, {"PATH": "bin"})
    setup = link._setup  # noqa: SLF001

    assert setup.ledger_directory == tmp_path
    assert setup.environment["TSX_DISABLE_CACHE"] == "1"
    assert setup.port != 47651
