"""这个文件测用另一种钱买卖股票或币的话，助手不会在交给模型之前就拦下。
多数句子用欧元付，也有一句用人民币付、一句是卖出收欧元。
15 句话里，5 句是用户平时的说法，10 句是为这个文件另写的。
每句都对带欧元的演示账本说，模型只会用文字回答。
它存在是为了防把「换汇费」「FX fee」当成换汇，被当成手记的钱的动向拦下。
句子和数字都是编的。
"""

from __future__ import annotations

import pytest

from ledger_hand.flows.conversation import AssistantChat, Route, say
from ledger_hand.ledger.demo_euro import demo_ledger_with_euro
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record

WORDS = ToolReply(text="Noted.", calls=(), record=scripted_record())
SENTENCES = [
    "可口可乐我在2026年的10月6号的晚上20点02分还花了0.46欧买了0.0061629股。当时的股价是落在一股81.13美金。"
    "但是我花的是欧元啊，请注意。然后好像有一个 FX fee，这个好像是汇率转换的费用，是0.01欧元。",
    "可口可乐我在2026年的11月8号的上午9点31分还花了210.6欧买了3.1657591股。当时的股价是落在一股78.97美金。"
    "但是我花的是欧元啊，请注意。然后好像有一个 FX fee，这个好像是汇率转换的费用，是0.32欧元。",
    "苹果我在2026年的9月1号的晚上21点00分还花了223.67欧买了1.0822979股。当时的股价是落在一股230.99美金。"
    "但是我花的是欧元啊，请注意。然后好像有一个 FX fee，这个好像是汇率转换的费用，是0.34欧元。",
    "我在2026年9月3号下午14点55分花了231.61欧元买了1.1283116股苹果，当时股价是一股221.57美金，"
    "另外有一笔换汇费0.35欧元。",
    "我在2026年10月15号晚上21点14分花了128.53欧元买了2.0408163股可口可乐，当时股价是一股73.5美金，"
    "另外有一笔换汇费0.19欧元。",
    "今天15:30花了128欧元买了2股KO，一股69.5美元，换汇费0.19欧元",
    "今天15:30花了128欧元买了2股可口可乐，一股69.5美金，换汇费0.19欧元",
    "今天15:30花了128欧元买了2股KO，换汇费0.19欧元",
    "今天15:30花了100欧元买了3股KO，一股36.2美元，手续费0",
    "今天15:30卖了2股KO，收到130欧元，一股70美元，手续费0",
    "今天上午10点花了95欧元买了0.001个BTC，价格98000 USDT，手续费0",
    "今天15:30花了1000人民币买了1股KO，一股140美元，手续费0",
    "昨天晚上用欧元买了1股苹果，花了210欧，一股230美金，FX fee 0.3欧元",
    "Bought 2 KO shares today at 3:30pm for 128 EUR, 69.5 USD a share, FX fee 0.19 EUR",
    "Paid 95 euros for 0.001 BTC this morning at 98000 USDT, exchange fee 0.2 EUR",
]


@pytest.mark.parametrize("sentence", SENTENCES)
def test_a_sentence_of_euros_paid_goes_to_the_model_with_nothing_about_money_moved(
    sentence: str,
) -> None:
    """这 15 句话各说一遍，都应该走到模型那条路，没有被当成手记的钱的动向。
    回话里也没有「请自己在账本里记那一部分」那句话。
    """
    said = say(
        AssistantChat(),
        sentence,
        model=RoutedModel(tools=[WORDS]),
        ledger=demo_ledger_with_euro().taking_cards(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    assert said.route is Route.MODEL
    assert said.manual is None
    assert "record that part in the ledger yourself" not in said.reply
