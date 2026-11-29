"""这个文件测「连接保管者」`LinkKeeper`：程序里唯一的一条助手连接，按要求启动、停止。
连接用假连接，Node.js 用假的，所以不用账本，各种状态都碰得到。
有已连上、页面断开、连接自己没了、已停止、启动失败这几种。
保管者每次启动都新建一条连接，所以令牌也是新的。
还测它按模型名给出的插头：没有连接在跑时说账本连不上。
它存在是为了防状态说错，或停了再启动还在用旧令牌。
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from ledger_hand.ledger.link_client import LedgerLink
from ledger_hand.ledger.link_failures import LinkFailure, LinkToken
from ledger_hand.ledger.link_keeper import LinkKeeper, LinkState
from ledger_hand.ledger.link_ledger import LinkLedger, ToolCaller
from ledger_hand.ports import LedgerError, LedgerErrorKind, LedgerPort
from tests.ledger.test_link_client import ledger_folder, node, setup

__all__ = ["ledger_folder", "node"]  # 假连接的几个夹具，下面要用。


def tokens() -> Iterator[str]:
    """这个函数造编的令牌，一个接一个：InventedKeeperToken_0001_ 开头，编号往后加。"""
    number = 0
    while True:
        number += 1
        yield f"InventedKeeperToken_{number:04d}_0123456789abcdef"


class Built:
    """这个类数建过几条连接，每条连接用自己编的令牌。"""

    def __init__(self, folder: Path, node: str, scenario: str = "normal") -> None:
        self.links: list[LedgerLink] = []
        self._setup = setup(folder, node, scenario)
        self._tokens = tokens()

    def link(self) -> LedgerLink:
        """这个方法造一条新连接，换一个新编的令牌，并记进 `links`。"""
        built = LedgerLink(replace(self._setup, token=LinkToken(next(self._tokens))))
        self.links.append(built)
        return built


def plug_for(caller: ToolCaller, model_name: str) -> LedgerPort:
    """这个函数在连接 `caller` 上造账本接口的插头，「今天」固定为 2026-11-25。"""
    return LinkLedger(caller, model_name=model_name, today=lambda: date(2026, 11, 25))


@pytest.fixture
def built(ledger_folder: Path, node: str) -> Built:
    """这个夹具造一个能造连接的 `Built`，连接用假连接的 `normal` 剧本。"""
    return Built(ledger_folder, node)


@pytest.fixture
def keeper(built: Built) -> Iterator[LinkKeeper]:
    """这个夹具造一个连着假连接的保管者，测试完把它停掉。"""
    kept = LinkKeeper(built.link, plug_for)
    yield kept
    kept.stop()


def wait_for(keeper: LinkKeeper, state: LinkState) -> LinkState:
    """这个函数最多等 5 秒，等 `keeper` 的状态变成 `state`，返回最后看到的状态。"""
    for _ in range(100):
        if keeper.state() is state:
            break
        time.sleep(0.05)
    return keeper.state()


def test_before_any_start_it_is_not_started_and_shows_no_port_or_token(
    keeper: LinkKeeper,
) -> None:
    """还没启动过：状态是未启动，端口和令牌都是没有。"""
    assert keeper.state() is LinkState.NOT_STARTED
    assert (keeper.port, keeper.token_to_show()) == (None, None)


def test_a_start_connects_and_a_second_start_starts_nothing(
    keeper: LinkKeeper, built: Built
) -> None:
    """启动成功返回没有失败；再启动一次也一样，而且只建了一条连接。
    等状态变成已连上后：端口 47999，页面端口 3068，令牌是第一个编的令牌。
    """
    assert keeper.start() is None
    assert keeper.start() is None

    assert len(built.links) == 1
    assert wait_for(keeper, LinkState.CONNECTED) is LinkState.CONNECTED
    assert keeper.port == 47999
    assert keeper.page_port == 3068
    assert keeper.token_to_show() == "InventedKeeperToken_0001_0123456789abcdef"


def test_a_stop_is_seen_as_stopped_and_a_new_start_brings_a_new_token(
    keeper: LinkKeeper, built: Built
) -> None:
    """启动再停止：状态是已停止，那条连接不再运行，令牌也没有了。
    再启动一次，令牌换成第二个编的令牌。
    """
    keeper.start()
    keeper.stop()

    assert keeper.state() is LinkState.STOPPED
    assert not built.links[0].running()
    assert keeper.token_to_show() is None
    keeper.start()
    assert keeper.token_to_show() == "InventedKeeperToken_0002_0123456789abcdef"


def test_the_page_disconnecting_is_seen(keeper: LinkKeeper, built: Built) -> None:
    """连上后，调 `drop_page` 让页面断开：状态变成已断开。"""
    keeper.start()
    wait_for(keeper, LinkState.CONNECTED)

    built.links[0].call("drop_page", {})

    assert wait_for(keeper, LinkState.DISCONNECTED) is LinkState.DISCONNECTED


def test_a_link_killed_in_the_middle_is_seen_as_gone(keeper: LinkKeeper, built: Built) -> None:
    """启动后把连接的子进程杀掉：状态是连接自己没了（`GONE`），端口没有了。"""
    keeper.start()
    process = built.links[0]._process  # noqa: SLF001 - the test kills the child itself
    assert process is not None
    process.kill()
    process.wait()

    assert keeper.state() is LinkState.GONE
    assert keeper.port is None


def test_a_start_that_fails_hands_back_why_and_leaves_nothing_running(
    ledger_folder: Path, node: str
) -> None:
    """`port_in_use` 剧本：启动返回失败原因 `PORT_IN_USE`。
    状态仍是未启动，刚建的那条连接没有在运行。
    """
    built = Built(ledger_folder, node, "port_in_use")
    keeper = LinkKeeper(built.link, plug_for)

    failure = keeper.start()

    assert failure is not None and failure.failure is LinkFailure.PORT_IN_USE
    assert keeper.state() is LinkState.NOT_STARTED
    assert not built.links[0].running()


def test_one_plug_for_each_model_until_the_next_start(keeper: LinkKeeper) -> None:
    """同一个模型名拿到的是同一个插头，换一个模型名拿到另一个。
    再启动一次之后，同一个模型名拿到的是新的插头。
    """
    first = keeper.plug("qwen2.5:7b")

    assert keeper.plug("qwen2.5:7b") is first
    assert keeper.plug("another-model") is not first
    keeper.start()
    assert keeper.plug("qwen2.5:7b") is not first


def test_a_plug_over_no_running_link_says_the_ledger_cannot_be_reached(
    keeper: LinkKeeper,
) -> None:
    """没有连接在跑时，插头列资产报错，错误种类是 `UNREACHABLE`（账本连不上）。"""
    with pytest.raises(LedgerError) as raised:
        keeper.plug("qwen2.5:7b").list_assets()

    assert raised.value.kind is LedgerErrorKind.UNREACHABLE


def test_a_plug_reaches_the_running_link(keeper: LinkKeeper) -> None:
    """启动后，插头列资产能得到答复，假连接答的是空清单。"""
    keeper.start()

    assert keeper.plug("qwen2.5:7b").list_assets() == ()
