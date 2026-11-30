"""这个文件是「测试文件注释写得对不对」的检查程序，只看形式，不看内容对不对。

    .venv/bin/python scripts/check_test_comments.py FILE_OR_LIST [...]

参数可以是 .py 文件、文件夹（递归找 .py），或者「文件清单文件」
（后缀 .txt，一行一个路径，空行忽略）。不是 .py 的路径忽略。

查八类问题，每条打印「文件:行 类别 说明」，最后一行汇总各类条数：

- no-header        没有中文文件头，或文件头第一句不以「这个文件」开头
                   （空的 __init__.py 也要有）
- no-test-doc      ``test_`` 函数没有中文说明文字
- no-helper-doc    帮手文件（不以 test_ 开头的 .py）里公开的函数、类、方法没有中文说明
- english          剩下的英文注释或英文说明文字（没有汉字、有英文单词的）
- long-sentence    一句超过 35 个汉字（句子以 。！？； 或空行为界）
- too-long         文件头超 8 行，或测试说明超 3 行
- jargon           命中「大白话的注释」第三节黑话对照表
- guess            含「猜」字的句子，只列出来，不算问题

前七类有任何一条就以 1 退出，``guess`` 不影响退出码。
写给工具看的命令（``# type: ignore``、``# noqa``、shebang 等）不算英文注释。
"""

from __future__ import annotations

import ast
import io
import re
import sys
import tokenize
from collections import Counter
from pathlib import Path

HAN = re.compile(r"[一-鿿]")
LATIN_WORD = re.compile(r"[A-Za-z]{2,}")
SENTENCE_END = re.compile(r"[。！？；]")
TOOL_COMMAND = re.compile(
    r"#\s*(type:|noqa|pragma|fmt:|ruff:|mypy:|pylint:|isort:|pyright:)"
    r"|^#!|^#.*coding[:=]"
)
MAX_SENTENCE_HAN = 35
MIN_ENGLISH_RUN = 3
# 这几种括起来的文字不算英文句子：反引号、「」、双引号、单引号。
QUOTED = re.compile(r"`[^`]*`|「[^」]*」|\"[^\"]*\"|'[^']*'")
MAX_HEADER_LINES = 8
MAX_TEST_DOC_LINES = 3
SKIP_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}

# 黑话对照表左栏。英文词按整词、不分大小写匹配；中文词直接找。
JARGON = [
    "派生", "重放", "回放", "replay", "装配", "组装", "委托", "代理", "hydration", "水合",
    "门禁", "gate", "quiesce", "停摆", "drain token", "fail-closed", "epoch",
    "快照", "事实", "fact", "契约", "合同", "幂等", "不变量", "invariant", "持久化",
    "序列化", "反序列化", "容差", "上下文", "context", "回调", "校验器",
    "validator", "投影", "projection",
]  # fmt: skip
JARGON_RE = re.compile(
    "|".join(
        rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])" if w.isascii() else re.escape(w) for w in JARGON
    ),
    re.IGNORECASE,
)

PROBLEM_KINDS = (
    "no-header",
    "no-test-doc",
    "no-helper-doc",
    "english",
    "long-sentence",
    "too-long",
    "jargon",
)


class Report:
    """收集一次检查里所有问题，并算汇总。"""

    def __init__(self) -> None:
        """建一个空的问题清单。"""
        self.items: list[tuple[str, int, str, str]] = []

    def add(self, path: str, line: int, kind: str, message: str) -> None:
        """记一条问题。"""
        self.items.append((path, line, kind, message))

    def counts(self) -> Counter[str]:
        """各类问题的条数。"""
        return Counter(kind for _, _, kind, _ in self.items)


def collect_paths(args: list[str]) -> list[Path]:
    """把参数展开成 .py 文件列表：文件、文件夹、清单文件都认。"""
    found: list[Path] = []
    for arg in args:
        path = Path(arg)
        if path.suffix == ".txt":
            lines = path.read_text(encoding="utf-8").splitlines()
            found += [Path(ln.strip()) for ln in lines if ln.strip()]
        elif path.is_dir():
            found += sorted(path.rglob("*.py"))
        else:
            found.append(path)
    unique = dict.fromkeys(p for p in found if p.suffix == ".py" and not SKIP_PARTS & set(p.parts))
    return list(unique)


def sentences(text: str) -> list[str]:
    """把一段文字切成句子：以 。！？； 和空行为界，同一段里的换行接在一起。"""
    result: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        joined = "".join(part.strip() for part in paragraph.splitlines())
        result += [s for s in SENTENCE_END.split(joined) if s.strip()]
    return result


def han_count(text: str) -> int:
    """数一段文字里的汉字个数。"""
    return len(HAN.findall(text))


def english_run(text: str) -> int:
    """数一行里最长的一串连续普通英文单词（纯字母、空格隔开）。

    反引号、「」和引号里的不算：那是代码名字，或者测试里用的英文句子。
    """
    best = run = 0
    for word in QUOTED.sub(" | ", text).split():
        if re.fullmatch(r"[A-Za-z]+[,;:.]?", word):
            run += 1
            best = max(best, run)
        else:
            run = 0
    return best


def check_text(report: Report, path: str, line: int, text: str, *, is_doc: bool) -> None:
    """对一块注释或说明文字查：英文、长句、黑话、猜。"""
    if not HAN.search(text) and LATIN_WORD.search(text):
        what = "English docstring" if is_doc else "English comment"
        report.add(path, line, "english", what)
    if HAN.search(text):
        for offset, text_line in enumerate(text.splitlines()):
            # 一行里夹着汉字也要查：`# a copy of 兩` 这种行尾英文注释漏过一次。
            if english_run(text_line) >= MIN_ENGLISH_RUN:
                report.add(
                    path,
                    line + offset,
                    "english",
                    f"English line left over: {text_line.strip()[:30]}",
                )
    for sentence in sentences(text):
        count = han_count(sentence)
        if count > MAX_SENTENCE_HAN:
            report.add(path, line, "long-sentence", f"{count} Han characters: {sentence[:20]}...")
        if "猜" in sentence:
            report.add(path, line, "guess", sentence.strip()[:40])
    for match in JARGON_RE.finditer(text):
        report.add(path, line, "jargon", match.group(0))


