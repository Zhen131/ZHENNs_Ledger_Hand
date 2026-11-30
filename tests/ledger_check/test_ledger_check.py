"""这个文件测账本那一档自己的逻辑，不需要账本代码，也不运行账本的检查程序。

账本到底说了什么，由那一档（`scripts/check.sh ledger`）去查，这里不查。
这里测怎么判账本的回答对不对、怎么读账本打印的报告、什么时候跳过。
还测怎么读账本文件夹的 Git 文件、问它干不干净，交出哪些样例。
两个时区库意见不一时，哪几笔算差异、怎么判、怎么提示，也在这里测。
它存在是为了防这一档自己判错，让坏文件蒙混过关或好文件被冤枉。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from ledger_hand.core.trade import NOT_ZONE_NAMES
from ledger_hand.core.zones import is_zone_name
from scripts import ledger_check
from scripts.ledger_check import (
    Accepted,
    HoldingsOnly,
    LedgerError,
    PlantedError,
    Refused,
    Verdict,
    is_holdings_shortfall,
    judge,
    locate_ledger,
)
from tests.export.samples import (
    GOLDEN_FILE,
    broken_texts,
    golden_text,
    zone_candidates,
    zones_taken,
)

REPO_ROOT = Path(__file__).resolve().parents[2]

SHORTFALL = LedgerError(
    "LEDGER_DATA_INVALID_TRADE_TIMELINE", "trades", "Cannot sell more SOL than current position"
)
ZERO_POSITION = LedgerError(
    "LEDGER_DATA_INVALID_TRADE_TIMELINE", "trades", "Cannot sell SOL with zero current position"
)
TOTAL_OFF = LedgerError(
    "LEDGER_DATA_INVALID_ENTITY",
    "trades[0].totalValue",
    "TOTAL_VALUE_MISMATCH: quantity × price is 1898, but totalValue is 1899",
)


def refused(*errors: LedgerError) -> Verdict:
    """这个函数造一条「账本拒收」的回答，带上给出的那些错误。"""
    return Verdict(accepted=False, errors=errors)


ACCEPTED = Verdict(accepted=True, errors=())


# --- 认出「卖出多于持仓」，和别的错区分开 ----------------------


@pytest.mark.parametrize("error", [SHORTFALL, ZERO_POSITION])
def test_both_wordings_of_selling_more_than_is_held_count(error: LedgerError) -> None:
    """账本说「卖出多于持仓」有两种话：「多于现有持仓」和「持仓为零时卖出」，两种都认。"""
    assert is_holdings_shortfall(error)


@pytest.mark.parametrize(
    "error",
    [
        # 错误代码相同，但说的是别的错。
        LedgerError(
            "LEDGER_DATA_INVALID_TRADE_TIMELINE",
            "trades",
            "A BTC buy fee must be less than the bought quantity",
        ),
        LedgerError(
            "LEDGER_DATA_INVALID_TRADE_TIMELINE",
            "trades",
            "Cannot sell more BTC from exchange than available",
        ),
        LedgerError(
            "LEDGER_DATA_INVALID_TRADE_TIMELINE", "trades", "Mixed currencies are not supported"
        ),
        # 话相同，但错误代码不同；最后一条的代码和话都不同。
        LedgerError("LEDGER_DATA_INVALID_ENTITY", "trades[0].quantity", SHORTFALL.message),
        TOTAL_OFF,
    ],
)
def test_nothing_else_counts_as_selling_more_than_is_held(error: LedgerError) -> None:
    """同一个错误代码下的别的错，话相同但代码不同的错，还有一条成交金额对不上的错。
    这几种都不算「卖出多于持仓」。
    """
    assert not is_holdings_shortfall(error)


# --- 判账本的回答 ------------------------------------------------------


def test_an_accepted_file_with_no_error_is_as_expected() -> None:
    """期望「被收下」，账本也收下且没有任何错误时，判下来没有问题。"""
    assert judge(Accepted(), ACCEPTED) == []


def test_a_refused_file_is_not_accepted() -> None:
    """期望「被收下」，账本却报了一条成交金额对不上的错，就判出一个问题，里面带这条错。"""
    problems = judge(Accepted(), refused(TOTAL_OFF))

    assert len(problems) == 1
    assert "TOTAL_VALUE_MISMATCH" in problems[0]


def test_only_holdings_errors_are_as_expected_when_only_those_are_allowed() -> None:
    """期望「只因卖出多于持仓被拒」，账本报的恰是那两种持仓错，判下来没有问题。"""
    assert judge(HoldingsOnly(), refused(SHORTFALL, ZERO_POSITION)) == []


def test_any_other_error_beside_the_holdings_is_reported() -> None:
    """持仓错旁边还有一条成交金额对不上的错，只把这一条当问题报出来。"""
    problems = judge(HoldingsOnly(), refused(SHORTFALL, TOTAL_OFF))

    assert len(problems) == 1
    assert "TOTAL_VALUE_MISMATCH" in problems[0]


@pytest.mark.parametrize("expected", [HoldingsOnly(), Refused((PlantedError("X", "y", "z"),))])
def test_a_file_meant_to_be_refused_must_be_refused(
    expected: HoldingsOnly | Refused,
) -> None:
    """期望被拒的文件，账本若收下了，或拒了却没报任何错，都判为有问题。"""
    assert judge(expected, ACCEPTED) != []
    assert judge(expected, refused()) != []


def test_planted_errors_match_one_for_one() -> None:
    """故意写进去的一处错，和账本报的一条错，在代码、路径、话上都对得上，就没有问题。"""
    planted = PlantedError("LEDGER_DATA_INVALID_ENTITY", "trades[0].totalValue", "MISMATCH")

    assert judge(Refused((planted,)), refused(TOTAL_OFF)) == []


def test_a_planted_error_must_match_in_code_path_and_message() -> None:
    """故意写的错只要代码、路径、话三者有一项和账本报的不同，就既报「没报出」也报「没写进」。

    三组分别是代码不同、路径不同、话不同。
    """
    for planted in (
        PlantedError("LEDGER_DATA_INVALID_REFERENCE", "trades[0].totalValue", "MISMATCH"),
        PlantedError("LEDGER_DATA_INVALID_ENTITY", "trades[1].totalValue", "MISMATCH"),
        PlantedError("LEDGER_DATA_INVALID_ENTITY", "trades[0].totalValue", "Unknown fee"),
    ):
        problems = judge(Refused((planted,)), refused(TOTAL_OFF))

        assert any("not reported" in problem for problem in problems), planted
        assert any("not planted" in problem for problem in problems), planted


def test_an_error_beside_the_planted_ones_is_reported() -> None:
    """账本除了故意写的那处错，还多报了一条持仓错，就把多出来的这条报为问题。"""
    planted = PlantedError("LEDGER_DATA_INVALID_ENTITY", "trades[0].totalValue", "MISMATCH")

    problems = judge(Refused((planted,)), refused(TOTAL_OFF, SHORTFALL))

    assert problems == [f"reported but not planted: {SHORTFALL}"]


def test_one_reported_error_cannot_stand_for_two_planted_ones() -> None:
    """故意写了两处相同的错，账本只报了一条，就判出一个「有一处没报出」的问题。"""
    planted = PlantedError("LEDGER_DATA_INVALID_ENTITY", "trades[0].totalValue", "MISMATCH")

    problems = judge(Refused((planted, planted)), refused(TOTAL_OFF))

    assert len(problems) == 1
    assert "not reported" in problems[0]


@pytest.mark.parametrize("expected", [Accepted(), HoldingsOnly(), Refused(())])
def test_a_check_that_threw_is_never_as_expected(
    expected: Accepted | HoldingsOnly | Refused,
) -> None:
    """账本的检查程序自己抛了异常时，不管期望是哪一种，都判为有问题，并带上异常的话。"""
    verdict = Verdict(accepted=False, errors=(), thrown="RangeError: no offset")

    assert judge(expected, verdict) == [
        "the validator threw instead of answering: RangeError: no offset"
    ]


# --- 读账本检查程序打印的报告 -------------------------------------


def test_the_validator_report_is_read_into_typed_values() -> None:
    """报告里有两个版本号（备份格式 3、账本数据形状 5）和三份回答，都读成有类型的值。

    三份回答是：收下、因持仓错被拒、检查程序抛了异常。
    """
    text = json.dumps(
        {
            "backupFormatVersion": 3,
            "ledgerSchemaVersion": 5,
            "results": [
                {"file": "a.json", "ok": True, "errors": []},
                {"file": "b.json", "ok": False, "errors": [vars(SHORTFALL)]},
                {"file": "c.json", "ok": False, "errors": [], "thrown": "Error: boom"},
            ],
        }
    )

    report = ledger_check.parse_report(text)

    assert report.backup_format_version == 3
    assert report.ledger_schema_version == 5
    thrown = Verdict(accepted=False, errors=(), thrown="Error: boom")
    assert report.verdicts == (ACCEPTED, refused(SHORTFALL), thrown)


# --- 什么时候跳过这一档 -----------------------------------------------


def test_without_a_ledger_named_the_tier_is_skipped_and_says_how_to_name_one() -> None:
    """没有指定账本文件夹，这一档跳过，理由里写明用哪个环境变量来指定。"""
    reason = locate_ledger(None, {})

    assert isinstance(reason, str)
    assert ledger_check.LEDGER_ENV in reason


def test_the_argument_comes_before_the_environment(tmp_path: Path) -> None:
    """命令行参数和环境变量同时给了，以参数为准：参数指的文件夹不存在，理由里就是它。"""
    reason = locate_ledger(str(tmp_path / "given"), {ledger_check.LEDGER_ENV: str(tmp_path)})

    assert isinstance(reason, str)
    assert "given" in reason


@pytest.mark.parametrize(
    ("present", "named_in_reason"),
    [
        ((), str(ledger_check.LEDGER_ENTRY)),
        ((ledger_check.LEDGER_ENTRY,), str(ledger_check.LEDGER_TSX)),
    ],
)
def test_a_directory_that_lacks_the_validator_or_its_tool_is_skipped(
    tmp_path: Path, present: tuple[Path, ...], named_in_reason: str
) -> None:
    """文件夹里缺账本里检查要用的入口文件，或缺 `tsx` 工具，都跳过，理由里写出缺的那个路径。"""
    for relative in present:
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / relative).write_text("", encoding="utf-8")

    reason = locate_ledger(None, {ledger_check.LEDGER_ENV: str(tmp_path)})

    assert isinstance(reason, str)
    assert named_in_reason in reason


def test_a_missing_ledger_skips_the_script_with_its_own_exit_status(tmp_path: Path) -> None:
    """账本文件夹不存在时，脚本以「跳过」的状态码结束，不是 0、1、2，并打印原因。"""
    script = REPO_ROOT / "scripts" / "ledger_check.py"
    missing = tmp_path / "no-ledger-here"

    done = subprocess.run(
        [sys.executable, str(script), "--ledger", str(missing)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == ledger_check.Outcome.SKIPPED.value
    assert done.returncode not in (ledger_check.Outcome.PASSED.value, 1, 2)
    assert done.stdout == f"skipped: there is no directory at {missing}\n"


def test_a_missing_ledger_skips_the_ledger_tier_of_the_check_script(tmp_path: Path) -> None:
    """用 `check.sh ledger` 跑这一档，账本文件夹不存在时，状态码是 3。

    最后一行错误输出写「SKIPPED: ledger」。
    """
    missing = tmp_path / "no-ledger-here"
    environment = {"PATH": "/usr/bin:/bin", ledger_check.LEDGER_ENV: str(missing)}
    environment["LEDGER_HAND_PYTHON"] = sys.executable

    done = subprocess.run(
        ["bash", str(REPO_ROOT / "scripts" / "check.sh"), "ledger"],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )

    assert done.returncode == 3
    assert f"skipped: there is no directory at {missing}" in done.stdout
    assert done.stderr.strip().splitlines()[-1] == "SKIPPED: ledger"


# --- 读账本文件夹的 Git 文件 ---------------------------------------


def test_the_commit_is_read_from_a_branch_reference(tmp_path: Path) -> None:
    """`HEAD` 指向分支 `main` 时，读那个分支文件里的提交号。"""
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git / "refs" / "heads" / "main").write_text("abc123\n", encoding="utf-8")

    assert ledger_check.ledger_commit(tmp_path) == "abc123 (refs/heads/main)"


def test_the_commit_is_read_from_packed_references(tmp_path: Path) -> None:
    """分支文件不存在、提交号在 `packed-refs` 里时，也能读到。"""
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    packed = "# pack-refs with: peeled\ndef456 refs/heads/main\n"
    (git / "packed-refs").write_text(packed, encoding="utf-8")

    assert ledger_check.ledger_commit(tmp_path) == "def456 (refs/heads/main)"


def test_a_detached_head_is_its_own_commit(tmp_path: Path) -> None:
    """`HEAD` 里直接写着提交号（没指向分支）时，这个提交号就是答案。"""
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("0123abcd\n", encoding="utf-8")

    assert ledger_check.ledger_commit(tmp_path) == "0123abcd"


def test_an_unreadable_checkout_has_an_unknown_commit(tmp_path: Path) -> None:
    """文件夹里没有 Git 文件，读不出提交号，答案是「unknown」。"""
    assert ledger_check.ledger_commit(tmp_path) == "unknown"


# --- 问账本文件夹干不干净 -------------------------------------


def _git(directory: Path, *arguments: str) -> None:
    subprocess.run(["git", "-C", str(directory), *arguments], check=True, capture_output=True)


def test_a_checkout_with_no_change_is_clean_and_one_with_a_new_file_is_not(
    tmp_path: Path,
) -> None:
    """刚建好的空仓库算干净；加一个新文件 `new.txt` 后不干净，显示「?? new.txt」。"""
    _git(tmp_path, "init", "--quiet")

    assert ledger_check.checkout_state(tmp_path).clean

    (tmp_path / "new.txt").write_text("x\n", encoding="utf-8")
    state = ledger_check.checkout_state(tmp_path)

    assert not state.clean
    assert state.shown == "?? new.txt"


def test_a_directory_git_cannot_read_is_not_clean(tmp_path: Path) -> None:
    """Git 读不了的文件夹（这里是不存在的）不算干净，显示的话以「git could not tell:」开头。"""
    state = ledger_check.checkout_state(tmp_path / "missing")

    assert not state.clean
    assert state.shown.startswith("git could not tell:")


# --- 样例 ------------------------------------------------------------


def test_every_sample_has_a_name_of_its_own_and_the_golden_one_is_read_from_its_file() -> None:
    """每份样例名字不重复；黄金样例的内容逐字节等于它的文件，期望是「被收下」。"""
    chosen = ledger_check.light_samples()
    names = [sample.name for sample in chosen]

    assert len(set(names)) == len(names)
    golden = next(sample for sample in chosen if sample.name == GOLDEN_FILE.name)
    assert golden.text.encode("utf-8") == GOLDEN_FILE.read_bytes()
    assert golden.expected == Accepted()


def test_the_samples_cover_each_kind_of_expectation() -> None:
    """样例的期望正好四种。

    被收下；只因持仓被拒；被拒且错处对得上；收下，但两个时区库有差的那几笔除外。
    """
    kinds = {type(sample.expected) for sample in ledger_check.light_samples()}

    assert kinds == {Accepted, HoldingsOnly, Refused, ledger_check.AcceptedExceptZoneData}


def _changed_paths(before: object, after: object, path: str = "") -> list[str]:
    if isinstance(before, dict) and isinstance(after, dict):
        keys = sorted(set(before) | set(after))
        return [
            changed
            for key in keys
            for changed in _changed_paths(before.get(key), after.get(key), f"{path}.{key}")
        ]
    if isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        return [
            changed
            for index, (one, other) in enumerate(zip(before, after, strict=True))
            for changed in _changed_paths(one, other, f"{path}[{index}]")
        ]
    return [] if before == after else [path]


def test_each_planted_mistake_changes_exactly_one_field_of_the_golden_sample() -> None:
    """三份故意写错的样例，各自只比黄金样例多改了一个字段。

    成交金额错在第 1 笔，手续费币缺失在第 1 笔，时区和偏移不符在第 3 笔。
    """
    golden = json.loads(golden_text())

    changed = {
        name: _changed_paths(golden, json.loads(text)) for name, text in broken_texts().items()
    }

    assert changed == {
        "total-off": [".ledgerData.trades[0].totalValue"],
        "fee-coin-missing": [".ledgerData.trades[0].feeCurrency"],
        "zone-disagrees": [".ledgerData.trades[2].occurredTimeZone"],
    }


def test_every_zone_name_the_machine_knows_is_taken_except_the_names_that_are_no_zone() -> None:
    """本机认识的每个时区名都被样例用上，只有不算时区的那些名字除外。

    `Europe/Budapest` 和 `UTC` 在内，用到的时区名超过 300 个。
    """
    candidates = set(zone_candidates())
    taken = set(zones_taken())

    assert candidates - taken <= NOT_ZONE_NAMES
    assert "Europe/Budapest" in taken
    assert "UTC" in taken
    assert len(taken) > 300


def test_every_case_has_a_name_of_its_own_and_heavy_ones_are_built_only_when_run() -> None:
    """全部样例（含大样例）的名字不重复；超限的输入一共 3 份，名字也不重复。"""
    from tests.ledger_check import cases

    names = [case.name for case in [*cases.light_cases(), *cases.heavy_cases()]]
    refusals = [case.name for case in cases.limit_refusals()]

    assert len(set(names)) == len(names)
    assert len(set(refusals)) == len(refusals) == 3


def test_the_process_zones_are_the_machine_s_own_and_two_far_apart() -> None:
    """检查程序跑的时区，第一个是本机自己的（`None`），后面的都是真实的时区名。"""
    assert ledger_check.PROCESS_ZONES[0] is None
    for zone in ledger_check.PROCESS_ZONES[1:]:
        assert zone is not None
        assert is_zone_name(zone)


# --- 两个时区库意见不一的地方 -----------------------------


def offset_refused(place: int) -> LedgerError:
    """这个函数造账本的一条错：`trades[place]` 这笔买卖的偏移，不是它的时区在那一刻的偏移。

    `place` 从 0 数：`offset_refused(3)` 说的是第 4 笔买卖。
    """
    return LedgerError(
        "LEDGER_DATA_INVALID_ENTITY",
        f"trades[{place}].occurredAt",
        f"trades[{place}].occurredAt offset must match occurredTimeZone at its instant",
    )


EXCEPT_ZONE_DATA = ledger_check.AcceptedExceptZoneData()


def test_only_refusals_where_the_databases_disagree_are_as_expected() -> None:
    """账本只在第 4、8 笔（`trades[3]`、`trades[7]`）上报了偏移错。

    这两笔正是两个时区库意见不一的，判下来没有问题。
    """
    verdict = refused(offset_refused(3), offset_refused(7))

    assert judge(EXCEPT_ZONE_DATA, verdict, frozenset({3, 7})) == []
    assert ledger_check.zone_data_errors(verdict, frozenset({3, 7})) == list(verdict.errors)


def test_any_other_error_beside_them_fails() -> None:
    """偏移错旁边还有一条成交金额对不上的错，就判为有问题。

    说法是：这一条没法用两个时区库的差异解释。
    """
    verdict = refused(offset_refused(3), TOTAL_OFF)

    problems = judge(EXCEPT_ZONE_DATA, verdict, frozenset({3}))

    assert problems == [f"not explained by the two time zone databases: {TOTAL_OFF}"]


def test_an_offset_refused_where_the_databases_agree_fails() -> None:
    """账本在第 6 笔（`trades[5]`）报了偏移错，两个库只在第 4 笔（`trades[3]`）意见不一。
    这样出两个问题：一是第 6 笔的错无法解释；二是第 4 笔本该被拒却没被拒。
    """
    verdict = refused(offset_refused(5))

    problems = judge(EXCEPT_ZONE_DATA, verdict, frozenset({3}))

    assert f"not explained by the two time zone databases: {offset_refused(5)}" in problems
    assert "the time zone databases disagree on trades[3], yet the ledger did not object" in (
        problems
    )


def test_a_trade_the_databases_disagree_on_must_be_refused_for_it() -> None:
    """两个库对第 4 笔（`trades[3]`）意见不一，账本却整份收下，判为有问题：它该对这笔提出异议。"""
    assert judge(EXCEPT_ZONE_DATA, ACCEPTED, frozenset({3})) == [
        "the time zone databases disagree on trades[3], yet the ledger did not object"
    ]


def test_with_no_disagreement_the_file_must_simply_be_accepted() -> None:
    """两个库处处一致时，文件必须被收下；账本若报了偏移错，就判为有问题。"""
    assert judge(EXCEPT_ZONE_DATA, ACCEPTED) == []
    assert judge(EXCEPT_ZONE_DATA, refused(offset_refused(0))) != []


def test_a_refusal_at_another_path_or_with_another_code_is_not_the_databases() -> None:
    """路径和话里的买卖序号对不上，或错误代码不同的偏移错，不算时区库的差异。

    第一条路径写第 5 笔（`trades[4]`）、话写第 4 笔（`trades[3]`）；第二条的错误代码不同。
    """
    elsewhere = LedgerError(
        "LEDGER_DATA_INVALID_ENTITY",
        "trades[4].occurredAt",
        "trades[3].occurredAt offset must match occurredTimeZone at its instant",
    )
    other_code = LedgerError(
        "LEDGER_DATA_INVALID_REFERENCE", "trades[3].occurredAt", offset_refused(3).message
    )

    assert ledger_check.zone_data_errors(refused(elsewhere, other_code), frozenset({3, 4})) == []


def test_the_offsets_of_timed_trades_are_probed_and_days_are_not() -> None:
    """只写了日期的买卖不探测偏移；写了具体时刻的第 2、3 笔（`trades[1]`、`trades[2]`）才探测。"""
    text = json.dumps(
        {
            "ledgerData": {
                "trades": [
                    {"occurredAt": "2026-10-02", "occurredTimeZone": "Europe/Budapest"},
                    {
                        "occurredAt": "2026-10-05T07:46:00+02:00",
                        "occurredTimeZone": "Europe/Budapest",
                    },
                    {"occurredAt": "2026-10-05T05:46:00+00:00", "occurredTimeZone": "UTC"},
                ]
            }
        }
    )

    assert ledger_check.offset_probes(text) == [
        (1, "2026-10-05T07:46:00+02:00", "Europe/Budapest"),
        (2, "2026-10-05T05:46:00+00:00", "UTC"),
    ]


@pytest.mark.parametrize(
    ("instant", "zone", "offset"),
    [
        ("2026-10-05T05:46:00+00:00", "UTC", "+00:00"),
        ("2026-10-05T07:46:00+02:00", "Europe/Budapest", "+02:00"),
        ("2026-01-05T07:46:00+00:00", "Europe/Budapest", "+01:00"),
        ("2026-10-05T05:46:00+00:00", "Asia/Kathmandu", "+05:45"),
        ("2026-01-05T05:46:00+00:00", "America/St_Johns", "-03:30"),
    ],
)
def test_our_offset_is_written_as_the_ledger_writes_it(
    instant: str, zone: str, offset: str
) -> None:
    """本程序按时区和那一刻算出偏移，写成「+HH:MM」，和账本的写法一致。

    例如布达佩斯一月是 +01:00，加德满都是 +05:45，圣约翰斯一月是 -03:30。
    """
    assert ledger_check.our_offset(instant, zone) == offset


def test_gaps_are_the_probes_where_the_ledger_gives_another_offset() -> None:
    """账本给的偏移和本程序的不同，或账本没给偏移的探测点，才算时区库的差异。
    第 1 笔（`trades[0]`）账本给 +01:00，第 10 笔（`trades[9]`）账本没给。
    第 5 笔（`trades[4]`）两边都是 +02:00，不算。
    """
    probes = [
        (0, "2026-10-05T05:46:00+00:00", "UTC"),
        (4, "2026-10-05T07:46:00+02:00", "Europe/Budapest"),
        (9, "2026-10-05T05:46:00+00:00", "UTC"),
    ]

    gaps = ledger_check.zone_gaps(probes, ["+01:00", "+02:00", None])

    assert gaps == {
        0: ledger_check.ZoneGap("UTC", "2026-10-05T05:46:00+00:00", "+00:00", "+01:00"),
        9: ledger_check.ZoneGap("UTC", "2026-10-05T05:46:00+00:00", "+00:00", None),
    }


def test_our_database_version_is_read_from_its_version_file(tmp_path: Path) -> None:
    """从系统时区库的版本文件读出版本号 2099z，第一个路径不存在就跳过，再试下一个。"""
    (tmp_path / "+VERSION").write_text("2099z\n", encoding="utf-8")

    assert ledger_check.our_zone_data_version([str(tmp_path / "missing"), str(tmp_path)]) == (
        f"2099z (system, {tmp_path})"
    )


def test_the_notice_names_both_versions_the_zones_the_count_and_the_document() -> None:
    """有差异时的提示，每行以 `!!!` 开头，写明两边的库版本、出差异的时区，和受影响的笔数。

    还要写明这事「待处理」，并指向 `docs/known-gaps.md`，那份文档确实存在。
    """
    gap = ledger_check.ZoneGap("Africa/Casablanca", "2026-10-05T05:46:00+00:00", "+00:00", "+01:00")
    comparison = ledger_check.ZoneDataComparison(
        "2026c (system)", "tz 2026a, ICU 78.2", ({0: gap},)
    )

    lines = ledger_check.zone_data_notice(comparison, {"a.json": [gap, gap], "b.json": []})
    text = "\n".join(lines)

    assert all(line.startswith("!!!") for line in lines)
    assert "2026c (system)" in text
    assert "tz 2026a, ICU 78.2" in text
    assert "Africa/Casablanca" in text
    assert "2 (a.json: 2)" in text
    assert "pending" in text
    assert "docs/known-gaps.md" in text
    assert (REPO_ROOT / "docs" / "known-gaps.md").is_file()


def test_no_notice_when_the_ledger_refused_nothing_for_it() -> None:
    """账本没有因为时区库的差异拒收任何一笔时，不出提示。"""
    comparison = ledger_check.ZoneDataComparison("2026c", "tz 2026c", ({},))

    assert ledger_check.zone_data_notice(comparison, {"a.json": []}) == []
