"""这个文件给需要「写不进去的文件夹」的测试造这样一个文件夹，只在 Windows 上起作用。
macOS 和 Linux 上那些测试用 `chmod` 拿掉文件夹的写权限，这里的两个函数什么也不做。
Windows 不认文件夹上的那个权限位，所以这里用 `icacls` 加一条访问规则，之后再拿掉。
规则拒绝往里加文件或文件夹、拒绝删里面的东西；文件夹本身仍能读、能列出，里面已有文件的权限不变。
这里定义的名字：`refuse_writing_on_windows`、`allow_writing_on_windows`。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# Windows 里「所有人」的固定写法，不随系统语言变。
_EVERYONE = "*S-1-1-0"
# 拒绝的权限：往里写文件、往里建文件夹、删里面的东西。
_REFUSED = "(WD,AD,DC)"
# 这条规则同样加在里面的东西上，拒绝删里面的文件和文件夹。
_REFUSED_INSIDE = "(OI)(CI)(IO)(DE)"


def refuse_writing_on_windows(folder: Path) -> None:
    """这个函数在 Windows 上让 `folder` 不能往里加东西、不能删里面的东西；别的系统什么也不做。"""
    if sys.platform == "win32":
        subprocess.run(
            [
                "icacls",
                str(folder),
                "/deny",
                f"{_EVERYONE}:{_REFUSED}",
                "/deny",
                f"{_EVERYONE}:{_REFUSED_INSIDE}",
            ],
            check=True,
            capture_output=True,
        )


def allow_writing_on_windows(folder: Path) -> None:
    """这个函数在 Windows 上拿掉 `refuse_writing_on_windows` 加的那条规则；别的系统什么也不做。"""
    if sys.platform == "win32":
        subprocess.run(
            ["icacls", str(folder), "/remove:d", _EVERYONE], check=True, capture_output=True
        )
