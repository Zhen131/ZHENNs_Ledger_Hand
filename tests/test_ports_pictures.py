"""这个文件测图片的形状，和模型接口里带图片的那种调用。
图片是 PNG 或 JPEG 文件的字节，加上它是这两种里的哪一种。
字节不是字节、是空的，或开头和声明的种类对不上，都要被拒绝。
这里的字节只是测试里编的文件开头几个字节，不读也不存任何图片文件。
"""

from __future__ import annotations

import inspect

import pytest

from ledger_hand.ports import ModelPort, Picture, PictureKind, picture_kind

PNG_START = b"\x89PNG\r\n\x1a\n"
JPEG_START = b"\xff\xd8\xff"
PNG = PNG_START + b"\x00\x00\x00\rIHDR invented"
JPEG = JPEG_START + b"\xe0\x00\x10JFIF invented"


def test_the_kinds_are_png_and_jpeg_named_by_their_media_types() -> None:
    """图片种类只有两种：PNG 对应 `image/png`，JPEG 对应 `image/jpeg`。"""
    assert {kind.name: kind.value for kind in PictureKind} == {
        "PNG": "image/png",
        "JPEG": "image/jpeg",
    }


@pytest.mark.parametrize(("data", "kind"), [(PNG, PictureKind.PNG), (JPEG, PictureKind.JPEG)])
def test_a_picture_keeps_its_bytes_and_its_kind(data: bytes, kind: PictureKind) -> None:
    """用合格的 PNG 或 JPEG 字节造图片，字节和种类原样存着。"""
    picture = Picture(data, kind)

    assert picture.data == data
    assert picture.kind is kind


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (PNG, PictureKind.PNG),
        (JPEG, PictureKind.JPEG),
        (PNG_START, PictureKind.PNG),
        (JPEG_START, PictureKind.JPEG),
        (b"GIF89a invented", None),
        (b"\x89PNG\r\n", None),
        (b"\xff\xd8", None),
        (b"", None),
        (b"plain text", None),
    ],
)
def test_the_kind_is_told_by_the_first_bytes(data: bytes, expected: PictureKind | None) -> None:
    """只看开头的字节认种类：完整的和只有开头的 PNG、JPEG 都认得出。
    GIF、被截短的开头、空字节、普通文字的字节，都认不出，得 `None`。
    """
    assert picture_kind(data) is expected


@pytest.mark.parametrize("data", ["\x89PNG\r\n\x1a\n", bytearray(PNG), memoryview(PNG), None, 7])
def test_the_kind_of_anything_but_bytes_is_not_told(data: object) -> None:
    """认种类时给的不是字节（文字、`bytearray`、`memoryview`、`None`、数字），抛 `TypeError`。"""
    with pytest.raises(TypeError):
        picture_kind(data)  # type: ignore[arg-type]


@pytest.mark.parametrize("data", ["\x89PNG\r\n\x1a\n", bytearray(PNG), memoryview(PNG), None, 7])
def test_a_picture_is_bytes(data: object) -> None:
    """造图片时给的数据不是字节（文字、`bytearray`、`memoryview`、`None`、数字），
    抛 `TypeError`，说明里有 `a picture is bytes`。
    """
    with pytest.raises(TypeError, match="a picture is bytes"):
        Picture(data, PictureKind.PNG)  # type: ignore[arg-type]


@pytest.mark.parametrize("kind", ["image/png", "PNG", None])
def test_a_pictures_kind_is_a_picture_kind(kind: object) -> None:
    """造图片时种类给的不是 `PictureKind`，抛 `TypeError`。

    例如文字 `"image/png"`、文字 `"PNG"` 或 `None`。
    """
    with pytest.raises(TypeError, match="PictureKind"):
        Picture(PNG, kind)  # type: ignore[arg-type]


def test_an_empty_picture_is_refused() -> None:
    """字节是空的，抛 `ValueError`，说明里有 `cannot be empty`。"""
    with pytest.raises(ValueError, match="cannot be empty"):
        Picture(b"", PictureKind.PNG)


@pytest.mark.parametrize(
    ("data", "kind"),
    [
        (JPEG, PictureKind.PNG),
        (PNG, PictureKind.JPEG),
        (b"GIF89a invented", PictureKind.PNG),
        (b"plain text", PictureKind.JPEG),
        (b" " + PNG, PictureKind.PNG),
    ],
)
def test_bytes_that_do_not_start_as_the_kind_declared_are_refused(
    data: bytes, kind: PictureKind
) -> None:
    """字节的开头和声明的种类对不上，抛 `ValueError`。
    五组：JPEG 字节声明成 PNG；PNG 字节声明成 JPEG；GIF 字节声明成 PNG；
    普通文字声明成 JPEG；PNG 字节前面多一个空格，声明成 PNG。
    """
    with pytest.raises(ValueError, match="do not start as a file of"):
        Picture(data, kind)


def test_a_picture_is_shown_by_its_kind_and_size_not_its_bytes() -> None:
    """图片的 `repr` 只写种类和字节数，形如 `Picture(PNG, N bytes)`，不含图片内容。"""
    shown = repr(Picture(PNG, PictureKind.PNG))

    assert shown == f"Picture(PNG, {len(PNG)} bytes)"
    assert "IHDR" not in shown


def test_a_picture_cannot_be_changed() -> None:
    """造好的图片不能改：给它的 `data` 重新赋值，抛 `AttributeError`。"""
    picture = Picture(PNG, PictureKind.PNG)

    with pytest.raises(AttributeError):
        picture.data = JPEG  # type: ignore[misc]


def test_the_model_port_has_exactly_three_calls() -> None:
    """模型接口对外的调用正好三个：`chat`、`chat_with_pictures`、`chat_with_tools`。"""
    calls = {
        name
        for name, member in vars(ModelPort).items()
        if inspect.isfunction(member) and not name.startswith("_")
    }

    assert calls == {"chat", "chat_with_pictures", "chat_with_tools"}


def test_the_call_with_pictures_takes_messages_pictures_and_parameters_but_no_schema() -> None:
    """带图片的调用，参数依次是消息、图片、调用参数，没有回复格式这一项。
    调用参数只能用名字给，默认是 `None`。
    """
    signature = inspect.signature(ModelPort.chat_with_pictures)

    assert list(signature.parameters) == ["self", "messages", "pictures", "parameters"]
    assert signature.parameters["parameters"].kind is inspect.Parameter.KEYWORD_ONLY
    assert signature.parameters["parameters"].default is None
