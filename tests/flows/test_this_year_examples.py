"""这个文件测改或删一笔买卖时，模型给用户说的日期加了今年年份，是放行还是拦下。
放行时，回话说这个日期按今年读；拦下时，多数告诉用户日期只照原话取。
例外如 C10 只到月、C11 是查账本，回话里两句都没有。
定规矩时的示例表有 C1 到 C19，每一行对应一条测试，编号和表里一样；最后一条另测回话的拼法。
假模型代替真模型；「现在」是布达佩斯的 2026-11-27 18:00，C12 改成 2027-01-02。
假账本里有两笔编的 BTC 买入，日期是 2026-08-03 和 2025-08-03。句子都是编的。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from ledger_hand.assistant.edit_calls import (
    EditCall,
    judge_edit,
    judge_edit_at,
    wrong_parts,
)
from ledger_hand.assistant.outcome import RefusedCall
from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing, TradeFacts
from ledger_hand.core.trade import Side
from ledger_hand.flows.conversation import AssistantChat, Route, Said, say
from ledger_hand.flows.editing import EditEnding
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import Message, Role, ToolCall, ToolReply
from tests.fakes.scripted_model import ScriptedModel, Step, scripted_record

ZONE = "Europe/Budapest"
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=ZoneInfo(ZONE))
THIS_YEAR = "read as this year"
NOT_AS_SAID = "Dates are taken only as you said them"


def _btc(year: int) -> TradeFacts:
    """这个函数造一笔 `year` 年 8 月 3 日买入 0.01 BTC 的买卖，成交价 60000 USDT，成交金额 600。"""
    return TradeFacts(
        occurred=datetime(year, 8, 3, 10, 0, tzinfo=ZoneInfo(ZONE)),
        side=Side.BUY,
        asset="BTC",
        quantity=Decimal("0.01"),
        price=Decimal(60000),
        total=Decimal(600),
        quote="USDT",
        fee=Decimal(0),
        fee_asset="USDT",
        platform="Binance",
        note="",
        raw_text=None,
        zone=ZONE,
        date_only=False,
        cost_rate=None,
    )


def ledger() -> FakeLedger:
    """这个函数造假账本：有 USDT 和 BTC，两笔 BTC 买入，编号 `t-2026`、`t-2025`。"""
    return FakeLedger(
        assets=(
            Asset(
                id="a-usdt",
                code="USDT",
                name="USDT",
                kind=AssetKind.CASH,
                pricing=Pricing.CAN_PRICE,
            ),
            Asset(
                id="a-btc",
                code="BTC",
                name="BTC",
                kind=AssetKind.CRYPTO,
                pricing=Pricing.CANNOT_PRICE,
            ),
        ),  # fmt: skip
        trades=(("t-2026", _btc(2026)), ("t-2025", _btc(2025))),
        prices={},
    )


def _reply(*pairs: tuple[str, dict[str, object]]) -> ToolReply:
    """这个函数造假模型的一次回复：没有文字，只有 `pairs` 里的几个工具调用。"""
    return ToolReply(
        text="",
        calls=tuple(ToolCall(name=name, arguments=arguments) for name, arguments in pairs),
        record=scripted_record(),
    )


def update(period: str, new_value: str = "OKX") -> ToolReply:
    """这个函数造假模型的回复：提议把 `period` 那笔 BTC 的平台改成 `new_value`。"""
    arguments = {"period": period, "asset": "BTC", "field": "platform", "new_value": new_value}
    return _reply(("propose_trade_update", arguments))


def delete(period: str) -> ToolReply:
    """这个函数造假模型的回复：提议删掉 `period` 那笔 BTC。"""
    return _reply(("propose_trade_delete", {"period": period, "asset": "BTC"}))


def talk(said: str, steps: list[Step], now: datetime = NOW) -> tuple[Said, FakeLedger]:
    """这个函数对假账本说一句话，假模型按 `steps` 依次回复，返回这句的结果和账本。"""
    book = ledger()
    result = say(
        AssistantChat(),
        said,
        model=ScriptedModel(steps),
        ledger=book,
        now=now,
        zone=ZONE,
        max_steps=6,
    )
    return result, book


def proposed_on(book: FakeLedger) -> list[str]:
    """这个函数列出账本被调用过的那些「提议」类调用的名字。"""
    return [call for call in book.calls if call.startswith("propose_")]


def told_not_as_said(said: Said, book: FakeLedger, written: str, yours: str) -> None:
    """这个函数确认日期被拦下：由程序接手回话，写明模型写的是 `written`、用户说的是 `yours`。
    回话里没有「按今年读」那句，账本也没收到任何提议。
    """
    assert said.route is Route.TAKEOVER, said.reply
    assert NOT_AS_SAID in said.reply
    assert f'wrote "{written}"' in said.reply and f'you said "{yours}"' in said.reply
    assert THIS_YEAR not in said.reply
    assert proposed_on(book) == []


C1 = "把8月3号那笔BTC买入的平台改成OKX"
C5 = "把8月3号那笔BTC的平台改成OKX"


def test_c1_this_year_put_to_the_users_date_is_let_through() -> None:
    """用户说「8月3号」，模型写成「2026年8月3号」，放行：改的是 `t-2026` 那笔。
    回话里说这个日期按今年（2026）读。
    """
    said, book = talk(C1, [update("2026年8月3号")])

    assert said.edited is not None and said.edited.ending is EditEnding.SENT, said.reply
    assert said.edit_sent is not None and said.edit_sent.trade == "t-2026"
    assert "read as this year (2026)" in said.reply


def test_c2_a_deletion_the_same() -> None:
    """删除也一样：用户说「8月3号」，模型写成「2026年8月3号」，放行，删的是 `t-2026` 那笔。
    回话里也说按今年（2026）读。
    """
    said, book = talk("把8月3号那笔BTC删掉", [delete("2026年8月3号")])

    assert said.edit_sent is not None and said.edit_sent.trade == "t-2026"
    assert "read as this year (2026)" in said.reply


def test_c3_the_users_words_copied_say_nothing_of_a_year() -> None:
    """模型照抄用户的「8月3号」时，改的是 `t-2026` 那笔，回话里没有「按今年读」那句。"""
    said, _ = talk(C1, [update("8月3号")])

    assert said.edit_sent is not None and said.edit_sent.trade == "t-2026"
    assert THIS_YEAR not in said.reply


def test_c4_the_users_own_year_copied_says_nothing_of_a_year() -> None:
    """用户自己说了「2025年8月3号」，模型照抄时，改的是 `t-2025` 那笔，回话里没有「按今年读」。"""
    said, _ = talk("把2025年8月3号那笔BTC的平台改成OKX", [update("2025年8月3号")])

    assert said.edit_sent is not None and said.edit_sent.trade == "t-2025"
    assert THIS_YEAR not in said.reply


def test_c5_another_year_is_held_back_and_said() -> None:
    """用户说「8月3号」，模型写成「2025年8月3号」，不是今年，拦下。
    提示写明模型写的是「2025年8月3号」，用户说的是「8月3号」。
    """
    said, book = talk(C5, [update("2025年8月3号"), update("2025年8月3号")])

    told_not_as_said(said, book, "2025年8月3号", "8月3号")


def test_c6_last_year_said_holds_back_this_year() -> None:
    """用户说了「去年8月3号」，模型写成「2026年8月3号」，不放行，拦下。"""
    said, book = talk(
        "把去年8月3号那笔BTC的平台改成OKX", [update("2026年8月3号"), update("2026年8月3号")]
    )

    told_not_as_said(said, book, "2026年8月3号", "8月3号")


def test_c7_a_year_said_right_before_holds_it_back() -> None:
    """用户说了「2025年8月3号」，模型写成「2026年8月3号」，不放行，拦下。"""
    said, book = talk(
        "把2025年8月3号那笔BTC的平台改成OKX", [update("2026年8月3号"), update("2026年8月3号")]
    )

    told_not_as_said(said, book, "2026年8月3号", "8月3号")


def test_c8_another_day_is_held_back_with_the_whole_sentence() -> None:
    """用户说「8月3号」，模型写成「2026年8月4号」，是另一天，拦下。
    提示里「你说的」写的是用户整句话。
    """
    said, book = talk(C5, [update("2026年8月4号"), update("2026年8月4号")])

    told_not_as_said(said, book, "2026年8月4号", C5)


def test_c9_a_date_written_another_way_is_held_back() -> None:
    """用户说「8月3号」，模型写成「2026-8-3」，换了写法，拦下。提示里写的是用户整句话。"""
    said, book = talk(C5, [update("2026-8-3"), update("2026-8-3")])

    told_not_as_said(said, book, "2026-8-3", C5)


def test_c10_a_month_with_this_year_is_cut_as_before() -> None:
    """用户说「8月3号」，模型写成「2026年8月」，只到月。
    助手说没听清是哪一天的买卖，没有「按今年读」，也没有「日期照原话取」，账本没收到提议。
    """
    said, book = talk(C5, [update("2026年8月")])

    assert said.edited is not None and said.edited.ending is EditEnding.TOLD
    assert said.reply.startswith("I could not tell which day's trade you mean")
    assert THIS_YEAR not in said.reply and NOT_AS_SAID not in said.reply
    assert proposed_on(book) == []


def test_c11_asking_the_ledger_is_not_let_through() -> None:
    """用户问「我8月3号买了哪些BTC」，模型用「2026年8月3号」去查账本，这次调用被拒绝。
    回话里没有「按今年读」，也没有「日期照原话取」。
    """
    said, book = talk(
        "我8月3号买了哪些BTC",
        [
            _reply(("list_trades", {"period": "2026年8月3号", "asset": "BTC"})),
            ToolReply(text="好的。", calls=(), record=scripted_record()),
        ],
    )

    assert said.turn is not None
    refused = said.turn.steps[0].calls[0]
    assert isinstance(refused, RefusedCall)
    assert NOT_AS_SAID not in said.reply and THIS_YEAR not in said.reply


def test_c12_a_year_not_this_one_is_held_back() -> None:
    """「现在」是 2027-01-02 时，模型写的「2026年8月3号」已经不是今年，拦下。"""
    later = datetime(2027, 1, 2, 18, 0, tzinfo=ZoneInfo(ZONE))
    said, book = talk(C1, [update("2026年8月3号"), update("2026年8月3号")], now=later)

    told_not_as_said(said, book, "2026年8月3号", "8月3号")


def test_c13_the_parts_of_a_call_let_through_are_not_wrong() -> None:
    """放行的调用，判出来的时间是用户的「8月3号」，带着今年 2026，时间和新值都不算错。
    不给「现在」和时区时，同一个调用判不出收下的结果。
    """
    call = ToolCall(
        name="propose_trade_update",
        arguments={"period": "2026年8月3号", "asset": "BTC", "field": "platform",
                   "new_value": "OKX"},
    )  # fmt: skip
    said = (C1,)
    taken = judge_edit(call, said, now=NOW, zone=ZONE)
    at = judge_edit_at(call, said, now=NOW, zone=ZONE)
    parts = wrong_parts(call, said, now=NOW, zone=ZONE)

    assert isinstance(taken, EditCall) and isinstance(at, EditCall)
    assert (taken.period, taken.this_year) == ("8月3号", 2026)
    assert at == taken
    assert not parts.period_wrong and not parts.new_value_wrong
    assert not isinstance(judge_edit(call, said), EditCall)


def test_c14_a_day_not_come_yet_this_year_is_held_back() -> None:
    """用户说「12月5号」，模型写成「2026年12月5号」，今年这一天还没到，拦下。
    提示里举的例子日期是「2025年12月5号」。
    """
    said, book = talk("把12月5号那笔BTC删掉", [delete("2026年12月5号"), delete("2026年12月5号")])

    told_not_as_said(said, book, "2026年12月5号", "12月5号")
    assert '"2025年12月5号"' in said.reply


def test_c15_a_day_this_year_has_not_is_held_back() -> None:
    """用户说「2月29号」，模型写成「2026年2月29号」，今年没有这一天，拦下，账本没被查。"""
    said, book = talk("把2月29号那笔BTC删掉", [delete("2026年2月29号"), delete("2026年2月29号")])

    told_not_as_said(said, book, "2026年2月29号", "2月29号")
    assert "list_trades" not in book.calls


def test_c16_last_years_said_apart_holds_it_back() -> None:
    """用户说「去年的8月3号」（中间有个「的」），模型写成「2026年8月3号」，拦下。"""
    said, book = talk(
        "把去年的8月3号那笔BTC的平台改成OKX", [update("2026年8月3号"), update("2026年8月3号")]
    )

    told_not_as_said(said, book, "2026年8月3号", "8月3号")


def test_c17_last_years_in_english_holds_it_back() -> None:
    """用户用英文说「last year's August 3」，模型写成「August 3, 2026」，拦下。"""
    sentence = "change the platform of last year's August 3 BTC trade to OKX"
    said, book = talk(sentence, [update("August 3, 2026"), update("August 3, 2026")])

    told_not_as_said(said, book, "August 3, 2026", "August 3")


