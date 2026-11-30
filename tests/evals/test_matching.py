"""这个文件测把草稿和标准答案里的买卖配对：配出几对、剩下什么。

它存在是为了防止配对出错，让漏记、多记和每一栏的对错跟着算错。
"""

from __future__ import annotations

import pytest

from evals.matching import MAX_GOLD_TRADES, agreement, pair_trades
from tests.evals.builders import draft, sentence

TEXT = "买了 1 SOL，150 一个，又买了 2 ETH，3,000 一个"
GOLD = sentence(
    TEXT,
    {"side": "buy", "coin": ["SOL", "SOL"], "quantity": ["1 SOL", "1"], "price": ["150", "150"]},
    {"side": "buy", "coin": ["ETH", "ETH"], "quantity": ["2 ETH", "2"], "price": ["3,000", "3000"]},
)
SOL = draft(TEXT, side="buy", coin="SOL", quantity="1", price="150")
ETH = draft(TEXT, side="buy", coin="ETH", quantity="2", price="3000")
JUNK = draft(TEXT, side="sell", coin="DOGE", quantity="7", price="0.2", opinion="x")


def test_agreement_counts_the_fields_that_hold_the_gold_value() -> None:
    """一份草稿和标准答案那笔买卖，11 栏里有几栏的值一致：完全对得上的是 11 栏。

    一份乱写的草稿是 6 栏。
    """
    assert agreement(GOLD.trades[0], SOL) == 11
    # 买卖方向、币、数量、成交价四栏不同，看法栏是编造的，共五栏不一致。
    assert agreement(GOLD.trades[0], JUNK) == 6


def test_as_many_pairs_as_the_smaller_side() -> None:
    """配出的对数等于草稿数和标准答案笔数里较少的那个。标准答案有两笔。
    1 份草稿配第 2 笔，第 1 笔漏记。3 份草稿配出 2 对，多出 1 份。没有草稿，两笔都漏记。
    """
    fewer = pair_trades(GOLD.trades, [ETH])
    more = pair_trades(GOLD.trades, [JUNK, ETH, SOL])
    none = pair_trades(GOLD.trades, [])

    assert (fewer.pairs, fewer.missed, fewer.extra) == (((1, 0),), (0,), ())
    assert (more.pairs, more.missed, more.extra) == (((0, 2), (1, 1)), (), (0,))
    assert (none.pairs, none.missed, none.extra) == ((), (0, 1), ())


def test_a_poor_draft_is_still_paired_when_it_is_the_only_one() -> None:
    """标准答案一笔、草稿也只有一份乱写的：这一份仍然配上，不因为太差就放弃。"""
    pairing = pair_trades(GOLD.trades[:1], [JUNK])

    assert pairing.pairs == ((0, 0),)


def test_too_many_gold_trades_are_refused() -> None:
    """标准答案的买卖超过上限（12 笔；这里给了 14 笔）时，配对报 `ValueError`，说最多几笔。"""
    with pytest.raises(ValueError, match="at most"):
        pair_trades(GOLD.trades * (MAX_GOLD_TRADES // 2 + 1), [])
