"""这个文件管程序在聊天里说的话，包括 Save 旁边的提示、导出后和设置页上的话。

每句话都是从流程交回来的 ``Progress`` 里读出来的。
或者从流程给的结果里读：保存了几笔、导出的结果、小账的错。
内容有：追问和它的选项、为什么再问、一段话为什么被停下。
还有被搁在一边的东西，和各种提醒。
提醒有：这段话以前保存过、手续费不计入成本、没发出去的原因。
再有就是这段话和导出后来怎样了，截图念好等着检查或被丢掉。

这个文件不算任何关于买卖的东西，只挑要显示的话。
失败的话用 ``failure_words`` 里的，包括模型读答案时出的错和念不了的截图。
这些话是纯文本，聊天不当 Markdown 显示，所以人自己的字原样回来。
没有特别的决定。
"""

from __future__ import annotations

from collections.abc import Sequence

from ledger_hand.core.fee_cost import fee_left_out_of_cost
from ledger_hand.core.zones import zone_named
from ledger_hand.extraction.screening import REASONS, Report
from ledger_hand.flows.exporting import ExportOutcome, ExportResult
from ledger_hand.flows.progress import Progress, Stage, TradeStatus
from ledger_hand.flows.reminder_words import reminder_text
from ledger_hand.flows.uploading import UploadNotRead
from ledger_hand.ports import StorageError
from ledger_hand.settings import ModelSettings, Plug, SettingsError, Variable
from ledger_hand.ui import failure_words
from ledger_hand.ui.setting_text import LABELS, SERVICE_NAMES, said
from ledger_hand.wiring import AssemblyError

_INDENT = "    "


def after_start(progress: Progress, settings: ModelSettings) -> str:
    """这个函数给出一段话收下后说的话：搁在一边的东西、提醒、现在到哪一步。

    ``settings`` 是调模型时用的设置，模型失败时用来说出了什么错。
    """
    lines = [f"Set aside, not recorded: {_report(report)}" for report in progress.set_aside]
    lines += [f"Reminder: {reminder_text(issue)}" for issue in progress.reminders]
    return _joined([*lines, *_where_it_stands(progress, settings)])


def after_answer(progress: Progress, settings: ModelSettings) -> str:
    """这个函数给出一个答案读完后说的话：为什么再问，或者接下来是什么。

    模型没法读这个答案时，按失败的种类用 ``failure_words`` 的话说，插头按 ``settings`` 选的。
    """
    question = progress.question
    if progress.stage is Stage.ASKING and question is not None and question.again is not None:
        if question.model_failure is not None:
            trouble = failure_words.model_kind_trouble(question.model_failure, settings)
            why = f"The model could not be asked to read that answer. {trouble}"
            return _joined([why, *_asking(progress)])
        return _joined([f"That answer could not be used: {question.again}.", *_asking(progress)])
    return _joined(_where_it_stands(progress, settings))


def seen_before(progress: Progress) -> str | None:
    """这个函数给出「这段话以前保存过」的提醒；没保存过就是 ``None``。

    每次以前的保存，写它在这段话自己时区里的日期，和存了几笔。
    只是提醒，不拦着：照样可以点 Save。
    """
    if not progress.seen_before:
        return None
    zone = zone_named(progress.setting.zone)
    saves = "; ".join(
        f"on {earlier.saved_at.astimezone(zone).date().isoformat()}, {earlier.trades} trade(s)"
        for earlier in progress.seen_before
    )
    return (
        "Possible duplicate: this passage, or one that differs from it only in spacing or "
        f"full-width characters, was saved before: {saves}. Nothing is held back for it; "
        "Save keeps its trades again."
    )


def fees_left_out(progress: Progress | None) -> list[str]:
    """这个函数给每笔完整、且账本不把手续费算进成本的买卖各给一条提醒。"""
    if progress is None:
        return []
    return [
        f"Trade {number}: its fee is paid in {trade.record.fee_coin}, which is neither "
        f"{trade.record.quote} nor {trade.record.coin}. The ledger takes the trade, but leaves "
        "this fee out when it works out the cost."
        for number, trade in enumerate(progress.trades, start=1)
        if trade.status is TradeStatus.RECORDED
        and trade.record is not None
        and fee_left_out_of_cost(trade.record)
    ]


def after_removing(number: int, progress: Progress) -> str:
    """这个函数给出第 ``number`` 笔买卖留出去之后说的话，或者说为什么留不了。"""
    if progress.note is not None:
        return f"Not done: {progress.note}."
    lines = [f"Trade {number} will not be saved."]
    if not progress.can_save:
        lines.append("Nothing is left to save; press Discard all to end this passage.")
    return _joined(lines)


def not_taken_yet(progress: Progress) -> str:
    """这个函数给出上一段话已定下、却还没结束时，又来了新话该说的话。"""
    if progress.can_save:
        choice = "Press Save to keep its trades, or Discard all to drop them"
    else:
        choice = "Nothing in it can be saved; press Discard all to drop it"
    return (
        "The last passage is not saved yet, so this was not taken as a new one. "
        f"{choice}, then type the new passage again."
    )


