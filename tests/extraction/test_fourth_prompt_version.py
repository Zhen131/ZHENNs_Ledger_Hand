"""这个文件测第四版提示词（`fourth`）的构成：第一版的指令，加第二版的两条规矩，再加新例子。
它存在是为了防第四版悄悄变了样。
例如规矩被抄成另一份，或例子、再问一遍的话、回复表和第一版对不上。
那样用它测出的结果，就没法和第一版比。
所有话都是编的，不向任何模型发东西。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from ledger_hand.extraction import prompts
from ledger_hand.extraction.extractor import Extracted
from ledger_hand.extraction.prompting import build_messages, example_reply
from ledger_hand.extraction.prompts import fourth, fourth_examples, second, third
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.first_examples import FIRST_EXAMPLES
from ledger_hand.extraction.reply_table import REPLY_TABLE
from ledger_hand.ports import Role
from tests.extraction.scripted_runs import row, run, table

FOURTH = fourth.FOURTH_PROMPT
# 接在第一版指令后面的两段话，按先后排。
ADDED_AFTER = (second.BUY_WORDS_RULE, second.U_TOTAL_RULE)
# 比第一版最多多两段话、十个例子。
MOST_PARAGRAPHS = 2
MOST_EXAMPLES = 10


def imported_modules(path: Path) -> set[str]:
    """这个函数列出一个源文件里引入的所有模块名。"""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module or "")
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
    return found


def test_the_name_is_the_file_name_and_each_file_says_what_it_holds() -> None:
    """第四版的名字是 `fourth`，和文件名一致；例子文件叫 `fourth_examples`，两个文件都写了说明。"""
    assert FOURTH.name == "fourth"
    assert fourth.__name__ == f"{prompts.__name__}.{FOURTH.name}"
    assert fourth_examples.__name__ == f"{prompts.__name__}.fourth_examples"
    assert fourth.__doc__ and fourth_examples.__doc__


def test_the_instructions_are_the_first_ones_then_the_two_rules_of_second_and_nothing_else() -> (
    None
):
    """第四版指令是第一版指令，后面接第二版的两条规矩，再没有别的。
    它也和第二版、第三版的指令完全一样；追加的段落不超过 2 段。
    """
    assert FOURTH.instructions == FIRST_PROMPT.instructions + "".join(ADDED_AFTER)
    assert FOURTH.instructions.startswith(FIRST_PROMPT.instructions)
    assert FOURTH.instructions == second.SECOND_PROMPT.instructions
    assert FOURTH.instructions == third.THIRD_PROMPT.instructions
    assert len(ADDED_AFTER) <= MOST_PARAGRAPHS


def test_the_two_rules_are_the_constants_of_second_taken_not_copied() -> None:
    """第四版的两条规矩，就是第二版里那两个常量本身，不是抄了一份。"""
    assert fourth.BUY_WORDS_RULE is second.BUY_WORDS_RULE
    assert fourth.U_TOTAL_RULE is second.U_TOTAL_RULE


def test_the_examples_are_the_first_ten_themselves_then_the_new_ones() -> None:
    """例子先是第一版的 10 个（每一个都是同一个对象），后面接第四版新增的。
    新增的个数在 1 到 10 之间。
    """
    first_count = len(FIRST_EXAMPLES)

    assert FOURTH.examples is fourth_examples.FOURTH_EXAMPLES
    assert FOURTH.examples[:first_count] == FIRST_EXAMPLES
    for given, own in zip(FOURTH.examples[:first_count], FIRST_EXAMPLES, strict=True):
        assert given is own
    assert FOURTH.examples[first_count:] == fourth_examples.ADDED_EXAMPLES
    assert 1 <= len(fourth_examples.ADDED_EXAMPLES) <= MOST_EXAMPLES


def test_the_examples_file_takes_nothing_from_the_examples_of_second() -> None:
    """第四版的例子文件不引用第二版的例子。
    没引入名字里带 `second` 的模块，也没有 `OWNER_EXAMPLES`。
    """
    names = imported_modules(Path(fourth_examples.__file__))

    assert not any("second" in name for name in names), names
    assert not hasattr(fourth_examples, "second_examples")
    assert not hasattr(fourth_examples, "OWNER_EXAMPLES")


def test_the_words_for_asking_again_are_the_first_prompts() -> None:
    """第四版再问一遍的话，和第一版一样。"""
    assert FOURTH.ask_again == FIRST_PROMPT.ask_again


def test_the_reply_table_is_the_shared_table_itself() -> None:
    # 流程测试里的假模型，靠回复表是不是同一个对象来分辨这是哪种调用。
    """第四版的回复表，就是各版共用的那一张，和第一版是同一个对象。"""
    assert FOURTH.reply_table is REPLY_TABLE
    assert FOURTH.reply_table is FIRST_PROMPT.reply_table


def test_the_messages_are_the_instructions_every_example_in_order_and_the_passage() -> None:
    """发给模型的消息：先是放指令的系统消息。
    再是每个例子一对（用户说原话，助手写回复），按顺序。
    最后一条是用户说的这段话「买了 BTC」。
    """
    messages = build_messages(FOURTH, "买了 BTC")

    assert (messages[0].role, messages[0].content) == (Role.SYSTEM, FOURTH.instructions)
    pairs = messages[1:-1]
    assert len(pairs) == 2 * len(FOURTH.examples)
    for index, example in enumerate(FOURTH.examples):
        said, written = pairs[2 * index], pairs[2 * index + 1]
        assert (said.role, said.content) == (Role.USER, example.passage)
        assert (written.role, written.content) == (Role.ASSISTANT, example_reply(example))
    assert (messages[-1].role, messages[-1].content) == (Role.USER, "买了 BTC")


@pytest.mark.parametrize("passage", ["今天在OKX补了20U的DOT，均价4.1", "Bought 2 SOL at 150 today"])
def test_a_reply_to_the_fourth_version_is_read_as_with_the_first(passage: str) -> None:
    """同一段话和同一份假回复，用第四版读和用第一版读，抽出的草稿和问题都一样。
    两段话是「今天在OKX补了20U的DOT，均价4.1」和 `Bought 2 SOL at 150 today`。
    发给模型的回复表是共用那张，系统消息是第四版的指令。
    """
    rows = [row(side="buy", coin="DOT", total="20U", price="4.1", platform="OKX")]
    if passage.startswith("Bought"):
        rows = [row(side="buy", coin="SOL", quantity="2 SOL", price="150", time="today")]

    with_fourth, model = run(passage, table(*rows), prompt=FOURTH)
    with_first, _ = run(passage, table(*rows))

    assert isinstance(with_fourth, Extracted) and isinstance(with_first, Extracted)
    assert with_fourth.drafts == with_first.drafts
    assert with_fourth.issues == with_first.issues
    assert model.calls[0].reply_schema is REPLY_TABLE
    assert model.calls[0].messages[0].content == FOURTH.instructions
