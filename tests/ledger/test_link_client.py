"""这个文件测「连接客户端」`LedgerLink`：它在手这边启动并管着账本的助手连接。
测试用假连接（`fake_link.py`）代替真的，所以不用账本，各种失败都碰得到。
例如 Node.js 没装或太旧，账本文件夹不对，账本要的包没装全，端口被占。
还有握手被拒，等不到答复，连接中途没了，答复不是 JSON。
有几条用一个固定的编造令牌走遍各种失败，到不该出现的地方找它。
还有一条让多个线程同时调用，看各自拿到自己的答复。
它存在是为了防启动失败时说不清原因，或令牌漏出去。
"""

from __future__ import annotations

import io
import logging
import stat
import subprocess
import sys
import time
import zipfile
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ledger_hand.ledger.link_client import (
    CLIENT_NAME,
    AnswerKind,
    LedgerLink,
    LinkSetup,
    PageState,
)
from ledger_hand.ledger.link_failures import LedgerLinkError, LinkFailure, LinkToken

FAKE_LINK = Path(__file__).resolve().parent / "fake_link.py"
# 编的令牌，每条测试都用同一个，这样才能去找它。
TOKEN = "InventedTokenForTheLinkTests_0123456789"
PORT = 47999


@pytest.fixture
def ledger_folder(tmp_path: Path) -> Path:
    """这个夹具造一个像样的账本文件夹：有 `assistant-link/main.ts`，有 `node_modules/tsx`。"""
    folder = tmp_path / "ledger"
    (folder / "assistant-link").mkdir(parents=True)
    (folder / "assistant-link" / "main.ts").write_text("// stand-in\n", encoding="utf-8")
    (folder / "node_modules" / "tsx").mkdir(parents=True)
    return folder


@pytest.fixture
def node(tmp_path: Path) -> str:
    """这个夹具造一个假的 Node.js，让客户端把它当 `node` 来启动。
    在 macOS 和 Linux 上是个 shell 脚本，用当前的 Python 跑假连接；Windows 上见 `windows_node`。
    """
    if sys.platform == "win32":
        return windows_node(tmp_path)
    path = tmp_path / "node"
    path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_LINK}" "$@"\n', encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def windows_node(tmp_path: Path) -> str:
    """这个函数造 Windows 上的假 Node.js，因为 Windows 不能直接跑 shell 脚本。
    它是 pip 自带的 Windows 启动器，后面接一个小 zip，zip 里的程序去跑假连接。
    启动器把 Python 放进一个 Windows「作业」里跑，杀掉启动器时假连接一起死。
    这和 macOS、Linux 上 shell 脚本用 `exec` 的效果一样。
    Python 用基础的那个，不用虚拟环境的。旧注释说虚拟环境的也是启动器，
    它再开的子进程会逃出那个作业。（这半句是猜的，要核。）
    """
    from pip._vendor import distlib  # noqa: PLC0415 - Windows only

    launcher = (Path(distlib.__file__).parent / "t64.exe").read_bytes()
    program = io.BytesIO()
    with zipfile.ZipFile(program, "w") as archive:
        archive.writestr(
            "__main__.py",
            f"import runpy, sys\nsys.argv[0] = {str(FAKE_LINK)!r}\n"
            f"runpy.run_path({str(FAKE_LINK)!r}, run_name='__main__')\n",
        )
    interpreter = getattr(sys, "_base_executable", sys.executable)
    path = tmp_path / "node.exe"
    path.write_bytes(launcher + f'#!"{interpreter}"\n'.encode() + program.getvalue())
    return str(path)


def setup(folder: Path, node: str, scenario: str = "normal", **extra: str) -> LinkSetup:
    """这个函数造启动连接的条件：令牌是编的 `TOKEN`，端口 47999，页面端口 3068。
    `scenario` 选假连接的剧本，`extra` 是多传的环境变量；等启动 5 秒，等答复 1 秒。
    """
    return LinkSetup(
        ledger_directory=folder,
        token=LinkToken(TOKEN),
        hand_version="0.1.0",
        port=PORT,
        page_port=3068,
        environment={"FAKE_LINK_SCENARIO": scenario, **extra},
        node=node,
        start_seconds=5.0,
        answer_seconds=1.0,
    )


