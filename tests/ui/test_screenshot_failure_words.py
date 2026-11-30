"""这个文件测上传的截图没能念成时，程序在聊天里说的每一句话。

截图每一种没念成的原因都有自己的一句话；以后新增一种原因，没写这句话就会在这里失败。
每句话说出了什么事、能做什么。文件只比上限多 1 字节，显示的大小也比上限大。
模型失败时点名识图模型，不提抽取买卖的模型。
状态 400 和回复不合约定的格式，对识图模型各有自己的话。
任何一句话里都没有密钥。它存在是为了防提示写错、写漏，或把密钥带出来。值都是编的。
"""

from __future__ import annotations

import dataclasses

import pytest

from ledger_hand.flows.uploading import BYTES_PER_MB, UploadNotRead, UploadProblem
from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.settings import ModelSettings, Secret
from ledger_hand.ui import sayings
from ledger_hand.ui.failure_words import (
    MODEL_FAILURES,
    MODEL_FAILURES_BY_STATUS,
    SCREENSHOT_FAILURES,
    model_trouble,
    screenshot_not_read,
    vision_trouble,
)
from tests.ui.test_failure_words import says_what_to_do

KEY = "sk-invented-screenshot-words-0123456789"
SETTINGS = ModelSettings(
    base_url="http://127.0.0.1:59999",
    model="invented-text:7b",
    vision_model="invented-vision:3b",
    api_key=Secret(KEY),
    timeout_seconds=45.5,
)
# 带着模型错误一起出现的两种原因。
WITH_AN_ERROR = (UploadProblem.VISION_MODEL_UNCHECKED, UploadProblem.MODEL_FAILED)


def not_read(
    problem: UploadProblem,
    *,
    error: ModelError | None = None,
    size: int = 2_000_000,
    limit: int = 20,
) -> UploadNotRead:
    """这个函数造一份「截图没念成」的说明。

    原因是 `problem`，文件大小 `size` 字节，上限 `limit` MB。
    """
    return UploadNotRead(problem, size, limit, error=error)


def every_sentence() -> list[str]:
    """这个函数列出每种原因的那句话。

    带模型错误的两种原因，再配上每种模型失败和四种状态（无、400、401、500）。
    """
    sentences = [
        screenshot_not_read(not_read(problem), SETTINGS)
        for problem in UploadProblem
        if problem not in WITH_AN_ERROR
    ]
    for problem in WITH_AN_ERROR:
        for kind in ModelErrorKind:
            for status in (None, 400, 401, 500):
                error = ModelError(kind, "invented", status=status, snippet=f"key {KEY}")
                sentences.append(screenshot_not_read(not_read(problem, error=error), SETTINGS))
    return sentences


# --- 每种原因都有自己的一句话 ---------------------------------------------------


def test_every_problem_has_its_own_sentence() -> None:
    """每种没念成的原因都有话，而且配上同一个超时错误后，各原因的话彼此不同。"""
    assert set(SCREENSHOT_FAILURES) == set(UploadProblem)
    error = ModelError(ModelErrorKind.TIMED_OUT, "slow")
    sentences = [
        screenshot_not_read(not_read(problem, error=error), SETTINGS) for problem in UploadProblem
    ]
    assert len(set(sentences)) == len(sentences)


def test_each_sentence_ends_says_what_to_do_and_leaves_nothing_unfilled() -> None:
    """每一句都以句号结尾，带一个提示下一步的词，没有没填的花括号。"""
    for sentence in every_sentence():
        assert sentence.endswith("."), sentence
        assert says_what_to_do(sentence), sentence
        assert "{" not in sentence and "}" not in sentence, sentence


def test_no_sentence_holds_the_key() -> None:
    """上面每一句，加上截图念好、在等、被丢掉的三句话，里面都没有那把假密钥。"""
    for sentence in [*every_sentence(), *_sayings()]:
        assert KEY not in sentence, sentence


def _sayings() -> list[str]:
    """这个函数列出截图念好了、截图还在等、截图被丢掉了这三句话。"""
    return [sayings.screenshot_read(), sayings.screenshot_waiting(), sayings.screenshot_dropped()]


def test_the_sayings_of_a_screenshot_say_what_to_do() -> None:
    """念好了、还在等、被丢掉这三句话彼此不同，都以句号结尾。

    前两句含「Continue」和「Drop」，说明下一步可以点哪个。
    """
    sentences = _sayings()

    assert len(set(sentences)) == len(sentences)
    assert all(sentence.endswith(".") for sentence in sentences)
    assert all("Continue" in sentence for sentence in sentences[:2])
    assert "Drop" in sentences[0] and "Drop" in sentences[1]


