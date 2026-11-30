"""这个文件测页面上每一种失败说的那一句人话。

它存在是为了防止新增一种失败却没人配话。
测试把每个枚举走一遍，哪个成员没有句子就失败。
模型和小账（手自己存买卖的文件）的失败，每句要说出出了什么事、能做什么。
模型没人应答那一句要写出地址，某个状态码可以有自己专属的句子。
模型失败的话里不能出现密钥。另外还测一段话被拒、设置被拒、导出出错的话。
用到的值都是编的。
"""

from __future__ import annotations

from pathlib import Path
from types import MappingProxyType

import pytest

from ledger_hand.export.backup import ExportIssue, ExportProblem
from ledger_hand.extraction.passage_check import PassageProblem
from ledger_hand.flows.export_file import WriteProblem
from ledger_hand.flows.progress import Failure, Step
from ledger_hand.ports import ModelError, ModelErrorKind, StorageError, StorageErrorKind
from ledger_hand.settings import ModelSettings, Secret
from ledger_hand.ui import failure_words
from ledger_hand.ui.failure_words import (
    ASSEMBLY_FAILURES,
    MODEL_FAILURES,
    PASSAGE_REFUSALS,
    REPLY_UNREADABLE,
    STORAGE_FAILURES,
    WRITE_FAILURES,
    assembly_failed,
    book_trouble,
    export_not_marked,
    export_not_written,
    export_refused,
    model_failed,
    model_trouble,
    passage_refused,
)
from ledger_hand.wiring import AssemblyError, AssemblyProblem

KEY = "sk-invented-words-0123456789"
SETTINGS = ModelSettings(
    base_url="http://127.0.0.1:59999",
    model="invented-model:3b",
    api_key=Secret(KEY),
    timeout_seconds=45.5,
)
# 告诉人下一步能做什么的几个词。
NEXT_STEP = ("Try again", "try again", "Settings page", "Wait", "Check", "Close", "Use the")


def says_what_to_do(sentence: str) -> bool:
    """这个函数查一句话里有没有提示下一步能做什么的词。"""
    return any(words in sentence for words in NEXT_STEP)


# --- 每一种失败都有自己的那一句 ---------------------------------------------


def test_every_kind_of_model_failure_has_its_own_sentence() -> None:
    """模型的每一种失败都有话，且彼此不同。每句以句号结尾、带提示、没有没填的花括号。"""
    assert set(MODEL_FAILURES) == set(ModelErrorKind)
    sentences = [model_trouble(ModelError(kind, "invented"), SETTINGS) for kind in ModelErrorKind]
    assert len(set(sentences)) == len(sentences)
    for sentence in sentences:
        assert sentence.endswith("."), sentence
        assert says_what_to_do(sentence), sentence
        assert "{" not in sentence and "}" not in sentence, sentence


def test_every_kind_of_storage_failure_has_its_own_sentence() -> None:
    """小账的每一种失败都有话，且彼此不同。每句以句号结尾，并说能做什么或要重启程序。"""
    assert set(STORAGE_FAILURES) == set(StorageErrorKind)
    sentences = list(STORAGE_FAILURES.values())
    assert len(set(sentences)) == len(sentences)
    for sentence in sentences:
        assert sentence.endswith("."), sentence
        assert says_what_to_do(sentence) or "start the program again" in sentence, sentence


def test_every_passage_refusal_every_assembly_problem_and_every_write_problem_is_said() -> None:
    """一段话被拒的每种原因、建零件的每种问题、写文件的每种问题，话表里都有一句。"""
    assert set(PASSAGE_REFUSALS) == set(PassageProblem)
    assert set(ASSEMBLY_FAILURES) == set(AssemblyProblem)
    assert set(WRITE_FAILURES) == set(WriteProblem)


# --- 模型 -------------------------------------------------------------------


def test_nobody_answering_names_the_address_and_ollama() -> None:
    """模型没人应答时，话里写出地址「http://127.0.0.1:59999」。

    话里还提醒查 Ollama 在不在跑，并指向 Settings 页。
    """
    sentence = model_trouble(ModelError(ModelErrorKind.UNREACHABLE, "refused"), SETTINGS)

    assert "http://127.0.0.1:59999" in sentence
    assert "Ollama is running" in sentence
    assert "Settings page" in sentence


def test_a_timeout_names_the_time_allowed_and_the_first_slow_call() -> None:
    """超时的话写出允许的 45.5 秒、说第一次调用会慢，并建议去 Settings 页多给些时间。"""
    sentence = model_trouble(ModelError(ModelErrorKind.TIMED_OUT, "slow"), SETTINGS)

    assert "45.5 seconds" in sentence
    assert "first call" in sentence
    assert "more time on the Settings page" in sentence


