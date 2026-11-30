"""这个文件测「把每笔买卖的片段拼回原话的一段一段」。
每笔买卖按片段在原话里的先后拼成一段，只含原话自己的字。
重叠、相连或只隔着空白和标点的片段并成一段，隔得远的用全角逗号接。
它存在是为了防片段拼错：顺序乱、改了原话的字，或有片段对不上时不报。
原话都是编的，不向任何模型发东西。
"""

from __future__ import annotations

from ledger_hand.extraction.passage import Passage, PieceMiss
from ledger_hand.extraction.segments import SEPARATOR, PieceMissed, segments_of

THREE = (
    "今天在 Bybit 先买了 0.3 ETH 价格 2,350，又卖了 40 个 SOL 总共 6,200 U，"
    "还买了 2 个 BNB 价格 590，手续费都是 1 U"
)


def segments(passage: str, *trades: tuple[str, ...]) -> tuple[str, ...] | PieceMissed:
    """这个函数把 `trades` 里每笔买卖的片段，按 `passage` 这句原话拼成段，交回结果。"""
    return segments_of(Passage(passage), trades)


def test_each_trade_gets_its_pieces_and_the_shared_ones_as_the_passages_own_text() -> None:
    """三笔买卖各自的片段，加上共用的「今天在 Bybit」和「手续费都是 1 U」，各拼成一段。
    拼出来的是原话自己的字。挨着的并成一整段，隔着别的话的，用全角逗号接。
    """
    made = segments(
        THREE,
        ("今天在 Bybit", "先买了 0.3 ETH 价格 2,350", "手续费都是 1 U"),
        ("今天在 Bybit", "又卖了 40 个 SOL 总共 6,200 U", "手续费都是 1 U"),
        ("今天在 Bybit", "还买了 2 个 BNB 价格 590", "手续费都是 1 U"),
    )

    assert made == (
        "今天在 Bybit 先买了 0.3 ETH 价格 2,350，手续费都是 1 U",
        "今天在 Bybit，又卖了 40 个 SOL 总共 6,200 U，手续费都是 1 U",
        "今天在 Bybit，还买了 2 个 BNB 价格 590，手续费都是 1 U",
    )


def test_every_run_of_a_segment_is_a_piece_of_the_passage() -> None:
    """片段给的顺序是乱的，拼出来的仍按原话的先后。
    拼出的每一小段，都是原话里的一段。
    """
    made = segments(THREE, ("手续费都是 1 U", "今天在 Bybit", "又卖了 40 个 SOL"))

    assert isinstance(made, tuple)
    runs = made[0].split(SEPARATOR)
    assert runs == ["今天在 Bybit", "又卖了 40 个 SOL", "手续费都是 1 U"]
    assert all(run in THREE for run in runs)


def test_pieces_that_overlap_touch_or_stand_apart_by_spacing_become_one_run() -> None:
    """重叠的、紧挨的、只隔着空白或标点的片段，并成一小段，三种各一例。
    例如「sold 2 LTC at 72.4」和「fee 0.1 USDT」中间只隔「; 」，并成一段。
    """
    passage = "Today on Kraken I sold 2 LTC at 72.4; fee 0.1 USDT"

    overlapping = segments(passage, ("Today on Kraken", "Kraken I sold"))
    touching = segments(passage, ("Today on", " Kraken"))
    spaced = segments(passage, ("sold 2 LTC at 72.4", "fee 0.1 USDT"))

    assert overlapping == ("Today on Kraken I sold",)
    assert touching == ("Today on Kraken",)
    assert spaced == ("sold 2 LTC at 72.4; fee 0.1 USDT",)


def test_pieces_apart_by_words_are_joined_by_the_separator() -> None:
    """中间隔着别的字的两个片段，用 `SEPARATOR`（全角逗号）接，中间的字不带上。"""
    passage = "Today on Kraken I sold 2 LTC at 72.4 and 3 DOT at 4.1"

    assert segments(passage, ("Today on Kraken I sold", "3 DOT at 4.1")) == (
        "Today on Kraken I sold" + SEPARATOR + "3 DOT at 4.1",
    )


def test_a_piece_is_found_with_extractions_tidying_and_taken_as_the_passage_writes_it() -> None:
    """找片段时，像抽取那样先整理全角半角和空白，再找。
    片段写半角的「0.5  个」，拼出的是原话自己的全角「０.５ 个」。
    """
    passage = "昨天买了 ０.５ 个 ETH，价格 3,050"

    assert segments(passage, ("买了 0.5  个 ETH ",)) == ("买了 ０.５ 个 ETH",)


def test_a_piece_not_in_the_passage_is_reported_with_why() -> None:
    """有片段不在原话里时，交回那个片段和原因「不在原话里」，不拼段。
    这里第二笔的「Sold 300 ARB」，在原话里没有。
    """
    passage = "Sold 1 ETH at 2,980 and 300 ARB at 0.71"

    assert segments(passage, ("Sold 1 ETH at 2,980",), ("Sold 300 ARB",)) == PieceMissed(
        "Sold 300 ARB", PieceMiss.NOT_IN_PASSAGE
    )


def test_a_piece_that_cuts_a_number_is_reported_with_why() -> None:
    """片段把一个数切开时，交回那个片段和原因「切开了数」。
    原话是「1,590」，片段取了「价格 1」。
    """
    passage = "买了 2 个 BNB 价格 1,590"

    assert segments(passage, ("价格 1",)) == PieceMissed("价格 1", PieceMiss.CUTS_A_NUMBER)


def test_empty_pieces_are_left_out_and_a_trade_without_pieces_gives_no_segment() -> None:
    """空的和只有空白的片段丢掉。一笔买卖一个片段也没有，就没有这一段。
    一笔买卖都没有时，结果是空的。
    """
    passage = "Sold 1 ETH at 2,980"

    assert segments(passage, ("", "  "), ("Sold 1 ETH",)) == ("Sold 1 ETH",)
    assert segments(passage) == ()


def test_a_piece_that_stands_twice_is_taken_where_it_first_stands() -> None:
    """片段「买了」在原话里出现两次时，取第一处。"""
    passage = "买了 1 个 OP，又买了 2 个 ARB"

    assert segments(passage, ("2 个 ARB", "买了")) == ("买了" + SEPARATOR + "2 个 ARB",)
