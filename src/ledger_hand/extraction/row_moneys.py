"""这个文件管一件事：一行说了含糊的钱的词（「美金」「刀」「$」）时，它指哪种钱。

含糊的词可能指 USDT，也可能指美元，资产表自己从不替它选。
规矩是 2026-11-25 产品负责人定的，它为一行定下计价货币和手续费货币两格里放什么。
第一种：这一行自己点名了一种钱。只有它的成交价、成交金额、手续费后面写的单位算，
比如「2400 USDT」「手续费1美元」。两个货币格不算，因为模型可能从原话任何地方抄。
只点名了 USDT 和美元中的一个，行里每个含糊的词都指它，不提醒。
第二种：一个都没点名，含糊的词留在格里，记账时按这个资产上一笔买卖猜，或者问。
第三种：两个都点了，或还点了别的钱。含糊的词留着并标 MONEY_NOT_CLEAR，问用户。
账本没有、或不用来计价的钱，写在成交价或成交金额上，就放进格里。
这样这笔会被告知记不了。
举例：「花了30美金买ETH，成交均价2400 USDT」
→ 成交价单位是 USDT，计价货币就是 USDT，30 就是 30 USDT。
只有按账本清单建的表才有含糊的词，别的表这里一律答否，这一行照原样读。
"""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass

from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.ledger_table import VAGUE_MONEY_CODES
from ledger_hand.extraction.issues import IssueKind
from ledger_hand.extraction.reply_table import Field
from ledger_hand.extraction.unit_currency import CurrencyWord, currencies_in_unit, word_identity

_PRICED = (Field.PRICE, Field.TOTAL)

type Note = tuple[IssueKind, Field, str]


@dataclass(frozen=True)
class _Said:
    """这个类是一个单位里的货币词，分成三堆：含糊的、直接点名的钱、币。"""

    vague: tuple[CurrencyWord, ...]
    money: tuple[CurrencyWord, ...]
    other: tuple[CurrencyWord, ...]


def says_vague_money(
    units: Mapping[Field, str],
    texts: Mapping[Field, str],
    assets: AssetTable,
    allowed: tuple[str, ...],
) -> bool:
    """这个函数查这一行的单位，或者两个货币格里，有没有含糊的钱的词。"""
    if not assets.from_ledger:
        return False
    cells = (texts.get(Field.PRICE_CURRENCY), texts.get(Field.FEE_CURRENCY))
    if any(text is not None and _is_vague(text, assets) for text in cells):
        return True
    return any(
        _sorted(unit, assets, allowed).vague
        for name, unit in units.items()
        if name is not Field.QUANTITY
    )


def settle_moneys(
    units: Mapping[Field, str],
    texts: MutableMapping[Field, str],
    assets: AssetTable,
    allowed: tuple[str, ...],
) -> tuple[Note, ...]:
    """这个函数按上面的规矩，填好 texts 里这一行的两个货币格，交回由此引出的提醒。"""
    said = {
        name: _sorted(unit, assets, allowed)
        for name, unit in units.items()
        if name is not Field.QUANTITY
    }
    outright = _outright(said)
    notes: list[Note] = []
    notes.extend(_settle_quote(said, outright, texts, assets))
    notes.extend(_settle_fee(said, outright, texts, assets))
    return tuple(notes)


def _outright(said: Mapping[Field, _Said]) -> dict[str, CurrencyWord]:
    """这个函数找出这一行的成交价、成交金额、手续费直接点名的 USDT 或美元。"""
    found: dict[str, CurrencyWord] = {}
    for name in (*_PRICED, Field.FEE):
        for word in said[name].money if name in said else ():
            if word.identity in VAGUE_MONEY_CODES and word.identity not in found:
                found[word.identity] = word
    return found