@pytest.fixture
def started(ledger_folder: Path, node: str) -> Iterator[LedgerLink]:
    """这个夹具启动一条连到假连接（`normal` 剧本）的连接，测试完把它关掉。"""
    link = LedgerLink(setup(ledger_folder, node))
    link.start()
    yield link
    link.close()


def failure_of(link: LedgerLink, act: str = "start") -> LedgerLinkError:
    """这个函数让 `link` 失败，返回那个错误，最后关掉连接。
    `act` 是 `start` 就只启动；否则启动后再调一次 `list_assets`。
    """
    with pytest.raises(LedgerLinkError) as raised:
        if act == "start":
            link.start()
        else:
            link.start()
            link.call("list_assets", {})
    link.close()
    return raised.value


# --- 一切顺利时 ---


def test_it_lists_the_tools_the_link_lists(started: LedgerLink) -> None:
    """列工具：假连接列出 8 个，第一个是 `list_assets`。"""
    names = [tool["name"] for tool in started.tools()]

    assert names[0] == "list_assets"
    assert len(names) == 8


def test_a_result_comes_back_as_the_ledger_gave_it(started: LedgerLink) -> None:
    """调 `list_assets`：答复种类是结果，内容原样是 `{"kind": "asset-list", "assets": []}`。"""
    answer = started.call("list_assets", {})

    assert answer.kind is AnswerKind.RESULT
    assert answer.content == {"kind": "asset-list", "assets": []}


def test_the_ledgers_error_comes_back_as_it_came(started: LedgerLink) -> None:
    """调 `get_positions`：答复种类是账本的错，错误码是 `LEDGER_PAGE_NOT_CONNECTED`。
    内容有且只有 code、category、message 三项。
    """
    answer = started.call("get_positions", {})

    assert answer.kind is AnswerKind.ERROR
    assert answer.content["code"] == "LEDGER_PAGE_NOT_CONNECTED"
    assert set(answer.content) == {"code", "category", "message"}


def soon(link: LedgerLink, state: PageState) -> bool:
    """这个函数在 2 秒内看 `link` 的页面状态是不是 `state`，是就返回真。
    连接的输出在另一个线程里读，所以要等。
    """
    for _ in range(40):
        if link.page_state() is state:
            return True
        time.sleep(0.05)
    return False


def test_it_knows_when_the_page_connects_and_leaves(started: LedgerLink) -> None:
    """启动后 2 秒内，页面状态变成已连上。
    调 `drop_page` 之后 2 秒内，页面状态变成已断开。
    """
    assert soon(started, PageState.CONNECTED)

    started.call("drop_page", {})

    assert soon(started, PageState.DISCONNECTED)


def test_closing_twice_is_harmless_and_a_closed_link_says_so(started: LedgerLink) -> None:
    """关两次没有害处；关了以后再调用，报 `NOT_STARTED`。"""
    started.close()
    started.close()

    with pytest.raises(LedgerLinkError) as raised:
        started.call("list_assets", {})

    assert raised.value.failure is LinkFailure.NOT_STARTED


def test_the_token_is_there_to_show_and_nowhere_in_the_repr(started: LedgerLink) -> None:
    """`token_to_show()` 给出令牌，但令牌不在连接的 `repr` 里；`CLIENT_NAME` 是 "Ledger Hand"。"""
    assert started.token_to_show() == TOKEN
    assert TOKEN not in repr(started)
    assert CLIENT_NAME == "Ledger Hand"


# --- 各种失败 ---


def test_no_node(ledger_folder: Path, tmp_path: Path) -> None:
    """Node.js 的路径指向一个不存在的文件：启动报 `NODE_MISSING`。"""
    error = failure_of(LedgerLink(setup(ledger_folder, str(tmp_path / "missing-node"))))

    assert error.failure is LinkFailure.NODE_MISSING


def test_node_too_old(ledger_folder: Path, node: str) -> None:
    """假 Node.js 说自己是 v18.19.0：启动报 `NODE_TOO_OLD`，详情里带 v18.19.0。"""
    link = LedgerLink(setup(ledger_folder, node, FAKE_NODE_VERSION="v18.19.0"))

    error = failure_of(link)

    assert error.failure is LinkFailure.NODE_TOO_OLD
    assert "v18.19.0" in error.detail


