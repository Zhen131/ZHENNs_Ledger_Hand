"""这个文件管程序里唯一的一条助手连接：按要求启动、停止，并说它现在怎样。

助手页面通过账本的助手连接（link_client.LedgerLink）接上用户的账本页面。
接口是固定的，所以只能开一条连接，所有浏览器标签页共用这一个 LinkKeeper。

- start 新建一条连接（每次换新令牌）并启动。启动不了就把 LedgerLinkError 还回去。
  已经有一条在跑就什么都不做。
- stop 关掉它，之后每个标签页都看到 LinkState.STOPPED。
- state 说它现在怎样（LinkState）。状态读自连接写在标准错误里的行，里面不带账本数据。
- plug 按模型的名字（账本把它写进修改历史）给出账本接口的插头。
  同一个名字在下次启动前总是同一个插头，所以一轮里列出的买卖下一轮还能改。
- port 和 token_to_show 给出要填在账本页面上的接口和令牌，令牌不在别处露面。

start 和 stop 都加锁，两个标签页同时按「启动」只会启动一条连接。
这个文件不读设置和时钟，连接和插头怎么造由外面传进来。
"""

from __future__ import annotations

import enum
import threading
from collections.abc import Callable, Mapping
from typing import Any

from ledger_hand.ledger.link_client import LedgerLink, PageState, ToolAnswer
from ledger_hand.ledger.link_failures import LedgerLinkError, LinkFailure
from ledger_hand.ledger.link_ledger import ToolCaller
from ledger_hand.ports import LedgerPort


class LinkState(enum.Enum):
    """这个枚举说唯一的那条助手连接现在走到哪一步。"""

    NOT_STARTED = "not started"
    STOPPED = "stopped"
    WAITING = "waiting for your ledger page to connect"
    CONNECTED = "connected to your ledger page"
    DISCONNECTED = "your ledger page disconnected"
    GONE = "the assistant link stopped by itself"


class _Current:
    """这个类给比一条连接活得更久的插头用：每次调用都交给当时在跑的那一条。"""

    def __init__(self, keeper: LinkKeeper) -> None:
        self._keeper = keeper

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolAnswer:
        link = self._keeper.running_link()
        if link is None:
            raise LedgerLinkError(LinkFailure.NOT_STARTED)
        return link.call(name, arguments)

    def call_within(self, name: str, arguments: Mapping[str, Any], seconds: float) -> ToolAnswer:
        """这个方法同 call，但最多等 seconds 秒（LedgerLink.call_within）。"""
        link = self._keeper.running_link()
        if link is None:
            raise LedgerLinkError(LinkFailure.NOT_STARTED)
        return link.call_within(name, arguments, seconds)

    def tools(self) -> list[dict[str, Any]]:
        """这个方法返回在跑的连接列出的工具，插头靠它知道账本接受什么。"""
        link = self._keeper.running_link()
        if link is None:
            raise LedgerLinkError(LinkFailure.NOT_STARTED)
        return link.tools()


class LinkKeeper:
    """这个类保管程序唯一的那条助手连接，以及接在它上面的插头。"""

    def __init__(
        self,
        make_link: Callable[[], LedgerLink],
        make_plug: Callable[[ToolCaller, str], LedgerPort],
    ) -> None:
        self._make_link = make_link
        self._make_plug = make_plug
        self._lock = threading.Lock()
        self._link: LedgerLink | None = None
        self._stopped = False
        self._plugs: dict[str, LedgerPort] = {}

    def __repr__(self) -> str:
        return f"LinkKeeper(state={self.state().name})"

    def start(self) -> LedgerLinkError | None:
        """这个方法启动一条新连接，已有一条在跑就不动；启动失败时返回失败原因。"""
        with self._lock:
            if self._link is not None and self._link.running():
                return None
            if self._link is not None:
                self._link.close()
                self._link = None
            link = self._make_link()
            try:
                link.start()
            except LedgerLinkError as error:
                link.close()
                return error
            self._link = link
            self._stopped = False
            self._plugs = {}
            return None

    def stop(self) -> None:
        """这个方法关掉连接（如果启动过）；重复调用没有害处。"""
        with self._lock:
            link, self._link = self._link, None
            if link is not None:
                link.close()
                self._stopped = True
            self._plugs = {}

    def state(self) -> LinkState:
        """这个方法返回连接现在的状态。"""
        link = self._link
        if link is None:
            return LinkState.STOPPED if self._stopped else LinkState.NOT_STARTED
        if not link.running():
            return LinkState.GONE
        page = link.page_state()
        if page is PageState.CONNECTED:
            return LinkState.CONNECTED
        if page is PageState.DISCONNECTED:
            return LinkState.DISCONNECTED
        return LinkState.WAITING

    def running_link(self) -> LedgerLink | None:
        """这个方法返回正在跑的连接，没在跑就返回 None。"""
        link = self._link
        return link if link is not None and link.running() else None

    def plug(self, model_name: str) -> LedgerPort:
        """这个方法按 model_name 返回接在当前连接上的账本接口，每次是同一个。"""
        with self._lock:
            kept = self._plugs.get(model_name)
            if kept is None:
                kept = self._make_plug(_Current(self), model_name)
                self._plugs[model_name] = kept
            return kept

    @property
    def port(self) -> int | None:
        """用户要填在账本页面上的接口，连接在跑时才有。"""
        link = self.running_link()
        return link.port if link is not None else None

    @property
    def page_port(self) -> int | None:
        """账本页面要在哪个接口上打开，连接在跑时才有。"""
        link = self.running_link()
        return link.page_port if link is not None else None

    def token_to_show(self) -> str | None:
        """这个方法返回令牌，只供界面摆在接口旁边给用户看，别处不用。"""
        link = self.running_link()
        return link.token_to_show() if link is not None else None