def test_c18_another_year_in_english_is_held_back() -> None:
    """用户用英文说「August 3, 2025」，模型写成「August 3, 2026」，拦下。"""
    sentence = "change the August 3, 2025 BTC trade's platform to OKX"
    said, book = talk(sentence, [update("August 3, 2026"), update("August 3, 2026")])

    told_not_as_said(said, book, "August 3, 2026", "August 3")


def test_c19_a_new_value_not_copied_is_still_a_wrong_step() -> None:
    """日期是放行的「2026年8月3号」，但新值写成「Okx交易所」，不是用户说的「OKX」。
    助手说没听清要改成什么，账本没收到提议，回话里没有日期那两句。
    """
    said, book = talk(
        C1, [update("2026年8月3号", new_value="Okx交易所"), update("2026年8月3号", "Okx交易所")]
    )

    assert said.route is Route.TAKEOVER
    assert said.reply.startswith("I could not tell what you want it changed to")
    assert THIS_YEAR not in said.reply and NOT_AS_SAID not in said.reply
    assert proposed_on(book) == []


def test_the_model_ending_in_its_own_words_gets_the_line_added() -> None:
    """模型先写错了日期（2025年8月3号），后来用自己的话「请再说一次。」收尾时：
    回话先是模型的话，再加上「日期照原话取」那一句，写明用户说的是「8月3号」。
    聊天记录里最后一条助手的话就是这整段回话。
    """
    said, _ = talk(
        C5,
        [
            update("2025年8月3号"),
            ToolReply(text="请再说一次。", calls=(), record=scripted_record()),
        ],
    )

    assert said.route is Route.MODEL
    assert said.reply.startswith("请再说一次。\n")
    assert NOT_AS_SAID in said.reply and 'you said "8月3号"' in said.reply
    assert said.state.chat.items[-1] == Message(Role.ASSISTANT, said.reply)
