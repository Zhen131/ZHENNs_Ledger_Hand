"""这个文件测整个抽取流程（`extract`）：一段话交给假模型，从回复得到买卖草稿和问题清单。
它存在是为了防模型不管怎么答，抽取都不出错。
例如漏掉买卖、把没说的格子填了、或问模型的次数不对。
测的是回来什么结果，和问了模型几次。
所有话和回复都是编的，没有连真的模型。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.ledger_limits import RAW_TEXT_MAX_LENGTH
from ledger_hand.core.numbers import Caution, Doubt
from ledger_hand.core.timeparse import Refusal, TimeCaution
from ledger_hand.core.trade import Side, TimePrecision, TradeDraft
from ledger_hand.core.validation import DraftProblems, Missing, Violation, check_draft
from ledger_hand.extraction.extractor import (
    DEFAULT_ASKS_AGAIN,
    MAX_ASKS_AGAIN,
    Extracted,
    ModelFailed,
    PassageProblem,
    PassageRefused,
    ReplyUnreadable,
)
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.reply_parser import ReplyProblem
from ledger_hand.extraction.reply_table import REPLY_TABLE, Field
from ledger_hand.ports import (
    FinishReason,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    ModelReply,
    ReplyRecord,
    Role,
)
from tests.extraction.scripted_runs import NOW, ZONE, row, run, table

ONE_TRADE = "昨天晚上 9 点 40 在币安买了 0.02 个比特币，价格 94,900，手续费 2 USDT，我觉得要涨"
ONE_ROW = row(
    side="buy",
    coin="比特币",
    quantity="0.02 个比特币",
    price="94,900",
    fee="2 USDT",
    time="昨天晚上 9 点 40",
    platform="币安",
    opinion="我觉得要涨",
)
THREE_TRADES = (
    "今天下午 3 点在 OKX 买了 0.5 ETH，价格 3,420；"
    "sold 120 SOL at 182.4 yesterday, fee 0.3 USDT；"
    "还花 200U 买了 DOGE"
)
THREE_ROWS = (
    row(
        side="buy",
        coin="ETH",
        quantity="0.5 ETH",
        price="3,420",
        time="今天下午 3 点",
        platform="OKX",
    ),
    row(
        side="sell",
        coin="SOL",
        quantity="120 SOL",
        price="182.4",
        fee="0.3 USDT",
        time="yesterday",
    ),
    row(side="buy", coin="DOGE", total="200U"),
)


def extracted(passage: str, *steps: object, **options: object) -> Extracted:
    """这个函数抽取 `passage`，查结果是抽取成功，交回这个结果。"""
    result, _ = run(passage, *steps, **options)  # type: ignore[arg-type]
    assert isinstance(result, Extracted), result
    return result


def issues_of(result: Extracted, kind: IssueKind) -> list[Issue]:
    """这个函数列出结果里某一类的问题。"""
    return [issue for issue in result.issues if issue.kind is kind]


# --- 一笔买卖 -----------------------------------------------------------------


def test_one_trade_becomes_one_draft_with_every_field_converted() -> None:
    """一句话说清一笔买入：0.02 个比特币，成交价 94,900，手续费 2 USDT，昨天晚上 9 点 40。
    抽出 1 份草稿，每格都转成值：数量 0.02、成交价 94900、手续费 2 USDT、币安、备注「我觉得要涨」。
    时间是 2026-10-04 21:40（精确到分钟），原话整段留着，没有问题。
    """
    result = extracted(ONE_TRADE, table(ONE_ROW))

    (draft,) = result.drafts
    assert draft.side is Side.BUY
    assert draft.coin == "BTC"
    assert draft.quantity == Decimal("0.02")
    assert draft.price == Decimal("94900")
    assert draft.total is None
    assert draft.fee == Decimal("2")
    assert draft.fee_coin == "USDT"
    assert draft.quote is None
    assert draft.occurred is not None
    assert draft.occurred.value == datetime(2026, 10, 4, 21, 40, tzinfo=ZoneInfo(ZONE))
    assert draft.occurred.precision is TimePrecision.MINUTE
    assert draft.occurred.time_zone == ZONE
    assert draft.platform == "币安"
    assert draft.note == "我觉得要涨"
    assert draft.raw_text == ONE_TRADE
    assert draft.derived == frozenset()
    assert result.issues == ()


def test_the_draft_of_one_full_trade_passes_the_check() -> None:
    """上面那份草稿过草稿检查，成交金额是 0.02 × 94900 = 1898。"""
    (draft,) = extracted(ONE_TRADE, table(ONE_ROW)).drafts

    record = check_draft(draft, BUILT_IN_ASSETS, NOW)

    assert not isinstance(record, DraftProblems), record
    assert record.total == Decimal("1898")


# --- 三笔买卖 -----------------------------------------------------------------


def test_three_trades_become_three_drafts_that_keep_to_their_own_fields() -> None:
    """一段话三笔：买 0.5 ETH、卖 120 SOL、花 200U 买 DOGE，抽出 3 份草稿，各管各的格子。
    第一笔成交价 3420、平台 OKX、15 点；第二笔成交价 182.4、手续费 0.3 USDT、日期 2026-10-04。
    第三笔只有成交金额 200（单位 U），没有数量、成交价、时间；没有问题。
    """
    result = extracted(THREE_TRADES, table(*THREE_ROWS))

    first, second, third = result.drafts
    assert (first.side, first.coin, first.quantity, first.price) == (
        Side.BUY,
        "ETH",
        Decimal("0.5"),
        Decimal("3420"),
    )
    assert first.fee is None and first.fee_coin is None and first.total is None
    assert first.platform == "OKX"
    assert first.occurred is not None and first.occurred.value.hour == 15
    assert (second.side, second.coin, second.quantity, second.price) == (
        Side.SELL,
        "SOL",
        Decimal("120"),
        Decimal("182.4"),
    )
    assert (second.fee, second.fee_coin, second.platform) == (Decimal("0.3"), "USDT", None)
    assert second.occurred is not None and second.occurred.value == date(2026, 10, 4)
    assert (third.side, third.coin, third.total, third.quote) == (
        Side.BUY,
        "DOGE",
        Decimal("200"),
        "U",
    )
    assert third.quantity is None and third.price is None and third.occurred is None
    assert all(draft.raw_text == THREE_TRADES for draft in result.drafts)
    assert result.issues == ()


# --- 抄的片段不在原话里 -------------------------------------------------------


def test_a_number_the_passage_does_not_hold_leaves_only_that_field_empty() -> None:
    """第二笔的成交价抄成 185.0，原话里没有这个数，只有这一格留空。
    同一笔的数量 120、手续费 0.3 和另外两笔都不受影响，多一条「不在原话里」的问题。
    """
    rows = list(THREE_ROWS)
    rows[1] = {**rows[1], "price": "185.0"}

    result = extracted(THREE_TRADES, table(*rows))

    assert result.drafts[1].price is None
    assert result.drafts[1].quantity == Decimal("120")
    assert result.drafts[1].fee == Decimal("0.3")
    assert result.drafts[0].price == Decimal("3420")
    assert result.drafts[2].total == Decimal("200")
    assert issues_of(result, IssueKind.NOT_IN_PASSAGE) == [
        Issue(kind=IssueKind.NOT_IN_PASSAGE, draft=1, field=Field.PRICE, phrase="185.0")
    ]


@pytest.mark.parametrize(
    ("field", "phrase"),
    [
        ("coin", "Bitcoin"),
        ("quantity", "0.020"),
        ("price", "94900"),
        ("fee", "2.0"),
        ("time", "昨天 21:40"),
        ("platform", "Binance"),
        ("opinion", "看涨"),
        ("price_currency", "dollars"),
        ("fee_currency", "美元"),
    ],
)
def test_any_field_written_differently_from_the_passage_is_left_empty(
    field: str, phrase: str
) -> None:
    """一笔买入里，某一格换成和原话写法不同的片段，9 个格子各试一次。
    这一格有一条问题，指向第 1 份草稿，带着这段片段。
    问题种类是「不在原话里」或「切开了一个数」。
    """
    result = extracted(ONE_TRADE, table({**ONE_ROW, field: phrase}))

    issues = [issue for issue in result.issues if issue.field is Field(field)]
    assert [issue.kind for issue in issues] in (
        [IssueKind.NOT_IN_PASSAGE],
        [IssueKind.CUTS_A_NUMBER],
    )
    assert issues[0].draft == 0
    assert issues[0].phrase == phrase


def test_a_phrase_that_cuts_a_number_is_left_empty() -> None:
    """成交价抄成「94」，是原话里 94,900 的一截，成交价留空，问题种类是「切开了一个数」。"""
    result = extracted(ONE_TRADE, table({**ONE_ROW, "price": "94"}))

    assert result.drafts[0].price is None
    assert issues_of(result, IssueKind.CUTS_A_NUMBER) == [
        Issue(kind=IssueKind.CUTS_A_NUMBER, draft=0, field=Field.PRICE, phrase="94")
    ]


# --- 空的、缺的和多出来的字段 ---------------------------------------------------


def test_empty_text_missing_fields_and_extra_fields_are_all_read() -> None:
    """第一行的成交价是空串，手续费是三个空格，还多了表里没有的 `leverage`；第二行只写了币。
    两行都读成草稿：空串和空格当没说，多的字段不管，没有问题。
    """
    reply = table(
        {"side": "buy", "coin": "比特币", "price": "", "fee": "   ", "leverage": "10x"},
        {"coin": "ETH"},
    )
    passage = "买了比特币，也看了看 ETH"

    result = extracted(passage, reply)

    first, second = result.drafts
    assert (first.side, first.coin, first.price, first.fee) == (Side.BUY, "BTC", None, None)
    assert (second.side, second.coin) == (None, "ETH")
    assert result.issues == ()


# --- 回复不合表的形状 ---------------------------------------------------------


def test_a_bad_first_reply_is_asked_again_and_the_second_is_used() -> None:
    """第一次回复不是 JSON，再问一次，第二次对了，就用第二次。问了模型 2 次，记录有 2 条。"""
    result, model = run(ONE_TRADE, "this is not JSON", table(ONE_ROW))

    assert isinstance(result, Extracted)
    assert result.drafts[0].coin == "BTC"
    assert len(model.calls) == 2
    assert len(result.calls) == 2


def test_two_bad_replies_give_a_clear_answer_and_nothing_raised() -> None:
    """两次回复都读不了（`not JSON` 和被截断的 `{"trades": [`）。
    结果是「回复读不了」，两次原因都是不是 JSON。不抛错，一共问了 2 次（1 次加默认再问的 1 次）。
    """
    result, model = run(ONE_TRADE, "not JSON", '{"trades": [')

    assert result == ReplyUnreadable(
        (ReplyProblem.NOT_JSON, ReplyProblem.NOT_JSON),
        tuple(call.record for call in [_reply(), _reply()]),
    )
    assert len(model.calls) == 1 + DEFAULT_ASKS_AGAIN


def test_asking_again_says_what_was_wrong_and_keeps_everything_else() -> None:
    """第一次回复的 `trades` 不是列表，再问时前面的消息一条不少，只多一条用户消息，说明错在哪。
    两次要求的回复表都是 `REPLY_TABLE`。
    """
    _, model = run(ONE_TRADE, '{"trades": {}}', table(ONE_ROW))

    first, second = model.calls
    assert second.messages[:-1] == first.messages
    note = second.messages[-1]
    assert note.role is Role.USER
    assert ReplyProblem.NO_TRADES_LIST.value in note.content
    assert second.reply_schema == first.reply_schema == REPLY_TABLE


@pytest.mark.parametrize("asks_again", [0, 1, 2, MAX_ASKS_AGAIN])
def test_the_caller_says_how_often_to_ask_again(asks_again: int) -> None:
    """调用方可以定再问几次：0、1、2 和上限 5 次。回复每次都读不了时，一共问「再问次数加 1」次。
    结果是「回复读不了」，问题数和调用数都是这个数，假模型的回复正好用完。
    """
    steps = ["no"] * (asks_again + 1)

    result, model = run(ONE_TRADE, *steps, asks_again=asks_again)

    assert isinstance(result, ReplyUnreadable)
    assert len(result.problems) == len(model.calls) == asks_again + 1
    assert model.steps_left == 0


def test_a_reply_cut_off_at_the_length_limit_is_asked_again() -> None:
    """第一次回复内容对，但因长度限制被截断，所以再问一次；第二次回复对，抽取成功，问了 2 次。"""
    cut = ModelReply(text=table(ONE_ROW), record=_record(FinishReason.LENGTH_LIMIT))

    result, model = run(ONE_TRADE, cut, table(ONE_ROW))

    assert isinstance(result, Extracted)
    assert len(model.calls) == 2


@pytest.mark.parametrize("asks_again", [-1, MAX_ASKS_AGAIN + 1])
def test_asking_again_out_of_range_is_a_mistake_of_the_caller(asks_again: int) -> None:
    """再问次数是 -1，或比上限 5 大 1（6），是调用方写错，抛 `ValueError`。"""
    with pytest.raises(ValueError, match="asks_again"):
        run(ONE_TRADE, asks_again=asks_again)


@pytest.mark.parametrize("asks_again", [True, 1.0, "1", None])
def test_asking_again_must_be_a_whole_number(asks_again: object) -> None:
    """再问次数是 `True`、`1.0`、`"1"`、`None`，都不是整数，抛 `TypeError`。"""
    with pytest.raises(TypeError, match="asks_again"):
        run(ONE_TRADE, asks_again=asks_again)


# --- 话里没有买卖 -------------------------------------------------------------


def test_chatter_with_an_empty_list_gives_no_drafts_and_no_issues() -> None:
    """一句闲聊，没有数字，模型回空列表，结果没有草稿也没有问题，只问了 1 次。"""
    result, model = run("今天行情好无聊，啥也没做，晚上看会儿书", '{"trades": []}')

    assert result == Extracted((), (), (_reply().record,))
    assert len(model.calls) == 1


def test_chatter_with_numbers_and_no_trade_names_the_numbers() -> None:
    """一句闲聊「BTC hit 70k today, not touching it」，模型回空列表。
    没有草稿，有一条「有数没用上」的问题，数是 `70k`。
    """
    result = extracted("BTC hit 70k today, not touching it", '{"trades": []}')

    assert result.drafts == ()
    assert result.issues == (Issue(kind=IssueKind.NUMBERS_LEFT_OVER, numbers=("70k",)),)


# --- 模型漏掉的一笔买卖 -------------------------------------------------------


def test_numbers_of_a_trade_the_model_missed_are_reported() -> None:
    """话里有两笔，模型只回了第一笔（0.1 BTC，成交价 60,000），所以只有 1 份草稿。
    第二笔的数（2 和 3,000）没人用上，记成一条「有数没用上」的问题。
    """
    passage = "买了 0.1 BTC，价格 60,000；又买了 2 ETH，价格 3,000"
    only_first = row(side="buy", coin="BTC", quantity="0.1 BTC", price="60,000")

    result = extracted(passage, table(only_first))

    assert len(result.drafts) == 1
    assert issues_of(result, IssueKind.NUMBERS_LEFT_OVER) == [
        Issue(kind=IssueKind.NUMBERS_LEFT_OVER, numbers=("2", "3,000"))
    ]


def test_a_number_written_twice_needs_two_trades_to_account_for_it() -> None:
    """话里「0.1」写了两次：只回 BTC 一行时，还剩一个 0.1 没用上；回了 BTC 和 ETH 两行就没有了。"""
    passage = "买了 0.1 BTC 和 0.1 ETH"
    btc = row(side="buy", coin="BTC", quantity="0.1 BTC")
    eth = row(side="buy", coin="ETH", quantity="0.1 ETH")

    one = extracted(passage, table(btc))
    both = extracted(passage, table(btc, eth))

    assert issues_of(one, IssueKind.NUMBERS_LEFT_OVER)[0].numbers == ("0.1",)
    assert issues_of(both, IssueKind.NUMBERS_LEFT_OVER) == []


def test_numbers_of_a_copied_time_count_as_used_but_not_those_of_an_unread_quantity() -> None:
    """时间「大概 9 点多」和数量「1,5 个 ETH」都读不出，草稿里这两格都空。
    时间里的 9 算用上了；1,5 没读成数，仍记成「有数没用上」。
    """
    passage = "大概 9 点多买了 1,5 个 ETH"
    reply = table(row(side="buy", coin="ETH", quantity="1,5 个 ETH", time="大概 9 点多"))

    result = extracted(passage, reply)

    assert issues_of(result, IssueKind.NUMBERS_LEFT_OVER) == [
        Issue(kind=IssueKind.NUMBERS_LEFT_OVER, numbers=("1,5",))
    ]
    assert result.drafts[0].quantity is None and result.drafts[0].occurred is None


# --- 核心读不准的片段 ---------------------------------------------------------


def test_a_number_the_core_is_unsure_of_is_left_empty_with_its_reason() -> None:
    """数量「1,5 个 ETH」中间的逗号分不清是小数点还是千分位，数量留空。
    问题有两条：「数拿不准」（原因是分隔符含糊），和「有数没用上」（1,5）。
    """
    passage = "买了 1,5 个 ETH"

    result = extracted(passage, table(row(side="buy", coin="ETH", quantity="1,5 个 ETH")))

    assert result.drafts[0].quantity is None
    assert result.issues == (
        Issue(
            kind=IssueKind.NUMBER_UNSURE,
            draft=0,
            field=Field.QUANTITY,
            phrase="1,5 个 ETH",
            cause=Doubt.AMBIGUOUS_SEPARATOR,
        ),
        Issue(kind=IssueKind.NUMBERS_LEFT_OVER, numbers=("1,5",)),
    )


def test_a_time_the_core_refuses_is_left_empty_with_its_reason() -> None:
    """时间「晚上 12 点」读不成时刻，时间留空，问题种类是「时间读不了」，原因是说法含糊。"""
    passage = "晚上 12 点买了 0.1 BTC"

    result = extracted(passage, table(row(side="buy", coin="BTC", time="晚上 12 点")))

    assert result.drafts[0].occurred is None
    assert issues_of(result, IssueKind.TIME_REFUSED) == [
        Issue(
            kind=IssueKind.TIME_REFUSED,
            draft=0,
            field=Field.TIME,
            phrase="晚上 12 点",
            cause=Refusal.AMBIGUOUS,
        )
    ]


@pytest.mark.parametrize(
    ("phrase", "reason"),
    [("明天", Refusal.IN_THE_FUTURE), ("差不多那会儿", Refusal.UNKNOWN_WORDING)],
)
def test_a_time_in_the_future_or_in_unknown_words_is_left_empty(
    phrase: str, reason: Refusal
) -> None:
    """时间说「明天」（将来）或「差不多那会儿」（不认识的说法），时间都留空。
    第一条问题的原因分别是「将来」和「说法不认识」。
    """
    passage = f"{phrase}买 BTC"

    result = extracted(passage, table(row(side="buy", coin="BTC", time=phrase)))

    assert result.drafts[0].occurred is None
    assert result.issues[0].cause is reason


def test_a_number_that_is_not_a_number_is_left_empty() -> None:
    """成交价抄成「high」，不是数，成交价留空，问题种类是「不是数」，只有这一条。"""
    passage = "price was high, bought ETH"

    result = extracted(passage, table(row(side="buy", coin="ETH", price="high")))

    assert result.drafts[0].price is None
    assert result.issues == (
        Issue(kind=IssueKind.NOT_A_NUMBER, draft=0, field=Field.PRICE, phrase="high"),
    )


def test_a_unit_the_core_does_not_know_leaves_the_number_empty() -> None:
    """数量抄成「5000 sats」，单位 `sats` 核心不认识，数量留空，原因是单位不认识。"""
    passage = "bought 5000 sats worth of BTC"

    result = extracted(passage, table(row(side="buy", coin="BTC", quantity="5000 sats")))

    assert result.drafts[0].quantity is None
    assert result.issues[0].cause is Doubt.UNKNOWN_UNIT


# --- 读出来了，但带提醒 -------------------------------------------------------


def test_a_time_read_with_a_caution_keeps_its_value() -> None:
    """时间「9:40」没说上午还是晚上，仍读成 2026-10-05 09:40，另记一条提醒。"""
    passage = "9:40 买了 0.1 BTC"

    result = extracted(passage, table(row(side="buy", coin="BTC", time="9:40")))

    occurred = result.drafts[0].occurred
    assert occurred is not None
    assert occurred.value == datetime(2026, 10, 5, 9, 40, tzinfo=ZoneInfo(ZONE))
    assert issues_of(result, IssueKind.TIME_CAUTION) == [
        Issue(
            kind=IssueKind.TIME_CAUTION,
            draft=0,
            field=Field.TIME,
            phrase="9:40",
            cause=TimeCaution.NO_HALF_OF_DAY,
        )
    ]


def test_a_half_of_the_day_without_a_clock_time_keeps_the_day() -> None:
    """时间「昨天晚上」没有几点，只保留日期 2026-10-04，另记一条提醒：只说了半天。"""
    passage = "昨天晚上买了 BTC"

    result = extracted(passage, table(row(side="buy", coin="BTC", time="昨天晚上")))

    occurred = result.drafts[0].occurred
    assert occurred is not None and occurred.value == date(2026, 10, 4)
    assert result.issues[0].cause is TimeCaution.ONLY_A_HALF_OF_DAY


def test_a_number_read_with_a_caution_keeps_its_value() -> None:
    """成交价「94.900」按小数读成 94.900，值保留，另记一条提醒：这个点可能是千分位。"""
    passage = "以 94.900 的价格买了 BTC"

    result = extracted(passage, table(row(side="buy", coin="BTC", price="94.900")))

    assert result.drafts[0].price == Decimal("94.900")
    assert result.issues == (
        Issue(
            kind=IssueKind.NUMBER_CAUTION,
            draft=0,
            field=Field.PRICE,
            phrase="94.900",
            cause=Caution.POINT_MAY_BE_THOUSANDS_SEPARATOR,
        ),
    )


# --- 钟走过两遍的那个钟点 ---------------------------------------------------


def test_a_time_the_clocks_showed_twice_is_left_empty_with_both_candidates() -> None:
    """「10 月 25 号凌晨 2 点 30」当天钟走过两遍，时间留空，记一条「两个时刻」的问题。
    当前时刻设成 2026-10-26。两个候选钟面相同，早的偏移 +2 小时，晚的偏移 +1 小时。
    """
    passage = "10 月 25 号凌晨 2 点 30 卖了 1 ETH"
    after_the_change = datetime(2026, 10, 26, 12, 0, tzinfo=ZoneInfo(ZONE))
    reply = table(row(side="sell", coin="ETH", quantity="1 ETH", time="10 月 25 号凌晨 2 点 30"))

    result = extracted(passage, reply, now=after_the_change)

    assert result.drafts[0].occurred is None
    (issue,) = issues_of(result, IssueKind.TWO_TIMES)
    assert (issue.draft, issue.field) == (0, Field.TIME)
    earlier, later = issue.candidates
    assert earlier.value.utcoffset() == timedelta(hours=2)
    assert later.value.utcoffset() == timedelta(hours=1)
    assert earlier.value.replace(tzinfo=None) == later.value.replace(tzinfo=None)


# --- 跟在数后面的单位 ---------------------------------------------------------


def test_a_coin_as_the_unit_of_the_price_becomes_the_pricing_currency() -> None:
    """成交价写成「0.05 BTC」，成交价是 0.05，计价的钱记成 BTC。
    草稿检查报「这个计价的钱不支持」。
    """
    passage = "用 0.05 BTC 一个的价格买了 2 ETH"
    reply = table(row(side="buy", coin="ETH", quantity="2 ETH", price="0.05 BTC"))

    (draft,) = extracted(passage, reply).drafts
    problems = check_draft(draft, BUILT_IN_ASSETS, NOW)

    assert draft.quote == "BTC"
    assert draft.price == Decimal("0.05")
    assert isinstance(problems, DraftProblems)
    assert Violation.UNSUPPORTED_QUOTE in problems.violations


def test_a_word_for_usdt_as_the_unit_of_the_fee_becomes_the_fee_coin() -> None:
    """手续费写成「2 USDT」，手续费是 2，手续费的币是 USDT。"""
    passage = "买了 0.1 BTC，手续费 2 USDT"
    reply = table(row(side="buy", coin="BTC", quantity="0.1 BTC", fee="2 USDT"))

    (draft,) = extracted(passage, reply).drafts

    assert draft.fee == Decimal("2")
    assert draft.fee_coin == "USDT"


# --- 币表里没有的币 -----------------------------------------------------------


@pytest.mark.parametrize("written", ["BONK", "bonk", "Bonk"])
def test_a_coin_outside_the_table_becomes_a_capital_candidate_to_confirm(written: str) -> None:
    """币表里没有的币写成 `BONK`、`bonk`、`Bonk`，草稿里的币都是大写 `BONK`，数量 500。
    草稿检查说缺「币要确认」；抽取本身没有问题。
    """
    passage = f"买了 500 {written}，价格 0.00002"
    reply = table(row(side="buy", coin=written, quantity=f"500 {written}", price="0.00002"))

    result = extracted(passage, reply)
    (draft,) = result.drafts
    problems = check_draft(draft, BUILT_IN_ASSETS, NOW)

    assert draft.coin == "BONK"
    assert draft.quantity == Decimal("500")
    assert isinstance(problems, DraftProblems)
    assert Missing.COIN_CONFIRMATION in problems.missing
    assert result.issues == ()


# --- 不送给模型的话 -----------------------------------------------------------


@pytest.mark.parametrize(
    "passage",
    ["", " ", "\n\t", "\N{IDEOGRAPHIC SPACE}", "\N{BYTE ORDER MARK}", "\N{NO-BREAK SPACE}"],
)
def test_an_empty_passage_is_not_sent(passage: str) -> None:
    """话是空串、空白、全角空格、字节顺序标记、不换行空格，都不送给模型。
    结果是「话被拒」，原因是空，没有调用。
    """
    result, model = run(passage)

    assert result == PassageRefused(PassageProblem.EMPTY)
    assert model.calls == []


@pytest.mark.parametrize(
    "passage",
    [
        # 给每一条起短名：话本身太长，不能当测试名。
        pytest.param("买" * (RAW_TEXT_MAX_LENGTH + 1), id="chinese-one-over"),
        pytest.param("a" * (RAW_TEXT_MAX_LENGTH + 1), id="ascii-one-over"),
        pytest.param("\N{GRINNING FACE}" * (RAW_TEXT_MAX_LENGTH // 2 + 1), id="emoji-one-over"),
        pytest.param("x" * 5_000_000, id="five-million"),
    ],
)
def test_a_passage_longer_than_the_ledger_keeps_is_not_sent(passage: str) -> None:
    """话超过账本存原话的上限（16,384），不送给模型，原因是太长，没有调用。
    四种：16,385 个「买」，16,385 个字母，8,193 个表情（账本数法每个算两个）。
    还有五百万个字母。
    """
    result, model = run(passage)

    assert result == PassageRefused(PassageProblem.TOO_LONG)
    assert model.calls == []


def test_a_passage_just_within_the_limit_is_sent() -> None:
    """话正好 16,384 个「买」，会送给模型，抽取成功，调用 1 次。"""
    passage = "买" * RAW_TEXT_MAX_LENGTH

    result, model = run(passage, '{"trades": []}')

    assert isinstance(result, Extracted)
    assert len(model.calls) == 1


@pytest.mark.parametrize("passage", ["买了 BTC \ud800", "\udc80", "ok\udfffok"])
def test_a_passage_that_is_not_valid_text_is_not_sent(passage: str) -> None:
    """话里夹着孤立的半个字符码（不是合法文字）。
    三种写法都不送给模型，原因是不是合法文字。
    """
    result, model = run(passage)

    assert result == PassageRefused(PassageProblem.NOT_VALID_TEXT)
    assert model.calls == []


# --- 模型接口报的错 -----------------------------------------------------------


@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_an_error_of_the_port_is_handed_back_as_raised_and_not_asked_again(
    kind: ModelErrorKind,
) -> None:
    """模型接口报错，不管是哪一种，都原样交回那个错，不再问。
    没有调用记录，只调用 1 次，后面那条假回复没有用上。
    """
    error = ModelError(kind, "invented failure", status=503, snippet="oops")

    result, model = run(ONE_TRADE, error, table(ONE_ROW))

    assert isinstance(result, ModelFailed)
    assert result.error is error
    assert result.error.kind is kind
    assert result.calls == ()
    assert len(model.calls) == 1
    assert model.steps_left == 1


def test_an_error_after_a_bad_reply_is_handed_back_with_the_record_of_that_reply() -> None:
    """先一次回复不是 JSON，再问时模型超时，交回这个超时的错，带第一次回复的 1 条记录。
    一共调用 2 次，第三条假回复没用上。
    """
    error = ModelError(ModelErrorKind.TIMED_OUT, "invented")

    result, model = run(ONE_TRADE, "not JSON", error, table(ONE_ROW), asks_again=2)

    assert isinstance(result, ModelFailed)
    assert result.error is error
    assert len(result.calls) == 1
    assert len(model.calls) == 2


# --- 发给模型的东西 -----------------------------------------------------------


def test_the_passage_is_sent_unchanged_with_the_table_and_the_callers_parameters() -> None:
    """话原样发给模型，连前后空格、全角数字、换行都不动。最后一条是用户消息，第一条是第一版提示词的指令。
    要求的回复表是 `REPLY_TABLE`，调用方给的参数原样带上。
    """
    parameters = ModelParameters(
        temperature=0.0, top_p=1.0, max_reply_tokens=1024, context_tokens=8192, timeout_seconds=5
    )
    passage = "  买了 ０.１ BTC\n\n价格 6万  "

    _, model = run(passage, '{"trades": []}', parameters=parameters)

    (call,) = model.calls
    assert call.messages[-1].role is Role.USER
    assert call.messages[-1].content == passage
    assert call.messages[0].role is Role.SYSTEM
    assert call.messages[0].content == FIRST_PROMPT.instructions
    assert call.reply_schema == REPLY_TABLE
    assert call.parameters is parameters


def test_without_parameters_the_plugs_defaults_are_left_in_place() -> None:
    """调用方不给参数时，传给模型接口的参数是 `None`，让接口用自己的默认值。"""
    _, model = run(ONE_TRADE, table(ONE_ROW))

    assert model.calls[0].parameters is None


# --- 模型给得古怪的行 ---------------------------------------------------------


def test_a_row_with_every_field_empty_is_left_out_and_noted() -> None:
    """三行里，第一行和第三行全空，只有中间一行有内容：1 份草稿，两条「空行」的问题。"""
    empty = row()

    result = extracted(ONE_TRADE, table(empty, ONE_ROW, empty))

    assert len(result.drafts) == 1
    assert issues_of(result, IssueKind.EMPTY_ROW) == [
        Issue(kind=IssueKind.EMPTY_ROW),
        Issue(kind=IssueKind.EMPTY_ROW),
    ]


def test_a_row_given_twice_is_kept_twice_and_noted() -> None:
    """同一行给了三次，保留 3 份草稿。第二、三份各有一条「和另一份相同」的问题，都指向第 1 份。"""
    result = extracted(ONE_TRADE, table(ONE_ROW, ONE_ROW, ONE_ROW))

    assert len(result.drafts) == 3
    assert issues_of(result, IssueKind.SAME_AS_ANOTHER) == [
        Issue(kind=IssueKind.SAME_AS_ANOTHER, draft=1, same_as=0),
        Issue(kind=IssueKind.SAME_AS_ANOTHER, draft=2, same_as=0),
    ]


def test_a_side_alone_is_a_row_and_stays() -> None:
    """话「卖了」，模型只回买卖方向「卖出」，也是一份草稿：只有卖出和原话。"""
    result = extracted("卖了", table(row(side="sell")))

    assert result.drafts == (TradeDraft(side=Side.SELL, raw_text="卖了"),)


def test_contradicting_fields_go_into_the_draft_as_they_are() -> None:
    """数量和成交价抄的是同一段「0.5 ETH」，草稿里照样都是 0.5。这一步不判矛盾。"""
    passage = "0.5 ETH"
    reply = table(row(coin="ETH", quantity="0.5 ETH", price="0.5 ETH"))

    (draft,) = extracted(passage, reply).drafts

    assert draft.quantity == draft.price == Decimal("0.5")


# --- 调用方的写错 -------------------------------------------------------------


@pytest.mark.parametrize(
    "now", [datetime(2026, 10, 5, 22, 0), "2026-10-05T22:00:00+02:00", date(2026, 10, 5)]
)
def test_a_current_moment_without_an_offset_is_a_mistake_of_the_caller(now: object) -> None:
    """当前时刻不是带偏移的时刻，是调用方写错，抛 `ValueError`。
    三种：没有时区的时刻、一段文字（即使写了 +02:00）、只有日期。
    """
    with pytest.raises(ValueError, match="current moment"):
        run(ONE_TRADE, now=now)


@pytest.mark.parametrize("zone", ["europe/budapest", "localtime", "Factory", "", "UTC+2", None])
def test_a_zone_that_is_not_a_zone_name_is_a_mistake_of_the_caller(zone: object) -> None:
    """时区名不是真的时区名，抛 `ValueError`。
    六种写法：`europe/budapest`（大小写不对）、`localtime`、`Factory`、空串、`UTC+2`、`None`。
    """
    with pytest.raises(ValueError, match="time zone"):
        run(ONE_TRADE, zone=zone)


def test_a_passage_that_is_not_text_is_a_mistake_of_the_caller() -> None:
    """话是字节串（不是文字），是调用方写错，抛 `TypeError`。"""
    with pytest.raises(TypeError):
        run(b"bought BTC")  # type: ignore[arg-type]


def test_the_current_moment_may_be_given_in_any_zone() -> None:
    """当前时刻用 UTC 给，「昨天晚上 9 点 40」仍读成布达佩斯的 2026-10-04 21:40。"""
    in_utc = NOW.astimezone(timezone.utc)

    (draft,) = extracted(ONE_TRADE, table(ONE_ROW), now=in_utc).drafts

    assert draft.occurred is not None
    assert draft.occurred.value == datetime(2026, 10, 4, 21, 40, tzinfo=ZoneInfo(ZONE))


def _record(finish: FinishReason = FinishReason.STOPPED) -> ReplyRecord:
    """这个函数造一条回复记录，结束原因默认是正常结束。"""
    return ReplyRecord(
        model="scripted",
        elapsed_seconds=0.0,
        prompt_tokens=None,
        reply_tokens=None,
        finish=finish,
    )


def _reply() -> ModelReply:
    """这个函数造一条没有内容的模型回复，用来取回复记录。"""
    return ModelReply(text="", record=_record())


# --- 「多少钱一个」：数后面跟着「一个」 ---------------------------------------


@pytest.mark.parametrize(
    ("passage", "price", "expected"),
    [
        ("ETH 3000一个，买了 2 个", "3000", Decimal("3000")),
        ("ETH 13.2一个，买了 2 个", "13.2", Decimal("13.2")),
        ("ETH 150一枚，买了 2 个", "150", Decimal("150")),
        ("ETH 0.42 一个，买了 2 个", "0.42", Decimal("0.42")),
        ("ETH 94900一个，买了 2 个", "94900", Decimal("94900")),
    ],
)
def test_a_price_said_as_so_much_a_piece_is_kept(
    passage: str, price: str, expected: Decimal
) -> None:
    """话里的成交价写成「3000一个」「13.2一个」「150一枚」「0.42 一个」「94900一个」。
    各抄出前面的数，成交价读成这个数，数量 2，没有「切开数」和「有数没用上」的问题。
    """
    reply = table(row(side="buy", coin="ETH", quantity="2 个", price=price))

    result = extracted(passage, reply)

    assert result.drafts[0].price == expected
    assert result.drafts[0].quantity == Decimal("2")
    assert issues_of(result, IssueKind.CUTS_A_NUMBER) == []
    assert issues_of(result, IssueKind.NUMBERS_LEFT_OVER) == []


def test_part_of_a_number_the_core_reads_whole_is_still_cut() -> None:
    """话里的「1千零5」核心读成一个整数，数量抄成其中的「5 个」，是切开了它。
    数量留空，成交价 0.12 不受影响，记一条「切开了一个数」。
    """
    passage = "买了 1千零5 个 DOGE，价格 0.12"
    reply = table(row(side="buy", coin="DOGE", quantity="5 个", price="0.12"))

    result = extracted(passage, reply)

    assert result.drafts[0].quantity is None
    assert result.drafts[0].price == Decimal("0.12")
    assert issues_of(result, IssueKind.CUTS_A_NUMBER) == [
        Issue(kind=IssueKind.CUTS_A_NUMBER, draft=0, field=Field.QUANTITY, phrase="5 个")
    ]


@pytest.mark.parametrize(
    "passage",
    [
        "BTC 9万 4900一个，买了 0.1 个",
        "BTC 9万\t4900一个，买了 0.1 个",
        "BTC 9万\N{IDEOGRAPHIC SPACE}4900一个，买了 0.1 个",
        "BTC 9万 4900，买了 0.1 个",
    ],
)
def test_the_part_after_a_gap_in_a_price_is_cut(passage: str) -> None:
    """话里是「9万 4900」，中间隔着空格、制表符或全角空格，或后面没有「一个」。
    成交价只抄「4900」，成交价留空，记一条「切开了一个数」，数量 0.1 照样保留。
    """
    reply = table(row(side="buy", coin="BTC", quantity="0.1 个", price="4900"))

    result = extracted(passage, reply)

    assert result.drafts[0].price is None
    assert result.drafts[0].quantity == Decimal("0.1")
    assert issues_of(result, IssueKind.CUTS_A_NUMBER) == [
        Issue(kind=IssueKind.CUTS_A_NUMBER, draft=0, field=Field.PRICE, phrase="4900")
    ]


def test_the_whole_price_with_its_gap_is_kept() -> None:
    """成交价抄全「9万 4900」，读成 94900，没有「切开了一个数」。"""
    passage = "BTC 9万 4900一个，买了 0.1 个"
    reply = table(row(side="buy", coin="BTC", quantity="0.1 个", price="9万 4900"))

    result = extracted(passage, reply)

    assert result.drafts[0].price == Decimal("94900")
    assert issues_of(result, IssueKind.CUTS_A_NUMBER) == []
