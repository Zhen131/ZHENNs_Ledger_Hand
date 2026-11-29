"""这个文件测黄金样例：一份提交过的导出 JSON，现在的导出必须一字节不差地写出它。
它存在是为了防导出悄悄改了格式，或者有人改了样例文件来迁就新的导出。
样例提交后不许再改，它记着这一版格式的样子。导出的字节变了就是格式变了，
要升版本号，并在旁边另放一份新的黄金样例。下面的哈希值让改样例文件这件事过不了测试。
账本本身收不收这份文件，由 `scripts/check.sh ledger` 那一档查，不在这里。
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from ledger_hand.export.backup import BACKUP_FORMAT_VERSION, LEDGER_SCHEMA_VERSION
from tests.export.samples import GOLDEN_FILE, golden_text

GOLDEN_SHA256 = "fb859461dfb6d14448872b96f679dd9311dc9d738022e700166e6309533bcd03"

_CHINESE = re.compile("[一-鿿]")


def golden() -> dict[str, Any]:
    """这个函数把黄金样例文件读成一份 JSON 字典。"""
    document = json.loads(GOLDEN_FILE.read_bytes().decode("utf-8"))
    assert isinstance(document, dict)
    return document


def test_the_export_of_the_golden_trades_is_the_golden_sample_byte_for_byte() -> None:
    """用那四笔编造的买卖现导一份，和黄金样例文件的字节完全相同。"""
    assert golden_text().encode("utf-8") == GOLDEN_FILE.read_bytes()


def test_the_golden_sample_has_not_been_edited_since_it_was_committed() -> None:
    """黄金样例文件的 SHA-256 哈希值，等于提交时记下的那一个。"""
    assert hashlib.sha256(GOLDEN_FILE.read_bytes()).hexdigest() == GOLDEN_SHA256


def test_the_golden_sample_s_name_carries_both_format_versions() -> None:
    """样例文件名带着备份格式 v3 和账本数据 v5，文件里写的两个版本号也是 3 和 5。"""
    assert GOLDEN_FILE.name == "backup-format-v3-ledger-schema-v5.json"
    assert golden()["backupFormatVersion"] == BACKUP_FORMAT_VERSION == 3
    assert golden()["ledgerSchemaVersion"] == LEDGER_SCHEMA_VERSION == 5


def test_the_golden_sample_covers_what_it_is_meant_to_cover() -> None:
    """样例里的买卖，要把该覆盖的情况都包进去。
    有买有卖、手续费几种写法、时间精度和时区、平台和备注有无、中文原话、有无币安市场。
    """
    data = golden()["ledgerData"]
    trades = data["trades"]
    symbols = {trade["assetSymbol"] for trade in trades}

    # 有买入，也有卖出，而且每笔卖出的币，文件里在它之前已有买入。
    assert {trade["type"] for trade in trades} == {"buy", "sell"}
    for sale in (trade for trade in trades if trade["type"] == "sell"):
        earlier = trades[: trades.index(sale)]
        assert any(t["type"] == "buy" and t["assetSymbol"] == sale["assetSymbol"] for t in earlier)
    # 手续费有为 0 的、用 USDT 付的，买入和卖出各有用本币付的；
    # 没有用第三种币付的。
    assert any(trade["fee"] == "0" for trade in trades)
    assert any(trade["fee"] != "0" and trade["feeCurrency"] == "USDT" for trade in trades)
    own_coin_fees = {
        trade["type"]
        for trade in trades
        if trade["fee"] != "0" and trade["feeCurrency"] == trade["assetSymbol"]
    }
    assert own_coin_fees == {"buy", "sell"}
    assert all(trade["feeCurrency"] in {"USDT", trade["assetSymbol"]} for trade in trades)
    # 时间精度有到天、到分钟、到秒三种，时区不止一个。
    assert {trade["timePrecision"] for trade in trades} == {"day", "minute", "second"}
    assert len({trade["occurredTimeZone"] for trade in trades}) > 1
    # 平台和备注，各有写了的，也各有没写的。
    for field in ("platform", "note"):
        assert {field in trade for trade in trades} == {True, False}
    # 有一笔的原话是中文。
    assert any(_CHINESE.search(trade["rawText"]) for trade in trades)
    # 币卡里有没有币安市场的币，也有有的。
    mappings = {card["symbol"]: card["binanceMapping"] for card in data["assets"]}
    assert set(mappings) == symbols
    assert None in mappings.values()
    assert any(mapping is not None for mapping in mappings.values())
