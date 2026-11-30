"""这个文件测锁起来的那一半只留总数，每一种能跑它的量分都要测到。

成绩文件只有条件行和结束行，文件名带 `hidden`，跑分记录加一行。中途出错只留错误的种类。
句子的编号、原话、模型的回复，都不许写进文件，也不许打印。
记账那种的标准答案里，至少 4 个字符的原话片段也一样。检查失败只报漏出几个。
不含字母或汉字的片段（如「2026」）不查，因为指纹、提交号可能碰巧含有。
考题集是复制来的练习那一半、别的考题集，或几句编的话。模型是替身，不读真的锁起来的考题集。
"""

from __future__ import annotations

import io
import json
import logging
import shutil
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

import pytest

import evals.ask_run as ask_run
import evals.cash_balances_run as cash_balances_run
import evals.cash_run as cash_run
import evals.edit_run as edit_run
import evals.name_run as name_run
import evals.name_table_run as name_table_run
import evals.run_file as run_file
import evals.spoken_run as spoken_run
import evals.stock_run as stock_run
from evals.exam_book import exam_ledger
from evals.name_set import NameSentence, load_name_set
from evals.run import Backend
from evals.spoken_set import load_spoken_set
from ledger_hand.flows import conversation
from ledger_hand.flows.progress import DEFAULT_TUNING
from ledger_hand.ports import ChatItem, ModelParameters, ToolCall, ToolReply, ToolResult, ToolSpec
from tests.fakes.scripted_model import ScriptedModel, scripted_record

SETS = Path(__file__).resolve().parents[2] / "evals" / "sets"
SPOKEN = SETS / "spoken"
MARK = "ZZ-REPLY-MARK"
SEVEN_KEYS = {"at", "commit", "set_file", "extraction_prompt", "prompt", "results", "totals"}


class _SameEveryTurn:
    """替身模型：先调用一次工具，工具结果回来后只说几个带记号的字。"""

    def __init__(self, call: ToolCall) -> None:
        self._call = call

    def chat_with_tools(
        self,
        items: Sequence[ChatItem],
        tools: Sequence[ToolSpec],
        *,
        parameters: ModelParameters | None = None,
    ) -> ToolReply:
        if items and isinstance(items[-1], ToolResult):
            return ToolReply(text=f"Here it is. {MARK}", calls=(), record=scripted_record())
        return ToolReply(text="", calls=(self._call,), record=scripted_record())


class _WordsOnly:
    """替身模型：每一轮都只用带记号的字回答。"""

    def chat_with_tools(
        self, items: object, tools: object, *, parameters: object = None
    ) -> ToolReply:
        return ToolReply(text=f"Noted. {MARK}", calls=(), record=scripted_record())


def _backend(model: object) -> Backend:
    return Backend(
        model=model,  # type: ignore[arg-type]
        name="stand-in",
        fingerprint="-",
        server_version="-",
        base_url="-",
        parameters={},
    )


@dataclass(frozen=True)
class _Place:
    """一个测试用的替身仓库、成绩文件夹和跑分记录的位置，都在 ``top`` 下面。

    ``made`` 列出测试自己写的替身考题集文件。漏出检查只跳过这些文件。
    """

    top: Path
    root: Path
    results: Path
    log: Path
    made: list[Path] = field(default_factory=list)

    @property
    def sets(self) -> Path:
        return self.root / "evals" / "sets"

    def written(self) -> list[Path]:
        return sorted(self.results.glob("*")) if self.results.exists() else []


def _place(tmp_path: Path) -> _Place:
    root = tmp_path / "repo"
    (root / "evals" / "sets").mkdir(parents=True)
    return _Place(tmp_path, root, root / "evals" / "tool_results", tmp_path / "hidden-runs.log")


