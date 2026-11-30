"""这个文件测账本回话以后，助手整条流程各种情况下怎么走。
情况有发送只收下一部分，每条提议带上这次说的原话。
还有账本没及时回答，账本忘了提议。
还有两种资产用同一个代码，列出的买卖被截断。
假账本照真账本的回法回话，或照真账本可能出错的方式出错。
它存在是为了防这些情况下，助手对用户和模型说错话，或把提议重送。
句子、数字和买卖都是编的。
"""

from __future__ import annotations

import json
from datetime import date

from ledger_hand.assistant.lookups import CUT_WORDS, lookup_lines
from ledger_hand.assistant.outcome import Chat, TakenCall
from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing, TradeFilter
from ledger_hand.core.ledger_table import same_codes
from ledger_hand.core.proposals import ProposalStatus
from ledger_hand.flows.conversation import AssistantChat, say
from ledger_hand.flows.editing import EditEnding
from ledger_hand.flows.recorded import LeftOut, RecordEnding
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_ASSETS, INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import LedgerError, LedgerErrorKind
from tests.fakes.scripted_model import ScriptedModel
from tests.fakes.usdt_only import USDT_ONLY_ASSETS, usdt_only_ledger
from tests.flows.scripted_flow import row, table
from tests.flows.test_conversation import RECORD, SPOT, calls, talk
from tests.flows.test_editing import delete
from tests.flows.test_editing import talk as edit_talk

PARTLY = (
    "今天上午9:40在币安买了0.02 BTC，价格94900，手续费0.00002 BTC；"
    "下午2点又卖了5 ETH，价格2700，手续费1.35 USDT"
)
PARTLY_ROWS = table(
    row(
        side="buy",
        coin="BTC",
        quantity="0.02 BTC",
        price="94900",
        fee="0.00002 BTC",
        time="今天上午9:40",
    ),
    row(side="sell", coin="ETH", quantity="5 ETH", price="2700", fee="1.35 USDT", time="下午2点"),
)
ONE = "今天上午9:40在币安买了0.02 BTC，价格94900，手续费2 USDT"
ONE_ROWS = table(
    row(
        side="buy",
        coin="BTC",
        quantity="0.02 BTC",
        price="94900",
        fee="2 USDT",
        time="今天上午9:40",
        platform="币安",
    )
)


class TimingOut(FakeLedger):
    """这个类是一本假账本：每条提议，账本页面都答得太晚。"""

    def _timed_out(self) -> LedgerError:
        return LedgerError(
            LedgerErrorKind.TIMED_OUT,
            "LEDGER_PAGE_TIMEOUT",
            "The ledger page did not answer in time.",
        )

    def propose_add(self, trades, said):  # type: ignore[no-untyped-def]
        self.calls.append("propose_add")
        raise self._timed_out()

    def propose_delete(self, trade_id, said):  # type: ignore[no-untyped-def]
        self.calls.append("propose_delete")
        raise self._timed_out()


class Forgetful(FakeLedger):
    """这个类是一本假账本：页面重新载入过，它不再认得任何一条提议。"""

    def proposal_status(self, proposal_id):  # type: ignore[no-untyped-def]
        raise LedgerError(LedgerErrorKind.RESULT_UNKNOWN, "PROPOSAL_NOT_FOUND", "找不到这条提议。")


# --- 发送只收下一部分 -----------------------------------


def test_one_trade_taken_and_one_turned_down_is_said_as_part_sent_never_all_or_none() -> None:
    """两笔里账本收下第 1 笔买入、退回第 2 笔卖出时，结局应该是「只送出一部分」。
    回话以「Only part of this was sent」开头，第 2 笔的那行写着卖出超过当时持有。
    提议 `proposal-1` 在账本里还在等确认。
    """
    ledger = usdt_only_ledger()

    (said,), _, _ = talk(
        PARTLY, tools=[RECORD], screen=[SPOT], extraction=[PARTLY_ROWS], ledger=ledger
    )

    assert said.recorded is not None
    assert said.recorded.ending is RecordEnding.PARTLY_SENT
    assert said.sent is not None and said.sent.proposals == ("proposal-1",)
    lines = said.reply.splitlines()
    assert lines[0].startswith("Only part of this was sent")
    assert "Trade 1 waits in the ledger to be confirmed (proposal-1)." in lines
    assert any(line.startswith("Trade 2: With this, a sell") for line in lines)
    assert said.state.chat.proposals == (("proposal-1",),)
    assert ledger.proposal_status("proposal-1").status is ProposalStatus.PENDING
    # 交给模型的结局是 `partly_sent`。
    handed = json.loads(said.turn.steps[-1].calls[0].result)  # type: ignore[union-attr]
    assert handed["status"] == "partly_sent"


