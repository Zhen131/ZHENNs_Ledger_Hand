"""这个文件管一件事：写出一个导出 JSON，而且绝不盖掉已经有的同名文件。

先把文字写进同一个文件夹里的隐藏临时文件，并刷到磁盘。
再用硬链接给它起真名，名字被占了硬链接会失败，最后删掉临时文件。
所以真名下永远是一份完整的文件。同名文件已经在，就原样留着。
同一秒导出两次会得到同一个名字，这就是会碰上的情况。
不管哪一步失败，临时文件都会删掉。

这个文件不管文件内容怎么来，那是 exporting 的事。
文件夹不存在就先建出来。
"""

from __future__ import annotations

import enum
import os
import uuid
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path


class WriteProblem(enum.Enum):
    """导出 JSON 没写出来的原因。"""

    NAME_TAKEN = "a file of that name is already there; it was left as it is"
    CANNOT_WRITE = "the file could not be written"


@dataclass(frozen=True)
class NotWritten:
    """没写出文件的原因，加上系统说的话。"""

    problem: WriteProblem
    detail: str


def write_new_file(folder: Path, name: str, text: str) -> Path | NotWritten:
    """这个函数把 text 按 UTF-8 写成 folder 里的新文件 name，返回路径，写不成就返回原因。

    什么时候出错：同名文件已经在，返回 NotWritten(NAME_TAKEN)，旧文件不动。
    建文件夹或写文件出系统错误，返回 NotWritten(CANNOT_WRITE)。
    """
    target = folder / name
    temporary = folder / f".{name}.{uuid.uuid4().hex}.partial"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        _write_whole(temporary, text)
        try:
            os.link(temporary, target)
        except FileExistsError:
            return NotWritten(WriteProblem.NAME_TAKEN, str(target))
    except OSError as error:
        return NotWritten(WriteProblem.CANNOT_WRITE, str(error))
    finally:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)
    return target


def _write_whole(path: Path, text: str) -> None:
    """这个函数在 path 写一个新文件，内容是 text，返回前已刷到磁盘。"""
    with path.open("xb") as file:
        file.write(text.encode("utf-8"))
        file.flush()
        os.fsync(file.fileno())
