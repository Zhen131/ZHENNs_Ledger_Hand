"""这个文件测从手写的成绩文件算出的汇总，不用模型，也不用量分程序。

重点是「程序把某一栏留空了」这一项。
要看出模型是不是其实已经抄对了标准答案那句话。
它存在是为了防止这类情况被漏掉或判错。
另有一条看汇总里的用时怎么算。
"""

from __future__ import annotations

from pathlib import Path

from evals.gold import DEBUG_SET, Split, load_set, trade_to_json
from evals.records import append_line, draft_to_json, issue_to_json, read_results
from evals.tables import markdown, summarize
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.reply_table import Field
from tests.evals.builders import draft

D07 = next(s for s in load_set(DEBUG_SET, Split.DEBUG) if s.id == "d07")


def results_file(tmp_path: Path, copied: dict[str, str], issues: list[Issue]) -> Path:
    """写一个手造的成绩文件：只有 d07 一句，一份买 ETH 的草稿，原话和提醒按参数给。"""
    path = tmp_path / "run.jsonl"
    append_line(path, {"record": "run", "set": "debug", "prompt": "first"})
    made = draft(D07.text, side="buy", coin="ETH", time=D07.trades[0].value(Field.TIME))
    append_line(
        path,
        {
            "record": "sentence",
            "id": D07.id,
            "text": D07.text,
            "now": D07.now.isoformat(),
            "zone": D07.zone,
            "language": D07.language.value,
            "group": D07.group.value,
            "kind": None,
            "features": [],
            "gold": [trade_to_json(trade) for trade in D07.trades],
            "result": "extracted",
            "drafts": [draft_to_json(made)],
            "copied": [copied],
            "issues": [issue_to_json(issue) for issue in issues],
            "seconds": 1.5,
        },
    )
    append_line(path, {"record": "end", "finished_at": "x", "seconds_this_session": 1.6})
    return path


def test_a_field_left_empty_though_the_model_copied_the_gold_phrase_is_marked(
    tmp_path: Path,
) -> None:
    """数量一栏被程序留空（原因是抄的数字被切断），而模型抄的「1.2 个」正是标准答案那句。

    汇总里这一栏被标成「抄对了标准答案却被留空」，表里写明有 1 处。
    """
    cut = Issue(kind=IssueKind.CUTS_A_NUMBER, draft=0, field=Field.QUANTITY, phrase="1.2 个")
    path = results_file(tmp_path, {"coin": "ETH", "quantity": "1.2 个", "time": "前天"}, [cut])

    summary = summarize(read_results(path))

    assert summary["left_empty_by_the_program"] == [
        {
            "id": "d07",
            "draft": 1,
            "field": "quantity",
            "copied": "1.2 个",
            "gold_phrase": "1.2 个",
            "reason": "CUTS_A_NUMBER",
            "copied_the_gold_phrase": True,
        }
    ]
    assert "the model's phrase was exactly the gold phrase in 1" in markdown(summary)


def test_a_field_left_empty_after_another_phrase_is_not_marked(tmp_path: Path) -> None:
    """数量一栏被留空，原因是模型抄的「1.2 ETH」不在原话里，它不是标准答案那句，所以不做标记。"""
    wrong = Issue(kind=IssueKind.NOT_IN_PASSAGE, draft=0, field=Field.QUANTITY, phrase="1.2 ETH")
    path = results_file(tmp_path, {"coin": "ETH", "quantity": "1.2 ETH", "time": "前天"}, [wrong])

    rows = summarize(read_results(path))["left_empty_by_the_program"]

    assert isinstance(rows, list)
    assert [(row["reason"], row["copied_the_gold_phrase"]) for row in rows] == [
        ("NOT_IN_PASSAGE", False)
    ]


def test_the_timing_comes_from_the_sentence_lines_and_the_end(tmp_path: Path) -> None:
    """用时从每句的秒数和结尾行算出：1 句、共 1.5 秒，最长和第一句都是 1.5 秒，最后一轮 1.6 秒。"""
    path = results_file(tmp_path, {}, [])

    timing = summarize(read_results(path))["timing"]

    assert timing == {
        "sentences": 1,
        "sum_of_sentence_seconds": 1.5,
        "first_sentence_seconds": 1.5,
        "longest_sentence_seconds": 1.5,
        "finished_at": "x",
        "seconds_of_the_last_session": 1.6,
    }
