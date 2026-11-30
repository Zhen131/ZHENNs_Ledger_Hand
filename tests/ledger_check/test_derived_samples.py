"""这个文件测账本那一档自己加的两类样例。一类是两个时区库一致的买卖，一类是导出流程写的文件。

它存在是为了防止去掉的买卖不对，或导出流程的文件少了买卖和币。
这里不运行账本：时区库的比较结果是编的，只看哪几笔被去掉。
账本对这些样例说什么，由那一档自己去查。
"""

from __future__ import annotations

import json
from datetime import date

from scripts import ledger_check
from scripts.ledger_check import Accepted, Sample, ZoneDataComparison, ZoneGap, agreed_samples
from tests.ledger_check import cases


def test_each_agreed_case_comes_from_a_sample_that_allows_for_the_gap() -> None:
    """两个「时区库一致」样例，各出自一份允许时区库有差的样例。

    它们的「今天」和来源相同，名字不和别的样例重复。
    """
    light = {case.name: case for case in cases.light_cases()}
    agreed = cases.zone_agreed_cases()

    assert [case.source for case in agreed] == [
        "attack-last-days.json",
        "attack-every-zone-on-the-day.json",
    ]
    for case in agreed:
        assert light[case.source].expect is cases.Expect.ACCEPTED_EXCEPT_ZONE_DATA
        assert light[case.source].today == case.today
        assert case.name not in light
    assert {
        case.name
        for case in light.values()
        if case.expect is cases.Expect.ACCEPTED_EXCEPT_ZONE_DATA
    } == {case.source for case in agreed}


def source_sample() -> Sample:
    """这个函数取出「每个时区当天」那份样例，当作重导出的来源。"""
    case = next(
        case for case in cases.light_cases() if case.name == "attack-every-zone-on-the-day.json"
    )
    return Sample(case.name, case.build(), ledger_check.AcceptedExceptZoneData(), case.today)


def test_the_trades_the_databases_disagree_on_are_left_out_and_the_rest_must_be_accepted() -> None:
    """第 2 笔（`trades[1]`）和第 5 笔（`trades[4]`），两个时区库意见不一，重导出时去掉。

    其余买卖留下，要求被账本收下，「今天」是 2026-10-05，报告写「去掉 2 笔」。
    """
    source = source_sample()
    written = json.loads(source.text)["ledgerData"]["trades"]
    gaps = {
        1: ZoneGap(written[1]["occurredTimeZone"], written[1]["occurredAt"], "+01:00", "+00:00"),
        4: ZoneGap(written[4]["occurredTimeZone"], written[4]["occurredAt"], "-06:00", "-07:00"),
    }

    derived, lines = agreed_samples([source], ZoneDataComparison("ours", "theirs", (gaps,)))

    (sample,) = derived
    assert sample.name == "attack-every-zone-on-the-day-where-zone-data-agree.json"
    assert sample.expected == Accepted()
    assert sample.today == date(2026, 10, 5)
    kept = [trade["id"] for trade in json.loads(sample.text)["ledgerData"]["trades"]]
    assert kept == [trade["id"] for place, trade in enumerate(written) if place not in gaps]
    assert lines[0].endswith("left out 2")
    assert written[1]["id"] in lines[1] and written[1]["occurredTimeZone"] in lines[1]
    assert written[4]["id"] in lines[2]


def test_with_no_disagreement_the_same_trades_are_judged_strictly() -> None:
    """两个时区库处处一致时，重导出样例的买卖和原样例相同，报告写「去掉 0 笔」。"""
    source = source_sample()

    (sample,), lines = agreed_samples([source], ZoneDataComparison("a", "a", ({},)))

    assert (
        json.loads(sample.text)["ledgerData"]["trades"]
        == json.loads(source.text)["ledgerData"]["trades"]
    )
    assert lines[0].endswith("left out 0")


def test_a_case_whose_source_is_not_checked_adds_nothing() -> None:
    """这一轮没有检查它的来源样例时，不加任何样例，也没有报告行。"""
    other = Sample("edges.json", "{}", Accepted(), date(2026, 10, 4))

    assert agreed_samples([other], ZoneDataComparison("a", "a", ({},))) == ([], [])


def test_the_flow_writes_a_file_with_every_trade_and_the_confirmed_coins_card() -> None:
    """导出流程写出的文件含全部买卖，也有用户确认的 PIKA 的币卡。

    这份样例的「今天」是 2026-10-04。
    """
    (case,) = [case for case in cases.light_cases() if case.name == "flow-export.json"]
    trades, _ = cases.flow_trades()

    written = json.loads(case.build())

    assert case.expect is cases.Expect.ACCEPTED
    assert case.today.isoformat() == written["exportedAt"][:10] == "2026-10-04"
    assert sorted(trade["id"] for trade in written["ledgerData"]["trades"]) == sorted(
        trade.id for trade in trades
    )
    assert "PIKA" in {card["symbol"] for card in written["ledgerData"]["assets"]}
