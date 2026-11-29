"""这个文件管一件事：买卖用一种钱付，账本给资产用另一种钱标价，什么时候这样送。

例子：「今天15:30花了128欧元买了2股KO，一股69.5美元，换汇费0.19欧元」。
KO 用美元标价，这笔买卖用欧元付。账本收这种买卖时，价和成交金额用付的钱。
再加两种钱之间的汇率（costRate），汇率由程序用资产自己的钱说的一股价算（core/cost_rate.py）。
这个文件在检查之前，替一笔买卖决定要不要这样送（2026-11-25 合同第 4 部分第 2 到 4 条）。

下面三条同时成立才这样送。否则什么都不改，买卖照老办法走：
1. 账本说了这个资产自己用哪种钱标价，叫 A（KO 是 USD）。
2. 成交金额自己的单位点明一种账本能计价的钱 P，而且 P 不是 A（「128欧元」）。
3. P 和 A 不是 USDT 和美元这一对，两个方向都不行（81A 第 2 部分第 2 条）。

这个文件不管汇率怎么算，也不拿两种钱互相换算数额。
账本只通过传进来的查询函数问，同一段话里每个资产最多问一次。
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.followup import AskSaidPrice
from ledger_hand.core.ledger_table import VAGUE_MONEY_CODES
from ledger_hand.core.trade import InferredFrom, MoneysSaid, SaidPrice, TradeDraft
from ledger_hand.extraction.issues import IssueKind
from ledger_hand.extraction.reply_table import Field as ReplyField
from ledger_hand.flows.guessing import last_money_of, own_money_to_guess
from ledger_hand.flows.last_money import LastMoneyLookup
from ledger_hand.flows.progress import Progress


@dataclass(frozen=True)
class Taken:
    """这笔买卖要这样送：现在的草稿，加上单独存着的、用 A 说的价。"""

    draft: TradeDraft
    said: SaidPrice


@dataclass(frozen=True)
class AskPrice:
    """这笔买卖该这样送，但人没说一个单位用资产自己的钱值多少。"""

    asked: AskSaidPrice


def said_price_of(progress: Progress, position: int) -> SaidPrice | None:
    """这个函数返回 position 位置那笔买卖单独存着的价，没有就返回 None。"""
    return dict(progress.said_prices).get(position)


def paid_apart(
    progress: Progress, position: int, draft: TradeDraft, lookup: LastMoneyLookup | None
) -> tuple[Taken | AskPrice | None, Progress]:
    """这个函数判断 position 位置的买卖要不要这样送，并返回新的进度。

    再看价的单位：
    - 点明 A（69.5美元）：这就是用 A 说的价。
    - 含糊词（美金、刀、$）：手续费点明了 USDT 或美元，而且正是 A，就是 A。
      手续费没点明，就看资产最后一笔买卖用的钱是不是 A，标成猜的。
      最后一笔用的不是 USDT 也不是美元，而 A 是两者之一，就取 A，标成猜自 A（2026-11-27 定）。
    - 点明 P（一股64欧元）或没说价：追问一个单位用 A 值多少（AskSaidPrice）。
    - 点明别的钱（KO 的 69.5 USDT）或只有数字：什么都不改。

    举例：128 欧元买 2 股 KO，一股 69.5 美元 → 答 Taken，买卖的钱是 EUR，说的价是 69.5 美元。
    返回 None 就是买卖不动。取了的话，进度里存下这个价，并去掉关于价的钱的提醒。
    """
    assets = progress.setting.assets
    if not assets.from_ledger or draft.coin is None:
        return None, progress
    coin = assets.find(draft.coin)
    if coin is None:
        return None, progress
    own = assets.price_money_of(coin.symbol)
    if own is None:
        return None, progress
    said = said_price_of(progress, position)
    if said is None:
        moneys = _moneys(progress, position)
        if moneys is None:
            return None, progress
        found, progress = _said(progress, draft, moneys, own, coin.symbol, lookup)
        if found is None:
            return None, progress
        if isinstance(found, str):
            unit = "share" if assets.kind_of(coin.symbol) == "stock" else coin.symbol
            asked = AskSaidPrice(money=own, paid=found, asset=coin.symbol, unit=unit)
            return AskPrice(asked), _looked_up(progress, coin.symbol, lookup)
        said = found
    elif said.money != own:
        return None, progress
    elif draft.price is not None and said.dropped is None:
        # 追问的价已经答了，用付款的钱说的价就不再用。
        said = dataclasses.replace(said, dropped=draft.price)
    taken = dataclasses.replace(draft, quote=said.paid, price=None, derived=frozenset())
    progress = _looked_up(progress, coin.symbol, lookup)
    return Taken(taken, said), _kept(progress, position, said)


def _looked_up(progress: Progress, code: str, lookup: LastMoneyLookup | None) -> Progress:
    """这个函数返回带上账本列出的这个资产的买卖的进度，一段话里只问一次。

    要这样送、或要被追问的买卖，即使价自己点明了钱也照样去问。
    这样它的汇率以后能和这个资产自己的买卖对比，猜含糊词用的是同一份回答。
    """
    if lookup is None:
        return progress
    return last_money_of(progress, code, lookup)[1]


def _moneys(progress: Progress, position: int) -> MoneysSaid | None:
    said = progress.moneys_said
    return said[position] if position < len(said) else None


def _said(
    progress: Progress,
    draft: TradeDraft,
    moneys: MoneysSaid,
    own: str,
    code: str,
    lookup: LastMoneyLookup | None,
) -> tuple[SaidPrice | str | None, Progress]:
    """这个函数返回用 own 说的价，或者要追问时返回付款的钱，或者返回 None 表示不取。"""
    assets = progress.setting.assets
    paid = _priced_money(moneys.total, assets)
    if paid is None or paid == own or {paid, own} == VAGUE_MONEY_CODES:
        return None, progress
    if draft.price is None:
        return paid, progress
    word = moneys.price
    if word is None:
        return None, progress
    found = assets.money(word)
    if found.reading is MoneyReading.ONE:
        if found.code == own:
            return SaidPrice(amount=draft.price, money=own, paid=paid), progress
        if found.code == paid:
            return paid, progress
        return None, progress
    if found.reading is not MoneyReading.VAGUE:
        return None, progress
    meant, source, progress = _vague_meant(progress, moneys, code, own, lookup)
    if meant != own:
        return None, progress
    return SaidPrice(amount=draft.price, money=own, paid=paid, guessed_from=source), progress


def _priced_money(word: str | None, assets: AssetTable) -> str | None:
    """这个函数返回 word 点明的那一种、账本能计价的钱的代码，没有就返回 None。"""
    if word is None:
        return None
    found = assets.money(word)
    return found.code if found.reading is MoneyReading.ONE else None


def _vague_meant(
    progress: Progress,
    moneys: MoneysSaid,
    code: str,
    own: str,
    lookup: LastMoneyLookup | None,
) -> tuple[str | None, InferredFrom | None, Progress]:
    """这个函数按 2026-11-25 的规矩，判断价上的含糊词指哪种钱，付款的钱不算在内。

    先看手续费有没有点明 USDT 或美元。没有，就取账本里这个资产最后一笔买卖的钱。
    条件是它是这两种之一，而且账本用它计价，标成猜的。
    最后一笔用的钱都不是，就取资产自己的货币 own，条件相同，标成猜自它。
    这是 2026-11-27 产品负责人的决定。以上都不行就什么也不取。
    """
    assets = progress.setting.assets
    named = _priced_money(moneys.fee, assets)
    if named in VAGUE_MONEY_CODES:
        return named, None, progress
    if lookup is None:
        return None, None, progress
    last, progress = last_money_of(progress, code, lookup)
    found = last.found
    if found is None:
        return None, None, progress
    if found.money not in VAGUE_MONEY_CODES:
        if own_money_to_guess(assets, code) != own:
            return None, None, progress
        found = dataclasses.replace(found, own_money=own)
    if found.guessed not in assets.pricing_codes:
        return None, None, progress
    return found.guessed, found, progress


# 这样送的买卖不再需要的、关于价的钱的提醒。
_MONEY_REMINDERS = frozenset({IssueKind.UNIT_NOT_THE_PRICE_CURRENCY, IssueKind.MONEY_NOT_CLEAR})


def _kept(progress: Progress, position: int, said: SaidPrice) -> Progress:
    """这个函数返回存下单独的价、并去掉这笔买卖关于价的钱的提醒之后的进度。"""
    prices = tuple(pair for pair in progress.said_prices if pair[0] != position)
    issues = tuple(
        issue
        for issue in progress.issues
        if not (
            issue.draft == position
            and issue.kind in _MONEY_REMINDERS
            and (
                issue.kind is IssueKind.UNIT_NOT_THE_PRICE_CURRENCY
                or issue.field is ReplyField.PRICE_CURRENCY
            )
        )
    )
    return dataclasses.replace(progress, said_prices=(*prices, (position, said)), issues=issues)
