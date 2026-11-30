"""这个文件测 Record 页上传的截图没能念成时的各种情况，页面怎么说、留下什么。

每种情况在聊天里是程序说的一句话，用的是 `failure_words` 里的原话。
什么都不留：没有文本框，上传框是空的、还能再用，页面不崩，记账用的模型一次没被问。
插头、大小、文件种类先查，查完才问服务器；服务器问过了才发图片。
页面上不出现密钥。它存在是为了防截图失败时页面崩掉、留下残字，或把密钥带出来。
密钥是假的，字节、回复和文件名都是编的。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ledger_hand.flows.uploading import (
    BYTES_PER_MB,
    EMPTY_REPLY_WORDS,
    UploadNotRead,
    UploadProblem,
    VisionModelPresence,
)
from ledger_hand.ports import FinishReason, ModelError, ModelErrorKind, ModelReply, ReplyRecord
from ledger_hand.settings import ModelSettings, Plug, Secret
from ledger_hand.storage.sqlite_store import SqliteStore
from ledger_hand.ui.failure_words import screenshot_not_read
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import ScriptedModel, Step
from tests.ui.app_harness import open_page, program_said
from tests.ui.app_harness import table as shown_table
from tests.ui.page_harness import every_text
from tests.ui.screenshot_harness import PNG, Check, open_with_vision, upload, upload_box

KEY = "sk-invented-page-screenshot-0123456789"
LOCAL = ModelSettings(model="invented-text:7b", vision_model="invented-vision:3b")
CLOUD = ModelSettings(plug=Plug.CLOUD, base_url="https://api.example.com/v1", api_key=Secret(KEY))
SMALL = ModelSettings(screenshot_max_mb=1)
TEXT = b"Bought 0.02 BTC at 94,900 yesterday; not a picture"
CUT_OFF = ModelReply(
    text="Side: buy\nPair: BT",
    record=ReplyRecord(
        model="invented-vision:3b",
        elapsed_seconds=2.0,
        prompt_tokens=30,
        reply_tokens=1024,
        finish=FinishReason.LENGTH_LIMIT,
    ),
)
EMPTY = ModelError(
    ModelErrorKind.MALFORMED_REPLY,
    f"the model server's answer {EMPTY_REPLY_WORDS}; the model wrote only its thinking",
    status=200,
)


def a_failure(kind: ModelErrorKind) -> ModelError:
    """这个函数造一个 `kind` 那种模型失败；除「回复读不成」外，错误信息的片段里夹着那把假密钥。"""
    if kind is ModelErrorKind.MALFORMED_REPLY:
        return ModelError(kind, "the answer is not marked as complete", status=200)
    return ModelError(kind, "the invented server broke", status=503, snippet=f"key {KEY}")


def opened(
    tmp_path: Path,
    *,
    settings: ModelSettings = LOCAL,
    readings: list[Step] | None = None,
    check: Check | None = None,
) -> tuple[AppTest, RoutedModel, ScriptedModel | None, Check | None]:
    """这个函数打开 Record 页，交回页面、记账用的假模型、识图模型和那个检查。

    只有用本机插头时才有识图模型和检查；识图模型依次回 `readings`。
    """
    model = RoutedModel()
    local = settings.plug is Plug.LOCAL
    vision = ScriptedModel(readings or []) if local else None
    used = (Check() if check is None else check) if local else None
    page = open_with_vision(
        model,
        SqliteStore(tmp_path / "book.sqlite3"),
        vision_model=vision,
        check=used,
        settings=settings,
    )
    return page, model, vision, used


def nothing_kept(page: AppTest, model: RoutedModel) -> None:
    """这个函数查失败后什么都没留下。

    没有异常和文本框，上传框空着能用，表是空的，记账用的模型一次没被问。
    """
    assert not page.exception
    assert len(page.text_area) == 0
    box = upload_box(page)
    assert not box.disabled
    assert box.value is None
    assert shown_table(page) == []
    calls = (model.screen, model.extraction, model.questions, model.answers, model.pictures)
    assert all(scripted.calls == [] for scripted in calls)


# --- 什么都还没问之前 ------------------------------------------------------------


def test_the_cloud_plug_says_so_and_sends_nothing(tmp_path: Path) -> None:
    """用云端插头时传一张 PNG，程序说截图只在本机插头下念，什么都没发出去，也没有残留。

    页面上找不到那把假密钥。
    """
    page, model, _, _ = opened(tmp_path, settings=CLOUD)

    page = upload(page, PNG)

    expected = UploadNotRead(UploadProblem.CLOUD_PLUG, len(PNG), CLOUD.screenshot_max_mb)
    assert program_said(page) == [screenshot_not_read(expected, CLOUD)]
    nothing_kept(page, model)
    assert KEY not in every_text(page)


def test_a_file_one_byte_over_the_limit_says_so_and_asks_nothing(tmp_path: Path) -> None:
    """上限设成 1 MB 时传一个比 1 MB 多 1 字节的文件，程序说文件太大，话里写「1.01 MB」。

    识图模型一次没被问，也没去问服务器有没有这个模型。
    """
    data = PNG + b"\0" * (BYTES_PER_MB + 1 - len(PNG))
    page, model, vision, check = opened(tmp_path, settings=SMALL)

    page = upload(page, data)

    expected = UploadNotRead(UploadProblem.TOO_LARGE, BYTES_PER_MB + 1, 1)
    assert program_said(page) == [screenshot_not_read(expected, SMALL)]
    assert "1.01 MB" in program_said(page)[0]
    nothing_kept(page, model)
    assert vision is not None and check is not None
    assert (vision.calls, check.asked) == ([], 0)


@pytest.mark.parametrize(
    ("data", "name", "kind"),
    [
        (TEXT, "order.png", "image/png"),
        (b"", "order.png", "image/png"),
        (b"GIF89a invented", "order.gif", "image/gif"),
    ],
    ids=["text named as a png", "an empty file", "a gif"],
)
def test_a_file_that_is_neither_a_png_nor_a_jpeg_says_so_and_asks_nothing(
    tmp_path: Path, data: bytes, name: str, kind: str
) -> None:
    """三种文件各传一次：文字冒充的 PNG、空文件、GIF，程序都说这不是 PNG 或 JPEG。

    识图模型一次没被问，也没去问服务器有没有这个模型。
    """
    page, model, vision, check = opened(tmp_path)

    page = upload(page, data, name=name, kind=kind)

    expected = UploadNotRead(UploadProblem.NOT_A_PICTURE, len(data), LOCAL.screenshot_max_mb)
    assert program_said(page) == [screenshot_not_read(expected, LOCAL)]
    nothing_kept(page, model)
    assert vision is not None and check is not None
    assert (vision.calls, check.asked) == ([], 0)


# --- 问过服务器，没有发图片 ------------------------------------------------------


def test_a_server_without_the_vision_model_says_so_and_sends_no_picture(tmp_path: Path) -> None:
    """服务器说没有识图模型时，程序说没有，话里点名 invented-vision:3b；图片没发出去。

    服务器只被问了一次。
    """
    page, model, vision, check = opened(tmp_path, check=Check(VisionModelPresence.MISSING))

    page = upload(page, PNG)

    expected = UploadNotRead(UploadProblem.VISION_MODEL_MISSING, len(PNG), LOCAL.screenshot_max_mb)
    assert program_said(page) == [screenshot_not_read(expected, LOCAL)]
    assert "invented-vision:3b" in program_said(page)[0]
    nothing_kept(page, model)
    assert vision is not None and check is not None
    assert (vision.calls, check.asked) == ([], 1)


@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_a_server_that_cannot_be_asked_says_how_and_sends_no_picture(
    tmp_path: Path, kind: ModelErrorKind
) -> None:
    """问服务器有没有识图模型时出了六种模型失败之一，各一组，程序说没能问成。

    话是 `failure_words` 里对应那种的原话；图片没发出去，识图模型一次没被问。
    """
    error = a_failure(kind)
    page, model, vision, _ = opened(tmp_path, check=Check(error))

    page = upload(page, PNG)

    expected = UploadNotRead(
        UploadProblem.VISION_MODEL_UNCHECKED, len(PNG), LOCAL.screenshot_max_mb, error=error
    )
    assert program_said(page) == [screenshot_not_read(expected, LOCAL)]
    nothing_kept(page, model)
    assert vision is not None and vision.calls == []


# --- 图片发出去了，什么都没念出来 -------------------------------------------------


@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_a_model_failure_while_reading_is_said_for_the_vision_model(
    tmp_path: Path, kind: ModelErrorKind
) -> None:
    """识图模型念图时出了六种模型失败之一，各一组，程序只说一句话。

    话里点名 invented-vision:3b，不提抽取买卖的 invented-text:7b；识图模型只被问了一次。
    """
    error = a_failure(kind)
    page, model, vision, _ = opened(tmp_path, readings=[error])

    page = upload(page, PNG)

    expected = UploadNotRead(
        UploadProblem.MODEL_FAILED, len(PNG), LOCAL.screenshot_max_mb, error=error
    )
    (sentence,) = program_said(page)
    assert sentence == screenshot_not_read(expected, LOCAL)
    assert "invented-vision:3b" in sentence
    assert "invented-text:7b" not in sentence
    nothing_kept(page, model)
    assert vision is not None and len(vision.calls) == 1


def test_an_empty_reading_says_so(tmp_path: Path) -> None:
    """识图模型什么字都没念出来（只写了它的思考）时，程序说念出来是空的，没有残留。"""
    page, model, _, _ = opened(tmp_path, readings=[EMPTY])

    page = upload(page, PNG)

    expected = UploadNotRead(UploadProblem.EMPTY, len(PNG), LOCAL.screenshot_max_mb)
    assert program_said(page) == [screenshot_not_read(expected, LOCAL)]
    nothing_kept(page, model)


def test_a_reading_cut_off_says_so(tmp_path: Path) -> None:
    """识图模型念到一半碰上回复长度上限被截断时，程序说被截断了，没有残留。"""
    page, model, _, _ = opened(tmp_path, readings=[CUT_OFF])

    page = upload(page, PNG)

    expected = UploadNotRead(UploadProblem.CUT_OFF, len(PNG), LOCAL.screenshot_max_mb)
    assert program_said(page) == [screenshot_not_read(expected, LOCAL)]
    nothing_kept(page, model)


def test_after_a_failure_the_same_file_can_be_uploaded_again_and_read(tmp_path: Path) -> None:
    """第一次被截断后，把同一张 PNG 再传一次，这回念成了，读出框里是「Side: buy」。

    识图模型一共被问了两次。
    """
    page, _, vision, _ = opened(tmp_path, readings=[CUT_OFF, "Side: buy"])
    page = upload(page, PNG)

    page = upload(page, PNG)

    assert not page.exception
    assert page.text_area[0].value == "Side: buy"
    assert vision is not None and len(vision.calls) == 2


# --- 密钥不会出现 ----------------------------------------------------------------------


def test_no_failure_ever_shows_the_key(tmp_path: Path) -> None:
    """设置里有一把假密钥，连传四个会失败的文件。

    依次是服务器出错、念出来是空、被截断、不是图片。程序说了四句话，这四句和整页都找不到假密钥。
    """
    keyed = ModelSettings(api_key=Secret(KEY))
    error = ModelError(
        ModelErrorKind.SERVER_ERROR, "turned down", status=400, snippet=f"bad key {KEY}"
    )
    page, _, _, _ = opened(
        tmp_path, settings=keyed, readings=[error, EMPTY, CUT_OFF], check=Check()
    )
    for data in (PNG, PNG, PNG, TEXT):
        page = upload(page, data)

    assert len(program_said(page)) == 4
    assert KEY not in "\n".join(program_said(page))
    assert KEY not in every_text(page)


# --- 截图区画在哪 -----------------------------------------------------------------------


def test_parts_handed_in_without_a_vision_model_show_no_upload_box(tmp_path: Path) -> None:
    """交进来的零件里没有识图模型（用的是默认的本机设置）时，Record 页不画上传框。"""
    page = open_page(RoutedModel(), SqliteStore(tmp_path / "book.sqlite3"))

    assert len(page.file_uploader) == 0