def test_where_the_last_sending_stands_asks_every_proposal_it_left() -> None:
    """上次送出 2 条提议，其中 `proposal-1` 已保存。用户追问后，应该每条都去账本查一次。
    交给模型的总状态是 `mixed`，里面 `proposal-1` 是已保存、`proposal-2` 还在等。
    """
    ledger = usdt_only_ledger()
    (first,), _, _ = talk(
        PARTLY.replace("卖了5 ETH", "买了0.5 ETH"),
        tools=[RECORD],
        screen=[SPOT],
        extraction=[PARTLY_ROWS.replace('"sell"', '"buy"').replace('"5 ETH"', '"0.5 ETH"')],
        ledger=ledger,
    )
    assert first.sent is not None and first.sent.proposals == ("proposal-1", "proposal-2")
    ledger.save("proposal-1")
    ledger.calls.clear()

    said = say(
        first.state,
        "刚才那两笔怎么样了",
        model=ScriptedModel([calls("get_proposal_status"), "One saved, one waiting."]),
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    assert ledger.calls == ["proposal_status", "proposal_status"]
    (taken,) = said.turn.steps[0].calls  # type: ignore[union-attr]
    assert isinstance(taken, TakenCall)
    handed = json.loads(taken.result)
    assert handed["proposal"] == "proposal-1"
    assert handed["status"] == "mixed"
    assert handed["proposals"] == [
        {"proposal": "proposal-1", "status": "saved"},
        {"proposal": "proposal-2", "status": "pending"},
    ]


# --- 这次说的原话跟着每条提议走 -------------------------


def test_a_call_to_record_carries_the_users_words_once_as_said() -> None:
    """用户说一句买入，记账送出提议时，账本收到的原话应该正好是这一句，只一次。"""
    ledger = usdt_only_ledger()

    talk(ONE, tools=[RECORD], screen=[SPOT], extraction=[ONE_ROWS], ledger=ledger)

    assert ledger.said == [ONE]


def test_a_deletion_carries_the_sentence_said_now_not_the_words_the_trade_came_from() -> None:
    """用户说「把9月25号那笔ADA删掉」，送出删除提议时，账本收到的原话应该是这一句。"""
    sentence = "把9月25号那笔ADA删掉"

    (said,), _, ledger = edit_talk(sentence, steps=[delete(period="9月25号", asset="ADA")])

    assert said.edit_sent is not None
    assert ledger.said == [sentence]


def test_a_trade_picked_by_its_number_carries_the_sentence_that_asked_for_the_change() -> None:
    """用户说「把10月6号那笔删掉」，再回「2」选定一笔后，账本收到的原话应该仍是第一句。"""
    sentence = "把10月6号那笔删掉"
    ledger = FakeLedger()
    (first,), _, _ = edit_talk(sentence, steps=[delete(period="10月6号")], ledger=ledger)

    said = say(
        first.state,
        "2",
        model=ScriptedModel([]),
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    assert said.edit_sent is not None
    assert ledger.said == [sentence]


# --- 账本没及时回答的提议不重送 -------------


def test_a_proposal_to_record_not_answered_in_time_may_be_waiting_and_is_not_sent_again() -> None:
    """账本对记账提议答得太晚时，结局应该是「可能已送出」，提议只送过 1 次。
    回话说它可能已经在等了，指向待确认列表，没有「请再试一次」，也没有送出记录。
    """
    ledger = TimingOut(assets=USDT_ONLY_ASSETS)

    (said,), _, _ = talk(ONE, tools=[RECORD], screen=[SPOT], extraction=[ONE_ROWS], ledger=ledger)

    assert said.recorded is not None
    assert said.recorded.ending is RecordEnding.MAYBE_SENT
    assert ledger.calls.count("propose_add") == 1
    assert "may already be waiting there" in said.reply
    assert "pending list" in said.reply
    assert "Please try again" not in said.reply
    assert said.sent is None


def test_a_deletion_not_answered_in_time_is_not_sent_again_and_says_to_look() -> None:
    """账本对删除提议答得太晚时，结局应该是「可能已送出」，删除提议只送过 1 次。
    回话里指向待确认列表。
    """
    ledger = TimingOut()

    (said,), _, _ = edit_talk(
        "把9月25号那笔ADA删掉", steps=[delete(period="9月25号", asset="ADA")], ledger=ledger
    )

    assert said.edited is not None
    assert said.edited.ending is EditEnding.MAYBE_SENT
    assert ledger.calls.count("propose_delete") == 1
    assert "pending list" in said.reply


# --- 账本忘了的提议，不说成没保存 ---------


def test_a_proposal_the_ledger_forgot_is_told_to_the_model_as_unknown_not_as_unsaved() -> None:
    """账本认不得上一条提议时，交给模型的错误码应该是 `PROPOSAL_NOT_FOUND`。
    带的说明写明，找不到不等于没保存。
    """
    ledger = Forgetful()

    said = say(
        AssistantChat(chat=Chat(proposals=(("proposal-4",),))),
        "刚才那笔保存了吗",
        model=ScriptedModel([calls("get_proposal_status"), "Please look at the ledger."]),
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    (taken,) = said.turn.steps[0].calls  # type: ignore[union-attr]
    handed = json.loads(taken.result)
    assert handed["code"] == "PROPOSAL_NOT_FOUND"
    assert handed["message"] == "找不到这条提议。"
    assert "does not mean it was not saved" in handed["what_it_means"]


# --- 两种资产用同一个代码 ------------------------------------

TWINS = (
    *INVENTED_ASSETS,
    Asset(id="asset-coin-ab", code="AB", name="Abacus coin", kind=AssetKind.CRYPTO,
          pricing=Pricing.CANNOT_PRICE),
    Asset(id="asset-stock-ab", code="AB", name="Abacus Inc", kind=AssetKind.STOCK,
          pricing=Pricing.CANNOT_PRICE),
)  # fmt: skip


def test_two_assets_sharing_a_code_are_both_kept_and_named() -> None:
    """一个币和一只股票都叫 AB 时，应该找出 1 组同代码资产，两个资产都在里面。"""
    (same,) = same_codes(TWINS)

    assert same.code == "AB"
    assert [asset.id for asset in same.assets] == ["asset-coin-ab", "asset-stock-ab"]


def test_a_question_about_a_code_two_assets_share_looks_nothing_up_and_names_both() -> None:
    """用户问「我10月的AB交易」而 AB 有两种资产时，不应该去账本查买卖。
    回话里要把两个都点名，并说分不清是哪一个。
    """
    ledger = FakeLedger(assets=TWINS)

    said = say(
        AssistantChat(),
        "我10月的AB交易",
        model=ScriptedModel([calls("list_trades", period="10月", asset="AB")]),
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    assert "list_trades" not in ledger.calls
    assert "Abacus coin (crypto) and Abacus Inc (stock)" in said.reply
    assert "cannot tell which one you mean" in said.reply


def test_a_trade_of_a_code_two_assets_share_is_not_sent_and_both_are_named() -> None:
    """用户记一笔买 100 个 AB（成交价 2 USDT、手续费 0.1 USDT），而 AB 有两种资产时，
    不应该送出提议；这笔买卖被记为因「同一个代码」退回，回话里两个资产都点名。
    """
    assets = tuple(asset for asset in TWINS if asset.code != "USD") + tuple(
        asset for asset in USDT_ONLY_ASSETS if asset.code == "USD"
    )
    ledger = FakeLedger(assets=assets)
    words = "今天上午9:40买了100个AB，价格2 USDT，手续费0.1 USDT"
    rows = table(
        row(side="buy", coin="AB", quantity="100个AB", price="2 USDT", fee="0.1 USDT",
            time="今天上午9:40")
    )  # fmt: skip

    (said,), _, _ = talk(words, tools=[RECORD], screen=[SPOT], extraction=[rows], ledger=ledger)

    assert said.recorded is not None
    assert "propose_add" not in ledger.calls
    assert [trade.why for trade in said.recorded.left_out] == [LeftOut.SAME_CODE]
    assert "Abacus coin (crypto) and Abacus Inc (stock)" in said.reply


# --- 账本最多列出多少笔买卖 ------------------------------------------


def test_a_list_cut_at_the_most_listed_says_so_to_the_user_and_to_the_model() -> None:
    """账本最多只列 3 笔，而符合条件的不止 3 笔时，结果应该标成「被截断」。
    给用户看的话里要有截断的提示；交给模型的数据写着只取了最近 2000 笔，共 3 笔。
    """
    ledger = FakeLedger(most_listed=3)

    said = say(
        AssistantChat(),
        "我所有的交易",
        model=ScriptedModel([calls("list_trades"), "Done."]),
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    (lookup,) = said.turn.lookups  # type: ignore[union-attr]
    assert lookup.cut and lookup.trade_count == 3
    assert CUT_WORDS in lookup_lines(lookup)
    assert "2000" in CUT_WORDS
    handed = json.loads(said.turn.steps[0].calls[0].result)  # type: ignore[union-attr]
    assert handed["only_the_latest_taken"] == 2000
    assert handed["trade_count"] == 3


def test_a_list_in_full_has_no_cut_mark() -> None:
    """查 2026-10-06 这一天，账本列全了 2 笔买卖时，结果不应该标成「被截断」。"""
    found = FakeLedger().list_trades(
        TradeFilter(first_day=date(2026, 10, 6), last_day=date(2026, 10, 6))
    )

    assert not found.cut
    assert len(found.trades) == 2
