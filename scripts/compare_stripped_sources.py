"""这个文件是「只改了注释」的证明程序：比较两个提交里 tests/ 下的文件。

    .venv/bin/python scripts/compare_stripped_sources.py START [END] [--only PATH ...]
                                                         [--only-list FILE]

START 和 END 是提交（或分支名）。省略 END 时，拿工作区里的文件当终点，
所以提交之前就能查。文件内容用 ``git show <提交>:<路径>`` 读，不切分支。

比三样东西，任何一样不同就以 1 退出，并说出是哪个文件：

1. 每个 .py 文件去掉注释和说明文字（模块、类、函数里第一句字符串）后的语法树，
   用不带行号的 ``ast.dump``。别的字符串一个都不去掉。
2. 写给工具看的命令（``# type: ignore``、``# noqa``、``# pragma``、``# fmt:``、
   ``# ruff:``、``# mypy:`` 等）的条数，和每条所在的那行代码。
   加了说明文字行号会变，所以位置按「它那一行去掉注释后的代码」算；
   独占一行的命令，按「它下面第一行代码」算。
3. tests/ 下不是 .py 的文件，逐字节比。新增和删除文件也算不同。

``--only`` 或 ``--only-list`` 给出「只许改这些文件」：清单外的文件有任何改动都报。

退出码：0 相同；1 有不同；2 参数或 git 出错。
"""

from __future__ import annotations

import argparse
import ast
import io
import re
import subprocess
import sys
import tokenize
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = "tests"

# 写给工具看的命令：长得像注释，其实会改变检查或运行。
TOOL_COMMAND = re.compile(
    r"#\s*(type:|noqa|pragma|fmt:|ruff:|mypy:|pylint:|isort:|pyright:)"
    r"|^#!|^#.*coding[:=]"
)
SKIP_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


class GitError(Exception):
    """git 命令失败时抛出，调用方以 2 退出。"""


def run_git(*args: str) -> bytes:
    """在仓库根目录跑一条 git 命令，返回标准输出；失败抛 GitError。"""
    done = subprocess.run(  # noqa: S603
        ["git", *args], cwd=ROOT, capture_output=True, check=False
    )
    if done.returncode != 0:
        raise GitError(done.stderr.decode(errors="replace").strip())
    return done.stdout


def list_files(rev: str | None) -> list[str]:
    """列出 tests/ 下的文件；rev 为 None 时列工作区（含未跟踪、不含被忽略的）。"""
    if rev is None:
        out = run_git("ls-files", "-co", "--exclude-standard", "--", TESTS_DIR)
    else:
        out = run_git("ls-tree", "-r", "--name-only", rev, "--", TESTS_DIR)
    names = out.decode().splitlines()
    return sorted(
        n for n in names if not SKIP_PARTS & set(Path(n).parts) and not n.endswith(".pyc")
    )


def read_file(rev: str | None, path: str) -> bytes | None:
    """读一个文件的字节；这个提交（或工作区）里没有它就返回 None。"""
    if rev is None:
        full = ROOT / path
        return full.read_bytes() if full.is_file() else None
    try:
        return run_git("show", f"{rev}:{path}")
    except GitError:
        return None


def docstring_nodes(tree: ast.AST) -> list[ast.Expr]:
    """找出所有说明文字节点：模块、类、函数体里的第一句字符串。"""
    found: list[ast.Expr] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        first = node.body[0] if node.body else None
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            found.append(first)
    return found


def stripped_dump(tree: ast.Module) -> str:
    """去掉说明文字后，输出不带行号的语法树文字。"""
    drop = {id(n) for n in docstring_nodes(tree)}
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list):
            node.body = [s for s in body if id(s) not in drop]  # type: ignore[attr-defined]
    return ast.dump(tree, include_attributes=False)


def norm(text: str) -> str:
    """把一行代码里的连续空白压成一个空格，去掉两头空白。"""
    return " ".join(text.split())


