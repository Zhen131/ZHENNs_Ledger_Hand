"""这个文件测账本存储接口自己的形状：它的错误，和八种失败的名字。
它存在是防存储失败的种类或错误文字被悄悄改掉。
别的代码靠这些判断存储出了什么事。
"""

from __future__ import annotations

from ledger_hand.ports import StorageError, StorageErrorKind, StoragePort
from tests.fakes.memory_store import MemoryStore


def test_the_eight_kinds_of_failure_are_exactly_these() -> None:
    """存储失败的种类正好八种。

    它们是版本更新、不是数据库、不是本程序的、损坏、被占用、打不开、冲突、意料之外。
    """
    assert {kind.value for kind in StorageErrorKind} == {
        "newer_version",
        "not_a_database",
        "not_this_programs",
        "damaged",
        "locked",
        "inaccessible",
        "conflict",
        "unexpected",
    }


def test_an_error_says_its_kind_and_message() -> None:
    """种类是被占用、说明是 `the book is busy` 的错误，文字是 `locked: ` 加说明。
    它的 `repr` 是 `StorageError(LOCKED, 'the book is busy')`。
    """
    error = StorageError(StorageErrorKind.LOCKED, "the book is busy")

    assert error.kind is StorageErrorKind.LOCKED
    assert error.message == "the book is busy"
    assert str(error) == "locked: the book is busy"
    assert repr(error) == "StorageError(LOCKED, 'the book is busy')"


def test_the_stand_in_is_a_storage_port() -> None:
    """测试用的内存存储可以当存储接口用，没存过币时，确认过的币是空的。"""
    store: StoragePort = MemoryStore()

    assert store.confirmed_coins() == ()
