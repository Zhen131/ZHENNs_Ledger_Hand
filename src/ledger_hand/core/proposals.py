"""这个文件管一件事：账本对「记录、修改、删除买卖」的提议，回过来说了什么。

提议不会直接写进账本，它在账本上等着，由用户在账本自己的页面上保存或拒绝。
账本对提议里的每笔买卖逐笔检查，通过的每笔各自成为一条提议，各有自己的编号。
所以一次提三笔，可能两笔在等、一笔被拒。出处是账本的 ``assistant-link/README.md``，
「One proposal id per trade」一节。没通过检查不算出错。
回答按顺序给每笔：要么是等着的编号，要么是固定代码加一句话。

- ``CheckOutcome``：通过或没通过。
- ``TradeCheck``：一笔买卖的检查结果。
- ``LedgerProblem``：账本在牌已填的格子里查出的毛病。
- ``ProposalResult``：一次调用里每笔买卖的检查，按顺序排。
- ``ProposalStatus``、``ProposalState``：存着的提议到了哪一步，以及细节。

这个文件不管怎么向账本发提议。没有特别的决定。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

# 检查没通过的一个代码，意思是要改或要删的那笔买卖已经不在账本里。
# 这是真账本自己的代码，每个插头都用它。
TARGET_NOT_FOUND = "PROPOSAL_TARGET_NOT_FOUND"


class CheckOutcome(enum.Enum):
    """提议里的一笔买卖有没有通过账本的检查。"""

    PASSED = "passed"
    FAILED = "failed"


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True, kw_only=True)
class LedgerProblem:
    """账本在牌已填的格子里查出的毛病，牌是账本照样收下的。

    ``code`` 是账本的固定代码（如 ``INSUFFICIENT_HOLDINGS``）。
    ``category`` 是它的种类（如 ``check-failed``）。
    ``message`` 是账本页面语言的那句话，原样带来。
    ``field`` 是账本指出的格子，没指出就是 ``None``。

    什么时候出错：代码或那句话不是文字，抛 ValueError。
    """

    code: str
    message: str
    category: str | None = None
    field: str | None = None

    def __post_init__(self) -> None:
        if not _is_text(self.code) or not _is_text(self.message):
            raise ValueError("a problem the ledger found has a code and a sentence, both text")


@dataclass(frozen=True, kw_only=True)
class TradeCheck:
    """一笔买卖的检查结果：通过了，就用 ``proposal_id`` 等着；没通过，就带代码和一句话。

    账本收下一张牌，并且是带 ``allowUnfinished`` 发的，还会多说三样。
    ``ready`` 是能不能原样保存。
    ``missing`` 是空着的格子在账本里的名字，按账本的顺序。
    ``problem`` 是账本在已填的格子里查出的毛病，没有就是 ``None``。
    用老办法发的买卖不说这三样，``ready`` 是 ``None``。

    什么时候出错：通过的带了代码或话、没通过的缺代码或话、
    编号用得不对，抛 ValueError。outcome 类型不对抛 TypeError。
    """

    outcome: CheckOutcome
    proposal_id: str | None = None
    code: str | None = None
    message: str | None = None
    ready: bool | None = None
    missing: tuple[str, ...] = ()
    problem: LedgerProblem | None = None

    def __post_init__(self) -> None:
        self._require_card_fits()
        if not isinstance(self.outcome, CheckOutcome):
            raise TypeError(f"a check's outcome is a CheckOutcome, not {self.outcome!r}")
        said = (self.code, self.message)
        if self.outcome is CheckOutcome.PASSED:
            if said != (None, None):
                raise ValueError("a trade that passed has no code and no message")
            if not _is_text(self.proposal_id):
                raise ValueError("a trade that passed waits under an identifier, which is text")
        if self.outcome is CheckOutcome.FAILED:
            if not all(_is_text(part) for part in said):
                raise ValueError("a trade that failed has a code and a message, both text")
            if self.proposal_id is not None:
                raise ValueError("a trade that failed waits under no identifier")

    def _require_card_fits(self) -> None:
        """这个方法检查：牌的检查结果说的和牌自己对得上，只有没填齐才有空格子。"""
        if self.ready is None and (self.missing or self.problem is not None):
            raise ValueError("only a card sent with empty cells allowed says what is missing")
        if self.ready is not None and self.outcome is not CheckOutcome.PASSED:
            raise ValueError("only a card the ledger took says whether it can be saved")
        if self.ready is True and self.missing:
            raise ValueError("a card that can be saved as it is has no empty cell")


@dataclass(frozen=True, kw_only=True)
class ProposalResult:
    """一次调用里各笔买卖的检查结果，按发出去的顺序排。

    什么时候出错：一个检查都没有，抛 ValueError。里面有不是 TradeCheck 的，抛 TypeError。
    """

    checks: tuple[TradeCheck, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.checks, tuple) or not self.checks:
            raise ValueError("a proposal's result holds a tuple of at least one check")
        if not all(isinstance(check, TradeCheck) for check in self.checks):
            raise TypeError("a proposal's checks are TradeCheck values")

    @property
    def all_passed(self) -> bool:
        """这个方法回答：这次调用的每笔买卖是不是都通过了。"""
        return all(check.outcome is CheckOutcome.PASSED for check in self.checks)

    @property
    def none_passed(self) -> bool:
        """这个方法回答：这次调用的买卖是不是一笔都没通过，也就是账本里什么都没在等。"""
        return all(check.outcome is CheckOutcome.FAILED for check in self.checks)

    @property
    def proposal_ids(self) -> tuple[str, ...]:
        """这个方法给出通过的那几笔买卖的编号，按发出去的顺序排。"""
        return tuple(check.proposal_id for check in self.checks if check.proposal_id is not None)


class ProposalStatus(enum.Enum):
    """存着的提议现在到了哪一步。

    - PENDING：等着用户保存或拒绝。
    - SAVED：用户保存了，账本已经变了。
    - REJECTED：用户拒绝了，账本没有变。
    - VOID：不能再保存了，因为账本在它下面变了，或者页面把它放掉了。
    """

    PENDING = "pending"
    """等着用户保存或拒绝。"""
    SAVED = "saved"
    """用户保存了，账本已经变了。"""
    REJECTED = "rejected"
    """用户拒绝了，账本没有变。"""
    VOID = "void"
    """不能再保存了：账本在它下面变了，或者页面把它放掉了。"""


@dataclass(frozen=True, kw_only=True)
class ProposalState:
    """一条提议现在到了哪一步。

    ``trade_id`` 在保存之后，是写出的那笔买卖（删除提议则是被删的那笔）。
    ``reason`` 和 ``message`` 说它为什么作废：一个固定代码
    （如 ``ASSISTANT_DISCONNECTED``）和账本那句话。

    什么时候出错：编号是空白，或者只有保存了才有 trade_id、只有作废了才有原因，
    不符合就抛 ValueError。status 类型不对抛 TypeError。
    """

    proposal_id: str
    status: ProposalStatus
    trade_id: str | None = None
    reason: str | None = None
    message: str | None = None

    def __post_init__(self) -> None:
        if not _is_text(self.proposal_id):
            raise ValueError("a proposal's identifier is text that is not blank")
        if not isinstance(self.status, ProposalStatus):
            raise TypeError(f"a proposal's status is a ProposalStatus, not {self.status!r}")
        if self.trade_id is not None and self.status is not ProposalStatus.SAVED:
            raise ValueError("only a saved proposal names the trade it wrote")
        if (self.reason, self.message) != (None, None) and self.status is not ProposalStatus.VOID:
            raise ValueError("only a void proposal says why it became void")