def _point(module: ModuleType, place: _Place, monkeypatch: pytest.MonkeyPatch) -> None:
    """把量分程序的成绩文件夹、仓库顶层和跑分记录，都指到测试自己的文件夹里。"""
    monkeypatch.setattr(module, "REPO_ROOT", place.root)
    monkeypatch.setattr(module, "TOOL_RESULTS_DIR", place.results)
    monkeypatch.setattr(run_file, "REPO_ROOT", place.root)
    monkeypatch.setattr(run_file, "HIDDEN_LOG", place.log)


def _copy(
    place: _Place,
    practice: Path,
    name: str,
    *,
    half: str | None = "hidden",
    change: Callable[[dict], None] | None = None,
) -> Path:
    """把一份练习那一半复制成名为 ``name`` 的考题集，顶层的 ``half`` 改成 ``half``。

    ``half`` 给 None 就去掉这一项。
    """
    data = json.loads(practice.read_text(encoding="utf-8"))
    if half is None:
        data.pop("half", None)
    else:
        data["half"] = half
    if change is not None:
        change(data)
    path = place.sets / name
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    place.made.append(path)
    return path


# --- 三种说话的量分：记账、问账本、改买卖 ---------------------------------------------


def _ask_model() -> object:
    return _SameEveryTurn(ToolCall(name="get_positions", arguments={}))


def _edit_model() -> object:
    return _SameEveryTurn(ToolCall(name="propose_trade_delete", arguments={"asset": "SOL"}))


MEASURES: dict[str, tuple[ModuleType, str, Callable[[], object]]] = {
    "spoken": (spoken_run, "spoken-r70-practice.json", _WordsOnly),
    "ask": (ask_run, "spoken-asks-practice.json", _ask_model),
    "edit": (edit_run, "spoken-edits-practice.json", _edit_model),
}


def _measure(
    kind: str, set_file: Path, place: _Place, monkeypatch: pytest.MonkeyPatch
) -> tuple[int, str]:
    module, _, model = MEASURES[kind]
    _point(module, place, monkeypatch)
    backend = _backend(model())
    monkeypatch.setattr(module, "local_backend", lambda _name: backend)
    monkeypatch.setattr(module, "load_assistant_steps", lambda: 6)
    out = io.StringIO()
    status = module.main(["--set", str(set_file)], out=out)
    return status, out.getvalue()


def _entries(set_file: Path) -> list[dict]:
    data = json.loads(set_file.read_text(encoding="utf-8"))
    groups = data.get("groups")
    return [entry for group in groups for entry in group] if groups else data["sentences"]


def _pieces(kind: str, set_file: Path) -> set[str]:
    """锁起来那一半的句子里，哪些片段绝不能被写出或打印。"""
    pieces = {MARK}
    for entry in _entries(set_file):
        pieces |= {str(entry["id"]), str(entry["text"])}
    if kind == "spoken":
        for sentence in load_spoken_set(set_file).sentences:
            for trade in sentence.gold.trades:
                for cell in trade.cells.values():
                    pieces |= {piece for piece in cell.said if len(piece) >= 4}
    return {piece for piece in pieces if any(letter.isalpha() for letter in piece)}


def _leaks(
    pieces: Iterable[str], place: _Place, printed: str, capfd: pytest.CaptureFixture[str]
) -> int:
    """这个函数数有几个片段出现在打印的内容、日志里，或测试文件夹下的任何文件里。

    测试自己写的替身考题集文件（``_Place.made``）按路径跳过，别的文件都查。
    写在它们旁边、成绩文件夹旁边或别处的句子都算。
    打印的内容包括标准输出和标准错误，记下的日志也算（见 ``_heard``）。
    文件按 UTF-8 和 GBK 各读一遍，用哪种写的都能找到。它只返回个数，不说是哪几个。
    """
    captured = capfd.readouterr()
    texts = [printed, captured.out, captured.err, *_HEARD]
    made = {path.resolve() for path in place.made}
    for path in sorted(place.top.rglob("*")):
        if path.is_file() and path.resolve() not in made:
            data = path.read_bytes()
            texts += [data.decode("utf-8", errors="replace"), data.decode("gbk", errors="replace")]
    return sum(1 for piece in set(pieces) if any(piece in text for text in texts))


