"""这个文件测所有浏览器标签页共用同一个链接看管者，它只建一次，链接也只有一条。

看管者由建零件那段程序里的 `link_keeper` 建。
这里把它换成一个会数调用次数的，交回接着假链接的看管者。
页面用 Streamlit 在整个程序里共用的缓存存着它。
所以重画 10 次、再开第二个标签页，都只建一次；在任一标签页点 Start，只启动一条链接。
还把每张关于链接的话表对着它的枚举走一遍。
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
import streamlit as st

from ledger_hand import wiring
from ledger_hand.ledger.link_failures import LinkFailure
from ledger_hand.ledger.link_keeper import LinkKeeper, LinkState
from ledger_hand.ui.assistant_ledger import KEEPER_KEY
from ledger_hand.ui.assistant_link_panel import START_KEY
from ledger_hand.ui.assistant_link_words import (
    NO_LINK_WORDS,
    START_FAILURES,
    STATE_WORDS,
    not_connected,
)
from ledger_hand.wiring import LinkNotSet
from tests.fakes.routed_model import RoutedModel
from tests.ui.test_page_assistant_link import TOKEN, Fixture, open_page, state_line


class Counted:
    """这个类顶替 `link_keeper`：每被调用一次就数一次，交回同一个看管者。"""

    def __init__(self) -> None:
        self.fixture = Fixture()
        self.built = 0

    def __call__(self) -> LinkKeeper:
        self.built += 1
        return self.fixture.keeper


@pytest.fixture
def counted(monkeypatch: pytest.MonkeyPatch) -> Iterator[Counted]:
    """这个夹具把 `link_keeper` 换成会数数的 `Counted`，用前用后都清一次共用缓存。"""
    made = Counted()
    monkeypatch.setattr(wiring, "link_keeper", made)
    st.cache_resource.clear()
    yield made
    st.cache_resource.clear()


def shared_page(model: RoutedModel) -> object:
    """这个函数造一个标签页，它用程序共用的看管者，不用测试自己放进去的。"""
    page = open_page(model, Fixture())
    del page.session_state[KEEPER_KEY]
    return page.run()


def test_ten_reruns_build_the_keeper_once_and_start_one_link(counted: Counted) -> None:
    """点 Start 后再重画 10 次，看管者只建了 1 次，链接只有 1 条，状态行说已连上。"""
    page = shared_page(RoutedModel())
    page = page.button(key=START_KEY).click().run()  # type: ignore[attr-defined]

    for _ in range(10):
        page = page.run()

    assert counted.built == 1
    assert len(counted.fixture.links) == 1
    assert state_line(page) == f"Assistant link: {STATE_WORDS[LinkState.CONNECTED]}"


def test_two_tabs_see_the_same_keeper_and_the_same_link(counted: Counted) -> None:
    """两个标签页，一个点 Start，另一个重画后也说已连上；看管者和链接各只有 1 个，Start 灰着。"""
    one = shared_page(RoutedModel())
    other = shared_page(RoutedModel())

    one = one.button(key=START_KEY).click().run()  # type: ignore[attr-defined]
    other = other.run()  # type: ignore[attr-defined]

    assert counted.built == 1
    assert len(counted.fixture.links) == 1
    assert state_line(other) == f"Assistant link: {STATE_WORDS[LinkState.CONNECTED]}"
    assert other.button(key=START_KEY).disabled


def test_every_state_every_failed_start_and_every_reason_has_its_sentence() -> None:
    """链接的每种状态、启动失败的每种原因、没法启动的每种原因，话表里都有一句。

    每句都以句号结尾，句子里没有令牌。
    """
    assert set(STATE_WORDS) == set(LinkState)
    assert set(START_FAILURES) == set(LinkFailure)
    assert set(NO_LINK_WORDS) == set(LinkNotSet)
    for sentence in [*STATE_WORDS.values(), *START_FAILURES.values(), *NO_LINK_WORDS.values()]:
        assert sentence.endswith(".")
        assert TOKEN not in sentence


def test_not_connected_names_the_port_and_the_page_port_and_asks_nothing_of_the_model() -> None:
    """账本页没连上时说的话：写明什么都没发、没问模型，并给出账本页地址和接口 47668。"""
    said = not_connected(LinkState.WAITING, 47668, 3068)

    assert said.startswith(
        "Your ledger page is not connected yet, so nothing was sent and the model was not asked."
    )
    assert "http://127.0.0.1:3068" in said
    assert "Enter port 47668" in said
