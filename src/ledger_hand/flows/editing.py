"""这个文件管一件事：改一笔或删一笔买卖。哪一笔由程序去找，改动作为提议送给账本。

模型只说三件事：是哪一笔（时间用用户原话，加资产和方向）、改哪一格、新值（用户原话）。
这些由 ``edit_calls`` 判过。判过之后的事全归程序，步骤见 ``start``。

程序等回答时（``EditWaiting``），用户的下一句话由程序读（``answer``），不交给模型。
所以被改或被删的那一笔，只可能是找到的唯一一笔，或用户亲口选的编号。
绝不是模型点名的，也不是程序替用户挑的。

这个文件不读时钟、不读机器的时区、不读设置。
一条决定：模型照抄的时间若是截出来的，就不查。比如从「9月13号」里截出「9月」。
程序立刻说同一句固定的话，什么都不提议（``begun``）。
"""

from __future__ import annotations

import dataclasses
import enum
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from ledger_hand.assistant import edit_words
from ledger_hand.assistant.edit_calls import (
    EditCall,
    date_not_copied,
    judge_edit_at,
    wrong_parts,
)
from ledger_hand.assistant.lookups import Conditions
from ledger_hand.assistant.new_values import (
    Fixes,
    NewValue,
    NotTaken,
    Unchanged,
    changed_trade,
    read_new_value,
    vague_taken_as,
    with_fix,
)
from ledger_hand.assistant.picking import (
    MOST_LISTED,
    NotPicked,
    is_cancel,
    read_follower,
    read_pick,
)
from ledger_hand.assistant.tools import ToolName
from ledger_hand.core.ledger_records import Asset, LedgerTrade, TradeFacts, TradeFilter
from ledger_hand.core.proposals import TARGET_NOT_FOUND, CheckOutcome, TradeCheck
from ledger_hand.core.trade import Amount
from ledger_hand.flows.asking import ProgramWords, find_conditions
from ledger_hand.ports import LedgerError, LedgerErrorKind, LedgerPort, ToolCall


class EditKind(enum.Enum):
    """这个枚举说的是：这次是改一笔，还是删一笔。"""

    CHANGE = "change"
    DELETE = "delete"


class EditEnding(enum.Enum):
    """这个枚举说的是：改一笔或删一笔这一次怎么收场。"""

    # 账本里有一份提议在等确认。
    SENT = "sent"
    """A proposal waits in the ledger to be confirmed."""
    # 不止一笔买卖对得上；程序问了是哪一笔，在等回答。
    PICKING = "picking"
    """More than one trade matches; the program asked which, and waits."""
    # 新的金额让数量、成交价、成交金额三者对不上；程序问了哪个跟着变，在等回答。
    CHOOSING = "choosing"
    """A new amount leaves the three out of step; the program asked which follows, and waits."""
    # 没有买卖对得上要找的东西。
    NOT_FOUND = "not_found"
    """No trade matches what was looked for."""
    # 没说是哪一笔；程序请用户说。
    NO_CONDITIONS = "no_conditions"
    """Nothing said which trade; the program asked the user to say it."""
    # 对得上的买卖比能列出的多；程序请用户多说一点。
    TOO_MANY = "too_many"
    """More trades match than are listed; the program asked the user to say more."""
    # 什么都没提议，程序说了为什么。可能是话读不懂、账本没有这个资产，
    # 或新值没采用、本来就是这个值，或这笔已经没了。
    TOLD = "told"
    """Nothing was proposed, and the program said why: words it cannot read, an asset the
    ledger lacks, a value not taken or already there, a trade gone."""
    # 账本的检查把提议拒绝了；账本里什么都没在等。
    LEDGER_REFUSED = "ledger_refused"
    """The ledger's check turned the proposal down; nothing waits there."""
    # 用户放弃了。
    CANCELLED = "cancelled"
    """The user dropped it."""
    # 账本问不了。
    LEDGER_FAILED = "ledger_failed"
    """The ledger could not be asked."""
    # 账本没及时回答这份提议：它可能已经到了。不会重送；请用户去看账本的待确认清单。
    MAYBE_SENT = "maybe_sent"
    """The ledger did not answer the proposal in time: it may have reached it. It is not
    sent again; the user is asked to look at the ledger's pending list."""


