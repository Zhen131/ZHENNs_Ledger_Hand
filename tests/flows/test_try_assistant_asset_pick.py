"""这个文件测手动试助手的脚本 `scripts/try_assistant.py` 打印「从清单里挑资产」的结果。
没给账本时，脚本用带欧元、收卡的演示账本。挑中了一个名字，就打印挑出的代码和模型摘出的那几个字。
没挑中，就打印原因；接着回答追问时，不再打印这一行。
假模型代替真模型，句子都是编的。
"""

from __future__ import annotations

import io
import json

import pytest

from ledger_hand.flows import conversation
from ledger_hand.ledger.demo_book import demo_ledger
from scripts import try_assistant
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import Step
from tests.flows.scripted_flow import copied, screened, table
from tests.flows.test_conversation_asset_pick import RECORD, row_of, said_as


@pytest.fixture(autouse=True)
def _picking_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """这个固定配置打开助手里「从清单挑资产」这一步；这一步在助手里默认是关的。"""
    monkeypatch.setattr(conversation, "ASSISTANT_PICKS_ASSETS", True)
    # 程序自带的公司名对照表，会在问模型之前就认出这些名字。
    # 这里把它关掉，才走得到这些测试要测的那一步。
    monkeypatch.setattr(conversation, "ASSISTANT_NAME_TABLE", False)


def run(words: list[str], coin: str, picks: list[Step], answers: list[Step] = ()) -> str:  # type: ignore[assignment]
    """这个函数用假模型跑一遍脚本，说 `words`，模型把币读成 `coin`，挑资产照 `picks`。
    返回打印出来的全部文字。给了 `answers` 时，手续费一格留空。
    并改用不收带空格子的卡的演示账本，这样会接着追问手续费。
    """
    row = row_of(coin) if not answers else row_of(coin) | {"fee": ""}
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", words[0].split("，")[0]))],
        extraction=[table(row)],
        picks=picks,
        answers=answers,
    )
    out = io.StringIO()
    # 只有不收带空格子的卡的账本，才会接着追问手续费。
    ledger = demo_ledger() if answers else None
    try_assistant.main(words, out=out, model=model, max_steps=6, ledger=ledger)
    return out.getvalue()


def pick(said: str, code: str) -> str:
    """这个函数造「挑资产」那一步的模型回复：把用户说的 `said` 对到清单里的 `code`。"""
    return json.dumps({"said": said, "code": code}, ensure_ascii=False)


def test_a_name_picked_prints_the_code_and_the_words_picked_out() -> None:
    """用户说「微软的股票」，模型摘出「微软」、挑成 MSFT：脚本打印挑中的代码和摘出的字。
    记下的是买 2 MSFT，成交价 100 USD，成交金额 200 USD，手续费 1 USD。
    """
    printed = run([said_as("微软的股票")], "微软的股票", [pick("微软", "MSFT")])

    assert '  asset picked: "微软的股票" -> MSFT (the model picked out "微软")' in printed
    assert "buy 2 MSFT at 100 USD, total 200 USD, fee 1 USD" in printed


def test_a_name_missed_prints_why() -> None:
    """用户说「特斯拉」，模型说清单里没有，脚本打印没挑中，原因是模型说清单里没有它。"""
    printed = run([said_as("特斯拉")], "特斯拉", [pick("特斯拉", "")])

    assert '  asset not picked: "特斯拉" (the model said the list does not hold it)' in printed


def test_an_answer_that_follows_prints_no_pick_again() -> None:
    """微软那句话没说手续费，助手追问，用户答「1美元」后，「asset picked」这一行只打印了 1 次。"""
    words = said_as("微软").replace("，手续费1美元", "")
    printed = run([words, "1美元"], "微软", [pick("微软", "MSFT")], answers=[copied("1美元")])

    assert printed.count("asset picked:") == 1
