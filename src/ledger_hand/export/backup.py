"""这个文件把存下的买卖写成账本备份文件的文字，也就是导出 JSON。

export_backup 收要导出的买卖、币表、导出的时刻，以及本程序的名字和版本。
它返回文件的整段文字，或者列出所有写不成的原因的 ExportRefused。它不写文件。

文件是账本自己的备份格式，只装传进来的这些买卖：
- 外层五个字段，按账本的顺序：备份格式版本，程序名和版本。
  然后是导出时刻，账本数据版本，账本数据。
- 账本数据先重复一次版本号，再是六个列表。assets 给每个用到的币一张币卡。
  trades 按发生的先后放买卖，其余四个列表是空的。
同样的买卖不管什么顺序，只要别的都相同，文字就一字节不差。
排版和账本自己的备份一样：缩进两个空格，各种文字原样写，末尾换行。
这个文件不再检查买卖本身对不对，那在变成记录之前就查过了。
"""

from __future__ import annotations

import enum
import json
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from ledger_hand.core.coins import CoinTable
from ledger_hand.core.ledger_limits import (
    APP_VERSION_MAX_LENGTH,
    ID_MAX_LENGTH,
    MAX_COINS_PER_FILE,
    MAX_FILE_BYTES,
    MAX_TRADES_PER_FILE,
    QUOTE_CURRENCY,
    text_length,
    trim,
)
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.zones import zone_named
from ledger_hand.export.coin_card import coin_card, coin_card_id
from ledger_hand.export.moments import write_moment
from ledger_hand.export.trade_entry import trade_entry

# 本程序写的账本格式版本。改任何一个就是新格式，要带一份新的黄金样例。
BACKUP_FORMAT_VERSION = 3
LEDGER_SCHEMA_VERSION = 5

_ONE_MINUTE = timedelta(minutes=1)

# 这是 UTF-16 里成对字符的半边。Python 字符串里一整对算一个字符，所以半边只会单独出现。
_SURROGATE_HALF = re.compile("[\ud800-\udfff]")


class ExportProblem(enum.Enum):
    """这个枚举列出一批买卖写不成文件的各种原因，拒绝时一次全说出来，什么也不写。

    每个值就是对外说的那句话。限额（笔数、币数、字节数）是账本的，ExportLimits 只能调低。
    用别的钱标价的买卖会被拒并点名，不会冒充 USDT 写进去。
    草稿检查用内置资产表时造不出这种买卖，所以这是一道保险。
    时间偏移不是整分钟（1970 年前有的时区这样）也是保险：草稿检查已经拒了一次。
    买卖的日期（按它自己时区的日期）晚于传进来的今天，账本也会拒，所以这里先拒。
    """

    NO_TRADES = "there is no trade to export"
    ID_EMPTY_OR_PADDED = "an identifier is empty or has whitespace at either end"
    ID_TOO_LONG = "an identifier is longer than the ledger allows"
    ID_USED_TWICE = "an identifier is used twice, by two trades or by a trade and a coin"
    COIN_NOT_IN_TABLE = "a trade names a coin the coin table does not hold"
    NOT_PRICED_IN_USDT = "a trade is priced in a money other than USDT, which the file cannot hold"
    OFFSET_NOT_WHOLE_MINUTES = (
        "a trade's time has an offset from UTC that is not a whole number of minutes"
    )
    DATED_AFTER_TODAY = "a trade's date, in its own time zone, is after today"
    TOO_MANY_COINS = "the trades use more coins than one ledger file may hold"
    TOO_MANY_TRADES = "there are more trades than one ledger file may hold"
    FILE_TOO_LARGE = "the file would be larger than the ledger reads"


@dataclass(frozen=True)
class ExportIssue:
    """这个类是拒绝的一条原因。

    subject 是相关的编号或币符号；碰到限额时是查到的数；一笔买卖都没有时为空。
    """

    problem: ExportProblem
    subject: str


@dataclass(frozen=True)
class ExportRefused:
    """这个类说什么都没导出，列出查到的每条原因，按 ExportProblem 的顺序排。"""

    issues: tuple[ExportIssue, ...]


