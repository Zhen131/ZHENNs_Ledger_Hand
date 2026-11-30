"""这个文件测「提示词版本自己带回复表」：抽取时，把这一版的回复表发给模型。
没写回复表的版本沿用 `REPLY_TABLE` 这同一份，所以第一版发出去的和以前一模一样。
带自己回复表的版本，可以在买卖列表外多包一层键，读回复时那一层键放在一边。
它存在是为了防止换了回复表以后，发错表，或把多出来的键当成错。
原话和回复都是编的。
"""

from __future__ import annotations

import json

from ledger_hand.extraction.extractor import Extracted
from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.reply_table import REPLY_TABLE
from tests.extraction.scripted_runs import row, run

OWN_TABLE = {
    "type": "object",
    "properties": {
        "notes": {"type": "string"},
        "trades": REPLY_TABLE["properties"]["trades"],  # type: ignore[index]
    },
    "required": ["notes", "trades"],
    "additionalProperties": False,
}
WITH_OWN_TABLE = PromptVersion(
    name="own-table",
    instructions=FIRST_PROMPT.instructions,
    examples=(),
    ask_again=FIRST_PROMPT.ask_again,
    reply_table=OWN_TABLE,
)
PASSAGE = "昨天买了 0.2 ETH，价格 3,200"
ROW = row(side="buy", coin="ETH", quantity="0.2 ETH", price="3,200", time="昨天")


def test_a_version_that_names_no_table_keeps_the_reply_table_itself() -> None:
    """没写回复表的版本，用的就是 `REPLY_TABLE` 这同一份，第一版也是。"""
    plain = PromptVersion("plain", "x", (), FIRST_PROMPT.ask_again)

    assert plain.reply_table is REPLY_TABLE
    assert FIRST_PROMPT.reply_table is REPLY_TABLE


def test_the_first_prompt_sends_the_reply_table() -> None:
    """第一版提示词抽取时，发给模型的回复格式就是 `REPLY_TABLE`。"""
    _, model = run(PASSAGE, json.dumps({"trades": [ROW]}))

    (call,) = model.calls
    assert call.reply_schema is REPLY_TABLE


def test_a_version_with_its_own_table_sends_that_table_every_time() -> None:
    """带自己回复表的版本，每次都发它自己的表。
    第一次模型回的不是 JSON，所以问了第二次，两次发的都是那张表。
    """
    _, model = run(
        PASSAGE,
        "not JSON",
        json.dumps({"notes": "one trade", "trades": [ROW]}),
        prompt=WITH_OWN_TABLE,
    )

    assert [call.reply_schema for call in model.calls] == [OWN_TABLE, OWN_TABLE]
    assert all(call.reply_schema is OWN_TABLE for call in model.calls)


def test_a_key_around_the_rows_is_left_aside_and_the_rows_are_read() -> None:
    """回复里多一个 `notes` 键时，放在一边，买卖行照常读。
    读出的草稿和提醒，和没有 `notes` 的回复读出的一样。
    """
    with_notes, _ = run(
        PASSAGE, json.dumps({"notes": "one trade", "trades": [ROW]}), prompt=WITH_OWN_TABLE
    )
    without, _ = run(PASSAGE, json.dumps({"trades": [ROW]}), prompt=WITH_OWN_TABLE)

    assert isinstance(with_notes, Extracted) and isinstance(without, Extracted)
    assert with_notes.drafts == without.drafts
    assert with_notes.issues == without.issues
