"""这个文件是真模型那一档的两条测试：一张图进去、话出来；关掉思考的请求，服务器收不收。
它标了 `live_model`，平时被自动跳过；`scripts/check.sh live` 才会跑，用设置里点名的视觉模型。
视觉模型名由 `LEDGER_HAND_MODEL_VISION_NAME` 设；没有这个模型时不跳过。
第一条会因此失败；第二条只在服务器拒掉请求时失败，模型不在不算拒。
两条都把思考设成关（`Thinking.OFF`），不管默认是什么，并印出来。
图是 64 乘 64 像素的纯红色，用标准库在内存里画，不写成文件。回答对不对的细节只印出来，不判断。
"""

from __future__ import annotations

import binascii
import dataclasses
import struct
import sys
import time
import zlib
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.extraction.extractor import ModelFailed, extract
from ledger_hand.llm.connect import connect_vision_model
from ledger_hand.ports import Message, ModelErrorKind, Picture, PictureKind, Role
from ledger_hand.settings import ModelSettings, Thinking, load_model_settings
from scripts.try_extraction import show_result
from tests.live.test_live_extraction import PASSAGES

pytestmark = pytest.mark.live_model

ZONE = "Europe/Budapest"
NOW = datetime(2026, 10, 5, 18, 30, tzinfo=ZoneInfo(ZONE))
SIDE = 64
RED = (220, 30, 30)
ASKED = "What colour is this picture? Answer with one word."


def plain_png(side: int, colour: tuple[int, int, int]) -> bytes:
    """这个函数在内存里画一张纯色 PNG，边长 `side` 个像素，不写进任何文件。"""

    def chunk(kind: bytes, data: bytes) -> bytes:
        checksum = binascii.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)

    rows = b"".join(b"\x00" + bytes(colour) * side for _ in range(side))
    header = struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def thinking_off() -> ModelSettings:
    """这个函数给出设置读出的设置，只把思考改成关（`Thinking.OFF`）。"""
    return dataclasses.replace(load_model_settings(), think=Thinking.OFF)


def test_a_picture_goes_in_and_words_come_back_from_the_vision_model() -> None:
    """把纯红的图和「这张图是什么颜色，用一个词答」递给视觉模型，思考关着。
    期望回话不是空的，且回话记录里的模型名就是设置里的视觉模型；有没有答出红色只印出来。"""
    settings = thinking_off()
    picture = Picture(plain_png(SIDE, RED), PictureKind.PNG)
    assert struct.unpack(">II", picture.data[16:24]) == (SIDE, SIDE)
    model = connect_vision_model(settings)

    started = time.monotonic()
    reply = model.chat_with_pictures([Message(Role.USER, ASKED)], [picture])
    took = time.monotonic() - started

    print()
    print(f"vision model: {settings.vision_model}, thinking: {settings.think.value}")
    print(f"picture: {SIDE} by {SIDE} pixels, one colour, rgb {RED}, {len(picture.data)} bytes")
    print(f"reply: {reply.text!r}")
    print(f"named the colour red: {'red' in reply.text.lower()}")
    record = reply.record
    print(
        f"call: {record.model}, {record.elapsed_seconds:.2f} s, {record.prompt_tokens} tokens "
        f"read, {record.reply_tokens} written, {record.finish.value}; took {took:.2f} s"
    )
    assert reply.text.strip()
    assert record.model == settings.vision_model


def test_the_server_takes_thinking_off_from_the_vision_model() -> None:
    """用视觉模型、思考关着，抽取一段虚构的中文话（买 0.8 个以太坊，成交价 3,150，手续费 0.6U）。
    期望服务器没有把请求拒掉（服务器错误且状态码 400 到 499）。
    模型答了什么，空回复也算，只印出来。"""
    settings = thinking_off()
    passage = str(PASSAGES[0].values[0])
    model = connect_vision_model(settings)

    started = time.monotonic()
    result = extract(passage, model, now=NOW, zone=ZONE)
    took = time.monotonic() - started

    print()
    print(f"vision model: {settings.vision_model}, thinking: {settings.think.value}")
    show_result(result, passage, ZONE, sys.stdout)
    print(f"whole passage took {took:.2f} s")
    if isinstance(result, ModelFailed):
        error = result.error
        refused = (
            error.kind is ModelErrorKind.SERVER_ERROR
            and error.status is not None
            and 400 <= error.status <= 499
        )
        assert not refused, f"the server turned the request down: {error}"
