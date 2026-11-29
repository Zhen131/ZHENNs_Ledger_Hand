"""这个文件管一件事：把模型表里的一行变成一份草稿，同时记下它引出的问题。

draft_from_row 收一行（模型写的样子）和每一行共用的条件，
条件是原话、资产表、当前时刻和时区。它交回 RowDraft：草稿、问题，和这一行用上的数。
每个抄来的字段都走同样几步。先查片段是不是原话的一部分，不是就留空并记一条问题。
是的话，片段（原话自己的字）往下走，按 core 的规矩变成值。
数量、成交价、成交金额、手续费要多查一道：不能是更长的数的一部分。
数后面的单位是用户自己写的，可以用来填计价货币和手续费货币。数量后面的单位只查不填。

这个文件不替用户猜任何东西：上面几步都填不上的格子留空。
每份草稿的原话都是整段话，一个字不改。买卖方向由模型从三个词里选，照原样收。
一条决定：两种读法给出不同值的成交价（「30万一个」）两种都不收，价留空。
2026-11-28 派活会话定：程序不在两种读法之间替用户选，宁可提一个数，也不悄悄记一笔。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.coins import spoken_key
from ledger_hand.core.numbers import AmountReading, NotANumber, Recognised, Unsure, read_amount
from ledger_hand.core.timeparse import TimeRecognised, TwoCandidates, read_time
from ledger_hand.core.trade import MoneysSaid, OccurredTime, TradeDraft
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.passage import Passage, Piece, PieceMiss
from ledger_hand.extraction.reply_parser import ReplyRow
from ledger_hand.extraction.reply_table import Field
from ledger_hand.extraction.row_moneys import says_vague_money, settle_moneys
from ledger_hand.extraction.unit_currency import currencies_in_unit, word_identity

_MISSES = {
    PieceMiss.NOT_IN_PASSAGE: IssueKind.NOT_IN_PASSAGE,
    PieceMiss.CUTS_A_NUMBER: IssueKind.CUTS_A_NUMBER,
}
_NUMBER_FIELDS = (Field.QUANTITY, Field.PRICE, Field.TOTAL, Field.FEE)
# 数字段里，只有读出来了才算用上它的数的那几个。
_USED_WHEN_READ = (Field.QUANTITY, Field.PRICE, Field.TOTAL)


def _uses_its_numbers(name: Field, value: Decimal | None, cell: AmountReading | None) -> bool:
    """这个函数查这一行是不是用上了字段 name 的片段里的数，不管有没有读出 value。

    数量、成交价、成交金额没读出来时不算用上。
    因为它们会从另外两个算出来，比如「1,5 个 ETH」留空后，数量变成成交金额除以成交价。
    不这样数，用户说的数就悄悄丢了。
    手续费没读出来也算用上：它留空并说明留空。
    「零手续费」记账时读成没有手续费，再提醒「零」就错了。
    有一种情况四个格子都不算用上：同一个写法有两种读法（「30万一个」），要用户再说。
    举例：手续费「零手续费」没读出来，用上「零」。手续费「30万一个」有两种读法，一个也不用，
    「30万一」会列在没用上的数里。
    手续费那条是 2026-11-28 派活会话定的，两种读法那条是 2026-11-29 定的。
    """
    if cell is not None and cell.two_ways:
        return False
    return value is not None or name not in _USED_WHEN_READ


@dataclass(frozen=True)
class Surroundings:
    """这个类是一次回答里每一行读时都要对照的条件。"""

    passage: Passage
    assets: AssetTable
    now: datetime
    zone: str


@dataclass(frozen=True)
class PricePlace:
    """这个类记一行的成交价是从原话哪里读的、值多少、怎么读的。

    start 和 end 是成交价这个数在原话里的位置，去掉的「一个」不算在内。
    units 是单位词，counters 是量词，是读这个价时用的，这样原话别处也能照同样办法读。
    """

    start: int
    end: int
    value: Decimal
    units: tuple[str, ...]
    counters: tuple[str, ...]


@dataclass(frozen=True)
class RowDraft:
    """这个类是一行变成的草稿、它的问题，和它用上的原话里的数。

    numbers 是这一行片段里的数，整理后的样子。没读出来的数量、成交价、成交金额的数不算。
    成交价去掉的那个「一个」的「一」，单独算数时也不算：「一个65000」只用上 "65000"。
    price 说成交价是从哪里读的，读出来了才有。
    held 是这一行各片段在原话里的位置，不管读没读出来，成交价去掉的「一个」不算在内。
    落在里面的「一」只会被当成这一行的数。
    """

    draft: TradeDraft
    issues: tuple[Issue, ...]
    numbers: tuple[str, ...]
    moneys: MoneysSaid | None = None
    price: PricePlace | None = None
    held: tuple[tuple[int, int], ...] = ()


@dataclass
class _Row:
    """这个类是处理一行时记录进度的东西。"""

    position: int
    around: Surroundings
    texts: dict[Field, str] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)

    def note(self, kind: IssueKind, at: Field | None = None, **details: object) -> None:
        self.issues.append(Issue(kind=kind, draft=self.position, field=at, **details))  # type: ignore[arg-type]


def draft_from_row(row: ReplyRow, position: int, around: Surroundings) -> RowDraft:
    """这个函数把 row 变成草稿，当作第 position 份草稿。

    顺序是：找片段，读各格的数，记单位，决定钱的说法，再读时间，最后拼成草稿。
    读不出的格子留空，并在问题里写明原因。
    """
    work = _Row(position, around)
    pieces = _pieces(row.cells, work)
    work.texts = {name: piece.text for name, piece in pieces.items()}
    allowed = _allowed_words(work.texts)
    units = _read_units(allowed, around.assets)
    counters = tuple(around.assets.extra_units)
    cells = _read_cells(work.texts, units, counters)
    said = _units_said(cells)
    vague = says_vague_money(said, work.texts, around.assets, allowed)
    amounts: dict[Field, Decimal | None] = {}
    for name in _NUMBER_FIELDS:
        amounts[name], unit = _number(name, work, cells.get(name))
        if unit is not None and (not vague or name is Field.QUANTITY):
            _use_unit(name, unit, work, allowed)
    if vague:
        for kind, at, phrase in settle_moneys(said, work.texts, around.assets, allowed):
            work.note(kind, at, phrase=phrase)
    draft = TradeDraft(
        side=row.side,
        coin=_coin(work.texts.get(Field.COIN), around.assets),
        quantity=amounts[Field.QUANTITY],
        price=amounts[Field.PRICE],
        total=amounts[Field.TOTAL],
        quote=work.texts.get(Field.PRICE_CURRENCY),
        fee=amounts[Field.FEE],
        fee_coin=work.texts.get(Field.FEE_CURRENCY),
        occurred=_time(work),
        platform=work.texts.get(Field.PLATFORM),
        note=work.texts.get(Field.OPINION),
        raw_text=around.passage.text,
    )
    held = {name: _held(piece, cells.get(name)) for name, piece in pieces.items()}
    numbers = tuple(
        number
        for name, piece in pieces.items()
        if _uses_its_numbers(name, amounts.get(name), cells.get(name))
        for number in _numbers_used(piece, held[name], around.passage)
    )
    price = None
    if amounts[Field.PRICE] is not None:
        start, end = held[Field.PRICE]
        price = PricePlace(start, end, amounts[Field.PRICE], units, counters)
    moneys = _moneys_said(said, around.assets, allowed)
    return RowDraft(draft, tuple(work.issues), numbers, moneys, price, tuple(held.values()))


def _read_cells(
    texts: Mapping[Field, str], units: tuple[str, ...], counters: tuple[str, ...]
) -> dict[Field, AmountReading]:
    """这个函数用 numbers.read_amount 读每个数字格，成交价当作一个的价来读。"""
    return {
        name: read_amount(texts[name], units, counters, price=name is Field.PRICE)
        for name in _NUMBER_FIELDS
        if name in texts
    }


def _held(piece: Piece, cell: AmountReading | None) -> tuple[int, int]:
    """这个函数说一个字段的片段在原话哪里。
    通常是整个片段；成交价去掉「一个」读时，是剩下的那一部分（「一个65000」剩 "65000"）。"""
    if cell is None:
        return piece.start, piece.end
    return piece.start + cell.start, piece.start + cell.end


def _numbers_used(piece: Piece, held: tuple[int, int], passage: Passage) -> tuple[str, ...]:
    """这个函数列出 piece 里伸进 held 的数；成交价去掉过「一个」时才不是全部。

    那时成交价只用伸进剩下那部分的数。
    举例：「一个65000」用 "65000" 不用「一」；「六万五一个」用「六万五一」，就是读出它的那个数。
    """
    if held == (piece.start, piece.end):
        return piece.numbers
    start, end = held
    return tuple(
        place.tidied
        for place in passage.number_places
        if piece.start <= place.start
        and place.end <= piece.end
        and place.start < end
        and start < place.end
    )


def _moneys_said(
    said: Mapping[Field, str], assets: AssetTable, allowed: tuple[str, ...]
) -> MoneysSaid | None:
    """这个函数列出成交价、成交金额、手续费的单位各说的是哪个钱的词。
    成交金额说了一种钱才列。

    只有按账本清单建的资产表才这样做。单位不是钱，或者说了好几个词，那个金额就是 None。
    举例：「128欧元」和「69.5美元」→ 答：成交金额「欧元」，成交价「美元」。
    这样记账时能发现：花了欧元买的资产，是用美元标价的。
    """
    if not assets.from_ledger:
        return None
    words = {name: _one_money(said.get(name), assets, allowed) for name in _MONEY_FIELDS}
    if words[Field.TOTAL] is None:
        return None
    return MoneysSaid(price=words[Field.PRICE], total=words[Field.TOTAL], fee=words[Field.FEE])


_MONEY_FIELDS = (Field.PRICE, Field.TOTAL, Field.FEE)


def _one_money(unit: str | None, assets: AssetTable, allowed: tuple[str, ...]) -> str | None:
    if unit is None:
        return None
    named = currencies_in_unit(unit, assets, allowed)
    if len(named) != 1:
        return None
    text = named[0].text
    if assets.money(text).reading is MoneyReading.NOT_MONEY and assets.missing_money(text) is None:
        return None
    return text


def _allowed_words(texts: Mapping[Field, str]) -> tuple[str, ...]:
    """这个函数列出这笔买卖的币和手续费的币，照写的样子，它们是可能指货币的单位词。"""
    return tuple(texts[name] for name in (Field.COIN, Field.FEE_CURRENCY) if name in texts)


def _read_units(allowed: tuple[str, ...], assets: AssetTable) -> tuple[str, ...]:
    """这个函数列出交给读数那段的单位词：allowed、资产表自己的单位词、钱的词。

    表自己的单位词（「股」）只交给读数的那段。
    它们不指任何货币，所以不会交给读单位的那一步。
    钱的词放在最后，只有按账本清单建的表才有，比如「欧元」；内置的表没有。
    """
    return (*allowed, *assets.extra_units, *assets.money_units)


def _units_said(cells: Mapping[Field, AmountReading]) -> dict[Field, str]:
    """这个函数列出每个数字格后面写的单位，读的时候没带提醒的；按字段的顺序。"""
    said: dict[Field, str] = {}
    for name in _NUMBER_FIELDS:
        cell = cells.get(name)
        if (
            cell is not None
            and isinstance(cell.reading, Recognised)
            and cell.reading.unit is not None
        ):
            said[name] = cell.reading.unit
    return said


def _pieces(cells: Mapping[Field, str], work: _Row) -> dict[Field, Piece]:
    """这个函数找出这一行各片段对应的原话；不是原话一部分的，记一条问题。

    先找文字类的片段，因为币和手续费的币，是后面判断数字片段要用的单位词。
    """
    passage = work.around.passage
    found: dict[Field, Piece | PieceMiss] = {
        name: passage.find(phrase) for name, phrase in cells.items() if name not in _NUMBER_FIELDS
    }
    allowed = _read_units(
        _allowed_words(
            {name: piece.text for name, piece in found.items() if isinstance(piece, Piece)}
        ),
        work.around.assets,
    )
    for name in _NUMBER_FIELDS:
        if name in cells:
            found[name] = passage.find_number(cells[name], allowed)
    pieces: dict[Field, Piece] = {}
    for name, phrase in cells.items():
        result = found[name]
        if isinstance(result, PieceMiss):
            work.note(_MISSES[result], name, phrase=phrase)
        else:
            pieces[name] = result
    return pieces


def _coin(text: str | None, assets: AssetTable) -> str | None:
    if text is None:
        return None
    coin = assets.find(text)
    return coin.symbol if coin is not None else spoken_key(text)


def _number(
    name: Field, work: _Row, cell: AmountReading | None
) -> tuple[Decimal | None, str | None]:
    """这个函数取一个数字格的值和跟着它的单位；没有就都是 None。

    读出来带提醒的，值保留，提醒记成问题。拿不准或不是数的，留空并记原因。
    """
    text = work.texts.get(name)
    if text is None or cell is None:
        return None, None
    reading = cell.reading
    if isinstance(reading, Recognised):
        for caution in reading.cautions:
            work.note(IssueKind.NUMBER_CAUTION, name, phrase=text, cause=caution)
        return reading.value, reading.unit
    if isinstance(reading, Unsure):
        work.note(IssueKind.NUMBER_UNSURE, name, phrase=text, cause=reading.reason)
    elif isinstance(reading, NotANumber):
        work.note(IssueKind.NOT_A_NUMBER, name, phrase=text)
    return None, None


# 每个数字格后面的单位，说的是哪个字段的货币。
# 以及它说的货币和那个字段不一样时，记哪种问题。
_UNIT_TARGETS = {
    Field.PRICE: (Field.PRICE_CURRENCY, IssueKind.UNIT_NOT_THE_PRICE_CURRENCY),
    Field.TOTAL: (Field.PRICE_CURRENCY, IssueKind.UNIT_NOT_THE_PRICE_CURRENCY),
    Field.FEE: (Field.FEE_CURRENCY, IssueKind.UNIT_NOT_THE_FEE_CURRENCY),
    Field.QUANTITY: (Field.COIN, IssueKind.UNIT_NOT_THE_COIN),
}


def _use_unit(name: Field, unit: str, work: _Row, allowed: tuple[str, ...]) -> None:
    assets = work.around.assets
    named = currencies_in_unit(unit, assets, allowed)
    if not named:
        return
    target, mismatch = _UNIT_TARGETS[name]
    if name is not Field.QUANTITY and len(named) > 1:
        work.note(IssueKind.UNIT_NAMES_SEVERAL, name, phrase=unit)
        return
    current = work.texts.get(target)
    if current is None and name is not Field.QUANTITY:
        work.texts[target] = named[0].text
        return
    wanted = None if current is None else word_identity(current, assets)
    if any(word.identity != wanted for word in named):
        work.note(mismatch, name, phrase=unit)
        if assets.from_ledger and target is Field.PRICE_CURRENCY and current is not None:
            _two_moneys_said(current, named[0].text, work)


def _two_moneys_said(current: str, other: str, work: _Row) -> None:
    """这个函数处理成交价和成交金额说了两种不同的钱：不替用户选钱。

    用按账本清单建的表时，两种说法不会互相顶替。
    其中一种是账本不用来计价的钱，就保留那个词，这笔记不了。
    两种都能计价，就把这个词去掉，问用户是哪种钱。
    """
    assets = work.around.assets
    readings = {word: assets.money(word).reading for word in (current, other)}
    if MoneyReading.NOT_MONEY in readings.values():
        return
    cannot = [word for word, reading in readings.items() if reading is MoneyReading.CANNOT_PRICE]
    if cannot:
        work.texts[Field.PRICE_CURRENCY] = cannot[0]
    else:
        del work.texts[Field.PRICE_CURRENCY]


def _time(work: _Row) -> OccurredTime | None:
    text = work.texts.get(Field.TIME)
    if text is None:
        return None
    reading = read_time(text, work.around.now, work.around.zone)
    if isinstance(reading, TimeRecognised):
        for caution in reading.cautions:
            work.note(IssueKind.TIME_CAUTION, Field.TIME, phrase=text, cause=caution)
        return reading.time
    if isinstance(reading, TwoCandidates):
        candidates = (reading.earlier, reading.later)
        work.note(IssueKind.TWO_TIMES, Field.TIME, phrase=text, candidates=candidates)
        for caution in reading.cautions:
            work.note(IssueKind.TIME_CAUTION, Field.TIME, phrase=text, cause=caution)
        return None
    work.note(IssueKind.TIME_REFUSED, Field.TIME, phrase=text, cause=reading.reason)
    return None
