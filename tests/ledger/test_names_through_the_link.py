"""这个文件测「程序的对照表认出的名字，怎么经真插头发给账本页面的连接」。
真插头 `LinkLedger` 由一个假连接带着跑。
假连接按抓来的样本答资产清单和持仓，说 `propose_trade_add` 收牌，并拒绝提议。
问过它什么都记下来。模型用脚本演。句子和数字都是编的。
它存在是为了防对照表认出的资产名，发给账本时丢了「推断」标记或理由。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ledger_hand.flows.conversation import AssistantChat, say
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ledger.link_client import ToolAnswer
from ledger_hand.ledger.link_ledger import LinkLedger
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import screened, table
from tests.flows.test_conversation_asset_pick import RECORD, row_of, said_as
from tests.ledger.test_link_ledger import MODEL, TODAY, sample, written_from_the_readme


class CardLink:
    """这个类是假连接：答资产清单和持仓，工具清单说收牌，但提议都答「页面忙」的错。
    问过它的每一次都记下来。
    """

    def __init__(self) -> None:
        self.asked: list[tuple[str, dict[str, Any]]] = []

    def tools(self) -> list[dict[str, Any]]:
        """这个方法列出工具：`propose_trade_add` 收 `trades` 和 `allowUnfinished`。"""
        properties = {"trades": {"type": "array"}, "allowUnfinished": {"type": "boolean"}}
        schema = {"type": "object", "properties": properties}
        return [{"name": "propose_trade_add", "inputSchema": schema}]

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolAnswer:
        """这个方法记下这次调用；列资产和查持仓答抓来的样本，别的调用答「页面忙」的错。"""
        self.asked.append((name, dict(arguments)))
        if name == "list_assets":
            return sample("list-assets")
        if name == "get_positions":
            return sample("positions")
        return written_from_the_readme("PAGE_BUSY", "invented: the page is busy")


def test_a_name_of_the_table_goes_to_the_link_with_the_asset_marked_and_why() -> None:
    """用户说「英伟达的股票」，对照表认出它是 NVDA：没有让模型去写追问用户的问句。
    发给账本的 `propose_trade_add` 里有一张牌，牌的资产（`assetId`）这一格带着标记。
    标记种类是 `inferred`，理由是一句英文，意思是按程序的常见公司名表，把「英伟达的股票」认作 NVDA。
    """
    link = CardLink()
    ledger = LinkLedger(link, model_name=MODEL, today=lambda: TODAY)
    words = said_as("英伟达的股票")
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", words.split("，")[0]))],
        extraction=[table(row_of("英伟达的股票"))],
    )

    said = say(
        AssistantChat(),
        words,
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
        name_table=True,
    )

    assert model.questions.calls == []
    (proposed,) = [arguments for name, arguments in link.asked if name == "propose_trade_add"]
    (card,) = proposed["trades"]
    marks = {mark["field"]: mark for mark in card["fieldMarks"]}
    assert marks["assetId"]["kind"] == "inferred"
    assert marks["assetId"]["reason"] == (
        '"英伟达的股票" was taken as NVDA from the program\'s table of common company names'
    )
    assert said.recorded is not None