def screenshot_read() -> str:
    """这个函数给出截图念好、字等着检查时说的话。"""
    return (
        "The screenshot was read. Check the text read off it, under the upload box, and put "
        "right what is wrong; add a note if you like (a fee the screen leaves out, why you "
        "traded). Then press Continue to record it, or Drop the screenshot."
    )


def screenshot_waiting() -> str:
    """这个函数给出有念好的截图等着检查时，又来了一条消息该说的话。"""
    return (
        "A screenshot waits to be checked, so this was not taken as a new passage. Press "
        "Continue to record the screenshot, or Drop it, then type this again."
    )


def screenshot_not_read(outcome: UploadNotRead, settings: ModelSettings) -> str:
    """这个函数给出传上来的截图没念成时说的话，用 ``failure_words`` 里的说法。"""
    return failure_words.screenshot_not_read(outcome, settings)


def screenshot_dropped() -> str:
    """这个函数给出念好的截图被丢掉时说的话。"""
    return (
        "The screenshot was dropped: nothing from it is kept. Upload another, or type a trade "
        "in the chat."
    )


def saved(count: int) -> str:
    """这个函数给出记录保存好之后说的话。

    举例：存了 2 笔 → 答 "Saved 2 trade(s) to the book. ..."。
    """
    return f"Saved {count} trade(s) to the book. Type the next passage when you are ready."


def not_saved(error: StorageError) -> str:
    """这个函数给出保存失败时说的话：什么都没存，这段话原样留着。"""
    return (
        f"Nothing was saved: the book could not be used. {failure_words.book_trouble(error)} "
        "The passage is still here, so Save can be pressed again."
    )


def book_failed(error: StorageError) -> str:
    """这个函数给出收一段话之前小账读不了时说的话。"""
    return (
        "The passage was not taken: the book could not be used. "
        f"{failure_words.book_trouble(error)}"
    )


def assembly_failed(error: AssemblyError) -> str:
    """这个函数给出程序的零件建不起来、或设置改不成时说的话。"""
    return failure_words.assembly_failed(error)


def exported(outcome: ExportOutcome) -> str:
    """这个函数给出点了 Export 之后说的话：文件和几笔买卖，或者为什么没导出。

    举例：导出 3 笔 → 答 "Exported 3 trade(s) to <文件路径>. ..."。
    """
    result = outcome.result
    if result is ExportResult.EXPORTED:
        return (
            f"Exported {len(outcome.identifiers)} trade(s) to {outcome.path}. They are marked "
            "as exported, so the next export leaves them out."
        )
    if result is ExportResult.NOTHING_NEW:
        return (
            "Nothing new to export: every saved trade has been exported already, so no file "
            "was written."
        )
    if result is ExportResult.REFUSED:
        return failure_words.export_refused(outcome.issues)
    if result is ExportResult.NOT_WRITTEN and outcome.problem is not None:
        return failure_words.export_not_written(outcome.problem, outcome.detail)
    return failure_words.export_not_marked(outcome.path, outcome.error)


def export_failed(error: StorageError) -> str:
    """这个函数给出导出时小账读不了说的话。"""
    return f"Nothing was exported: the book could not be used. {failure_words.book_trouble(error)}"


def settings_applied(changed: Sequence[Variable], now: ModelSettings) -> str:
    """这个函数给出设置页一项改动生效后说的话：哪些值变了、变成什么，用人话的名字。

    举例：temperature 改成 0.3 → 答 "Applied: Temperature is now 0.3."。
    """
    if not changed:
        return "Nothing was changed: every value is as it was."
    return f"Applied: {_values(changed, now)}."


def settings_reset(changed: Sequence[Variable], now: ModelSettings) -> str:
    """这个函数给出设置页回到启动时的设置（环境变量和默认值）之后说的话。"""
    if not changed:
        return "Nothing to reset: every setting is already as the program started."
    return f"Reset: {_values(changed, now)}. These are the settings the program started with."


def settings_refused(error: AssemblyError) -> str:
    """这个函数给出设置页一项改动被拒时说的话：是哪一项、规矩是什么，用人话的名字。

    举例：地址里带了用户名 → 答 "Not applied: Server address: an address may not ..."。
    环境变量名换成人话的名字，只换开头那一个，规矩里提到的变量名照留。
    """
    words = failure_words.assembly_failed(error)
    for variable, label in LABELS.items():
        named = f"Not applied: {variable.value}: "
        if words.startswith(named):
            return f"Not applied: {label}: {words.removeprefix(named)}"
    return words


def deepseek_key_missing(in_use: ModelSettings) -> str:
    """这个函数给出点了 DeepSeek、却没有它的密钥时页头说的话，和仍在用的那个服务。

    举例：在用本机 → 答 "Not applied: DeepSeek needs its key, and none is set. Ollama on
    this machine keeps answering."。
    """
    service = SERVICE_NAMES[in_use.plug]
    return (
        "Not applied: DeepSeek needs its key, and none is set. "
        f"{service[:1].upper()}{service[1:]} keeps answering."
    )


# 设置页上没贴任何字就点了 Use this key 时说的话。
NO_KEY_TYPED = (
    "No key typed: paste DeepSeek's key in the box, then press Use this key. Nothing was changed."
)


