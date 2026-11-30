"""这个文件测上传截图后读图之前的几道检查，以及读图本身。
检查按顺序走，碰到第一个没过的就停。
依次是：插头、大小、文件开头的字节是不是 PNG 或 JPEG、模型服务有没有视觉模型。
都过了才读图。前三道不问视觉模型，也不问服务器；第四道只问有没有这个模型，不送图。
它存在是为了防检查顺序错、没过却照读，或没读成时原因说错。字节、回复和名字都是编的。
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from evals.compare_models import _EMPTY_REPLY
from ledger_hand.extraction.picture_reading import PictureNotRead, PictureRead, ReadingProblem
from ledger_hand.flows.uploading import (
    _READING_PROBLEMS,
    BYTES_PER_MB,
    EMPTY_REPLY_WORDS,
    UploadNotRead,
    UploadProblem,
    UploadRead,
    VisionModelPresence,
    read_upload,
)
from ledger_hand.ports import (
    FinishReason,
    ModelError,
    ModelErrorKind,
    ModelReply,
    PictureKind,
    ReplyRecord,
)
from ledger_hand.settings import ModelSettings, Plug
from tests.fakes.scripted_model import ScriptedModel

PNG = b"\x89PNG\r\n\x1a\n" + b"invented picture bytes" * 3
JPEG = b"\xff\xd8\xff\xe0" + b"invented picture bytes" * 3
TEXT = b"Bought 0.02 BTC, not a picture at all"
# 比 1 MB 略长的一段文字。
LONG_TEXT = TEXT * (1_048_576 // len(TEXT) + 1)
READ = "Side: buy\nPair: BTC/USDT\nFilled: 0.02 BTC\n"
LOCAL = ModelSettings()
CLOUD = ModelSettings(plug=Plug.CLOUD, base_url="https://api.example.com/v1")


class Check:
    """这个类代替「问服务器有没有视觉模型」：叫它说什么就说什么，并数一共被问了几次。"""

    def __init__(self, answer: VisionModelPresence | ModelError = VisionModelPresence.PRESENT):
        self.answer = answer
        self.asked = 0

    def __call__(self) -> VisionModelPresence:
        """这个方法被问一次就记一次；给的是错误就抛出，否则返回有或没有。"""
        self.asked += 1
        if isinstance(self.answer, ModelError):
            raise self.answer
        return self.answer


def taken(
    data: bytes,
    *,
    settings: ModelSettings = LOCAL,
    model: ScriptedModel | None = None,
    check: Check | None = None,
) -> tuple[object, ScriptedModel, Check]:
    """这个函数把 `data` 当作上传的截图交给 `read_upload`，返回结果、用到的假视觉模型和假检查。"""
    used_model = ScriptedModel([READ]) if model is None else model
    used_check = Check() if check is None else check
    outcome = read_upload(data, settings, vision_model=used_model, check=used_check)
    return outcome, used_model, used_check


def limited(megabytes: int) -> ModelSettings:
    """这个函数造一份设置：本地插头，截图上限是 `megabytes` MB。"""
    return ModelSettings(screenshot_max_mb=megabytes)


def png_of(size: int) -> bytes:
    """这个函数造一个以 PNG 开头、总共 `size` 字节的假文件。"""
    return PNG + b"\0" * (size - len(PNG))


def cut_off() -> ModelReply:
    """这个函数造视觉模型的一次回复：回复写到最长限度就被截断了。"""
    record = ReplyRecord(
        model="invented-vision",
        elapsed_seconds=1.5,
        prompt_tokens=20,
        reply_tokens=1024,
        finish=FinishReason.LENGTH_LIMIT,
    )
    return ModelReply(text="Side: buy\nPair: BT", record=record)


# --- 读成了 ----------------------------------------------------------------


def test_a_png_is_read_and_the_reading_comes_back_whole() -> None:
    """上传一个 PNG，检查都过了：读成了，读出的文字和版本「read-1」都交回。
    服务器被问了 1 次，视觉模型收到的就是这个 PNG。
    """
    outcome, model, check = taken(PNG)

    assert isinstance(outcome, UploadRead)
    assert isinstance(outcome.reading, PictureRead)
    assert outcome.reading.text == READ
    assert outcome.reading.version == "read-1"
    assert check.asked == 1
    (call,) = model.calls
    (picture,) = call.pictures
    assert (picture.data, picture.kind) == (PNG, PictureKind.PNG)


def test_a_jpeg_is_read_too() -> None:
    """上传 JPEG 也读成了，视觉模型收到的图种类是 JPEG。"""
    outcome, model, _ = taken(JPEG)

    assert isinstance(outcome, UploadRead)
    assert model.calls[0].pictures[0].kind is PictureKind.JPEG


def test_the_name_and_the_type_the_browser_gave_play_no_part() -> None:
    """只交进去字节，文件名和浏览器给的类型到不了检查那里。
    一段普通文字当作上传，被判成不是图片。
    """
    outcome, _, _ = taken(TEXT)

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is UploadProblem.NOT_A_PICTURE


# --- 每一种没读成的原因，以及不需要时什么都不问 ---------------------------


def test_the_cloud_plug_reads_nothing_and_asks_nothing() -> None:
    """设置选了云端插头时，不读图，原因是云端插头不送图，附上文件大小和上限。
    视觉模型和服务器都没问。
    """
    outcome, model, check = taken(PNG, settings=CLOUD)

    assert outcome == UploadNotRead(UploadProblem.CLOUD_PLUG, len(PNG), CLOUD.screenshot_max_mb)
    assert (model.calls, check.asked) == ([], 0)


def test_the_cloud_plug_needs_no_vision_model_and_no_check() -> None:
    """云端插头时，视觉模型和检查都可以不给，结果仍是云端插头不送图。"""
    outcome = read_upload(PNG, CLOUD, vision_model=None, check=None)

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is UploadProblem.CLOUD_PLUG


def test_a_file_of_exactly_the_limit_is_taken_and_one_byte_more_is_not() -> None:
    """上限 1 MB 时，正好 1048576 字节的文件收下；多一个字节就是太大。
    太大的那个，视觉模型和服务器都没问。
    """
    exactly, _, _ = taken(png_of(BYTES_PER_MB), settings=limited(1))
    over, model, check = taken(png_of(BYTES_PER_MB + 1), settings=limited(1))

    assert isinstance(exactly, UploadRead)
    assert over == UploadNotRead(UploadProblem.TOO_LARGE, BYTES_PER_MB + 1, 1)
    assert (model.calls, check.asked) == ([], 0)


def test_a_megabyte_is_counted_as_streamlit_counts_its_own_limit() -> None:
    """1 MB 按 1048576 字节算，和 Streamlit 自己算上传上限的办法一样。"""
    assert BYTES_PER_MB == 1_048_576


@pytest.mark.parametrize(
    "data",
    [TEXT, b"", b"GIF89a invented", b"\x89PN", b"\xff\xd8"],
    ids=["text", "empty", "gif", "half a png start", "half a jpeg start"],
)
def test_anything_but_a_png_or_a_jpeg_is_not_a_picture_and_asks_nothing(data: bytes) -> None:
    """文字、空文件、GIF、只有半截 PNG 开头、只有半截 JPEG 开头，都不是图片。
    视觉模型和服务器都没问。
    """
    outcome, model, check = taken(data)

    assert outcome == UploadNotRead(UploadProblem.NOT_A_PICTURE, len(data), LOCAL.screenshot_max_mb)
    assert (model.calls, check.asked) == ([], 0)


def test_a_server_without_the_vision_model_is_shown_no_picture() -> None:
    """服务器说没有视觉模型时，不送图，原因是服务器没有这个模型，没有附错误。
    服务器被问了 1 次，视觉模型没被叫。
    """
    outcome, model, check = taken(PNG, check=Check(VisionModelPresence.MISSING))

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is UploadProblem.VISION_MODEL_MISSING
    assert outcome.error is None
    assert (model.calls, check.asked) == ([], 1)


@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_a_server_that_cannot_be_asked_is_shown_no_picture_and_its_error_is_kept(
    kind: ModelErrorKind,
) -> None:
    """问服务器有没有视觉模型时出错（每一种错误都试），不送图。
    原因是问不成，服务器给的那个错误原样带回，视觉模型没被叫。
    """
    error = ModelError(kind, "invented", status=500)

    outcome, model, _ = taken(PNG, check=Check(error))

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is UploadProblem.VISION_MODEL_UNCHECKED
    assert outcome.error is error
    assert model.calls == []


@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_a_model_failure_while_reading_keeps_the_error_and_the_reading(
    kind: ModelErrorKind,
) -> None:
    """读图时视觉模型出错（每一种错误都试），原因是模型读图失败。
    错误原样带回，读图那次的结果里也带着它，视觉模型被叫了 1 次。
    """
    error = ModelError(kind, "the invented server broke", status=503)

    outcome, model, _ = taken(PNG, model=ScriptedModel([error]))

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is UploadProblem.MODEL_FAILED
    assert outcome.error is error
    assert isinstance(outcome.reading, PictureNotRead)
    assert outcome.reading.error is error
    assert len(model.calls) == 1


def test_a_malformed_reply_that_is_not_an_empty_one_is_a_model_failure() -> None:
    """回复格式不对、但不是空回复（说回复没标记完整）时，算模型读图失败。"""
    error = ModelError(ModelErrorKind.MALFORMED_REPLY, "the answer is not marked as complete")

    outcome, _, _ = taken(PNG, model=ScriptedModel([error]))

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is UploadProblem.MODEL_FAILED


def test_an_empty_reply_is_told_by_the_plugs_words() -> None:
    """格式不对的错误里带着本地插头说空回复的那句话时，算读出来是空的，错误也带回。"""
    error = ModelError(
        ModelErrorKind.MALFORMED_REPLY,
        f"the model server's answer {EMPTY_REPLY_WORDS}; the model wrote only its thinking",
    )

    outcome, _, _ = taken(PNG, model=ScriptedModel([error]))

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is UploadProblem.EMPTY
    assert outcome.error is error


def test_the_same_words_of_another_kind_are_not_an_empty_reply() -> None:
    """同一句话出现在服务器出错（不是格式不对）的错误里时，不算空回复，算模型读图失败。"""
    error = ModelError(ModelErrorKind.SERVER_ERROR, f"it {EMPTY_REPLY_WORDS}")

    outcome, _, _ = taken(PNG, model=ScriptedModel([error]))

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is UploadProblem.MODEL_FAILED


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_a_reading_of_blank_text_is_empty(text: str) -> None:
    """读出的文字是空的、只有空格、或只有换行和制表符时，都算读出来是空的。"""
    outcome, _, _ = taken(PNG, model=ScriptedModel([text]))

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is UploadProblem.EMPTY


def test_a_reading_cut_off_is_said_as_such_with_its_call() -> None:
    """读图的回复写到最长限度被截断时，原因说是被截断，没有错误。
    结果里带着读图那次调用的记录。
    """
    reply = cut_off()

    outcome, _, _ = taken(PNG, model=ScriptedModel([reply]))

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is UploadProblem.CUT_OFF
    assert outcome.error is None
    assert outcome.reading is not None
    assert outcome.reading.problems == (ReadingProblem.CUT_OFF,)
    assert outcome.reading.calls == (reply.record,)


def test_every_problem_of_a_reply_has_its_own_problem_here() -> None:
    """读图回复可能有的每一种毛病，这里都有对应的一种没读成的原因。"""
    assert set(_READING_PROBLEMS) == set(ReadingProblem)


# --- 顺序：几种问题同时出现，只说第一种 -----------------------------------

FAILING: dict[str, Callable[[], tuple[object, ScriptedModel, Check]]] = {
    "cloud, too large and not a picture": lambda: taken(
        LONG_TEXT, settings=ModelSettings(plug=Plug.CLOUD, screenshot_max_mb=1)
    ),
    "too large and not a picture": lambda: taken(LONG_TEXT, settings=limited(1)),
    "too large, and the model is missing": lambda: taken(
        png_of(BYTES_PER_MB + 1),
        settings=limited(1),
        check=Check(VisionModelPresence.MISSING),
    ),
    "not a picture, and the server cannot be asked": lambda: taken(
        TEXT, check=Check(ModelError(ModelErrorKind.UNREACHABLE, "nobody"))
    ),
    "the model is missing, and reading would fail": lambda: taken(
        PNG,
        model=ScriptedModel([ModelError(ModelErrorKind.TIMED_OUT, "slow")]),
        check=Check(VisionModelPresence.MISSING),
    ),
}
FIRST = {
    "cloud, too large and not a picture": UploadProblem.CLOUD_PLUG,
    "too large and not a picture": UploadProblem.TOO_LARGE,
    "too large, and the model is missing": UploadProblem.TOO_LARGE,
    "not a picture, and the server cannot be asked": UploadProblem.NOT_A_PICTURE,
    "the model is missing, and reading would fail": UploadProblem.VISION_MODEL_MISSING,
}


@pytest.mark.parametrize("case", list(FAILING))
def test_when_several_steps_would_not_pass_the_first_is_said(case: str) -> None:
    """五种组合里，有几道检查都过不了时，只说排在最前面的那一个，视觉模型没被叫。
    例如云端插头、太大、不是图片同时出现，说的是云端插头不送图。
    """
    outcome, model, _ = FAILING[case]()

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is FIRST[case]
    assert model.calls == []


# --- 判断空回复的那句话 ----------------------------------------------------


def test_the_words_are_those_the_model_comparison_counts_an_empty_reply_by() -> None:
    """这里判空回复用的那句话，和比较模型的脚本里数空回复用的那句话一样。"""
    assert EMPTY_REPLY_WORDS == _EMPTY_REPLY


# --- 调用的人用错了 --------------------------------------------------------


def test_an_upload_is_bytes() -> None:
    """上传的内容不是字节（给了 `bytearray`）时，会报类型错误，说上传的应该是字节。"""
    with pytest.raises(TypeError, match="an upload is bytes"):
        read_upload(bytearray(PNG), LOCAL, vision_model=ScriptedModel([]), check=Check())  # type: ignore[arg-type]


@pytest.mark.parametrize("missing", ["vision model", "check"])
def test_the_local_plug_needs_the_vision_model_and_the_check(missing: str) -> None:
    """本地插头时，视觉模型和检查缺一个，都会报错，说本地插头读图要有这两样。"""
    model = None if missing == "vision model" else ScriptedModel([])
    check = None if missing == "check" else Check()

    with pytest.raises(ValueError, match="vision model and its check"):
        read_upload(PNG, LOCAL, vision_model=model, check=check)
