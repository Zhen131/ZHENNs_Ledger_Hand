"""这个文件测读账本记的汇率、挑一行，以及拿程序算的汇率和它比。
它存在是为了防止比错。
例如挑了日期太晚或读不出的行，让该提醒的没提醒。
数字都是编的。
没另说的话，买卖在 2026-11-20，用 EUR 付、买用 USD 定价的资产，汇率 1.08。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ledger_hand.core.ledger_rate import (
    LONG_AGO_DAYS,
    LedgerRateNote,
    LedgerRateOutcome,
    RateRow,
    gap_in_a_hundred,
    pick,
    rate_gap,
    read_rate,
    row_day,
)

EUR, USD, GBP = "asset-eur", "asset-usd", "asset-gbp"
DAY = date(2026, 11, 20)


def row(
    base: str,
    quote: str,
    rate: str,
    day: str,
    source: str = "manual",
    online: str | None = None,
) -> RateRow:
    return RateRow(
        base_id=base,
        base_code=base.removeprefix("asset-").upper(),
        quote_id=quote,
        quote_code=quote.removeprefix("asset-").upper(),
        rate=rate,
        rate_date=day,
        source=source,
        online_source=online,
    )


def gap_of(rate: str, one: RateRow) -> Decimal:
    picked, _ = pick([one], EUR, USD, DAY)
    assert picked is not None
    return rate_gap(Decimal(rate), picked)


@pytest.mark.parametrize("text", ["NaN", "Infinity", "-Infinity", "0", "0.000", "-1", "abc", ""])
def test_a_rate_that_is_not_a_finite_decimal_above_zero_does_not_read(text: str) -> None:
    """不是「大于 0 的有限小数」的文字，读不成汇率，返回没有。
    例：NaN、无穷大、0、-1、乱写的字、空的。
    """
    assert read_rate(text) is None


def test_a_rate_reads_as_it_was_written() -> None:
    """汇率照写的读成小数。
    例：「1.08」读成 1.08，「0.925000」读成 0.925。
    """
    assert read_rate("1.08") == Decimal("1.08")
    assert read_rate("0.925000") == Decimal("0.925")


def test_a_day_reads_from_the_first_ten_characters_as_the_ledger_reads_it() -> None:
    """日期取文字的前十个字符，和账本读法一样。
    例：「2026-11-20T10:00:00+01:00」读成 2026-11-20；月份是 13 的读不出。
    """
    assert row_day("2026-11-20") == DAY
    assert row_day("2026-11-20T10:00:00+01:00") == DAY
    assert row_day("20.11.2026") is None
    assert row_day("2026-13-01") is None
    assert row_day("") is None


def test_a_row_the_same_way_round_is_compared_as_it_is() -> None:
    """账本这一行的方向和买卖一致（EUR 换 USD）时，直接拿它的汇率比。
    1.08 对 1.08，差距为 0，没有跳过的行。
    """
    picked, passed = pick([row(EUR, USD, "1.08", "2026-11-20")], EUR, USD, DAY)

    assert picked is not None and not picked.inverted and passed == 0
    assert picked.converted == Decimal("1.08")
    assert rate_gap(Decimal("1.08"), picked) == 0


def test_a_row_the_other_way_round_is_multiplied_and_said_as_its_inverse() -> None:
    """账本这一行方向相反（1 USD = 0.925 EUR）时，倒过来说成 1.0810810811。
    比的时候用乘法：1.08×0.925 是 0.999，差 0.001，也就是 0.1%。
    """
    picked, _ = pick([row(USD, EUR, "0.925", "2026-11-19", "online", "frankfurter")], EUR, USD, DAY)

    assert picked is not None and picked.inverted
    assert str(picked.converted) == "1.0810810811"
    assert rate_gap(Decimal("1.08"), picked) == Decimal("0.001")
    assert gap_in_a_hundred(rate_gap(Decimal("1.08"), picked)) == Decimal("0.1")


def test_a_far_rate_is_the_gap_over_the_ledgers_rate() -> None:
    """差距等于汇率差，除以账本的汇率。
    例：1.08 对账本的 1.30 差 16.9%，超过 10%；对 1.17 差 7.7%。
    """
    gap = gap_of("1.08", row(EUR, USD, "1.30", "2026-11-20"))

    assert gap > Decimal("0.1")
    assert gap_in_a_hundred(gap) == Decimal("16.9")
    assert gap_in_a_hundred(gap_of("1.08", row(EUR, USD, "1.17", "2026-11-20"))) == Decimal("7.7")


def test_exactly_ten_in_a_hundred_both_ways_round_is_exactly_the_share() -> None:
    """刚好差 10% 时，差距恰好等于 0.1，方向一致、相反都一样。
    例：1.08 对同方向的 1.2；1.25 对反方向的 0.88。
    """
    assert gap_of("1.08", row(EUR, USD, "1.2", "2026-11-20")) == Decimal("0.1")
    assert gap_of("1.25", row(USD, EUR, "0.88", "2026-11-20")) == Decimal("0.1")


def test_only_rows_not_after_the_day_count_and_the_latest_wins() -> None:
    """只看不晚于买卖那天的行，日期最晚的赢。
    例：11 月 25 日的行不算，选 11 月 18 日的 1.09。
    """
    rows = [
        row(EUR, USD, "1.5", "2026-11-25"),
        row(EUR, USD, "1.09", "2026-11-18"),
        row(EUR, USD, "1.07", "2026-11-05"),
    ]

    picked, _ = pick(rows, EUR, USD, DAY)

    assert picked is not None and picked.rate == Decimal("1.09")
    assert pick([rows[0]], EUR, USD, DAY) == (None, 0)


def test_on_one_day_a_rate_typed_in_wins_over_one_fetched() -> None:
    """同一天既有手填的、又有在线取的汇率，手填的赢。"""
    rows = [
        row(USD, EUR, "0.9", "2026-11-20", "online", "frankfurter"),
        row(EUR, USD, "1.08", "2026-11-20"),
    ]

    picked, _ = pick(rows, EUR, USD, DAY)

    assert picked is not None and picked.row.by_hand and picked.rate == Decimal("1.08")


def test_rows_of_other_moneys_are_never_picked_and_one_is_never_taken_instead() -> None:
    """别的两种钱之间的行（EUR 对 GBP），不会被挑中，也不会拿来顶替。"""
    picked, passed = pick([row(EUR, GBP, "0.86", "2026-11-20")], EUR, USD, DAY)

    assert picked is None and passed == 0


@pytest.mark.parametrize("text", ["NaN", "Infinity", "0", "-1", "one point oh eight"])
def test_a_row_whose_rate_does_not_read_is_passed_over_and_counted(text: str) -> None:
    """汇率读不出的行被跳过并计数，改挑 11 月 19 日的 1.07。
    只有这一行时挑不出，跳过数是 1。
    """
    rows = [row(EUR, USD, text, "2026-11-20"), row(EUR, USD, "1.07", "2026-11-19")]

    picked, passed = pick(rows, EUR, USD, DAY)

    assert picked is not None and picked.rate == Decimal("1.07") and passed == 1
    assert pick(rows[:1], EUR, USD, DAY) == (None, 1)


def test_a_row_whose_day_does_not_read_is_passed_over_and_counted() -> None:
    """日期读不出的行被跳过并计数，挑不出，跳过数是 1。"""
    picked, passed = pick([row(EUR, USD, "1.08", "yesterday")], EUR, USD, DAY)

    assert picked is None and passed == 1


def test_the_eight_fields_are_kept_under_the_ledgers_names() -> None:
    """一行的八个字段，照账本的名字原样列出。
    在线取的，说出在线来源；手填的，来源写成「typed in by hand」。
    """
    one = row(USD, EUR, "0.925", "2026-11-19", "online", "frankfurter")

    assert one.as_listed() == {
        "baseCurrencyAssetId": USD,
        "baseCurrencyCode": "USD",
        "quoteCurrencyAssetId": EUR,
        "quoteCurrencyCode": "EUR",
        "rate": "0.925",
        "rateDate": "2026-11-19",
        "source": "online",
        "onlineSourceId": "frankfurter",
    }
    assert one.where_from == "frankfurter"
    assert row(EUR, USD, "1.08", "2026-11-20").where_from == "typed in by hand"


def test_a_rate_long_ago_is_seven_days_or_more_before() -> None:
    """汇率早于买卖 7 天或更久，才算隔得远。
    例：隔 15 天、7 天算，隔 6 天、不知隔几天不算。
    """

    def note(days: int | None) -> LedgerRateNote:
        return LedgerRateNote(outcome=LedgerRateOutcome.COMPARED, day=DAY, days_apart=days)

    assert LONG_AGO_DAYS == 7
    assert note(15).long_ago and note(7).long_ago
    assert not note(6).long_ago and not note(None).long_ago
