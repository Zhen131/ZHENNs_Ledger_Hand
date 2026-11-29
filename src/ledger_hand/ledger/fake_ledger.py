"""这个文件是演示账本：把一本虚构的账放在内存里的账本接口插头。

FakeLedger 做账本接口承诺的所有事，用 invented_book 那本账，除非另外给一本。
它不读写文件，不上网，不读时钟。助手最早就是对着它造的。
测试和不想依赖真账本的演示也用它。

它照真账本的助手连接来答（68B2，2026-11-25）。
记账时一笔一笔检查，通过的各自成一条提议；改和删各是一条提议。
买卖按各自偏移的钟点算在哪一天，两头的日子都算，最多列最近的 most_listed 笔。
另有两样接口没有的东西：save 和 reject，给测试、试跑脚本和助手页面的演示按钮用。
页面只通过 flows/standing.py 碰它们，助手的模型拿不到。

成本和盈亏按演示账本自己的办法算（moving_average），和真账本的算法无关。
默认它是个不收牌的旧账本，所以以前写的测试照旧能跑（见 FakeLedger 的说明）。
"""

from __future__ import annotations

import enum
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ledger_hand.core.ledger_limits import text_length
from ledger_hand.core.ledger_rate import NO_RATE_TOOL, RateList, RateRequest, RateRow, row_day
from ledger_hand.core.ledger_records import (
    MOST_TRADES_LISTED,
    NO_CASH_TOOL,
    Asset,
    AssetKind,
    CashBalance,
    CashBalances,
    LedgerTrade,
    MarketPrice,
    MoneyAmount,
    PeriodRequest,
    PeriodSummary,
    Position,
    Pricing,
    TradeFacts,
    TradeFilter,
    TradeList,
)
from ledger_hand.core.marks import Field, MarkKind, SentMark
from ledger_hand.core.proposals import (
    TARGET_NOT_FOUND,
    CheckOutcome,
    LedgerProblem,
    ProposalResult,
    ProposalState,
    ProposalStatus,
    TradeCheck,
)
from ledger_hand.core.trade import Side
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.core.validation import amounts_agree
from ledger_hand.ledger.fake_sums import period_summary, positions
from ledger_hand.ledger.invented_book import (
    INVENTED_ASSETS,
    INVENTED_MARKET_PRICES,
    INVENTED_NOW,
    INVENTED_TRADES,
)
from ledger_hand.ledger.moving_average import replay
from ledger_hand.ports import LedgerError, LedgerErrorKind

type Book = tuple[tuple[str, TradeFacts], ...]

# 虚构账本市场价是哪一天的：它「现在」那天。
_INVENTED_DAY = INVENTED_NOW.date()

_OVERSOLD_CODE = "sells_more_than_held"
_OVERSOLD_WORDS = "With this, a sell would take out more than was held at the time."
_BAD_ARGUMENTS = "INVALID_ARGUMENTS"
_HOLDINGS_CODE = "INSUFFICIENT_HOLDINGS"
_MISMATCH_CODE = "TOTAL_VALUE_MISMATCH"
_MISMATCH_WORDS = "The total is not quantity times price."
# 成交金额对不上的牌为什么还不能存。
_NOT_SAVED_WORDS = (
    "This trade cannot be saved yet: the total is not quantity times price. Put the "
    "figures right on the ledger's page first."
)
_UNFINISHED_CODE = "PROPOSAL_UNFINISHED"
_CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
_NOT_POSITIVE = "VALUE_MUST_BE_POSITIVE"
# 真账本在成交金额对不上之后，用同一句话接着说的那几种毛病。
_JOINED_WITH_MISMATCH = frozenset({_OVERSOLD_CODE, _CURRENCY_MISMATCH, _NOT_POSITIVE})
# 账本的 FIELD_MARK_REASON_MAX_LENGTH，单位是 UTF-16。
_REASON_MOST = 256
_FIELDS = frozenset(field.value for field in Field)
_KINDS = frozenset(kind.value for kind in MarkKind)
_VOID_CODE = "TARGET_CHANGED"
_VOID_WORDS = "The ledger changed after this was sent, so it can no longer be saved."


class _Kind(enum.Enum):
    """这个枚举是提议的三种：增、改、删。"""

    ADD = "add"
    UPDATE = "update"
    DELETE = "delete"


@dataclass
class _Proposal:
    """这个类是一条等着的提议：种类、改的是哪笔、新内容、状态，以及牌。"""

    kind: _Kind
    target: str | None
    facts: TradeFacts | None
    state: ProposalState
    card: TradeCard | None = None