# --- 每句话说了什么 -------------------------------------------------------------


def test_the_cloud_plug_names_the_plug_setting_and_says_typing_works() -> None:
    """用云端插头时的那句话点名插头那项设置，说什么都没发出去。

    话里还说在聊天里打字照常能记。
    """
    sentence = screenshot_not_read(not_read(UploadProblem.CLOUD_PLUG), SETTINGS)

    assert "LEDGER_HAND_MODEL_PLUG" in sentence
    assert "nothing was sent" in sentence
    assert "Typing a trade in the chat works" in sentence


def test_a_file_too_large_says_its_size_and_the_limit_in_mb() -> None:
    """25,000,000 字节的文件超过 20 MB 的上限，话里写「23.85 MB」和「limit of 20 MB」。

    还点名截图大小上限那项设置，并说什么都没发出去。
    """
    sentence = screenshot_not_read(
        not_read(UploadProblem.TOO_LARGE, size=25_000_000, limit=20), SETTINGS
    )

    assert "23.85 MB" in sentence
    assert "limit of 20 MB" in sentence
    assert "LEDGER_HAND_MODEL_SCREENSHOT_MAX_MB" in sentence
    assert "nothing was sent" in sentence


@pytest.mark.parametrize("limit", [1, 20, 200])
def test_one_byte_over_the_limit_shows_over_it(limit: int) -> None:
    """上限是 1、20、200 MB 三组：文件比上限多 1 字节时，话里写的大小是「上限.01」。

    这个数比上限大，不会因为四舍五入显示成和上限一样。
    """
    sentence = screenshot_not_read(
        not_read(UploadProblem.TOO_LARGE, size=limit * BYTES_PER_MB + 1, limit=limit), SETTINGS
    )

    shown = sentence.split("The file is ")[1].split(" MB")[0]
    assert shown == f"{limit}.01"
    assert float(shown) > limit


def test_not_a_picture_says_only_png_and_jpeg_judged_by_what_it_holds() -> None:
    """文件不是图片时，话里说它既不是 PNG 也不是 JPEG，是看内容判断的、不看文件名。

    话里还说什么都没发出去。
    """
    sentence = screenshot_not_read(not_read(UploadProblem.NOT_A_PICTURE), SETTINGS)

    assert "neither a PNG nor a JPEG" in sentence
    assert "not by its name" in sentence or "rather than by its name" in sentence
    assert "nothing was sent" in sentence


def test_a_missing_vision_model_names_it_its_setting_and_how_to_install_it() -> None:
    """服务器上没有识图模型时，话里写服务器地址、识图模型名、它的设置项和安装命令。

    话里说这是识图模型、不是抽取买卖的模型，而且没有出现抽取买卖的那个模型名。
    """
    sentence = screenshot_not_read(not_read(UploadProblem.VISION_MODEL_MISSING), SETTINGS)

    assert "http://127.0.0.1:59999" in sentence
    assert "invented-vision:3b" in sentence
    assert "LEDGER_HAND_MODEL_VISION_NAME" in sentence
    assert "ollama pull invented-vision:3b" in sentence
    assert "not the model that extracts" in sentence
    assert "invented-text:7b" not in sentence


def test_an_empty_reading_and_a_cut_off_one_point_at_the_longest_reply_and_thinking() -> None:
    """念出来是空的、和念到一半被截断的这两句话，都点名最长回复和先想这两项设置。

    两句话都说什么都没记下。
    """
    for problem in (UploadProblem.EMPTY, UploadProblem.CUT_OFF):
        sentence = screenshot_not_read(not_read(problem), SETTINGS)

        assert "LEDGER_HAND_MODEL_MAX_REPLY_TOKENS" in sentence, problem
        assert "LEDGER_HAND_MODEL_THINK" in sentence, problem
        assert "nothing was recorded" in sentence, problem


def test_an_empty_reading_is_not_followed_by_the_malformed_reply_sentence() -> None:
    """念出来是空的，即使带着一个「回复格式不对」的错误，说的话也和不带错误时一模一样。"""
    error = ModelError(ModelErrorKind.MALFORMED_REPLY, "the answer has an empty reply")

    sentence = screenshot_not_read(not_read(UploadProblem.EMPTY, error=error), SETTINGS)

    assert sentence == screenshot_not_read(not_read(UploadProblem.EMPTY), SETTINGS)


# --- 模型失败时点名识图模型 ---------------------------------------------------------


