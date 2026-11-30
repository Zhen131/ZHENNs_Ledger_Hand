"""这个文件测 Assistant 页和真的建零件流程配在一起时的三件事。

一是流程造出演示账本，并读到助手一轮最多问几次模型。
二是在 Settings 页改了设置、零件重建后，演示账本和账本里的提议、买卖还在。
三是助手一轮的次数设得不合格时，只有 Assistant 页停下。
它存在是为了防设置一改，演示账本被换掉；或一个设置错误拖垮 Record 页。
话、回复和买卖都是编的，只有模型和时钟换成了假的。
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ledger_hand.core.ledger_records import TradeFilter
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolCall, ToolReply
from ledger_hand.settings import ASSISTANT_STEPS_VARIABLE, Variable
from ledger_hand.ui.assistant_cards import save_key
from ledger_hand.ui.session import BUILDER_KEY, PARTS_KEY
from ledger_hand.wiring import Parts, assemble
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows.scripted_flow import row, screened, table
from tests.ui.app_harness import APP_FILE
from tests.ui.assistant_harness import card_text, say_on_page, to_assistant
from tests.ui.page_harness import apply, set_setting, to_settings

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
SHARES = "今天15:30在IBKR买了2股MSFT，410美元一股，手续费1美元"
SHARES_ROW = row(
    side="buy",
    coin="MSFT",
    quantity="2股",
    price="410美元",
    fee="1美元",
    time="今天15:30",
    platform="IBKR",
)


class ScriptedBuilds:
    """这个类是页面要零件时用的建造办法：先走真的建零件流程，再把模型、时钟换成假的。"""

    def __init__(self, model: RoutedModel) -> None:
        self.model = model
        self.built: list[Parts] = []

    def __call__(self, changes: Mapping[Variable, str]) -> Parts:
        parts = dataclasses.replace(
            assemble(changes), model=self.model, clock=lambda: INVENTED_NOW, zone=INVENTED_ZONE
        )
        self.built.append(parts)
        return parts


def test_the_wiring_module_builds_the_demo_ledger_and_the_steps(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里设助手一轮最多 4 次时，建出的零件带演示账本，次数就是 4。"""
    monkeypatch.setenv(ASSISTANT_STEPS_VARIABLE, "4")

    parts = assemble()

    assert isinstance(parts.ledger, FakeLedger)
    assert parts.ledger_kind is LedgerKind.DEMO
    assert parts.assistant_steps == 4


def test_a_setting_changed_keeps_the_demo_ledger_its_proposal_and_its_saved_trade(
    bare_machine: Path,
) -> None:
    """记一笔 MSFT 买入并存下后，在 Settings 页把「Time to wait for a reply」改成 45。

    零件重建了一次，但还是原来那本演示账本：提议卡片显示「Status: saved」，账本里的买卖笔数没变。
    """
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", "今天15:30在IBKR买了2股MSFT"))],
        extraction=[table(SHARES_ROW)],
    )
    builds = ScriptedBuilds(model)
    page = AppTest.from_file(str(APP_FILE), default_timeout=30)
    page.session_state[BUILDER_KEY] = builds
    page = to_assistant(page.run())
    page = say_on_page(page, SHARES)
    ledger = builds.built[0].ledger
    assert isinstance(ledger, FakeLedger)
    page = page.button(key=save_key("proposal-1")).click().run()
    trades = len(ledger.list_trades(TradeFilter()).trades)

    page = to_settings(page)
    page = set_setting(page, Variable.TIMEOUT_SECONDS, "45")
    page = apply(page)
    page = to_assistant(page)

    assert len(builds.built) == 2
    assert builds.built[1].ledger is not ledger
    assert page.session_state[PARTS_KEY].ledger is ledger
    assert "Status: saved" in card_text(page, "proposal-1")
    assert len(ledger.list_trades(TradeFilter()).trades) == trades


def test_a_refused_step_limit_stops_the_assistant_page_alone(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里把助手一轮的次数设成 99（超出允许范围）。Record 页没有红字，聊天框还在。

    Assistant 页顶上出现以「The assistant cannot start:」开头的提醒，聊天框是灰的，模型没被问过。
    """
    monkeypatch.setenv(ASSISTANT_STEPS_VARIABLE, "99")
    model = RoutedModel()
    page = AppTest.from_file(str(APP_FILE), default_timeout=30)
    page.session_state[BUILDER_KEY] = ScriptedBuilds(model)
    page = page.run().switch_page("record_page.py").run()

    assert list(page.error) == []
    assert [box.key for box in page.chat_input] == ["chat_input"]

    page = to_assistant(page)
    notice = str(page.container(key="assistant_notice").warning[0].value)
    assert notice.startswith("The assistant cannot start:")
    assert ASSISTANT_STEPS_VARIABLE in notice
    assert page.chat_input(key="assistant_chat_input").proto.disabled
    assert model.tools.calls == []
