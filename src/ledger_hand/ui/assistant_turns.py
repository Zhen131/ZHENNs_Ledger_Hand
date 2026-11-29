"""这个文件管助手页上人打字、点按钮、传文件时发生的事：把它们交给流程。

这里每个函数在控件被用到时跑，在页面重画之前。
它们把东西交给流程，再把流程交回来的存下来（``assistant_session``）。
一句话怎么被收下，由 ``conversation.say`` 定，不在这里。

- ``take_typed``、``take_text``：聊天里的话，或按钮代表的答案，都同样交给 ``conversation.say``。
  账本、模型、步数上限和调参用零件里的，「现在」用零件的时钟。发出去的提议存成牌。
- ``check_with_ledger``：问账本页一张牌的每个提议到哪了，只在点按钮时问。
- ``save_in_demo``、``reject_in_demo``：去演示账本保存或拒绝，没做成就在聊天里说为什么。
- 截图那四个函数：截图存在 ``session.ASSISTANT_SPOT``，文件由 ``uploading.read_upload`` 检查和念。
流程每交回一次结果，助手记录（``assistant_record.keep``）就加一条；记不进去，说过的事照样做。
没有账本，或步数设置被拒，什么都不交给流程。选了账本页但没连上时，打的字也不交，页面说怎么连。
"""

from __future__ import annotations

from datetime import datetime

from ledger_hand.flows.asset_names import NamesFile
from ledger_hand.flows.assistant_record import Kept, NotKept, entry_for, keep
from ledger_hand.flows.conversation import Route, Said, ScreenshotText, say, say_from_reading
from ledger_hand.flows.standing import (
    DemoDone,
    DemoOutcome,
    LedgerKind,
    demo_reject,
    demo_save,
    standing,
)
from ledger_hand.flows.uploading import UploadNotRead, read_upload
from ledger_hand.ledger.link_keeper import LinkKeeper
from ledger_hand.settings import SERVICES
from ledger_hand.ui import assistant_ledger, assistant_session, sayings, session
from ledger_hand.ui.assistant_card_words import card_contents
from ledger_hand.ui.assistant_failure_words import (
    Stop,
    demo_words,
    screenshot_not_read,
)
from ledger_hand.ui.assistant_link_words import not_connected
from ledger_hand.ui.assistant_session import Card, NoteTone
from ledger_hand.ui.session import ASSISTANT_SPOT, Box
from ledger_hand.wiring import Parts


def usable(parts: Parts) -> Stop | None:
    """这个函数说用 ``parts`` 为什么什么都交不进流程；能交就是 ``None``。"""
    if parts.ledger is None:
        return Stop.NO_LEDGER
    if parts.steps_refused is not None:
        return Stop.STEPS_REFUSED
    if parts.price_gap_refused is not None:
        return Stop.PRICE_GAP_REFUSED
    if parts.rate_gap_refused is not None:
        return Stop.RATE_GAP_REFUSED
    if parts.names_refused is not None:
        return Stop.NAMES_REFUSED
    return None


def names_file(parts: Parts) -> NamesFile | None:
    """这个函数给出这类账本对应的、存人回答的那个文件。

    人的回答不记，或零件没有数据文件夹，就是 ``None``。
    演示账本的回答从不用在账本页上，反过来也一样。
    """
    if not parts.remember_names or parts.places is None:
        return None
    return NamesFile(parts.places.asset_names, parts.ledger_kind or LedgerKind.DEMO)


def take_typed(key: str) -> None:
    """这个函数收下刚从 ``key`` 下的聊天输入框发来的话。"""
    text = session.typed(key)
    if text is not None:
        take_text(text)


def take_text(text: str) -> None:
    """这个函数把 ``text`` 交给助手，并存下结果。"""
    parts = assistant_ledger.parts_now()
    if usable(parts) is not None or parts.ledger is None:
        return
    if not assistant_ledger.page_connected(parts):
        assistant_session.add_exchange(words=text, note=_not_connected(), tone=NoteTone.FAILED)
        return
    if session.reading(ASSISTANT_SPOT) is not None:
        assistant_session.add_exchange(words=text, note=sayings.screenshot_waiting())
        return
    now = parts.clock()
    said = say(
        assistant_session.chat(),
        text,
        model=parts.model,
        ledger=parts.ledger,
        now=now,
        zone=parts.zone,
        max_steps=parts.assistant_steps,
        tuning=parts.tuning,
        price_gap=parts.price_gap,
        rate_gap=parts.rate_gap,
        name_table=parts.name_table,
        names=names_file(parts),
    )
    _kept(text, said, now)


def _not_connected() -> str:
    """这个函数给出选了账本页却没连上时说的话。"""
    found = assistant_ledger.keeper()
    if not isinstance(found, LinkKeeper):
        return not_connected(None, None, None)
    return not_connected(found.state(), found.port, found.page_port)


def _recorded(words: str, said: Said, now: datetime) -> Kept | NotKept:
    """这个函数把 ``words`` 的结果加进助手记录，存在零件指定的地方。"""
    parts = assistant_ledger.parts_now()
    settings = parts.settings
    service = SERVICES.get(settings.plug)
    entry = entry_for(
        said,
        words=words,
        at=now,
        model=settings.model,
        vision_model=settings.vision_model if said.route is Route.SCREENSHOT else None,
        ledger=parts.ledger_kind or LedgerKind.DEMO,
        plug=settings.plug.value,
        service=None if service is None else service.name,
        address=settings.base_url,
    )
    return keep(parts.places.assistant_record if parts.places is not None else None, entry)