def test_node_that_says_no_version(ledger_folder: Path, node: str) -> None:
    """假 Node.js 对 `--version` 答 "hello"，不是版本号：启动报 `NODE_MISSING`。"""
    error = failure_of(LedgerLink(setup(ledger_folder, node, FAKE_NODE_VERSION="hello")))

    assert error.failure is LinkFailure.NODE_MISSING


@pytest.mark.parametrize("missing", ["assistant-link/main.ts", "node_modules/tsx"])
def test_a_folder_that_is_not_the_ledger(ledger_folder: Path, node: str, missing: str) -> None:
    """账本文件夹里缺 `assistant-link/main.ts`，或缺 `node_modules/tsx`：
    两种都是启动报 `LEDGER_FOLDER_WRONG`。
    """
    target = ledger_folder / missing
    if target.is_dir():
        target.rmdir()
    else:
        target.unlink()

    error = failure_of(LedgerLink(setup(ledger_folder, node)))

    assert error.failure is LinkFailure.LEDGER_FOLDER_WRONG


def test_port_in_use(ledger_folder: Path, node: str) -> None:
    """`port_in_use` 剧本：启动报 `PORT_IN_USE`，详情里带 `127.0.0.1:47999`。"""
    error = failure_of(LedgerLink(setup(ledger_folder, node, "port_in_use")))

    assert error.failure is LinkFailure.PORT_IN_USE
    assert f"127.0.0.1:{PORT}" in error.detail


def test_any_other_refusal_to_start(ledger_folder: Path, node: str) -> None:
    """`bad_option` 剧本（连接说别的参数不对）：启动报 `CANNOT_START`，详情里带 `--page-port`。"""
    error = failure_of(LedgerLink(setup(ledger_folder, node, "bad_option")))

    assert error.failure is LinkFailure.CANNOT_START
    assert "--page-port" in error.detail


def test_a_link_that_listens_on_another_port(ledger_folder: Path, node: str) -> None:
    """`wrong_port` 剧本（连接说在听的是别的端口）：启动报 `CANNOT_START`。"""
    error = failure_of(LedgerLink(setup(ledger_folder, node, "wrong_port")))

    assert error.failure is LinkFailure.CANNOT_START


def test_handshake_refused(ledger_folder: Path, node: str) -> None:
    """`refuse_handshake` 剧本：启动报 `HANDSHAKE_REFUSED`。"""
    error = failure_of(LedgerLink(setup(ledger_folder, node, "refuse_handshake")))

    assert error.failure is LinkFailure.HANDSHAKE_REFUSED


def test_a_link_that_never_listens_times_out(ledger_folder: Path, node: str) -> None:
    """`never_listens` 剧本，启动只肯等 1 秒：启动报 `TIMED_OUT`。"""
    link = LedgerLink(replace(setup(ledger_folder, node, "never_listens"), start_seconds=1.0))

    error = failure_of(link)

    assert error.failure is LinkFailure.TIMED_OUT


def test_no_answer_in_time(ledger_folder: Path, node: str) -> None:
    """`silent` 剧本：启动成功，调用时 1 秒内没有答复，报 `TIMED_OUT`。"""
    error = failure_of(LedgerLink(setup(ledger_folder, node, "silent")), act="call")

    assert error.failure is LinkFailure.TIMED_OUT


def test_the_link_gone_in_the_middle(ledger_folder: Path, node: str) -> None:
    """`die` 剧本：调用到一半连接退出了，报 `LINK_GONE`。"""
    error = failure_of(LedgerLink(setup(ledger_folder, node, "die")), act="call")

    assert error.failure is LinkFailure.LINK_GONE


def test_an_answer_that_is_not_json(ledger_folder: Path, node: str) -> None:
    """`garbage` 剧本：调用得到的答复不是 JSON，报 `REPLY_NOT_JSON`。"""
    error = failure_of(LedgerLink(setup(ledger_folder, node, "garbage")), act="call")

    assert error.failure is LinkFailure.REPLY_NOT_JSON


