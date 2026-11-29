"""这个文件是真账本的插头：通过账本的助手连接，说账本接口承诺的话。

LinkLedger 用账本的八个工具，加上查现金余额的那个，做账本接口承诺的所有事。
出处是账本 assistant-link/README.md 在 dev@a6ba639 的说明。
工具真正交回什么，存在 tests/ledger/samples/（2026-11-25）。
它把本程序的形状翻成账本的参数，再把账本的答复翻回本程序的形状。
每个调用都经过一个已启动的 LedgerLink，或任何用同样办法答 call 的东西。
它不读环境变量和时钟：模型名字和今天的日期从外面传进来。

怎么失败有两张表（68B2 第 14 部分）。
CALL_FAILURES 管整个调用被账本拒绝。
TRADE_REFUSALS 管提议里某一笔被拒，那是失败的检查，不是失败。
连不上或连接没了是 UNREACHABLE，等不到答复是 TIMED_OUT，之后绝不重发提议。
账本自己的话原样带回，是它页面的语言。
这个文件不管连接怎么启动，那是 link_client.py 的事。
"""

from __future__ import annotations

import enum
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Any, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ledger_hand.core.ledger_limits import text_length
from ledger_hand.core.ledger_rate import (
    NO_RATE_TOOL,
    RATE_TOOL,
    RateList,
    RateRequest,
    RateRow,
)
from ledger_hand.core.ledger_records import (
    MOST_TRADES_LISTED,
    NO_CASH_TOOL,
    Asset,
    AssetKind,
    AssetRealized,
    CashBalance,
    CashBalances,
    CurrencyTotals,
    Figure,
    LedgerTrade,
    MarketPrice,
    MoneyAmount,
    NotWorkedOut,
    PeriodRequest,
    PeriodSummary,
    Position,
    Pricing,
    TradeFacts,
    TradeFilter,
    TradeList,
)
from ledger_hand.core.ledger_table import same_code_words, same_codes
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
from ledger_hand.core.validation import fee_money
from ledger_hand.ledger.link_client import AnswerKind, ToolAnswer
from ledger_hand.ledger.link_failures import LedgerLinkError, LinkFailure
from ledger_hand.ledger.link_tools import TOP, taken_fields
from ledger_hand.ports import LedgerError, LedgerErrorKind

# 账本一次记账最多收十笔买卖（超过是 TOO_MANY_TRADES）。
MOST_PER_CALL = 10
# 账本在列表中途变了，列表最多从头再来几次。
MOST_RESTARTS = 3
# 一次查汇率最多读几页（每页五十行）。
MOST_RATE_PAGES = 3
# 账本中途变了，查汇率最多从头再来几次。
MOST_RATE_RESTARTS = 1
# 查汇率一共最多花多少秒。没有出处，是个大概的线，免得记一笔买卖等太久。
# 派活会话 2026-11-27 定。不限的话，单个调用可能等 60 秒。
RATE_SECONDS = 30.0
# 「全部时间」从哪天开始：账本只查是不是真有的日子。
# 这一天在 2026-11-25 试过（样本 period-summary-all-time）。
ALL_TIME_START = date(1970, 1, 1)
# 账本随提议收的用户原话和模型名字最多多长，按它自己的字符算。
# 出处是它的 README 里 sourceText 和 modelName。
SOURCE_TEXT_MOST = 16_384
MODEL_NAME_MOST = 128
# 账本给自己页面上记的买卖写的话，开头是这个。
# 是它自己的机器文字，不是用户说的（68C 第 7 条）。
WORDS_NOT_THE_USERS = "Structured ledger entry:"

_COST_NOT_EXACT = "The ledger marks this cost as not exact: a fee was paid in another asset."
_NO_PROFIT_GIVEN = "The ledger gave no profit or loss for this sell."
_NOT_ADDED = "The ledger could not add this up."
_NOT_SPLIT = "The ledger does not split one asset's profit or loss into sells and transfers."
_TOO_MANY = (
    f"More than {MOST_TRADES_LISTED} trades of this asset fall in these days, so their "
    "money was not added up here."
)


class ToolCaller(Protocol):
    """这个协议说什么东西能当连接用：能调账本的一个工具，并原样交回答复。"""

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolAnswer:
        """这个方法用 arguments 调工具 name，返回结果或账本的错。"""
        ...


# --- 两张表 ---

_U = LedgerErrorKind.UNREACHABLE
_O = LedgerErrorKind.OTHER

CALL_FAILURES: Mapping[str, LedgerErrorKind] = MappingProxyType(
    {
        # 页面或连接的问题：没有谁可以说话（README，「From: bridge」「tool」）。
        "LEDGER_PAGE_NOT_CONNECTED": _U,
        "LEDGER_PAGE_DISCONNECTED": _U,
        "LEDGER_NOT_READY": _U,
        "LEDGER_PAGE_TIMEOUT": LedgerErrorKind.TIMED_OUT,
        "LEDGER_PAGE_REPLY_INVALID": _O,
        # 调用本身的问题。
        "INVALID_ARGUMENTS": _O,
        "UNKNOWN_TOOL": _O,
        "TOO_MANY_TRADES": _O,
        "UNEXPECTED_PROGRAM_ERROR": _O,
        # 读取的问题。
        "INVALID_DATE": _O,
        "START_DATE_AFTER_END_DATE": _O,
        "ASSET_NOT_FOUND": LedgerErrorKind.UNKNOWN_ASSET,
        "ASSET_IS_CURRENCY": LedgerErrorKind.ASSET_IS_CURRENCY,
        # 汇率：说的钱是币或股票（dev 1b016ec）。
        "ASSET_IS_NOT_CURRENCY": _O,
        "INVALID_PAGE_TOKEN": _O,
        "LEDGER_CHANGED_START_FROM_FIRST_PAGE": _O,
        "LEDGER_RECORDS_CONTRADICT": _O,
        # 提议，整个调用被拒。
        "PROPOSAL_PROPOSER_INVALID": _O,
        "PROPOSAL_NOT_FOUND": LedgerErrorKind.RESULT_UNKNOWN,
    }
)


class Refusal(enum.Enum):
    """这个枚举说账本拒了一笔买卖，对接下来怎么说意味着什么。"""

    TARGET_GONE = "the trade to change or delete is no longer in the ledger"
    TRY_LATER = "the ledger could not take it now; it may take it later"
    TURNED_DOWN = "the ledger's check turned it down"


_G = Refusal.TARGET_GONE
_L = Refusal.TRY_LATER
_D = Refusal.TURNED_DOWN

