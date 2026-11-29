"""这个文件管一件事：从截图念出的订单文字开始记账，再配上人在旁边打的备注。

截图里是订单的事实。人在旁边打的备注可能说得更多，比如屏幕上没有的手续费。
两样先分开放，合成一段话之后，才走和打字的话一样的路（recording.start）：
判断、抽取、检查、追问。这里给出三样东西，调用方可以先把念出的文字给人看再往下走：
- read_screenshot：把图片给视觉模型，返回念出的内容，或为什么什么也没念出。它不生成 Progress。
- joined_passage：念出的文字在前，再接 NOTE_SEPARATOR 和备注，各自去掉两头空白。
- start_from_reading：拿一次念成了的结果、要用的文字和备注，合成一段话，交给 recording.start。

这个文件不管图片怎么念，那是 extraction.picture_reading 的事。
买卖草稿里的原话就是合成后的那一段话。这里不写任何东西，也不留图片。
当前时刻和时区从外面传进来，这里不读时钟和本机时区。
"""

from __future__ import annotations

import dataclasses
from datetime import datetime

from ledger_hand.core.assets import BUILT_IN_ASSETS, AssetTable
from ledger_hand.core.stock_names import RememberedName
from ledger_hand.extraction.picture_reading import (
    PictureNotRead,
    PictureRead,
    PictureReading,
    read_picture,
)
from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.asset_pick import ASSET_PICK_PROMPT, AssetPickPrompt
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.screen import SCREEN_PROMPT
from ledger_hand.flows.last_money import LastMoneyLookup
from ledger_hand.flows.progress import (
    DEFAULT_TUNING,
    Call,
    Progress,
    Step,
    Tuning,
)
from ledger_hand.flows.recording import start
from ledger_hand.ports import ModelPort, Picture, StoragePort

# 图片念出的文字和备注之间，隔一个空行。
NOTE_SEPARATOR = "\n\n"


def read_screenshot(picture: Picture, vision_model: ModelPort) -> PictureReading:
    """这个函数让 vision_model 念 picture，返回念出的内容，什么也没念出就返回原因。"""
    return read_picture(picture, vision_model)


def joined_passage(text: str, note: str) -> str:
    """这个函数把念出的文字和备注接成一段话，各自去掉两头空白。

    举例：text 是「买了2股KO」，note 是「手续费0.19欧元」。
    答：「买了2股KO」，空一行，再接「手续费0.19欧元」。
    备注是空白，就只返回念出的文字。念出的文字是空白，就只返回备注。

    什么时候出错：text 或 note 不是文字，抛 TypeError。
    """
    for name, value in (("text", text), ("note", note)):
        if not isinstance(value, str):
            raise TypeError(f"the {name} is text, not {type(value).__name__}")
    read, typed = text.strip(), note.strip()
    if not typed:
        return read
    if not read:
        return typed
    return f"{read}{NOTE_SEPARATOR}{typed}"


def start_from_reading(
    reading: PictureRead,
    model: ModelPort,
    *,
    now: datetime,
    zone: str,
    text: str | None = None,
    note: str = "",
    assets: AssetTable = BUILT_IN_ASSETS,
    tuning: Tuning = DEFAULT_TUNING,
    book: StoragePort | None = None,
    screen_prompt: PromptVersion = SCREEN_PROMPT,
    extract_prompt: PromptVersion = FIRST_PROMPT,
    hold_other_unit: bool = False,
    pick_assets: bool = False,
    pick_prompt: AssetPickPrompt = ASSET_PICK_PROMPT,
    last_money: LastMoneyLookup | None = None,
    unfinished: bool = False,
    name_table: bool = False,
    remembered: tuple[RememberedName, ...] = (),
) -> Progress:
    """这个函数用 model，开始记 reading（或 text）和 note 合成的那一段话。

    text 是人改过念出的文字时，要用的那份文字。
    读图的那次调用排在所有调用最前面。读图用的提示词版本也排在所有提示词最前面。
    它们的步骤都是 Step.READING。
    screen_prompt、extract_prompt 等其余参数原样交给 recording.start，不传就用它的默认值。

    什么时候出错：reading 是没念成的结果，抛 ValueError。
    reading 不是 PictureRead，抛 TypeError。时刻和时区不对，和 recording.start 一样抛错。
    """
    if isinstance(reading, PictureNotRead):
        raise ValueError("the picture was not read, so there is no text to start from")
    if not isinstance(reading, PictureRead):
        raise TypeError(f"a reading is a PictureRead, not {type(reading).__name__}")
    passage = joined_passage(reading.text if text is None else text, note)
    progress = start(
        passage,
        model,
        now=now,
        zone=zone,
        assets=assets,
        tuning=tuning,
        book=book,
        screen_prompt=screen_prompt,
        extract_prompt=extract_prompt,
        hold_other_unit=hold_other_unit,
        pick_assets=pick_assets,
        pick_prompt=pick_prompt,
        last_money=last_money,
        unfinished=unfinished,
        name_table=name_table,
        remembered=remembered,
    )
    return dataclasses.replace(
        progress,
        calls=(*_reading_calls(reading), *progress.calls),
        prompts=((Step.READING, reading.version), *progress.prompts),
    )


def _reading_calls(reading: PictureReading) -> tuple[Call, ...]:
    return tuple(Call(Step.READING, record) for record in reading.calls)
