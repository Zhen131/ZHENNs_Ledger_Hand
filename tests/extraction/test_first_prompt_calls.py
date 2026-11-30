"""这个文件把关：第一版提示词发给模型的东西，必须和当初一模一样。
第一版是后面每一版提示词的比较基准。
所以它发的指令、例子、再问一遍的话和回复表都不许变。
旁边的 `first_prompt_calls.json` 写于提示词版本还不能带自己的回复表之前，从不修改。
这里用现在的代码把同样的调用再做一遍，和那个文件逐字节比。
话和回复都是编的，假模型只记录被问了什么。
"""

from __future__ import annotations

import json
from pathlib import Path

from ledger_hand.extraction.extractor import extract
from ledger_hand.extraction.prompting import build_messages
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.reply_parser import ReplyProblem
from ledger_hand.ports import FinishReason, Message, ModelReply, ReplyRecord
from tests.extraction.scripted_runs import NOW, ZONE, row, table
from tests.fakes.scripted_model import ScriptedModel, Step

SAMPLE = Path(__file__).with_name("first_prompt_calls.json")


def _cut_off(text: str) -> ModelReply:
    """这个函数造一条因长度限制被截断的模型回复。"""
    record = ReplyRecord(
        model="scripted",
        elapsed_seconds=0.0,
        prompt_tokens=None,
        reply_tokens=None,
        finish=FinishReason.LENGTH_LIMIT,
    )
    return ModelReply(text=text, record=record)


# 每个例子：一段话、再问几次，和模型依次给的回复。
_CASES: tuple[tuple[str, int, tuple[Step, ...]], ...] = (
    (
        "今天上午 10 点在 OKX 买了 0.3 ETH，3,150 一个，手续费 0.5U",
        1,
        (
            table(
                row(
                    side="buy",
                    coin="ETH",
                    quantity="0.3 ETH",
                    price="3,150",
                    fee="0.5U",
                    time="今天上午 10 点",
                    platform="OKX",
                )
            ),
        ),
    ),
    (
        "Sold 2,000 ADA at 0.41 yesterday on Kraken",
        1,
        (
            "Here are the trades you asked for.",
            table(
                row(
                    side="sell",
                    coin="ADA",
                    quantity="2,000 ADA",
                    price="0.41",
                    time="yesterday",
                    platform="Kraken",
                )
            ),
        ),
    ),
    (
        "刚 buy 了 50 个 SOL，at 141.2",
        2,
        (
            _cut_off('{"trades": [{"side": "buy", "coin": "SOL", "quan'),
            '{"rows": []}',
            table(row(side="buy", coin="SOL", quantity="50 个 SOL", price="141.2")),
        ),
    ),
)


def _message(message: Message) -> dict[str, str]:
    """这个函数把一条消息写成角色加内容的字典。"""
    return {"role": message.role.value, "content": message.content}


def sample() -> str:
    """这个函数用现在的代码造出第一版提示词的调用，写成样例文件的格式。"""
    extractions: list[dict[str, object]] = []
    for passage, asks_again, steps in _CASES:
        model = ScriptedModel(steps)
        extract(passage, model, now=NOW, zone=ZONE, asks_again=asks_again)
        extractions.append(
            {
                "passage": passage,
                "asks_again": asks_again,
                "calls": [
                    {
                        "messages": [_message(message) for message in call.messages],
                        "reply_schema": call.reply_schema,
                        "parameters": None if call.parameters is None else repr(call.parameters),
                    }
                    for call in model.calls
                ],
            }
        )
    asking_again = [
        {
            "problem": problem.name,
            "messages": [
                _message(message) for message in build_messages(FIRST_PROMPT, _CASES[0][0], problem)
            ],
        }
        for problem in ReplyProblem
    ]
    data = {
        "prompt": FIRST_PROMPT.name,
        "extractions": extractions,
        "asking_again": asking_again,
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def test_the_first_prompt_sends_exactly_what_the_sample_file_holds() -> None:
    """现在造出的调用，和 `first_prompt_calls.json` 逐字节相同。"""
    assert sample().encode("utf-8") == SAMPLE.read_bytes()


def test_the_sample_holds_asking_again_and_every_problem() -> None:
    """样例文件里三段话分别问了 1、2、3 次模型，再问一遍的话，对每种回复问题各有一条。
    每次调用都带着回复表。
    """
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))

    assert [len(case["calls"]) for case in data["extractions"]] == [1, 2, 3]
    assert [entry["problem"] for entry in data["asking_again"]] == [p.name for p in ReplyProblem]
    for case in data["extractions"]:
        for call in case["calls"]:
            assert call["reply_schema"] is not None
