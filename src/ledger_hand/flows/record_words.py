"""这个文件管一件事：助手记完账之后，程序自己对人说的话，不由模型说。

每种结局（RecordEnding）有一句（ENDING_WORDS）。
每种买卖没送出的原因（LeftOut）也有一句（LEFT_OUT_WORDS）。
有一个测试把这两个枚举都过一遍，所以新增了结局或原因却没写句子，测试就会红。
reply_for 把这些话拼成整个回复。里面有追问、结局那句、没送出的买卖。
还有待账本确认的买卖、被账本拒绝的买卖，和抽取留下的提醒。
送出的买卖还会带上几类说明。有：钱是猜的、用另一种钱付的汇率、价和市场价差得远、牌上空着的格。

这个文件不写买卖的数字，数字在调用方照提议排出的表里。
只有一个例外：数量用了别的单位时，原样说出读到的数和单位。
这些话放在这里，不放在界面里，因为试跑脚本也要说同样的话。
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from ledger_hand.core.arithmetic import written
from ledger_hand.core.card_record import Doubt, disagree_figures
from ledger_hand.core.cost_rate import RateNote
from ledger_hand.core.ledger_rate import LedgerRateNote, LedgerRateOutcome, gap_in_a_hundred
from ledger_hand.core.marks import (
    FAR_REASON_START,
    FEE_MONEY_REASON_START,
    OTHER_ZONE_REASON_START,
    Field,
    MarkKind,
    named_asset,
)
from ledger_hand.core.price_check import PriceCheck, PriceVerdict
from ledger_hand.core.proposals import CheckOutcome, LedgerProblem, TradeCheck
from ledger_hand.core.stock_names import NameMatched
from ledger_hand.core.trade import Inferred, PickedBy, Side, TradeDraft
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.flows.cell_words import cell_names
from ledger_hand.flows.progress import REMINDER_KINDS, Progress
from ledger_hand.flows.recorded import LeftOut, LeftOutTrade, Recorded, RecordEnding
from ledger_hand.flows.reminder_words import reminder_text

ENDING_WORDS: Mapping[RecordEnding, str] = MappingProxyType(
    {
        RecordEnding.ASKING: "{question}",
        RecordEnding.SENT: (
            "Sent to the ledger. It waits there for you to confirm it on the ledger's own page."
        ),
        RecordEnding.PARTLY_SENT: (
            "Only part of this was sent: the ledger took some trades and turned the others "
            "down. Those it took wait there for you to confirm on the ledger's own page."
        ),
        RecordEnding.LEDGER_REFUSED: (
            "The ledger turned this down, so nothing waits there for you to confirm."
        ),
        RecordEnding.MAYBE_SENT: (
            "The ledger did not answer in time, so this may already be waiting there. "
            "Nothing was sent again. Please look at the ledger's pending list first."
        ),
        RecordEnding.NOTHING_TO_SEND: "Nothing was sent to the ledger.",
        RecordEnding.NO_PRICING_MONEY: (
            "Nothing was sent to the ledger: it has no currency that trades can be priced in. "
            "Please add one in the ledger first."
        ),
        RecordEnding.CANCELLED: "Dropped, as you said: nothing was sent to the ledger.",
        RecordEnding.STOPPED: (
            "Nothing was sent to the ledger: what you said reports only things the ledger "
            "does not record ({reason})."
        ),
        RecordEnding.NO_TRADE: (
            "Nothing was sent to the ledger: no trade was found in what you said."
        ),
        RecordEnding.REFUSED: (
            "Nothing was sent to the ledger: what you said was not read, because {reason}."
        ),
        RecordEnding.MODEL_FAILED: (
            "Nothing was sent to the ledger: the model failed while reading what you said "
            "({reason}). Please try again."
        ),
        RecordEnding.LEDGER_FAILED: (
            "Nothing was sent to the ledger: it could not be asked ({reason}). Please try again."
        ),
    }
)

LEFT_OUT_WORDS: Mapping[LeftOut, str] = MappingProxyType(
    {
        LeftOut.SKIPPED: "Trade {number} was left out, as you said.",
        LeftOut.CANNOT_RECORD: "Trade {number} was not sent: it cannot be recorded ({reason}).",
        LeftOut.DAY_ONLY: (
            "Trade {number} ({code}) was not sent: it has no time of day. Please say this "
            "trade again, with the time it was made."
        ),
        LeftOut.NOT_IN_LEDGER: (
            "Trade {number} was not sent: the ledger has no asset {code} yet. "
            "Please add it in the ledger first."
        ),
        LeftOut.MONEY_TRADED: (
            "Trade {number} was not sent: {code} is a currency in the ledger, and the "
            "assistant does not record an exchange of currencies. Please record it in the "
            "ledger itself."
        ),
        LeftOut.QUOTE_CANNOT_PRICE: (
            "Trade {number} was not sent: the ledger does not price trades in {code}."
        ),
        LeftOut.MONEY_NOT_IN_LEDGER: (
            "Trade {number} was not sent: the ledger has no currency {code} yet, so this "
            "trade cannot be recorded. Please add it in the ledger first."
        ),
        LeftOut.FEE_MONEY_NOT_IN_LEDGER: (
            "Trade {number} was not sent: its fee was taken in {code}, and the ledger has no "
            "currency {code} yet, so this trade cannot be recorded. Please add it in the "
            "ledger first."
        ),
        LeftOut.SAME_CODE: "Trade {number} was not sent: {reason}",
        LeftOut.NAME_NOT_IN_LEDGER: (
            "Trade {number} was not sent: the ledger has no asset {code} yet (you said "
            '"{reason}"). Please add it in the ledger first, then say it again.'
        ),
        LeftOut.QUANTITY_IN_OTHER_UNIT: (
            "Trade {number} was not sent: its quantity was said as {quantity} {unit}, and "
            "{unit} is not {asset}. If {quantity} {unit} is what you paid or got in all, "
            "please say the trade again with it as the total, for example "
            "'... for {quantity} {unit} in total'."
        ),
    }
)

# 模型从账本列表里选出资产时说的话：人的原话和资产（named_asset）。
# 这是模型配的，不是程序配的，所以要说明。
PICKED_WORDS = (
    'Took "{said}" as {named} from the ledger\'s list of assets. '
    "The model matched it, not the program, so please check it before you confirm."
)

# 程序自己把人说的名字配上资产时说的话。按来源分：公司名表，或人以前某一天的回答。
NAMED_WORDS: Mapping[PickedBy, str] = MappingProxyType(
    {
        PickedBy.TABLE: (
            'Took "{said}" as {named} from the program\'s table of common company '
            "names. Please check it before you confirm."
        ),
        PickedBy.ANSWER: (
            'Took "{said}" as {named} from your answer on {day}. Please check it '
            "before you confirm."
        ),
    }
)

# 送出的买卖里，钱是按账本里这个资产最后一笔买卖猜的。说的话有三种：
# 只猜计价的钱、计价和手续费的钱都猜、只猜手续费的钱。
# 只有装着含糊词（美金、刀）的格才会猜，所以每句都说「说的钱可能是 USDT 或美元」。
# 每句都带「This is a guess」（2026-11-28 定）。猜出钱之后原来的词不再留着，所以不引用它。
GUESSED_WORDS: Mapping[frozenset[Inferred], str] = MappingProxyType(
    {
        frozenset({Inferred.QUOTE}): (
            "Trade {number}: the money you said may mean USDT or the US dollar, so it is "
            "priced in {money}, the currency of the last {asset} trade in the ledger. This is "
            "a guess; check it before you confirm."
        ),
        frozenset({Inferred.QUOTE, Inferred.FEE_COIN}): (
            "Trade {number}: the money you said may mean USDT or the US dollar, so it is "
            "priced in {money} and its fee is taken in {money}, the currency of the last "
            "{asset} trade in the ledger. This is a guess; check it before you confirm."
        ),
        frozenset({Inferred.FEE_COIN}): (
            "Trade {number}: the money you said for the fee may mean USDT or the US dollar, "
            "so it is taken in {money}, the currency of the last {asset} trade in the ledger. "
            "This is a guess; check it before you confirm."
        ),
    }
)

# 同样三种话，用在钱是按账本里资产自己的货币猜的时候。
# 这时它最后一笔买卖用的既不是 USDT 也不是美元（2026-11-27 定）。
# 每句都带「own currency」和「This is a guess」。
OWN_MONEY_WORDS: Mapping[frozenset[Inferred], str] = MappingProxyType(
    {
        frozenset({Inferred.QUOTE}): (
            "Trade {number}: the money you said may mean USDT or the US dollar, so it is "
            "priced in {money}, {asset}'s own currency in the ledger (its last trade used "
            "{last_money}). This is a guess; check it before you confirm."
        ),
        frozenset({Inferred.QUOTE, Inferred.FEE_COIN}): (
            "Trade {number}: the money you said may mean USDT or the US dollar, so it is "
            "priced in {money} and its fee is taken in {money}, {asset}'s own currency in the "
            "ledger (its last trade used {last_money}). This is a guess; check it before you "
            "confirm."
        ),
        frozenset({Inferred.FEE_COIN}): (
            "Trade {number}: the money you said for the fee may mean USDT or the US dollar, "
            "so it is taken in {money}, {asset}'s own currency in the ledger (its last trade "
            "used {last_money}). This is a guess; check it before you confirm."
        ),
    }
)

# 买卖用的钱和资产自己的钱不同时说的话。
# 测试找的关键词是「without any FX fee」「This is a guess」。
# 还有「was not compared with one」和「is far from」。
RATE_WORDS = (
    "Trade {number}: paid in {paid}; {asset} is priced in {money}, so the rate {rate} "
    "({money} for 1 {paid}) was worked out from the {said} {money} {each} you said."
)
WITHOUT_FX_FEE = (
    "The {paid} amount is taken as the money for the {things} alone, without any FX fee; "
    "the FX fee is recorded as the fee."
)
RATE_GUESS_WORDS = (
    "Trade {number}: the price you said was taken as {money}, the currency of the last "
    "{asset} trade in the ledger. This is a guess; check it before you confirm."
)
OWN_RATE_GUESS_WORDS = (
    "Trade {number}: the price you said was taken as {money}, {asset}'s own currency in the "
    "ledger (its last trade used {last_money}). This is a guess; check it before you confirm."
)
NO_REFERENCE_WORDS = (
    "Trade {number}: the ledger has no earlier trade paid in {paid} for an asset priced in "
    "{money}, so the rate {rate} was not compared with one."
)
FAR_RATE_WORDS = (
    "Trade {number}: the rate {rate} is far from {reference}, the rate of the {paid} trade "
    "on {day}. It is marked suspicious; check the {paid} amount before you confirm."
)
SAID_FAR_WORDS = (
    "Trade {number}: the {said} {money} {each} you said is far from the market price of "
    "{asset} in the ledger, {market} {money}{day} (about {times} times {way}). The rate is "
    "marked suspicious; check it before you confirm."
)
# 账本有汇率工具时，说汇率是和什么对比的。
# 测试找的关键词有「compared with the ledger's exchange rate」「has no exchange rate between」。
# 还有「could not be read」和「is close to」。
LEDGER_RATE_WORDS = (
    "Trade {number}: the rate {rate} was compared with the ledger's exchange rate of {day} "
    "({source}): 1 {base} = {stored} {quote}, which is {converted} {money} for 1 {paid}. "
    "They are {percent}% apart{when}."
)
LEDGER_RATE_FAR_WORDS = (
    "Trade {number}: the rate {rate} was compared with the ledger's exchange rate of {day} "
    "({source}): 1 {base} = {stored} {quote}, which is {converted} {money} for 1 {paid}. "
    "They are {percent}% apart, more than {limit}%{when}. The rate is marked suspicious; "
    "check the {paid} amount before you confirm."
)
NO_LEDGER_RATE_WORDS = (
    "Trade {number}: the ledger has no exchange rate between {paid} and {money} up to "
    "{day}{when}, so the rate goes by the last trade paid in {paid}, when there is one."
)
OLDER_LEDGER_RATE_WORDS = (
    "Trade {number}: the ledger's latest exchange rate between {paid} and {money} is of "
    "{ledger_day}, older than the {paid} trade on {trade_day}, so it was not used: the rate "
    "goes by that trade."
)
LEDGER_RATE_NOT_READ_WORDS = (
    "Trade {number}: the ledger's exchange rates could not be read{why}, so this time the "
    "rate goes by the last trade paid in {paid}, when there is one."
)
LEDGER_RATE_REFUSED_WORDS = (
    "Trade {number}: the ledger did not hand back its exchange rates ({message}), so this "
    "time the rate goes by the last trade paid in {paid}, when there is one."
)
CLOSE_RATE_WORDS = (
    "Trade {number}: the rate {rate} is close to {reference}, the rate of the {paid} trade "
    "on {day}."
)
DROPPED_WORDS = (
    "Trade {number}: the {dropped} {paid} {each} you said was not used: the price is the "
    "total ÷ the quantity."
)

# 送出的买卖里，价和账本的市场价对比、或没能对比时说的话，不用说的写 None。
# 测试找的关键词是「far from the market price」和「not compared with the market price」。
PRICE_WORDS: Mapping[PriceVerdict, str | None] = MappingProxyType(
    {
        PriceVerdict.FAR: (
            "Trade {number}: the price {price} {money} is far from the market price of "
            "{asset} in the ledger, {market} {market_money}{day} (about {times} times "
            "{way}). It is marked suspicious; check it before you confirm."
        ),
        PriceVerdict.WITHIN: None,
        PriceVerdict.NO_MARKET_PRICE: None,
        PriceVerdict.OTHER_MONEY: (
            "Trade {number}: the price was not compared with the market price: the trade is "
            "in {money}, the ledger's market price of {asset} is in {market_money}, and the "
            "two are never taken as one money."
        ),
        PriceVerdict.NO_MONEY: (
            "Trade {number}: the price was not compared with the market price: the money "
            "it was paid in is not settled yet."
        ),
        PriceVerdict.NO_PRICE: None,
        PriceVerdict.NOT_ASKED: (
            "Trade {number}: the price was not compared with the market price: the ledger "
            "could not be asked for it ({failure})."
        ),
    }
)

# 价为什么没和市场价对比，用几个字说。已经对比过的两种结果写 None。
NOT_CHECKED_WORDS: Mapping[PriceVerdict, str | None] = MappingProxyType(
    {
        PriceVerdict.FAR: None,
        PriceVerdict.WITHIN: None,
        PriceVerdict.NO_MARKET_PRICE: "no market price in the ledger",
        PriceVerdict.OTHER_MONEY: (
            "the market price is in {market_money} and the trade in {money}, never taken as "
            "one money"
        ),
        PriceVerdict.NO_MONEY: "the money the trade used is not settled yet",
        PriceVerdict.NO_PRICE: "the price is left empty",
        PriceVerdict.NOT_ASKED: "the ledger could not be asked for its market prices ({failure})",
    }
)

# 牌送出时有空格要说的话，测试找的关键词是「with empty fields」。
# 空格用牌自己的说法来说，比如「the fee and the fee's money」（cell_words.cell_names）。
EMPTY_WORDS = (
    "Trade {number} was sent with empty fields: {fields}. It waits on the ledger's pending "
    "list; fill them in on the ledger's own page before you save it."
)

# 账本在牌上已填的格里找到问题时说的话，用账本自己的字。
LEDGER_PROBLEM_WORDS = "Trade {number}: the ledger says: {message}"

# 账本给「总金额不等于数量乘价」那种牌的代码。
MISMATCH_CODE = "TOTAL_VALUE_MISMATCH"

# 账本带着上面那个代码收下一张牌时，程序自己说的一句，排在账本自己的话前面。
# 测试找的关键词是「cannot be saved yet」。
FIX_FIGURES_WORDS = (
    "Trade {number}: quantity × price does not match the total. The ledger took it, but it "
    "cannot be saved yet: on the ledger's page, choose Edit, put the figures right, then save it."
)

# 账本没找到问题、但它要查的某个格是空的时说的话。
# 这时绝不说成「什么也没找到」（72C1，2026-11-25）。
NOT_CHECKED_YET_WORDS = (
    "Trade {number}: the ledger cannot check it in full while {fields} {verb} empty; it checks "
    "again when you save."
)

# 卖出时加上这一句：手里够不够卖，要等格填好才能查。
SELL_NOT_CHECKED_WORDS = (
    " Whether you held enough to sell can be checked only once they are filled in."
)

# 三个数额对不上时说的话：三个数、它们照人说的原样送出、程序不猜哪个错了。
DISAGREE_WORDS = (
    "Trade {number}: you said {quantity} at {price} for a total of {total}, but quantity × "
    "price is {product}. All three were sent as you said and all three are marked "
    "suspicious; the program does not guess which is wrong."
)

# 别的因为可能不对而标成可疑的格说的话，带原因。
DOUBT_WORDS = "Trade {number}: {field} is marked suspicious: {reason}."

# 人说时间时点了另一个时区，这笔买卖说的话。测试找的关键词是「was not converted」。
OTHER_ZONE_WORDS = (
    'Trade {number}: you said "{words}", another time zone. The time is written as said, '
    "in {zone}, the ledger's zone; it was not converted. Check it before you confirm."
)

# 这些格一空，账本就没法把牌查全：日子、各个数额、用的钱（72C1，手里的量查不了）。
_CHECKED_ONLY_WHEN_GIVEN = ("occurredDate", "quantity", "price", "totalValue", "quoteAssetId")

# 说「钱是猜的」的那几种结局：有买卖在等，或可能在等。
_SAYS_GUESSES = frozenset({RecordEnding.SENT, RecordEnding.PARTLY_SENT, RecordEnding.MAYBE_SENT})

# 记账结束后，助手要说的提醒种类：现在和 Record 页说的一样，全说。
# 想不再说某一种，就把它从这个清单里去掉。
# 比如「没有买卖用上的数」这一种，话里的「一」（「一股是69.75美金」「再买一个65000」）还会引出它。
SPOKEN_REMINDERS: frozenset[IssueKind] = REMINDER_KINDS

# 说提醒的那几种结局：提议送出了、被账本拒绝了，或什么也没送。
_SAYS_REMINDERS = frozenset(
    {
        RecordEnding.SENT,
        RecordEnding.PARTLY_SENT,
        RecordEnding.LEDGER_REFUSED,
        RecordEnding.MAYBE_SENT,
        RecordEnding.NOTHING_TO_SEND,
    }
)


def reply_for(recorded: Recorded, *, begun: bool = False) -> str:
    """这个函数返回程序对人说的整段话，内容是 recorded 记完账之后的情况。

    begun 为真，说明这是开始记账的那一条回复。
    从账本列表里选出的资产，在开始的回复里说，在结束的回复里再说，中间的回复不说。
    """
    first = ENDING_WORDS[recorded.ending].format(
        question=_question(recorded), code=recorded.missing_money or "", reason=_reason(recorded)
    )
    lines = [
        first,
        *_guessed(recorded),
        *_rated(recorded),
        *_fee_money(recorded),
        *_other_zone(recorded),
        *_priced(recorded),
        *_cards(recorded),
    ]
    if begun or recorded.ending is not RecordEnding.ASKING:
        lines.extend(_named(recorded))
        lines.extend(_picked(recorded))
    lines.extend(_left_out(trade) for trade in recorded.left_out)
    lines.extend(_waiting(recorded))
    lines.extend(_turned_down(recorded))
    lines.extend(_reminders(recorded))
    return "\n".join(lines)


def _guessed(recorded: Recorded) -> list[str]:
    """这个函数给每笔送出、而且钱是猜的买卖写一行，被拒绝的买卖不写。"""
    if recorded.ending not in _SAYS_GUESSES:
        return []
    passed = (
        [check.outcome is CheckOutcome.PASSED for check in recorded.checks]
        if recorded.checks
        else [True] * len(recorded.numbers)
    )
    trades = recorded.progress.trades
    lines: list[str] = []
    for number, waits in zip(recorded.numbers, passed, strict=True):
        state = trades[number - 1]
        record = state.record if state.record is not None else state.card
        if not waits or record is None or record.inferred_from is None:
            continue
        source = record.inferred_from
        inferred = record.inferred
        if state.card is not None:
            # 猜出的钱如果送出时是空的，就不能说成用了它。
            sent = recorded.trades[recorded.numbers.index(number)]
            inferred = frozenset(
                one
                for one in inferred
                if (sent.quote if one is Inferred.QUOTE else sent.fee_asset) is not None
            )
        if inferred not in GUESSED_WORDS:
            continue
        words = GUESSED_WORDS if source.own_money is None else OWN_MONEY_WORDS
        lines.append(
            words[inferred].format(
                number=number, money=source.guessed, asset=source.asset, last_money=source.money
            )
        )
    return lines


def _cards(recorded: Recorded) -> list[str]:
    """这个函数给每张在等的牌写几行：空着的格、账本找到的问题、怀疑的地方。"""
    lines: list[str] = []
    for place, number in _waiting_trades(recorded):
        card = recorded.trades[place]
        check = recorded.checks[place] if len(recorded.checks) == len(recorded.trades) else None
        lines.extend(_card_lines(recorded, number, card, check))
    return lines


def _card_lines(
    recorded: Recorded, number: int, card: TradeCard, check: TradeCheck | None
) -> list[str]:
    lines: list[str] = []
    state = recorded.progress.trades[number - 1]
    found = state.card
    if found is not None:
        doubts = [(mark, Doubt.of(mark.reason or "")) for mark in found.doubts]
        if any(doubt is Doubt.DISAGREE for _, doubt in doubts):
            lines.append(_disagree_line(number, state.draft, found.quote))
        for mark, doubt in doubts:
            reason = mark.reason or ""
            if doubt is Doubt.DISAGREE or reason.startswith(FAR_REASON_START):
                continue
            lines.append(
                DOUBT_WORDS.format(
                    number=number, field=cell_names((mark.field.value,)), reason=reason
                )
            )
    problem = check.problem if check is not None else None
    if card.complete:
        if problem is not None:
            lines.extend(_problem_lines(number, problem))
        return lines
    lines.append(EMPTY_WORDS.format(number=number, fields=cell_names(card.missing)))
    if problem is not None:
        lines.extend(_problem_lines(number, problem))
        return lines
    unchecked = [name for name in card.missing if name in _CHECKED_ONLY_WHEN_GIVEN]
    if unchecked:
        words = NOT_CHECKED_YET_WORDS.format(
            number=number, fields=cell_names(unchecked), verb="is" if len(unchecked) == 1 else "are"
        )
        if card.side is Side.SELL:
            words += SELL_NOT_CHECKED_WORDS
        lines.append(words)
    return lines


def _problem_lines(number: int, problem: LedgerProblem) -> list[str]:
    """这个函数写账本收下的牌里，账本找到的问题。

    总金额对不上时，先写程序自己的一句，只看账本给的代码，不看账本的字。
    然后原样写账本自己的话。
    """
    lines = []
    if problem.code == MISMATCH_CODE:
        lines.append(FIX_FIGURES_WORDS.format(number=number))
    lines.append(LEDGER_PROBLEM_WORDS.format(number=number, message=problem.message))
    return lines


def _disagree_line(number: int, draft: TradeDraft, quote: str | None) -> str:
    """这个函数写三个数对不上的那一行：说的三个数，和数量乘价算出的积。

    三个数取自牌上那条原因（card_record.disagree_figures），所以回复和牌说的积一样。
    什么时候出错：三个数没有全说过，抛 ValueError。
    """
    if draft.quantity is None or draft.price is None or draft.total is None:
        raise ValueError("three amounts disagree only when all three were said")
    figures = disagree_figures(draft.quantity, draft.price, draft.total, quote)
    return DISAGREE_WORDS.format(
        number=number,
        quantity=figures.quantity,
        price=figures.price,
        total=figures.total,
        product=figures.product,
    )


def _waiting_trades(recorded: Recorded) -> list[tuple[int, int]]:
    """这个函数返回每笔在等、或可能在等的买卖：在已送出的里排第几，和它的编号。"""
    if recorded.ending not in _SAYS_GUESSES:
        return []
    passed = (
        [check.outcome is CheckOutcome.PASSED for check in recorded.checks]
        if recorded.checks
        else [True] * len(recorded.numbers)
    )
    return [
        (place, number)
        for place, (number, waits) in enumerate(zip(recorded.numbers, passed, strict=True))
        if waits
    ]


def _rated(recorded: Recorded) -> list[str]:
    """这个函数给每笔在等、而且用了和资产自己不同的钱付的买卖写几行。"""
    if len(recorded.marked) != len(recorded.numbers):
        return []
    lines: list[str] = []
    for place, number in _waiting_trades(recorded):
        note = recorded.marked[place].rate
        if note is not None:
            lines.extend(rate_lines(number, recorded.trades[place].asset, note))
    return lines


def _fee_money(recorded: Recorded) -> list[str]:
    """这个函数给每笔在等、而且手续费的钱和付款的钱不一样的买卖写一行。"""
    if len(recorded.marked) != len(recorded.numbers):
        return []
    lines: list[str] = []
    for place, number in _waiting_trades(recorded):
        mark = recorded.marked[place].marks.on(Field.FEE_ASSET_ID)
        if mark is None or mark.kind is not MarkKind.SUSPICIOUS or mark.reason is None:
            continue
        if FEE_MONEY_REASON_START not in mark.reason:
            continue
        field = cell_names((mark.field.value,))
        lines.append(DOUBT_WORDS.format(number=number, field=field, reason=mark.reason))
    return lines


def _other_zone(recorded: Recorded) -> list[str]:
    """这个函数给每笔在等、而且时间因人说了另一个时区而被标记的买卖写一行。"""
    if len(recorded.marked) != len(recorded.numbers):
        return []
    words = recorded.progress.other_zone
    if words is None:
        return []
    lines: list[str] = []
    for place, number in _waiting_trades(recorded):
        marks = recorded.marked[place].marks
        mark = marks.on(Field.OCCURRED_TIME) or marks.on(Field.OCCURRED_DATE)
        if mark is None or mark.kind is not MarkKind.SUSPICIOUS or mark.reason is None:
            continue
        if f'{OTHER_ZONE_REASON_START} "{words}"' not in mark.reason:
            continue
        zone = recorded.progress.setting.zone
        lines.append(OTHER_ZONE_WORDS.format(number=number, words=words, zone=zone))
    return lines


def rate_lines(number: int, asset: str, note: RateNote) -> list[str]:
    """这个函数写第 number 笔买卖的几行，它用的钱和 asset 自己的钱不同。

    第一条说汇率是怎么算出来的，第二条说付的钱不含换汇费。
    举例：一股 69.5 美元、用欧元付的 KO。第一条是下面这句。
    Trade 1: paid in EUR; KO is priced in USD, so the rate … (USD for 1 EUR) was worked out ...
    后面按情况加：钱是猜的、和账本汇率或上一笔对比的结果、说的价离市场价太远。
    """
    said = note.said
    fields: dict[str, object] = {
        "number": number,
        "asset": asset,
        "paid": said.paid,
        "money": said.money,
        "rate": written(note.rate),
        "said": written(said.amount),
        "each": note.each,
        "things": "shares" if note.each == "a share" else asset,
    }
    lines = [RATE_WORDS.format(**fields), WITHOUT_FX_FEE.format(**fields)]
    source = said.guessed_from
    if source is not None and source.own_money is not None:
        lines.append(OWN_RATE_GUESS_WORDS.format(**fields, last_money=source.money))
    elif source is not None:
        lines.append(RATE_GUESS_WORDS.format(**fields))
    ledger = note.ledger
    if ledger is not None and ledger.outcome is LedgerRateOutcome.COMPARED:
        lines.append(_compared_line(fields, ledger))
    else:
        lines.extend(_reference_lines(fields, note))
    market = note.market
    if market is not None and market.verdict is PriceVerdict.FAR and market.market is not None:
        shown = market.market
        lines.append(
            SAID_FAR_WORDS.format(
                **fields,
                market=written(shown.price.amount),
                day=f" on {shown.day.isoformat()}" if shown.day else "",
                times=format(market.times, "f") if market.times is not None else "",
                way="higher" if market.higher else "lower",
            )
        )
    if note.dropped_disagrees and said.dropped is not None:
        lines.append(DROPPED_WORDS.format(**fields, dropped=written(said.dropped)))
    return lines


def _reference_lines(fields: Mapping[str, object], note: RateNote) -> list[str]:
    """这个函数写汇率和上一笔同样付法的买卖对比的结果，没有可比的就写没有。

    账本有汇率工具时，先写为什么没用账本自己的汇率对比。
    """
    lines: list[str] = []
    ledger = note.ledger
    asked = ledger is not None and ledger.outcome is not LedgerRateOutcome.NO_TOOL
    if ledger is not None and asked:
        lines.append(_not_the_ledgers_line(fields, ledger, note))
    reference = note.reference
    if reference is None:
        lines.append(NO_REFERENCE_WORDS.format(**fields))
    elif note.reference_far:
        day = reference.day.isoformat()
        lines.append(FAR_RATE_WORDS.format(**fields, reference=written(reference.rate), day=day))
    elif asked:
        day = reference.day.isoformat()
        lines.append(CLOSE_RATE_WORDS.format(**fields, reference=written(reference.rate), day=day))
    return lines


def _not_the_ledgers_line(
    fields: Mapping[str, object], ledger: LedgerRateNote, note: RateNote
) -> str:
    """这个函数写为什么汇率没有和账本自己的汇率对比。"""
    outcome = ledger.outcome
    if outcome is LedgerRateOutcome.OLDER_THAN_TRADE:
        assert ledger.picked is not None and note.reference is not None
        return OLDER_LEDGER_RATE_WORDS.format(
            **fields,
            ledger_day=ledger.picked.day.isoformat(),
            trade_day=note.reference.day.isoformat(),
        )
    if outcome is LedgerRateOutcome.NOT_READ:
        why = f" ({ledger.why})" if ledger.why else ""
        return LEDGER_RATE_NOT_READ_WORDS.format(**fields, why=why)
    if outcome is LedgerRateOutcome.REFUSED:
        message = (ledger.message or "").rstrip(".")
        return LEDGER_RATE_REFUSED_WORDS.format(**fields, message=message)
    return NO_LEDGER_RATE_WORDS.format(
        **fields, day=ledger.day.isoformat(), when=_no_day_words(ledger)
    )


def _compared_line(fields: Mapping[str, object], ledger: LedgerRateNote) -> str:
    """这个函数写汇率和账本自己的汇率对比的那一行。"""
    picked = ledger.picked
    assert picked is not None and ledger.gap is not None
    row = picked.row
    when = ""
    if ledger.long_ago:
        when += f"; the ledger's rate is {ledger.days_apart} days older than the trade"
    when += _no_day_words(ledger)
    shown = {
        **fields,
        "day": picked.day.isoformat(),
        "source": row.where_from,
        "base": row.base_code,
        "stored": row.rate,
        "quote": row.quote_code,
        "converted": written(picked.converted),
        "percent": format(gap_in_a_hundred(ledger.gap), "f"),
        "limit": written(ledger.limit) if ledger.limit is not None else "",
        "when": when,
    }
    words = LEDGER_RATE_FAR_WORDS if ledger.far else LEDGER_RATE_WORDS
    return words.format(**shown)


def _no_day_words(ledger: LedgerRateNote) -> str:
    """这个函数写人没说日子的买卖，是按今天对比的，说了日子就什么都不写。"""
    if ledger.day_said:
        return ""
    return f"; no day was said for this trade, so it was compared as of today, {ledger.day}"


def _priced(recorded: Recorded) -> list[str]:
    """这个函数给每笔在等、而且价离市场价太远或没能对比的买卖写一行。

    用另一种钱付的买卖，不拿付款的钱的价去和另一种钱的市场价比。
    它改比用资产自己的钱说的那个价，所以这里不写。
    """
    if len(recorded.marked) != len(recorded.numbers):
        return []
    lines: list[str] = []
    for place, number in _waiting_trades(recorded):
        trade = recorded.trades[place]
        marked = recorded.marked[place]
        if marked.rate is not None and marked.price.verdict is PriceVerdict.OTHER_MONEY:
            continue
        line = price_line(number, trade.asset, recorded.marked[place].price)
        if line is not None:
            lines.append(line)
    return lines


def price_line(number: int, asset: str, check: PriceCheck) -> str | None:
    """这个函数写第 number 笔买卖的价和市场价对比的那一行，没有要说的就返回 None。"""
    words = PRICE_WORDS[check.verdict]
    return None if words is None else words.format(**_price_fields(number, asset, check))


def _price_fields(number: int, asset: str, check: PriceCheck) -> dict[str, object]:
    """这个函数返回价对比那几句话要填进去的东西。"""
    market = check.market
    return {
        "number": number,
        "asset": asset,
        "price": format(check.price, "f") if check.price is not None else "",
        "money": check.money or "",
        "market": format(market.price.amount, "f") if market is not None else "",
        "market_money": market.price.currency if market is not None else "",
        "day": f" on {market.day.isoformat()}" if market is not None and market.day else "",
        "times": format(check.times, "f") if check.times is not None else "",
        "way": "higher" if check.higher else "lower",
        "failure": check.failure or "",
    }


def not_checked_words(check: PriceCheck) -> str | None:
    """这个函数用几个字说明价为什么没对比，已经对比过就返回 None。"""
    words = NOT_CHECKED_WORDS[check.verdict]
    return None if words is None else words.format(**_price_fields(0, "", check))


def price_check_words(check: PriceCheck) -> str:
    """这个函数用几个字说明价对比的结果。

    举例：far from the market price: 64880 USDT on 2026-11-24, about 68 times lower。
    举例：not compared: the ledger could not be asked ...
    """
    if check.verdict.compared:
        start = "far from" if check.verdict is PriceVerdict.FAR else "within reach of"
        fields = _price_fields(0, "", check)
        return (
            f"{start} the market price: {fields['market']} {fields['market_money']}"
            f"{fields['day']}, about {fields['times']} times {fields['way']}"
        )
    if check.verdict is PriceVerdict.NO_MARKET_PRICE:
        return NOT_CHECKED_WORDS[check.verdict] or ""
    return f"not compared: {not_checked_words(check)}"


def _named(recorded: Recorded) -> list[str]:
    """这个函数给程序自己配上的每个名字写一行，说明是从哪来的。"""
    progress = recorded.progress
    lines: list[str] = []
    for outcome in progress.names:
        found = outcome.found
        if not isinstance(found, NameMatched):
            continue
        named = named_asset(found.code, _name_of(progress, found.code))
        day = found.source.day.isoformat() if found.source.day is not None else ""
        words = NAMED_WORDS[found.source.by]
        lines.append(words.format(said=outcome.word, named=named, day=day))
    return lines


def _picked(recorded: Recorded) -> list[str]:
    """这个函数给模型从账本列表里选出的每个资产写一行。"""
    progress = recorded.progress
    lines: list[str] = []
    for found in progress.picks:
        if found.code is None:
            continue
        named = named_asset(found.code, _name_of(progress, found.code))
        said = (found.said or found.word).strip()
        lines.append(PICKED_WORDS.format(said=said, named=named))
    return lines


def _name_of(progress: Progress, code: str) -> str | None:
    """这个函数返回资产表给 code 起的名字，没有就返回 None。"""
    coin = progress.setting.assets.find(code)
    return coin.name if coin is not None else None


def _question(recorded: Recorded) -> str:
    question = recorded.question
    if question is None:
        return ""
    again = f"(Asked again: {question.again}) " if question.again is not None else ""
    return "\n".join((again + question.text, *question.choices, *question.notes))


def _reason(recorded: Recorded) -> str:
    progress = recorded.progress
    if recorded.failure is not None:
        return recorded.failure.message
    if recorded.ending is RecordEnding.STOPPED:
        return "; ".join(
            report.kind.value + (f": {report.evidence}" if report.evidence else "")
            for report in progress.stopped
        )
    if recorded.ending is RecordEnding.REFUSED and progress.refused is not None:
        return progress.refused.value
    failure = progress.failure
    if recorded.ending is RecordEnding.MODEL_FAILED and failure is not None:
        detail = str(failure.error) if failure.error is not None else ", ".join(failure.problems)
        return f"{failure.step.value}: {detail}"
    return ""


def _left_out(trade: LeftOutTrade) -> str:
    quantity = format(trade.quantity, "f") if trade.quantity is not None else ""
    return LEFT_OUT_WORDS[trade.why].format(
        number=trade.number,
        code=" or ".join(trade.codes) if trade.codes else trade.code or "",
        reason=trade.reason or "",
        quantity=quantity,
        unit=trade.unit or "",
        asset=trade.code or "the asset traded",
    )


def _reminders(recorded: Recorded) -> list[str]:
    """这个函数在记账以提议或没有提议结束时，给每条要说的提醒写一行。"""
    ledger = recorded.progress.setting.assets.from_ledger
    return [
        f"Reminder: {reminder_text(issue, ledger=ledger)}" for issue in spoken_reminders(recorded)
    ]


def spoken_reminders(recorded: Recorded) -> tuple[Issue, ...]:
    """这个函数返回 recorded 的回复里要说的提醒，按说的顺序，多数结局不说。"""
    if recorded.ending not in _SAYS_REMINDERS:
        return ()
    return tuple(
        issue
        for issue in recorded.progress.reminders
        if issue.kind in SPOKEN_REMINDERS and not _held_by(issue, recorded.left_out)
    )


def _held_by(issue: Issue, left_out: tuple[LeftOutTrade, ...]) -> bool:
    """这个函数判断 issue 是不是那条让一笔买卖被扣住的提醒，那一笔自己的行里已经说过。"""
    return issue.kind is IssueKind.UNIT_NOT_THE_COIN and any(
        trade.why is LeftOut.QUANTITY_IN_OTHER_UNIT and issue.draft == trade.number - 1
        for trade in left_out
    )


def _waiting(recorded: Recorded) -> list[str]:
    """这个函数在只收下一部分买卖时，给每笔等在账本里的买卖写一行。"""
    if recorded.ending is not RecordEnding.PARTLY_SENT:
        return []
    return [
        f"Trade {number} waits in the ledger to be confirmed ({check.proposal_id})."
        for number, check in zip(recorded.numbers, recorded.checks, strict=True)
        if check.outcome is CheckOutcome.PASSED
    ]


def _turned_down(recorded: Recorded) -> list[str]:
    """这个函数给账本检查后拒绝的每笔买卖写一行，带账本的那句话。"""
    if not recorded.checks:
        return []
    return [
        f"Trade {number}: {check.message}"
        for number, check in zip(recorded.numbers, recorded.checks, strict=True)
        if check.outcome is CheckOutcome.FAILED
    ]
