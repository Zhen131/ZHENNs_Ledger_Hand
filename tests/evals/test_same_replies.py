"""这个文件测把两次量分逐句对照。
对照两件事：模型的回复一样不一样，程序做出的草稿和提醒一样不一样。
对照的是手写的成绩文件。
它存在是为了把「模型回复变了」和「回复没变、但程序改了所以草稿变了」分开看。
"""

from __future__ import annotations

import io
from pathlib import Path

from evals import same_replies
from evals.gold import DEBUG_SET, Split, load_set, trade_to_json
from evals.records import append_line, draft_to_json, read_results
from tests.evals.builders import draft

SENTENCES = {s.id: s for s in load_set(DEBUG_SET, Split.DEBUG)}


def results(tmp_path: Path, name: str, lines: list[tuple[str, str, str | None]]) -> Path:
    """写一个手造的成绩文件。每项是句子编号、模型回复原文、草稿的买卖方向（没有草稿就是空）。"""
    path = tmp_path / name
    append_line(path, {"record": "run", "set": "debug", "prompt": "first"})
    for sentence_id, reply, side in lines:
        sentence = SENTENCES[sentence_id]
        drafts = [] if side is None else [draft_to_json(draft(sentence.text, side=side))]
        append_line(
            path,
            {
                "record": "sentence",
                "id": sentence.id,
                "text": sentence.text,
                "now": sentence.now.isoformat(),
                "zone": sentence.zone,
                "language": sentence.language.value,
                "group": sentence.group.value,
                "kind": None,
                "features": [],
                "gold": [trade_to_json(trade) for trade in sentence.trades],
                "result": "extracted",
                "replies": [reply],
                "drafts": drafts,
                "copied": [{} for _ in drafts],
                "issues": [],
                "seconds": 1.0,
            },
        )
    append_line(path, {"record": "end", "finished_at": "x", "seconds_this_session": 1.0})
    return path


def test_same_replies_other_replies_and_other_drafts_are_told_apart(tmp_path: Path) -> None:
    """两次各三句：d01 回复和草稿都一样；d02 回复一样、草稿方向不同（卖变买）；d24 回复不同。

    对照结果是共 3 句、回复相同 2 句、不同 1 句，回复相同但草稿不同的有 1 句。
    """
    earlier = results(
        tmp_path, "a.jsonl", [("d01", "r1", "buy"), ("d02", "r2", "sell"), ("d24", "r3", None)]
    )
    later = results(
        tmp_path, "b.jsonl", [("d01", "r1", "buy"), ("d02", "r2", "buy"), ("d24", "other", None)]
    )

    compared = same_replies.compare_runs(read_results(earlier), read_results(later))

    assert (compared["sentences"], compared["same_replies"], compared["different_replies"]) == (
        3,
        2,
        1,
    )
    assert compared["same_replies_other_drafts"] == 1
    rows = compared["differences"]
    assert isinstance(rows, list)
    assert [(row["id"], row["same_replies"], row["same_drafts_and_issues"]) for row in rows] == [
        ("d02", True, False),
        ("d24", False, True),
    ]


def test_the_table_and_the_script(tmp_path: Path) -> None:
    """两次各一句 d24、回复相同时，程序返回 0，表里一行是共有 1 句、回复相同 1 句、其余两列为 0。

    其中一个成绩文件不存在时，返回 2。
    """
    earlier = results(tmp_path, "a.jsonl", [("d24", "r", None)])
    later = results(tmp_path, "b.jsonl", [("d24", "r", None)])
    out = io.StringIO()

    assert same_replies.main([str(earlier), str(later)], out=out) == 0
    assert "| 1 | 1 | 0 | 0 |" in out.getvalue()
    assert same_replies.main([str(earlier), str(tmp_path / "none")], out=io.StringIO()) == 2