def tool_commands(source: str, tree: ast.Module) -> Counter[tuple[str, str, str]]:
    """数出工具命令：每条记（命令文字，它所在那行去掉注释后的代码）。"""
    lines = source.splitlines()
    skip: set[int] = set()
    for doc in docstring_nodes(tree):
        skip.update(range(doc.lineno, (doc.end_lineno or doc.lineno) + 1))
    comment_only: set[int] = set()
    comments: list[tuple[int, int, str]] = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type != tokenize.COMMENT:
            continue
        row, col = tok.start
        comments.append((row, col, tok.string))
        if not lines[row - 1][:col].strip():
            comment_only.add(row)
    result: Counter[tuple[str, str, str]] = Counter()
    for row, col, text in comments:
        if not TOOL_COMMAND.search(text):
            continue
        target = lines[row - 1][:col]
        # 行尾的命令管它左边那行代码，独占一行的管下面第一行；两种不能互换。
        place = "inline"
        if not target.strip():
            place = "own-line"
            target = next_code_line(lines, row, comment_only, skip)
        result[(norm(text), place, norm(target))] += 1
    return result


def next_code_line(lines: list[str], row: int, comment_only: set[int], skip: set[int]) -> str:
    """找 row 下面第一行真代码：跳过空行、独占一行的注释、说明文字。"""
    for idx in range(row, len(lines)):
        number = idx + 1
        if number in comment_only or number in skip or not lines[idx].strip():
            continue
        return lines[idx]
    return ""


def python_signature(data: bytes) -> tuple[str, Counter[tuple[str, str, str]]]:
    """算出一个 .py 文件的（去说明文字后的语法树，工具命令计数）。"""
    source = data.decode("utf-8")
    tree = ast.parse(source)
    commands = tool_commands(source, tree)
    return stripped_dump(tree), commands


def compare_one(path: str, before: bytes | None, after: bytes | None) -> list[str]:
    """比较一个文件前后，返回不同之处的说明；相同返回空列表。"""
    if before is None:
        return [f"{path}: added (not in START)"]
    if after is None:
        return [f"{path}: deleted (not in END)"]
    if not path.endswith(".py"):
        return [] if before == after else [f"{path}: data file changed"]
    try:
        old_tree, old_cmds = python_signature(before)
        new_tree, new_cmds = python_signature(after)
    except (SyntaxError, UnicodeDecodeError) as exc:
        return [f"{path}: cannot parse ({exc})"]
    problems = []
    if old_tree != new_tree:
        problems.append(f"{path}: syntax tree differs (code changed beyond comments/docstrings)")
    if old_cmds != new_cmds:
        gone = sorted((old_cmds - new_cmds).elements())
        new = sorted((new_cmds - old_cmds).elements())
        problems.append(f"{path}: tool commands differ; removed {gone}; added {new}")
    return problems


def parse_args(argv: list[str]) -> argparse.Namespace:
    """读命令行参数。"""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("start", help="起点提交")
    parser.add_argument("end", nargs="?", help="终点提交；省略则比工作区")
    parser.add_argument("--only", action="append", default=[], help="只许改的文件，可重复")
    parser.add_argument("--only-list", help="只许改的文件清单，一行一个路径")
    return parser.parse_args(argv)


def allowed_set(args: argparse.Namespace) -> set[str] | None:
    """合并 --only 和 --only-list；都没给就返回 None（不限定）。"""
    names = list(args.only)
    if args.only_list:
        text = Path(args.only_list).read_text(encoding="utf-8")
        names += [ln.strip() for ln in text.splitlines() if ln.strip()]
    return set(names) if names else None


def main(argv: list[str]) -> int:
    """跑比较并打印结果。"""
    args = parse_args(argv)
    allowed = allowed_set(args)
    try:
        start_files = set(list_files(args.start))
        end_files = set(list_files(args.end))
        problems: list[str] = []
        changed = 0
        for path in sorted(start_files | end_files):
            before, after = read_file(args.start, path), read_file(args.end, path)
            if before != after:
                changed += 1
                if allowed is not None and path not in allowed:
                    problems.append(f"{path}: changed but not in the allowed list")
            problems += compare_one(path, before, after)
    except GitError as exc:
        print(f"git error: {exc}", file=sys.stderr)
        return 2
    for line in problems:
        print(line)
    end_name = args.end or "working tree"
    if problems:
        print(f"DIFFERENT: {len(problems)} problem(s); {changed} file(s) changed")
        return 1
    print(
        f"SAME: {args.start} vs {end_name}: only comments/docstrings changed in {changed} file(s)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