def test_an_answer_without_the_ledgers_content(ledger_folder: Path, node: str) -> None:
    """`no_structured` 剧本：答复里没有账本的内容（`structuredContent`），报 `REPLY_UNEXPECTED`。"""
    error = failure_of(LedgerLink(setup(ledger_folder, node, "no_structured")), act="call")

    assert error.failure is LinkFailure.REPLY_UNEXPECTED


def spawned(monkeypatch: pytest.MonkeyPatch) -> list[subprocess.Popen[str]]:
    """这个函数把客户端启动的每个子进程都记下来。
    返回那个清单，让测试看它们走了没有。
    """
    made: list[subprocess.Popen[str]] = []
    real = subprocess.Popen

    def keeping(*args: Any, **kwargs: Any) -> subprocess.Popen[str]:
        process = real(*args, **kwargs)
        made.append(process)
        return process

    monkeypatch.setattr(subprocess, "Popen", keeping)
    return made


def test_a_handshake_never_answered_times_out_and_the_link_is_closed(
    ledger_folder: Path, node: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`silent_hello` 剧本：握手没人答，启动报 `TIMED_OUT`。
    连接随即被关掉：子进程已退出，`repr` 里是 `running=False`。
    """
    made = spawned(monkeypatch)
    link = LedgerLink(setup(ledger_folder, node, "silent_hello"))

    error = failure_of(link)

    assert error.failure is LinkFailure.TIMED_OUT
    *_, process = made  # 先跑了一次查版本，所以取最后一个
    # 关掉了，下一次试才不会发现端口被占（68D 发现 1）。
    assert process.poll() is not None
    assert "running=False" in repr(link)


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="on Windows the stand-in node is a launcher that keeps its own copy of the "
    "link's output open, so the link closing its output is not seen until it is killed",
)
def test_a_link_slow_to_leave_after_it_refused_is_stopped_and_said_in_words(
    ledger_folder: Path, node: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`linger` 剧本：连接说端口被占后，迟迟不退（要等 30 秒），客户端最多等 0.5 秒。
    报 `TIMED_OUT`，信息说在等连接离开，不到 10 秒就返回，那个子进程被强行停掉。
    """
    made = spawned(monkeypatch)
    the_setup = replace(
        setup(ledger_folder, node, "linger", FAKE_LINK_LINGER="30"), close_seconds=0.5
    )
    started_at = time.monotonic()

    error = failure_of(LedgerLink(the_setup))

    assert error.failure is LinkFailure.TIMED_OUT
    assert str(error) == f"{LinkFailure.TIMED_OUT.value} waiting for the link to leave"
    assert time.monotonic() - started_at < 10
    *_, process = made  # 先跑了一次查版本，所以取最后一个
    assert process.poll() is not None


def test_a_call_the_link_refuses(started: LedgerLink) -> None:
    """调一个连接没有的工具 `no_such_tool`：报 `CALL_REFUSED`，详情里带这个名字。"""
    with pytest.raises(LedgerLinkError) as raised:
        started.call("no_such_tool", {})

    assert raised.value.failure is LinkFailure.CALL_REFUSED
    assert "no_such_tool" in raised.value.detail


def test_every_failure_has_a_sentence() -> None:
    """`LinkFailure` 的每一个值，都是句号结尾、至少五个词的一句话。"""
    for failure in LinkFailure:
        assert failure.value.endswith(".")
        assert len(failure.value.split()) >= 5


# --- 令牌只留在内存里 ---

FAILING = [
    ("port_in_use", "start"),
    ("bad_option", "start"),
    ("refuse_handshake", "start"),
    ("wrong_port", "start"),
    ("silent", "call"),
    ("die", "call"),
    ("garbage", "call"),
    ("no_structured", "call"),
]


@pytest.mark.parametrize(("scenario", "act"), FAILING)
def test_the_token_is_in_no_error_repr_log_output_or_file(
    ledger_folder: Path,
    node: str,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
    scenario: str,
    act: str,
) -> None:
    """对八种失败各走一遍：启动时失败的四种，和调用时失败的四种。
    令牌不在错误的文字、`repr` 和详情里，不在连接和启动条件的文字里。
    也不在日志、标准输出、标准错误里，不在临时文件夹下的任何文件里。
    """
    caplog.set_level(logging.DEBUG)
    the_setup = setup(ledger_folder, node, scenario)
    link = LedgerLink(the_setup)

    error = failure_of(link, act)
    logging.getLogger("test").error("link failed: %s %r", error, error)
    captured = capsys.readouterr()

    seen = [str(error), repr(error), error.detail, repr(link), repr(the_setup), str(the_setup)]
    seen += [caplog.text, captured.out, captured.err]
    assert all(TOKEN not in text for text in seen)
    files = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert all(TOKEN.encode() not in path.read_bytes() for path in files)


def test_the_token_in_the_links_own_line_is_hidden(ledger_folder: Path, node: str) -> None:
    """`port_in_use` 剧本里，连接自己说的那一行带着令牌：错误详情里它被换成了 `<token>`。"""
    error = failure_of(LedgerLink(setup(ledger_folder, node, "port_in_use")))

    assert "<token>" in error.detail


def test_a_token_too_short_or_with_other_characters_is_refused() -> None:
    """令牌太短（"short" 和 31 个 x），或含不许的字符（结尾的 `!` 和空格）：
    造令牌报 `ValueError`，错误信息里不带这个坏令牌。
    """
    for bad in ["short", "x" * 31, "a" * 31 + "!", "a" * 40 + " "]:
        with pytest.raises(ValueError) as raised:
            LinkToken(bad)
        assert bad not in str(raised.value)


# --- 同一时间只有一个调用在路上（68B3 第二部分第 7 条）---


def test_calls_from_many_threads_at_once_each_get_their_own_answer(
    ledger_folder: Path, node: str
) -> None:
    """8 个线程各调 5 次 `echo`，每次带上自己的编号和轮次。
    每次拿到的都是自己那次的答复，没有串，也没有一个失败。
    """
    import threading

    link = LedgerLink(replace(setup(ledger_folder, node), answer_seconds=5.0))
    link.start()
    got: dict[int, object] = {}
    failed: list[BaseException] = []

    def ask(number: int) -> None:
        try:
            for round_ in range(5):
                answer = link.call("echo", {"caller": number, "round": round_})
                got[number * 10 + round_] = answer.content["echoed"]
        except BaseException as error:  # noqa: BLE001 - every failure is reported below
            failed.append(error)

    threads = [threading.Thread(target=ask, args=(n,)) for n in range(8)]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
    finally:
        link.close()

    assert failed == []
    assert got == {n * 10 + r: {"caller": n, "round": r} for n in range(8) for r in range(5)}


def test_a_ledger_whose_packages_were_not_all_installed_is_said_so(
    ledger_folder: Path, node: str
) -> None:
    """账本的 `package.json` 要 tsx 和 `@modelcontextprotocol/server`，文件夹里只装了 tsx：
    启动报 `PACKAGES_MISSING`，详情是 `@modelcontextprotocol/server`。
    """
    (ledger_folder / "package.json").write_text(
        '{"dependencies": {"tsx": "4", "@modelcontextprotocol/server": "1"}}', encoding="utf-8"
    )

    error = failure_of(LedgerLink(setup(ledger_folder, node)))

    assert error.failure is LinkFailure.PACKAGES_MISSING
    assert error.detail == "@modelcontextprotocol/server"


def test_a_ledger_with_every_package_installed_starts(ledger_folder: Path, node: str) -> None:
    """账本的 `package.json` 只要 tsx，而且装了：能启动，`running()` 是真，离开后是假。"""
    (ledger_folder / "package.json").write_text('{"dependencies": {"tsx": "4"}}', encoding="utf-8")

    with LedgerLink(setup(ledger_folder, node)) as link:
        assert link.running()
    assert not link.running()


def test_a_package_node_cannot_find_is_said_as_packages_missing(
    ledger_folder: Path, node: str
) -> None:
    """`missing_module` 剧本：连接说找不到 `@modelcontextprotocol/server/stdio`。
    启动报 `PACKAGES_MISSING`，详情就是这个包名。
    """
    error = failure_of(LedgerLink(setup(ledger_folder, node, "missing_module")))

    assert error.failure is LinkFailure.PACKAGES_MISSING
    assert error.detail == "@modelcontextprotocol/server/stdio"