def _kept(words: str, said: Said, now: datetime) -> None:
    """这个函数存下 ``words`` 的结果，发出去的每一种东西各存一张牌。

    一次记的几笔买卖共用一张牌。
    牌里按说出来的先后，放账本留着等人确认的每个提议。
    改一笔或删一笔各有自己的牌。
    """
    assistant_session.keep_chat(said.state)
    kept = _recorded(words, said, now)
    exchange = assistant_session.add_exchange(words=words, said=said, kept=kept)
    for content in card_contents(said):
        assistant_session.add_card(Card(exchange=exchange.number, content=content))


def start_new_chat() -> None:
    """这个函数忘掉这段聊天，没答的追问一起丢。"""
    assistant_session.new_chat()


def check_with_ledger(proposals: tuple[str, ...]) -> None:
    """这个函数问账本 ``proposals`` 里每个提议现在到哪了，并存下它的回答。"""
    ledger = assistant_ledger.parts_now().ledger
    if ledger is None:
        return
    for proposal in proposals:
        assistant_session.keep_checked(standing(ledger, proposal))


def save_in_demo(proposal: str) -> None:
    """这个函数在演示账本里保存 ``proposal``；没存成就说为什么。"""
    ledger = session.parts().ledger
    if ledger is not None:
        _said_unless_done(demo_save(ledger, proposal))


def reject_in_demo(proposal: str) -> None:
    """这个函数在演示账本里拒绝 ``proposal``；没拒成就说为什么。"""
    ledger = session.parts().ledger
    if ledger is not None:
        _said_unless_done(demo_reject(ledger, proposal))


def _said_unless_done(done: DemoDone) -> None:
    if done.outcome is not DemoOutcome.DONE:
        assistant_session.add_exchange(note=demo_words(done), tone=NoteTone.FAILED)


def take_screenshot(key: str, read_key: str, note_key: str) -> None:
    """这个函数收下刚传到 ``key`` 下的文件：检查并念出来，念不了就说为什么。"""
    data = session.uploaded(key)
    session.next_upload_round(ASSISTANT_SPOT)
    state = assistant_session.chat()
    waiting = state.recording is not None or state.editing is not None
    if data is None or waiting or session.reading(ASSISTANT_SPOT) is not None:
        return
    parts = session.parts()
    if parts.steps_refused is not None:
        return
    outcome = read_upload(
        data, parts.settings, vision_model=parts.vision_model, check=parts.vision_check
    )
    if isinstance(outcome, UploadNotRead):
        _fill_boxes(read_key, note_key, "")
        sentence = screenshot_not_read(outcome, parts.settings)
        assistant_session.add_exchange(note=sentence, tone=NoteTone.FAILED)
        return
    session.keep_reading(outcome.reading, ASSISTANT_SPOT)
    _fill_boxes(read_key, note_key, outcome.reading.text)
    assistant_session.add_exchange(note=sayings.screenshot_read())


def keep_box(box: Box, key: str) -> None:
    """这个函数把 ``key`` 下的框现在的内容存成 ``box`` 的文字，存在助手页自己的地方。"""
    typed = session.typed(key)
    if typed is not None:
        session.keep_box_text(box, typed, ASSISTANT_SPOT)


def continue_screenshot(read_key: str, note_key: str) -> None:
    """这个函数把框里念出的字和备注，照现在的样子，当作人打的话去记录。"""
    reading = session.reading(ASSISTANT_SPOT)
    parts = assistant_ledger.parts_now()
    state = assistant_session.chat()
    waiting = state.recording is not None or state.editing is not None
    if reading is None or waiting or usable(parts) is not None or parts.ledger is None:
        return
    if not assistant_ledger.page_connected(parts):
        return
    keep_box(Box.READ, read_key)
    keep_box(Box.NOTE, note_key)
    shot = ScreenshotText(
        reading=reading,
        text=session.box_text(Box.READ, ASSISTANT_SPOT),
        note=session.box_text(Box.NOTE, ASSISTANT_SPOT),
    )
    now = parts.clock()
    said = say_from_reading(
        state,
        shot,
        model=parts.model,
        ledger=parts.ledger,
        now=now,
        zone=parts.zone,
        tuning=parts.tuning,
        price_gap=parts.price_gap,
        rate_gap=parts.rate_gap,
        name_table=parts.name_table,
        names=names_file(parts),
    )
    session.keep_reading(None, ASSISTANT_SPOT)
    _fill_boxes(read_key, note_key, "")
    _kept(said.recorded.progress.passage if said.recorded is not None else "", said, now)


def drop_screenshot(read_key: str, note_key: str) -> None:
    """这个函数丢掉念好的截图（有的话），什么都不发。"""
    if session.reading(ASSISTANT_SPOT) is None:
        return
    session.keep_reading(None, ASSISTANT_SPOT)
    _fill_boxes(read_key, note_key, "")
    assistant_session.add_exchange(note=sayings.screenshot_dropped())


def _fill_boxes(read_key: str, note_key: str, text: str) -> None:
    """这个函数把 ``text`` 放进「念出的字」框并清空备注框，存的和画的都改。"""
    session.keep_box_text(Box.READ, text, ASSISTANT_SPOT)
    session.keep_box_text(Box.NOTE, "", ASSISTANT_SPOT)
    session.put(read_key, text)
    session.put(note_key, "")