@pytest.mark.parametrize("problem", WITH_AN_ERROR)
@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_a_model_failure_names_the_vision_model_and_never_the_one_that_extracts(
    problem: UploadProblem, kind: ModelErrorKind
) -> None:
    """两种带模型错误的原因、六种模型失败，各一组。

    话里是识图模型名，没有抽取买卖的模型名。
    """
    error = ModelError(kind, "invented", status=None)

    sentence = screenshot_not_read(not_read(problem, error=error), SETTINGS)

    assert "invented-vision:3b" in sentence
    assert "invented-text:7b" not in sentence


@pytest.mark.parametrize("problem", WITH_AN_ERROR)
def test_it_says_where_it_went_wrong_then_the_failure(problem: UploadProblem) -> None:
    """服务器连不上时，先说是在哪一步出的错，再接那种失败对识图模型的话。

    问服务器那步说「could not be asked」，念图那步说「reading」；两句都含「Ollama is running」。
    """
    error = ModelError(ModelErrorKind.UNREACHABLE, "refused")

    sentence = screenshot_not_read(not_read(problem, error=error), SETTINGS)

    where = "could not be asked" if problem is UploadProblem.VISION_MODEL_UNCHECKED else "reading"
    assert where in sentence
    assert sentence.endswith(vision_trouble(error, SETTINGS))
    assert "Ollama is running" in sentence


@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_a_server_that_cannot_be_asked_is_followed_by_the_kinds_own_sentence(
    kind: ModelErrorKind,
) -> None:
    """问服务器有没有识图模型时出了六种失败之一（服务器出错时状态是 400），各一组。

    话的结尾是那种失败对一般模型的原话，模型名换成识图模型名。
    """
    error = ModelError(
        kind, "invented", status=400 if kind is ModelErrorKind.SERVER_ERROR else None
    )
    vision = dataclasses.replace(SETTINGS, model=SETTINGS.vision_model)

    sentence = screenshot_not_read(
        not_read(UploadProblem.VISION_MODEL_UNCHECKED, error=error), SETTINGS
    )

    assert sentence.endswith(model_trouble(error, vision))


def test_a_vision_model_the_server_does_not_have_while_reading_is_named_to_install() -> None:
    """念图时服务器说没有这个模型，话里写出安装识图模型的命令。

    话里没有抽取买卖的模型名。
    """
    error = ModelError(ModelErrorKind.MODEL_NOT_FOUND, "no model", status=404)

    sentence = vision_trouble(error, SETTINGS)

    assert "ollama pull invented-vision:3b" in sentence
    assert "invented-text:7b" not in sentence


def test_status_400_has_its_own_sentence_for_the_vision_model() -> None:
    """服务器回状态 400 时，对识图模型说的话和对一般模型的不同。
    识图的话不含「reply table」，改说「can see pictures」。
    话里点名识图模型那项设置，写「(status 400)」和服务器的原话。
    """
    error = ModelError(ModelErrorKind.SERVER_ERROR, "turned down", status=400, snippet="bad")

    sentence = vision_trouble(error, SETTINGS)
    for_a_passage = model_trouble(error, SETTINGS)

    assert sentence != for_a_passage
    assert "reply table" in MODEL_FAILURES_BY_STATUS[(ModelErrorKind.SERVER_ERROR, 400)]
    assert "reply table" not in sentence
    assert "can see pictures" in sentence
    assert "LEDGER_HAND_MODEL_VISION_NAME" in sentence
    assert "(status 400)" in sentence
    assert '"bad"' in sentence


def test_a_reply_not_in_the_agreed_form_has_its_own_sentence_for_the_vision_model() -> None:
    """回复不合约定的格式时，对识图模型说的话和对一般模型的不同。

    一般模型的话里有「another way」，识图的话里没有「another way」，也没有「passage」。
    """
    error = ModelError(ModelErrorKind.MALFORMED_REPLY, "is not marked as complete")

    sentence = vision_trouble(error, SETTINGS)

    assert sentence != model_trouble(error, SETTINGS)
    assert "another way" in MODEL_FAILURES[ModelErrorKind.MALFORMED_REPLY]
    assert "another way" not in sentence
    assert "passage" not in sentence


def test_the_key_written_back_by_a_server_is_hidden() -> None:
    """服务器的错误回话里原样带着那把假密钥时，程序说的话里也没有它。"""
    error = ModelError(ModelErrorKind.SERVER_ERROR, "turned down", status=400, snippet=KEY)

    sentence = screenshot_not_read(not_read(UploadProblem.MODEL_FAILED, error=error), SETTINGS)

    assert KEY not in sentence