@dataclass(frozen=True, kw_only=True)
class EditRequest:
    """这个类是要办的事：删，或把 ``field`` 改成 ``value``，``words`` 是读出新值的那句话。

    ``said`` 是用户要求这件事的那句原话。提议把它带给账本，
    即使后来用户答了编号、哪个金额跟着变，才定下是哪一笔。
    走助手这条路时，它是整理之前的那句话（``raw_text``）。
    """

    kind: EditKind
    said: str
    field: str | None = None
    words: str | None = None
    value: NewValue | None = None


@dataclass(frozen=True, kw_only=True)
class Picking:
    """这个类是在等用户选列出的哪一笔：条件，和按顺序排的标识。"""

    request: EditRequest
    conditions: Conditions
    trades: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class Choosing:
    """这个类是在等用户选哪个金额跟着变：那一笔、怎么找到的、给出的几个金额。"""

    request: EditRequest
    conditions: Conditions
    trade: str
    offered: tuple[Amount, ...]


type EditWaiting = Picking | Choosing


@dataclass(frozen=True, kw_only=True)
class EditSent:
    """这个类是到了账本的东西：那份提议、是改还是删、针对哪一笔。"""

    proposal: str
    kind: EditKind
    trade: str


@dataclass(frozen=True, kw_only=True)
class Edited:
    """这个类是改或删这一次怎么收场，和它依据的东西。

    ``reply`` 是程序对用户说的话。``waiting`` 是下一句话要回答的事，没有就是空。
    ``before`` 是账本里原来的那一笔，``after`` 是提议后的那一笔（删时是 ``None``）。
    ``listed`` 是摆出来的买卖。``checks`` 是账本拒绝提议时它的检查结果。
    """

    ending: EditEnding
    reply: str
    waiting: EditWaiting | None = None
    sent: EditSent | None = None
    before: LedgerTrade | None = None
    after: TradeFacts | None = None
    listed: tuple[LedgerTrade, ...] = ()
    checks: tuple[TradeCheck, ...] = ()
    failure: LedgerError | None = None


@dataclass(frozen=True)
class _Around:
    ledger: LedgerPort
    now: datetime
    zone: str


def start(
    call: EditCall,
    ledger: LedgerPort,
    user_said: Sequence[str],
    *,
    now: datetime,
    zone: str,
    raw_text: str | None = None,
) -> Edited:
    """这个函数找 ``call`` 点名的那一笔，提议改或删；找不到就说为什么。

    1. 找：时间、资产、方向变成条件（``asking.find_conditions``）。时间读不懂、
       账本没有这个资产，在这里用程序的话结束。一个条件都没有，就问是哪一笔，不翻遍所有买卖。
       每次都问账本，所以模型不必先列过买卖。
    2. 数和读新值，见 ``_looked``、``_onto``。
    3. 提议，见 ``_proposed``。
    4. 模型只给日期补上今年的，按用户的日期用（``edit_calls.this_year_read``）。
       查过之后，不论结果如何，回复末尾加一行说是当作今年读的（2026-11-27 定）。

    ``user_said`` 是拿来核对调用的话，已经整理过。``raw_text`` 是其中最后一句的原话，
    整理改了它时，送给账本的是原话。
    """
    try:
        return _started(call, _Around(ledger, now, zone), user_said, raw_text)
    except LedgerError as error:
        return _failed(error)


def _started(
    call: EditCall, around: _Around, user_said: Sequence[str], raw_text: str | None = None
) -> Edited:
    said = raw_text if raw_text is not None else user_said[-1]
    conditions = find_conditions(
        call.period,
        call.asset,
        call.side,
        around.ledger,
        user_said,
        now=around.now,
        zone=around.zone,
    )
    if isinstance(conditions, ProgramWords):
        return Edited(ending=EditEnding.TOLD, reply=conditions.words)
    if conditions.period is None and conditions.asset is None and conditions.side is None:
        return Edited(ending=EditEnding.NO_CONDITIONS, reply=edit_words.NO_CONDITIONS)
    request = EditRequest(kind=EditKind.DELETE, said=said)
    if call.tool is ToolName.PROPOSE_TRADE_UPDATE:
        assert call.field is not None and call.new_value is not None
        value = read_new_value(
            call.field,
            call.new_value,
            around.ledger.list_assets(),
            now=around.now,
            zone=around.zone,
        )
        if isinstance(value, NotTaken):
            return Edited(ending=EditEnding.TOLD, reply=value.words)
        request = EditRequest(
            kind=EditKind.CHANGE,
            said=said,
            field=call.field,
            words=call.new_value,
            value=value,
        )
    try:
        trades = _found(conditions, around.ledger)
    except LedgerError as error:
        if error.kind is LedgerErrorKind.ASSET_IS_CURRENCY:
            return Edited(ending=EditEnding.TOLD, reply=error.message)
        raise
    edited = _looked(trades, request, conditions, around)
    if call.this_year is None:
        return edited
    # 用户的日期是当作今年读的：查过之后要说一声（2026-11-27 定）。
    line = edit_words.this_year_line(call.this_year)
    return dataclasses.replace(edited, reply=f"{edited.reply}\n{line}")


