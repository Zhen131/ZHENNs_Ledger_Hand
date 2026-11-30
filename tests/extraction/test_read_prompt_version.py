"""这个文件测读截图用的提示词 `read-1` 和「读截图提示词」这种东西该有的样子。
`read-1` 不给例子，也不给要填的表，只有说明。
说明让模型照抄订单上的每个值和它的标签，不翻译，不改数，保留数旁边的单位。
截图上没有的不写，不是订单的不写，自己不加评论。每一点都用它的原话来查。
它存在是为了防说明被改动后，其中某一条悄悄丢了。
"""

from __future__ import annotations

import pytest

from ledger_hand.extraction.picture_prompt import PicturePromptVersion
from ledger_hand.extraction.prompts import read
from ledger_hand.extraction.prompts.read import READ_PROMPT

SAID = " ".join(READ_PROMPT.instructions.split())


def test_the_version_is_read_1_and_a_reading_prompt() -> None:
    """这个版本叫 `read-1`，是读截图提示词，请求是「Read out the order on this screenshot.」。"""
    assert READ_PROMPT.name == "read-1"
    assert isinstance(READ_PROMPT, PicturePromptVersion)
    assert READ_PROMPT.ask == "Read out the order on this screenshot."


def test_the_module_says_its_technique_and_that_a_version_is_never_changed() -> None:
    """`read-1` 所在文件的说明里写着：它是零例子的做法，只有说明；
    并写着一个版本用真模型跑过以后就不再改动。
    """
    doc = " ".join((read.__doc__ or "").split())

    assert "Zero-shot." in doc
    assert "instructions only, not one example" in doc
    assert "A version is never changed once it has been used with a real model" in doc
    assert "``read-1``" in doc


def test_the_instructions_hold_no_example_and_ask_for_no_table() -> None:
    """说明里没有「example」这个词，没有「json」，也没有大括号。
    也就是不给例子，也不要求填表。
    """
    lowered = SAID.lower()

    assert "example" not in lowered
    assert "json" not in lowered
    assert "{" not in SAID


@pytest.mark.parametrize(
    "words",
    [
        # 订单的每个值，带着它的标签，照原样抄。
        "Write one line for each value the order shows: the label the screen gives it",
        "character for character, in the language they are written in, Chinese or English",
        "never translate them",
        # 每个数照原样写。
        "Copy every number as it is written: never calculate, convert or round it",
        "never add or drop a digit, a zero, a sign, a decimal point or a thousands separator",
        "Copy the unit, coin or currency written next to a number together with it",
        # 标签要保留，才分得清成交价和成交金额。
        "the side (buy or sell), the pair or the coin, the amount, the price it was filled at, "
        "the total, the fee, the time and the status",
        "so that each number keeps the label that says what it is",
        # 不编造。
        "Write only what the screenshot shows",
        "such as the name of the exchange when the screen does not write it",
        # 不是订单的内容不写。
        "the phone's clock, battery and signal at the top of the screen, balances, "
        "advertisements, menus and buttons",
        # 不加自己的话。
        "Add no comment, judgement or explanation of your own",
    ],
)
def test_the_instructions_say(words: str) -> None:
    """说明里必须有这十二段英文原话，每段各查一次。
    它们讲：照抄订单每个值和标签，不翻译，数照原样抄，带上单位。
    每个数保留它的标签，只写截图上有的，不抄不是订单的内容，不加评论。
    """
    assert words in SAID


@pytest.mark.parametrize(
    "changes",
    [{"name": ""}, {"instructions": "  "}, {"ask": "\n"}, {"ask": None}, {"name": 1}],
)
def test_a_reading_prompt_with_a_blank_part_is_refused(changes: dict[str, object]) -> None:
    """名字、说明或请求是空白的，或根本不是文字时，不许建读截图提示词。
    五组：名字为空、说明只有空格、请求只有换行、请求是 `None`、名字是数字 1。
    都报 `ValueError`。
    """
    given: dict[str, object] = {"name": "read-x", "instructions": "Read it.", "ask": "Read."}
    given.update(changes)

    with pytest.raises(ValueError, match="must be text that is not blank"):
        PicturePromptVersion(**given)  # type: ignore[arg-type]
