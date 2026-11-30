"""这个文件测 Record 页记一段话的整个过程：聊天、表格和「Save」。

页面在程序里假装打开，用假模型、临时文件夹里的小账、固定的时钟和时区。
小账是手自己存在本机的那份买卖记录。
一段话从聊天框发进去，追问也在聊天里回答。
表里每笔买卖的成交价和成交金额并排放，点「Save」存进小账。
它存在是为了防这个主流程在页面上画错、存错。话和回复都是编的。
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from ledger_hand.core.book import Listing
from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.storage.sqlite_store import SqliteStore
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import row, screened, table
from tests.ui.app_harness import (
    DISCARD_KEY,
    SAVE_KEY,
    button,
    column_names,
    dont_save_key,
    open_page,
    press,
    program_said,
    said,
    send,
)
from tests.ui.app_harness import table as shown_table

SPOT = screened(("spot_trade", "Bought 0.02 BTC"))
# 一段话里两笔买卖，第二笔没写手续费。
TWO = "Bought 0.02 BTC at 94,900 yesterday, fee 1 USDT; sold 1.5 ETH at 3,180 yesterday"
TWO_ROWS = table(
    row(
        side="buy",
        coin="BTC",
        quantity="0.02 BTC",
        price="94,900",
        fee="1 USDT",
        time="yesterday",
    ),
    row(side="sell", coin="ETH", quantity="1.5 ETH", price="3,180", time="yesterday"),
)
DAY = "2026-10-06 (Europe/Budapest)"


def two_trades() -> RoutedModel:
    """这个函数造一个假模型：把 `TWO` 那段话读成两笔买卖，第二笔缺手续费。"""
    return RoutedModel(screen=[SPOT], extraction=[TWO_ROWS])


def book_at(tmp_path: Path) -> SqliteStore:
    """这个函数在临时文件夹里造一份小账文件。"""
    return SqliteStore(tmp_path / "book.sqlite3")


def saved_count(book: SqliteStore) -> int:
    """这个函数数出小账里已存的买卖有几笔；小账文件还没建出来就是 0。"""
    if not book.path.exists():
        return 0
    return len(book.trades(Listing.ALL))


def calls(model: RoutedModel) -> int:
    """这个函数数出假模型被问过几次：判断、抽取、追问、回答四种加起来。"""
    parts = (model.screen, model.extraction, model.questions, model.answers)
    return sum(len(scripted.calls) for scripted in parts)


# --- 一段话两笔买卖，第二笔没有手续费 ------------------------------------------


def test_the_question_comes_in_the_chat_with_its_label_and_save_cannot_be_pressed(
    tmp_path: Path,
) -> None:
    """发一段话（买 0.02 BTC 有手续费，卖 1.5 ETH 没写手续费），聊天里程序追问第 2 笔的手续费。

    追问以「[Trade 2 of 2: fee] 」开头；表里第 2 行是「asking」，「Save」和「Don't save」都是灰的。
    """
    page = send(open_page(two_trades(), book_at(tmp_path)), TWO)

    assert not page.exception
    assert said(page)[0] == ("user", TWO)
    question = program_said(page)[-1]
    assert question.startswith("[Trade 2 of 2: fee] ")
    assert "'skip'" in question
    rows = shown_table(page)
    assert [r["#"] for r in rows] == ["1", "2"]
    assert [r["Status"] for r in rows] == ["complete", "asking"]
    assert (rows[1]["Coin"], rows[1]["Fee"], rows[1]["Fee coin"]) == ("ETH", "", "")
    assert button(page, SAVE_KEY).disabled
    assert not button(page, DISCARD_KEY).disabled
    assert button(page, dont_save_key(1)).disabled and button(page, dont_save_key(2)).disabled
    assert "Answer the question in the chat first" in [c.value for c in page.caption][-1]


def test_the_price_and_the_total_stand_side_by_side(tmp_path: Path) -> None:
    """表里「Total」列紧挨在「Price」列右边，其余几列（Time、Coin、Side 等）也都在。"""
    page = send(open_page(two_trades(), book_at(tmp_path)), TWO)

    names = column_names(page)
    assert names.index("Total") == names.index("Price") + 1
    assert {
        "Time",
        "Coin",
        "Side",
        "Quantity",
        "Fee",
        "Fee coin",
        "Platform",
        "Note",
        "Status",
    } <= (set(names))


def test_the_answer_completes_the_trade_and_save_keeps_both_in_the_book(tmp_path: Path) -> None:
    """回答「2 USDT」后第 2 笔手续费补上，两笔都是「complete」，点「Save」前小账里还没有。

    点「Save」后小账里有 BTC（手续费 1）、ETH（手续费 2），表空，「Save」「Discard all」都灰。
    """
    book = book_at(tmp_path)
    page = send(send(open_page(two_trades(), book), TWO), "2 USDT")

    rows = shown_table(page)
    assert [r["Status"] for r in rows] == ["complete", "complete"]
    assert (rows[1]["Fee"], rows[1]["Fee coin"]) == ("2", "USDT")
    assert not button(page, SAVE_KEY).disabled
    assert saved_count(book) == 0

    page = press(page, SAVE_KEY)

    assert not page.exception
    assert program_said(page)[-1].startswith("Saved 2 trade(s)")
    listed = book.trades(Listing.ALL)
    assert [(t.trade.record.coin, t.trade.record.fee) for t in listed] == [
        ("BTC", Decimal("1")),
        ("ETH", Decimal("2")),
    ]
    assert shown_table(page) == []
    assert button(page, SAVE_KEY).disabled
    assert button(page, DISCARD_KEY).disabled


def test_after_saving_the_next_passage_is_taken_as_a_new_one(tmp_path: Path) -> None:
    """存完上一段后再发同样的一段话，当作新的一段：模型判断了两次，表里又是「complete」和「asking」。"""
    model = RoutedModel(screen=[SPOT, SPOT], extraction=[TWO_ROWS, TWO_ROWS])
    page = press(send(send(open_page(model, book_at(tmp_path)), TWO), "2 USDT"), SAVE_KEY)

    page = send(page, TWO)

    assert len(model.screen.calls) == 2
    assert [r["Status"] for r in shown_table(page)] == ["complete", "asking"]


# --- 程序自己算出来的数带标记，而且只在这笔买卖通过检查之后 ----------------------

QUANTITY_AND_TOTAL = "Bought 0.5 ETH yesterday for 1,710 in all, fee 0"
WITHOUT_THE_FEE = "Bought 0.5 ETH yesterday for 1,710 in all"


def quantity_and_total(*, fee: str) -> RoutedModel:
    """这个函数造一个假模型：读出买 0.5 ETH、成交金额 1,710、没写成交价，手续费是 `fee`。"""
    reply = table(
        row(side="buy", coin="ETH", quantity="0.5 ETH", total="1,710", fee=fee, time="yesterday")
    )
    return RoutedModel(screen=[SPOT], extraction=[reply])


def test_a_price_worked_out_from_the_quantity_and_the_total_is_marked(tmp_path: Path) -> None:
    """买 0.5 ETH、成交金额 1,710、手续费 0，没写成交价：表里成交价显示「3420 *」。

    1,710 除以 0.5 得 3420，星号表示是程序算的；表下面的小字有「An amount marked * …」。
    """
    page = send(open_page(quantity_and_total(fee="0"), book_at(tmp_path)), QUANTITY_AND_TOTAL)

    (only,) = shown_table(page)
    assert (only["Quantity"], only["Price"], only["Total"]) == ("0.5", "3420 *", "1710")
    assert only["Status"] == "complete"
    assert "An amount marked * was worked out by the program" in [c.value for c in page.caption][0]


def test_the_mark_appears_only_once_the_trade_has_passed_the_check(tmp_path: Path) -> None:
    """同样的买卖但没写手续费，先是「asking」，成交价那格是空的、成交金额 1710。

    回答「none」后变成「complete」，成交价才显示「3420 *」。
    """
    page = send(open_page(quantity_and_total(fee=""), book_at(tmp_path)), WITHOUT_THE_FEE)

    (asking,) = shown_table(page)
    assert asking["Status"] == "asking"
    assert (asking["Price"], asking["Total"]) == ("", "1710")

    page = send(page, "none")

    (complete,) = shown_table(page)
    assert complete["Status"] == "complete"
    assert (complete["Price"], complete["Total"]) == ("3420 *", "1710")


def test_the_time_is_shown_as_the_record_holds_it(tmp_path: Path) -> None:
    """话里说「昨天 21:40」（固定的「现在」是 10 月 7 日 21:00）时，表里时间那格有日期和时区。

    显示成「2026-10-06 21:40 (Europe/Budapest)」。
    """
    passage = "Bought 0.02 BTC at 94,900 yesterday at 21:40, fee 1 USDT"
    reply = table(
        row(
            side="buy",
            coin="BTC",
            quantity="0.02 BTC",
            price="94,900",
            fee="1 USDT",
            time="yesterday at 21:40",
        )
    )
    model = RoutedModel(screen=[SPOT], extraction=[reply])

    (only,) = shown_table(send(open_page(model, book_at(tmp_path)), passage))

    assert only["Time"] == "2026-10-06 21:40 (Europe/Budapest)"


# --- 把一笔留出去，或者结束这一段的回答 ------------------------------------------


def test_skip_leaves_the_trade_out(tmp_path: Path) -> None:
    """被追问手续费时回答「skip」，第 2 笔变成「left out」，「Save」能点了。"""
    page = send(send(open_page(two_trades(), book_at(tmp_path)), TWO), "skip")

    assert [r["Status"] for r in shown_table(page)] == ["complete", "left out"]
    assert not button(page, SAVE_KEY).disabled


def test_cancel_drops_the_passage_and_keeps_nothing(tmp_path: Path) -> None:
    """被追问时回答「cancel」，这一段整个丢掉，表空了，「Save」是灰的，小账里一笔也没有。"""
    book = book_at(tmp_path)
    page = send(send(open_page(two_trades(), book), TWO), "cancel")

    assert program_said(page)[-1] == "This passage was not saved: nothing from it is kept."
    assert shown_table(page) == []
    assert button(page, SAVE_KEY).disabled
    assert saved_count(book) == 0


def test_a_trade_that_cannot_be_recorded_says_why_and_nothing_can_be_saved(
    tmp_path: Path,
) -> None:
    """话里买 2 个 ETH、成交价写成「0.0062 BTC 一个」时，那一笔的状态以「cannot record: 」开头。

    聊天里程序说「cannot be recorded」；「Save」和「Don't save #1」是灰的，「Discard all」能点。
    """
    passage = "昨天买了 2 个 ETH，0.0062 BTC 一个，手续费 0"
    reply = table(
        row(side="buy", coin="ETH", quantity="2 个", price="0.0062 BTC 一个", fee="0", time="昨天")
    )
    model = RoutedModel(screen=[SPOT], extraction=[reply])
    page = send(open_page(model, book_at(tmp_path)), passage)

    (only,) = shown_table(page)
    assert only["Status"].startswith("cannot record: ")
    assert "cannot be recorded" in program_said(page)[-1]
    assert button(page, SAVE_KEY).disabled
    assert button(page, dont_save_key(1)).disabled
    assert not button(page, DISCARD_KEY).disabled


def test_the_persons_words_are_shown_exactly_as_typed(tmp_path: Path) -> None:
    """人打的话里带 `**`、`_`、`#`、`<b>` 这些符号，聊天里第一条消息原样显示，一个字不改。"""
    typed = "**bought** _0.5_ ETH # at <b>3,420</b>  yesterday\\n"
    model = RoutedModel(screen=[screened()])

    page = send(open_page(model, book_at(tmp_path)), typed)

    assert said(page)[0] == ("user", typed)


# --- 没有东西可发、没有买卖可记、模型失败 ---------------------------------------


@pytest.mark.parametrize("typed", ["", "   ", " \t "])
def test_an_empty_passage_is_answered_in_words_and_no_model_is_asked(
    tmp_path: Path, typed: str
) -> None:
    """发空字符串、三个空格、空格加制表符加空格，三组各一次：程序都说这段话是空的。

    话是「Nothing was sent to the model: the passage is empty.」；模型没被问，表空，「Save」灰。
    """
    model = RoutedModel()

    page = send(open_page(model, book_at(tmp_path)), typed)

    assert not page.exception
    assert program_said(page) == ["Nothing was sent to the model: the passage is empty."]
    assert calls(model) == 0
    assert shown_table(page) == []
    assert button(page, SAVE_KEY).disabled


def test_a_passage_of_futures_only_is_stopped_with_the_reason_and_its_own_words(
    tmp_path: Path,
) -> None:
    """话里只有杠杆合约（10x long），程序说这段话什么都不会记，并引用「10x long」。

    话里点名「futures or leveraged trading」；抽取买卖的模型没被问，表空，「Save」是灰的。
    """
    passage = "Opened a 10x long on BTC at 94,900 yesterday"
    model = RoutedModel(screen=[screened(("futures_or_leverage", "10x long"))])

    page = send(open_page(model, book_at(tmp_path)), passage)

    assert not page.exception
    message = program_said(page)[-1]
    assert message.startswith("Nothing from this passage will be recorded:")
    assert "'10x long'" in message
    assert "futures or leveraged trading" in message
    assert len(model.extraction.calls) == 0
    assert shown_table(page) == []
    assert button(page, SAVE_KEY).disabled


def test_a_passage_without_a_trade_says_so(tmp_path: Path) -> None:
    """话里没有买卖（只说「The market was quiet today」）时，程序说没找到买卖、什么都不记，表空。"""
    model = RoutedModel(screen=[screened()])

    page = send(open_page(model, book_at(tmp_path)), "The market was quiet today")

    assert program_said(page) == [
        "No trade was found in this passage, so nothing will be recorded."
    ]
    assert shown_table(page) == []


@pytest.mark.parametrize("kind", list(ModelErrorKind))
@pytest.mark.parametrize("step", ["judging", "extraction"])
def test_a_model_that_fails_gets_one_plain_sentence_and_the_page_does_not_break(
    tmp_path: Path, kind: ModelErrorKind, step: str
) -> None:
    """六种模型失败，各在「判断」和「抽取」两步出一次，聊天里程序只说一句话，表空。

    话以「The model gave no usable reply while 」开头，含「nothing was recorded」；再发空话也不崩。
    """
    error = ModelError(kind, "invented")
    if step == "judging":
        model = RoutedModel(screen=[error])
    else:
        model = RoutedModel(screen=[SPOT], extraction=[error])

    page = send(open_page(model, book_at(tmp_path)), TWO)

    assert not page.exception
    (message,) = program_said(page)
    assert message.startswith("The model gave no usable reply while ")
    assert "nothing was recorded" in message
    assert shown_table(page) == []
    assert button(page, SAVE_KEY).disabled

    retried = send(page, "")

    assert not retried.exception