def _looked(
    trades: tuple[LedgerTrade, ...], request: EditRequest, conditions: Conditions, around: _Around
) -> Edited:
    """这个函数说按 ``conditions`` 找到的这些买卖会怎样。

    - 一笔都没有：如实说找了什么，不放宽再找。
    - 比 ``MOST_LISTED`` 多（现在是 10 笔）：列最近的 10 笔，请用户多说一点。
    - 两笔以上：按时间从 1 起编号列出，问是哪一笔（``Picking``）。
    - 恰好一笔：接着办这一笔。
    """
    if not trades:
        return Edited(ending=EditEnding.NOT_FOUND, reply=edit_words.not_found_words(conditions))
    if len(trades) > MOST_LISTED:
        latest = trades[-MOST_LISTED:]
        reply = edit_words.too_many_words(conditions, len(trades), latest)
        return Edited(ending=EditEnding.TOO_MANY, reply=reply, listed=latest)
    if len(trades) > 1:
        return _picking(request, conditions, trades)
    return _onto(trades[0], request, conditions, around)


def _found(conditions: Conditions, ledger: LedgerPort) -> tuple[LedgerTrade, ...]:
    period = conditions.period
    return ledger.list_trades(
        TradeFilter(
            first_day=period.first_day if period is not None else None,
            last_day=period.last_day if period is not None else None,
            asset=conditions.asset,
            side=conditions.side,
        )
    ).trades


def _picking(
    request: EditRequest, conditions: Conditions, trades: Sequence[LedgerTrade], why: str = ""
) -> Edited:
    waiting = Picking(
        request=request, conditions=conditions, trades=tuple(trade.id for trade in trades)
    )
    return Edited(
        ending=EditEnding.PICKING,
        reply=edit_words.picking_words(conditions, trades, why),
        waiting=waiting,
        listed=tuple(trades),
    )


def _onto(
    trade: LedgerTrade, request: EditRequest, conditions: Conditions, around: _Around
) -> Edited:
    """这个函数办找到的那一笔：删就提议删，改就读新值、放进这笔买卖再提议。

    新值没采用，或这笔本来就是这个值，什么都不改，并说为什么。
    新数量、成交价、成交金额让三者对不上，就问另外两个里哪个跟着变（``Choosing``）。
    """
    if request.kind is EditKind.DELETE:
        return _proposed(trade, None, request, conditions, around.ledger)
    assert request.field is not None and request.value is not None
    assets = around.ledger.list_assets()
    changed = changed_trade(request.field, request.value, trade.facts, assets)
    if isinstance(changed, NotTaken):
        return Edited(ending=EditEnding.TOLD, reply=changed.words, before=trade)
    if isinstance(changed, Unchanged):
        return Edited(ending=EditEnding.TOLD, reply=edit_words.NOTHING_TO_CHANGE, before=trade)
    if isinstance(changed, Fixes):
        return _noted(_choosing(trade, changed, request, conditions), request, trade, assets)
    return _noted(
        _proposed(trade, changed, request, conditions, around.ledger), request, trade, assets
    )