class FakeLedger:
    """这个类是把虚构账本放在内存里的账本接口。

    三样东西默认关着，要用就在造的时候打开，这样以前的测试和量分用的账本不变：
    - 牌：takes_unfinished=True，或对造好的调 taking_cards()。见 propose_cards。
    - 现金余额：给 cash 或 opening_cash。见 cash_balances。
    - 汇率：listing_rates（2026-11-27 定）。见 exchange_rates。

    failure 给了，就在接口每个调用上抛出，让测试看账本出错时会怎样。
    market_failure 只在查市场价那一个调用上抛，rate_failure 只在查汇率那一个调用上抛。
    calls 按顺序记着接口的每次调用，said 记着每条提议带的话。
    市场价是传进来的 prices（每个资产和钱一个数），算作 prices_on 那天的，
    默认是虚构账本的「现在」2026-11-24。

    什么时候出错：cash 和 opening_cash 同时给，或里面有账本里没有的现金资产，抛 ValueError。
    """

    def __init__(
        self,
        *,
        assets: Sequence[Asset] = INVENTED_ASSETS,
        trades: Sequence[tuple[str, TradeFacts]] = INVENTED_TRADES,
        prices: Mapping[tuple[str, str], Decimal] = INVENTED_MARKET_PRICES,
        failure: LedgerError | None = None,
        most_listed: int = MOST_TRADES_LISTED,
        prices_on: date | None = _INVENTED_DAY,
        market_failure: LedgerError | None = None,
        takes_unfinished: bool = False,
        cash: Mapping[str, Decimal] | None = None,
        opening_cash: Mapping[str, Decimal] | None = None,
        rate_failure: LedgerError | None = None,
    ) -> None:
        if cash is not None and opening_cash is not None:
            raise ValueError("cash balances are given as they are, or as opening amounts, not both")
        held = {asset.code for asset in assets if asset.kind is AssetKind.CASH}
        for code in (*(cash or {}), *(opening_cash or {})):
            if code not in held:
                raise ValueError(f"{code} is not a cash asset of this ledger")
        self._cash = dict(cash) if cash is not None else None
        self._opening_cash = dict(opening_cash) if opening_cash is not None else None
        self._takes_unfinished = takes_unfinished
        self._rates: tuple[RateRow, ...] | None = None
        self._rate_failure = rate_failure
        self._assets = tuple(assets)
        self._trades: Book = tuple(trades)
        self._prices = dict(prices)
        self._prices_on = prices_on
        self._market_failure = market_failure
        self._failure = failure
        self._most_listed = most_listed
        self._proposals: dict[str, _Proposal] = {}
        self._next_trade = len(self._trades) + 1
        self.calls: list[str] = []
        self.said: list[str] = []

    # --- 账本接口 ---

    def list_assets(self) -> tuple[Asset, ...]:
        """这个方法返回账本里所有资产。"""
        self._called("list_assets")
        return self._assets

    def list_trades(self, trade_filter: TradeFilter) -> TradeList:
        """这个方法返回符合 trade_filter 的买卖，按发生的先后排，每笔带它卖出的盈亏。

        超过 most_listed 笔时，只给最近的那些，并标明被截掉了。

        什么时候出错：要找的资产不在账本里，抛 UNKNOWN_ASSET。
        """
        self._called("list_trades")
        if trade_filter.asset is not None:
            self._known_asset(trade_filter.asset)
        realized = replay(self._trades).realized
        found = tuple(
            LedgerTrade(
                id=key,
                facts=facts,
                realized=realized.get(key),
                realized_unreliable=None,
                dated_after_today=False,
            )
            for key, facts in sorted(self._trades, key=lambda pair: pair[1].occurred)
            if trade_filter.holds(facts)
        )
        cut = len(found) > self._most_listed
        return TradeList(trades=found[-self._most_listed :] if cut else found, cut=cut)

    def period_summary(self, request: PeriodRequest) -> PeriodSummary:
        """这个方法返回 request 那段日子里买卖的汇总。

        什么时候出错：request 里的资产不在账本里，抛 UNKNOWN_ASSET。
        """
        self._called("period_summary")
        if request.asset is not None:
            self._known_asset(request.asset)
        return period_summary(self._trades, replay(self._trades), request)

    def positions(self) -> tuple[Position, ...]:
        """这个方法返回每个不为空的持仓，用手里的市场价算账面盈亏。"""
        self._called("positions")
        return positions(replay(self._trades), self._prices)

    def market_prices(self) -> tuple[MarketPrice, ...]:
        """这个方法返回手里所有的市场价，每个带它是哪一天的。

        什么时候出错：造的时候给了 market_failure，抛它。
        """
        self._called("market_prices")
        if self._market_failure is not None:
            raise self._market_failure
        return tuple(
            MarketPrice(
                asset=asset,
                price=MoneyAmount(currency=money, amount=amount),
                day=self._prices_on,
            )
            for (asset, money), amount in sorted(self._prices.items())
        )

    def cash_balances(self) -> CashBalances:
        """这个方法返回现金余额：账本里每个现金资产一行，按资产清单的顺序。

        现金余额有三种，造的时候选（2026-11-26 定）：
        - 默认没有这个工具，像旧账本一样。问它就抛 NO_CASH_TOOL，而且不记进 calls，
          这样以前的测试数的调用不变。
        - 给 cash：原样交回这些余额，没提到的资产是 0，买卖不改它们。
        - 给 opening_cash：每个余额是期初金额，再被每笔买卖增减。
          做法照账本的 tradeCashImpact.ts。
          买入付出成交金额，和用同一种钱付的手续费；卖出收进成交金额，减去这样的手续费。
          用别的资产付的手续费，不动现金。

        举例：期初 250000 USDT，买 1 个 BTC 花 58000 USDT、手续费 58 USDT → 余额答 191942 USDT。
        所以在演示账本里存一笔买卖，下次问余额就看得到。
        算到哪天：取市场价那天和最新一笔买卖那天里较晚的。
        """
        if self._cash is None and self._opening_cash is None:
            # 没有这个工具的账本：这不算它答过的调用，所以不记名。
            raise LedgerError(
                LedgerErrorKind.OTHER, NO_CASH_TOOL, "This ledger has no tool for cash balances."
            )
        self._called("cash_balances")
        if self._cash is not None:
            amounts = self._cash
        else:
            assert self._opening_cash is not None
            amounts = _moved_by(self._opening_cash, self._trades)
        rows = tuple(
            CashBalance(
                code=asset.code, name=asset.name, balance=amounts.get(asset.code, Decimal(0))
            )
            for asset in self._assets
            if asset.kind is AssetKind.CASH
        )
        days = [facts.day for _, facts in self._trades]
        if self._prices_on is not None:
            days.append(self._prices_on)
        return CashBalances(day=max(days, default=_INVENTED_DAY), balances=rows)

    def exchange_rates(self, request: RateRequest) -> RateList:
        """这个方法返回 request 里两种钱之间的汇率行，照真账本列的办法（它的 dev 1b016ec）。

        默认没有这个工具（旧账本就没有）：问它就抛 NO_RATE_TOOL，不记进 calls。
        用 listing_rates 打开后，两个方向的行都算；日期晚于「今天」或晚于要的最后一天的不给。
        「今天」是市场价那天。最新的排前面，同一天的按给的顺序。

        什么时候出错：造的时候给了 rate_failure，抛它。
        钱不在账本里，抛 ASSET_NOT_FOUND；不是现金，抛 ASSET_IS_NOT_CURRENCY，都点出是哪个字段。
        """
        if self._rates is None:
            # 没有这个工具的账本：这不算它答过的调用，所以不记名。
            raise LedgerError(
                LedgerErrorKind.OTHER, NO_RATE_TOOL, "This ledger has no tool for exchange rates."
            )
        self._called("exchange_rates")
        if self._rate_failure is not None:
            raise self._rate_failure
        wanted = (request.currency_id, request.other_id)
        for field, wanted_id in zip(
            ("currencyAssetId", "otherCurrencyAssetId"), wanted, strict=True
        ):
            asset = next((one for one in self._assets if one.id == wanted_id), None)
            if asset is None:
                raise LedgerError(
                    LedgerErrorKind.UNKNOWN_ASSET,
                    "ASSET_NOT_FOUND",
                    f"No asset with the identifier {wanted_id} ({field}).",
                )
            if asset.kind is not AssetKind.CASH:
                raise LedgerError(
                    LedgerErrorKind.OTHER,
                    "ASSET_IS_NOT_CURRENCY",
                    f"{asset.code} is not a currency ({field}).",
                )
        today = self._prices_on or _INVENTED_DAY
        last = min(today, request.last_day)
        between = [
            row
            for row in self._rates
            if {row.base_id, row.quote_id} == set(wanted) and _not_after(row, last)
        ]
        # 最新的在前；同一天的按给的顺序；日期读不出来的排最后。
        ordered = sorted(between, key=_newest_first)
        return RateList(today=today, rows=tuple(ordered))

    def listing_rates(self, rows: Sequence[RateRow]) -> FakeLedger:
        """这个方法让这本账从现在起有汇率工具，并装上 rows；返回它自己。"""
        self._rates = tuple(rows)
        return self

    def propose_add(self, trades: tuple[TradeFacts, ...], said: str) -> ProposalResult:
        """这个方法检查 trades 里的买卖，通过的各成一条等着的提议，没通过的没有。

        每笔按「前面通过的那些已经写进账本」的样子来检查，失败了其余的照样等着。
        失败的原因有四种。
        一，用到的资产（买卖的资产、标价的钱、手续费的资产）不在账本里。
        二，那种钱不能给买卖标价。
        三，放进账本后某次卖出会比当时手里有的多。
        四，成交金额不等于数量乘成交价（TOTAL_VALUE_MISMATCH）。

        什么时候出错：trades 是空的，抛 ValueError。账本整体出错时抛 failure。
        """
        self._called("propose_add", said)
        if not trades:
            raise ValueError("a proposal to record holds at least one trade")
        checks: list[TradeCheck] = []
        book = self._trades
        for number, facts in enumerate(trades, start=1):
            added = (*book, (f"proposed-{number}", facts))
            failed = _with_mismatch(facts, self._failed(facts, added))
            if failed is not None:
                checks.append(failed)
                continue
            book = added
            checks.append(self._kept(_Kind.ADD, None, facts))
        return ProposalResult(checks=tuple(checks))

    def takes_unfinished(self) -> bool:
        """这个方法说这本账收不收有空格的牌。"""
        return self._takes_unfinished

    def taking_cards(self) -> FakeLedger:
        """这个方法让这本账从现在起收牌，像真账本现在这样；返回它自己。"""
        self._takes_unfinished = True
        return self

    def propose_cards(self, cards: tuple[TradeCard, ...], said: str) -> ProposalResult:
        """这个方法检查 cards 里的牌，没有空格的整张当买卖记，有空格的留着等补。

        真账本从 2026-11-25 起收有空格的牌（72B）。每个空格都给了的牌，当买卖检查，同样拒绝。
        只有一点不同：成交金额不等于数量乘成交价的牌留着，不能存，状态是 TOTAL_VALUE_MISMATCH。
        （真账本从 dev 3f4223e，2026-11-27 起这样。）
        还有别的毛病（卖得比手里多、钱或汇率对不上），就整张拒绝，两个原因写在同一句里。
        有空格的牌留着，说哪几格是空的，和给出的几格显示什么。
        牌上的标记（72C1）原样留着，可用 marks_of 读回，它们不放行也不拦住什么。
        未知的格或种类，或理由超过 256 个 UTF-16 单位，整个调用被拒（INVALID_ARGUMENTS）。

        什么时候出错：这本账不收牌，抛 INVALID_ARGUMENTS，cards 是空的抛 ValueError。
        """
        if not cards:
            raise ValueError("a proposal to record holds at least one card")
        if not self._takes_unfinished:
            self._called("propose_add", said)
            raise LedgerError(
                LedgerErrorKind.OTHER,
                _BAD_ARGUMENTS,
                "This ledger does not take allowUnfinished or fieldMarks.",
            )
        whole = _whole_call_refusal(cards)
        if whole is not None:
            self._called("propose_add", said)
            raise LedgerError(LedgerErrorKind.OTHER, _BAD_ARGUMENTS, whole)
        if all(
            card.complete and _card_refusal(card) is None and not _disagrees(card) for card in cards
        ):
            facts = tuple(card.facts for card in cards if card.facts is not None)
            result = self.propose_add(facts, said)
            return ProposalResult(
                checks=tuple(
                    self._as_card(check, card)
                    for check, card in zip(result.checks, cards, strict=True)
                )
            )
        self._called("propose_add", said)
        return ProposalResult(checks=self._cards_checked(cards))

    def propose_update(self, trade_id: str, facts: TradeFacts, said: str) -> ProposalResult:
        """这个方法检查把 trade_id 那笔换成 facts，通过就成一条等着的提议。

        什么时候出错：账本里没有这笔，那一项检查失败，原因是 TARGET_NOT_FOUND。
        """
        self._called("propose_update", said)
        if trade_id not in self._keys():
            return ProposalResult(checks=(_not_found(trade_id),))
        changed = tuple((key, facts if key == trade_id else old) for key, old in self._trades)
        failed = _with_mismatch(facts, self._failed(facts, changed))
        check = failed if failed is not None else self._kept(_Kind.UPDATE, trade_id, facts)
        return ProposalResult(checks=(check,))

    def propose_delete(self, trade_id: str, said: str) -> ProposalResult:
        """这个方法检查删掉 trade_id 那笔，通过就成一条等着的提议。

        什么时候出错：账本里没有这笔，检查失败，原因是 TARGET_NOT_FOUND。
        删掉后某次卖出会比当时手里有的多，检查也失败。
        """
        self._called("propose_delete", said)
        if trade_id not in self._keys():
            return ProposalResult(checks=(_not_found(trade_id),))
        left = tuple(pair for pair in self._trades if pair[0] != trade_id)
        if replay(left).oversold:
            check = _failed_check(_OVERSOLD_CODE, _OVERSOLD_WORDS)
        else:
            check = self._kept(_Kind.DELETE, trade_id, None)
        return ProposalResult(checks=(check,))

    def proposal_status(self, proposal_id: str) -> ProposalState:
        """这个方法返回提议 proposal_id 现在的状态。"""
        self._called("proposal_status")
        return self._proposal(proposal_id).state

    # --- 接口之外：用户在账本自己的页面上做的事 ---

    def marks_of(self, proposal_id: str) -> tuple[SentMark, ...]:
        """这个方法返回等着的牌 proposal_id 带来的标记，原样。"""
        card = self._proposal(proposal_id).card
        return card.marks if card is not None else ()

    def card_of(self, proposal_id: str) -> TradeCard | None:
        """这个方法返回等着的牌 proposal_id，原样；整条买卖发来的就返回 None。"""
        return self._proposal(proposal_id).card

    def save(self, proposal_id: str) -> None:
        """这个方法存一条等着的提议：账本变了，被它弄坏的别的提议作废。

        有空格的牌绝不存，会拒绝并点出是哪几格（72B 场景 F）。
        成交金额不等于数量乘成交价的牌也不存，以 TOTAL_VALUE_MISMATCH 拒绝，仍等着改对。
        别的等着的提议，如果现在已经通不过检查，或改、删的是同一笔，就作废。
        有空格的牌还没有买卖可放进账本，所以存别的提议不会让它作废。

        什么时候出错：提议不存在或不是等着的，抛接口的错。有空格或金额对不上，抛 LedgerError。
        """
        proposal = self._pending(proposal_id)
        card = proposal.card
        if card is not None and not card.complete:
            raise LedgerError(
                LedgerErrorKind.OTHER,
                _UNFINISHED_CODE,
                f"This trade cannot be saved yet: fill in {', '.join(card.missing)} first.",
            )
        if card is not None and _disagrees(card):
            raise LedgerError(LedgerErrorKind.OTHER, _MISMATCH_CODE, _NOT_SAVED_WORDS)
        after = self._applied(proposal, self._trades)
        if after is None:
            proposal.state = _void(proposal_id)
            return
        book, written = after
        if proposal.kind is _Kind.ADD:
            self._next_trade += 1
        self._trades = book
        proposal.state = ProposalState(
            proposal_id=proposal_id, status=ProposalStatus.SAVED, trade_id=written
        )
        for key, other in self._proposals.items():
            if other.state.status is not ProposalStatus.PENDING:
                continue
            # 有空格的牌还没有买卖可放进账本；
            # 和真账本一样，存别的提议时它继续等着。
            if other.kind is _Kind.ADD and other.facts is None:
                continue
            same_target = other.target is not None and other.target == proposal.target
            if same_target or self._applied(other, self._trades) is None:
                other.state = _void(key)

    def reject(self, proposal_id: str) -> None:
        """这个方法拒绝一条等着的提议，账本不变。

        什么时候出错：提议不存在或不是等着的，抛接口的错。
        """
        self._pending(proposal_id)
        self._proposals[proposal_id].state = ProposalState(
            proposal_id=proposal_id, status=ProposalStatus.REJECTED
        )

    # --- 内部 ---

    def _called(self, name: str, said: str | None = None) -> None:
        self.calls.append(name)
        if said is not None:
            self.said.append(said)
        if self._failure is not None:
            raise self._failure

    def _keys(self) -> set[str]:
        return {key for key, _ in self._trades}

    def _known_asset(self, code: str) -> None:
        if code not in {asset.code for asset in self._assets}:
            raise LedgerError(
                LedgerErrorKind.UNKNOWN_ASSET, "unknown_asset", f"The ledger has no asset {code}."
            )

    def _proposal(self, proposal_id: str) -> _Proposal:
        if proposal_id not in self._proposals:
            raise LedgerError(
                LedgerErrorKind.NOT_FOUND,
                "proposal_not_found",
                f"The ledger has no proposal {proposal_id}.",
            )
        return self._proposals[proposal_id]

    def _pending(self, proposal_id: str) -> _Proposal:
        proposal = self._proposal(proposal_id)
        status = proposal.state.status
        if status is not ProposalStatus.PENDING:
            raise LedgerError(
                LedgerErrorKind.OTHER,
                "proposal_not_pending",
                f"The proposal {proposal_id} is {status.value}, not pending.",
            )
        return proposal

    def _failed(self, facts: TradeFacts, book: Book) -> TradeCheck | None:
        """这个方法说一笔买卖放进 book 里会不会失败，会就给原因，通过就返回 None。"""
        codes = {asset.code: asset for asset in self._assets}
        for code in (facts.asset, facts.quote, facts.fee_asset):
            if code not in codes:
                return _failed_check("unknown_asset", f"The ledger has no asset {code}.")
        if codes[facts.quote].pricing is not Pricing.CAN_PRICE:
            return _failed_check(
                "cannot_price", f"{facts.quote} cannot be the money a trade is priced in."
            )
        rate = _rate_refusal(codes[facts.asset], facts.quote, facts.cost_rate)
        if rate is not None:
            return _failed_check(*rate)
        if replay(book).oversold:
            return _failed_check(_OVERSOLD_CODE, _OVERSOLD_WORDS)
        return None

    def _kept(
        self,
        kind: _Kind,
        target: str | None,
        facts: TradeFacts | None,
        card: TradeCard | None = None,
    ) -> TradeCheck:
        """这个方法把一条通过的改动留成一条等着的提议，返回它的检查结果。"""
        proposal_id = f"proposal-{len(self._proposals) + 1}"
        state = ProposalState(proposal_id=proposal_id, status=ProposalStatus.PENDING)
        self._proposals[proposal_id] = _Proposal(
            kind=kind, target=target, facts=facts, state=state, card=card
        )
        return TradeCheck(outcome=CheckOutcome.PASSED, proposal_id=proposal_id)

    def _as_card(self, check: TradeCheck, card: TradeCard) -> TradeCheck:
        """这个方法把整张牌的检查结果，改成「当牌收的」：已备齐、没有缺格。"""
        if check.outcome is not CheckOutcome.PASSED or check.proposal_id is None:
            return check
        self._proposals[check.proposal_id].card = card
        return TradeCheck(
            outcome=CheckOutcome.PASSED, proposal_id=check.proposal_id, ready=True, missing=()
        )

    def _cards_checked(self, cards: tuple[TradeCard, ...]) -> tuple[TradeCheck, ...]:
        """这个方法检查每张牌，用「前面通过的整张牌已写进账本」的样子。

        有空格的牌从不改动这本账，后面的牌不能靠它。（72B 第二版）
        """
        checks: list[TradeCheck] = []
        book = self._trades
        for number, card in enumerate(cards, start=1):
            refusal = _card_refusal(card)
            if refusal is not None:
                checks.append(_failed_check(_BAD_ARGUMENTS, refusal))
                continue
            facts = card.facts
            if facts is not None and _disagrees(card):
                checks.append(
                    self._disagreeing(facts, card, (*book, (f"proposed-{number}", facts)))
                )
                continue
            if facts is not None:
                added = (*book, (f"proposed-{number}", facts))
                failed = self._failed(facts, added)
                if failed is not None:
                    checks.append(failed)
                    continue
                book = added
                kept = self._kept(_Kind.ADD, None, facts, card)
                checks.append(self._as_card(kept, card))
                continue
            unknown = self._unknown_code(card)
            if unknown is not None:
                checks.append(unknown)
                continue
            kept = self._kept(_Kind.ADD, None, None, card)
            assert kept.proposal_id is not None
            checks.append(
                TradeCheck(
                    outcome=CheckOutcome.PASSED,
                    proposal_id=kept.proposal_id,
                    ready=False,
                    missing=card.missing,
                    problem=self._problem(card, book, number),
                )
            )
        return tuple(checks)

    def _disagreeing(self, facts: TradeFacts, card: TradeCard, added: Book) -> TradeCheck:
        """这个方法处理成交金额对不上的整张牌：只有这一个毛病就留着，不备齐。

        有别的毛病就拒绝。两种情况账本都不变。
        """
        failed = self._failed(facts, added)
        if failed is not None:
            refused = _with_mismatch(facts, failed)
            assert refused is not None
            return refused
        kept = self._kept(_Kind.ADD, None, facts, card)
        assert kept.proposal_id is not None
        return TradeCheck(
            outcome=CheckOutcome.PASSED,
            proposal_id=kept.proposal_id,
            ready=False,
            missing=(),
            problem=_MISMATCH_PROBLEM,
        )

    def _unknown_code(self, card: TradeCard) -> TradeCheck | None:
        """这个方法说有空格的牌为什么被拒：资产账本里没有，或那种钱不能标价；收下就返回 None。"""
        codes = {asset.code: asset for asset in self._assets}
        for code in (card.asset, card.quote, card.fee_asset):
            if code is not None and code not in codes:
                return _failed_check("unknown_asset", f"The ledger has no asset {code}.")
        if card.quote is not None and codes[card.quote].pricing is not Pricing.CAN_PRICE:
            return _failed_check(
                "cannot_price", f"{card.quote} cannot be the money a trade is priced in."
            )
        return None

    def _problem(self, card: TradeCard, book: Book, number: int) -> LedgerProblem | None:
        """这个方法返回有空格的牌里已给的几格显示出的毛病，没有就返回 None。

        三个数都在时查成交金额对不对，日期、数量、成交价、成交金额和钱都在时才查持仓。
        """
        quantity, price, total = card.quantity, card.price, card.total
        three = quantity is not None and price is not None and total is not None
        if three and not amounts_agree(quantity, price, total):  # type: ignore[arg-type]
            return _MISMATCH_PROBLEM
        asset = next(one for one in self._assets if one.code == card.asset)
        rate = _rate_refusal(asset, card.quote, card.cost_rate) if card.quote is not None else None
        if rate is not None:
            field = "costRate" if rate[0] == _NOT_POSITIVE else "quoteAssetId"
            return LedgerProblem(
                code=rate[0], category="check-failed", message=rate[1], field=field
            )
        if (
            card.occurred is None
            or quantity is None
            or price is None
            or total is None
            or card.quote is None
        ):
            return None
        facts = TradeFacts(
            occurred=card.occurred,
            side=card.side,
            asset=card.asset,
            quantity=quantity,
            price=price,
            total=total,
            quote=card.quote,
            fee=Decimal(0),
            fee_asset=card.quote,
            platform=card.platform,
            note=card.note,
            raw_text=card.raw_text,
            zone=card.zone,
            date_only=card.date_only,
            cost_rate=card.cost_rate,
        )
        if replay((*book, (f"proposed-{number}", facts))).oversold:
            return LedgerProblem(
                code=_HOLDINGS_CODE,
                category="check-failed",
                message=_OVERSOLD_WORDS,
                field="quantity",
            )
        return None

    def _applied(self, proposal: _Proposal, book: Book) -> tuple[Book, str] | None:
        """这个方法返回加上这条提议的改动之后的账，以及它写下的那笔买卖。

        改动已经不适合这本账了，就返回 None。新买卖的编号用下一个空着的。
        """
        if proposal.kind is _Kind.ADD:
            assert proposal.facts is not None
            key = f"t-{self._next_trade:02d}"
            added: Book = (*book, (key, proposal.facts))
            return None if self._failed(proposal.facts, added) is not None else (added, key)
        target = proposal.target
        assert target is not None
        if target not in {key for key, _ in book}:
            return None
        if proposal.kind is _Kind.DELETE:
            left = tuple(pair for pair in book if pair[0] != target)
            return None if replay(left).oversold else (left, target)
        facts = proposal.facts
        assert facts is not None
        changed = tuple((key, facts if key == target else old) for key, old in book)
        return None if self._failed(facts, changed) is not None else (changed, target)