def test_a_model_not_found_names_the_model_and_how_to_install_it() -> None:
    """找不到模型时，话里写出模型名「invented-model:3b」。

    话里还有装它的命令「ollama pull invented-model:3b」。
    """
    sentence = model_trouble(ModelError(ModelErrorKind.MODEL_NOT_FOUND, "no model"), SETTINGS)

    assert "invented-model:3b" in sentence
    assert "ollama pull invented-model:3b" in sentence


def test_rate_limiting_says_to_wait_and_try_again() -> None:
    """状态 429（调用太频繁）时，话里说调用太频繁，请等一会儿再试。"""
    sentence = model_trouble(ModelError(ModelErrorKind.RATE_LIMITED, "429", status=429), SETTINGS)

    assert "called too often" in sentence
    assert "Wait a little, then try again" in sentence


def test_a_server_error_names_its_status_when_there_is_one() -> None:
    """服务器报错带状态 503 时，话里有「(status 503)」；没有状态时，话里没有「status」这个词。"""
    with_status = model_trouble(
        ModelError(ModelErrorKind.SERVER_ERROR, "oops", status=503), SETTINGS
    )
    without = model_trouble(ModelError(ModelErrorKind.SERVER_ERROR, "oops"), SETTINGS)

    assert "(status 503)" in with_status
    assert "status" not in without


def test_a_status_code_can_have_a_sentence_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    """给状态 401 配一句专属的话后，401 说这句并填上地址。

    状态 500 仍说服务器报错的通用话，带着「status 500」。
    """
    own = {(ModelErrorKind.SERVER_ERROR, 401): "The server at {address} did not take the key."}
    monkeypatch.setattr(failure_words, "MODEL_FAILURES_BY_STATUS", MappingProxyType(own))

    for_401 = model_trouble(ModelError(ModelErrorKind.SERVER_ERROR, "no", status=401), SETTINGS)
    for_500 = model_trouble(ModelError(ModelErrorKind.SERVER_ERROR, "no", status=500), SETTINGS)

    assert for_401 == "The server at http://127.0.0.1:59999 did not take the key."
    assert for_500 == MODEL_FAILURES[ModelErrorKind.SERVER_ERROR].format(
        address="", model="", seconds="", status=" (status 500)"
    )


def test_only_400_401_and_403_have_a_sentence_of_their_own() -> None:
    """本机插头用的专属状态话表里，服务器报错只有 400、401、403 这三个状态有自己的句子。"""
    assert set(failure_words.MODEL_FAILURES_BY_STATUS) == {
        (ModelErrorKind.SERVER_ERROR, 400),
        (ModelErrorKind.SERVER_ERROR, 401),
        (ModelErrorKind.SERVER_ERROR, 403),
    }


@pytest.mark.parametrize("step", [Step.SCREENING, Step.EXTRACTION])
@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_a_passage_that_failed_says_so_then_what_happened(step: Step, kind: ModelErrorKind) -> None:
    """一段话在筛选或抽取这一步遇到模型的每一种失败，话先说这一步没拿到可用回复。

    话里说没记任何东西，结尾是这种失败本身的那句话。
    """
    said = model_failed(Failure(step, ModelError(kind, "invented")), SETTINGS)

    assert said.startswith(f"The model gave no usable reply while {step.value}, ")
    assert "nothing was recorded" in said
    assert said.endswith(model_trouble(ModelError(kind, "invented"), SETTINGS))


def test_replies_that_cannot_be_read_as_a_table_are_said_apart() -> None:
    """抽取这一步的回答读不成表时，单独说「读不成表」那一句，并说没记任何东西。"""
    said = model_failed(Failure(Step.EXTRACTION, None, ("not valid JSON",)), SETTINGS)

    assert said.endswith(REPLY_UNREADABLE)
    assert "nothing was recorded" in said


@pytest.mark.parametrize("status", [None, 400, 401, 403, 429, 500, 503])
@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_no_sentence_holds_the_key(kind: ModelErrorKind, status: int | None) -> None:
    """模型每一种失败配上 7 种状态（含没有状态），两种话里都不出现密钥。"""
    # 即使报错自己的话里带着密钥（插头其实不会让它带），说出来的话里也没有密钥。
    error = ModelError(kind, f"the server said {KEY}", status=status, snippet=KEY)

    assert KEY not in model_trouble(error, SETTINGS)
    assert KEY not in model_failed(Failure(Step.SCREENING, error), SETTINGS)


# --- 一段话 ---------------------------------------------------------------------


def test_an_empty_passage_is_said_as_it_always_was() -> None:
    """一段话是空的，说「Nothing was sent to the model: the passage is empty.」，和以前一样。"""
    assert passage_refused(PassageProblem.EMPTY) == (
        "Nothing was sent to the model: the passage is empty."
    )


