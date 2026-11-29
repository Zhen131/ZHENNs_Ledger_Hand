"""这个文件管两件事：助手页上一条提议现在到了哪一步，以及演示账本的保存和拒绝。

助手页给聊天里送出的每条提议显示一张牌。页面自己不碰账本，
只把每张牌的编号交到这里，再把结果画出来。

LedgerKind 说明手里是哪种账本。一种是演示账本（虚构的，在内存里）。
另一种是人自己的账本页（通过账本的助手链接连上）。
页面靠它决定能不能显示演示按钮，不自己去猜。

standing 向账本问一条提议的状态。账本答不出来就如实说答不出（Standing.failure），
不会拿上一次看到的状态顶替。
demo_save 和 demo_reject 只在演示账本上做人在真账本页上做的事。
换成别的账本，它们什么也不做，只说「不是演示账本」，所以这里的按钮写不进真账本。

这个文件不读时钟、时区和设置。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from ledger_hand.core.proposals import ProposalState, ProposalStatus
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import LedgerError, LedgerPort


class LedgerKind(enum.Enum):
    """手里的账本是哪一种。"""

    DEMO = "the demo ledger (an invented book in memory, not your real ledger)"
    PAGE = "your ledger page (your real ledger, through the ledger's assistant link)"


@dataclass(frozen=True, kw_only=True)
class Standing:
    """一条提议现在到了哪一步，账本答不出来时放账本的失败。

    state 是账本说的全部：已保存的提议写出了哪笔买卖，作废的提议为什么作废。
    """

    proposal: str
    status: ProposalStatus | None = None
    state: ProposalState | None = None
    failure: LedgerError | None = None


class DemoOutcome(enum.Enum):
    """演示保存或拒绝的结果。"""

    DONE = "done"
    NOT_DEMO = "not the demo ledger, so nothing was done"
    FAILED = "the ledger said no"


@dataclass(frozen=True, kw_only=True)
class DemoDone:
    """演示保存或拒绝的结果，账本说不行时带上账本的失败。"""

    outcome: DemoOutcome
    failure: LedgerError | None = None


def standing(ledger: LedgerPort, proposal: str) -> Standing:
    """这个函数现在向 ledger 问提议 proposal 到了哪一步。

    什么时候出错：账本抛 LedgerError 时不往外抛，放进返回值的 failure。
    """
    try:
        state = ledger.proposal_status(proposal)
    except LedgerError as error:
        return Standing(proposal=proposal, failure=error)
    return Standing(proposal=proposal, status=state.status, state=state)


def demo_save(ledger: LedgerPort, proposal: str) -> DemoDone:
    """这个函数在演示账本里保存提议 proposal，就像人在账本自己的页面上点保存。

    什么时候出错：ledger 不是演示账本，返回 NOT_DEMO，什么也不做。
    账本说不行（比如提议已不在待确认状态），返回 FAILED 并带上账本的失败。
    """
    if not isinstance(ledger, FakeLedger):
        return DemoDone(outcome=DemoOutcome.NOT_DEMO)
    try:
        ledger.save(proposal)
    except LedgerError as error:
        return DemoDone(outcome=DemoOutcome.FAILED, failure=error)
    return DemoDone(outcome=DemoOutcome.DONE)


def demo_reject(ledger: LedgerPort, proposal: str) -> DemoDone:
    """这个函数在演示账本里拒绝提议 proposal，就像人在账本自己的页面上点拒绝。

    什么时候出错：同 demo_save，不是演示账本返回 NOT_DEMO，账本说不行返回 FAILED。
    """
    if not isinstance(ledger, FakeLedger):
        return DemoDone(outcome=DemoOutcome.NOT_DEMO)
    try:
        ledger.reject(proposal)
    except LedgerError as error:
        return DemoDone(outcome=DemoOutcome.FAILED, failure=error)
    return DemoDone(outcome=DemoOutcome.DONE)