TRADE_REFUSALS: Mapping[str, Refusal] = MappingProxyType(
    {
        "INVALID_ARGUMENTS": _D,
        "ASSET_NOT_FOUND": _D,
        "PROPOSAL_PROPOSER_INVALID": _D,
        "PROPOSAL_LIST_FULL": _L,
        "PROPOSAL_ID_UNAVAILABLE": _L,
        TARGET_NOT_FOUND: _G,
        "PROPOSAL_TARGET_ALREADY_PENDING": _L,
        "PROPOSAL_TARGET_CHANGED": _D,
        "PROPOSAL_NO_CHANGE": _D,
        "PROPOSAL_NOT_PENDING": _D,
        "PROPOSAL_TIME_INVALID": _D,
        "PROPOSAL_TIME_ZONE_MISSING": _D,
        "PROPOSAL_TIME_ZONE_WITHOUT_TIME": _D,
        "PROPOSAL_TIME_ZONE_UNKNOWN": _D,
        "PROPOSAL_TIME_NONEXISTENT": _D,
        "PROPOSAL_TIME_AMBIGUOUS": _D,
        "INVALID_DECIMAL": _D,
        "VALUE_MUST_BE_POSITIVE": _D,
        "FEE_MUST_BE_NON_NEGATIVE": _D,
        "ASSET_FEE_MUST_BE_LESS_THAN_QUANTITY": _D,
        "TOTAL_VALUE_MISMATCH": _D,
        "INSUFFICIENT_HOLDINGS": _D,
        "CURRENCY_MISMATCH": _D,
        "FEE_CURRENCY_MISMATCH": _D,
        "FUTURE_FACT": _D,
        "TRADE_UPDATE_BREAKS_LEDGER_TIMELINE": _D,
        "TRADE_REMOVAL_BREAKS_LEDGER_TIMELINE": _D,
        "TRADE_ID_GENERATION_EXHAUSTED": _L,
        "TRADE_DEPENDENCY_FAILURE": _L,
    }
)

_README_CODE = re.compile(r"^\| `([A-Z_]+)` \|", re.MULTILINE)


def codes_on_no_table(readme: str) -> list[str]:
    """这个函数返回账本 README 错误表里、两张表都没有的代码。

    readme 是 assistant-link/README.md 的文字，表在「Error codes」那个标题下面。
    账本那一层的检查拿它对着账本本身跑，所以账本新加一个代码，不会没人归类。

    什么时候出错：README 没有那个标题，或表里一个代码都没有，不抛错，返回一句说明。
    """
    _, found, table = readme.partition("## Error codes")
    if not found:
        return ["(the README has no heading 'Error codes')"]
    codes = _README_CODE.findall(table)
    if not codes:
        return ["(the README's error table holds no code)"]
    return [code for code in codes if code not in CALL_FAILURES and code not in TRADE_REFUSALS]


# 这些连接失败说明：答复可能还会来，或可能已被收下。
_LINK_TIMED_OUT = frozenset({LinkFailure.TIMED_OUT})
_LINK_ODD = frozenset({LinkFailure.REPLY_NOT_JSON, LinkFailure.REPLY_UNEXPECTED})
_RESTART = frozenset({"LEDGER_CHANGED_START_FROM_FIRST_PAGE", "INVALID_PAGE_TOKEN"})


def _no_time_passes() -> float:
    return 0.0


class _Unlisted(enum.Enum):
    """这个枚举说连接列的工具清单为什么没提某个工具：没有清单，或这次没读到。"""

    NO_LIST = "the link lists no tools here"
    NOT_READ = "the link's list of tools could not be read now"


_NO_RATE_TOOL_WORDS = "This ledger has no tool for exchange rates: it is older than that tool."
_CASH_TOOL = "get_cash_balances"
_NO_CASH_TOOL_WORDS = "This ledger has no tool for cash balances: it is older than that tool."
_RATES_LATE = f"The ledger did not hand back its exchange rates within {RATE_SECONDS:g} seconds."
# 一行汇率里总是文字的那几个字段。
_RATE_TEXT = (
    "baseCurrencyAssetId",
    "baseCurrencyCode",
    "quoteCurrencyAssetId",
    "quoteCurrencyCode",
    "rate",
    "rateDate",
    "source",
)

_KINDS = {"crypto": AssetKind.CRYPTO, "stock": AssetKind.STOCK, "currency": AssetKind.CASH}


