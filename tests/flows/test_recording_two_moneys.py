"""这个文件测用一张只给测试用的资产表（`TWO_MONEYS`）记一段话，模型是假的。
表里 USDT 和 USD 都能给买卖计价，认比特币、以太坊和一只股票。
数字后面能跟「股」，表里没有的资产不能记。
记一段话都从判断开始，和 Record 页走的路一样，只是换了资产表。
有的买卖记下，有的记不了；还有几条接着去存小账或导出备份。
小账是手自己存在本机的那份买卖记录。
它存在是为了防换了资产表后，计价的钱、手续费的币或不能记的买卖处理错。话和回复都是编的。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.book import ConfirmedCoin
from ledger_hand.core.followup import AskCell, Cell
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.validation import Missing, Violation
from ledger_hand.export.backup import ExportIssue, ExportProblem, ExportRefused, export_backup
from ledger_hand.extraction.answer_phrase import AnswerProblem
from ledger_hand.flows.progress import Progress, Stage, TradeStatus
from ledger_hand.flows.recording import answer, finish, start
from ledger_hand.flows.saving import save
from ledger_hand.ports import StorageError, StorageErrorKind, StoragePort
from ledger_hand.storage.sqlite_store import SqliteStore
from tests.core.two_moneys import TWO_MONEYS
from tests.fakes.memory_store import MemoryStore
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import NOW, ZONE, row, screened, table

SHARES = "昨天买了 2 股微软，每股 400 美元，手续费 0"
SHARE_ROW = row(side="buy", coin="微软", quantity="2 股", price="400 美元", fee="0", time="昨天")
BITCOIN = "昨天买了 0.1 BTC，价格 60000，手续费 0"
BITCOIN_ROW = row(side="buy", coin="BTC", quantity="0.1 BTC", price="60000", fee="0", time="昨天")


def model_for(passage: str, *rows: dict[str, str]) -> RoutedModel:
    """这个函数造一个假模型，把 `passage` 判断成现货买卖，再读出 `rows` 这几笔。"""
    evidence = passage.split("，")[0]
    return RoutedModel(screen=[screened(("spot_trade", evidence))], extraction=[table(*rows)])


def begin(passage: str, model: RoutedModel, book: StoragePort | None = None) -> Progress:
    """这个函数用 `TWO_MONEYS` 这张表对 `passage` 开始记账，交回第一步的进度。"""
    return start(passage, model, now=NOW, zone=ZONE, assets=TWO_MONEYS, book=book)


def asked(progress: Progress) -> object:
    """这个函数确认现在有追问，返回追问问的是哪一格。"""
    assert progress.question is not None, progress.stage
    return progress.question.asked


# --- 用美元买的一只股票 ----------------------------------------------------


def test_a_share_bought_in_usd_is_recorded_priced_in_usd_with_its_quantity_read() -> None:
    """说「买了 2 股微软，每股 400 美元，手续费 0」，记成 2 股 MSFT，成交价 400 USD。
    成交金额 800 USD，手续费的币也是 USD，不追问。
    """
    model = model_for(SHARES, SHARE_ROW)

    settled = begin(SHARES, model)

    assert settled.stage is Stage.REVIEWING
    (record,) = settled.records
    assert (record.coin, record.quantity, record.price) == ("MSFT", Decimal("2"), Decimal("400"))
    assert (record.quote, record.fee_coin, record.total) == ("USD", "USD", Decimal("800"))


# --- 没说是哪种钱，或说得不清 ----------------------------------------------


def test_no_money_said_asks_which_and_the_answer_is_the_money_recorded() -> None:
    """买 0.1 BTC，成交价 60000，没说是哪种钱：助手问计价的钱，附注里列出 USDT、USD。
    回答「USD」后记下，成交价的钱和手续费的币都是 USD。
    """
    model = model_for(BITCOIN, BITCOIN_ROW)

    first = begin(BITCOIN, model)

    assert asked(first) == AskCell(Cell.QUOTE, Missing.QUOTE)
    assert first.question is not None
    assert first.question.label == "[Trade 1 of 1: pricing currency]"
    assert "Answer with one of: USDT, USD." in first.question.notes
    settled = answer(first, "USD", model)
    assert settled.stage is Stage.REVIEWING
    assert [(r.quote, r.fee_coin) for r in settled.records] == [("USD", "USD")]


def test_a_word_both_moneys_go_by_asks_which_and_is_not_taken_as_an_answer() -> None:
    """成交价写成「60000 刀」，「刀」既指 USDT 又指 USD，助手问是哪一种钱。
    回答「刀」，同样的话不被采用，重问时写明这个名字指了好几种；回答「泰达币」后记成 USDT。
    """
    passage = "昨天买了 0.1 BTC，价格 60000 刀，手续费 0"
    model = model_for(
        passage,
        row(side="buy", coin="BTC", quantity="0.1 BTC", price="60000 刀", fee="0", time="昨天"),
    )

    first = begin(passage, model)
    assert asked(first) == AskCell(Cell.QUOTE, Missing.QUOTE)

    again = answer(first, "刀", model)
    assert again.question is not None
    assert again.question.again == AnswerProblem.MONEY_NAMES_SEVERAL.value

    settled = answer(again, "泰达币", model)
    assert [r.quote for r in settled.records] == ["USDT"]


def test_a_fee_in_a_word_both_moneys_go_by_asks_the_fee_s_coin() -> None:
    """成交价写 60000 美元，手续费写「3 刀」，助手问手续费用的是哪种币。
    回答「U」后，成交价的钱是 USD，手续费 3，手续费的币是 USDT。
    """
    passage = "昨天买了 0.1 BTC，价格 60000 美元，手续费 3 刀"
    model = model_for(
        passage,
        row(
            side="buy", coin="BTC", quantity="0.1 BTC", price="60000 美元", fee="3 刀", time="昨天"
        ),
    )

    first = begin(passage, model)
    assert asked(first) == AskCell(Cell.FEE_COIN, Missing.FEE_COIN)

    settled = answer(first, "U", model)
    assert [(r.quote, r.fee, r.fee_coin) for r in settled.records] == [
        ("USD", Decimal("3"), "USDT")
    ]


# --- 这张表记不了的买卖 ----------------------------------------------------


def _cannot_record(passage: str, trade_row: dict[str, str]) -> Progress:
    """这个函数确认这段话只有一笔，不追问，直接进复核，而且这一笔记不了；返回进度。"""
    settled = begin(passage, model_for(passage, trade_row))
    assert settled.stage is Stage.REVIEWING
    assert settled.question is None
    (trade,) = settled.trades
    assert trade.status is TradeStatus.CANNOT_RECORD
    return settled


def test_money_the_table_does_not_price_in_cannot_be_recorded() -> None:
    """用欧元付的买卖记不了，因为这张表里欧元不能给买卖计价。"""
    passage = "昨天买了 0.1 BTC，价格 60000，用欧元付的，手续费 0"
    trade_row = row(
        side="buy",
        coin="BTC",
        quantity="0.1 BTC",
        price="60000",
        price_currency="欧元",
        fee="0",
        time="昨天",
    )

    settled = _cannot_record(passage, trade_row)

    assert settled.trades[0].reason is Violation.QUOTE_CANNOT_PRICE


def test_an_asset_not_in_the_table_cannot_be_recorded_and_is_never_offered() -> None:
    """买 2 SOL，成交价 150 美元：SOL 不在这张表里，这一笔记不了，原因是资产不在账本里。"""
    passage = "昨天买了 2 SOL，价格 150 美元，手续费 0"
    trade_row = row(
        side="buy", coin="SOL", quantity="2 SOL", price="150 美元", fee="0", time="昨天"
    )

    settled = _cannot_record(passage, trade_row)

    assert settled.trades[0].reason is Violation.ASSET_NOT_IN_LEDGER


def test_a_money_trades_are_priced_in_cannot_be_the_asset_traded() -> None:
    """买 100 USD、成交价 1 U：USD 是用来计价的钱，不能当买卖的资产，这一笔记不了。"""
    passage = "昨天买了 100 USD，价格 1 U，手续费 0"
    trade_row = row(side="buy", coin="USD", quantity="100 USD", price="1 U", fee="0", time="昨天")

    settled = _cannot_record(passage, trade_row)

    assert settled.trades[0].reason is Violation.COIN_IS_PRICING_MONEY


def test_an_answer_naming_an_asset_not_in_the_table_is_not_taken() -> None:
    """话里没说买的是什么币，助手问是哪个币；回答「SOL」不在表里，不被采用，重问并写明原因。
    再回答「比特币」后，记成 BTC，成交价的钱是 USDT。
    """
    passage = "昨天买了一些，数量 0.1，价格 60000 U，手续费 0"
    model = model_for(
        passage, row(side="buy", quantity="0.1", price="60000 U", fee="0", time="昨天")
    )

    first = begin(passage, model)
    assert asked(first) == AskCell(Cell.COIN, Missing.COIN)

    again = answer(first, "SOL", model)
    assert again.question is not None
    assert again.question.asked == AskCell(Cell.COIN, Missing.COIN)
    assert again.question.again == AnswerProblem.ASSET_NOT_IN_LEDGER.value

    settled = answer(again, "比特币", model)
    assert [(r.coin, r.quote) for r in settled.records] == [("BTC", "USDT")]


# --- 以前确认过的币不用，也不留 --------------------------------------------


def test_coins_confirmed_before_are_not_joined_and_none_are_kept() -> None:
    """小账里以前确认过 PIKA，但这张表不许当场确认新币，开始记账时表里没加进 PIKA。
    存下以后，确认过的币没有留，存下的买卖里成交价的钱是 USDT。
    """
    book = MemoryStore()
    book.coins["PIKA"] = ConfirmedCoin(symbol="PIKA", confirmed_at=NOW)
    passage = "昨天买了 0.1 BTC，价格 60000 U，手续费 0"
    model = model_for(
        passage,
        row(side="buy", coin="BTC", quantity="0.1 BTC", price="60000 U", fee="0", time="昨天"),
    )

    settled = begin(passage, model, book)
    assert settled.setting.assets.find("PIKA") is None

    saved = save(finish(settled), book, now=NOW)
    assert saved.coins == ()
    assert [trade.record.quote for trade in saved.trades] == ["USDT"]


# --- 小账和导出都拒绝用美元计价的买卖 -------------------------------------


def _bought_in_usd() -> Progress:
    """这个函数造一段记完的话：用美元买的那只微软股票，已经定稿（`finish`）。"""
    return finish(begin(SHARES, model_for(SHARES, SHARE_ROW)))


@pytest.mark.parametrize("plug", ["memory", "sqlite"])
def test_the_book_refuses_a_trade_priced_in_usd(plug: str, tmp_path: Path) -> None:
    """内存小账和 sqlite 小账，存用美元计价的那笔买卖时都拒绝，错误种类是冲突。"""
    book: StoragePort = MemoryStore() if plug == "memory" else SqliteStore(tmp_path / "b.sqlite3")

    with pytest.raises(StorageError) as raised:
        save(_bought_in_usd(), book, now=NOW)

    assert raised.value.kind is StorageErrorKind.CONFLICT


def test_the_export_refuses_a_trade_priced_in_usd_and_names_it() -> None:
    """导出备份时遇到用美元计价的买卖（编号 `share-1`），整个导出被拒绝。
    拒绝的问题里点名了这一笔，原因是没有用 USDT 计价。
    """
    (record,) = _bought_in_usd().records
    trade = StoredTrade(id="share-1", record=record, created_at=NOW, updated_at=NOW)

    refused = export_backup(
        [trade],
        TWO_MONEYS.coins,
        exported_at=NOW,
        today=datetime(2026, 10, 7, tzinfo=ZoneInfo(ZONE)).date(),
        app_name="ledger-hand",
        app_version="0.1.0",
    )

    assert isinstance(refused, ExportRefused)
    assert ExportIssue(ExportProblem.NOT_PRICED_IN_USDT, "share-1") in refused.issues
