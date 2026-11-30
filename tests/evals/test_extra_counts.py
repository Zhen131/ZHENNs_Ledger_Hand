"""这个文件测成绩文件旁边另算的「三项计数」。它用手写的成绩文件，不调用模型也不跑量分程序。

三项是：把成交金额当成交价、只抄了一半（第二种数法）、时间写成了另一种语言。
每个例子怎么算，写在它的注释里；句子全是编的。它存在是为了防止这三项算错，或改动汇总。
"""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

from evals import extra_counts as counting
from evals.records import append_line, draft_to_json, issue_to_json, read_results
from evals.tables import summarize
from ledger_hand.core.trade import TradeDraft
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.reply_table import Field
from tests.evals.builders import NOW, ZONE, draft, on_day

TOTAL_PASSAGE = "Bought 2 SOL for 300 USDT in total, 150 each"
TOTAL_GOLD = {
    "side": "buy",
    "coin": ["SOL", "SOL"],
    "quantity": ["2 SOL", "2"],
    "price": ["150", "150"],
    "total": ["300 USDT", "300"],
    "price_currency": ["USDT", "USDT"],
    "missing": ["FEE", "OCCURRED"],
}


def sentence_line(
    name: str,
    text: str,
    gold: list[dict[str, object]],
    drafts: list[TradeDraft],
    copied: list[dict[str, str]],
    issues: list[Issue] = (),  # type: ignore[assignment]
) -> dict[str, object]:
    return {
        "record": "sentence",
        "id": name,
        "text": text,
        "now": NOW,
        "zone": ZONE,
        "language": "en",
        "group": "scored",
        "kind": None,
        "features": [],
        "gold": gold,
        "result": "extracted",
        "drafts": [draft_to_json(made) for made in drafts],
        "copied": copied,
        "issues": [issue_to_json(issue) for issue in issues],
        "seconds": 1.0,
    }


def counts_of(tmp_path: Path, *lines: dict[str, object]) -> dict[str, object]:
    path = tmp_path / "run.jsonl"
    append_line(path, {"record": "run", "set": "debug", "prompt": "first"})
    for line in lines:
        append_line(path, line)
    append_line(path, {"record": "end", "finished_at": "x", "seconds_this_session": 1.0})
    return counting.extra_counts(read_results(path))


def sol(price: str | None, total: str | None = "300") -> TradeDraft:
    fields: dict[str, object] = {
        "side": "buy",
        "coin": "SOL",
        "quantity": "2",
        "price_currency": "USDT",
    }
    if price is not None:
        fields["price"] = price
    if total is not None:
        fields["total"] = total
    return draft(TOTAL_PASSAGE, **fields)


# --- 把成交金额当成交价 ---------------------------------------------------------------


def test_the_total_copied_as_the_price_counts_once(tmp_path: Path) -> None:
    """模型在成交价栏抄了成交金额的原话「300 USDT」，草稿成交价 300、标准答案的成交价是 150。
    记一次「把成交金额当成交价」，写下句子、栏、抄的话、草稿里的值。
    还写下标准答案里成交金额的原话「300 USDT」和值 300。
    """
    # 模型在成交价栏抄了「300 USDT」，正是标准答案里成交金额的原话。
    # 草稿的成交价是 300，标准答案的成交价是 150。两种判法都说是，只记一次。
    line = sentence_line(
        "a",
        TOTAL_PASSAGE,
        [TOTAL_GOLD],
        [sol("300")],
        [{"coin": "SOL", "quantity": "2 SOL", "price": "300 USDT", "total": "300 USDT"}],
    )

    counts = counts_of(tmp_path, line)

    assert counts["total_as_price"] == [
        {
            "id": "a",
            "text": TOTAL_PASSAGE,
            "draft": 1,
            "field": "price",
            "copied": "300 USDT",
            "got": "300",
            "gold_phrase": "300 USDT",
            "gold": "300",
        }
    ]