def _rate_refusal(asset: Asset, quote: str, rate: Decimal | None) -> tuple[str, str] | None:
    """这个函数说 asset 的买卖用 quote 付钱、带汇率 rate 时为什么被拒，没有就返回 None。

    只检查标明了自己的钱的资产，照账本的做法。
    用别的钱付要有汇率，用自己的钱付不要汇率，汇率要大于 0。
    举例：KO 用美元标价，用 EUR 付又没有汇率 → 答 CURRENCY_MISMATCH。
    """
    own = asset.price_currency
    if own is None:
        return None
    if rate is not None and rate <= 0:
        return _NOT_POSITIVE, "costRate must be a decimal greater than 0"
    if quote != own and rate is None:
        return (
            _CURRENCY_MISMATCH,
            f"quoteAssetId must be a currency; it must match {asset.code} quote currency "
            "unless costRate is given",
        )
    if quote == own and rate is not None:
        return (
            _CURRENCY_MISMATCH,
            f"costRate is only allowed when the trade currency differs from {asset.code} "
            "quote currency",
        )
    return None


def _moved_by(opening: Mapping[str, Decimal], book: Book) -> dict[str, Decimal]:
    """这个函数把每个期初金额，按 book 里每笔买卖增减，照账本的办法。

    买入付出成交金额，和用同一种钱付的手续费；卖出收进成交金额，减去这样的手续费。
    用别的资产付的手续费不动现金。
    举例：250000 USDT，买 1 个 BTC 花 58000、手续费 58 USDT → 答 191942 USDT。
    """
    moved = dict(opening)
    for _, facts in book:
        fee = facts.fee if facts.fee_asset == facts.quote else Decimal(0)
        change = -(facts.total + fee) if facts.side is Side.BUY else facts.total - fee
        moved[facts.quote] = moved.get(facts.quote, Decimal(0)) + change
    return moved


