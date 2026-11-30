"""这个文件测「读模型对切分的回复」：每笔买卖抄出的片段，或回复读不出的原因。
回复形状完全对才读，不对就读不出，并说明差在哪一条。
它存在是为了防两种错：把形状不对的回复硬读成片段，或形状对的反而读不出。
回复都是编的，不向任何模型发东西。
"""

from __future__ import annotations

import json

import pytest

from ledger_hand.extraction.prompting import PROBLEM_MARK
from ledger_hand.extraction.split_table import (
    MAX_PIECES,
    MAX_SPLIT_REPLY_CHARACTERS,
    MAX_SPLIT_TRADES,
    SPLIT_TABLE,
    SplitExample,
    SplitProblem,
    SplitPromptVersion,
    SplitUnreadable,
    example_split_reply,
    read_split_reply,
)
from ledger_hand.ports import FinishReason, ModelReply, ReplyRecord


def reply(text: str, finish: FinishReason = FinishReason.STOPPED) -> ModelReply:
    """这个函数造一条假的模型回复，`text` 是回复的文字，`finish` 是结束原因。"""
    record = ReplyRecord(
        model="scripted", elapsed_seconds=0.0, prompt_tokens=None, reply_tokens=None, finish=finish
    )
    return ModelReply(text=text, record=record)


def test_the_pieces_of_each_trade_are_read_in_order_as_written() -> None:
    """每笔买卖的片段按先后读出，一字不改，连两头的空格也留着。"""
    text = json.dumps(
        {"trades": [{"pieces": ["今天在 OKX", "买了 1 ETH"]}, {"pieces": [" 卖了 2 SOL "]}]},
        ensure_ascii=False,
    )

    assert read_split_reply(reply(text)) == (("今天在 OKX", "买了 1 ETH"), (" 卖了 2 SOL ",))


def test_no_trade_and_a_trade_with_no_piece_are_read() -> None:
    """没有买卖的回复，读成空；一笔买卖没有片段，读成一个空的片段组。"""
    assert read_split_reply(reply('{"trades": []}')) == ()
    assert read_split_reply(reply('{"trades": [{"pieces": []}]}')) == ((),)


def test_keys_the_table_does_not_have_are_ignored() -> None:
    """表里没有的键不理：最外层多的 `note`，买卖里多的 `why`。"""
    text = '{"note": 1, "trades": [{"pieces": ["a"], "why": "x"}]}'

    assert read_split_reply(reply(text)) == (("a",),)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("not json", SplitProblem.NOT_JSON),
        ('{"trades": [{"pieces": [NaN]}]}', SplitProblem.NOT_JSON),
        ('{"trades": [], "trades": []}', SplitProblem.REPEATED_KEY),
        ('{"rows": []}', SplitProblem.NO_TRADES_LIST),
        ("[]", SplitProblem.NO_TRADES_LIST),
        ('{"trades": {}}', SplitProblem.NO_TRADES_LIST),
        ('{"trades": ["a"]}', SplitProblem.TRADE_NOT_AN_OBJECT),
        ('{"trades": [{}]}', SplitProblem.NO_PIECES_LIST),
        ('{"trades": [{"pieces": "a"}]}', SplitProblem.NO_PIECES_LIST),
        ('{"trades": [{"pieces": [1]}]}', SplitProblem.PIECE_NOT_TEXT),
        ('{"trades": [{"pieces": ["\\ud800"]}]}', SplitProblem.PIECE_NOT_TEXT),
    ],
)
def test_a_reply_that_misses_the_shape_says_which_part(text: str, problem: SplitProblem) -> None:
    """形状不对的回复读不出，并说明差在哪一条，十一组。
    例如不是 JSON、键写了两遍、没有 `trades` 列表、买卖不是对象。
    没有 `pieces` 列表、片段不是文字（数 1，或落单的半个字符编码）。
    """
    assert read_split_reply(reply(text)) == SplitUnreadable(problem)


def test_a_reply_cut_off_at_the_length_limit_is_not_read() -> None:
    """回复因撞到长度上限而停时，不读，原因是「被截断」，哪怕它看上去是完整的。"""
    whole = '{"trades": []}'

    assert read_split_reply(reply(whole, FinishReason.LENGTH_LIMIT)) == SplitUnreadable(
        SplitProblem.CUT_OFF
    )


def test_too_long_too_many_trades_and_too_many_pieces_are_refused() -> None:
    """三样超过上限的回复都不读：字数超过 `MAX_SPLIT_REPLY_CHARACTERS`，
    买卖条数是 `MAX_SPLIT_TRADES` 加 1，一笔里的片段个数是 `MAX_PIECES` 加 1。
    原因依次是太长、买卖太多、片段太多。
    """
    too_long = '{"trades": []}' + " " * MAX_SPLIT_REPLY_CHARACTERS
    many_trades = json.dumps({"trades": [{"pieces": []}] * (MAX_SPLIT_TRADES + 1)})
    many_pieces = json.dumps({"trades": [{"pieces": ["a"] * (MAX_PIECES + 1)}]})

    assert read_split_reply(reply(too_long)) == SplitUnreadable(SplitProblem.TOO_LONG)
    assert read_split_reply(reply(many_trades)) == SplitUnreadable(SplitProblem.TOO_MANY_TRADES)
    assert read_split_reply(reply(many_pieces)) == SplitUnreadable(SplitProblem.TOO_MANY_PIECES)


def test_an_example_is_written_as_the_table_and_reads_back() -> None:
    """例子写成回复表的样子，再读回来，片段和原来一样。
    例子是两笔：一笔有 a、b 两个片段，一笔没有片段。
    """
    example = SplitExample("x", (("a", "b"), ()))

    written = example_split_reply(example)

    assert json.loads(written) == {"trades": [{"pieces": ["a", "b"]}, {"pieces": []}]}
    assert read_split_reply(reply(written)) == example.trades


def test_the_table_asks_for_a_list_of_trades_each_with_a_list_of_pieces() -> None:
    """回复表要的是买卖列表，每笔买卖是一个片段列表，每个片段是文字。"""
    trades = SPLIT_TABLE["properties"]["trades"]  # type: ignore[index]

    assert SPLIT_TABLE["required"] == ["trades"]
    assert trades["items"]["required"] == ["pieces"]
    assert trades["items"]["properties"]["pieces"]["items"] == {"type": "string"}


def test_the_words_for_asking_again_must_hold_the_mark_once() -> None:
    """重问用的话里没有留给「问题」的记号时，建提示词版本报 `ValueError`。
    有一个记号的，建得成。
    """
    with pytest.raises(ValueError, match="once"):
        SplitPromptVersion(name="x", instructions="i", examples=(), ask_again="no mark")

    assert SplitPromptVersion("x", "i", (), f"again: {PROBLEM_MARK}").name == "x"
