"""这个文件测名字对上的两条路都关掉时，助手和没有这个功能以前一模一样。
两条路是程序自带的名字表，和用户以前回答过的文件。
把 4 句话（微软、特斯拉、谷歌、苹果的股票）各说一遍，有回答的接着回答。
发给模型的每条消息和说出的每句回话，算成一个摘要，和以前的摘要比。
它存在是为了防新功能偷偷改了关着时的任何一个字节。假模型代替真模型。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from ledger_hand.flows.conversation import AssistantChat, say
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import copied, screened, table
from tests.flows.test_conversation_asset_pick import RECORD, row_of, said_as

# 对照用的摘要（SHA-256）。最初用 `transcript` 在提交 9337a7e 的程序上取得，
# 2026-11-28 提交 db705c5 之后重取过一次。
BEFORE_SHA256 = "1040bc12a72b7cc63c995b572d30b97349985e991dfcc130302e5dd632237124"

# 每句话里的名字，和那句之后说的回答。
SAID: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("微软", ("MSFT",)),
    ("特斯拉", ("TSLA",)),
    ("谷歌", ()),
    ("苹果的股票", ("AAPL",)),
)


def transcript(**switches: Any) -> str:
    """这个函数把 `SAID` 里每句话说一遍，返回发给模型的每条消息和每句回话的摘要。
    `switches` 是传给 `say` 的开关。
    """
    seen: list[object] = []
    for coin, answers in SAID:
        words = said_as(coin)
        model = RoutedModel(
            tools=[RECORD],
            screen=[screened(("spot_trade", words.split("，")[0]))],
            extraction=[table(row_of(coin))],
            answers=[copied(answer) for answer in answers],
            # 读不成追问的回复：这次调用照样记下，改用程序自己的话。
            questions=["not a question"] * 4,
        )
        state = AssistantChat()
        for one in (words, *answers):
            said = say(
                state,
                one,
                model=model,
                ledger=demo_ledger(),
                now=INVENTED_NOW,
                zone=INVENTED_ZONE,
                max_steps=6,
                **switches,
            )
            seen.append(said.reply)
            state = said.state
        for call in model.tools.calls:
            seen.append(["tools", repr(call)])
        for kind in ("screen", "extraction", "questions", "answers", "picks"):
            for call in getattr(model, kind).calls:
                seen.append(
                    [kind, [[message.role.value, message.content] for message in call.messages]]
                )
    data = json.dumps(seen, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def test_with_both_off_every_byte_sent_and_said_is_as_before() -> None:
    """名字表关掉、也不给回答文件时，摘要应该和记下的旧摘要一样。"""
    assert transcript(name_table=False, names=None) == BEFORE_SHA256
