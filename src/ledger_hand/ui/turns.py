"""这个文件管人发消息或点按钮时发生的事：把人的话和操作交给流程。

这里每个函数在对应的控件被用到时、页面重画之前跑，各做一件事。
- ``take_typed``、``take_text``：聊天里发来的话。没有买卖在记录时是一段新话，有追问等着时是答案。
  所有买卖都定了、这段话却还没保存也没丢时，不收，告诉人先保存或丢掉。
  有念好的截图等着检查时也不收，叫人先点 Continue 或 Drop。
- ``save_passage`` 保存、``discard_passage`` 整段丢掉、``drop_trade`` 留一笔不存。
- ``export_saved``：把还没导出的已保存买卖写进导出文件夹的新文件，并标记为已导出。
- ``take_screenshot``、``keep_box``、``continue_screenshot``、``drop_screenshot``：截图那一套。
  念好的字放进「念出的字」框，备注框空着；Continue 把两个框合成一段话，像打出来的一样往下走。
  一次的备注不带到下一张截图。

能不能做由流程的进度说了算；流程没给的控件，用了也什么都不做。
一段话结束（保存、丢掉、停了、被拒、没有买卖、失败）后什么都不留，表回到空的。
程序的回答放进聊天（``sayings``）。
"""

from __future__ import annotations

from ledger_hand.flows.exporting import ExportResult, export
from ledger_hand.flows.progress import Progress
from ledger_hand.flows.recording import answer, cancel, finish, remove, retuned, start
from ledger_hand.flows.saving import save
from ledger_hand.flows.screenshot import start_from_reading
from ledger_hand.flows.uploading import UploadNotRead, read_upload
from ledger_hand.ports import StorageError
from ledger_hand.settings import ModelSettings
from ledger_hand.ui import sayings, session
from ledger_hand.ui.session import Box, Note, Place, Speaker, Tone

# 导出的结果怎么显示：成功、没有新东西、失败。
_TONE_OF = {
    ExportResult.EXPORTED: Tone.DONE,
    ExportResult.NOTHING_NEW: Tone.NOTHING,
    ExportResult.REFUSED: Tone.FAILED,
    ExportResult.NOT_WRITTEN: Tone.FAILED,
    ExportResult.NOT_MARKED: Tone.FAILED,
}


def take_typed(key: str) -> None:
    """这个函数收下刚从 ``key`` 下的聊天输入框发来的话。"""
    text = session.typed(key)
    if text is not None:
        take_text(text)


def take_text(text: str) -> None:
    """这个函数把 ``text`` 当作一段新话，或者当作正在等的追问的答案。

    有追问等着时，用现在的零件读答案。
    设置改到一半，这段话剩下的就用新设置去问（``recording.retuned``）。
    这段话以前保存过，先给出一条提醒。
    """
    session.say(Speaker.PERSON, text)
    if session.reading() is not None:
        session.say(Speaker.PROGRAM, sayings.screenshot_waiting())
        return
    current = session.progress()
    if current is not None and current.settled:
        session.say(Speaker.PROGRAM, sayings.not_taken_yet(current))
        return
    parts = session.parts()
    if current is None:
        try:
            taken = start(
                text,
                parts.model,
                now=parts.clock(),
                zone=parts.zone,
                assets=parts.assets,
                tuning=parts.tuning,
                book=parts.book,
            )
        except StorageError as error:
            session.say(Speaker.PROGRAM, sayings.book_failed(error))
            return
        _started(taken, parts.settings)
        return
    taken = answer(retuned(current, parts.tuning), text, parts.model)
    session.say(Speaker.PROGRAM, sayings.after_answer(taken, parts.settings))
    _keep(taken)


def save_passage() -> None:
    """这个函数把这段话的记录存进小账，前提是流程说现在能保存。

    什么时候出错：小账写不进去（``StorageError``），在聊天里说没存成，这段话留着。
    """
    current = session.progress()
    if current is None or not current.can_save:
        return
    parts = session.parts()
    try:
        kept = save(finish(current), parts.book, now=parts.clock())
    except StorageError as error:
        session.say(Speaker.PROGRAM, sayings.not_saved(error))
        return
    session.say(Speaker.PROGRAM, sayings.saved(len(kept.trades)))
    session.keep(None)


def discard_passage() -> None:
    """这个函数丢掉整段话，前提是流程说现在能丢。"""
    current = session.progress()
    if current is None or not current.can_cancel:
        return
    dropped = cancel(current)
    session.say(Speaker.PROGRAM, sayings.after_answer(dropped, session.parts().settings))
    _keep(dropped)


