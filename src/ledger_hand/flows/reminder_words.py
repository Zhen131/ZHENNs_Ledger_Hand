"""这个文件管一件事：把抽取留下的一条提醒，写成程序自己的话，每个页面都一样。

提醒（Progress.reminders）是抽取发出的、人要记在心里的事。有这几类：数字或时间要小心。
单位和所在的格不合。有一行被去掉。有数字没被任何买卖用上。
Record 页在保存前逐条说。助手在记账结束后逐条说。两处的字都从这里取，不会各说各的。

这个文件不判断那笔买卖有什么问题，只把已有的提醒写成一行字。
这些字原来是 Record 页自己的，助手也要用，但 flows/ 不许导入 ui/，
所以把这一个函数原样搬到这里（2026-11-25 定）。
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from ledger_hand.extraction.issues import Issue, IssueKind

# 这一类提醒的字里带「币」，助手按账本自己的资产表说时换成「资产」。
LEDGER_KIND_WORDS: Mapping[IssueKind, str] = MappingProxyType(
    {IssueKind.UNIT_NOT_THE_COIN: "the quantity carries a unit that is not the trade's asset"}
)


def reminder_text(issue: Issue, *, ledger: bool = False) -> str:
    """这个函数把一条提醒写成一行字，开头不带「Reminder: 」。

    一行里依次有：哪笔买卖、哪一格、是哪一类、核心给的原因、原话里的词或单位。
    接着是没被用上的数字、它重复了哪一笔。ledger 为真（助手用）时换用 LEDGER_KIND_WORDS。

    举例：第 1 笔买卖的数量格有单位 U，写成 trade 1, quantity: … 'U'。
    """
    where = "the passage" if issue.draft is None else f"trade {issue.draft + 1}"
    if issue.field is not None:
        where += f", {issue.field.value}"
    kind = LEDGER_KIND_WORDS.get(issue.kind, issue.kind.value) if ledger else issue.kind.value
    line = f"{where}: {kind}"
    if issue.cause is not None:
        line += f" ({issue.cause.value})"
    if issue.phrase is not None:
        line += f" '{issue.phrase}'"
    if issue.numbers:
        line += ": " + ", ".join(issue.numbers)
    if issue.same_as is not None:
        line += f": the same as trade {issue.same_as + 1}"
    return line