def _noted(
    edited: Edited, request: EditRequest, trade: LedgerTrade, assets: Sequence[Asset]
) -> Edited:
    """这个函数给 ``edited`` 补一行：说含糊的钱的词被当成了这一格的钱。

    只有改动接着往下办时才说：已送账本，或在等哪个金额跟着变。
    举例：手续费原来是 1 USD，改成「2美金」，末尾说「美金」可能是 USDT 或美元，
    这里当作 USD（``edit_words.vague_money_line``，2026-11-28 定）。
    """
    if edited.ending not in (EditEnding.SENT, EditEnding.CHOOSING):
        return edited
    assert request.field is not None and request.value is not None
    taken = vague_taken_as(request.field, request.value, trade.facts, assets)
    if taken is None:
        return edited
    line = edit_words.vague_money_line(taken, request.field)
    return dataclasses.replace(edited, reply=f"{edited.reply}\n{line}")


def _choosing(
    trade: LedgerTrade, fixes: Fixes, request: EditRequest, conditions: Conditions, why: str = ""
) -> Edited:
    waiting = Choosing(
        request=request,
        conditions=conditions,
        trade=trade.id,
        offered=tuple(fix.follows for fix in fixes.fixes),
    )
    return Edited(
        ending=EditEnding.CHOOSING,
        reply=edit_words.choosing_words(trade, fixes, why),
        waiting=waiting,
        before=trade,
    )


def _proposed(
    trade: LedgerTrade,
    after: TradeFacts | None,
    request: EditRequest,
    conditions: Conditions,
    ledger: LedgerPort,
) -> Edited:
    """这个函数把 ``trade`` 的改动（有 ``after``）或删除（没有 ``after``）送给账本。

    两者都带用户要求它的那句原话。账本检查通过，提议就在账本里等确认；
    被拒，就说账本给的原因。账本已经没有这笔，不论是报错还是检查的代码，都说它没了。
    账本没及时回答的提议不重送（``MAYBE_SENT``），请用户去看账本。
    """
    try:
        if after is None:
            result = ledger.propose_delete(trade.id, request.said)
        else:
            result = ledger.propose_update(trade.id, after, request.said)
    except LedgerError as error:
        if error.kind is LedgerErrorKind.NOT_FOUND:
            return Edited(ending=EditEnding.TOLD, reply=edit_words.GONE, before=trade)
        if error.kind is LedgerErrorKind.TIMED_OUT:
            return Edited(
                ending=EditEnding.MAYBE_SENT,
                reply=edit_words.MAYBE_SENT,
                before=trade,
                after=after,
                failure=error,
            )
        raise
    failed = [check for check in result.checks if check.outcome is CheckOutcome.FAILED]
    if any(check.code == TARGET_NOT_FOUND for check in failed):
        return Edited(ending=EditEnding.TOLD, reply=edit_words.GONE, before=trade)
    if failed or not result.proposal_ids:
        message = failed[0].message if failed else "it was not kept."
        return Edited(
            ending=EditEnding.LEDGER_REFUSED,
            reply=edit_words.refused_words(message or ""),
            before=trade,
            after=after,
            checks=result.checks,
        )
    kind = EditKind.DELETE if after is None else EditKind.CHANGE
    proposal = result.proposal_ids[0]
    return Edited(
        ending=EditEnding.SENT,
        reply=edit_words.sent_words(proposal, conditions, after),
        sent=EditSent(proposal=proposal, kind=kind, trade=trade.id),
        before=trade,
        after=after,
    )


def answer(
    waiting: EditWaiting, said: str, ledger: LedgerPort, *, now: datetime, zone: str
) -> Edited:
    """这个函数把用户的 ``said`` 当成 ``waiting`` 所问问题的回答来读。

    回答有三种：一个编号、哪个金额跟着变、或「取消」。读不懂就把同一个问题再问一遍。
    读懂后，按同样的条件重新去账本找这一笔，按账本现在的样子用它。
    先前列过的东西不拼回去，所以这中间别处存过的改动不会被撤掉。这笔已经没了，就说它没了。
    """
    if is_cancel(said):
        return Edited(ending=EditEnding.CANCELLED, reply=edit_words.CANCELLED)
    around = _Around(ledger, now, zone)
    try:
        if isinstance(waiting, Picking):
            return _picked(waiting, said, around)
        return _chosen(waiting, said, around)
    except LedgerError as error:
        return _failed(error)


def _again(conditions: Conditions, trade_id: str, ledger: LedgerPort) -> LedgerTrade | None:
    """这个函数按同样的条件重新找 ``trade_id`` 那一笔，返回它现在的样子。"""
    return next((trade for trade in _found(conditions, ledger) if trade.id == trade_id), None)


