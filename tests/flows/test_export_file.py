"""这个文件测把导出的文字写成一个新文件：要么整个写好，要么什么也不留。
已有的同名文件从不被覆盖。
它存在是为了防写到一半断掉留下残缺的文件，或者冲掉用户上次的导出。
用的是临时文件夹，文字是编的。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ledger_hand.flows import export_file
from ledger_hand.flows.export_file import NotWritten, WriteProblem, write_new_file
from tests.folder_lock import allow_writing_on_windows, refuse_writing_on_windows

TEXT = '{\n  "invented": "日本語 and English",\n  "number": "0.02"\n}\n'


def test_the_text_is_written_as_utf8_under_its_name_and_nothing_else_is_left(
    tmp_path: Path,
) -> None:
    """把一段带日文的文字写进 `exports` 文件夹，文件名 `file.json`。
    文件内容应该是这段文字的 UTF-8 字节，文件夹里只有这一个文件。
    """
    written = write_new_file(tmp_path / "exports", "file.json", TEXT)

    assert written == tmp_path / "exports" / "file.json"
    assert written.read_bytes() == TEXT.encode("utf-8")
    assert [path.name for path in (tmp_path / "exports").iterdir()] == ["file.json"]


def test_missing_folders_are_made(tmp_path: Path) -> None:
    """目标文件夹 `a/b/c` 不存在。
    应该一层层建好，再把文件写进去。
    """
    written = write_new_file(tmp_path / "a" / "b" / "c", "file.json", TEXT)

    assert isinstance(written, Path)
    assert written.is_file()


def test_a_file_of_that_name_is_left_as_it_is(tmp_path: Path) -> None:
    """文件夹里已有一个同名文件，内容是「kept」。
    应该什么也不写，报同名已存在，原文件内容不变，文件夹里还是这一个文件。
    """
    (tmp_path / "file.json").write_bytes(b"kept")

    outcome = write_new_file(tmp_path, "file.json", TEXT)

    assert outcome == NotWritten(WriteProblem.NAME_TAKEN, str(tmp_path / "file.json"))
    assert (tmp_path / "file.json").read_bytes() == b"kept"
    assert [path.name for path in tmp_path.iterdir()] == ["file.json"]


def test_a_folder_that_is_a_file_cannot_be_written_into(tmp_path: Path) -> None:
    """说好的文件夹其实是一个普通文件。
    应该报写不进去，不留任何别的文件。
    """
    (tmp_path / "exports").write_text("a file", encoding="utf-8")

    outcome = write_new_file(tmp_path / "exports", "file.json", TEXT)

    assert isinstance(outcome, NotWritten)
    assert outcome.problem is WriteProblem.CANNOT_WRITE
    assert [path.name for path in tmp_path.iterdir()] == ["exports"]


def test_a_folder_that_cannot_be_written_into_gets_nothing(tmp_path: Path) -> None:
    """文件夹被设成不能写。
    应该报写不进去，文件夹里什么也没留下。
    """
    folder = tmp_path / "exports"
    folder.mkdir()
    folder.chmod(0o500)
    # Windows 不看文件夹的写权限位，要另外设成拒绝写。
    refuse_writing_on_windows(folder)
    try:
        outcome = write_new_file(folder, "file.json", TEXT)
    finally:
        allow_writing_on_windows(folder)
        folder.chmod(0o700)

    assert isinstance(outcome, NotWritten)
    assert outcome.problem is WriteProblem.CANNOT_WRITE
    assert list(folder.iterdir()) == []


@pytest.mark.parametrize("failing", ["fsync", "link"])
def test_a_failure_half_way_removes_the_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failing: str
) -> None:
    """写到一半，系统调用 `fsync` 或 `link` 报「磁盘已满」。
    应该报写不进去，错误细节里带原因，临时文件也被清掉，文件夹是空的。
    """

    def fails(*_arguments: object) -> None:
        raise OSError(28, "No space left on device (staged)")

    monkeypatch.setattr(export_file.os, failing, fails)

    outcome = write_new_file(tmp_path, "file.json", TEXT)

    assert isinstance(outcome, NotWritten)
    assert outcome.problem is WriteProblem.CANNOT_WRITE
    assert "staged" in outcome.detail
    assert list(tmp_path.iterdir()) == []