def test_the_total_value_as_the_price_counts_though_the_phrase_differs(tmp_path: Path) -> None:
    """模型抄的是「300」，不是成交金额的原话，但草稿成交价 300 等于标准答案的成交金额。也记一次。"""
    # 模型抄的是「300」，不是原话「300 USDT」。草稿的成交价是 300，
    # 等于标准答案的成交金额，而标准答案的成交价是 150：记一次。
    line = sentence_line(
        "b", TOTAL_PASSAGE, [TOTAL_GOLD], [sol("300", None)], [{"price": "300", "coin": "SOL"}]
    )

    counts = counts_of(tmp_path, line)

    assert [case["copied"] for case in counts["total_as_price"]] == ["300"]  # type: ignore[union-attr]


def test_a_right_price_or_a_price_equal_to_the_total_by_the_gold_is_not_counted(
    tmp_path: Path,
) -> None:
    """成交价 150 做对了，不记。买 1 个 ETH 时标准答案的成交价和成交金额都是 3000。

    草稿成交价 3000、模型抄的是「3000」，也不记。
    """
    # 「c」：成交价 150 是对的，不记。「d」：只买 1 个币，标准答案的成交价
    # 和成交金额都是 3000；草稿的成交价 3000 就是标准答案的成交价，
    # 模型抄的是「3000」，不是成交金额的原话「3000 USDT」。
    one_coin = "Bought 1 ETH at 3000, 3000 USDT in all"
    gold = {
        "side": "buy",
        "coin": ["ETH", "ETH"],
        "quantity": ["1 ETH", "1"],
        "price": ["3000", "3000"],
        "total": ["3000 USDT", "3000"],
        "price_currency": ["USDT", "USDT"],
        "missing": ["FEE", "OCCURRED"],
    }
    eth = draft(one_coin, side="buy", coin="ETH", quantity="1", price="3000", total="3000")
    lines = [
        sentence_line("c", TOTAL_PASSAGE, [TOTAL_GOLD], [sol("150")], [{"price": "150"}]),
        sentence_line("d", one_coin, [gold], [eth], [{"price": "3000", "total": "3000 USDT"}]),
    ]

    assert counts_of(tmp_path, *lines)["total_as_price"] == []


def test_no_total_in_the_gold_answer_means_no_count(tmp_path: Path) -> None:
    """标准答案里没有成交金额时，不记「把成交金额当成交价」。"""
    passage = "Bought 2 SOL at 150"
    gold = {
        "side": "buy",
        "coin": ["SOL", "SOL"],
        "quantity": ["2 SOL", "2"],
        "price": ["150", "150"],
        "missing": ["FEE", "OCCURRED"],
    }
    made = draft(passage, side="buy", coin="SOL", quantity="2", price="150")
    line = sentence_line("e", passage, [gold], [made], [{"price": "150"}])

    assert counts_of(tmp_path, line)["total_as_price"] == []


# --- 只抄了一半，第二种数法 ----------------------------------------------------------

SHIB = "刚买了 100 万 SHIB，0.00001 一个"
SHIB_GOLD = {
    "side": "buy",
    "coin": ["SHIB", "SHIB"],
    "quantity": ["100 万 SHIB", "1000000"],
    "price": ["0.00001", "0.00001"],
    "missing": ["FEE", "OCCURRED"],
}
SPACED = "Bought 0.01 BTC at 94 900"
SPACED_GOLD = {
    "side": "buy",
    "coin": ["BTC", "BTC"],
    "quantity": ["0.01 BTC", "0.01"],
    "price": ["94 900", None],
    "missing": ["ONE_MORE_OF_QUANTITY_PRICE_TOTAL", "FEE", "OCCURRED"],
}