class LinkLedger:
    """这个类是用户自己的账本，通过它的助手连接来够到。

    资产靠账本内部的编号说话。要用时就问账本要清单，把代码换成编号。
    有两个资产共用一个代码，就从不替用户挑，报 HAND_SAME_CODE。
    用户说的话和模型名字，先按账本的量法量过再发。
    话超过 SOURCE_TEXT_MOST 或名字超过 MODEL_NAME_MOST，什么也不发。
    每笔买卖各是一个本程序自己的失败检查，绝不截短。
    账本自己页面记的买卖，原话是「Structured ledger entry: ...」，不是用户说的。
    这样的买卖不带原话（raw_text 是 None）。

    什么时候出错：model_name 为空或只有空白，抛 ValueError。
    """

    def __init__(
        self,
        link: ToolCaller,
        *,
        model_name: str,
        today: Callable[[], date],
        timer: Callable[[], float] | None = None,
    ) -> None:
        """这个方法造一个插头，timer 数秒（传进来的 time.monotonic），只用来给查汇率限时。

        不给 timer，调用之间就当没过时间，每次调用仍最多等 RATE_SECONDS。
        """
        if not isinstance(model_name, str) or not model_name.strip():
            raise ValueError("the model's name is text that is not blank")
        self._link = link
        self._model = model_name
        self._today = today
        self._timer = timer or _no_time_passes
        # 上次列出的买卖，按编号放，是账本写的样子。
        self._rows: dict[str, Mapping[str, Any]] = {}
        # 账本收不收牌，读过连接的工具清单后记在这里。
        self._unfinished: bool | None = None

    def __repr__(self) -> str:
        return f"LinkLedger(model={self._model!r})"

    # --- 读 ---

    def list_assets(self) -> tuple[Asset, ...]:
        """这个方法返回账本里所有资产。"""
        return tuple(_asset(row) for row in self._raw_assets())

    def list_trades(self, trade_filter: TradeFilter) -> TradeList:
        """这个方法按 trade_filter 列出买卖，一页一页读（每页五十笔）。

        账本说中途变了，就从第一页重来，最多 MOST_RESTARTS 次，两次的结果绝不混。
        最多留最近的 MOST_TRADES_LISTED 笔，最老的在前。
        """
        arguments: dict[str, Any] = _days(trade_filter.first_day, trade_filter.last_day)
        if trade_filter.asset is not None:
            arguments["assetId"] = self._id_of(trade_filter.asset, self._raw_assets())
        if trade_filter.side is not None:
            arguments["side"] = trade_filter.side.value
        rows, cut = self._listed(arguments)
        return TradeList(trades=tuple(_trade(row) for row in rows), cut=cut)

    def period_summary(self, request: PeriodRequest) -> PeriodSummary:
        """这个方法返回 request 那段日子的汇总。

        「全部时间」从 ALL_TIME_START 算到今天。
        账本的汇总不能缩到一个资产。
        所以只看一个资产时，买花了多少、卖收进多少，在这里加。
        按每笔买卖动的钱（cashSpentOrReceived）逐笔加，每种钱分开，用精确的小数。
        日期晚于今天的买卖不算；账本算不出来的一笔，会让这个和算不出来，并带上原因。
        这个资产的盈亏就是账本给的那一行。
        """
        first = request.first_day or ALL_TIME_START
        last = request.last_day or self._today()
        answer = self._answer(
            "get_period_summary", {"startDate": first.isoformat(), "endDate": last.isoformat()}
        )
        groups = _list(answer, "currencyGroups")
        if request.asset is None:
            return PeriodSummary(request=request, by_currency=tuple(map(_totals, groups)))
        return self._one_asset(request, first, last, groups)

    def positions(self) -> tuple[Position, ...]:
        """这个方法返回每个不为空的持仓。

        数量为 0 的不给；账本列为现金（currency）的资产也不给，不管账本的持仓里有没有它。
        这里不给现金余额，也不从买卖里算现金。
        """
        answer = self._answer("get_positions", {})
        cash = {str(row.get("assetId")) for row in self._raw_assets() if _is_cash(row)}
        return tuple(
            _position(row)
            for row in _list(answer, "positions")
            if _decimal(row["quantity"]) and str(row.get("assetId")) not in cash
        )

    def market_prices(self) -> tuple[MarketPrice, ...]:
        """这个方法从持仓里读市场价（get_positions），卖光的也算，因为卖光的资产仍有市场价。

        每个市场价按账本的资产编号配到资产，用那个资产的代码叫它。
        两个资产共用一个代码，就不给这个代码的市场价，因为不替用户挑。
        """
        answer = self._answer("get_positions", {})
        assets = self._raw_assets()
        shared = {same.code for same in same_codes([_asset(row) for row in assets])}
        codes = {str(row.get("assetId")): str(row.get("assetCode")) for row in assets}
        found = (_market_price(row, codes, shared) for row in _list(answer, "positions"))
        return tuple(market for market in found if market is not None)

    def cash_balances(self) -> CashBalances:
        """这个方法返回账本自己的现金余额（get_cash_balances，参数是 {}，2026-11-25 加进账本）。

        每种钱一行，账本怎么给就怎么排。每次先读连接的工具清单。
        比这个工具还老的连接，清单里没它，调用会被当 JSON-RPC 错拒绝（-32602），不是 UNKNOWN_TOOL。
        当天或更新的连接配上更老的账本页面，答 UNKNOWN_TOOL（账本的 76A 更正）。
        两种都说成 NO_CASH_TOOL：这个账本做不到，而不是「没能问」（2026-11-26 定）。
        先读清单是 21B（2026-11-29）起的做法。清单读不了，就照常问。
        """
        if self._listed_tool(_CASH_TOOL) is None:
            raise LedgerError(_O, NO_CASH_TOOL, _NO_CASH_TOOL_WORDS)
        try:
            answer = self._answer(_CASH_TOOL, {})
        except LedgerError as error:
            if error.code != "UNKNOWN_TOOL":
                raise
            raise LedgerError(_O, NO_CASH_TOOL, _NO_CASH_TOOL_WORDS) from error
        return _cash(answer)

    def exchange_rates(self, request: RateRequest) -> RateList:
        """这个方法查两种钱之间的汇率（list_exchange_rates，2026-11-27 加进账本，dev 1b016ec）。

        只由本程序自己去问，用在「用别的钱付的买卖」要汇率时，模型从不问。
        参数是两种钱的账本编号，和最晚一笔买卖的那天。
        页从新到老读，读到某页有一行不晚于最早一笔买卖的那天为止，最多 MOST_RATE_PAGES 页。
        账本中途变了，从第一页重来一次（MOST_RATE_RESTARTS），两次的结果绝不混。
        整个查找最多 RATE_SECONDS 秒：每个调用只等剩下的时间。超时就是 TIMED_OUT。
        晚到的答复绝不当成下一个调用的答复。
        缺八个字段中任何一个的行跳过并数着。
        汇率和日期留成文字，到比较时才读（core/ledger_rate.py）。

        什么时候出错：清单里没有这个工具，或账本答 UNKNOWN_TOOL，抛 NO_RATE_TOOL。
        """
        if not self._lists_rates():
            raise LedgerError(_O, NO_RATE_TOOL, _NO_RATE_TOOL_WORDS)
        deadline = self._timer() + RATE_SECONDS
        arguments = {
            "currencyAssetId": request.currency_id,
            "otherCurrencyAssetId": request.other_id,
            "endDate": request.last_day.isoformat(),
        }
        for _ in range(MOST_RATE_RESTARTS + 1):
            try:
                return self._rate_pages(arguments, request.enough_day, deadline)
            except LedgerError as error:
                if error.code == "UNKNOWN_TOOL":
                    raise LedgerError(_O, NO_RATE_TOOL, _NO_RATE_TOOL_WORDS) from error
                if error.code not in _RESTART:
                    raise
        raise LedgerError(
            _O,
            "LEDGER_CHANGED_START_FROM_FIRST_PAGE",
            "The ledger kept changing while its exchange rates were read "
            f"({MOST_RATE_RESTARTS + 1} tries).",
        )

    def _lists_rates(self) -> bool:
        """这个方法说连接的工具清单里有没有汇率工具。

        清单读不到时算有，让账本自己的答复去说。
        """
        return self._listed_tool(RATE_TOOL) is not None

    def _listed_tool(self, name: str) -> Mapping[str, Any] | _Unlisted | None:
        """这个方法返回连接工具清单里叫 name 的那个；清单里没有就返回 None。

        每次调用都重新读清单。连接这里不列工具（替身，或清单不是列表）就返回 NO_LIST。
        这次读不到清单，返回 NOT_READ。各个调用方自己决定这两种意味着什么。
        """
        listing = getattr(self._link, "tools", None)
        if not callable(listing):
            return _Unlisted.NO_LIST
        try:
            tools = listing()
        except (LedgerLinkError, OSError):
            return _Unlisted.NOT_READ
        if not isinstance(tools, list):
            return _Unlisted.NO_LIST
        return next(
            (tool for tool in tools if isinstance(tool, Mapping) and tool.get("name") == name),
            None,
        )

    def _rate_pages(
        self, arguments: Mapping[str, Any], enough_day: date, deadline: float
    ) -> RateList:
        """这个方法读一轮汇率页，从新到老，读到 enough_day 或最后一页为止。"""
        rows: list[RateRow] = []
        odd = 0
        token: str | None = None
        today: date | None = None
        for page_number in range(1, MOST_RATE_PAGES + 1):
            asked = dict(arguments)
            if token is not None:
                asked["pageToken"] = token
            page = self._timed_answer(RATE_TOOL, asked, deadline)
            today = today or _day_of(page.get("todayDate"))
            listed = page.get("rates")
            if not isinstance(listed, list):
                raise LedgerError(
                    _O, "HAND_ANSWER_UNEXPECTED", "The ledger's answer has no list rates."
                )
            reached = False
            for one in listed:
                row = _rate_row(one)
                if row is None:
                    odd += 1
                    continue
                rows.append(row)
                day = _price_day(row.rate_date)
                reached = reached or (day is not None and day <= enough_day)
            token = _text(page.get("nextPageToken"))
            if token is None or reached:
                return RateList(today=today, rows=tuple(rows), odd=odd)
            if page_number == MOST_RATE_PAGES:
                break
        return RateList(today=today, rows=tuple(rows), odd=odd, more=True)

    def _timed_answer(
        self, name: str, arguments: Mapping[str, Any], deadline: float
    ) -> Mapping[str, Any]:
        """这个方法同 _answer，但只等 deadline 之前剩下的时间。"""
        left = deadline - self._timer()
        if left <= 0:
            raise LedgerError(LedgerErrorKind.TIMED_OUT, "HAND_RATES_TIMED_OUT", _RATES_LATE)
        within = getattr(self._link, "call_within", None)
        try:
            if callable(within):
                answer = within(name, arguments, left)
            else:
                answer = self._link.call(name, arguments)
        except LedgerLinkError as error:
            if error.failure in _LINK_TIMED_OUT:
                raise LedgerError(
                    LedgerErrorKind.TIMED_OUT, "HAND_RATES_TIMED_OUT", _RATES_LATE
                ) from error
            raise _link_failure(error) from error
        if self._timer() > deadline:
            raise LedgerError(LedgerErrorKind.TIMED_OUT, "HAND_RATES_TIMED_OUT", _RATES_LATE)
        content = answer.content
        if answer.kind is AnswerKind.ERROR:
            code = str(content.get("code", "UNEXPECTED_PROGRAM_ERROR"))
            message = _text(content.get("message")) or "The ledger gave no reason."
            raise LedgerError(CALL_FAILURES.get(code, _O), code, message)
        return content

    # --- 提议 ---

    def propose_add(self, trades: tuple[TradeFacts, ...], said: str) -> ProposalResult:
        """这个方法把 trades 发给账本记账，返回每笔的检查结果。

        发日期、精确到分的时间、时区名。只知道哪天的买卖只发日期（样本 propose-add-date-only）。
        有三种买卖不发，各成一个本程序自己的失败检查（HAND_...），别的照发。
        一是秒不是 0 的时间。二是标价的钱不是资产自己的钱，账本要汇率而本程序没问。
        三是没有时区的。
        手续费是 0 就用成交用的那种钱。平台和备注为空发 null。
        一次调用最多 MOST_PER_CALL 笔。
        后面的调用失败而前面的已被收下，已收下的交回，其余成失败检查。
        超时的那笔「可能已经到了账本」（HAND_MAY_HAVE_ARRIVED），绝不重发。

        什么时候出错：trades 为空，抛 ValueError。第一批调用就失败，抛接口的错。
        """
        if not trades:
            raise ValueError("a proposal to record holds at least one trade")
        too_long = self._too_long(said)
        if too_long is not None:
            return ProposalResult(checks=tuple(too_long for _ in trades))
        assets = self._raw_assets()
        checks: list[TradeCheck | None] = []
        sendable: list[tuple[int, dict[str, Any]]] = []
        for index, facts in enumerate(trades):
            written = _written(facts, assets, row=None)
            if isinstance(written, TradeCheck):
                checks.append(written)
            else:
                checks.append(None)
                sendable.append((index, written))
        for start in range(0, len(sendable), MOST_PER_CALL):
            batch = sendable[start : start + MOST_PER_CALL]
            try:
                results = self._added(batch, said)
            except LedgerError as error:
                if start == 0:
                    raise
                # 前一次调用留下了等着的提议：把它们交回，
                # 其余的按失败留下的样子说（68B3 补充 1）。
                for index, _ in sendable[start:]:
                    checks[index] = _after_earlier(error)
                break
            for (index, _), result in zip(batch, results, strict=True):
                checks[index] = _check(result)
        return ProposalResult(checks=tuple(check for check in checks if check is not None))

    def takes_unfinished(self) -> bool:
        """这个方法说账本收不收有空格的牌；读一次连接的工具清单，读不到就答否，且不记下。"""
        if self._unfinished is None:
            read = self._lists_unfinished()
            if read is None:
                # 这次没读到（连接没在跑）：下次再问，从不记下。
                return False
            self._unfinished = read
        return self._unfinished

    def _lists_unfinished(self) -> bool | None:
        """这个方法说连接工具清单里，propose_trade_add 收不收 allowUnfinished。

        清单这里不列工具，答 False；现在问不了，答 None。
        """
        tool = self._listed_tool("propose_trade_add")
        if tool is _Unlisted.NOT_READ:
            return None
        if not isinstance(tool, Mapping):
            return False
        schema = tool.get("inputSchema")
        if not isinstance(schema, Mapping):
            return False
        return "allowUnfinished" in taken_fields(schema).get(TOP, frozenset())

    def propose_cards(self, cards: tuple[TradeCard, ...], said: str) -> ProposalResult:
        """这个方法把牌发给同一个工具，带上 allowUnfinished 和每张牌的标记（fieldMarks）。

        空格发 null，绝不发 0 或空文字。手续费是 0 又不知道用哪种钱，也不给钱。
        账本收下的每张牌，说 readyToSave、missingFields 和 ledgerProblem，读进它的检查结果。
        账本收不收牌，读一次它的工具清单就知道（takes_unfinished）。
        连接这里不列工具，就当它不收（2026-11-26）。

        什么时候出错：cards 为空，抛 ValueError。
        """
        if not cards:
            raise ValueError("a proposal to record holds at least one card")
        too_long = self._too_long(said)
        if too_long is not None:
            return ProposalResult(checks=tuple(too_long for _ in cards))
        assets = self._raw_assets()
        checks: list[TradeCheck | None] = []
        sendable: list[tuple[int, dict[str, Any]]] = []
        for index, card in enumerate(cards):
            written = _card_written(card, assets)
            if isinstance(written, TradeCheck):
                checks.append(written)
            else:
                checks.append(None)
                sendable.append((index, written))
        for start in range(0, len(sendable), MOST_PER_CALL):
            batch = sendable[start : start + MOST_PER_CALL]
            try:
                results = self._added(batch, said, unfinished=True)
            except LedgerError as error:
                if start == 0:
                    raise
                for index, _ in sendable[start:]:
                    checks[index] = _after_earlier(error)
                break
            for (index, _), result in zip(batch, results, strict=True):
                checks[index] = _card_check(result)
        return ProposalResult(checks=tuple(check for check in checks if check is not None))

    def _added(
        self, batch: Sequence[tuple[int, dict[str, Any]]], said: str, *, unfinished: bool = False
    ) -> list[Any]:
        """这个方法把 batch 里的买卖一次发给账本记，返回账本给每笔的结果。

        unfinished 为真时允许有空格的牌。
        """
        arguments = {"trades": [one for _, one in batch], **self._who(said)}
        if unfinished:
            arguments["allowUnfinished"] = True
        results = _list(self._answer("propose_trade_add", arguments), "results")
        if len(results) != len(batch):
            raise LedgerError(
                _O,
                "HAND_ANSWER_UNEXPECTED",
                "The ledger answered for another number of trades.",
            )
        return results

    def propose_update(self, trade_id: str, facts: TradeFacts, said: str) -> ProposalResult:
        """这个方法把 trade_id 那笔换成 facts，发的是改完后的整笔买卖，用写入那边的名字。

        时间没变就不发；平台、备注、汇率照上次列出的抄，除非它们变了。

        什么时候出错：这笔买卖这次没列过，不改，返回 HAND_TRADE_NOT_LISTED 的失败检查。
        """
        too_long = self._too_long(said)
        if too_long is not None:
            return ProposalResult(checks=(too_long,))
        row = self._rows.get(trade_id)
        if row is None:
            return ProposalResult(
                checks=(
                    _refused(
                        "HAND_TRADE_NOT_LISTED",
                        "This trade was not listed in this session, so it was not changed.",
                    ),
                )
            )
        written = _written(facts, self._raw_assets(), row=row)
        if isinstance(written, TradeCheck):
            return ProposalResult(checks=(written,))
        arguments = {"tradeId": trade_id, "trade": written, **self._who(said)}
        return self._one(self._answer("propose_trade_update", arguments))

    def propose_delete(self, trade_id: str, said: str) -> ProposalResult:
        """这个方法发出删掉 trade_id 那笔的提议。"""
        too_long = self._too_long(said)
        if too_long is not None:
            return ProposalResult(checks=(too_long,))
        arguments = {"tradeId": trade_id, **self._who(said)}
        return self._one(self._answer("propose_trade_delete", arguments))

    def proposal_status(self, proposal_id: str) -> ProposalState:
        """这个方法返回提议 proposal_id 现在的状态。

        什么时候出错：账本答了本程序不认识的状态，抛 HAND_STATUS_UNKNOWN，用一句人话说。
        """
        answer = self._answer("get_proposal_status", {"proposalId": proposal_id})
        word = answer.get("status")
        try:
            status = ProposalStatus(word)
        except ValueError:
            raise LedgerError(
                _O,
                "HAND_STATUS_UNKNOWN",
                f"The ledger answered a status this program does not know ({word!r}), so "
                "where this proposal stands cannot be said here: please look at the ledger.",
            ) from None
        saved = status is ProposalStatus.SAVED
        void = status is ProposalStatus.VOID
        return ProposalState(
            proposal_id=proposal_id,
            status=status,
            trade_id=_text(answer.get("tradeId")) if saved else None,
            reason=_text(answer.get("reason")) if void else None,
            message=_text(answer.get("message")) if void else None,
        )

    # --- 内部 ---

    def _too_long(self, said: str) -> TradeCheck | None:
        """这个方法在 said 或模型名字比账本收的长时，返回一个失败检查。"""
        if text_length(said) > SOURCE_TEXT_MOST:
            return _refused(
                "HAND_SAID_TOO_LONG",
                f"What you said is longer than the {SOURCE_TEXT_MOST} characters the ledger "
                "keeps with a proposal, so nothing was sent. Please say it in shorter words.",
            )
        if text_length(self._model) > MODEL_NAME_MOST:
            return _refused(
                "HAND_MODEL_NAME_TOO_LONG",
                f"The model's name is longer than the {MODEL_NAME_MOST} characters the ledger "
                "takes, so nothing was sent.",
            )
        return None

    def _who(self, said: str) -> dict[str, Any]:
        return {"sourceText": said if said.strip() else None, "modelName": self._model}

    def _answer(self, name: str, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        """这个方法返回账本对一次调用的结果；账本拒绝就抛 LedgerError。"""
        try:
            answer = self._link.call(name, arguments)
        except LedgerLinkError as error:
            raise _link_failure(error) from error
        content = answer.content
        if answer.kind is AnswerKind.ERROR:
            code = str(content.get("code", "UNEXPECTED_PROGRAM_ERROR"))
            message = _text(content.get("message")) or "The ledger gave no reason."
            raise LedgerError(CALL_FAILURES.get(code, _O), code, message)
        return content

    def _raw_assets(self) -> list[Mapping[str, Any]]:
        return _list(self._answer("list_assets", {}), "assets")

    def _id_of(self, code: str, assets: Sequence[Mapping[str, Any]]) -> str:
        found = _found(code, assets)
        if isinstance(found, str):
            return found
        raise LedgerError(found[0], found[1], found[2])

    def _listed(self, arguments: Mapping[str, Any]) -> tuple[list[Mapping[str, Any]], bool]:
        """这个方法读完所有页，返回最近的 MOST_TRADES_LISTED 笔（最老的在前），以及有没有更多。"""
        for _ in range(MOST_RESTARTS + 1):
            rows: list[Mapping[str, Any]] = []
            token: str | None = None
            try:
                while True:
                    asked = dict(arguments)
                    if token is not None:
                        asked["pageToken"] = token
                    page = self._answer("list_trades", asked)
                    rows.extend(_list(page, "trades"))
                    token = _text(page.get("nextPageToken"))
                    if token is None or len(rows) > MOST_TRADES_LISTED:
                        break
            except LedgerError as error:
                if error.code in _RESTART:
                    continue
                raise
            cut = len(rows) > MOST_TRADES_LISTED
            kept = list(reversed(rows[:MOST_TRADES_LISTED]))
            for row in kept:
                self._rows[str(row["tradeId"])] = row
            return kept, cut
        raise LedgerError(
            _O,
            "LEDGER_CHANGED_START_FROM_FIRST_PAGE",
            f"The ledger kept changing while its trades were listed ({MOST_RESTARTS} tries).",
        )

    def _one_asset(
        self,
        request: PeriodRequest,
        first: date,
        last: date,
        groups: Sequence[Mapping[str, Any]],
    ) -> PeriodSummary:
        """这个方法算一个资产的汇总：钱在这里逐笔加，盈亏用账本给的那一行。"""
        assert request.asset is not None
        arguments = {
            "startDate": first.isoformat(),
            "endDate": last.isoformat(),
            "assetId": self._id_of(request.asset, self._raw_assets()),
        }
        rows, cut = self._listed(arguments)
        sums: dict[str, _AssetGroup] = {}
        for row in rows:
            if row.get("isDatedAfterToday") is True:
                continue
            group = sums.setdefault(str(row["tradeCurrencyCode"]), _AssetGroup())
            group.add(row, cut=cut)
        for group_row in groups:
            code = str(group_row["currencyCode"])
            for by_asset in _list(group_row, "realizedProfitAndLossByAsset"):
                if by_asset.get("assetCode") == request.asset:
                    sums.setdefault(code, _AssetGroup()).realized = by_asset
        return PeriodSummary(
            request=request,
            by_currency=tuple(sums[code].totals(code, request.asset) for code in sorted(sums)),
        )

    def _one(self, answer: Mapping[str, Any]) -> ProposalResult:
        results = _list(answer, "results")
        return ProposalResult(checks=tuple(_check(result) for result in results))


# --- 把账本的答复翻成本程序的形状 ---


def _list(answer: Mapping[str, Any], name: str) -> list[Mapping[str, Any]]:
    found = answer.get(name)
    if not isinstance(found, list) or not all(isinstance(one, Mapping) for one in found):
        raise LedgerError(_O, "HAND_ANSWER_UNEXPECTED", f"The ledger's answer has no list {name}.")
    return found


def _is_cash(row: Mapping[str, Any]) -> bool:
    return _KINDS.get(str(row.get("assetKind"))) is AssetKind.CASH


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _decimal(value: object) -> Decimal:
    try:
        return Decimal(str(value))
    except InvalidOperation:
        raise LedgerError(
            _O, "HAND_ANSWER_UNEXPECTED", f"The ledger gave {value!r} where a number was due."
        ) from None


def _reasons(value: object, fallback: str) -> str:
    if isinstance(value, list):
        said = [one for one in value if isinstance(one, str) and one.strip()]
        if said:
            return "; ".join(said)
    if isinstance(value, str) and value.strip():
        return value
    return fallback


def _money(code: str, value: object, reasons: object, fallback: str = _NOT_ADDED) -> Figure:
    if value is None:
        return NotWorkedOut(reason=_reasons(reasons, fallback))
    return MoneyAmount(currency=code, amount=_decimal(value))


def _cash(answer: Mapping[str, Any]) -> CashBalances:
    """这个函数把账本交回的现金余额读成本程序的形状，每个余额带它自己的钱。"""
    try:
        day = date.fromisoformat(str(answer.get("todayDate")))
        rows = tuple(
            CashBalance(
                code=str(row["currencyCode"]),
                name=str(row["currencyName"]),
                balance=_decimal(row["balance"]),
            )
            for row in _list(answer, "balances")
        )
        return CashBalances(day=day, balances=rows)
    except (KeyError, ValueError, TypeError) as error:
        raise LedgerError(
            _O, "HAND_ANSWER_UNEXPECTED", f"The ledger's cash balances are not as due: {error}"
        ) from None


def _asset(row: Mapping[str, Any]) -> Asset:
    return Asset(
        id=str(row["assetId"]),
        code=str(row["assetCode"]),
        name=str(row["assetName"]),
        kind=_KINDS.get(str(row["assetKind"]), AssetKind.CRYPTO),
        pricing=Pricing.CAN_PRICE
        if row.get("canBeTradeCurrency") is True
        else Pricing.CANNOT_PRICE,
        price_currency=_text(row.get("priceCurrencyCode")),
    )


def _moment(row: Mapping[str, Any]) -> tuple[datetime, bool, str | None]:
    """这个函数返回一笔列出的买卖发生的时刻、是不是只知道日期、以及时区名。"""
    written = str(row["occurredAt"])
    zone = _text(row.get("occurredTimeZone"))
    if row.get("timePrecision") == "day" or len(written) == len("2026-11-14"):
        day = date.fromisoformat(written[:10])
        start = datetime(day.year, day.month, day.day)
        tz = _zone(zone)
        midnight = (
            start.replace(tzinfo=tz) if tz is not None else start.replace(tzinfo=timezone.utc)
        )
        # 那个时区在那天开头的偏移，固定下来。
        offset = midnight.utcoffset()
        assert offset is not None
        return start.replace(tzinfo=timezone(offset)), True, zone
    return datetime.fromisoformat(written), False, zone


def _zone(name: str | None) -> ZoneInfo | None:
    if name is None:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def _words(row: Mapping[str, Any]) -> str | None:
    """这个函数返回买卖记下时用户的原话；账本自己的机器文字不算，返回 None。"""
    words = _text(row.get("rawText"))
    if words is None or words.startswith(WORDS_NOT_THE_USERS):
        return None
    return words


def _trade(row: Mapping[str, Any]) -> LedgerTrade:
    occurred, date_only, zone = _moment(row)
    side = Side(str(row["side"]))
    rate = row.get("costRate")
    facts = TradeFacts(
        occurred=occurred,
        side=side,
        asset=str(row["assetCode"]),
        quantity=_decimal(row["quantity"]),
        price=_decimal(row["price"]),
        total=_decimal(row["tradeAmount"]),
        quote=str(row["tradeCurrencyCode"]),
        fee=_decimal(row["fee"]),
        fee_asset=str(row["feeAssetCode"]),
        platform=_text(row.get("platform")) or "",
        note=_text(row.get("note")) or "",
        raw_text=_words(row),
        zone=zone,
        date_only=date_only,
        cost_rate=_decimal(rate) if rate is not None else None,
    )
    realized: Figure | None = None
    unreliable: str | None = None
    if side is Side.SELL:
        value = row.get("realizedProfitAndLoss")
        reason = _text(row.get("realizedProfitAndLossUnreliableReason"))
        if value is None:
            realized = NotWorkedOut(reason=reason or _NO_PROFIT_GIVEN)
        else:
            code = _text(row.get("realizedProfitAndLossCurrencyCode")) or facts.quote
            realized = MoneyAmount(currency=code, amount=_decimal(value))
            if row.get("realizedProfitAndLossIsReliable") is False:
                unreliable = reason or "The ledger marks this figure as not exact."
    return LedgerTrade(
        id=str(row["tradeId"]),
        facts=facts,
        realized=realized,
        realized_unreliable=unreliable,
        dated_after_today=row.get("isDatedAfterToday") is True,
    )


def _fees(rows: Iterable[Mapping[str, Any]]) -> tuple[MoneyAmount, ...]:
    added: dict[str, Decimal] = {}
    for row in rows:
        code = str(row["feeAssetCode"])
        added[code] = added.get(code, Decimal(0)) + _decimal(row["amount"])
    return tuple(MoneyAmount(currency=code, amount=added[code]) for code in sorted(added))


def _totals(group: Mapping[str, Any]) -> CurrencyTotals:
    code = str(group["currencyCode"])
    missing = group.get("realizedProfitAndLossMissingReasons")
    return CurrencyTotals(
        currency=code,
        buy_count=int(group["buyCount"]),
        sell_count=int(group["sellCount"]),
        spent=_money(code, group.get("buyTotalSpent"), group.get("buyTotalSpentMissingReasons")),
        received=_money(
            code, group.get("sellTotalReceived"), group.get("sellTotalReceivedMissingReasons")
        ),
        fees=_fees(_list(group, "feesPaid")),
        realized=_money(code, group.get("realizedProfitAndLoss"), missing),
        realized_from_sells=_money(code, group.get("realizedProfitAndLossFromSells"), missing),
        realized_from_transfers=_money(
            code, group.get("realizedProfitAndLossFromAssetTransfers"), missing
        ),
        by_asset=tuple(
            AssetRealized(
                asset=str(row["assetCode"]),
                realized=MoneyAmount(currency=code, amount=_decimal(row["realizedProfitAndLoss"])),
                unreliable=None
                if row.get("isReliable") is not False
                else _text(row.get("unreliableReason")) or "The ledger marks this as not exact.",
            )
            for row in _list(group, "realizedProfitAndLossByAsset")
        ),
    )


class _AssetGroup:
    """这个类是一个资产在一种钱里的所有买卖，在这里加起来。

    因为账本的汇总缩不到一个资产。
    """

    def __init__(self) -> None:
        self.buys = 0
        self.sells = 0
        self.spent: Decimal | str = Decimal(0)
        self.received: Decimal | str = Decimal(0)
        self.fees: list[Mapping[str, Any]] = []
        self.realized: Mapping[str, Any] | None = None

    def add(self, row: Mapping[str, Any], *, cut: bool) -> None:
        moved = row.get("cashSpentOrReceived")
        why = _text(row.get("cashSpentOrReceivedMissingReason")) or _NOT_ADDED
        if cut:
            why = _TOO_MANY
        buy = row.get("side") == "buy"
        if buy:
            self.buys += 1
        else:
            self.sells += 1
        current = self.spent if buy else self.received
        if isinstance(current, Decimal):
            current = why if moved is None or cut else current + _decimal(moved)
        if buy:
            self.spent = current
        else:
            self.received = current
        self.fees.append({"feeAssetCode": row["feeAssetCode"], "amount": row["fee"]})

    def totals(self, code: str, asset: str) -> CurrencyTotals:
        def figure(value: Decimal | str) -> Figure:
            if isinstance(value, Decimal):
                return MoneyAmount(currency=code, amount=value)
            return NotWorkedOut(reason=value)

        zero = MoneyAmount(currency=code, amount=Decimal(0))
        rows: tuple[AssetRealized, ...] = ()
        realized: Figure = zero
        from_sells: Figure = zero
        transfers: Figure = zero
        if self.realized is not None:
            realized = MoneyAmount(
                currency=code, amount=_decimal(self.realized["realizedProfitAndLoss"])
            )
            from_sells = NotWorkedOut(reason=_NOT_SPLIT)
            transfers = NotWorkedOut(reason=_NOT_SPLIT)
            unreliable = None
            if self.realized.get("isReliable") is False:
                unreliable = _text(self.realized.get("unreliableReason")) or "Not exact."
            rows = (AssetRealized(asset=asset, realized=realized, unreliable=unreliable),)
        return CurrencyTotals(
            currency=code,
            buy_count=self.buys,
            sell_count=self.sells,
            spent=figure(self.spent),
            received=figure(self.received),
            fees=_fees(self.fees),
            realized=realized,
            realized_from_sells=from_sells,
            realized_from_transfers=transfers,
            by_asset=rows,
        )


def _position(row: Mapping[str, Any]) -> Position:
    code = str(row["valueCurrencyCode"])
    return Position(
        asset=str(row["assetCode"]),
        currency=code,
        quantity=_decimal(row["quantity"]),
        cost=MoneyAmount(currency=code, amount=_decimal(row["remainingCost"])),
        cost_unreliable=None if row.get("costIsReliable") is not False else _COST_NOT_EXACT,
        unrealized=_money(
            code,
            row.get("unrealizedProfitAndLoss"),
            row.get("unrealizedProfitAndLossMissingReasons"),
            "The ledger gave no profit or loss on paper.",
        ),
    )


def _market_price(
    row: Mapping[str, Any], codes: Mapping[str, str], shared: set[str]
) -> MarketPrice | None:
    """这个函数返回一个持仓的资产的市场价，按账本的资产编号找；没有就返回 None。

    两个资产共用一个代码，就不给：不替用户挑（2026-11-25 定）。
    """
    price = row.get("marketPrice")
    if not isinstance(price, Mapping):
        return None
    code = codes.get(str(row.get("assetId")))
    money = _text(price.get("priceCurrencyCode"))
    if code is None or code in shared or money is None:
        return None
    try:
        amount = _decimal(price.get("price"))
    except LedgerError:
        return None
    if not amount.is_finite():
        # NaN 或 Infinity 不是能比较的价格，当没有。
        return None
    return MarketPrice(
        asset=code,
        price=MoneyAmount(currency=money, amount=amount),
        day=_price_day(price.get("priceDate")),
    )


def _rate_row(value: object) -> RateRow | None:
    """这个函数把账本的一行汇率读成文字字段；缺了某个字段就返回 None。"""
    if not isinstance(value, Mapping):
        return None
    texts = [value.get(name) for name in _RATE_TEXT]
    if not all(isinstance(text, str) for text in texts):
        return None
    online = value.get("onlineSourceId")
    if online is not None and not isinstance(online, str):
        return None
    base_id, base_code, quote_id, quote_code, rate, rate_date, source = (str(t) for t in texts)
    return RateRow(
        base_id=base_id,
        base_code=base_code,
        quote_id=quote_id,
        quote_code=quote_code,
        rate=rate,
        rate_date=rate_date,
        source=source,
        online_source=online,
    )


def _day_of(value: object) -> date | None:
    """这个函数把账本写成 YYYY-MM-DD 的日子读出来；不是就返回 None。"""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _price_day(value: object) -> date | None:
    """这个函数读出市场价的日子，可能写成日期也可能写成时刻；读不出就返回 None。"""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _check(result: Mapping[str, Any]) -> TradeCheck:
    if result.get("ok") is True:
        return TradeCheck(outcome=CheckOutcome.PASSED, proposal_id=str(result["proposalId"]))
    error = result.get("error")
    error = error if isinstance(error, Mapping) else {}
    code = _text(error.get("code")) or "UNEXPECTED_PROGRAM_ERROR"
    message = _text(error.get("message")) or "The ledger gave no reason."
    return _refused(code, message)


def _card_check(result: Mapping[str, Any]) -> TradeCheck:
    """这个函数读一张牌的结果。

    收下的话带能不能存、哪几格是空的、已给的几格账本发现了什么。被拒就同普通买卖。
    """
    if result.get("ok") is not True:
        return _check(result)
    ready = result.get("readyToSave")
    if not isinstance(ready, bool):
        return TradeCheck(outcome=CheckOutcome.PASSED, proposal_id=str(result["proposalId"]))
    missing = result.get("missingFields")
    named = tuple(str(name) for name in missing) if isinstance(missing, list) else ()
    return TradeCheck(
        outcome=CheckOutcome.PASSED,
        proposal_id=str(result["proposalId"]),
        ready=ready and not named,
        missing=named,
        problem=_ledger_problem(result.get("ledgerProblem")),
    )


def _ledger_problem(value: object) -> LedgerProblem | None:
    """这个函数把账本对一张牌已给的几格的发现，原样读出来；没有就返回 None。"""
    if not isinstance(value, Mapping):
        return None
    return LedgerProblem(
        code=_text(value.get("code")) or "UNEXPECTED_PROGRAM_ERROR",
        message=_text(value.get("message")) or "The ledger gave no reason.",
        category=_text(value.get("category")),
        field=_text(value.get("field")),
    )


def _after_earlier(error: LedgerError) -> TradeCheck:
    """这个函数给一个后面调用里失败的买卖定检查结果，这时前面调用的买卖在等着。"""
    if error.kind is LedgerErrorKind.TIMED_OUT:
        return _refused(
            "HAND_MAY_HAVE_ARRIVED",
            "The ledger did not answer in time for this trade, so it may already have "
            "reached the ledger: please look at the ledger's pending list. It was not "
            "sent again.",
        )
    return _refused(error.code, f"It was not sent: {error.message}")


def _refused(code: str, message: str) -> TradeCheck:
    return TradeCheck(outcome=CheckOutcome.FAILED, code=code, message=message)


def _link_failure(error: LedgerLinkError) -> LedgerError:
    if error.failure in _LINK_TIMED_OUT:
        kind = LedgerErrorKind.TIMED_OUT
    elif error.failure in _LINK_ODD:
        kind = _O
    else:
        kind = _U
    return LedgerError(kind, f"LINK_{error.failure.name}", str(error))


def _days(first: date | None, last: date | None) -> dict[str, Any]:
    days: dict[str, Any] = {}
    if first is not None:
        days["startDate"] = first.isoformat()
    if last is not None:
        days["endDate"] = last.isoformat()
    return days


# --- 把本程序的买卖翻成账本写入那边的形状 ---


def _found(
    code: str, assets: Sequence[Mapping[str, Any]]
) -> str | tuple[LedgerErrorKind, str, str]:
    """这个函数返回资产 code 的编号；找不到，或有两个资产共用它，就返回失败三元组。"""
    matching = [row for row in assets if row.get("assetCode") == code]
    if len(matching) == 1:
        return str(matching[0]["assetId"])
    if not matching:
        return (
            LedgerErrorKind.UNKNOWN_ASSET,
            "ASSET_NOT_FOUND",
            f"The ledger has no asset {code}.",
        )
    (shared,) = (same for same in same_codes([_asset(row) for row in assets]) if same.code == code)
    return (_O, "HAND_SAME_CODE", same_code_words(shared))


def _written(
    facts: TradeFacts, assets: Sequence[Mapping[str, Any]], *, row: Mapping[str, Any] | None
) -> dict[str, Any] | TradeCheck:
    """这个函数把 facts 换成写入那边的名字，或者返回本程序自己不发它的理由。

    row 是改的时候上次列出的那笔：它的编号、时间、平台、备注、汇率，
    facts 没改的地方就沿用。

    什么时候出错：下面几种都返回失败检查。
    资产找不到，或共用代码。标价的钱不是资产自己的钱，又没有汇率。
    时间有秒，没有账本认识的时区，或偏移和那个时区当时的不一样。
    """
    ids: dict[str, str] = {}
    # 每个要写的编号、它代表的代码，以及列出的买卖把两者放在哪。
    for name, code, listed_code, listed_id in (
        ("assetId", facts.asset, "assetCode", "assetId"),
        ("quoteAssetId", facts.quote, "tradeCurrencyCode", "tradeCurrencyAssetId"),
        (
            "feeAssetId",
            fee_money(facts.fee, facts.quote, lambda: facts.fee_asset),
            "feeAssetCode",
            "feeAssetId",
        ),
    ):
        if row is not None and row.get(listed_code) == code:
            ids[name] = str(row[listed_id])
            continue
        found = _found(code, assets)
        if not isinstance(found, str):
            return _refused(found[1], found[2])
        ids[name] = found
    own = next((asset for asset in assets if str(asset.get("assetId")) == ids["assetId"]), None)
    own_money = _text(own.get("priceCurrencyAssetId")) if own is not None else None
    rate = facts.cost_rate
    if row is not None and _same_rate(row, rate):
        rate_text = row.get("costRate")
    else:
        rate_text = format(rate, "f") if rate is not None else None
    if own_money is not None and own_money != ids["quoteAssetId"] and rate_text is None:
        return _refused(
            "HAND_NEEDS_COST_RATE",
            f"{facts.asset} is priced in another money than {facts.quote}; the ledger needs the "
            "rate between the two, which this program does not ask for yet, so it was not sent.",
        )
    written: dict[str, Any] = {
        "type": facts.side.value,
        "assetId": ids["assetId"],
        "quantity": format(facts.quantity, "f"),
        "price": format(facts.price, "f"),
        "totalValue": format(facts.total, "f"),
        "quoteAssetId": ids["quoteAssetId"],
        "fee": format(facts.fee, "f"),
        "feeAssetId": ids["feeAssetId"],
        "costRate": rate_text,
        "platform": _kept_text(facts.platform, row, "platform"),
        "note": _kept_text(facts.note, row, "note"),
    }
    if row is not None and _same_time(facts, row):
        return written
    time = _time(facts)
    if isinstance(time, TradeCheck):
        return time
    written.update(time)
    return written


def _card_written(
    card: TradeCard, assets: Sequence[Mapping[str, Any]]
) -> dict[str, Any] | TradeCheck:
    """这个函数把 card 换成写入那边的名字，空格写 null，或者返回本程序自己不发它的理由。

    手续费是 0 就用成交用的钱，那格空着就没有钱。标记原样发，由账本去查。
    只知道哪一天的牌发日期；没有日期就什么时间也不发。
    """
    ids: dict[str, str | None] = {}
    fee_code = fee_money(card.fee, card.quote, lambda: card.fee_asset)
    for name, code in (
        ("assetId", card.asset),
        ("quoteAssetId", card.quote),
        ("feeAssetId", fee_code),
    ):
        if code is None:
            ids[name] = None
            continue
        found = _found(code, assets)
        if not isinstance(found, str):
            return _refused(found[1], found[2])
        ids[name] = found
    own = next((asset for asset in assets if str(asset.get("assetId")) == ids["assetId"]), None)
    own_money = _text(own.get("priceCurrencyAssetId")) if own is not None else None
    rate = card.cost_rate
    quote_id = ids["quoteAssetId"]
    if own_money is not None and quote_id is not None and own_money != quote_id and rate is None:
        return _refused(
            "HAND_NEEDS_COST_RATE",
            f"{card.asset} is priced in another money than {card.quote}; the ledger needs the "
            "rate between the two, which this program does not ask for yet, so it was not sent.",
        )
    written: dict[str, Any] = {
        "type": card.side.value,
        "assetId": ids["assetId"],
        "quantity": _figure(card.quantity),
        "price": _figure(card.price),
        "totalValue": _figure(card.total),
        "quoteAssetId": quote_id,
        "fee": _figure(card.fee),
        "feeAssetId": ids["feeAssetId"],
        "costRate": format(rate, "f") if rate is not None else None,
        "platform": _kept_text(card.platform, None, "platform"),
        "note": _kept_text(card.note, None, "note"),
    }
    if card.marks:
        written["fieldMarks"] = [mark.as_dict() for mark in card.marks]
    if card.occurred is None:
        return written
    facts = card.facts
    time = _time(facts) if facts is not None else _card_time(card)
    if isinstance(time, TradeCheck):
        return time
    written.update(time)
    return written


def _figure(value: Decimal | None) -> str | None:
    """这个函数把数写成账本收的十进制文字；空的就返回 None（也就是 null）。"""
    return format(value, "f") if value is not None else None


def _card_time(card: TradeCard) -> dict[str, Any] | TradeCheck:
    """这个函数给其他格还空着的牌，按整笔买卖发时间的办法（_time）发它的时间。"""
    assert card.occurred is not None
    stand_in = TradeFacts(
        occurred=card.occurred,
        side=card.side,
        asset=card.asset,
        quantity=Decimal(1),
        price=Decimal(1),
        total=Decimal(1),
        quote=card.asset,
        fee=Decimal(0),
        fee_asset=card.asset,
        platform="",
        note="",
        raw_text=None,
        zone=card.zone,
        date_only=card.date_only,
        cost_rate=None,
    )
    return _time(stand_in)


def _same_rate(row: Mapping[str, Any], rate: Decimal | None) -> bool:
    listed = row.get("costRate")
    if listed is None:
        return rate is None
    return rate is not None and _decimal(listed) == rate


def _kept_text(now: str, row: Mapping[str, Any] | None, name: str) -> str | None:
    """这个函数返回要写的平台或备注：没改就用上次列出的，空的写 null。"""
    if row is not None and now == (_text(row.get(name)) or ""):
        return row.get(name) if isinstance(row.get(name), str) else None
    return now if now.strip() else None


def _same_time(facts: TradeFacts, row: Mapping[str, Any]) -> bool:
    occurred, date_only, zone = _moment(row)
    return (facts.occurred, facts.date_only, facts.zone) == (occurred, date_only, zone)


def _time(facts: TradeFacts) -> dict[str, Any] | TradeCheck:
    """这个函数返回日期、精确到分的时间和时区名；只知道哪一天的买卖只返回日期。

    什么时候出错：时间有秒，返回 HAND_TIME_HAS_SECONDS。
    没有账本认识的时区，或偏移和那个时区当时的不一样，返回 HAND_NO_TIME_ZONE。
    """
    if facts.date_only:
        # 只发日期：没说时间，账本就不收时间和时区。
        return {"occurredDate": facts.occurred.date().isoformat()}
    moment = facts.occurred
    if moment.second or moment.microsecond:
        return _refused(
            "HAND_TIME_HAS_SECONDS",
            "The ledger takes a time to the minute; this one has seconds, so it was not sent.",
        )
    if facts.zone is None or _zone(facts.zone) is None:
        return _refused(
            "HAND_NO_TIME_ZONE",
            "The time has no time zone the ledger knows, so it was not sent.",
        )
    local = moment.astimezone(ZoneInfo(facts.zone))
    if local.utcoffset() != moment.utcoffset():
        return _refused(
            "HAND_NO_TIME_ZONE",
            f"The time's offset is not that of {facts.zone} then, so it was not sent.",
        )
    return {
        "occurredDate": local.date().isoformat(),
        "occurredTime": local.strftime("%H:%M"),
        "occurredTimeZone": facts.zone,
    }
