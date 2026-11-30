"""这个文件列出账本那一档要检查的样例：每份样例文件、各自应得的结果、导出的上限。

账本那一档的脚本读这里的清单去检查，这里只写要查什么，不动手查。
样例多由编出来的买卖直接导出；有一份是先存进临时的小账、再走导出流程写出来的。
小账是手自己存在本机的那份买卖记录。
另有两份去掉时区库有差的几笔后严格判；有一份故意提前一天判，看账本确实用了给它的「今天」。
它存在是为了让「导出放行的文件，账本在同一天也收下」这条约定有一张写明的清单。
大样例和超限输入只在这一档真跑时才造。
"""

from __future__ import annotations

import enum
import json
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from ledger_hand.core.book import ConfirmedCoin, PassageSave
from ledger_hand.core.coins import BUILT_IN_TABLE, CoinTable
from ledger_hand.core.ledger_limits import MAX_COINS_PER_FILE, MAX_FILE_BYTES, MAX_TRADES_PER_FILE
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.trade import Side, TradeDraft
from ledger_hand.export.backup import ExportProblem, ExportRefused, export_backup
from ledger_hand.flows.exporting import ExportResult
from ledger_hand.flows.exporting import export as export_from_the_book
from ledger_hand.flows.fingerprint import passage_fingerprint
from ledger_hand.storage.sqlite_store import SqliteStore
from tests.export import attack, samples
from tests.export.samples import APP_NAME, APP_VERSION, BUDAPEST, CREATED, EXPORTED_AT, TODAY

HAND_WRITTEN_EXAMPLE = Path(__file__).parent / "hand_written_example.json"
DAY_BEFORE_ACROSS = attack.ACROSS_TODAY - timedelta(days=1)

# 账本导入前会先做一次预检，用它来判这些文件。
# 预检先把第 5 版的文件升级成账本自己的版本。
# 升级因为文件本身有错而失败时，预检会多报一条汇总。
# 这一条的代码、路径、话都是固定的，就是下面这个。
# 它可以和别的错误同时出现；单独出现时，当作普通的错处理。
# 出处：账本里的 `backupSchemaUpgrade.ts` 和 `backupImportPreflight.ts`（旧注释所记，这次没有核）。
UPGRADE_SUMMED_UP = ("BACKUP_SCHEMA_UPGRADE_FAILED", "ledgerData", "could not be upgraded")

# 升级会给第 5 版文件的资产多加 3 种现金币。
# 所以预检报的币上限是 503，不是 500；501 种币的文件升级后有 504 种。
# 本程序仍写第 5 版，自己的上限还是 500（`MAX_COINS_PER_FILE`）。
# 出处：账本里的 `resourcePolicy.ts`（旧注释所记，这次没有核）。
UPGRADE_ADDED_ASSETS = 3


class Expect(enum.Enum):
    """账本对一份样例文件应该说什么，一共四种。"""

    ACCEPTED = "accepted with no error"
    HOLDINGS_ONLY = "refused only for selling more than is held"
    ACCEPTED_EXCEPT_ZONE_DATA = "accepted, except offsets where the two zone databases disagree"
    PLANTED = "refused with exactly the planted errors"


@dataclass(frozen=True)
class Case:
    """一份样例文件，带它的名字、造法和应得的结果。

    结果是 `PLANTED` 时，`planted` 列出故意写进去的每一处错：错误代码、路径、报错话里的一小段。
    """

    name: str
    build: Callable[[], str]
    expect: Expect
    today: date = TODAY
    planted: tuple[tuple[str, str, str], ...] = ()


@dataclass(frozen=True)
class AgreedCase:
    """名为 `source` 的那份样例，去掉两个时区库意见不一的买卖后剩下的买卖。

    这份要严格地判：必须被收下，一处错也不许有。
    等这一档查清该去掉哪几笔，`trades` 再按 `today` 重新导出。
    """

    name: str
    source: str
    trades: Callable[[], list[StoredTrade]]
    today: date
    coins: CoinTable = BUILT_IN_TABLE


@dataclass(frozen=True)
class LimitRefusal:
    """一份导出必须拒绝的输入：它超了账本的某一个上限，并带上导出报出的那个数。"""

    name: str
    build: Callable[[], str | ExportRefused]
    problem: ExportProblem
    subject: str


def export(
    trades: list[StoredTrade], coins: CoinTable = BUILT_IN_TABLE, today: date = TODAY
) -> str | ExportRefused:
    """这个函数把一批买卖导出成文件文字，被导出拒绝时返回拒绝的结果。"""
    return export_backup(
        trades,
        coins,
        exported_at=EXPORTED_AT,
        today=today,
        app_name=APP_NAME,
        app_version=APP_VERSION,
    )


