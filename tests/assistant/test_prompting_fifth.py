"""这个文件测助手系统提示词的第五版：它是第四版改了一条规矩。

第四版有一条说，改或删买卖之前先列出买卖。这和改、删工具自己的说明相反，工具说直接调用。
第五版别的行都和第四版一样，只把这一条改成和工具说的一致。
它存在是为了防提示词和工具说明互相矛盾，让模型不知听谁的。
"""

from __future__ import annotations

from ledger_hand.assistant.prompts.assistant_fifth import ASSISTANT_FIFTH
from ledger_hand.assistant.prompts.assistant_fourth import ASSISTANT_FOURTH


def test_the_fifth_version_is_the_fourth_with_one_line_changed() -> None:
    """第五版和第四版行数相同，只有「改或删买卖前，先调用 `list_trades` 找到它」这一行不同。"""
    fourth = ASSISTANT_FOURTH.words.splitlines()
    fifth = ASSISTANT_FIFTH.words.splitlines()

    changed = [index for index, line in enumerate(fourth) if fifth[index] != line]
    assert len(fifth) == len(fourth)
    assert [fourth[index] for index in changed] == [
        "- To change or delete a trade, first call list_trades to find it."
    ]


def test_the_changed_line_says_to_call_the_tools_that_change_straight_away() -> None:
    """改过的那一行，提到改、删两个工具，说「直接调用」，不再提 `list_trades`。

    第五版的名字是「assistant-5」。
    """
    (line,) = [one for one in ASSISTANT_FIFTH.words.splitlines() if one.startswith("- To change")]

    assert "propose_trade_update" in line
    assert "propose_trade_delete" in line
    assert "straight away" in line
    assert "list_trades" not in line
    assert ASSISTANT_FIFTH.name == "assistant-5"