def drop_trade(number: int) -> None:
    """这个函数把第 ``number`` 笔买卖（从 1 数）留出去不存，前提是流程说能留。"""
    current = session.progress()
    if current is None or number not in current.removable:
        return
    left = remove(current, number)
    session.say(Speaker.PROGRAM, sayings.after_removing(number, left))
    _keep(left)


def export_saved() -> None:
    """这个函数导出还没导出的已保存买卖，前提是零件里指明了导出文件夹。

    什么时候出错：小账读不了（``StorageError``），在导出的提示里说为什么。
    """
    parts = session.parts()
    if parts.places is None:
        return
    try:
        outcome = export(
            parts.book,
            parts.places.exports,
            now=parts.clock(),
            zone=parts.zone,
            coins=parts.assets.coins,
        )
    except StorageError as error:
        session.keep_note(Place.EXPORT, Note(Tone.FAILED, sayings.export_failed(error)))
        return
    session.keep_note(Place.EXPORT, Note(_TONE_OF[outcome.result], sayings.exported(outcome)))


def take_screenshot(key: str, read_key: str, note_key: str) -> None:
    """这个函数收下刚传到 ``key`` 下的文件：检查并念出来，念不了就说为什么。

    ``read_key`` 和 ``note_key`` 是旁边两个框的键。
    不管成不成，上传框都清空，换新的一轮。
    """
    data = session.uploaded(key)
    session.next_upload_round()
    if data is None or session.progress() is not None or session.reading() is not None:
        return
    parts = session.parts()
    outcome = read_upload(
        data, parts.settings, vision_model=parts.vision_model, check=parts.vision_check
    )
    if isinstance(outcome, UploadNotRead):
        _fill_boxes(read_key, note_key, "")
        session.say(Speaker.PROGRAM, sayings.screenshot_not_read(outcome, parts.settings))
        return
    session.keep_reading(outcome.reading)
    _fill_boxes(read_key, note_key, outcome.reading.text)
    session.say(Speaker.PROGRAM, sayings.screenshot_read())


def keep_box(box: Box, key: str) -> None:
    """这个函数把 ``key`` 下的框现在的内容存成 ``box`` 的文字。"""
    typed = session.typed(key)
    if typed is not None:
        session.keep_box_text(box, typed)


def continue_screenshot(read_key: str, note_key: str) -> None:
    """这个函数用框里念出的字和备注，照现在的样子合成一段话，开始记录。

    什么时候出错：小账读不了（``StorageError``）时，念出的字和两个框都原样留着，可以再点 Continue。
    """
    reading = session.reading()
    if reading is None:
        return
    keep_box(Box.READ, read_key)
    keep_box(Box.NOTE, note_key)
    parts = session.parts()
    try:
        taken = start_from_reading(
            reading,
            parts.model,
            now=parts.clock(),
            zone=parts.zone,
            text=session.box_text(Box.READ),
            note=session.box_text(Box.NOTE),
            assets=parts.assets,
            tuning=parts.tuning,
            book=parts.book,
        )
    except StorageError as error:
        session.say(Speaker.PROGRAM, sayings.book_failed(error))
        return
    session.keep_reading(None)
    _fill_boxes(read_key, note_key, "")
    session.say(Speaker.PERSON, taken.passage)
    _started(taken, parts.settings)


def drop_screenshot(read_key: str, note_key: str) -> None:
    """这个函数丢掉念好的截图（有的话），不调用模型。"""
    if session.reading() is None:
        return
    session.keep_reading(None)
    _fill_boxes(read_key, note_key, "")
    session.say(Speaker.PROGRAM, sayings.screenshot_dropped())


def _fill_boxes(read_key: str, note_key: str, text: str) -> None:
    """这个函数把 ``text`` 放进「念出的字」框并清空备注框，存的和画的都改。"""
    session.keep_box_text(Box.READ, text)
    session.keep_box_text(Box.NOTE, "")
    session.put(read_key, text)
    session.put(note_key, "")


def _started(taken: Progress, settings: ModelSettings) -> None:
    """这个函数说一段话收下后该说的话，并在还有事能发生时把它留着。"""
    reminder = sayings.seen_before(taken)
    if reminder is not None and not taken.over:
        session.say(Speaker.PROGRAM, reminder)
    session.say(Speaker.PROGRAM, sayings.after_start(taken, settings))
    _keep(taken)


def _keep(progress: Progress) -> None:
    """这个函数在这段话还有事能发生时留着它；结束了就什么都不留。"""
    session.keep(None if progress.over else progress)