def text_of(
    trades: list[StoredTrade], coins: CoinTable = BUILT_IN_TABLE, today: date = TODAY
) -> str:
    """这个函数把一批买卖导出成文件文字，被导出拒绝就当场报错，样例不该被拒。"""
    result = export(trades, coins, today)
    if isinstance(result, ExportRefused):
        raise AssertionError(f"the export refused a sample: {result}")
    return result


def _future_on_the_day_before(text: str) -> tuple[tuple[str, str, str], ...]:
    """这个函数列出账本按「前一天」判 `text` 时报的错。

    晚于前一天的买卖，各报一条「日期在未来」。
    """
    trades = json.loads(text)["ledgerData"]["trades"]
    return tuple(
        ("LEDGER_IMPORT_FUTURE_FACT", f"trades[{place}].occurredAt", trade["occurredAt"][:10])
        for place, trade in enumerate(trades)
        if trade["occurredAt"][:10] > DAY_BEFORE_ACROSS.isoformat()
    )


def light_cases() -> list[Case]:
    """这个函数列出除超大文件以外的每份样例，顺序就是报告里的顺序。"""
    broken = samples.broken_texts()
    across = text_of(attack.across_zones(), today=attack.ACROSS_TODAY)
    at_limit = text_of(attack.coins_at_limit(), attack.coins_at_limit_coins())
    return [
        Case(
            "hand-written-example.json",
            lambda: HAND_WRITTEN_EXAMPLE.read_text(encoding="utf-8"),
            Expect.ACCEPTED,
        ),
        Case(
            samples.GOLDEN_FILE.name,
            lambda: samples.GOLDEN_FILE.read_text(encoding="utf-8"),
            Expect.ACCEPTED,
        ),
        Case("edges.json", samples.edge_text, Expect.ACCEPTED),
        Case("third-coin-fee.json", samples.third_coin_fee_text, Expect.ACCEPTED),
        Case("every-zone.json", samples.every_zone_text, Expect.ACCEPTED),
        Case(
            "attack-first-days.json",
            lambda: text_of(attack.first_days()),
            Expect.ACCEPTED,
        ),
        Case(
            "attack-earliest-moments.json",
            lambda: text_of(attack.earliest_moments()),
            Expect.ACCEPTED,
        ),
        Case(
            "attack-last-days.json",
            lambda: text_of(attack.last_days(), today=attack.LAST_TODAY),
            Expect.ACCEPTED_EXCEPT_ZONE_DATA,
            today=attack.LAST_TODAY,
        ),
        Case(
            "attack-characters.json",
            lambda: text_of(attack.characters(), attack.characters_coins()),
            Expect.ACCEPTED,
        ),
        Case(
            "attack-numbers.json",
            lambda: text_of(attack.numbers(), attack.numbers_coins()),
            Expect.ACCEPTED,
        ),
        Case(
            "attack-full-run.json",
            lambda: text_of(attack.full_run(), attack.full_run_coins()),
            Expect.ACCEPTED,
        ),
        Case("across-zones.json", lambda: across, Expect.ACCEPTED, today=attack.ACROSS_TODAY),
        Case(
            "attack-every-zone-on-the-day.json",
            lambda: text_of(attack.every_zone_on_the_day(), today=attack.ACROSS_TODAY),
            Expect.ACCEPTED_EXCEPT_ZONE_DATA,
            today=attack.ACROSS_TODAY,
        ),
        Case(
            "across-zones-judged-a-day-early.json",
            lambda: across,
            Expect.PLANTED,
            today=DAY_BEFORE_ACROSS,
            planted=_future_on_the_day_before(across),
        ),
        Case(f"coins-at-limit-{MAX_COINS_PER_FILE}.json", lambda: at_limit, Expect.ACCEPTED),
        Case(
            f"broken-coins-{MAX_COINS_PER_FILE + 1}.json",
            lambda: attack.with_one_more_coin_card(at_limit),
            Expect.PLANTED,
            planted=(
                (
                    "LEDGER_RESOURCE_COLLECTION_LIMIT_EXCEEDED",
                    "assets",
                    # 这是升级之后的数，见 `UPGRADE_ADDED_ASSETS`。
                    f"{MAX_COINS_PER_FILE + 1 + UPGRADE_ADDED_ASSETS} > "
                    f"{MAX_COINS_PER_FILE + UPGRADE_ADDED_ASSETS}",
                ),
            ),
        ),
        Case("sell-only.json", samples.sell_only_text, Expect.HOLDINGS_ONLY),
        Case(
            "broken-total-off.json",
            lambda: broken["total-off"],
            Expect.PLANTED,
            planted=(
                ("LEDGER_DATA_INVALID_ENTITY", "trades[0].totalValue", "TOTAL_VALUE_MISMATCH"),
            ),
        ),
        Case(
            "broken-fee-coin-missing.json",
            lambda: broken["fee-coin-missing"],
            Expect.PLANTED,
            planted=(
                (
                    "LEDGER_DATA_INVALID_REFERENCE",
                    "trades[0].feeCurrency",
                    "Unknown fee asset: BNB",
                ),
            ),
        ),
        Case("flow-export.json", flow_export_text, Expect.ACCEPTED),
        Case(
            "broken-zone-disagrees.json",
            lambda: broken["zone-disagrees"],
            Expect.PLANTED,
            planted=(
                (
                    "LEDGER_DATA_INVALID_ENTITY",
                    "trades[2].occurredAt",
                    "offset must match occurredTimeZone",
                ),
            ),
        ),
    ]


