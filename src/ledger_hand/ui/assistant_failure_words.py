"""这个文件管助手页上每一种失败的那一句人话：出了什么事、该怎么办。

助手页也不显示原始报错。回答旁边把这条回答背后的每个失败说出来，话都在这里查。
- 模型的失败，和记账页说得一样（``failure_words.model_trouble``）。
- 账本的每种失败（``LEDGER_FAILURES``），后面接账本自己的话。
- 页面自己停下的几种（``STOPS``）：步数到顶、程序接手也没做成、没连账本、步数设置被拒。
- 演示保存或拒绝没做成（``DEMO_WORDS``）。
- 念不了截图的各种原因，和记账页说得一样，只有一种例外。
例外是问模型服务器有没有念截图的模型，答案读不懂，或被它以状态 400 拒绝。
记账页这时叫人换个说法，这里说清真正的意思（``VISION_LIST_UNCLEAR``）。
意思是服务器没答清楚，要查它在不在跑、列表里有没有念截图的模型。

助手在每种插头上都能跑，云端插头的失败也按记账页的说法说。
有测试把每张表对着枚举走一遍，新种类不会漏。记账页的话不受这个文件影响。
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from types import MappingProxyType

from ledger_hand.assistant.outcome import Ending
from ledger_hand.flows.conversation import Route, Said
from ledger_hand.flows.recorded import RecordEnding
from ledger_hand.flows.standing import DemoDone, DemoOutcome
from ledger_hand.flows.uploading import UploadNotRead, UploadProblem
from ledger_hand.ports import LedgerError, LedgerErrorKind, ModelError, ModelErrorKind
from ledger_hand.settings import (
    ASSISTANT_STEPS_VARIABLE,
    NAME_TABLE_VARIABLE,
    PRICE_GAP_TIMES_VARIABLE,
    RATE_GAP_PERCENT_VARIABLE,
    REMEMBER_NAMES_VARIABLE,
    ModelSettings,
)
from ledger_hand.ui import failure_words


class Stop(enum.Enum):
    """这个枚举是助手页自己停下、或不肯开始的原因。"""

    STEP_LIMIT = "the model was asked as often as one turn allows"
    TAKEOVER_FAILED = "the program took over and still could not do it"
    NO_LEDGER = "no ledger is connected"
    STEPS_REFUSED = "the setting of how many steps the assistant may take was refused"
    PRICE_GAP_REFUSED = "the setting of how far a price may be from the market price was refused"
    RATE_GAP_REFUSED = "the setting of how far a rate between two moneys may be was refused"
    NAMES_REFUSED = "a setting of how the names of assets are matched was refused"


# 里面的 {steps} 是一轮最多能问模型几次。
STOPS: Mapping[Stop, str] = MappingProxyType(
    {
        Stop.STEP_LIMIT: (
            "The model was asked {steps} times, as many as one turn allows, without finishing; "
            "nothing more was done. Say it again more simply, or allow more steps with "
            f"{ASSISTANT_STEPS_VARIABLE} and start the program again."
        ),
        Stop.TAKEOVER_FAILED: (
            "The model went wrong twice in a row, and the program could not go on from what "
            "you said either, so nothing was done. Say it another way."
        ),
        Stop.NO_LEDGER: (
            "No ledger is connected, so the assistant cannot look anything up or send "
            "anything. Nothing you type here is sent."
        ),
        Stop.STEPS_REFUSED: (
            "The assistant cannot start: {detail}. Correct "
            f"{ASSISTANT_STEPS_VARIABLE}, or remove it to use its default, then start the "
            "program again. Nothing typed here is sent."
        ),
        Stop.PRICE_GAP_REFUSED: (
            "The assistant cannot start: {detail}. Correct "
            f"{PRICE_GAP_TIMES_VARIABLE}, or remove it to use its default, then start the "
            "program again. Nothing typed here is sent."
        ),
        Stop.RATE_GAP_REFUSED: (
            "The assistant cannot start: {detail}. Correct "
            f"{RATE_GAP_PERCENT_VARIABLE}, or remove it to use its default, then start the "
            "program again. Nothing typed here is sent."
        ),
        Stop.NAMES_REFUSED: (
            "The assistant cannot start: {detail}. Correct "
            f"{NAME_TABLE_VARIABLE} or {REMEMBER_NAMES_VARIABLE}, or remove it to use its "
            "default, then start the program again. Nothing typed here is sent."
        ),
    }
)

LEDGER_FAILURES: Mapping[LedgerErrorKind, str] = MappingProxyType(
    {
        LedgerErrorKind.UNREACHABLE: (
            "The ledger could not be reached, so nothing was looked up or sent. Check that "
            "it is running, then try again."
        ),
        LedgerErrorKind.UNKNOWN_ASSET: (
            "The ledger does not know an asset it was asked about, so nothing was done with it."
        ),
        LedgerErrorKind.NOT_FOUND: (
            "The ledger has no such trade or proposal, so nothing was done with it."
        ),
        LedgerErrorKind.ASSET_IS_CURRENCY: (
            "The ledger lists no trades by a currency, so nothing was looked up."
        ),
        LedgerErrorKind.TIMED_OUT: (
            "The ledger did not answer in time. Anything sent may already be waiting "
            "there, so nothing was sent again: please look at the ledger's pending list."
        ),
        LedgerErrorKind.RESULT_UNKNOWN: (
            "The ledger page may have been reloaded, so the result of this one can no "
            "longer be looked up. That does not mean it was not saved: please look at "
            "the ledger."
        ),
        LedgerErrorKind.OTHER: "The ledger reported a failure of its own; nothing was done.",
    }
)

DEMO_WORDS: Mapping[DemoOutcome, str] = MappingProxyType(
    {
        DemoOutcome.NOT_DEMO: (
            "This works on the demo ledger only, so nothing was saved or rejected. Confirm "
            "it on the ledger's own page."
        ),
        DemoOutcome.FAILED: "The demo ledger did not do it.",
    }
)

VISION_LIST_UNCLEAR = (
    "The model server at {address} did not answer clearly whether it has the vision model "
    "{model}, so the screenshot was not sent. That is the server's side, not your "
    "screenshot: check that the server is running, and that {model} is in its list of "
    "models (ollama list), then try again."
)


def ledger_trouble(error: LedgerError) -> str:
    """这个函数给出账本一次失败的那句话，后面接账本自己的话。"""
    return f"{LEDGER_FAILURES[error.kind]} ({error.message})"


def stop_words(stop: Stop, steps: int, detail: str = "") -> str:
    """这个函数给出 ``stop`` 对应的那句话。

    ``steps`` 是一轮最多能问模型几次；``detail`` 是某项设置被拒时，设置自己说的原因。
    """
    return STOPS[stop].format(steps=steps, detail=detail)


def failure_lines(said: Said, settings: ModelSettings, steps: int) -> tuple[str, ...]:
    """这个函数列出 ``said`` 背后的每个失败，一个一句，按出现的先后。"""
    lines: list[str] = []
    turn = said.turn
    if turn is not None and turn.failure is not None:
        lines.append(_trouble(turn.failure, settings))
    if turn is not None and turn.ending is Ending.STEP_LIMIT:
        lines.append(stop_words(Stop.STEP_LIMIT, steps))
    recorded = said.recorded
    if recorded is not None:
        if recorded.failure is not None:
            lines.append(ledger_trouble(recorded.failure))
        failure = recorded.progress.failure
        if recorded.ending is RecordEnding.MODEL_FAILED and failure is not None:
            lines.append(failure_words.model_failed(failure, settings))
        question = recorded.question
        if question is not None and question.model_failure is not None:
            lines.append(failure_words.model_kind_trouble(question.model_failure, settings))
    if said.edited is not None and said.edited.failure is not None:
        lines.append(ledger_trouble(said.edited.failure))
    if said.route is Route.TAKEOVER and not said.well_ended and said.edited is None:
        lines.append(stop_words(Stop.TAKEOVER_FAILED, steps))
    return tuple(lines)


def _trouble(error: ModelError | LedgerError, settings: ModelSettings) -> str:
    if isinstance(error, LedgerError):
        return ledger_trouble(error)
    return failure_words.model_trouble(error, settings)


def demo_words(done: DemoDone) -> str:
    """这个函数说演示保存或拒绝没做成时的话，后面接账本自己的话。"""
    said = DEMO_WORDS[done.outcome]
    return said if done.failure is None else f"{said} {ledger_trouble(done.failure)}"


def screenshot_not_read(outcome: UploadNotRead, settings: ModelSettings) -> str:
    """这个函数说截图没念成时的话：和记账页说得一样，只有一种例外。"""
    error = outcome.error
    unclear = error is not None and (
        error.kind is ModelErrorKind.MALFORMED_REPLY
        or (error.kind is ModelErrorKind.SERVER_ERROR and error.status == 400)
    )
    if outcome.problem is UploadProblem.VISION_MODEL_UNCHECKED and unclear:
        return VISION_LIST_UNCLEAR.format(address=settings.base_url, model=settings.vision_model)
    return failure_words.screenshot_not_read(outcome, settings)
