"""这个文件管界面在两次重跑之间留下的东西：零件、这段话、聊天、设置改动。

Streamlit 每点一下、每发一条消息都从头跑页面，只有 ``st.session_state`` 在两次之间留着。
它留到浏览器标签页关掉为止。助手页的聊天和牌由 ``assistant_session`` 管，别的都只在这里碰它。
这里存的有：
- 零件（``wiring.Parts``）和建零件的办法：第一次要用才建，测试可以先放进自己的。
- 设置页上改的值：每次应用都带着全部改动重建零件，成功了才一起存。只活到标签页关掉。
- 设置页上贴的 DeepSeek 密钥：装在 ``TypedKey`` 里，单独存一个键，每次重建都带上。
- 正在记录的这段话（``Progress``）、聊天的每一行、Export 和设置页最后说的话（``Note``）。
- 设置页控件里的值，和上传框的轮次：上传框每轮换一个键，就等于清空了它。
- 念好等着检查的截图，和旁边两个框的文字。框的文字单独存，因为不画框时 Streamlit 会忘掉它。
截图这三样每个带截图的页面各存一份（``Spot``），一页念的截图另一页看不到。

这个文件不做任何决定，只存，也不写到磁盘。
"""

from __future__ import annotations

import enum
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

import streamlit as st
from streamlit.runtime.uploaded_file_manager import UploadedFile

from ledger_hand.extraction.picture_reading import PictureRead
from ledger_hand.flows.progress import Progress
from ledger_hand.settings import Secret, Variable
from ledger_hand.wiring import Parts, assemble

type Builder = Callable[..., Parts]

# 每样东西存在哪个键下；零件的键和建零件办法的键，也是测试放自己东西的地方。
PARTS_KEY = "ledger_hand.parts"
BUILDER_KEY = "ledger_hand.builder"
_CHANGES_KEY = "ledger_hand.changes"
# 设置页上贴的 DeepSeek 密钥存在这个键下；它只在这个标签页的内存里，从不写到别处。
_TYPED_KEY_KEY = "ledger_hand.typed_deepseek_key"
_PROGRESS_KEY = "ledger_hand.progress"
_CHAT_KEY = "ledger_hand.chat"
_NOTE_KEY = "ledger_hand.note.{place}"
_READING_KEY = "ledger_hand.screenshot.reading"
_BOX_KEY = "ledger_hand.screenshot.{box}"
_ROUND_KEY = "ledger_hand.screenshot.round"


class Kept(enum.Enum):
    """这个枚举只有一个成员，意思是「沿用存着的那把密钥」，好和「不要密钥」分开。"""

    KEY = "kept"


# 「沿用存着的那把密钥」，是 rebuild 的 key 默认值。
KEPT = Kept.KEY


class Speaker(enum.Enum):
    """这个枚举是一句话是谁说的；值是 Streamlit 画这一行时用的名字。"""

    PERSON = "user"
    PROGRAM = "assistant"


@dataclass(frozen=True)
class Line:
    """这个数据类是聊天里的一条消息，原样存着。"""

    speaker: Speaker
    text: str


class Tone(enum.Enum):
    """这个枚举是一条提示怎么显示：做成了、没什么可做、失败了。"""

    DONE = "done"
    NOTHING = "nothing"
    FAILED = "failed"


@dataclass(frozen=True)
class Note:
    """这个数据类是页面某处最后说的一句话，和它该怎么显示。"""

    tone: Tone
    text: str


class Place(enum.Enum):
    """这个枚举是提示显示在哪里：导出处或设置页。"""

    EXPORT = "export"
    SETTINGS = "settings"


class Box(enum.Enum):
    """这个枚举是念好的截图旁边的两个框：念出的字，和人写的备注。"""

    READ = "read"
    NOTE = "note"


@dataclass(frozen=True)
class Spot:
    """这个数据类是一个页面存截图的地方：念出的结果、两个框的文字、上传框的轮次。

    记账页用 ``RECORD_SPOT``，助手页用 ``ASSISTANT_SPOT``，所以两页从不共用一张截图。
    """

    reading: str
    box: str
    round: str


RECORD_SPOT = Spot(reading=_READING_KEY, box=_BOX_KEY, round=_ROUND_KEY)
ASSISTANT_SPOT = Spot(
    reading="ledger_hand.assistant.screenshot.reading",
    box="ledger_hand.assistant.screenshot.{box}",
    round="ledger_hand.assistant.screenshot.round",
)


def parts() -> Parts:
    """这个函数给出存着的零件；第一次带着存着的设置改动去建。

    什么时候出错：建不起来时抛 ``AssemblyError``。
    """
    kept = st.session_state.get(PARTS_KEY)
    if isinstance(kept, Parts):
        return kept
    built = _build(changes(), typed_key())
    st.session_state[PARTS_KEY] = built
    return built