def test_a_passage_too_long_names_the_limit_and_what_to_do() -> None:
    """一段话太长，话里写出上限「16,384 characters」，并说把它拆成几段短的。"""
    said = passage_refused(PassageProblem.TOO_LONG)

    assert said.startswith("Nothing was sent to the model: ")
    assert "16,384 characters" in said
    assert "Split it into shorter passages" in said


def test_a_passage_that_is_not_valid_text_says_what_to_do() -> None:
    """一段话不是有效文字，话里说「not valid text」，并说重新打一遍。"""
    said = passage_refused(PassageProblem.NOT_VALID_TEXT)

    assert "not valid text" in said
    assert "Type it again" in said


# --- 小账 ------------------------------------------------------------------------


@pytest.mark.parametrize("kind", list(StorageErrorKind))
def test_the_book_failing_is_said_with_its_own_words_and_path(kind: StorageErrorKind) -> None:
    """小账每一种失败，话先说这种失败的那句，再带上出错的文件路径。"""
    error = StorageError(kind, "the book (/invented/data/ledger-hand-book.sqlite3): invented")

    said = book_trouble(error)

    assert said.startswith(STORAGE_FAILURES[kind])
    assert "/invented/data/ledger-hand-book.sqlite3" in said


def test_a_book_of_a_newer_version_is_left_alone_and_says_what_to_do() -> None:
    """小账是新版本程序写的，话说本程序不碰它，并提到「LEDGER_HAND_DATA_DIR」。"""
    sentence = STORAGE_FAILURES[StorageErrorKind.NEWER_VERSION]

    assert "newer version of this program" in sentence
    assert "does not touch it" in sentence
    assert "LEDGER_HAND_DATA_DIR" in sentence


# --- 设置和程序的零件 ----------------------------------------------------------


def test_a_refused_change_names_the_setting_and_its_rule_and_changes_nothing() -> None:
    """一项设置的改动被拒，话以「Not applied:」开头，写出设置名和它的规矩，并说设置没有被改。"""
    error = AssemblyError(
        AssemblyProblem.CHANGE_REFUSED,
        "LEDGER_HAND_MODEL_TEMPERATURE: '-1' is not a plain number such as 0.5",
    )

    assert assembly_failed(error) == (
        "Not applied: LEDGER_HAND_MODEL_TEMPERATURE: '-1' is not a plain number such as 0.5. "
        "The settings were not changed."
    )


def test_a_refused_environment_variable_says_the_program_cannot_start_and_what_to_do() -> None:
    """环境变量里的设置被拒，话说程序启动不了，写出是哪一项，并说改好后重新启动。"""
    error = AssemblyError(AssemblyProblem.SETTING_REFUSED, "LEDGER_HAND_MODEL_TOP_P: refused")

    said = assembly_failed(error)

    assert said.startswith("The program cannot start: a setting was refused: ")
    assert "LEDGER_HAND_MODEL_TOP_P" in said
    assert "start the program again" in said


# --- 导出 ---------------------------------------------------------------------------


def test_an_export_refused_gives_every_reason_on_a_line_of_its_own() -> None:
    """导出被拒、有两条「日期晚于今天」的原因时，第一行说没导出也没标记。

    后面每条原因各占一行。
    """
    issues = [
        ExportIssue(ExportProblem.DATED_AFTER_TODAY, "hand-invented-1"),
        ExportIssue(ExportProblem.DATED_AFTER_TODAY, "hand-invented-2"),
    ]

    lines = export_refused(issues).split("\n")

    assert lines[0].startswith("Nothing was exported and nothing was marked as exported")
    assert lines[1:] == [
        f"    {ExportProblem.DATED_AFTER_TODAY.value}: hand-invented-1",
        f"    {ExportProblem.DATED_AFTER_TODAY.value}: hand-invented-2",
    ]


@pytest.mark.parametrize("problem", list(WriteProblem))
def test_an_export_file_not_written_says_nothing_was_marked(problem: WriteProblem) -> None:
    """导出文件每一种写不成的原因，话都说没导出也没标记，带这种原因的话。

    话的结尾接着系统给的细节。
    """
    said = export_not_written(problem, "[Errno 20] Not a directory")

    assert said.startswith("Nothing was exported and nothing was marked as exported. ")
    assert WRITE_FAILURES[problem] in said
    assert said.endswith("([Errno 20] Not a directory)")


def test_an_export_file_not_marked_names_the_file_and_the_book() -> None:
    """导出文件写成了、小账却没标上已导出时，话写出文件路径。

    话里说下次导出会再写这些买卖，还说小账被别的程序占着。
    """
    error = StorageError(StorageErrorKind.LOCKED, "the book (/invented/book): busy")

    file = Path("/invented/exports/file.json")

    said = export_not_marked(file, error)

    # 路径按这个系统的写法转成文字，在 macOS 和 Linux 上是同一段字。
    assert str(file) in said
    assert "next export writes them again" in said
    assert "in use by another program" in said