@dataclass(frozen=True, kw_only=True)
class ExportLimits:
    """这个类是一个文件最多装多少：币数、笔数、字节数，每个只能调低，不能高过账本的。"""

    max_coins: int = MAX_COINS_PER_FILE
    max_trades: int = MAX_TRADES_PER_FILE
    max_bytes: int = MAX_FILE_BYTES

    def __post_init__(self) -> None:
        """这个方法检查三个限额都是 1 到账本上限之间的整数，不是就抛 ValueError。"""
        for name, ceiling in (
            ("max_coins", MAX_COINS_PER_FILE),
            ("max_trades", MAX_TRADES_PER_FILE),
            ("max_bytes", MAX_FILE_BYTES),
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= ceiling:
                raise ValueError(f"{name} must be a whole number from 1 to {ceiling}")


LEDGER_LIMITS = ExportLimits()


def export_backup(
    trades: Iterable[StoredTrade],
    coins: CoinTable,
    *,
    exported_at: datetime,
    today: date,
    app_name: str,
    app_version: str,
    limits: ExportLimits = LEDGER_LIMITS,
) -> str | ExportRefused:
    """这个函数返回装着 trades 的备份文件文字；写不成就返回原因。

    举例：程序叫 ledger-hand、版本 0.1.0，文件里 appVersion 就写成 ledger-hand-0.1.0。
    买卖先后：到分钟或秒的按那一刻排，只到日的按它自己时区那天的零点排。
    同一刻的按编号排。

    coins 要含买卖用到的每个币，包括用户确认过的。trades 可以是生成器，只读一遍。
    today 是调用方传来的本机日期，买卖的日期晚于它就不导出。

    什么时候出错：exported_at 没有时区偏移，或名字、版本账本会拒，抛 ValueError。
    today 不是纯日期（datetime 也不行），抛 TypeError。
    ExportProblem 里列的原因，一次全查出来，返回 ExportRefused。
    字节数要写完才知道，所以别的原因都没有时才查。
    """
    if isinstance(today, datetime) or not isinstance(today, date):
        raise TypeError(f"today must be a date, not {type(today).__name__}")
    app = _app_text(app_name, app_version)
    moment = write_moment(exported_at)
    # 先读成元组：生成器空了也看着像非空，而且下面几遍检查第一遍就用光了。
    trades = tuple(trades)
    if not trades:
        return ExportRefused((ExportIssue(ExportProblem.NO_TRADES, ""),))
    issues: list[ExportIssue] = []
    symbols = _coins_used(trades)
    cards = _coin_cards(symbols, coins, issues)
    _check_quotes(trades, issues)
    _check_identifiers(trades, symbols, issues)
    _check_offsets(trades, issues)
    _check_dates(trades, today, issues)
    _check_counts(len(trades), len(symbols), limits, issues)
    if issues:
        return _refusal(issues)
    document = {
        "backupFormatVersion": BACKUP_FORMAT_VERSION,
        "appVersion": app,
        "exportedAt": moment,
        "ledgerSchemaVersion": LEDGER_SCHEMA_VERSION,
        "ledgerData": {
            "schemaVersion": LEDGER_SCHEMA_VERSION,
            "assets": cards,
            "trades": [trade_entry(trade) for trade in sorted(trades, key=_order)],
            "cashEvents": [],
            "assetTransfers": [],
            "priceSnapshots": [],
            "feeRules": [],
        },
    }
    text = _as_text(document)
    size = len(text.encode("utf-8"))
    if size > limits.max_bytes:
        return ExportRefused((ExportIssue(ExportProblem.FILE_TOO_LARGE, str(size)),))
    return text


def _app_text(name: str, version: str) -> str:
    """这个函数把程序名和版本用连字符拼成一段文字。

    举例：名字 ledger-hand、版本 0.1.0 → 答 ledger-hand-0.1.0。
    """
    for part in (name, version):
        if not part or trim(part) != part:
            raise ValueError(f"the program's name and version must be trimmed text, not {part!r}")
    text = f"{name}-{version}"
    if text_length(text) > APP_VERSION_MAX_LENGTH:
        raise ValueError(f"{text!r} is longer than the ledger allows")
    return text


def _coins_used(trades: Sequence[StoredTrade]) -> list[str]:
    """这个函数返回交易的币和非 USDT 手续费币的符号，按符号排好。"""
    used = {trade.record.coin for trade in trades}
    used |= {trade.record.fee_coin for trade in trades if trade.record.fee_coin != QUOTE_CURRENCY}
    return sorted(used)


def _coin_cards(
    symbols: Sequence[str], coins: CoinTable, issues: list[ExportIssue]
) -> list[dict[str, object]]:
    cards = []
    for symbol in symbols:
        coin = coins.find(symbol)
        if coin is None or coin.symbol != symbol:
            issues.append(ExportIssue(ExportProblem.COIN_NOT_IN_TABLE, symbol))
        else:
            cards.append(coin_card(coin))
    return cards


def _check_identifiers(
    trades: Sequence[StoredTrade], symbols: Sequence[str], issues: list[ExportIssue]
) -> None:
    # 编号按账本的方式比，也就是 UTF-16 码元。
    # 一个字符的一张脸，和拆成两半的同一张脸，这里算两段文字。
    # 账本里它们是同一个编号。
    counts = Counter(_as_the_ledger_sees_it(trade.id) for trade in trades)
    card_ids = {_as_the_ledger_sees_it(coin_card_id(symbol)) for symbol in symbols}
    for identifier in sorted({trade.id for trade in trades}):
        seen = _as_the_ledger_sees_it(identifier)
        if not identifier or trim(identifier) != identifier:
            issues.append(ExportIssue(ExportProblem.ID_EMPTY_OR_PADDED, identifier))
        if text_length(identifier) > ID_MAX_LENGTH:
            issues.append(ExportIssue(ExportProblem.ID_TOO_LONG, identifier))
        if counts[seen] > 1 or seen in card_ids:
            issues.append(ExportIssue(ExportProblem.ID_USED_TWICE, identifier))


def _as_the_ledger_sees_it(text: str) -> bytes:
    """这个函数把 text 换成 UTF-16 码元，因为账本就是这样存和比较文字的。"""
    return text.encode("utf-16-le", "surrogatepass")


def _check_quotes(trades: Sequence[StoredTrade], issues: list[ExportIssue]) -> None:
    for trade in trades:
        if trade.record.quote != QUOTE_CURRENCY:
            issues.append(ExportIssue(ExportProblem.NOT_PRICED_IN_USDT, trade.id))


def _check_offsets(trades: Sequence[StoredTrade], issues: list[ExportIssue]) -> None:
    for trade in trades:
        value = trade.record.occurred.value
        offset = value.utcoffset() if isinstance(value, datetime) else None
        if offset is not None and offset % _ONE_MINUTE:
            issues.append(ExportIssue(ExportProblem.OFFSET_NOT_WHOLE_MINUTES, trade.id))


def _check_dates(trades: Sequence[StoredTrade], today: date, issues: list[ExportIssue]) -> None:
    for trade in trades:
        if trade.record.occurred.calendar_date > today:
            issues.append(ExportIssue(ExportProblem.DATED_AFTER_TODAY, trade.id))


def _check_counts(trades: int, coins: int, limits: ExportLimits, issues: list[ExportIssue]) -> None:
    if coins > limits.max_coins:
        issues.append(ExportIssue(ExportProblem.TOO_MANY_COINS, str(coins)))
    if trades > limits.max_trades:
        issues.append(ExportIssue(ExportProblem.TOO_MANY_TRADES, str(trades)))


def _refusal(issues: list[ExportIssue]) -> ExportRefused:
    rank = {problem: place for place, problem in enumerate(ExportProblem)}
    ordered = sorted(issues, key=lambda issue: (rank[issue.problem], issue.subject))
    return ExportRefused(tuple(ordered))


def _order(trade: StoredTrade) -> tuple[timedelta, str]:
    """这个函数给买卖排先后：先看发生的时刻，再看编号。

    时刻算成「离最早时刻有多久」的一段时间，用墙上的钟和偏移算，不换成 UTC。
    为什么：东边 0001 年 1 月 1 日开头、西边 9999 年 12 月 31 日末尾，
    换成 UTC 会超出 datetime 的年份范围，一段时间放得下。
    """
    occurred = trade.record.occurred
    value = occurred.value
    if isinstance(value, datetime):
        wall = value.replace(tzinfo=None)
        offset = value.utcoffset()
    else:
        wall = datetime.combine(value, time())
        offset = zone_named(occurred.time_zone).utcoffset(wall)
    return wall - datetime.min - (offset or timedelta(0)), trade.id


def _as_text(document: dict[str, object]) -> str:
    text = json.dumps(document, ensure_ascii=False, indent=2)
    return _SURROGATE_HALF.sub(lambda found: f"\\u{ord(found.group()):04x}", text) + "\n"
