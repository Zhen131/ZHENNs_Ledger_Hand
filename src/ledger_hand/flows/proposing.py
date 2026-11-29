"""这个文件管一件事：把定好的一段话里的买卖，作为一份提议送给账本。

``propose`` 收到一段所有买卖都定好了的话（``recording``）和账本接口。
它把记录定稿，挑出送不了的买卖并写上原因，把其余的作为一份提议送出去。
这里不再问用户，因为用户在账本自己的页面上确认或修改。

这个文件不算数、不舍入、不换算，每个数照流程给的原样送。
它也不管买卖怎么从话里读出来，那是 ``recording`` 的事。

一条决定：账本没及时回答时，买卖可能已经被收下，所以绝不重送（``MAYBE_SENT``）。
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from ledger_hand.core.asset_words import problem_words
from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.card_record import CardRecord, card_marks
from ledger_hand.core.cost_rate import (
    RateNote,
    RateReference,
    far_from_reference,
    rate_of,
    reference_in,
    with_rate_marks,
)
from ledger_hand.core.ledger_rate import LedgerRateOutcome
from ledger_hand.core.ledger_records import (
    Asset,
    AssetKind,
    LedgerTrade,
    MarketPrice,
    Pricing,
    TradeFacts,
    TradeFilter,
)
from ledger_hand.core.ledger_table import SameCode, same_code_words, same_codes
from ledger_hand.core.marks import (
    TradeMarks,
    fee_money_mark,
    fields_sent,
    marks_for,
    no_fee_marks,
    other_zone_mark,
    sent_marks,
    with_mark,
)
from ledger_hand.core.price_check import PriceCheck, check_price, no_price, not_asked
from ledger_hand.core.stock_names import NameAbsent
from ledger_hand.core.trade import TradeDraft, TradeRecord
from ledger_hand.core.trade_card import TradeCard, card_of
from ledger_hand.core.validation import Violation, amounts_agree
from ledger_hand.extraction.issues import Issue
from ledger_hand.flows.ledger_rates import ledger_note, looked_up, trade_day
from ledger_hand.flows.progress import Progress, Stage, TradeState, TradeStatus
from ledger_hand.flows.recorded import (
    LeftOut,
    LeftOutTrade,
    MarkedTrade,
    Recorded,
    RecordEnding,
    Sent,
)
from ledger_hand.flows.recording import absent_named, finish, held_other_unit
from ledger_hand.ports import LedgerError, LedgerErrorKind, LedgerPort
from ledger_hand.settings import DEFAULT_PRICE_GAP_TIMES, DEFAULT_RATE_GAP_PERCENT

type _Sendable = TradeRecord | CardRecord
type _Numbered = tuple[int, _Sendable]


def propose(
    progress: Progress,
    ledger: LedgerPort,
    listed: Sequence[Asset] | None = None,
    *,
    gap: Decimal = DEFAULT_PRICE_GAP_TIMES,
    rate_gap: Decimal = DEFAULT_RATE_GAP_PERCENT,
) -> Recorded:
    """这个函数把 ``progress`` 里定好的买卖作为一份提议送给 ``ledger``，能送多少送多少。

    ``listed`` 是调用方这一轮已经问到的账本资产清单，有就原样用，不再问账本。
    ``gap`` 是成交价和市场价差几倍算远，``rate_gap`` 是汇率和上一笔差百分之几算远。

    有五种买卖不送，其余照送。
    一是用户说不要的。二是流程判定记不了的。三是数量用了别的单位的（ETH 写成「25U」）。
    四是资产或用的钱账本里没有的。五是两个资产共用一个代码的。
    只知道日子的买卖，只带日子送，不编几点（``date_only``）。
    账本收牌时，空格子送 ``null``，不送 0；不收牌就整笔送（``propose_add``）。
    先知道要送哪些，才向账本问一次市场价；问不了就都不比，照样送。

    什么时候出错：``progress`` 还没定完，抛 ValueError。账本问不了，返回 ``LEDGER_FAILED``。
    账本没及时回答，返回 ``MAYBE_SENT``。
    """
    if progress.stage is Stage.REVIEWING:
        progress = finish(progress)
    if progress.stage is not Stage.DONE:
        raise ValueError(f"only settled trades are proposed: {progress.stage.value}")
    left_out, records = _flow_left_out(progress)
    if not records:
        left_out = _told_by_same_code(left_out, ledger, listed)
        return Recorded(ending=RecordEnding.NOTHING_TO_SEND, progress=progress, left_out=left_out)
    try:
        listed = ledger.list_assets() if listed is None else listed
    except LedgerError as error:
        return Recorded(ending=RecordEnding.LEDGER_FAILED, progress=progress, failure=error)
    shared = {same.code: same for same in same_codes(listed)}
    left_out = tuple(_same_code(trade, shared) for trade in left_out)
    assets = {asset.code: asset for asset in listed if asset.code not in shared}
    said = progress.raw_text if progress.raw_text is not None else progress.passage
    numbers, trades, not_sent = _sendable(records, assets, shared, said)
    left_out = tuple(sorted((*left_out, *not_sent), key=lambda trade: trade.number))
    if not trades:
        return Recorded(ending=RecordEnding.NOTHING_TO_SEND, progress=progress, left_out=left_out)
    rates = _rates(numbers, dict(records), progress, ledger, rate_gap, assets)
    trades = tuple(
        dataclasses.replace(card, cost_rate=rates[number].rate) if number in rates else card
        for number, card in zip(numbers, trades, strict=True)
    )
    said_zone = progress.other_zone
    zone_words = (said_zone, progress.setting.zone) if said_zone is not None else None
    no_fees = {position + 1: words for position, words in progress.fees_said_none}
    marked = _marked(
        numbers, dict(records), ledger, assets, gap, rates, zone_words, no_fees=no_fees
    )
    trades = tuple(
        dataclasses.replace(card, marks=sent_marks(one.marks, fields_sent(card)))
        for card, one in zip(trades, marked, strict=True)
    )
    return _sent(progress, ledger, numbers, trades, left_out, marked)


def _rates(
    numbers: tuple[int, ...],
    records: Mapping[int, _Sendable],
    progress: Progress,
    ledger: LedgerPort,
    rate_gap: Decimal,
    assets: Mapping[str, Asset],
) -> dict[int, RateNote]:
    """这个函数返回每笔用了别的钱付的买卖，按编号给出汇率和比较结果。

    比较是和账本的汇率比，或和同样付法的上一笔比。
    先向账本要汇率，每一对钱问一次，问到这一对买卖里最晚的那天。
    说的成交价和市场价的比较不在这里做，由 ``_marked`` 做。
    举例：买 3 个，成交价按资产自己的钱说 36.2，实际付 100 → 汇率 1.086。
    """
    rated: dict[int, RateNote] = {}
    every: list[tuple[LedgerTrade, ...] | None] = []
    share = rate_gap / 100
    setting = progress.setting
    worked: list[tuple[int, _Sendable, Decimal, date, bool]] = []
    pairs: dict[tuple[str, str], list[date]] = {}
    for number in numbers:
        record = records[number]
        said = record.said_price
        if said is None or record.quantity is None or record.total is None:
            continue
        rate = rate_of(record.quantity, said.amount, record.total)
        occurred = record.occurred
        day, day_said = trade_day(
            occurred.calendar_date if occurred is not None else None, setting.now, setting.zone
        )
        worked.append((number, record, rate, day, day_said))
        pairs.setdefault((said.paid, said.money), []).append(day)
    looked = looked_up(ledger, assets, pairs) if pairs else {}
    for number, record, rate, day, day_said in worked:
        said = record.said_price
        assert said is not None and record.quantity is not None and record.total is not None
        reference = _reference(record, progress, ledger, every)
        from_ledger = ledger_note(
            rate,
            looked[(said.paid, said.money)],
            day,
            day_said=day_said,
            reference=reference,
            limit=rate_gap,
        )
        if from_ledger.outcome is LedgerRateOutcome.COMPARED:
            # 已经和账本自己的汇率比过了，上一笔就不再参与。
            reference = None
        far = reference is not None and far_from_reference(rate, reference.rate, share)
        dropped = said.dropped
        disagrees = dropped is not None and not amounts_agree(
            record.quantity, dropped, record.total
        )
        kind = progress.setting.assets.kind_of(record.coin)
        note = RateNote(
            rate=rate,
            said=said,
            quantity=record.quantity,
            total=record.total,
            each="a share" if kind == AssetKind.STOCK.value else f"per {record.coin}",
            reference=reference,
            reference_far=far,
            dropped_disagrees=disagrees,
            ledger=from_ledger,
        )
        rated[number] = note
    return rated


def _reference(
    record: _Sendable,
    progress: Progress,
    ledger: LedgerPort,
    every: list[tuple[LedgerTrade, ...] | None],
) -> RateReference | None:
    """这个函数返回拿来和 ``record`` 的汇率比的那一笔，没有就返回 ``None``。

    先用查这种钱时已经列出的这个资产自己的买卖。
    再用账本里不带条件的全部买卖，资产自己的排在前面。这一份整份提议只问一次，存在 ``every`` 里。
    账本问不了就没有。
    """
    said = record.said_price
    assert said is not None
    setting = progress.setting
    priced = dict(setting.assets.priced_in)
    own = dict(progress.last_moneys).get(record.coin)
    if own is not None:
        found = reference_in(own.listed, said.paid, said.money, priced, setting.now)
        if found is not None:
            return found
    if not every:
        try:
            every.append(ledger.list_trades(TradeFilter()).trades)
        except LedgerError:
            every.append(None)
    listed = every[0]
    if listed is None:
        return None
    mine = tuple(trade for trade in listed if trade.facts.asset == record.coin)
    found = reference_in(mine, said.paid, said.money, priced, setting.now)
    if found is not None:
        return found
    return reference_in(listed, said.paid, said.money, priced, setting.now)


def _marked(
    numbers: tuple[int, ...],
    records: Mapping[int, _Sendable],
    ledger: LedgerPort,
    assets: Mapping[str, Asset],
    gap: Decimal,
    rates: Mapping[int, RateNote],
    zone_words: tuple[str, str] | None = None,
    *,
    no_fees: Mapping[int, str] | None = None,
) -> tuple[MarkedTrade, ...]:
    """这个函数返回每笔要送的买卖：成交价和市场价比过，格子也标好了。

    账本只问一次市场价。问不了就不比成交价，买卖照样送（2026-11-25 定）。
    ``zone_words`` 是话里说的另一个时区和账本的时区（``other_zone_said``）：
    有时间的买卖，时间都标成可疑。
    ``no_fees`` 按买卖编号放用户的原话，手续费是据此记成 0 的（``Progress.fees_said_none``）：
    手续费和它的钱标成推的（``no_fee_marks``）。
    """
    markets: tuple[MarketPrice, ...] = ()
    failure: str | None = None
    try:
        markets = ledger.market_prices()
    except LedgerError as error:
        failure = error.message
    marked: list[MarkedTrade] = []
    for number in numbers:
        record = records[number]
        check = _price_check(record, markets, failure, gap)
        asset = assets.get(record.coin)
        name = asset.name if asset is not None else None
        if isinstance(record, CardRecord):
            marks = card_marks(record, check, asset_name=name)
        else:
            marks = marks_for(record, check, asset_name=name)
        fee_money = _fee_money_apart(record, assets)
        if fee_money is not None:
            marks = with_mark(marks, fee_money_mark(fee_money, record.quote or ""))
        occurred = record.occurred
        if zone_words is not None and occurred is not None:
            date_only = not isinstance(occurred.value, datetime)
            words, zone = zone_words
            marks = with_mark(marks, other_zone_mark(words, zone, date_only=date_only))
        marks = _no_fee_marked(marks, (no_fees or {}).get(number), record.fee_coin)
        note = rates.get(number)
        if note is not None:
            note = dataclasses.replace(
                note, market=_said_check(note, record, markets, failure, gap)
            )
            marks = with_rate_marks(marks, note, record.coin)
        marked.append(MarkedTrade(marks=marks, price=check, rate=note))
    return tuple(marked)


def _no_fee_marked(marks: TradeMarks, words: str | None, money: str | None) -> TradeMarks:
    """这个函数给 ``marks`` 把手续费和它的钱标成推的，依据是用户的原话 ``words``。

    ``words`` 是 ``None`` 就原样返回。``money`` 是送出的手续费用的钱。
    """
    for mark in no_fee_marks(words, money) if words is not None else ():
        marks = with_mark(marks, mark)
    return marks


def _fee_money_apart(record: _Sendable, assets: Mapping[str, Asset]) -> str | None:
    """这个函数在手续费用的钱和付款的钱不同时返回手续费的钱，否则返回 ``None``。

    手续费用的是买卖的资产本身，或手续费、付款的钱是空的，都不算。
    举例：用 USD 付，手续费用 EUR → 答 "EUR"（2026-11-26 定）。
    """
    fee, paid = record.fee_coin, record.quote
    if fee is None or paid is None or fee == paid or fee == record.coin:
        return None
    asset = assets.get(fee)
    if asset is None or not (asset.kind is AssetKind.CASH or asset.pricing is Pricing.CAN_PRICE):
        return None
    return fee


def _said_check(
    note: RateNote,
    record: _Sendable,
    markets: Sequence[MarketPrice],
    failure: str | None,
    gap: Decimal,
) -> PriceCheck | None:
    """这个函数拿资产自己的钱说的成交价，和同一种钱的市场价比。

    账本问不了市场价，就返回 ``None``。
    """
    if failure is not None:
        return None
    own = [market for market in markets if market.asset == record.coin]
    return check_price(note.said.amount, note.said.money, own, gap)


def _price_check(
    record: _Sendable, markets: Sequence[MarketPrice], failure: str | None, gap: Decimal
) -> PriceCheck:
    """这个函数拿一笔买卖的成交价和它资产的市场价比；牌里没有成交价就不比。"""
    if record.price is None:
        return no_price(record.quote)
    if failure is not None:
        return not_asked(record.price, record.quote, failure)
    own = [market for market in markets if market.asset == record.coin]
    return check_price(record.price, record.quote, own, gap)


def _sent(
    progress: Progress,
    ledger: LedgerPort,
    numbers: tuple[int, ...],
    trades: tuple[TradeCard, ...],
    left_out: tuple[LeftOutTrade, ...],
    marked: tuple[MarkedTrade, ...],
) -> Recorded:
    try:
        said = progress.raw_text if progress.raw_text is not None else progress.passage
        if progress.setting.unfinished:
            result = ledger.propose_cards(trades, said)
        else:
            whole = tuple(card.facts for card in trades if card.facts is not None)
            if len(whole) != len(trades):
                raise ValueError("a trade with an empty cell goes only to a ledger that takes it")
            result = ledger.propose_add(whole, said)
    except LedgerError as error:
        if error.kind is LedgerErrorKind.TIMED_OUT:
            # 账本的第 4 条规矩：它可能已经收下了，绝不再送。
            return Recorded(
                ending=RecordEnding.MAYBE_SENT,
                progress=progress,
                trades=trades,
                numbers=numbers,
                marked=marked,
                left_out=left_out,
                failure=error,
            )
        return Recorded(ending=RecordEnding.LEDGER_FAILED, progress=progress, failure=error)
    if len(result.checks) != len(trades):
        raise ValueError("the ledger answered a number of checks that is not the trades sent")
    if result.none_passed:
        ending = RecordEnding.LEDGER_REFUSED
    else:
        ending = RecordEnding.SENT if result.all_passed else RecordEnding.PARTLY_SENT
    return Recorded(
        ending=ending,
        progress=progress,
        trades=trades,
        numbers=numbers,
        marked=marked,
        left_out=left_out,
        checks=result.checks,
        sent=Sent(proposals=result.proposal_ids) if result.proposal_ids else None,
    )


def _flow_left_out(progress: Progress) -> tuple[tuple[LeftOutTrade, ...], tuple[_Numbered, ...]]:
    """这个函数返回流程没送的买卖和各自的原因，以及它的记录，每个都带编号。"""
    left_out: list[LeftOutTrade] = []
    records: list[_Numbered] = []
    assets = progress.setting.assets
    for number, trade in enumerate(progress.trades, start=1):
        if trade.status is TradeStatus.RECORDED and trade.record is not None:
            records.append((number, trade.record))
        elif trade.status is TradeStatus.UNFINISHED and trade.card is not None:
            records.append((number, trade.card))
        elif trade.status is TradeStatus.CANNOT_RECORD:
            absent = absent_named(progress, number - 1)
            if absent is not None and isinstance(absent.found, NameAbsent):
                left_out.append(_name_absent(number, absent.word, absent.found.codes))
                continue
            left_out.append(_cannot_record(number, trade, assets, progress.issues))
        else:
            left_out.append(LeftOutTrade(number=number, why=LeftOut.SKIPPED))
    return tuple(left_out), tuple(records)


def _name_absent(number: int, word: str, codes: tuple[str, ...]) -> LeftOutTrade:
    """这个函数说一笔被拦下的买卖：程序的公司名字表给它的代码，账本里都没有。

    给出这些代码，和原话里的名字。举例：「特斯拉」而账本里没有 TSLA。
    """
    return LeftOutTrade(
        number=number, why=LeftOut.NAME_NOT_IN_LEDGER, code=codes[0], reason=word, codes=codes
    )


def _cannot_record(
    number: int, trade: TradeState, assets: AssetTable, issues: tuple[Issue, ...]
) -> LeftOutTrade:
    """这个函数说流程判定记不了的一笔买卖为什么不送；账本自己的原因点名说。

    用账本资产清单造出的表，能按用户的话说清三种。
    一是把钱当资产买卖。二是资产或手续费资产账本没有。三是账本不用来定成交价的钱。
    第二道守卫同样这样说。别的原因用流程自己的话。
    一开始就被拦、又没有核心给的原因的，先说它数量用的单位。
    """
    draft = trade.draft
    if trade.reason is None:
        held = held_other_unit(number - 1, draft, issues, assets)
        if held is not None:
            return LeftOutTrade(
                number=number,
                why=LeftOut.QUANTITY_IN_OTHER_UNIT,
                code=draft.coin,
                quantity=draft.quantity,
                unit=held.phrase,
            )
    if assets.from_ledger:
        named = _ledger_reason(number, draft, trade.reason, assets)
        if named is not None:
            return named
    reason = (
        problem_words(trade.reason, ledger=assets.from_ledger) if trade.reason is not None else None
    )
    return LeftOutTrade(number=number, why=LeftOut.CANNOT_RECORD, reason=reason)


def _ledger_reason(
    number: int, draft: TradeDraft, reason: object, assets: AssetTable
) -> LeftOutTrade | None:
    coin = draft.coin
    if coin is not None and assets.money(coin).reading is not MoneyReading.NOT_MONEY:
        return LeftOutTrade(number=number, why=LeftOut.MONEY_TRADED, code=coin)
    lacked = _money_lacked(draft, reason, assets)
    if lacked is not None:
        return LeftOutTrade(number=number, why=lacked[0], code=lacked[1])
    if reason is Violation.ASSET_NOT_IN_LEDGER and coin is not None:
        return LeftOutTrade(number=number, why=LeftOut.NOT_IN_LEDGER, code=coin)
    if reason is Violation.FEE_ASSET_NOT_IN_LEDGER and draft.fee_coin is not None:
        return LeftOutTrade(number=number, why=LeftOut.NOT_IN_LEDGER, code=draft.fee_coin)
    if reason is Violation.QUOTE_CANNOT_PRICE and draft.quote is not None:
        code = assets.money(draft.quote).code or draft.quote
        return LeftOutTrade(number=number, why=LeftOut.QUOTE_CANNOT_PRICE, code=code)
    return None


def _money_lacked(
    draft: TradeDraft, reason: object, assets: AssetTable
) -> tuple[LeftOut, str] | None:
    """这个函数说用账本没有的钱定成交价或收手续费的买卖为什么不送，以及是哪种钱。

    举例：「价格2200欧元」而账本里没有欧元，说成账本还没有 EUR 这种货币，
    不说成它缺一个资产。
    """
    if reason is Violation.QUOTE_CANNOT_PRICE and draft.quote is not None:
        code = assets.missing_money(draft.quote)
        if code is not None:
            return LeftOut.MONEY_NOT_IN_LEDGER, code
    if reason is Violation.FEE_ASSET_NOT_IN_LEDGER and draft.fee_coin is not None:
        code = assets.missing_money(draft.fee_coin)
        if code is not None:
            return LeftOut.FEE_MONEY_NOT_IN_LEDGER, code
    return None


def _told_by_same_code(
    left_out: tuple[LeftOutTrade, ...], ledger: LedgerPort, listed: Sequence[Asset] | None
) -> tuple[LeftOutTrade, ...]:
    """这个函数在什么都没送时，改说看着像账本缺资产的买卖。

    原因若是两个资产共用代码，就改成点出这两个资产。
    原因确是这个才改。只有那时才去问账本的资产清单；问不了就保持原话。
    """
    if not any(trade.why in _SAME_CODE_MAY_TELL for trade in left_out):
        return left_out
    if listed is None:
        try:
            listed = ledger.list_assets()
        except LedgerError:
            return left_out
    shared = {same.code: same for same in same_codes(listed)}
    return tuple(_same_code(trade, shared) for trade in left_out)


# 一笔买卖因账本似乎缺这个资产而不送时，原因可能其实是两个资产共用它的代码。
_SAME_CODE_MAY_TELL = frozenset({LeftOut.NOT_IN_LEDGER, LeftOut.NAME_NOT_IN_LEDGER})


def _same_code(trade: LeftOutTrade, shared: Mapping[str, SameCode]) -> LeftOutTrade:
    """这个函数把因账本缺资产而不送的一笔，改成共用这个代码的两个资产来说。

    只在表里没有它正是因为共用时才改。公司名字表里的名字，它的任何一个代码都可能是共用的。
    """
    if trade.why not in _SAME_CODE_MAY_TELL:
        return trade
    codes = trade.codes or ((trade.code,) if trade.code is not None else ())
    named = next((code for code in codes if code in shared), None)
    if named is None:
        return trade
    words = same_code_words(shared[named])
    return LeftOutTrade(number=trade.number, why=LeftOut.SAME_CODE, code=named, reason=words)


def _sendable(
    records: Sequence[_Numbered],
    assets: Mapping[str, Asset],
    shared: Mapping[str, SameCode],
    said: str,
) -> tuple[tuple[int, ...], tuple[TradeCard, ...], tuple[LeftOutTrade, ...]]:
    """这个函数返回能送的记录（变成牌，带编号），和其余的买卖及原因。"""
    numbers: list[int] = []
    trades: list[TradeCard] = []
    not_sent: list[LeftOutTrade] = []
    for number, record in records:
        named = next((code for code in _codes(record) if code in shared), None)
        if named is not None:
            words = same_code_words(shared[named])
            not_sent.append(
                LeftOutTrade(number=number, why=LeftOut.SAME_CODE, code=named, reason=words)
            )
            continue
        why = _why_not(number, record, assets)
        if why is not None:
            not_sent.append(why)
            continue
        numbers.append(number)
        if isinstance(record, CardRecord):
            trades.append(_card(record, assets, said))
        else:
            trades.append(card_of(_facts(record, assets, said)))
    return tuple(numbers), tuple(trades), tuple(not_sent)


def _codes(record: _Sendable) -> tuple[str, ...]:
    return tuple(code for code in (record.coin, record.fee_coin, record.quote) if code)


def _why_not(number: int, record: _Sendable, assets: Mapping[str, Asset]) -> LeftOutTrade | None:
    for code in (record.coin, record.fee_coin, record.quote):
        if code is not None and code not in assets:
            return LeftOutTrade(number=number, why=LeftOut.NOT_IN_LEDGER, code=code)
    quote = record.quote
    if quote is not None and assets[quote].pricing is not Pricing.CAN_PRICE:
        return LeftOutTrade(number=number, why=LeftOut.QUOTE_CANNOT_PRICE, code=quote)
    return None


def _card(record: CardRecord, assets: Mapping[str, Asset], said: str) -> TradeCard:
    """这个函数把留了空格子定下来的一笔买卖，变成账本收的牌：每个空格子是 ``None``。

    只有日子，就用那天的开头，和记录一样；连日子都没有，就没有时间和时区。
    """
    occurred = record.occurred
    moment: datetime | None = None
    date_only = False
    zone: str | None = None
    if occurred is not None:
        zone = occurred.time_zone
        value = occurred.value
        date_only = not isinstance(value, datetime)
        moment = value if isinstance(value, datetime) else _start_of(value, zone)
    return TradeCard(
        occurred=moment,
        side=record.side,
        asset=assets[record.coin].code,
        quantity=record.quantity,
        price=record.price,
        total=record.total,
        quote=assets[record.quote].code if record.quote is not None else None,
        fee=record.fee,
        fee_asset=assets[record.fee_coin].code if record.fee_coin is not None else None,
        platform=record.platform if record.platform is not None else "",
        note=record.note if record.note is not None else "",
        raw_text=said,
        zone=zone,
        date_only=date_only,
        cost_rate=None,
    )


def _facts(record: TradeRecord, assets: Mapping[str, Asset], said: str) -> TradeFacts:
    """这个函数把记录变成账本收的样子：每个数都照流程给的原样。

    只知道日子的买卖，时间取那天的开头，带上那天在它时区里的偏移，并标明（``date_only``）。
    """
    moment = record.occurred.value
    date_only = not isinstance(moment, datetime)
    if date_only:
        moment = _start_of(moment, record.occurred.time_zone)
    assert isinstance(moment, datetime)
    return TradeFacts(
        occurred=moment,
        side=record.side,
        asset=assets[record.coin].code,
        quantity=record.quantity,
        price=record.price,
        total=record.total,
        quote=assets[record.quote].code,
        fee=record.fee,
        fee_asset=assets[record.fee_coin].code,
        platform=record.platform if record.platform is not None else "",
        note=record.note if record.note is not None else "",
        raw_text=said,
        zone=record.occurred.time_zone,
        date_only=date_only,
        cost_rate=None,
    )


def _start_of(day: date, zone: str) -> datetime:
    """这个函数返回 ``day`` 在 ``zone`` 里的开头，带那一刻固定的偏移。

    举例：2026-11-28 在 Europe/Budapest → 2026-11-28 00:00，偏移 +01:00。
    """
    start = datetime.combine(day, time(0), tzinfo=ZoneInfo(zone))
    offset = start.utcoffset()
    assert offset is not None
    return start.replace(tzinfo=timezone(offset))
