"""这个文件测「助手页面通往账本页面的路」：保管者给出的插头，和发给账本的牌。
插头通过保管者，去问那条在跑的连接要工具清单。
连接是假连接（`fake_link.py` 的 `samples` 剧本，按顺序放账本的答复），碰不到真账本页面。
清单说 `propose_trade_add` 收 `allowUnfinished` 时，没说手续费的买卖按牌发出，手续费空着。
不收时，照旧问手续费。没有连接在跑时，插头答不收牌，也不记下这个答案。
牌的答复是照账本的说明文档写的，数字都是编的。
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.recorded import RecordEnding
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ledger.link_client import LedgerLink
from ledger_hand.ledger.link_failures import LinkToken
from ledger_hand.ledger.link_keeper import LinkKeeper
from ledger_hand.ledger.link_ledger import LinkLedger, ToolCaller
from ledger_hand.ports import LedgerPort, ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows.scripted_flow import row, screened, table
from tests.ledger.test_link_client import ledger_folder, node, setup

__all__ = ["ledger_folder", "node"]  # 假连接的几个夹具，下面要用。

SAMPLES = Path(__file__).resolve().parent / "samples"
RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
WORDS = "今天上午10点买了0.1个ETH，价格2600 USDT"
CELLS = row(side="buy", coin="ETH", quantity="0.1个ETH", price="2600 USDT", time="今天上午10点")
# 收下一张牌的答复，手续费和手续费币种是空的，写法照账本的说明文档。
CARD_TAKEN = {
    "kind": "result",
    "content": {
        "results": [
            {
                "ok": True,
                "proposalId": "p-invented-1",
                "readyToSave": False,
                "missingFields": ["fee", "feeAssetId"],
                "ledgerProblem": None,
            }
        ]
    },
}


def sample(name: str) -> dict[str, Any]:
    """这个函数读 `samples/` 里一份账本答复里的 `answer` 部分。"""
    answer: dict[str, Any] = json.loads((SAMPLES / f"{name}.json").read_text("utf-8"))["answer"]
    return answer


def plug_for(caller: ToolCaller, model_name: str) -> LedgerPort:
    """这个函数在连接 `caller` 上造账本接口的插头，「今天」固定为 2026-11-24。"""
    return LinkLedger(caller, model_name=model_name, today=lambda: date(2026, 11, 24))


@pytest.fixture
def keeper(ledger_folder: Path, node: str, tmp_path: Path) -> Iterator[LinkKeeper]:
    """这个夹具造一个连着假连接的保管者，假连接按顺序答五条账本的答复。
    测试完把它停掉。
    """
    played = tmp_path / "played.json"
    answers = [
        sample("list-assets"),  # 开始记录
        sample("positions"),  # 市场价……
        sample("list-assets"),  # ……按资产编号取
        sample("list-assets"),  # 牌里要的编号
        CARD_TAKEN,
    ]
    played.write_text(json.dumps(answers), encoding="utf-8")
    base = setup(ledger_folder, node, "samples", FAKE_LINK_SAMPLES=str(played))
    kept = LinkKeeper(lambda: LedgerLink(replace(base, token=LinkToken("K" * 32))), plug_for)
    yield kept
    kept.stop()


def said_through(keeper: LinkKeeper) -> Said:
    """这个函数让用户说的那句「买 0.1 个 ETH，价格 2600 USDT」走完助手的一轮。
    句子里没说手续费，账本用保管者给的插头。
    """
    model = RoutedModel(
        tools=[RECORD], screen=[screened(("spot_trade", "ETH"))], extraction=[table(CELLS)]
    )
    return say(
        AssistantChat(),
        WORDS,
        model=model,
        ledger=keeper.plug("invented-model"),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )


def taking_cards(link: LedgerLink) -> list[dict[str, Any]]:
    """这个函数返回假连接的工具清单，并让 `propose_trade_add` 多收一个 `allowUnfinished` 开关。"""
    tools = copy.deepcopy(link.tools())
    for tool in tools:
        if tool["name"] == "propose_trade_add":
            schema = tool["inputSchema"]
            schema.setdefault("properties", {})["allowUnfinished"] = {"type": "boolean"}
    return tools


def test_a_ledger_page_whose_tools_take_cards_is_sent_a_card_with_the_fee_empty(
    keeper: LinkKeeper, monkeypatch: pytest.MonkeyPatch
) -> None:
    """账本的工具清单收牌时，没说手续费的买卖按牌发出去，一轮的结局是已发送。
    牌里的手续费和手续费币种都是空的；检查结果是没备齐，缺 `fee`、`feeAssetId`。
    回复里也说了这两项是空的。
    """
    assert keeper.start() is None
    link = keeper.running_link()
    assert link is not None
    listed = taking_cards(link)
    monkeypatch.setattr(link, "tools", lambda: listed)

    said = said_through(keeper)

    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT, said.reply
    (card,) = said.recorded.trades
    assert (card.fee, card.fee_asset) == (None, None)
    (check,) = said.recorded.checks
    assert check.ready is False and check.missing == ("fee", "feeAssetId")
    assert "with empty fields: the fee and the fee's money" in said.reply


def test_a_ledger_page_whose_tools_take_no_card_is_asked_the_fee_as_before(
    keeper: LinkKeeper,
) -> None:
    """账本的工具清单不收牌时，助手照旧追问手续费，一轮的结局是追问，什么也没发出去。
    回复里提到手续费。
    """
    assert keeper.start() is None

    said = said_through(keeper)

    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING, said.reply
    assert "fee" in said.reply
    assert said.sent is None


def test_the_plug_asks_the_kept_link_for_its_tools_and_keeps_no_answer_while_none_runs(
    keeper: LinkKeeper, monkeypatch: pytest.MonkeyPatch
) -> None:
    """没有连接在跑时，插头答「不收牌」，而且不留下这个答案。
    启动后工具清单换成收牌的，同一个插头现在答「收牌」，同名再取的插头也一样。
    """
    plug = keeper.plug("invented-model")
    assert plug.takes_unfinished() is False  # 没有连接在跑：不读，也不留答案
    assert keeper.start() is None
    link = keeper.running_link()
    assert link is not None
    listed = taking_cards(link)
    monkeypatch.setattr(link, "tools", lambda: listed)

    assert plug.takes_unfinished() is True  # 同一个插头现在读到了
    assert keeper.plug("invented-model").takes_unfinished() is True