def zone_agreed_cases() -> list[AgreedCase]:
    """这个函数列出那两份允许时区库有差的样例。

    去掉受影响的买卖后再导出一次，就是这里的清单。
    """
    return [
        AgreedCase(
            "attack-last-days-where-zone-data-agree.json",
            "attack-last-days.json",
            attack.last_days,
            attack.LAST_TODAY,
        ),
        AgreedCase(
            "attack-every-zone-on-the-day-where-zone-data-agree.json",
            "attack-every-zone-on-the-day.json",
            attack.every_zone_on_the_day,
            attack.ACROSS_TODAY,
        ),
    ]


def flow_trades() -> tuple[list[StoredTrade], CoinTable]:
    """这个函数造黄金样例的买卖，再加一笔用户确认过的币 PIKA 的买入，并给出对应的币表。"""
    coins = BUILT_IN_TABLE.with_confirmed("PIKA")
    pika = samples.saved(
        "flow-pika",
        TradeDraft(
            side=Side.BUY,
            coin="PIKA",
            quantity=samples.number("1000"),
            price=samples.number("0.05"),
            fee=samples.number("0"),
            fee_coin="USDT",
            occurred=samples.wall(BUDAPEST, (2026, 10, 3, 20, 15)),
            raw_text="昨晚 8 点 15 买了 1000 个 PIKA，0.05 一个，没有手续费",
        ),
        coins,
    )
    return [*samples.golden_trades(), pika], coins


def flow_export_text() -> str:
    """这个函数在临时文件夹里建一本小账，存进编的买卖，返回导出流程写出的文件文字。

    每笔买卖各存成一段话；用户确认的那个币，跟用它的那笔一起存。
    导出按样例的导出时刻、在布达佩斯时区做，所以它的「今天」就是样例的「今天」。
    """
    trades, _ = flow_trades()
    with tempfile.TemporaryDirectory(prefix="ledger-hand-flow-") as scratch:
        folder = Path(scratch)
        book = SqliteStore(folder / "book.sqlite3")
        for trade in trades:
            confirmed = trade.record.coin == "PIKA"
            book.save(
                PassageSave(
                    fingerprint=passage_fingerprint(trade.record.raw_text),
                    saved_at=CREATED,
                    trades=(trade,),
                    coins=(ConfirmedCoin(symbol="PIKA", confirmed_at=CREATED),)
                    if confirmed
                    else (),
                )
            )
        outcome = export_from_the_book(book, folder / "exports", now=EXPORTED_AT, zone=BUDAPEST)
        if outcome.result is not ExportResult.EXPORTED or outcome.path is None:
            raise AssertionError(f"the export flow did not write the sample: {outcome}")
        return outcome.path.read_text(encoding="utf-8")


def _size_of(trades: list[StoredTrade]) -> int:
    result = export(trades)
    if isinstance(result, ExportRefused):
        (issue,) = result.issues
        assert issue.problem is ExportProblem.FILE_TOO_LARGE
        return int(issue.subject)
    return len(result.encode("utf-8"))


def heavy_cases() -> list[Case]:
    """这个函数列出恰好是账本读取上限那么大的文件，约 128 MiB，所以只在真跑时才造。"""
    return [
        Case(
            f"file-of-{MAX_FILE_BYTES}-bytes.json",
            lambda: text_of(attack.file_trades(MAX_FILE_BYTES, _size_of)),
            Expect.ACCEPTED,
        )
    ]


def limit_refusals() -> list[LimitRefusal]:
    """这个函数列出比账本单个文件的上限各多一个的输入：多一种币、一笔买卖、一个字节。

    导出自己必须一一拒绝。
    """
    many_coins = MAX_COINS_PER_FILE + 1
    return [
        LimitRefusal(
            f"{many_coins} coins",
            lambda: export(
                attack.coins_at_limit(many_coins), attack.coins_at_limit_coins(many_coins)
            ),
            ExportProblem.TOO_MANY_COINS,
            str(many_coins),
        ),
        LimitRefusal(
            "one trade more than one file may hold",
            lambda: export(attack.too_many_trades()),
            ExportProblem.TOO_MANY_TRADES,
            str(MAX_TRADES_PER_FILE + 1),
        ),
        LimitRefusal(
            "one byte more than the ledger reads",
            lambda: export(attack.file_trades(MAX_FILE_BYTES + 1, _size_of)),
            ExportProblem.FILE_TOO_LARGE,
            str(MAX_FILE_BYTES + 1),
        ),
    ]
