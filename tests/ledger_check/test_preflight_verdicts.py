"""这个文件测账本那一档怎么读账本导入前的预检说了什么。

预检会在结构检查的话前面加一句固定的英文开头，开头后面的两类错仍要认得出。
一类是卖出多于持仓，一类是两个时区库对偏移意见不一。
第 5 版文件升级失败时，预检多报一条汇总：有别的错就不算它，单独出现就算错。
预检有一项没能做，这份文件就不能算被收下。
"""

from __future__ import annotations

import json

from scripts.ledger_check import (
    STRUCTURE_PREFIX,
    Accepted,
    HoldingsOnly,
    LedgerError,
    PlantedError,
    Refused,
    Verdict,
    is_holdings_shortfall,
    judge,
    parse_report,
    zone_data_errors,
)
from tests.ledger_check.cases import UPGRADE_ADDED_ASSETS, UPGRADE_SUMMED_UP

SUMMED_UP = PlantedError(*UPGRADE_SUMMED_UP)
SUMMING_UP = LedgerError(
    "BACKUP_SCHEMA_UPGRADE_FAILED",
    "ledgerData",
    "This ledger schema V5 backup could not be upgraded to V8, so nothing was imported; "
    "the backup file itself was not changed.",
)
SHORTFALL = LedgerError(
    "LEDGER_DATA_INVALID_TRADE_TIMELINE",
    "trades",
    STRUCTURE_PREFIX + "Cannot sell more SOL than current position",
)


def test_selling_more_than_held_is_recognised_behind_the_prefix_and_without_it() -> None:
    """带固定开头的「卖出多于持仓」，和不带开头的「持仓为零时卖出」，都认得出。

    换了别的开头、话又不全的那一条，不算这一类。
    """
    assert is_holdings_shortfall(SHORTFALL)
    bare = LedgerError(SHORTFALL.code, SHORTFALL.path, "Cannot sell SOL with zero current position")
    assert is_holdings_shortfall(bare)
    other = LedgerError(SHORTFALL.code, SHORTFALL.path, "Some prefix: Cannot sell more SOL than")
    assert not is_holdings_shortfall(other)


def test_an_offset_the_databases_disagree_on_is_recognised_behind_the_prefix() -> None:
    """第 15 笔（`trades[14]`）买卖的偏移报错带着固定开头，仍被认作时区库有差的那一类。"""
    error = LedgerError(
        "LEDGER_DATA_INVALID_ENTITY",
        "trades[14].occurredAt",
        STRUCTURE_PREFIX
        + "trades[14].occurredAt offset must match occurredTimeZone at its instant",
    )
    verdict = Verdict(accepted=False, errors=(error,))

    assert zone_data_errors(verdict, frozenset({14})) == [error]


def test_the_summing_up_line_beside_a_shortfall_is_left_out() -> None:
    """汇总那一条和「卖出多于持仓」同时出现，告诉它汇总是哪一条时不算错，不告诉就算错。"""
    verdict = Verdict(accepted=False, errors=(SUMMING_UP, SHORTFALL))

    assert judge(HoldingsOnly(), verdict, summed_up=SUMMED_UP) == []
    assert judge(HoldingsOnly(), verdict) != []


def test_the_summing_up_line_beside_planted_errors_is_left_out() -> None:
    """汇总那一条和故意写进去的错一起出现，不算多出来的错，判下来没有问题。"""
    planted = PlantedError("LEDGER_DATA_INVALID_ENTITY", "trades[0].totalValue", "TOTAL_VALUE")
    reported = LedgerError(planted.code, planted.path, STRUCTURE_PREFIX + "TOTAL_VALUE_MISMATCH")
    verdict = Verdict(accepted=False, errors=(SUMMING_UP, reported))

    assert judge(Refused((planted,)), verdict, summed_up=SUMMED_UP) == []


def test_the_summing_up_line_alone_is_an_error() -> None:
    """汇总那一条单独出现时当普通的错，期望「只有持仓错」或「被收下」都判为有问题。"""
    verdict = Verdict(accepted=False, errors=(SUMMING_UP,))

    assert judge(HoldingsOnly(), verdict, summed_up=SUMMED_UP) != []
    assert judge(Accepted(), verdict, summed_up=SUMMED_UP) != []


def test_a_check_not_done_keeps_a_file_from_being_accepted() -> None:
    """预检有一项没做（`import-policy`）时，期望被收下的文件判为有问题，并写明没做的那一项。"""
    verdict = Verdict(accepted=False, errors=(), skipped=("import-policy: not safe",))

    assert judge(Accepted(), verdict) == [
        "should have been accepted; not done: import-policy: not safe"
    ]


def test_the_report_carries_checks_not_done_and_groups_maybe_twice() -> None:
    """读预检的报告时，没做的检查和「可疑组数」（这里是 2）都要读出来。"""
    document = {
        "backupFormatVersion": 3,
        "ledgerSchemaVersion": 8,
        "results": [
            {
                "file": "a.json",
                "ok": True,
                "errors": [],
                "skipped": [],
                "suspiciousGroups": 2,
            },
            {
                "file": "b.json",
                "ok": False,
                "errors": [],
                "skipped": [{"check": "import-policy", "reason": "not safe"}],
                "suspiciousGroups": 0,
            },
        ],
    }

    report = parse_report(json.dumps(document))

    assert report.verdicts[0] == Verdict(accepted=True, errors=(), suspicious_groups=2)
    assert report.verdicts[1].skipped == ("import-policy: not safe",)


def test_the_upgrade_adds_three_assets_to_the_limit() -> None:
    """升级给第 5 版文件的资产多加 3 种，所以币的上限要加 3。"""
    assert UPGRADE_ADDED_ASSETS == 3
