"""这个文件管一件事：含糊的钱词（美金、刀、$）按资产在账本里最后一笔买卖的钱去猜。

抽取之后，计价货币或手续费的币还是含糊词。这说明价、成交金额、手续费都没点明是 USDT 还是美元。
这时 guessed 取最后一笔买卖的钱（last_money），把那一格标成「猜的」（Inferred）。
它还记下猜自哪一笔（InferredFrom），送出时告诉人。（2026-11-25 产品负责人定。）

下面这些情况不猜，那一格仍然含糊，由程序问人：
- 没传查询的函数进来（Record 页就是这样），或资产表不是从账本列表做的。
- 资产还不认识，或不是账本里的资产。
- 抽取标了「钱不清楚」（MONEY_NOT_CLEAR）：这笔买卖自己点了两种钱。
- 账本里没有这个资产的买卖，或问不成，或最后一天用了两种钱。
- 那种钱既不是 USDT 也不是美元，资产自己的货币也不是或没写明。
- 取到的钱，账本现在不拿它计价。
- 那一格是手续费，取到的钱又不会是买卖自己的钱。
"""

from __future__ import annotations

import dataclasses

from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.ledger_table import VAGUE_MONEY_CODES
from ledger_hand.core.trade import Inferred, TradeDraft
from ledger_hand.core.validation import quote_of
from ledger_hand.extraction.issues import IssueKind
from ledger_hand.extraction.reply_table import Field
from ledger_hand.flows.last_money import LastMoney, LastMoneyLookup
from ledger_hand.flows.progress import Progress


def guessed(
    progress: Progress, position: int, draft: TradeDraft, lookup: LastMoneyLookup | None
) -> tuple[TradeDraft, Progress]:
    """这个函数在能猜的地方，替 position 位置的草稿把含糊的钱猜出来，并返回新的进度。

    最后一笔买卖用的钱不是 USDT 或美元时（KO 上次用欧元买），改用资产自己的货币。
    条件是账本写明了它，而且它是 USDT 或美元（KO 用美元标价）。
    仍标成猜的，并记下最后一笔（InferredFrom.own_money）。
    这是 2026-11-27 产品负责人对「美金」的决定。
    手续费的币只在手续费大于 0 时才猜，手续费为 0 就按买卖自己的钱记。
    举例：「花了30美金买了ETH，均价2400」，ETH 上次用 USDT 买，答：用 USDT 计价、标成猜的。
    同一段话里每个资产最多问一次账本，答案存在 Progress.last_moneys。

    进度里带着账本这次说的话，但这里不把草稿放回进度。
    """
    assets = progress.setting.assets
    if lookup is None or not assets.from_ledger:
        return draft, progress
    cells = _vague_cells(progress, position, draft, assets)
    coin = assets.find(draft.coin) if draft.coin is not None else None
    if not cells or coin is None:
        return draft, progress
    last, progress = last_money_of(progress, coin.symbol, lookup)
    found = last.found
    if found is None:
        return draft, progress
    if found.money not in VAGUE_MONEY_CODES:
        own = own_money_to_guess(assets, coin.symbol)
        if own is None:
            return draft, progress
        found = dataclasses.replace(found, own_money=own)
    money = found.guessed
    if money not in assets.pricing_codes:
        return draft, progress
    quote = money if Inferred.QUOTE in cells else draft.quote
    if fee_money_to_follow(quote, assets) != money:
        cells -= {Inferred.FEE_COIN}
    if not cells:
        return draft, progress
    draft = dataclasses.replace(
        draft,
        quote=quote,
        fee_coin=money if Inferred.FEE_COIN in cells else draft.fee_coin,
        inferred=draft.inferred | cells,
        inferred_from=found,
    )
    return draft, progress


def own_money_to_guess(assets: AssetTable, code: str) -> str | None:
    """这个函数返回资产自己的货币，含糊的词可以当它用，不行就返回 None。

    条件：账本写明了它，它是 USDT 或美元，账本现在也用它计价。
    举例：KO 用美元标价 → 答 "USD"。
    举例：DOT 用 EUR 标价，或 ADA 没写货币 → 答 None。
    """
    own = assets.price_money_of(code)
    if own is None or own not in VAGUE_MONEY_CODES or own not in assets.pricing_codes:
        return None
    return own


def fee_money_to_follow(quote: str | None, assets: AssetTable) -> str | None:
    """这个函数返回手续费里的含糊词可以当成哪种钱，不能当就返回 None。

    它看买卖那一格的钱（quote）现在是什么：说过的、答过的、或这一轮猜的。
    只有它已经定成 USDT 或美元，手续费的「美金」才能跟着用。
    举例：quote 是 "USD" 或 "美元" → 答 "USD"。
    举例：quote 为空、是还没猜的「美金」或 "EUR" → 答 None。

    为什么：程序算出的手续费的钱不写在牌上，账本才会让它和所用的钱保持一致。
    2026-11-29 产品负责人定（20A 第 5 部分第 1 条）。
    """
    money = quote_of(quote, assets)
    return money if money in VAGUE_MONEY_CODES else None


def _vague_cells(
    progress: Progress, position: int, draft: TradeDraft, assets: AssetTable
) -> frozenset[Inferred]:
    """这个函数返回草稿里装着含糊词、而且可以猜的那几格。"""
    cells: set[Inferred] = set()
    if _is_vague(draft.quote, assets) and not money_not_clear(
        progress, position, Field.PRICE_CURRENCY
    ):
        cells.add(Inferred.QUOTE)
    fee_above_zero = draft.fee is not None and not draft.fee.is_zero()
    follows = Inferred.QUOTE in cells or fee_money_to_follow(draft.quote, assets) is not None
    if (
        fee_above_zero
        and follows
        and _is_vague(draft.fee_coin, assets)
        and not money_not_clear(progress, position, Field.FEE_CURRENCY)
    ):
        cells.add(Inferred.FEE_COIN)
    return frozenset(cells)


def _is_vague(word: str | None, assets: AssetTable) -> bool:
    return word is not None and assets.money(word).reading is MoneyReading.VAGUE


def money_not_clear(progress: Progress, position: int, field: Field) -> bool:
    """这个函数判断抽取有没有把 position 位置草稿的这个钱格标成点了两种钱。

    例如「美元还是USDT」。这种词要问人，不猜。
    """
    return any(
        issue.kind is IssueKind.MONEY_NOT_CLEAR and issue.draft == position and issue.field is field
        for issue in progress.issues
    )


def last_money_of(
    progress: Progress, code: str, lookup: LastMoneyLookup
) -> tuple[LastMoney, Progress]:
    """这个函数返回账本说的 code 最后一笔买卖用的钱。

    以前问过就用存着的，没问过就现在问并存下。
    """
    for known, last in progress.last_moneys:
        if known == code:
            return last, progress
    last = lookup(code)
    kept = (*progress.last_moneys, (code, last))
    return last, dataclasses.replace(progress, last_moneys=kept)