def comment_blocks(source: str) -> list[tuple[int, str]]:
    """取出所有注释块（相邻的整行注释算一块），排除写给工具看的命令。"""
    lines = source.splitlines()
    blocks: list[tuple[int, str]] = []
    current: list[str] = []
    start = 0
    last = -2
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type != tokenize.COMMENT or TOOL_COMMAND.search(tok.string):
            continue
        row, col = tok.start
        text = tok.string.lstrip("#").strip()
        own_line = not lines[row - 1][:col].strip()
        if own_line and row == last + 1 and current:
            current.append(text)
        else:
            if current:
                blocks.append((start, "\n".join(current)))
            current, start = [text], row
        last = row if own_line else -2
    if current:
        blocks.append((start, "\n".join(current)))
    return blocks


def has_han_doc(node: ast.AST) -> bool:
    """这个节点的说明文字里有没有汉字。"""
    doc = ast.get_docstring(node)  # type: ignore[arg-type]
    return bool(doc and HAN.search(doc))


def check_header(report: Report, path: str, tree: ast.Module) -> None:
    """查文件头：要有、有汉字、第一句以「这个文件」开头、不超过 8 行。"""
    doc = ast.get_docstring(tree)
    if not doc or not HAN.search(doc):
        report.add(path, 1, "no-header", "no Chinese file header")
        return
    if not doc.lstrip().startswith("这个文件"):
        report.add(path, 1, "no-header", "first sentence does not start with 这个文件")
    if len(doc.splitlines()) > MAX_HEADER_LINES:
        report.add(path, 1, "too-long", f"header has {len(doc.splitlines())} lines")


def public_helper_nodes(tree: ast.Module) -> list[ast.AST]:
    """帮手文件里要求有说明的东西：顶层公开函数、公开类、公开类里的公开方法。"""
    found: list[ast.AST] = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue
        if node.name.startswith("_"):
            continue
        found.append(node)
        if isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(
                    sub, ast.FunctionDef | ast.AsyncFunctionDef
                ) and not sub.name.startswith("_"):
                    found.append(sub)
    return found


def comment_above(blocks: list[tuple[int, str]], node: ast.AST) -> str | None:
    """这个函数找紧贴在一个函数正上方的那块注释；没有就返回 None。

    函数带装饰器时，「正上方」指第一个装饰器的上一行。
    """
    lines = [d.lineno for d in getattr(node, "decorator_list", [])]
    top = min([*lines, node.lineno])  # type: ignore[attr-defined]
    for start, text in blocks:
        if start + text.count("\n") == top - 1:
            return text
    return None


def check_functions(
    report: Report,
    path: str,
    tree: ast.Module,
    blocks: list[tuple[int, str]],
    *,
    is_helper: bool,
) -> None:
    """查每个 test_ 函数的说明，帮手文件再查公开东西的说明。

    测试的说明一般是函数里第一行的说明文字。
    函数已经到 30 句上限时，说明文字会被算成第 31 句（ruff 的 PLR0915），
    这时改写成函数正上方的注释，这里也认。
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith(
            "test_"
        ):
            doc = ast.get_docstring(node) or comment_above(blocks, node)
            if not (doc and HAN.search(doc)):
                report.add(path, node.lineno, "no-test-doc", node.name)
            elif len(doc.splitlines()) > MAX_TEST_DOC_LINES:
                report.add(
                    path,
                    node.lineno,
                    "too-long",
                    f"{node.name} doc has {len(doc.splitlines())} lines",
                )
    if is_helper:
        for node in public_helper_nodes(tree):
            if not has_han_doc(node):
                report.add(path, node.lineno, "no-helper-doc", node.name)  # type: ignore[attr-defined]


def check_file(report: Report, file: Path) -> None:
    """检查一个 .py 文件。"""
    path = str(file)
    source = file.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        report.add(path, exc.lineno or 1, "no-header", f"cannot parse: {exc.msg}")
        return
    check_header(report, path, tree)
    blocks = comment_blocks(source)
    check_functions(report, path, tree, blocks, is_helper=not file.name.startswith("test_"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            doc = ast.get_docstring(node)
            if doc:
                first = node.body[0]
                check_text(report, path, getattr(first, "lineno", 1), doc, is_doc=True)
    for line, text in blocks:
        check_text(report, path, line, text, is_doc=False)


def check_paths(args: list[str]) -> tuple[Report, list[Path]]:
    """检查参数指到的所有 .py 文件，返回问题清单和被查的文件列表。"""
    report = Report()
    files = collect_paths(args)
    for file in files:
        if not file.is_file():
            report.add(str(file), 1, "no-header", "file not found")
            continue
        check_file(report, file)
    return report, files


def main(argv: list[str]) -> int:
    """跑检查，打印问题和汇总行。"""
    if not argv:
        print(__doc__)
        return 2
    report, files = check_paths(argv)
    for path, line, kind, message in sorted(report.items, key=lambda i: (i[0], i[1], i[2])):
        print(f"{path}:{line} {kind} {message}")
    counts = report.counts()
    parts = [f"{kind}={counts[kind]}" for kind in (*PROBLEM_KINDS, "guess")]
    print(f"summary: {len(files)} files; " + " ".join(parts))
    return 1 if any(counts[k] for k in PROBLEM_KINDS) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