def _picked(waiting: Picking, said: str, around: _Around) -> Edited:
    pick = read_pick(said, len(waiting.trades))
    if isinstance(pick, NotPicked):
        found = _found(waiting.conditions, around.ledger)
        listed = [trade for trade in found if trade.id in waiting.trades]
        if len(listed) != len(waiting.trades):
            return Edited(ending=EditEnding.TOLD, reply=edit_words.GONE)
        return _picking(waiting.request, waiting.conditions, listed, pick.why)
    trade = _again(waiting.conditions, waiting.trades[pick.number - 1], around.ledger)
    if trade is None:
        return Edited(ending=EditEnding.TOLD, reply=edit_words.GONE)
    return _onto(trade, waiting.request, waiting.conditions, around)


def _chosen(waiting: Choosing, said: str, around: _Around) -> Edited:
    trade = _again(waiting.conditions, waiting.trade, around.ledger)
    if trade is None:
        return Edited(ending=EditEnding.TOLD, reply=edit_words.GONE)
    request = waiting.request
    assert request.field is not None and request.value is not None
    assets = around.ledger.list_assets()
    changed = changed_trade(request.field, request.value, trade.facts, assets)
    if not isinstance(changed, Fixes):
        # 这笔买卖在提问期间变了，按它现在的样子办。
        return _onto(trade, request, waiting.conditions, around)
    follows = read_follower(said, waiting.offered)
    fix = next((one for one in changed.fixes if one.follows is follows), None)
    if follows is None or fix is None:
        why = f"I could not tell which you mean from {said.strip()!r}."
        edited = _choosing(trade, changed, request, waiting.conditions, why)
    else:
        after = with_fix(trade.facts, fix)
        edited = _proposed(trade, after, request, waiting.conditions, around.ledger)
    return _noted(edited, request, trade, assets)


def _failed(error: LedgerError) -> Edited:
    return Edited(
        ending=EditEnding.LEDGER_FAILED, reply=edit_words.failed_words(error.message), failure=error
    )


def begun(
    call: ToolCall,
    ledger: LedgerPort,
    user_said: Sequence[str],
    *,
    now: datetime,
    zone: str,
    raw_text: str | None = None,
) -> Edited:
    """这个函数接着办一次被接下的调用。

    时间若是从更长的时间里截出来的，就说固定的话，什么都不查。
    """
    verdict = judge_edit_at(call, user_said, now=now, zone=zone)
    if not isinstance(verdict, EditCall):
        return Edited(ending=EditEnding.TOLD, reply=edit_words.PERIOD_AGAIN)
    return start(verdict, ledger, user_said, now=now, zone=zone, raw_text=raw_text)


def taken_over(
    call: ToolCall,
    ledger: LedgerPort,
    user_said: Sequence[str],
    *,
    now: datetime,
    zone: str,
    raw_text: str | None = None,
) -> Edited | None:
    """这个函数在连错两步、最后一步是改或删时，只从那一个调用接着办。

    时间不是用户原话，就把模型写的、用户说的和一个例子说给用户听（``date_not_as_said_words``）。
    时间是截出来的，或新值不是用户原话，说一句固定的话。这几种都什么都不查。
    调用其实能接下，就照 ``start`` 办。

    什么时候出错：不会抛错。调用里什么都接不下去时返回 ``None``，这一轮自己的话照旧。
    """
    verdict = judge_edit_at(call, user_said, now=now, zone=zone)
    if isinstance(verdict, EditCall):
        return start(verdict, ledger, user_said, now=now, zone=zone, raw_text=raw_text)
    parts = wrong_parts(call, user_said, now=now, zone=zone)
    if parts.period_wrong:
        written = date_not_copied(call, user_said, now=now, zone=zone)
        if written is None:
            return Edited(ending=EditEnding.TOLD, reply=edit_words.PERIOD_AGAIN)
        said = raw_text if raw_text is not None else user_said[-1]
        words = edit_words.date_not_as_said_words(written, user_said, said, now=now, zone=zone)
        return Edited(ending=EditEnding.TOLD, reply=words)
    if parts.field_taken and parts.new_value_wrong:
        return Edited(ending=EditEnding.TOLD, reply=edit_words.VALUE_AGAIN)
    return None