def _settle_quote(
    said: Mapping[Field, _Said],
    outright: Mapping[str, CurrencyWord],
    texts: MutableMapping[Field, str],
    assets: AssetTable,
) -> list[Note]:
    vague = [word for name in _PRICED if name in said for word in said[name].vague]
    named = [
        word for name in _PRICED if name in said for word in (*said[name].money, *said[name].other)
    ]
    codes = {word.identity for word in named}
    if not vague and not named:
        current = texts.get(Field.PRICE_CURRENCY)
        if current is None or not _is_vague(current, assets):
            return []
        if len(outright) == 1:
            texts[Field.PRICE_CURRENCY] = next(iter(outright.values())).text
        elif outright:
            return [(IssueKind.MONEY_NOT_CLEAR, Field.PRICE_CURRENCY, current)]
        return []
    if not vague:
        return _named_only(named, texts, assets)
    if len(outright) == 1 and codes <= set(outright):
        texts[Field.PRICE_CURRENCY] = next(iter(outright.values())).text
        return []
    if not outright and not named:
        texts[Field.PRICE_CURRENCY] = vague[0].text
        return []
    blocked = [word for word in named if _cannot_be_used(word.text, assets)]
    if blocked:
        texts[Field.PRICE_CURRENCY] = blocked[0].text
        return []
    texts[Field.PRICE_CURRENCY] = vague[0].text
    return [(IssueKind.MONEY_NOT_CLEAR, Field.PRICE_CURRENCY, vague[0].text)]


def _named_only(
    named: list[CurrencyWord], texts: MutableMapping[Field, str], assets: AssetTable
) -> list[Note]:
    """这个函数处理成交价和成交金额都点名了钱、又没有含糊词的情况：照这一行说的办。

    只有一种钱，就填进格里。有两种就都记提醒。
    其中有账本没有或不用来计价的钱，就放进格里，让这笔被告知记不了。
    否则把格清空，让用户来回答。
    """
    first = named[0]
    if all(word.identity == first.identity for word in named):
        texts[Field.PRICE_CURRENCY] = first.text
        return []
    notes = [
        (IssueKind.UNIT_NOT_THE_PRICE_CURRENCY, Field.PRICE_CURRENCY, word.text)
        for word in named[1:]
    ]
    blocked = [word for word in named if _cannot_be_used(word.text, assets)]
    if blocked:
        texts[Field.PRICE_CURRENCY] = blocked[0].text
    else:
        texts.pop(Field.PRICE_CURRENCY, None)
    return notes


def _settle_fee(
    said: Mapping[Field, _Said],
    outright: Mapping[str, CurrencyWord],
    texts: MutableMapping[Field, str],
    assets: AssetTable,
) -> list[Note]:
    fee = said.get(Field.FEE)
    current = texts.get(Field.FEE_CURRENCY)
    if fee is not None and (fee.money or fee.other):
        word = (*fee.money, *fee.other)[0]
        if current is None or _is_vague(current, assets):
            texts[Field.FEE_CURRENCY] = word.text
            return []
        if word_identity(current, assets) != word.identity:
            return [(IssueKind.UNIT_NOT_THE_FEE_CURRENCY, Field.FEE, word.text)]
        return []
    vague = fee.vague[0].text if fee is not None and fee.vague else None
    if vague is None and current is not None and _is_vague(current, assets):
        vague = current
    if vague is None:
        return []
    if len(outright) == 1:
        texts[Field.FEE_CURRENCY] = next(iter(outright.values())).text
        return []
    texts[Field.FEE_CURRENCY] = vague
    if outright:
        return [(IssueKind.MONEY_NOT_CLEAR, Field.FEE_CURRENCY, vague)]
    return []


def _sorted(unit: str, assets: AssetTable, allowed: tuple[str, ...]) -> _Said:
    vague: list[CurrencyWord] = []
    money: list[CurrencyWord] = []
    other: list[CurrencyWord] = []
    for word in currencies_in_unit(unit, assets, allowed):
        reading = assets.money(word.text).reading
        if reading is MoneyReading.VAGUE:
            vague.append(word)
        elif reading is not MoneyReading.NOT_MONEY or assets.missing_money(word.text):
            money.append(word)
        else:
            other.append(word)
    return _Said(tuple(vague), tuple(money), tuple(other))


def _is_vague(text: str, assets: AssetTable) -> bool:
    return assets.money(text).reading is MoneyReading.VAGUE


def _cannot_be_used(text: str, assets: AssetTable) -> bool:
    """这个函数查 text 说的钱，是不是账本没有，或者账本不用来给买卖计价。"""
    reading = assets.money(text).reading
    return reading is MoneyReading.CANNOT_PRICE or assets.missing_money(text) is not None
