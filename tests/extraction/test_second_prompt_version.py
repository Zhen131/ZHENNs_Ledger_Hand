"""这个文件测第二版提示词：在第一版上多加两条规则和几个例子。
第二版建在第一版上，只改两处。
一是第一版说明后面加两条规则，每条都是一个有名字的常量。
二是在第一版的十个例子后面加新例子。别的都是第一版的同一份文字和同一批对象。
它存在是为了防改第二版时，误动了第一版的说明、例子、重问的话或回复表。
原话和回复都是编的，不向任何模型发东西。
"""

from __future__ import annotations

import pytest

from ledger_hand.extraction import prompts
from ledger_hand.extraction.extractor import Extracted
from ledger_hand.extraction.prompting import build_messages, example_reply
from ledger_hand.extraction.prompts import second, second_examples
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.first_examples import FIRST_EXAMPLES
from ledger_hand.extraction.reply_table import REPLY_TABLE
from ledger_hand.ports import Role
from tests.extraction.scripted_runs import row, run, table

SECOND = second.SECOND_PROMPT
# 第一版说明后面加的两段话，按先后。
ADDED_AFTER = (second.BUY_WORDS_RULE, second.U_TOTAL_RULE)
# 比第一版最多多两段话、十个例子。
MOST_PARAGRAPHS = 2
MOST_EXAMPLES = 10
SELL_WORDS = ("卖", "止盈", "清仓", "sell", "sold")


def flat(text: str) -> str:
    """这个函数把文字里的空白和换行都压成一个空格。"""
    return " ".join(text.split())


def test_the_name_is_the_file_name_and_each_file_says_what_it_holds() -> None:
    """第二版的名字是 `second`，也是它所在文件的名字，它的例子文件叫 `second_examples`。
    两个文件都有说明文字。
    """
    assert SECOND.name == "second"
    assert second.__name__ == f"{prompts.__name__}.{SECOND.name}"
    assert second_examples.__name__ == f"{prompts.__name__}.second_examples"
    assert second.__doc__ and second_examples.__doc__


def test_the_instructions_are_the_first_ones_then_the_declared_rules_and_nothing_else() -> None:
    """第二版的说明，等于第一版的说明，加上声明过的两条规则，没有别的。
    规则最多两段，每段都以换行结尾，而且不是空的。
    """
    assert SECOND.instructions == FIRST_PROMPT.instructions + "".join(ADDED_AFTER)
    assert SECOND.instructions.startswith(FIRST_PROMPT.instructions)
    assert len(ADDED_AFTER) <= MOST_PARAGRAPHS
    assert all(paragraph.endswith("\n") and paragraph.strip() for paragraph in ADDED_AFTER)


def test_the_first_rule_names_the_owners_words_for_a_buy_and_no_word_for_a_sell() -> None:
    """第一条规则（第 6 条）列出产品负责人说「买」的六个词：补、补了、再补、补仓、买到、买了点。
    并说这样说的买卖，买卖方向是 `buy`。规则里一个说「卖」的词也没有。
    """
    rule = flat(second.BUY_WORDS_RULE)

    assert rule.startswith("6. ")
    for word in ("补", "补了", "再补", "补仓", "买到", "买了点"):
        assert word in rule
    assert '"side" "buy"' in rule
    for word in SELL_WORDS:
        assert word not in rule


def test_the_second_rule_makes_an_amount_in_u_the_total_unless_said_as_the_fee_or_price() -> None:
    """第二条规则（第 7 条）说：数后面紧跟 U 或 USDT、旁边没有「个」和币名的，是付出的整笔钱。
    除非原话说它是手续费或一个的成交价。要抄进成交金额，不抄进数量或手续费。
    这里查的是规则里的几处英文原话和关键词。
    """
    rule = flat(second.U_TOTAL_RULE)

    assert rule.startswith("7. A number with U or USDT written right after it")
    assert "no 个 and no coin name beside it" in rule
    assert "is the whole amount paid" in rule
    for said in ("手续费", "fee", "单价", "一个", "@"):
        assert said in rule
    assert "never into quantity or fee" in rule


def test_the_examples_are_the_first_ten_themselves_then_the_new_ones() -> None:
    """第二版的例子，先是第一版的十个（同一批对象，同样的先后），再是新加的。
    新加的至少一个，最多 `MOST_EXAMPLES`（10）个。
    """
    first_count = len(FIRST_EXAMPLES)

    assert SECOND.examples is second_examples.SECOND_EXAMPLES
    assert SECOND.examples[:first_count] == FIRST_EXAMPLES
    for given, own in zip(SECOND.examples[:first_count], FIRST_EXAMPLES, strict=True):
        assert given is own
    assert SECOND.examples[first_count:] == second_examples.OWNER_EXAMPLES
    assert 1 <= len(second_examples.OWNER_EXAMPLES) <= MOST_EXAMPLES


def test_the_words_for_asking_again_are_the_first_prompts() -> None:
    """第二版重问用的话，和第一版的一样。"""
    assert SECOND.ask_again == FIRST_PROMPT.ask_again


def test_the_reply_table_is_the_shared_table_itself() -> None:
    """第二版的回复表和第一版是同一份对象。
    测试里的假模型，是靠这份表的对象来分辨一次调用是哪一种的。
    """
    assert SECOND.reply_table is REPLY_TABLE
    assert SECOND.reply_table is FIRST_PROMPT.reply_table


def test_the_messages_are_the_instructions_every_example_in_order_and_the_passage() -> None:
    """发给模型的消息按顺序是：系统消息放说明，每个例子一问一答，最后是用户这句原话。"""
    messages = build_messages(SECOND, "买了 BTC")

    assert (messages[0].role, messages[0].content) == (Role.SYSTEM, SECOND.instructions)
    pairs = messages[1:-1]
    assert len(pairs) == 2 * len(SECOND.examples)
    for index, example in enumerate(SECOND.examples):
        said, written = pairs[2 * index], pairs[2 * index + 1]
        assert (said.role, said.content) == (Role.USER, example.passage)
        assert (written.role, written.content) == (Role.ASSISTANT, example_reply(example))
    assert (messages[-1].role, messages[-1].content) == (Role.USER, "买了 BTC")


@pytest.mark.parametrize("passage", ["今天在OKX补了20U的DOT，均价4.1", "Bought 2 SOL at 150 today"])
def test_a_reply_to_the_second_version_is_read_as_with_the_first(passage: str) -> None:
    """用第二版问和用第一版问，同一份回复读出的草稿和提醒一样。
    两句原话：「今天在OKX补了20U的DOT」，和英文的「Bought 2 SOL」。
    发给模型的是回复表和第二版的说明。
    """
    rows = [row(side="buy", coin="DOT", total="20U", price="4.1", platform="OKX")]
    if passage.startswith("Bought"):
        rows = [row(side="buy", coin="SOL", quantity="2 SOL", price="150", time="today")]

    with_second, model = run(passage, table(*rows), prompt=SECOND)
    with_first, _ = run(passage, table(*rows))

    assert isinstance(with_second, Extracted) and isinstance(with_first, Extracted)
    assert with_second.drafts == with_first.drafts
    assert with_second.issues == with_first.issues
    assert model.calls[0].reply_schema is REPLY_TABLE
    assert model.calls[0].messages[0].content == SECOND.instructions
