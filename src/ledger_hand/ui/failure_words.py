"""这个文件管每一种失败在页面上说的那一句人话：出了什么事、你能做什么。

界面从不把失败原样显示成报错，每种失败都在这里查出一句话。
包括：模型的六种失败、读不成表的回答、没发出去的一段话。
还有被拒的设置或改动、小账的各种失败（包括被新版本写过）。
再有被拒的导出，和没写成或没标记的导出文件。
每个枚举的每个成员都有一句，有测试走一遍，新种类不会漏。

模型的失败先按状态码找句子，再按插头找，最后按种类找。用云端插头时先查 ``CLOUD_FAILURES``。
云端的句子说服务和网络，不说 Ollama。
它写明密钥从哪个环境变量读，并说明没有改送本机模型。
密钥是在设置页上贴的、又被拒（401、403），就叫人回设置页重贴，不叫人去改环境。
这些句子从不引用服务器回答的原文，因为服务器可能把密钥换个写法写回来。
模型失败之后不会换另一个模型再调，程序只说发生了什么，然后停下。
传来的截图没念成，按原因说（``SCREENSHOT_FAILURES``），带文件大小、上限和念截图的模型名。
句子里的值来自零件建成时的设置，或失败本身。密钥从不出现：设置把它藏着，这里再藏一次。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

from ledger_hand.core.ledger_limits import RAW_TEXT_MAX_LENGTH
from ledger_hand.export.backup import ExportIssue
from ledger_hand.extraction.passage_check import PassageProblem
from ledger_hand.flows.export_file import WriteProblem
from ledger_hand.flows.progress import Failure
from ledger_hand.flows.uploading import BYTES_PER_MB, UploadNotRead, UploadProblem
from ledger_hand.llm.error_text import hide
from ledger_hand.ports import ModelError, ModelErrorKind, StorageError, StorageErrorKind
from ledger_hand.settings import (
    DATA_DIRECTORY_VARIABLE,
    SERVICES,
    ModelSettings,
    Plug,
    TypedKey,
    Variable,
    every_key,
    key_in_use,
    key_variable,
)
from ledger_hand.ui.setting_text import written
from ledger_hand.wiring import AssemblyError, AssemblyProblem

# 模型出了什么错、能做什么。下面是句子里的几个空位。
# {address} 是问模型的地址。{model} 是模型名。{seconds} 是允许的秒数。
# {status} 是服务器给的状态码，有才有。{said} 是服务器回答的开头，有才有。
# {wait} 是服务器要求等的秒数。
MODEL_FAILURES: Mapping[ModelErrorKind, str] = MappingProxyType(
    {
        ModelErrorKind.UNREACHABLE: (
            "No model answered at {address}. If the model runs on this machine, check that "
            "Ollama is running; otherwise check the address on the Settings page."
        ),
        ModelErrorKind.TIMED_OUT: (
            "No whole reply came within {seconds} seconds. The first call after the model "
            "starts has to load it into memory, which can be slow. Try again, or allow more "
            "time on the Settings page."
        ),
        ModelErrorKind.MODEL_NOT_FOUND: (
            "The server at {address} has no model named {model}. Check the name on the "
            "Settings page, or install the model with Ollama (ollama pull {model})."
        ),
        ModelErrorKind.RATE_LIMITED: (
            "The model server turned the call away because it was called too often. Wait a "
            "little, then try again."
        ),
        ModelErrorKind.SERVER_ERROR: (
            "The model server reported an error of its own{status}. Try again; if it keeps "
            "failing, look at the server's own log."
        ),
        ModelErrorKind.MALFORMED_REPLY: (
            "The model answered, but not in the agreed form, so its reply could not be used. "
            "Try again, or put the passage another way."
        ),
    }
)

# 密钥只能在环境变量里设，所以要改也得回环境变量里改。
_KEY_REFUSED = (
    "The model server at {address} did not take the key{status}. Check "
    f"{Variable.KEY.value} in the environment, where the key is set, and that it may use "
    "{model}; then start the program again."
)

# 同一种错，按某个状态码说的句子；比上面那张表先查。
MODEL_FAILURES_BY_STATUS: Mapping[tuple[ModelErrorKind, int], str] = MappingProxyType(
    {
        (ModelErrorKind.SERVER_ERROR, 401): _KEY_REFUSED,
        (ModelErrorKind.SERVER_ERROR, 403): _KEY_REFUSED,
        (ModelErrorKind.SERVER_ERROR, 400): (
            "The model server at {address} turned the request down as it was sent{status}."
            "{said} Check the model's name on the Settings page. A service that does not "
            "take the reply table this program sends turns every call down this way."
        ),
    }
)

# 同一种错，按某个插头说的句子；在状态码之后查。
# 云端服务有它自己的模型清单，那些模型不装在这台机器上。
MODEL_FAILURES_BY_PLUG: Mapping[tuple[ModelErrorKind, Plug], str] = MappingProxyType(
    {
        (ModelErrorKind.MODEL_NOT_FOUND, Plug.CLOUD): (
            "The service at {address} has no model named {model}. Check the name on the "
            "Settings page against the service's own list of models. Nothing was sent to the "
            "local model instead."
        ),
        (ModelErrorKind.MODEL_NOT_FOUND, Plug.DEEPSEEK): (
            "{service} has no model named {model}. Check the name on the Settings page "
            "against {service}'s own list of models. Nothing was sent to the local model "
            "instead."
        ),
    }
)

# 云端服务的失败是什么意思，先按种类加状态码查，再只按种类查（状态码写 ``None``）。
# 用 cloud 或 deepseek 插头时最先查这张表。
# {service} 是服务名，{key_variable} 是它的密钥从哪个环境变量读。
_NOT_LOCAL = "Nothing was sent to the local model instead."
_BACK_TO_LOCAL = f"{Variable.PLUG.value} to {Plug.LOCAL.value} on the Settings page"
_CLOUD_KEY_REFUSED = (
    "{service} at {address} did not take the key{status}. Check {key_variable} in the "
    "environment, where the key is set, and that it may use {model}; then start the program "
    f"again. {_NOT_LOCAL}"
)
# 密钥是在设置页上贴的、服务不认它时，换成这一句（2026-11-29 定，W28 52B 第八节）。
PAGE_KEY_REFUSED = (
    "{service} at {address} did not take the key{status}. That key was pasted on the "
    "Settings page: paste the right one there, and check that it may use {model}. "
    f"{_NOT_LOCAL}"
)
CLOUD_FAILURES: Mapping[tuple[ModelErrorKind, int | None], str] = MappingProxyType(
    {
        (ModelErrorKind.UNREACHABLE, None): (
            "No answer came from {service} at {address}. Check that this machine can reach "
            "the internet and that the address is right on the Settings page, then try "
            f"again. {_NOT_LOCAL}"
        ),
        (ModelErrorKind.TIMED_OUT, None): (
            "No whole reply came from {service} at {address} within {seconds} seconds. Try "
            f"again, or allow more time on the Settings page. {_NOT_LOCAL}"
        ),
        (ModelErrorKind.SERVER_ERROR, 402): (
            "{service} at {address} turned the call down because the account has no money "
            "left on it (status 402). Top it up on the service's own website, or set "
            f"{_BACK_TO_LOCAL} to use the model on this machine. {_NOT_LOCAL}"
        ),
        (ModelErrorKind.SERVER_ERROR, 401): _CLOUD_KEY_REFUSED,
        (ModelErrorKind.SERVER_ERROR, 403): _CLOUD_KEY_REFUSED,
        (ModelErrorKind.SERVER_ERROR, 400): (
            "{service} at {address} turned the request down as it was sent{status}. Check "
            f"the model's name on the Settings page. {_NOT_LOCAL}"
        ),
        (ModelErrorKind.RATE_LIMITED, None): (
            "{service} turned the call away because it was called too often. Wait a little, "
            f"then try again. {_NOT_LOCAL}"
        ),
        # 上面没有专门句子的服务器错误都归这里。
        # 有 500、502、503、422、不是缺模型的 404，和没有状态码的。
        (ModelErrorKind.SERVER_ERROR, None): (
            "{service} at {address} reported an error of its own{status}. Wait a while, "
            f"then try again. {_NOT_LOCAL}"
        ),
    }
)
# 云端服务说了要等多久的限流。
_CLOUD_RATE_LIMITED_FOR = (
    "{service} turned the call away because it was called too often, and asked to wait "
    f"{{wait}} seconds. Wait that long, then try again. {_NOT_LOCAL}"
)

# 限流，且服务器说了要等多久。
RATE_LIMITED_FOR = (
    "The model server turned the call away because it was called too often, and asked to "
    "wait {wait} seconds. Wait that long, then try again."
)

# 模型答了，但没有一条回答能读成要的那张表。
REPLY_UNREADABLE = (
    "The model's replies could not be read as the table it was asked for, so they could not "
    "be used. Try again, or put the passage another way."
)

# 一段话为什么没发出去。空的那条的说法和以前一样。
PASSAGE_REFUSALS: Mapping[PassageProblem, str] = MappingProxyType(
    {
        PassageProblem.EMPTY: "the passage is empty",
        PassageProblem.TOO_LONG: (
            f"the passage is longer than the {RAW_TEXT_MAX_LENGTH:,} characters the ledger "
            "keeps as the original text. Split it into shorter passages and send them one "
            "at a time"
        ),
        PassageProblem.NOT_VALID_TEXT: (
            "the passage holds a character that is not valid text. Type it again, or paste "
            "it from somewhere else"
        ),
    }
)

# 小账出了什么事、能做什么。被拒的小账什么都不写。
# 只有一种例外：SQLite 先把上次写到一半被打断的那次写入撤回了。
# 这时句子后面接的小账自己的话会说明。
_ELSEWHERE = f"or point {DATA_DIRECTORY_VARIABLE} at another folder and start the program again"
STORAGE_FAILURES: Mapping[StorageErrorKind, str] = MappingProxyType(
    {
        StorageErrorKind.NEWER_VERSION: (
            "The book was written by a newer version of this program, so this one does not "
            f"touch it. Use the newer version, {_ELSEWHERE}."
        ),
        StorageErrorKind.NOT_A_DATABASE: (
            "The book's file is not a database, so it was left as it is. Move that file "
            f"away, {_ELSEWHERE}."
        ),
        StorageErrorKind.NOT_THIS_PROGRAMS: (
            "The book's file is a database, but not this program's book, so this program "
            f"does not use it. Move that file away, {_ELSEWHERE}."
        ),
        StorageErrorKind.DAMAGED: (
            "The book is damaged, so the program does not write to it. Keep a copy of the "
            f"file as it is, then move it away, {_ELSEWHERE}."
        ),
        StorageErrorKind.LOCKED: (
            "The book is in use by another program and stayed busy. Close the other "
            "program, then try again."
        ),
        StorageErrorKind.INACCESSIBLE: (
            "The book or its folder cannot be made, read or written: no permission, a "
            "read-only folder or a full disk. Check the folder, then try again."
        ),
        StorageErrorKind.CONFLICT: (
            "What was asked clashes with what the book holds, so the book was not changed. "
            "Try again."
        ),
        StorageErrorKind.UNEXPECTED: (
            "The book failed in a way this program does not know, so the book was not "
            "changed. Try again."
        ),
    }
)

# 零件为什么建不起来、能做什么。
ASSEMBLY_FAILURES: Mapping[AssemblyProblem, str] = MappingProxyType(
    {
        AssemblyProblem.SETTING_REFUSED: (
            "Correct that environment variable, or remove it to use its default, then "
            "start the program again."
        ),
        AssemblyProblem.CHANGE_REFUSED: "The settings were not changed.",
        AssemblyProblem.NO_ZONE_NAME: (
            "Give the machine a named time zone, such as Europe/Budapest, then start the "
            "program again."
        ),
    }
)

# 导出文件为什么没写成、能做什么。
WRITE_FAILURES: Mapping[WriteProblem, str] = MappingProxyType(
    {
        WriteProblem.NAME_TAKEN: (
            "A file of that name is already there and was left as it is; the name carries "
            "the second it was made, so press Export again in a moment."
        ),
        WriteProblem.CANNOT_WRITE: (
            "The file could not be written. Check that the exports folder can be written, "
            "then press Export again."
        ),
    }
)


# 传来的截图为什么没念成、能做什么。
# {size} 是文件大小，{limit} 是上限，都用 MB；{model} 是念截图的模型名，{address} 是服务器地址。
_SETTINGS_PAGE = "on the Settings page"
SCREENSHOT_FAILURES: Mapping[UploadProblem, str] = MappingProxyType(
    {
        UploadProblem.CLOUD_PLUG: (
            "A screenshot is read through the local plug only, and "
            f"{Variable.PLUG.value} is {{plug}}, so nothing was sent anywhere. "
            "Typing a trade in the chat works as before; to read a screenshot, set "
            f"{Variable.PLUG.value} to {Plug.LOCAL.value} {_SETTINGS_PAGE}."
        ),
        UploadProblem.TOO_LARGE: (
            "The file is {size} MB, more than the limit of {limit} MB, so nothing was sent. "
            "Take a smaller screenshot, or raise the limit, "
            f"{Variable.SCREENSHOT_MAX_MB.value}, {_SETTINGS_PAGE}."
        ),
        UploadProblem.NOT_A_PICTURE: (
            "The file is neither a PNG nor a JPEG, judged by what it holds rather than by its "
            "name, so nothing was sent. Only PNG and JPEG screenshots are read: save the "
            "screenshot as one of the two and try again, or type the trade in the chat."
        ),
        UploadProblem.VISION_MODEL_MISSING: (
            "The model server at {address} has no model named {model}, so nothing was sent. "
            "That is the vision model, which reads screenshots, not the model that extracts "
            f"the trades. Check its name, {Variable.VISION_NAME.value}, {_SETTINGS_PAGE}, or "
            "install it with Ollama (ollama pull {model})."
        ),
        UploadProblem.VISION_MODEL_UNCHECKED: (
            "The model server could not be asked whether it has the vision model {model}, so "
            "the screenshot was not sent."
        ),
        UploadProblem.MODEL_FAILED: (
            "The vision model {model} gave no usable reply while reading the screenshot, so "
            "nothing was recorded."
        ),
        UploadProblem.EMPTY: (
            "The vision model {model} read nothing off the screenshot, so nothing was "
            "recorded. Check that it is a screenshot of an order, then try again. If it keeps "
            f"coming back empty, raise {Variable.MAX_REPLY_TOKENS.value} {_SETTINGS_PAGE}, or "
            f"set {Variable.THINK.value} to off: a model that thinks first can spend the whole "
            "reply on its thinking."
        ),
        UploadProblem.CUT_OFF: (
            "The vision model {model} reached the longest reply while reading the screenshot, "
            "so what it read was cut off and not used; nothing was recorded. Raise "
            f"{Variable.MAX_REPLY_TOKENS.value} {_SETTINGS_PAGE}, or set {Variable.THINK.value} "
            "to off, then try again."
        ),
    }
)
# 这两种原因后面，有模型的失败就接上模型失败的那句话。
_WITH_TROUBLE = frozenset({UploadProblem.VISION_MODEL_UNCHECKED, UploadProblem.MODEL_FAILED})

# 念截图的模型用这两句，代替状态码 400 和「回答不合格式」的句子。
# 因为那两句说的是回答表和一段话，对截图说不通。
VISION_REFUSED = (
    "The model server at {address} turned the request down as it was sent{status}.{said} "
    f"Check {_SETTINGS_PAGE} that {{model}}, named by {Variable.VISION_NAME.value}, is a "
    "model that can see pictures."
)
VISION_MALFORMED = (
    "The model server answered, but not in a form this program can read, so nothing could "
    "be used. Try again; if it keeps failing, look at the server's own log."
)


def screenshot_not_read(outcome: UploadNotRead, settings: ModelSettings) -> str:
    """这个函数给出传来的截图没念成时说的话：出了什么事、该怎么办。

    ``settings`` 是建零件用的设置，念截图的模型名和地址都取自它。
    """
    said = SCREENSHOT_FAILURES[outcome.problem].format(
        size=_megabytes_up(outcome.size_bytes),
        limit=written(outcome.limit_mb),
        model=settings.vision_model,
        address=settings.base_url,
        plug=settings.plug.value,
    )
    if outcome.problem not in _WITH_TROUBLE or outcome.error is None:
        return said
    if outcome.problem is UploadProblem.VISION_MODEL_UNCHECKED:
        vision = replace(settings, model=settings.vision_model)
        return f"{said} {model_trouble(outcome.error, vision)}"
    return f"{said} {vision_trouble(outcome.error, settings)}"


def vision_trouble(error: ModelError, settings: ModelSettings) -> str:
    """这个函数给出念截图的模型在念的时候出错 ``error`` 的那句话，句子里写念截图的模型名。

    查法和 ``model_trouble`` 一样，只有状态码 400 和回答不合格式这两种有自己的句子。
    """
    vision = replace(settings, model=settings.vision_model)
    if error.kind is ModelErrorKind.MALFORMED_REPLY:
        return _filled(VISION_MALFORMED, vision, error)
    if error.kind is ModelErrorKind.SERVER_ERROR and error.status == 400:
        return _filled(VISION_REFUSED, vision, error)
    return model_trouble(error, vision)


def _megabytes_up(size: int) -> str:
    """这个函数把 ``size`` 字节换成 MB，留两位小数，只进不舍，这样超限的文件显示出来也是超限的。

    举例：5,500,000 字节 → 答 "5.25"（5.2452 向上取到 5.25）。
    举例：1,048,576 字节正好 1 MB → 答 "1.00"。
    """
    hundredths = -(-size * 100 // BYTES_PER_MB)
    return f"{hundredths // 100}.{hundredths % 100:02d}"


def model_failed(failure: Failure, settings: ModelSettings) -> str:
    """这个函数给出一段话因为模型失败、或它的回答没法用而结束时说的话。"""
    said = f"The model gave no usable reply while {failure.step.value}, so nothing was recorded."
    if failure.error is None:
        return f"{said} {REPLY_UNREADABLE}"
    return f"{said} {model_trouble(failure.error, settings)}"


def model_trouble(error: ModelError, settings: ModelSettings) -> str:
    """这个函数给出 ``error`` 对应的那句话。

    先按种类加状态码找；没有就按种类加设置选的插头找；再没有就只按种类。
    密钥被拒、而那把是在设置页上贴的，换成 ``PAGE_KEY_REFUSED``，叫人回设置页重贴。
    限流且服务器说了要等多久，就把等的秒数说出来，取整数、向上取。
    """
    template = _template(error.kind, error.status, error.retry_after_seconds, settings.plug)
    if template is _CLOUD_KEY_REFUSED and isinstance(key_in_use(settings), TypedKey):
        template = PAGE_KEY_REFUSED
    return _filled(template, settings, error)


def model_kind_trouble(kind: ModelErrorKind, settings: ModelSettings) -> str:
    """这个函数给出只知道种类的模型失败的那句话，查法和 ``model_trouble`` 一样。

    没有状态码、没有等待时间，就用设置选的插头对应的那句，没有再用这个种类自己的。
    """
    return _filled(_template(kind, None, None, settings.plug), settings, None)


def _template(
    kind: ModelErrorKind, status: int | None, wait_seconds: float | None, plug: Plug
) -> str:
    """这个函数选句子：按种类加状态码，再按种类加插头，再看限流的等待，最后只按种类。

    用云端插头时，最先查 ``CLOUD_FAILURES``：按种类加状态码，再按种类。
    """
    if plug is not Plug.LOCAL:
        cloud = _cloud_template(kind, status, wait_seconds)
        if cloud is not None:
            return cloud
    template = None
    if status is not None:
        template = MODEL_FAILURES_BY_STATUS.get((kind, status))
    if template is None:
        template = MODEL_FAILURES_BY_PLUG.get((kind, plug))
    if template is None and kind is ModelErrorKind.RATE_LIMITED:
        template = None if wait_seconds is None else RATE_LIMITED_FOR
    if template is None:
        template = MODEL_FAILURES[kind]
    return template


def _cloud_template(
    kind: ModelErrorKind, status: int | None, wait_seconds: float | None
) -> str | None:
    """这个函数给出云端服务对这种失败的句子，没有就是 ``None``。"""
    if kind is ModelErrorKind.RATE_LIMITED and wait_seconds is not None:
        return _CLOUD_RATE_LIMITED_FOR
    if status is not None and (kind, status) in CLOUD_FAILURES:
        return CLOUD_FAILURES[(kind, status)]
    return CLOUD_FAILURES.get((kind, None))


def _filled(template: str, settings: ModelSettings, error: ModelError | None) -> str:
    """这个函数把设置里的值填进 ``template``，有失败本身的值也一起填。"""
    service = SERVICES.get(settings.plug)
    return template.format(
        service="The service" if service is None else service.name,
        key_variable=key_variable(settings).value,
        address=settings.base_url,
        model=settings.model,
        seconds=written(settings.timeout_seconds),
        status="" if error is None or error.status is None else f" (status {error.status})",
        said="" if error is None else _said(error, settings),
        wait="" if error is None else _wait(error),
    )


def _said(error: ModelError, settings: ModelSettings) -> str:
    """这个函数把服务器回答的开头写成一句话；它什么都没发就返回空字符串。

    回答里出现任何一个密钥，都先藏起来再写。
    """
    if not error.snippet:
        return ""
    shown = error.snippet
    for key in every_key(settings):
        shown = hide(shown, key)
    return f' Its answer began: "{shown}".'


def _wait(error: ModelError) -> str:
    """这个函数给出服务器要求等的秒数，取整数、向上取，至少是 1。

    举例：服务器要求等 2.3 秒 → 答 "3"。
    举例：服务器要求等 0.2 秒 → 答 "1"。
    """
    if error.retry_after_seconds is None:
        return ""
    return written(max(1, math.ceil(error.retry_after_seconds)))


def passage_refused(problem: PassageProblem) -> str:
    """这个函数给出一段话没发给模型时说的话。"""
    return f"Nothing was sent to the model: {PASSAGE_REFUSALS[problem]}."


def book_trouble(error: StorageError) -> str:
    """这个函数给出小账出了什么事、能做什么，后面接小账自己的话和它的路径。"""
    return f"{STORAGE_FAILURES[error.kind]} ({error.message})"


def assembly_failed(error: AssemblyError) -> str:
    """这个函数给出零件建不起来、或改动没法应用时说的话。

    改动被拒，就说是哪项设置和它的规矩；别的情况说程序启动不了和为什么。
    """
    if error.problem is AssemblyProblem.CHANGE_REFUSED:
        return f"Not applied: {error.detail}. {ASSEMBLY_FAILURES[error.problem]}"
    return f"The program cannot start: {error}. {ASSEMBLY_FAILURES[error.problem]}"


def export_refused(issues: Sequence[ExportIssue]) -> str:
    """这个函数列出导出被拒的每个原因，一行一个；什么都没写、没标记。"""
    lines = [
        "Nothing was exported and nothing was marked as exported: the saved trades cannot "
        "be written as a file as they are."
    ]
    lines += [f"    {issue.problem.value}: {issue.subject}" for issue in issues]
    return "\n".join(lines)


def export_not_written(problem: WriteProblem, detail: str | None) -> str:
    """这个函数给出导出文件没写成时说的话；什么都没标记。"""
    said = f"Nothing was exported and nothing was marked as exported. {WRITE_FAILURES[problem]}"
    return said if not detail else f"{said} ({detail})"


def export_not_marked(path: Path | None, error: StorageError | None) -> str:
    """这个函数给出文件写成了、但里面的买卖没能标成已导出时说的话。

    这时下次导出会把它们再写一遍，所以两个文件只留一个。
    """
    said = (
        f"The file was written to {path}, but its trades could not be marked as exported, "
        "so the next export writes them again; keep only one of the two files."
    )
    return said if error is None else f"{said} {book_trouble(error)}"