def _whole_call_refusal(cards: tuple[TradeCard, ...]) -> str | None:
    """这个函数说账本为什么因标记整个拒绝调用，没有就返回 None。
    原因是未知的格或种类，或理由太长（72C1）。
    """
    for number, card in enumerate(cards, start=1):
        for place, mark in enumerate(card.marks, start=1):
            where = f"trades[{number}].fieldMarks[{place}]"
            if mark.field not in _FIELDS:
                return f"{where}.field is not a field a mark can be on."
            if mark.kind not in _KINDS:
                return f"{where}.kind is not computed, inferred or suspicious."
            if mark.reason is not None and text_length(mark.reason) > _REASON_MOST:
                return f"{where}.reason is longer than {_REASON_MOST} characters."
    return None


def _card_refusal(card: TradeCard) -> str | None:
    """这个函数说账本为什么因标记拒绝一张牌，没有就返回 None。
    原因是可疑标记没理由、一格两个标记、空格上有算的或推的标记。
    """
    seen: set[str] = set()
    empty = set(card.missing)
    for place, mark in enumerate(card.marks, start=1):
        if mark.field in seen:
            return f"fieldMarks[{place}]: a field carries one mark at most."
        seen.add(mark.field)
        blank = mark.reason is None or not mark.reason.strip()
        if mark.kind == MarkKind.SUSPICIOUS.value and blank:
            return f"fieldMarks[{place}].reason: a suspicious mark says why."
        if mark.field in empty and mark.kind != MarkKind.SUSPICIOUS.value:
            return f"fieldMarks[{place}]: an empty field can only be suspicious."
    return None


