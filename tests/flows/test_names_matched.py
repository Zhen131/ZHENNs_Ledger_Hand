"""这个文件测助手自己把用户说的名字对到账本资产的几条路。
一条路是程序自带的公司名字表，一条路是用户以前回答过的名字。
每条测试一种情况，用假模型和假账本，记录文件都放在临时文件夹里。
情况有名字账本有没有、一个名字两个代码、回答后记下来下次用、笼统的词不记。
还有后答盖前答、用户回答优先于名字表、记录文件被改或损坏、两个开关各自作用。
另有截图文字、记账页的做法，和几种不该对上的说法。
它存在是为了防名字对错资产，或乱记用户的回答。句子和数字都是编的。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing
from ledger_hand.core.ledger_table import table_of
from ledger_hand.core.marks import Field, MarkKind
from ledger_hand.extraction.picture_reading import PictureRead
from ledger_hand.flows import conversation, recording
from ledger_hand.flows.asset_names import NamesFile, remember
from ledger_hand.flows.conversation import (
    AssistantChat,
    Said,
    ScreenshotText,
    say,
    say_from_reading,
)
from ledger_hand.flows.recorded import LeftOut, RecordEnding
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.demo_book import DEMO_ASSETS, demo_ledger
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_ASSETS, INVENTED_NOW, INVENTED_ZONE
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import Step as ScriptStep
from tests.flows.scripted_flow import copied, screened, table
from tests.flows.test_conversation_asset_pick import RECORD, row_of, said_as

# 编的账本「现在」的日子，也是用户的回答被记下时带的日子。
TODAY = INVENTED_NOW.date().isoformat()


def stock(code: str, name: str) -> Asset:
    """这个函数造出一只股票资产，代码是 `code`，名字是 `name`。"""
    return Asset(
        id=f"asset-{code.lower()}",
        code=code,
        name=name,
        kind=AssetKind.STOCK,
        pricing=Pricing.CANNOT_PRICE,
    )


def ledger_with(*stocks: Asset) -> FakeLedger:
    """这个函数造一本只有 USDT、美元和给定的 `stocks`、没有买卖的假账本。"""
    return FakeLedger(assets=(*INVENTED_ASSETS[:2], *stocks), trades=())


def model_for(words: str, coin: str, answers: Sequence[ScriptStep] = ()) -> RoutedModel:
    """这个函数造出假模型：把 `words` 读成一笔买入，资产格写 `coin`；后面的回答由 `answers` 给。"""
    return RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", words.split("，")[0]))],
        extraction=[table(row_of(coin))],
        answers=answers,
    )


def talk(
    coin: str,
    *answers: str,
    ledger: FakeLedger | None = None,
    names: NamesFile | None = None,
    name_table: bool | None = True,
    said: str | None = None,
) -> tuple[list[Said], RoutedModel]:
    """这个函数在新聊天里先说一句，再依次说每个回答，返回每一次的结果和假模型。
    第一句默认是买入 `coin` 的话，也可以用 `said` 另给。
    名字表默认开；`name_table` 给 False 就关，给 None 就用程序的默认值（关）。
    """
    words = said if said is not None else said_as(coin)
    model = model_for(words, coin, [copied(answer) for answer in answers])
    ledger = ledger if ledger is not None else demo_ledger()
    state = AssistantChat()
    seen = []
    for one in (words, *answers):
        done = say(
            state,
            one,
            model=model,
            ledger=ledger,
            now=INVENTED_NOW,
            zone=INVENTED_ZONE,
            max_steps=6,
            name_table=name_table,
            names=names,
        )
        seen.append(done)
        state = done.state
    return seen, model


def calls(model: RoutedModel) -> int:
    """这个函数数出假模型各个环节一共被叫了多少次。"""
    return sum(
        len(one.calls)
        for one in (model.screen, model.extraction, model.questions, model.answers, model.tools)
    )


def asset_mark(said: Said) -> str:
    """这个函数取送出的那一笔里资产格标记的理由；那个标记必须是程序假定的。"""
    assert said.recorded is not None
    (marked,) = said.recorded.marked
    (mark,) = [one for one in marked.marks.marks if one.field is Field.ASSET_ID]
    assert mark.kind is MarkKind.INFERRED and mark.reason is not None
    return mark.reason


def kept(place: Path, kind: str = "demo") -> list[dict[str, str]]:
    """这个函数读记录文件里某种账本记下的回答；文件不存在就返回空列表。"""
    if not place.exists():
        return []
    entries: list[dict[str, str]] = json.loads(place.read_text(encoding="utf-8"))[kind]
    return entries


# --- 1. 名字表有，账本也有 ------------------------------------------


def test_a_name_of_the_table_the_ledger_has_is_sent_marked_and_said() -> None:
    """用户说买 2 股「微软的股票」，名字表对到 MSFT，账本里有，应该送出这一笔。
    资产格标程序假定的，回话里恰好有一行说明是按名字表对的，请用户确认前核对。
    名字表关掉时，同一句话会追问；开着时模型被叫的次数不多于关着时，也没被叫去挑资产。
    """
    (said,), model = talk("微软的股票")
    (off,), off_model = talk("微软的股票", name_table=False)

    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT
    assert [trade.asset for trade in said.recorded.trades] == ["MSFT"]
    reason = asset_mark(said)
    assert all(part in reason for part in ("微软的股票", "MSFT", "Microsoft", "table"))
    line = (
        'Took "微软的股票" as MSFT (Microsoft) from the program\'s table of common company '
        "names. Please check it before you confirm."
    )
    assert line in said.reply.splitlines()
    assert said.reply.count(line) == 1
    assert off.recorded is not None and off.recorded.ending is RecordEnding.ASKING
    assert calls(model) <= calls(off_model)
    assert model.picks.calls == []


# --- 2. 名字表有，账本没有 ----------------------------------------


def test_a_name_whose_code_the_ledger_lacks_is_told_and_nothing_is_asked_or_sent() -> None:
    """用户说买「特斯拉」，名字表对到 TSLA，而账本里没有这个代码。
    结局应该是没有可送的，一笔也不送；回话说 TSLA 要先在账本里加上，模型没被叫去写追问。
    """
    (said,), model = talk("特斯拉")

    assert said.recorded is not None
    assert said.recorded.ending is RecordEnding.NOTHING_TO_SEND
    assert said.sent is None
    (left,) = said.recorded.left_out
    assert (left.why, left.codes, left.reason) == (LeftOut.NAME_NOT_IN_LEDGER, ("TSLA",), "特斯拉")
    assert "TSLA" in said.reply and "特斯拉" in said.reply
    assert "add it in the ledger first" in said.reply
    assert model.questions.calls == []


# --- 3. 一个名字，两个代码 --------------------------------------------------------------


def test_one_code_of_two_in_the_ledger_is_matched() -> None:
    """「谷歌」有 GOOGL 和 GOOG 两个代码，账本里只有 GOOGL 时，应该对到 GOOGL 并送出。"""
    (said,), _ = talk("谷歌", ledger=ledger_with(stock("GOOGL", "Alphabet A")))

    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT
    assert [trade.asset for trade in said.recorded.trades] == ["GOOGL"]


def test_both_codes_in_the_ledger_are_asked_about_and_the_answer_is_kept(
    tmp_path: Path,
) -> None:
    """账本里 GOOGL 和 GOOG 两个代码都有时，应该追问用户「谷歌」是哪一个。
    用户答 GOOGL 后，这笔送出的资产是 GOOGL，答案记进文件：名字、代码、当天日子。
    """
    place = tmp_path / "asset-names.json"
    ledger = ledger_with(stock("GOOGL", "Alphabet A"), stock("GOOG", "Alphabet C"))

    (first, last), _ = talk("谷歌", "GOOGL", ledger=ledger, names=NamesFile(place, LedgerKind.DEMO))

    assert first.recorded is not None and first.recorded.ending is RecordEnding.ASKING
    assert '"谷歌" may be GOOGL or GOOG in your ledger' in first.reply
    assert last.recorded is not None and last.recorded.ending is RecordEnding.SENT
    assert [trade.asset for trade in last.recorded.trades] == ["GOOGL"]
    assert kept(place) == [{"name": "谷歌", "code": "GOOGL", "day": TODAY}]


def test_neither_code_in_the_ledger_is_told_by_both_and_nothing_is_sent() -> None:
    """账本里 GOOGL 和 GOOG 两个代码都没有（只有 KO）时，一笔也不送。
    记录里这笔因「名字对不到账本里的资产」被退回，回话里两个代码都点名。
    """
    (said,), _ = talk("谷歌", ledger=ledger_with(stock("KO", "Coca-Cola")))

    assert said.recorded is not None and said.sent is None
    (left,) = said.recorded.left_out
    assert (left.why, left.codes) == (LeftOut.NAME_NOT_IN_LEDGER, ("GOOGL", "GOOG"))
    assert "GOOGL or GOOG" in said.reply


# --- 4. 问了，答了，记下，下次对上 -------------------------------------


def test_a_name_answered_with_a_code_is_kept_and_matched_in_a_new_chat(tmp_path: Path) -> None:
    """用户说买「小可」被追问，答 KO 后这笔送出，答案记进文件。
    换一个新聊天再说「小可」，应该直接对到 KO 送出。
    理由和回话里写着是按用户那天的回答，模型没被叫去写追问。
    """
    names = NamesFile(tmp_path / "asset-names.json", LedgerKind.DEMO)
    names.place.write_text("", encoding="utf-8")
    names.place.unlink()

    (first, last), _ = talk("小可", "KO", names=names)
    (again,), model = talk("小可", names=names)

    assert first.recorded is not None and first.recorded.ending is RecordEnding.ASKING
    assert last.recorded is not None and last.recorded.ending is RecordEnding.SENT
    assert [trade.asset for trade in last.recorded.trades] == ["KO"]
    assert kept(names.place) == [{"name": "小可", "code": "KO", "day": TODAY}]
    assert again.recorded is not None and again.recorded.ending is RecordEnding.SENT
    assert [trade.asset for trade in again.recorded.trades] == ["KO"]
    assert f"from your answer on {TODAY}" in asset_mark(again)
    assert f'Took "小可" as KO (Coca-Cola) from your answer on {TODAY}.' in again.reply
    assert model.questions.calls == []


def test_answers_on_one_kind_of_ledger_are_never_used_on_the_other(tmp_path: Path) -> None:
    """演示账本记下的「小可」，不能用在账本页面上；账本页面记下的「大可」，不能用在演示账本上。
    这两种情况下都应该追问用户。
    """
    place = tmp_path / "asset-names.json"
    remember(NamesFile(place, LedgerKind.DEMO), "小可", "KO", date(2026, 11, 20))
    remember(NamesFile(place, LedgerKind.PAGE), "大可", "KO", date(2026, 11, 20))

    (on_page,), _ = talk("小可", names=NamesFile(place, LedgerKind.PAGE))
    (on_demo,), _ = talk("大可", names=NamesFile(place, LedgerKind.DEMO))

    assert on_page.recorded is not None and on_page.recorded.ending is RecordEnding.ASKING
    assert on_demo.recorded is not None and on_demo.recorded.ending is RecordEnding.ASKING


# --- 5. 记下的代码，账本里已经没有了 ----------------------------------


def test_an_answer_whose_code_the_ledger_no_longer_has_is_as_if_never_given(
    tmp_path: Path,
) -> None:
    """文件里记着「小可」是 KO，而账本里已经没有 KO 时，这条回答应该当作没有。
    说「小可」应该追问用户。
    """
    names = NamesFile(tmp_path / "asset-names.json", LedgerKind.DEMO)
    remember(names, "小可", "KO", date(2026, 11, 20))

    (said,), _ = talk("小可", names=names, ledger=ledger_with(stock("PEP", "PepsiCo")))

    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING
    assert said.recorded.question is not None


# --- 6. 笼统的词，和没说过的词 ------------------------------------------------


@pytest.mark.parametrize("coin", ["股票", "这只", "美股", "期权", "可"])
def test_a_general_word_answered_with_a_code_is_recorded_and_never_kept(
    tmp_path: Path, coin: str
) -> None:
    """这几个笼统的词（股票、这只、美股、期权、可）被追问后，用户答 KO。
    这一笔应该送出，但回答不能记进文件。
    """
    names = NamesFile(tmp_path / "asset-names.json", LedgerKind.DEMO)

    (first, last), _ = talk(coin, "KO", names=names)

    assert first.recorded is not None and first.recorded.ending is RecordEnding.ASKING
    assert last.recorded is not None and last.recorded.ending is RecordEnding.SENT
    assert kept(names.place) == []


@pytest.mark.parametrize("coin", ["coin", "ETF"])
def test_a_general_word_that_can_be_a_code_is_told_as_not_in_the_ledger_and_never_kept(
    tmp_path: Path, coin: str
) -> None:
    """「coin」「ETF」这样的笼统的词，也可能碰巧是代码，而账本里没有时，一笔也不送。
    没有对到任何名字，回答文件里也不记。
    """
    names = NamesFile(tmp_path / "asset-names.json", LedgerKind.DEMO)

    (said,), _ = talk(coin, names=names)

    assert said.recorded is not None and said.recorded.ending is RecordEnding.NOTHING_TO_SEND
    assert said.recorded.progress.names == ()
    assert kept(names.place) == []


def test_words_the_user_never_said_are_never_kept(tmp_path: Path) -> None:
    """模型读出的名字「大可」，用户原话里并没有（原话说的是「小可」）。
    被追问后用户答 KO，这笔应该送出，但回答不能记进文件。
    """
    names = NamesFile(tmp_path / "asset-names.json", LedgerKind.DEMO)

    (_, last), _ = talk("大可", "KO", names=names, said=said_as("小可"))

    assert last.recorded is not None and last.recorded.ending is RecordEnding.SENT
    assert kept(names.place) == []


# --- 7. 后答的盖掉前答的 --------------------------------------------------------------


def test_a_later_answer_takes_the_place_of_the_earlier(tmp_path: Path) -> None:
    """「小可」先答 KO，后来又答 PEP，文件里应该只剩 PEP 这一条。
    再说「小可」，送出的资产应该是 PEP。
    """
    names = NamesFile(tmp_path / "asset-names.json", LedgerKind.DEMO)
    talk("小可", "KO", names=names)

    talk("小可", "PEP", names=names, ledger=ledger_with(stock("PEP", "PepsiCo")))
    (said,), _ = talk("小可", names=names)

    assert [entry["code"] for entry in kept(names.place)] == ["PEP"]
    assert said.recorded is not None
    assert [trade.asset for trade in said.recorded.trades] == ["PEP"]


# --- 8. 用户的回答优先于名字表 --------------------------------------------


def test_an_answer_wins_over_the_table(tmp_path: Path) -> None:
    """文件里记着「微软」是 INTC（2026-11-20 的回答）时，说「微软」应该对到 INTC。
    不对到名字表里的 MSFT；理由里写着是按 2026-11-20 的回答。
    """
    names = NamesFile(tmp_path / "asset-names.json", LedgerKind.DEMO)
    remember(names, "微软", "INTC", date(2026, 11, 20))

    (said,), _ = talk("微软", names=names)

    assert said.recorded is not None
    assert [trade.asset for trade in said.recorded.trades] == ["INTC"]
    assert "from your answer on 2026-11-20" in asset_mark(said)


# --- 9. 被手改过，或坏掉的文件 ------------------------------------------------


def test_an_entry_written_by_hand_for_a_general_word_does_not_count(tmp_path: Path) -> None:
    """文件里手写了两条：「股票」是 MSFT、「小可」是 KO。
    说「股票」仍要追问，因为笼统的词那一条不算；说「小可」应该对到 KO。
    """
    place = tmp_path / "asset-names.json"
    place.write_text(
        json.dumps(
            {
                "version": 1,
                "demo": [
                    {"name": "股票", "code": "MSFT", "day": "2026-11-01"},
                    {"name": "小可", "code": "KO", "day": "2026-11-01"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    names = NamesFile(place, LedgerKind.DEMO)

    (general,), _ = talk("股票", names=names)
    (other,), _ = talk("小可", names=names)

    assert general.recorded is not None and general.recorded.ending is RecordEnding.ASKING
    assert other.recorded is not None
    assert [trade.asset for trade in other.recorded.trades] == ["KO"]


@pytest.mark.parametrize("text", ["{ not json", json.dumps({"version": 9, "demo": [], "page": []})])
def test_a_broken_file_is_taken_as_empty_said_nothing_of_and_left_as_it_is(
    tmp_path: Path, text: str
) -> None:
    """文件内容不是 JSON，或版本号是 9 时，都当作空文件用。
    说「微软」仍按名字表对到 MSFT；说「小可」追问、答 KO 后照样送出，回话里不提文件。
    文件本身一个字节都不改。
    """
    place = tmp_path / "asset-names.json"
    place.write_text(text, encoding="utf-8")
    before = place.read_bytes()
    names = NamesFile(place, LedgerKind.DEMO)

    (table_said,), _ = talk("微软", names=names)
    (first, last), _ = talk("小可", "KO", names=names)

    assert table_said.recorded is not None
    assert [trade.asset for trade in table_said.recorded.trades] == ["MSFT"]
    assert "file" not in first.reply.casefold()
    assert last.recorded is not None and last.recorded.ending is RecordEnding.SENT
    assert place.read_bytes() == before


# --- 10. 两个开关各管各的 ----------------------------------------------------------


def test_the_table_off_asks_about_the_name_and_the_answer_is_kept(tmp_path: Path) -> None:
    """名字表关掉时，说「微软」应该追问；用户答 MSFT 后送出，答案仍记进文件。"""
    names = NamesFile(tmp_path / "asset-names.json", LedgerKind.DEMO)

    (first, last), _ = talk("微软", "MSFT", names=names, name_table=False)

    assert first.recorded is not None and first.recorded.ending is RecordEnding.ASKING
    assert last.recorded is not None
    assert [trade.asset for trade in last.recorded.trades] == ["MSFT"]
    assert kept(names.place) == [{"name": "微软", "code": "MSFT", "day": TODAY}]


def test_with_no_file_the_table_still_matches_and_an_answer_is_never_kept(
    tmp_path: Path,
) -> None:
    """没有给记录文件时，名字表仍然能把「微软」对到 MSFT。
    「小可」被追问、答 KO 后送出，但回答不会记下。
    新聊天里再说「小可」仍然追问，临时文件夹里没有任何文件。
    """
    (table_said,), _ = talk("微软")
    (_, last), _ = talk("小可", "KO")
    (again,), _ = talk("小可")

    assert table_said.recorded is not None
    assert [trade.asset for trade in table_said.recorded.trades] == ["MSFT"]
    assert last.recorded is not None and last.recorded.ending is RecordEnding.SENT
    assert again.recorded is not None and again.recorded.ending is RecordEnding.ASKING
    assert list(tmp_path.iterdir()) == []


def test_the_table_is_off_by_default_and_the_default_is_read_when_called(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """名字表的开关不指定时，应该用程序默认值：默认关，说「微软」会追问。
    把默认值改成开以后再说，应该对到 MSFT，说明默认值是每次调用时才读的。
    让模型挑资产的默认值仍然是关。
    """
    (off,), _ = talk("微软", name_table=None)
    monkeypatch.setattr(conversation, "ASSISTANT_NAME_TABLE", True)
    (on,), _ = talk("微软", name_table=None)

    assert off.recorded is not None and off.recorded.ending is RecordEnding.ASKING
    assert on.recorded is not None
    assert [trade.asset for trade in on.recorded.trades] == ["MSFT"]
    assert conversation.ASSISTANT_PICKS_ASSETS is False


# --- 12. 截图读出的文字 -------------------------------------------------------------


def test_a_screenshots_text_is_matched_by_the_table_as_well() -> None:
    """从截图读出的文字里说买「微软」，名字表开着时，也应该对到 MSFT 并送出。"""
    text = said_as("微软")
    model = RoutedModel(
        screen=[screened(("spot_trade", text.split("，")[0]))],
        extraction=[table(row_of("微软"))],
    )
    shot = ScreenshotText(
        reading=PictureRead(text=text, version="read-1", calls=()),
        text=text,
    )

    said = say_from_reading(
        AssistantChat(),
        shot,
        model=model,
        ledger=demo_ledger(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        name_table=True,
    )

    assert said.recorded is not None
    assert [trade.asset for trade in said.recorded.trades] == ["MSFT"]


# --- 13. 记账页的做法 -----------------------------------------------------------


def test_the_record_pages_way_never_matches_a_name() -> None:
    """记账页的做法（`recording.start`）说「微软」时，不应该对到任何名字。
    资产格仍写着「微软」，并且要追问用户。
    """
    words = said_as("微软")
    model = model_for(words, "微软")
    assets = table_of(DEMO_ASSETS)
    assert assets is not None

    progress = recording.start(words, model, now=INVENTED_NOW, zone=INVENTED_ZONE, assets=assets)

    assert progress.names == ()
    assert progress.question is not None
    assert progress.trades[0].draft.coin == "微软"


# --- 14. 不该对上的说法 -----------------------------------------------


@pytest.mark.parametrize(
    "coin",
    [
        "可口可乐装瓶公司",
        "雪碧的股票",
        "微软的期权",
        "微软A股",
        "英伟达两倍做多ETF",
        "微软和英特尔",
        "可乐",
    ],
)
def test_a_way_of_saying_that_must_not_be_matched_goes_as_before(tmp_path: Path, coin: str) -> None:
    """这 7 种说法（例如「雪碧的股票」「微软的期权」「可乐」）都不该被对到名字。
    名字表开着时，没有对到任何名字，回话和名字表关着时的完全一样。
    """
    names = NamesFile(tmp_path / "asset-names.json", LedgerKind.DEMO)

    (said,), _ = talk(coin, names=names)
    (off,), _ = talk(coin, name_table=False)

    assert said.recorded is not None and said.recorded.progress.names == ()
    assert said.reply == off.reply