def rebuild(wanted: Mapping[Variable, str], key: Secret | None | Kept = KEPT) -> Parts:
    """这个函数用 ``wanted`` 当全部改动重建零件，成功了才把零件、改动和密钥一起存。

    ``key`` 是设置页上贴的 DeepSeek 密钥：默认沿用存着的那把，
    给一把新的就换上，给 ``None`` 就丢掉（Reset all、Forget this key 才这样）。
    新旧零件的账本是同一种时，旧账本带进新零件。
    演示账本的东西在内存里，所以改设置前发的、保存的提议，改后还在。

    什么时候出错：建不起来时抛 ``AssemblyError``，存着的零件、改动和密钥都不变。
    所以贴的密钥和重建要么都成，要么都不成。
    """
    chosen = typed_key() if key is KEPT else key
    built = _build(MappingProxyType(dict(wanted)), chosen)
    kept = st.session_state.get(PARTS_KEY)
    same_kind = isinstance(kept, Parts) and kept.ledger_kind is built.ledger_kind
    if same_kind and isinstance(kept, Parts) and kept.ledger is not None:
        built = replace(built, ledger=kept.ledger)
    st.session_state[PARTS_KEY] = built
    st.session_state[_CHANGES_KEY] = dict(wanted)
    st.session_state[_TYPED_KEY_KEY] = chosen
    return built


def typed_key() -> Secret | None:
    """这个函数给出这个标签页里在设置页上贴过、正在用的 DeepSeek 密钥，没有就是 ``None``。"""
    kept = st.session_state.get(_TYPED_KEY_KEY)
    return kept if isinstance(kept, Secret) else None


def _build(wanted: Mapping[Variable, str], key: Secret | None) -> Parts:
    """这个函数交给建零件的办法去建；有贴的密钥才把它作为 ``deepseek_key`` 交进去。

    没有密钥时照原来的样子只交改动，所以测试放进来的旧建法不用跟着改。
    """
    builder = _builder()
    if key is None:
        return builder(wanted)
    return builder(wanted, deepseek_key=key)


def changes() -> Mapping[Variable, str]:
    """这个函数给出这个标签页里在设置页改过并已应用的值。"""
    kept = st.session_state.get(_CHANGES_KEY)
    return MappingProxyType(dict(kept) if isinstance(kept, dict) else {})


def _builder() -> Builder:
    given = st.session_state.get(BUILDER_KEY)
    return given if callable(given) else assemble


def progress() -> Progress | None:
    """这个函数给出正在记录的那段话，没有就是 ``None``。"""
    kept = st.session_state.get(_PROGRESS_KEY)
    return kept if isinstance(kept, Progress) else None


def keep(current: Progress | None) -> None:
    """这个函数把 ``current`` 存成正在记录的那段话；没有就存 ``None``。"""
    st.session_state[_PROGRESS_KEY] = current


def chat() -> tuple[Line, ...]:
    """这个函数给出到现在的聊天，旧的在前。"""
    kept = st.session_state.get(_CHAT_KEY, ())
    return tuple(kept)


def say(speaker: Speaker, text: str) -> None:
    """这个函数往聊天里加一条消息。"""
    st.session_state[_CHAT_KEY] = (*chat(), Line(speaker, text))


def typed(key: str) -> str | None:
    """这个函数给出刚从 ``key`` 下的聊天输入框发来的话，原样。"""
    value = st.session_state.get(key)
    return value if isinstance(value, str) else None


def note(place: Place) -> Note | None:
    """这个函数给出 ``place`` 处最后说的一句话，没有就是 ``None``。"""
    kept = st.session_state.get(_NOTE_KEY.format(place=place.value))
    return kept if isinstance(kept, Note) else None


def keep_note(place: Place, said: Note) -> None:
    """这个函数把 ``said`` 存成 ``place`` 处最后说的话。"""
    st.session_state[_NOTE_KEY.format(place=place.value)] = said


def offer(key: str, text: str) -> None:
    """这个函数给 ``key`` 下的输入框设成 ``text``；它已经有值就不动。"""
    if key not in st.session_state:
        st.session_state[key] = text


def put(key: str, value: object) -> None:
    """这个函数把 ``value`` 放进 ``key`` 下的控件；只能在控件重画之前用。"""
    st.session_state[key] = value


def reading(spot: Spot = RECORD_SPOT) -> PictureRead | None:
    """这个函数给出念好、等着检查的截图，没有就是 ``None``。"""
    kept = st.session_state.get(spot.reading)
    return kept if isinstance(kept, PictureRead) else None


def keep_reading(current: PictureRead | None, spot: Spot = RECORD_SPOT) -> None:
    """这个函数把 ``current`` 存成念好等着的截图；没有就存 ``None``。"""
    st.session_state[spot.reading] = current


def box_text(box: Box, spot: Spot = RECORD_SPOT) -> str:
    """这个函数给出为 ``box`` 存的文字；没有就是空字符串。"""
    kept = st.session_state.get(spot.box.format(box=box.value))
    return kept if isinstance(kept, str) else ""


def keep_box_text(box: Box, text: str, spot: Spot = RECORD_SPOT) -> None:
    """这个函数把 ``text`` 存成 ``box`` 里的内容。"""
    st.session_state[spot.box.format(box=box.value)] = text


def upload_round(spot: Spot = RECORD_SPOT) -> int:
    """这个函数给出这个标签页里上传框已经清空过几次。"""
    kept = st.session_state.get(spot.round)
    return kept if isinstance(kept, int) else 0


def next_upload_round(spot: Spot = RECORD_SPOT) -> None:
    """这个函数清空上传框：让它换一个键重画。"""
    st.session_state[spot.round] = upload_round(spot) + 1


def uploaded(key: str) -> bytes | None:
    """这个函数给出刚传到 ``key`` 下上传框的文件的字节；没有就是 ``None``。

    字节只在这里读，从不存。Streamlit 自己把文件放在内存里到标签页关掉，不写到别处。
    清空上传框也不会让它放手。
    """
    value = st.session_state.get(key)
    return value.getvalue() if isinstance(value, UploadedFile) else None
