"""这个文件是「仓库里不许出现的文字」的扫描程序，真仓库和它自己的测试都用它。

它扫 Git 已经管着的文件，和 Git 会新加进来的文件，文件名和文件内容都扫。
找三类文字：这台电脑上的绝对路径、私人工作日志的编号、AI 助手的名字和署名尾注。
它只报告找到了什么，不改任何文件。

每条规则的写法，都让规则自己的源码不会被它命中。
所以这个文件不用豁免，别的文件也不用。
"""

from __future__ import annotations

import enum
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


class Kind(enum.Enum):
    """找到的是哪一类文字。"""

    LOCAL_PATH = "machine-specific absolute path"
    PRIVATE_LOG_ID = "private work-log identifier"
    TOOL_ATTRIBUTION = "assistant name or authorship trailer"


@dataclass(frozen=True)
class Finding:
    """一处命中；`line` 是 0 时，表示命中在文件名里。"""

    path: Path
    line: int
    kind: Kind
    text: str

    def __str__(self) -> str:
        # 用 `as_posix()`：macOS 和 Linux 上文字不变，Windows 上也用 `/` 分隔。
        shown = self.path.as_posix()
        where = f"{shown}:{self.line}" if self.line else f"{shown} (file name)"
        return f"{where}: {self.kind.value}: {self.text!r}"


class NotAGitCheckoutError(RuntimeError):
    """这里不是 Git 仓库，拿不到要扫的文件清单。"""


# 「粘连字符」：既不是英文字母也不是数字的单词字符，
# 也就是下划线，或别种文字里的字。
# `\b` 在它旁边看不出词界，所以紧贴它的编号要另写规则。
_GLUE = r"[^\WA-Za-z0-9]"


def _glued(shape: str) -> str:
    """把 `shape` 改成「前面或后面紧贴一个粘连字符」的写法。"""
    return rf"(?:(?<={_GLUE}){shape}(?![A-Za-z0-9])|(?<!\w){shape}(?={_GLUE}))"


_PATTERNS: tuple[tuple[Kind, re.Pattern[str]], ...] = (
    # macOS、Linux 和 Windows 上的用户主目录。
    (Kind.LOCAL_PATH, re.compile(r"/Users[/]")),
    (Kind.LOCAL_PATH, re.compile(r"(?<![\w.])/home[/]")),
    (Kind.LOCAL_PATH, re.compile(r"[A-Z]:\\Users[\\]", re.IGNORECASE)),
    # 工作日志的文件名编号、周文件夹名和分支名。
    (Kind.PRIVATE_LOG_ID, re.compile(r"\b\d{2,3}[A-Z]?(?:-[A-Z])?_W\d{1,2}\b", re.IGNORECASE)),
    (Kind.PRIVATE_LOG_ID, re.compile(r"\bweek\d{1,2}_\d{6}\b", re.IGNORECASE)),
    (Kind.PRIVATE_LOG_ID, re.compile(r"\bw\d{2}-\d{2}-[a-z]", re.IGNORECASE)),
    # 上面三种写法紧贴下划线，或紧贴别种文字时的版本。
    (
        Kind.PRIVATE_LOG_ID,
        re.compile(_glued(r"\d{2,3}[A-Z]?(?:-[A-Z])?_W\d{1,2}"), re.IGNORECASE),
    ),
    (Kind.PRIVATE_LOG_ID, re.compile(_glued(r"week\d{1,2}_\d{6}"), re.IGNORECASE)),
    (Kind.PRIVATE_LOG_ID, re.compile(rf"(?<={_GLUE})w\d{{2}}-\d{{2}}-[a-z]", re.IGNORECASE)),
    # AI 助手和厂商的名字，以及这类工具附加的署名尾注。
    (Kind.TOOL_ATTRIBUTION, re.compile(r"Cl[a]ude", re.IGNORECASE)),
    (Kind.TOOL_ATTRIBUTION, re.compile(r"Anthr[o]pic", re.IGNORECASE)),
    (Kind.TOOL_ATTRIBUTION, re.compile(r"Co-Auth[o]red-By", re.IGNORECASE)),
    (Kind.TOOL_ATTRIBUTION, re.compile(r"Gener[a]ted with", re.IGNORECASE)),
)


def scan_text(path: Path, text: str) -> list[Finding]:
    """扫一个文件，返回命中清单：文件名按第 0 行算，正文一行一行扫。"""
    numbered = [(0, path.as_posix()), *enumerate(text.splitlines(), start=1)]
    findings: list[Finding] = []
    for number, line in numbered:
        for kind, pattern in _PATTERNS:
            match = pattern.search(line)
            if match is not None:
                findings.append(Finding(path, number, kind, match.group()))
    return findings


def scan_repository(repo_root: Path) -> list[Finding]:
    """扫 `repo_root` 下 Git 管着的和会新加的每个文件，返回命中清单。"""
    findings: list[Finding] = []
    for relative in listed_files(repo_root):
        findings.extend(scan_text(relative, _text_of(repo_root / relative)))
    return findings


def listed_files(repo_root: Path) -> list[Path]:
    """Git 管着的和会新加的文件，路径相对 `repo_root`。

    被忽略的文件不算；没被忽略的新文件算，这样问题在提交前就能抓到。
    不是 Git 仓库时抛出 `NotAGitCheckoutError`。
    """
    command = ["git", "-C", str(repo_root), "ls-files", "-z"]
    command += ["--cached", "--others", "--exclude-standard"]
    try:
        done = subprocess.run(command, capture_output=True, check=False)
    except FileNotFoundError as error:
        raise NotAGitCheckoutError("git is not installed") from error
    if done.returncode != 0:
        raise NotAGitCheckoutError(done.stderr.decode("utf-8", "replace").strip())
    names = done.stdout.decode("utf-8").split("\0")
    return sorted({Path(name) for name in names if name})


def _text_of(path: Path) -> str:
    """读出文件的文字；文件已不在磁盘上或不是文字时，返回空串。"""
    try:
        return path.read_text(encoding="utf-8")
    except (FileNotFoundError, IsADirectoryError, UnicodeDecodeError):
        return ""