def test_a_half_copy_whose_field_came_out_right_counts_the_second_way_only(
    tmp_path: Path,
) -> None:
    """模型抄「100 万 SHIB」里的「100 万」，数量栏草稿是 1000000，做对了。

    汇总的数法（只数没做对的）记 0，第二种数法记 1。
    """
    # 模型抄了「100 万 SHIB」中的「100 万」，草稿里是 1000000，是对的。
    # 汇总的数法（只数没做对的）记 0，第二种数法记 1。
    made = draft(SHIB, side="buy", coin="SHIB", quantity="1000000", price="0.00001")
    line = sentence_line(
        "f", SHIB, [SHIB_GOLD], [made], [{"coin": "SHIB", "quantity": "100 万", "price": "0.00001"}]
    )

    counts = counts_of(tmp_path, line)

    assert counts["half_copies_not_right"] == 0
    (case,) = counts["half_copies_any"]  # type: ignore[misc]
    assert (case["field"], case["copied"], case["gold_phrase"], case["right"]) == (
        "quantity",
        "100 万",
        "100 万 SHIB",
        True,
    )


def test_a_half_copy_left_empty_where_the_gold_is_empty_counts_the_second_way_only(
    tmp_path: Path,
) -> None:
    """模型抄「94 900」里的「900」，程序把成交价留空，标准答案的成交价也是空，所以做对了。

    第二种数法记 1，汇总的数法记 0。
    """
    # 模型抄了「94 900」中的「900」，程序把成交价留空（切断了数字）。
    # 标准答案的成交价也是空，所以是对的。第二种数法记 1，汇总的数法记 0。
    cut = Issue(kind=IssueKind.CUTS_A_NUMBER, draft=0, field=Field.PRICE, phrase="900")
    made = draft(SPACED, side="buy", coin="BTC", quantity="0.01")
    line = sentence_line(
        "g", SPACED, [SPACED_GOLD], [made], [{"quantity": "0.01 BTC", "price": "900"}], [cut]
    )

    counts = counts_of(tmp_path, line)

    assert counts["half_copies_not_right"] == 0
    assert [case["right"] for case in counts["half_copies_any"]] == [True]  # type: ignore[union-attr]


def test_a_half_copy_that_reached_the_draft_counts_both_ways(tmp_path: Path) -> None:
    """模型抄「900」、草稿成交价是 900，而标准答案是空：没做对。两种数法都记 1，只记成交价栏。"""
    # 模型抄了「900」，草稿里是 900，而标准答案是空：编造，没做对。
    # 两种数法都记 1。
    made = draft(SPACED, side="buy", coin="BTC", quantity="0.01", price="900")
    line = sentence_line(
        "h", SPACED, [SPACED_GOLD], [made], [{"quantity": "0.01 BTC", "price": "900"}]
    )

    counts = counts_of(tmp_path, line)

    assert counts["half_copies_not_right"] == 1
    assert [case["field"] for case in counts["half_copies_any"]] == ["price"]  # type: ignore[union-attr]


def test_half_copy_any() -> None:
    """「900」是「94 900」的一部分，两头有空格的「 3 」是「3 w DOGE」的一部分，都算。

    整句抄下来、空的、没有、不是一部分的「1900」，都不算。
    """
    assert counting.half_copy_any("900", "94 900")
    assert counting.half_copy_any(" 3 ", "3 w DOGE")
    assert not counting.half_copy_any("94 900", "94　900")
    assert not counting.half_copy_any("", "94 900")
    assert not counting.half_copy_any(None, "94 900")
    assert not counting.half_copy_any("1900", "94 900")


# --- 时间写成了另一种语言 ------------------------------------------------------------


