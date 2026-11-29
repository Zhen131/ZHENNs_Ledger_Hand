"""这个文件管一件事：把模型为每笔买卖抄的片段，拼回一段一段的原话。

segments_of 收原话，和每笔买卖抄的片段（split_table）。
它交回每笔买卖一段，或者交回 PieceMissed：第一个不是原话一部分的片段，和原因。
每笔买卖按这几步走。片段去掉两头的空白，全是空白的丢掉。
其余的像抽取那样在原话里找（Passage.find）：整理方式相同，也不能切开一个数。
找到的算原话自己的字；出现多次取第一处。
片段按它们在原话里的先后排好。重叠、相连、或只隔着空白和标点的，并成一整段，中间的字也带上。
各段写出来时用全角逗号接（SEPARATOR），这样读起来还是一段话。

一段里只有原话自己的字，不改写。一笔买卖一个片段也没有，就没有这一段。
一条决定：以前用换行接，模型会把每一行当成一笔买卖。（出处原注释没写日期。）
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from ledger_hand.extraction.passage import Passage, PieceMiss

# 一段里原话中隔得远的两小段之间用它接。
# 模型跨过它抄的片段不是原话的一部分，splitting.py 拿所有行对照整段话时会发现。
SEPARATOR = "\N{FULLWIDTH COMMA}"


@dataclass(frozen=True)
class PieceMissed:
    """这个类是模型写的、却不是原话一部分的片段，和原因。"""

    piece: str
    miss: PieceMiss


def segments_of(passage: Passage, trades: Sequence[Sequence[str]]) -> tuple[str, ...] | PieceMissed:
    """这个函数给每笔有片段的买卖拼出一段，按给的顺序；有片段对不上就交回第一个。"""
    segments: list[str] = []
    for pieces in trades:
        spans: list[tuple[int, int]] = []
        for written in pieces:
            if not written.strip():
                continue
            found = passage.find(written.strip())
            if isinstance(found, PieceMiss):
                return PieceMissed(written, found)
            spans.append((found.start, found.end))
        if spans:
            segments.append(_written_out(passage.text, spans))
    return tuple(segments)


def _written_out(text: str, spans: list[tuple[int, int]]) -> str:
    """这个函数写出 spans 盖住的 text 的各小段；两段只隔着空白时并成一段。"""
    runs: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        # 和前一小段重叠的片段，间隔是空的，也会并进去。
        if runs and _only_spacing(text[runs[-1][1] : start]):
            runs[-1] = (runs[-1][0], max(runs[-1][1], end))
        else:
            runs.append((start, end))
    return SEPARATOR.join(text[start:end] for start, end in runs)


def _only_spacing(gap: str) -> bool:
    """这个函数查 gap 里是不是只有空白和标点。"""
    return all(ch.isspace() or unicodedata.category(ch).startswith("P") for ch in gap)