# 本文件的测试运行时记下的每一条日志，写成它的文字。
_HEARD: list[str] = []


class _Hearing(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        _HEARD.append(record.getMessage())
        if record.exc_info:
            _HEARD.append(logging.Formatter().formatException(record.exc_info))


@pytest.fixture(autouse=True)
def _heard() -> Iterator[None]:
    """测试运行时听取任何级别的每一条日志，供漏出检查用。"""
    _HEARD.clear()
    root = logging.getLogger()
    hearing, level = _Hearing(logging.DEBUG), root.level
    root.addHandler(hearing)
    root.setLevel(logging.DEBUG)
    yield
    root.removeHandler(hearing)
    root.setLevel(level)
    _HEARD.clear()


def test_the_leak_check_looks_beside_the_stand_in_sets_and_hears_what_is_logged(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    """先测漏出检查自己靠得住：没有任何东西时查出 0 个。

    替身考题集旁边多了一个用 GBK 写的文件，里面的记号查出 1 个。日志里记下的记号也查出 1 个。
    """
    place = _place(tmp_path)
    _copy(place, SPOKEN / "spoken-r70-practice.json", "fake-spoken-r70-hidden.json")
    assert _leaks({"ZZ-STRAY-MARK"}, place, "", capfd) == 0

    (place.sets / "stray.txt").write_text("ZZ-STRAY-MARK", encoding="gbk")
    beside = _leaks({"ZZ-STRAY-MARK"}, place, "", capfd)
    (place.sets / "stray.txt").unlink()
    logging.getLogger("zz").debug("ZZ-STRAY-MARK")
    logged = _leaks({"ZZ-STRAY-MARK"}, place, "", capfd)

    assert (beside, logged) == (1, 1)


def _lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _only_numbers(value: object) -> bool:
    if isinstance(value, dict):
        return all(_only_numbers(one) for one in value.values())
    return isinstance(value, bool | int | float) or (isinstance(value, str) and _numeral(value))


def _numeral(text: str) -> bool:
    return text.replace(".", "", 1).isdigit()


def _logged(place: _Place) -> list[dict]:
    if not place.log.exists():
        return []
    return [json.loads(line) for line in place.log.read_text(encoding="utf-8").splitlines()]


def _two_lines_and_one_log_line(place: _Place) -> tuple[Path, list[dict], dict]:
    (results,) = place.written()
    lines = _lines(results)
    (logged,) = _logged(place)
    assert [line["record"] for line in lines] == ["run", "end"]
    assert "hidden" in results.name
    assert set(logged) == SEVEN_KEYS
    assert logged["results"] == results.name
    return results, lines, logged


@pytest.mark.parametrize("kind", sorted(MEASURES))
def test_a_hidden_half_writes_two_lines_logs_one_and_leaks_nothing(
    kind: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """记账、问账本、改买卖三种量分各跑一份锁起来的那一半，返回 0。
    成绩文件只有条件行和结束行。跑分记录加一行、其中总数只有数字，没有句子片段漏出。
    练习那一半的结束行，键和锁起来那一半的一样。
    """
    place = _place(tmp_path)
    practice = SPOKEN / MEASURES[kind][1]
    set_file = _copy(place, practice, "fake-" + practice.name.replace("-practice", "-hidden"))

    status, printed = _measure(kind, set_file, place, monkeypatch)

    assert status == 0
    _, lines, logged = _two_lines_and_one_log_line(place)
    assert _only_numbers(logged["totals"])
    leaks = _leaks(_pieces(kind, set_file), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"
    # 练习那一半放在漏出检查之后再跑：它的文件里有每一句话。
    practice_status, practice_end = _measure_practice(kind, tmp_path, monkeypatch)
    assert practice_status == 0
    assert set(lines[1]) == set(practice_end)


def _measure_practice(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[int, dict]:
    """同一种量分在它自己的地方跑练习那一半，返回状态和成绩文件的结束行。"""
    place = _place(tmp_path / "practice")
    practice = SPOKEN / MEASURES[kind][1]
    set_file = _copy(place, practice, practice.name, half="practice")
    status, _ = _measure(kind, set_file, place, monkeypatch)
    (results,) = place.written()
    return status, _lines(results)[-1]


@pytest.mark.parametrize(("kind", "line"), [("ask", "Q1 to Q6"), ("edit", "E1 to E3")])
def test_a_hidden_half_naming_no_book_leaves_out_the_line_of_named_sentences(
    kind: str, line: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """考题集没写考试账本和哪一半，只靠文件名带 hidden 就被当作锁起来的那一半。

    问账本和改买卖各一份：结束行的通过线里，没有开头几句必须全对（Q1 到 Q6、E1 到 E3）那一条。
    """
    place = _place(tmp_path)
    practice = SPOKEN / MEASURES[kind][1]
    name = "fake-" + practice.name.replace("-practice", "-hidden")
    set_file = _copy(place, practice, name, half=None, change=lambda data: data.pop("book"))

    status, _ = _measure(kind, set_file, place, monkeypatch)

    assert status == 0
    _, lines, _ = _two_lines_and_one_log_line(place)
    assert not any(line in key for key in lines[1]["passes"])


def _raising_at_the_second(
    texts: Sequence[str], real: Callable[..., object]
) -> Callable[..., object]:
    """返回 ``real`` 的替身：交给它的第二句话时抛 ``RuntimeError``，错误信息就是那句话。"""
    seen: list[str] = []

    def said(state: object, words: str, **options: object) -> object:
        if words in texts and words not in seen:
            seen.append(words)
            if len(seen) == 2:
                raise RuntimeError(words)
        return real(state, words, **options)

    return said


@pytest.mark.parametrize("kind", sorted(MEASURES))
def test_a_hidden_half_that_fails_midway_keeps_the_errors_kind_alone(
    kind: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """锁起来的那一半跑到第二句抛 `RuntimeError`：三种量分各测一次，返回 3。

    只打印一行、只有错误的种类。结束行和跑分记录里也只记这个种类，没有句子漏出。
    """
    place = _place(tmp_path)
    practice = SPOKEN / MEASURES[kind][1]
    set_file = _copy(place, practice, "fake-" + practice.name.replace("-practice", "-hidden"))
    module = MEASURES[kind][0]
    texts = [str(entry["text"]) for entry in _entries(set_file)]
    monkeypatch.setattr(module, "say", _raising_at_the_second(texts, module.say))

    status, printed = _measure(kind, set_file, place, monkeypatch)

    assert status == 3
    assert printed.count("\n") == 1 and "RuntimeError" in printed
    _, lines, logged = _two_lines_and_one_log_line(place)
    assert lines[1] == {"record": "end", "stopped": "RuntimeError"}
    assert logged["totals"] == {"stopped": "RuntimeError"}
    leaks = _leaks(_pieces(kind, set_file), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


def test_a_hidden_ask_set_that_cannot_be_read_says_only_the_errors_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """锁起来的问账本考题集读不出来（标准答案里的工具不存在）：返回 2，只打印错误的种类。

    不写成绩文件，不加跑分记录，没有句子漏出。
    """
    place = _place(tmp_path)

    def broken(data: dict) -> None:
        data["groups"][0][0]["gold"][0]["tool"] = "zz_no_such_tool"

    set_file = _copy(
        place, SPOKEN / "spoken-asks-practice.json", "fake-asks-hidden.json", change=broken
    )

    status, printed = _measure("ask", set_file, place, monkeypatch)

    assert (status, printed) == (2, "cannot start: ValueError\n")
    assert place.written() == [] and not place.log.exists()
    leaks = _leaks(_pieces("ask", set_file), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


def test_a_hidden_half_whose_log_line_fails_keeps_its_two_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """往跑分记录加那一行时磁盘写不进去（`OSError`）：返回 3，最后一行打印说没有保留任何句子。

    成绩文件仍是条件行和结束行，结束行里没有出错记号，跑分记录文件没有生成。
    """
    place = _place(tmp_path)
    practice = SPOKEN / "spoken-r70-practice.json"
    set_file = _copy(place, practice, "fake-spoken-r70-hidden.json")

    def failing(*arguments: object, **options: object) -> None:
        raise OSError("the disk is full")

    status, printed = _measure_with(
        "spoken",
        set_file,
        place,
        monkeypatch,
        lambda: monkeypatch.setattr(run_file, "add_hidden_line", failing),
    )

    assert status == 3
    assert printed.splitlines()[-1].endswith("OSError; nothing of any sentence was kept")
    (results,) = place.written()
    lines = _lines(results)
    assert [line["record"] for line in lines] == ["run", "end"]
    assert "stopped" not in lines[1]
    assert not place.log.exists()


def _measure_with(
    kind: str,
    set_file: Path,
    place: _Place,
    monkeypatch: pytest.MonkeyPatch,
    then: Callable[[], None],
) -> tuple[int, str]:
    """同 ``_measure``，但在指向测试自己的文件夹之后，先执行 ``then`` 再多打一个补丁。"""
    module, _, model = MEASURES[kind]
    _point(module, place, monkeypatch)
    then()
    backend = _backend(model())
    monkeypatch.setattr(module, "local_backend", lambda _name: backend)
    monkeypatch.setattr(module, "load_assistant_steps", lambda: 6)
    out = io.StringIO()
    status = module.main(["--set", str(set_file)], out=out)
    return status, out.getvalue()


@pytest.mark.parametrize("name", ["fake-spoken-r70-hidden.json", "fake-spoken-r70-LOCKED.json"])
def test_a_set_whose_own_name_says_hidden_or_locked_is_locked_whatever_its_top_says(
    name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """文件名带 hidden 或 LOCKED 的考题集，哪怕顶层写的是练习那一半，也按锁起来的那一半跑。

    成绩文件两行、跑分记录一行，不打印每句的表，没有句子漏出。
    """
    place = _place(tmp_path)
    set_file = _copy(place, SPOKEN / "spoken-r70-practice.json", name, half="practice")

    status, printed = _measure("spoken", set_file, place, monkeypatch)

    assert status == 0
    _two_lines_and_one_log_line(place)
    assert "| Sentence |" not in printed
    leaks = _leaks(_pieces("spoken", set_file), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


@pytest.mark.parametrize(
    ("top", "expected"),
    [
        ({"half": "practice"}, False),
        ({}, False),
        ({"half": None}, False),
        ({"half": "hidden"}, True),
        ({"half": "hiden"}, True),
        ({"half": "HIDDEN"}, True),
        ({"half": "Practice"}, True),
        ({"half": ""}, True),
        ({"half": 1}, True),
        ({"half": ["practice"]}, True),
    ],
)
def test_a_half_at_the_top_other_than_practice_or_none_is_locked(
    top: dict, expected: object, tmp_path: Path
) -> None:
    """顶层的 `half` 只有写 `practice`、不写、写成空值，才不算锁起来。

    其余七种都算：`hidden`、拼错的 `hiden`、`HIDDEN`、`Practice`、空字符串、数字 1、列表。
    """
    set_file = tmp_path / "fake-set.json"
    set_file.write_text(json.dumps({"tier": "r70", **top}), encoding="utf-8")

    assert run_file.is_locked(set_file) is expected


def test_a_set_whose_half_is_misspelt_cannot_start_and_says_only_the_errors_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """顶层 `half` 拼错成 `hiden` 的考题集读不出来：返回 2，只打印错误的种类。

    不写成绩文件，不加跑分记录，没有句子漏出。
    """
    place = _place(tmp_path)
    set_file = _copy(place, SPOKEN / "spoken-r70-practice.json", "fake-r70.json", half="hiden")

    status, printed = _measure("spoken", set_file, place, monkeypatch)

    assert (status, printed) == (2, "cannot start: ValueError\n")
    assert place.written() == [] and not place.log.exists()
    # 这个考题集本身读不出来，所以片段取自它所复制的练习那一半。
    pieces = _pieces("spoken", SPOKEN / "spoken-r70-practice.json")
    leaks = _leaks(pieces, place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


def test_a_sentence_run_handed_no_results_file_asks_the_one_rule_of_what_is_locked(
    tmp_path: Path,
) -> None:
    """直接调用逐句跑的程序、只给它一个空的成绩文件，考题集的文件名带 hidden。

    它自己也认得这是锁起来的那一半，一个字也不往这个文件里写。
    """
    place = _place(tmp_path)
    set_file = _copy(
        place, SPOKEN / "spoken-r70-practice.json", "fake-spoken-r70-hidden.json", half="practice"
    )
    spoken = load_spoken_set(set_file)
    results = tmp_path / "out.jsonl"
    results.write_text("", encoding="utf-8")
    ports = spoken_run.Ports(
        model=_WordsOnly(),  # type: ignore[arg-type]
        ledger_of=exam_ledger,
        steps=6,
        tuning=DEFAULT_TUNING,
    )

    spoken_run.run(spoken, ports, results, wait=lambda: None)

    assert results.read_text(encoding="utf-8") == ""


# --- 两种名字量分 --------------------------------------------------------------------------


def _name(number: int, group: str, text: str, words: str, gold: str | None) -> dict:
    return {
        "id": f"ZZ-N-0{number}",
        "group": group,
        "kind": "plain",
        "half": "locked",
        "text": text,
        "words": words,
        "gold": gold,
    }


INVENTED = [
    _name(1, "on_list", "买了两股子丑公司", "子丑公司", "AAPL"),
    _name(2, "off_list", "卖了三股寅卯公司", "寅卯公司", None),
    _name(3, "on_list", "买了一股辰巳 Corp", "辰巳 Corp", "MSFT"),
]
NAMES: dict[str, ModuleType] = {"pick": name_run, "table": name_table_run}


def _names(
    kind: str, place: _Place, monkeypatch: pytest.MonkeyPatch, sentences: list[dict] = INVENTED
) -> tuple[int, str]:
    """直接对只含 ``sentences`` 的考题集，跑名字量分的锁起来那一半。"""
    module = NAMES[kind]
    real = load_name_set()
    names = place.sets / "fake-stock_names.json"
    whole = {"now": real.now.isoformat(), "zone": real.zone, "sentences": sentences}
    names.write_text(json.dumps(whole, ensure_ascii=False), encoding="utf-8")
    place.made.append(names)
    monkeypatch.setattr(module, "NAMES_SET", names)
    monkeypatch.setattr(module, "load_name_set", lambda path=None: load_name_set(names))
    _point(module, place, monkeypatch)
    monkeypatch.setattr(module, "local_backend", lambda _name: _backend(ScriptedModel([MARK] * 9)))
    monkeypatch.setattr(name_run.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(conversation, "ASSISTANT_PICK_PROMPT", conversation.ASSISTANT_PICK_PROMPT)
    monkeypatch.setattr(conversation, "ASSISTANT_PICKS_ASSETS", conversation.ASSISTANT_PICKS_ASSETS)
    out = io.StringIO()
    status = module.main(["--direct", "--half", "locked"], out=out)
    return status, out.getvalue()


def _name_pieces(sentences: list[dict] = INVENTED) -> set[str]:
    return {MARK} | {str(one[key]) for one in sentences for key in ("id", "text", "words")}


@pytest.mark.parametrize("kind", sorted(NAMES))
def test_a_names_locked_half_writes_two_lines_logs_one_and_leaks_nothing(
    kind: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """两种名字量分各跑编出来的三句，返回 0。成绩文件两行，名字以 `-hidden.jsonl` 结尾。

    跑分记录加一行、其中总数只有数字，没有句子片段漏出。
    """
    place = _place(tmp_path)

    status, printed = _names(kind, place, monkeypatch)

    assert status == 0
    results, _, logged = _two_lines_and_one_log_line(place)
    assert results.name.endswith("-hidden.jsonl")
    assert _only_numbers(logged["totals"])
    leaks = _leaks(_name_pieces(), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


@pytest.mark.parametrize("kind", sorted(NAMES))
def test_a_names_locked_half_that_fails_midway_keeps_the_errors_kind_alone(
    kind: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """名字量分跑到第二句抛 `RuntimeError`：两种各测一次，返回 3。

    只打印一行、只有错误的种类，结束行和跑分记录里也只记这个种类，没有句子漏出。
    """
    place = _place(tmp_path)
    module = NAMES[kind]
    real = module.direct_assets
    seen: list[str] = []

    def failing(sentence: NameSentence, *rest: object) -> object:
        seen.append(sentence.id)
        if len(seen) == 2:
            raise RuntimeError(sentence.text)
        return real(sentence, *rest)

    monkeypatch.setattr(module, "direct_assets", failing)

    status, printed = _names(kind, place, monkeypatch)

    assert status == 3
    assert printed.count("\n") == 1 and "RuntimeError" in printed
    _, lines, logged = _two_lines_and_one_log_line(place)
    assert lines[1] == {"record": "end", "stopped": "RuntimeError"}
    assert logged["totals"] == {"stopped": "RuntimeError"}
    leaks = _leaks(_name_pieces(), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


def test_a_names_set_that_cannot_be_read_says_only_the_errors_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """名字考题集读不出来（一句「不在清单上」的话却写了标准答案）：返回 2，只打印错误的种类。

    不写成绩文件，不加跑分记录，没有句子漏出。
    """
    place = _place(tmp_path)
    broken = [_name(9, "off_list", "卖了一股午未公司", "午未公司", "AAPL")]

    status, printed = _names("pick", place, monkeypatch, broken)

    assert (status, printed) == (2, "cannot start: ValueError\n")
    assert place.written() == [] and not place.log.exists()
    leaks = _leaks(_name_pieces(broken), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


# --- 从不跑锁起来那一半的量分 --------------------------------------------------------------

REFUSING: dict[str, tuple[ModuleType, Path]] = {
    "stock": (stock_run, SETS / "stocks.json"),
    "cash": (cash_run, SETS / "cash.json"),
    "cash_balances": (cash_balances_run, SETS / "cash" / "cash-balances.json"),
}


@pytest.mark.parametrize("kind", sorted(REFUSING))
def test_a_measure_that_never_runs_a_hidden_half_refuses_one_unread(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """股票、现金、现金余额三种量分从不跑锁起来的那一半。给它们一个名字带 hidden 的考题集：

    返回 2，打印说这种量分不跑锁起来的那一半，没有去要模型，也没写成绩文件。
    """
    place = _place(tmp_path)
    module, own = REFUSING[kind]
    set_file = place.sets / f"fake-{own.stem}-hidden.json"
    shutil.copyfile(own, set_file)
    monkeypatch.setattr(module, "TOOL_RESULTS_DIR", place.results)

    def unreached(_name: object) -> None:
        raise AssertionError("the model was asked for")

    monkeypatch.setattr(module, "local_backend", unreached)
    out = io.StringIO()

    status = module.main(["--set", str(set_file)], out=out)

    assert status == 2
    assert out.getvalue() == "cannot start: this measure does not run a hidden half\n"
    assert place.written() == []


@pytest.mark.parametrize("kind", sorted(REFUSING))
@pytest.mark.parametrize(
    ("text", "said"),
    [
        (None, "the set file cannot be read: FileNotFoundError"),
        ("ZZ-NOT-JSON {", "the set file is not JSON: JSONDecodeError"),
        ('["ZZ-NOT-A-SET"]', "the set file's top is not a set"),
    ],
)
def test_a_set_file_that_cannot_be_read_is_refused_saying_so_and_nothing_of_it(
    kind: str, text: str | None, said: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """考题集文件读不出来时，三种量分都返回 2，只说是哪种毛病，不写成绩文件。

    三种毛病：文件不存在、内容不是 JSON、顶层不是一个考题集。
    """
    place = _place(tmp_path)
    module, _ = REFUSING[kind]
    set_file = place.sets / "plain-set.json"
    if text is not None:
        set_file.write_text(text, encoding="utf-8")
    monkeypatch.setattr(module, "TOOL_RESULTS_DIR", place.results)
    out = io.StringIO()

    status = module.main(["--set", str(set_file)], out=out)

    assert (status, out.getvalue()) == (2, f"cannot start: {said}\n")
    assert place.written() == []


# --- 练习那一半照旧怎么跑 ----------------------------------------------------------------


def test_a_practice_set_in_a_folder_named_hidden_is_a_practice_half(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """练习那一半放在名字带 hidden 的文件夹里，仍是练习那一半：每句各写一行。

    成绩文件共句数加 2 行（含条件行和结束行），打印的表里有第一句的编号，不加跑分记录。
    """
    place = _place(tmp_path / "a-hidden-folder")
    set_file = _copy(
        place, SPOKEN / "spoken-r70-practice.json", "spoken-r70-practice.json", half="practice"
    )

    status, printed = _measure("spoken", set_file, place, monkeypatch)

    assert status == 0
    (results,) = place.written()
    sentences = load_spoken_set(set_file).sentences
    assert len(_lines(results)) == len(sentences) + 2
    assert f"| {sentences[0].id} |" in printed
    assert not place.log.exists()


def test_a_practice_half_that_fails_midway_raises_and_keeps_what_it_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """练习那一半跑到第二句出错时，错误照常抛出来，已经写下的第一句成绩留在文件里。"""
    place = _place(tmp_path)
    set_file = _copy(
        place, SPOKEN / "spoken-r70-practice.json", "spoken-r70-practice.json", half="practice"
    )
    texts = [str(entry["text"]) for entry in _entries(set_file)]
    monkeypatch.setattr(spoken_run, "say", _raising_at_the_second(texts, spoken_run.say))

    with pytest.raises(RuntimeError):
        _measure("spoken", set_file, place, monkeypatch)

    (results,) = place.written()
    assert [line["record"] for line in _lines(results)] == ["run", "sentence"]


def test_a_practice_set_that_cannot_be_read_is_answered_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """练习那一半读不出来时，照旧的方式回答。记账考题集的标准答案不认识：返回 2，说这个答案不认识。

    问账本考题集里的工具不存在：照常抛 `ValueError`。
    """
    place = _place(tmp_path)

    def unknown(data: dict) -> None:
        data["sentences"][0]["gold"]["expect"] = "zz"

    spoken = _copy(
        place,
        SPOKEN / "spoken-r70-practice.json",
        "spoken-r70-practice.json",
        half="practice",
        change=unknown,
    )

    def no_tool(data: dict) -> None:
        data["groups"][0][0]["gold"][0]["tool"] = "zz_no_such_tool"

    asks = _copy(
        place,
        SPOKEN / "spoken-asks-practice.json",
        "spoken-asks-practice.json",
        half="practice",
        change=no_tool,
    )

    assert _measure("spoken", spoken, place, monkeypatch) == (
        2,
        "cannot start: unknown gold answer: 'zz'\n",
    )
    with pytest.raises(ValueError, match="is not a read tool"):
        _measure("ask", asks, place, monkeypatch)