def test_an_english_time_written_in_chinese_and_the_other_way_round_count(
    tmp_path: Path,
) -> None:
    """英文原话里的时间抄成中文「昨天」，和中文原话里的时间抄成英文「yesterday」，各记一次。

    两边都是英文只是抄得不对（yday）、或时间本来是对的，都不记。
    """
    english = "Sold 3 ETH at 2,400 yesterday"
    chinese = "昨天卖了 3 ETH，2,400 一个"

    def gold(time: str) -> dict[str, object]:
        return {
            "side": "sell",
            "coin": ["ETH", "ETH"],
            "quantity": ["3 ETH", "3"],
            "price": ["2,400", "2400"],
            "time": [time, "2026-10-04", "day"],
            "missing": ["FEE"],
        }

    def made(text: str) -> TradeDraft:
        return draft(text, side="sell", coin="ETH", quantity="3", price="2400")

    def missed(phrase: str) -> Issue:
        return Issue(kind=IssueKind.NOT_IN_PASSAGE, draft=0, field=Field.TIME, phrase=phrase)

    copied = {"coin": "ETH", "quantity": "3 ETH", "price": "2,400"}
    lines = [
        # 「i」：英文的时间写成了中文，记一次。
        sentence_line(
            "i",
            english,
            [gold("yesterday")],
            [made(english)],
            [{**copied, "time": "昨天"}],
            [missed("昨天")],
        ),
        # 「j」：中文的时间写成了英文，记一次。
        sentence_line(
            "j",
            chinese,
            [gold("昨天")],
            [made(chinese)],
            [{**copied, "time": "yesterday"}],
            [missed("yesterday")],
        ),
        # 「k」：不是原话的一部分，但两边都是英文，不记。
        sentence_line(
            "k",
            english,
            [gold("yesterday")],
            [made(english)],
            [{**copied, "time": "yday"}],
            [missed("yday")],
        ),
    ]
    right = draft(
        english, side="sell", coin="ETH", quantity="3", price="2400", time=on_day(date(2026, 10, 4))
    )
    # 「l」：时间是对的，没有问题提示，不记。
    lines.append(
        sentence_line("l", english, [gold("yesterday")], [right], [{**copied, "time": "yesterday"}])
    )

    counts = counts_of(tmp_path, *lines)

    cases = counts["time_in_another_language"]
    assert isinstance(cases, list)
    assert [(case["id"], case["copied"], case["gold_phrase"]) for case in cases] == [
        ("i", "昨天", "yesterday"),
        ("j", "yesterday", "昨天"),
    ]


def test_has_chinese() -> None:
    """「昨天 18:20」含汉字，「yesterday at 18:20」不含。"""
    assert counting.has_chinese("昨天 18:20")
    assert not counting.has_chinese("yesterday at 18:20")


# --- 表格 ----------------------------------------------------------------------------


def test_the_tables_hold_each_count_and_every_case(tmp_path: Path) -> None:
    """表里列出三项计数（这个例子是 1、0、0），也列出每一个具体例子的句子、栏、抄的话和标准答案。"""
    line = sentence_line(
        "a",
        TOTAL_PASSAGE,
        [TOTAL_GOLD],
        [sol("300")],
        [{"coin": "SOL", "quantity": "2 SOL", "price": "300 USDT", "total": "300 USDT"}],
    )
    counts = counts_of(tmp_path, line)

    text = counting.extra_markdown(counts)

    assert "| A total put as the price | 1 |" in text
    assert "| Half copies, any field whose phrase is part of the gold phrase | 0 |" in text
    assert "| A time written in another language | 0 |" in text
    assert f"| a: {TOTAL_PASSAGE} | 1 | price | 300 USDT | 300 | 300 USDT | 300 |" in text


def test_the_counts_leave_the_summary_as_it_is(tmp_path: Path) -> None:
    """算三项计数不会改动汇总。算前算后汇总一样，汇总里也没有「把成交金额当成交价」这一项。"""
    line = sentence_line("a", TOTAL_PASSAGE, [TOTAL_GOLD], [sol("300")], [{"price": "300 USDT"}])
    counts_of(tmp_path, line)
    results = read_results(tmp_path / "run.jsonl")
    before = summarize(results)

    counting.extra_counts(results)

    assert summarize(results) == before
    assert "total_as_price" not in before


def test_the_script_prints_the_tables(tmp_path: Path) -> None:
    """命令行给一份成绩文件时，打印三项计数的表，返回 0；给的文件不存在，返回 2。"""
    line = sentence_line("a", TOTAL_PASSAGE, [TOTAL_GOLD], [sol("300")], [{"price": "300 USDT"}])
    counts_of(tmp_path, line)
    out = io.StringIO()

    assert counting.main([str(tmp_path / "run.jsonl")], out=out) == 0
    assert "#### Three more counts" in out.getvalue()
    assert counting.main([str(tmp_path / "missing.jsonl")], out=io.StringIO()) == 2