_MISMATCH_PROBLEM = LedgerProblem(
    code=_MISMATCH_CODE, category="check-failed", message=_MISMATCH_WORDS, field="totalValue"
)


def _disagrees(trade: TradeCard | TradeFacts) -> bool:
    """这个函数说 trade 给了数量、成交价、成交金额，而成交金额不等于它们的乘积。

    举例：0.1 个 BTC、成交价 65000、成交金额 6000 → 答是（对不上）；成交金额 6500 → 答否。
    """
    quantity, price, total = trade.quantity, trade.price, trade.total
    if quantity is None or price is None or total is None:
        return False
    return not amounts_agree(quantity, price, total)


def _with_mismatch(facts: TradeFacts, failed: TradeCheck | None) -> TradeCheck | None:
    """这个函数说一笔买卖为什么失败，成交金额对不上的先说；通过就返回 None。

    同时还有别的毛病（卖得比手里多、钱或汇率对不上），就接在后面。
    写成一句，用成交金额的代码。
    真账本也这样说（它的 pendingList.ts receiveAdd，2026-11-27 在 dev 3f4223e 上试过）。
    资产或钱账本里没有的，照实说。
    举例：账本的原话是 The total is not quantity times price; 后面接
    With this, a sell would take out more than was held at the time.
    """
    if not _disagrees(facts):
        return failed
    if failed is None:
        return _failed_check(_MISMATCH_CODE, _MISMATCH_WORDS)
    if failed.code in _JOINED_WITH_MISMATCH and failed.message is not None:
        return _failed_check(_MISMATCH_CODE, f"{_MISMATCH_WORDS[:-1]}; {failed.message}")
    return failed


def _failed_check(code: str, message: str) -> TradeCheck:
    return TradeCheck(outcome=CheckOutcome.FAILED, code=code, message=message)


def _not_found(trade_id: str) -> TradeCheck:
    return _failed_check(TARGET_NOT_FOUND, f"The ledger has no trade {trade_id}.")


def _void(proposal_id: str) -> ProposalState:
    return ProposalState(
        proposal_id=proposal_id, status=ProposalStatus.VOID, reason=_VOID_CODE, message=_VOID_WORDS
    )


def _not_after(row: RateRow, last: date) -> bool:
    """这个函数说 row 的日期是不是不晚于 last；日期读不出来的算在内。"""
    day = row_day(row.rate_date)
    return day is None or day <= last


def _newest_first(row: RateRow) -> int:
    """这个函数返回排序用的键：最新的日子在前，读不出来的日子排最后。"""
    day = row_day(row.rate_date)
    return -day.toordinal() if day is not None else 1