def key_taken(now: ModelSettings) -> str:
    """这个函数给出设置页上贴的密钥用上之后说的话；绝不提密钥本身。

    举例：→ 答 "Key taken: DeepSeek now answers with deepseek-v4-pro, using the key typed
    on this page. It is kept for this browser tab only."。
    """
    return (
        f"Key taken: DeepSeek now answers with {now.model}, using the key typed on this "
        "page. It is kept for this browser tab only."
    )


def key_refused(error: SettingsError) -> str:
    """这个函数给出贴的字不合密钥规矩时说的话：是哪条规矩，不重复贴进来的字。

    举例：中间有空格 → 答 "Not taken: DeepSeek key: a key has no spaces inside; this one
    has. Nothing was changed."。
    """
    rule = str(error).removeprefix(f"{Variable.DEEPSEEK_KEY.value}: ")
    return f"Not taken: {LABELS[Variable.DEEPSEEK_KEY]}: {rule}. Nothing was changed."


def key_not_used(error: AssemblyError) -> str:
    """这个函数给出贴的密钥合规矩、但 DeepSeek 因为别的设置用不了时说的话。

    这时密钥不留下，免得留着一把没在用的密钥（2026-11-29 定，W28 52B 第八节）。
    举例：本机设了先想 → 答 "Not applied: Thinking first: ... The key was not kept; ..."。
    """
    return f"{settings_refused(error)} The key was not kept; paste it again once this is fixed."


def key_forgotten(now: ModelSettings) -> str:
    """这个函数给出点了 Forget this key 之后说的话：现在谁在回答、用哪把密钥。

    举例：环境里也有一把 → 答 "Key forgotten: DeepSeek now uses the key set in
    DEEPSEEK_API_KEY."。环境里没有 → 换回本机，说为什么。
    """
    if now.plug is Plug.DEEPSEEK:
        return f"Key forgotten: DeepSeek now uses the key set in {Variable.DEEPSEEK_KEY.value}."
    service = SERVICE_NAMES[now.plug]
    return (
        f"Key forgotten. DeepSeek has no other key, so {service} answers again, with {now.model}."
    )


def _values(changed: Sequence[Variable], now: ModelSettings) -> str:
    return "; ".join(f"{LABELS[variable]} is now {said(now, variable)}" for variable in changed)


def save_hint(progress: Progress | None) -> str:
    """这个函数给出 Save 旁边那句话：为什么现在点不了，或者点了会做什么。"""
    if progress is None:
        return "Type a trade in the chat to begin."
    if progress.stage is Stage.ASKING:
        return "Answer the question in the chat first, or say 'skip' to leave that trade out."
    if progress.can_save:
        return f"Saves {len(progress.records)} trade(s) to the book."
    return "Nothing here can be saved: every trade is left out or cannot be recorded."


# --- 这段话现在到哪一步 -------------------------------------------------------


def _where_it_stands(progress: Progress, settings: ModelSettings) -> list[str]:
    stage = progress.stage
    if stage is Stage.ASKING:
        return _asking(progress)
    if stage is Stage.REVIEWING:
        return _settled(progress)
    if stage is Stage.STOPPED:
        lines = ["Nothing from this passage will be recorded:"]
        return lines + [f"{_INDENT}{_report(report)}" for report in progress.stopped]
    if stage is Stage.REFUSED and progress.refused is not None:
        return [failure_words.passage_refused(progress.refused)]
    if stage is Stage.FAILED and progress.failure is not None:
        return [failure_words.model_failed(progress.failure, settings)]
    return [_ENDINGS.get(stage, f"{stage.value}.")]


_ENDINGS = {
    Stage.NO_TRADE: "No trade was found in this passage, so nothing will be recorded.",
    Stage.CANCELLED: "This passage was not saved: nothing from it is kept.",
}


def _asking(progress: Progress) -> list[str]:
    question = progress.question
    if question is None:
        return []
    return [
        question.text,
        *(f"{_INDENT}{choice}" for choice in question.choices),
        *(f"{_INDENT}{note}" for note in question.notes),
    ]


def _settled(progress: Progress) -> list[str]:
    lines = [
        f"Trade {number}: cannot be recorded: {trade.reason.value}."
        for number, trade in enumerate(progress.trades, start=1)
        if trade.status is TradeStatus.CANNOT_RECORD and trade.reason is not None
    ]
    lines += fees_left_out(progress)
    if progress.can_save:
        lines.append(
            f"Every trade is settled; {len(progress.records)} will be saved. Check the table, "
            "then press Save. Don't save leaves one trade out; Discard all drops the passage."
        )
    else:
        lines.append(
            "Every trade is settled, but none can be saved. Press Discard all to end this passage."
        )
    if progress.note is not None:
        lines.append(f"Not done: {progress.note}.")
    return lines


def _report(report: Report) -> str:
    reason = REASONS.get(report.kind, report.kind.value)
    if report.evidence is None:
        return reason
    return f"'{report.evidence}': {reason}"


def _joined(lines: list[str]) -> str:
    return "\n".join(lines)
