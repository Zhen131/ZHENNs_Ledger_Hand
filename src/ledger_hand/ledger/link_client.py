"""这个文件管启动账本的助手连接，并和它说话，别的都不做。

助手连接是账本文件夹里 assistant-link/main.ts 这个 Node.js 小程序。
本程序把它当子进程启动，通过它的标准输入输出说 JSON-RPC 2.0，一行一个 JSON。
这是 MCP 协议的做法，用标准库手写，没加新的包。
连接把每个工具调用转给账本页面，再把页面的答复带回来。

LedgerLink 的方法：start 启动并握手，tools 列工具，call 和 call_within 调工具。
page_state 说页面连上没有，running 说连接活着没有，close 关掉它。
它不把答复翻成账本接口的形状，那是建在它上面的插头的事。
所有失败都是带 LinkFailure 的 LedgerLinkError，没有一个会卡住，每次等待都有时限。
同一时间只有一个调用在路上，别的调用方要等它拿到答复。
比如另一个浏览器标签页。这是因为编号对不上的答复会被跳过（68B 第二部分第 7 条）。
令牌只放在内存里，不进任何错误、repr 和文件。
需要的一切都从 LinkSetup 传进来，它不读环境变量和时钟。
"""

from __future__ import annotations

import enum
import json
import queue
import re
import subprocess
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import IO, Any

from ledger_hand.ledger.link_failures import LedgerLinkError, LinkFailure, LinkToken

# 账本显示、并写进修改历史的名字，样子是「Assistant, self-reported: ……」。
CLIENT_NAME = "Ledger Hand"
# 2026-11-25 试过的协议版本（68B 第二部分第 2 条）。
PROTOCOL_VERSION = "2025-06-18"
# 账本的 package.json 要求 Node.js 24 或更新（engines）。
MINIMUM_NODE_MAJOR = 24
TOKEN_VARIABLE = "LEDGER_LINK_TOKEN"
# 连接遇到坏选项、坏令牌、打不开接口时的退出码。
_EXIT_CANNOT_START = 2
_TOKEN_LINE = re.compile(r"ledger-link token=\S+ port=(\d+)")
_NODE_VERSION = re.compile(r"v(\d+)\.\d+\.\d+")
_LINE_PREFIX = "assistant-link: "
_ERROR_PREFIX = _LINE_PREFIX + "ERROR: "
_PORT_TAKEN = "already in use"
# 连接引用的包没装时，Node.js 自己说的那一句。
_NOT_INSTALLED = re.compile(r"Cannot find (?:module|package) '([^']+)'")
# JSON-RPC 里「参数无效」的码；名字被拒时连接答这个。
_INVALID_PARAMS = -32602
_END = object()


class AnswerKind(enum.Enum):
    """这个枚举说一次工具调用回来的是结果，还是账本的错。"""

    RESULT = "result"
    ERROR = "error"


@dataclass(frozen=True)
class ToolAnswer:
    """这个类是一个工具的答复：账本的 structuredContent 原样，加它是哪一种。"""

    kind: AnswerKind
    content: Mapping[str, Any]


class PageState(enum.Enum):
    """这个枚举说有没有账本页面连在连接上，依据是连接写在标准错误里的行。"""

    NOT_CONNECTED = "no ledger page has connected yet"
    CONNECTED = "a ledger page is connected"
    DISCONNECTED = "the ledger page disconnected"


@dataclass(frozen=True)
class LinkSetup:
    """这个类是启动连接用的全部条件；environment 会复制给连接用，再加上令牌。"""

    ledger_directory: Path
    token: LinkToken
    hand_version: str
    port: int = 47651
    page_port: int = 3000
    environment: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    node: str = "node"
    start_seconds: float = 30.0
    # 比连接等页面的 45 秒长，让连接自己的 LEDGER_PAGE_TIMEOUT 先回来。
    answer_seconds: float = 60.0
    # 连接要离开时，最多等多久才强行停掉。
    close_seconds: float = 5.0


class LedgerLink:
    """这个类是账本的助手连接，作为本程序的子进程运行。"""

    def __init__(self, setup: LinkSetup) -> None:
        self._setup = setup
        self._process: subprocess.Popen[str] | None = None
        self._replies: queue.Queue[object] = queue.Queue()
        self._starting: queue.Queue[object] = queue.Queue()
        self._lock = threading.Lock()
        # 从写出请求一直占到拿到答复：同一时间只有一个调用在路上。
        self._talking = threading.Lock()
        self._page = PageState.NOT_CONNECTED
        self._last_error = ""
        self._not_installed = ""
        self._next_id = 0

    def __repr__(self) -> str:
        running = self._process is not None and self._process.poll() is None
        return f"LedgerLink(port={self._setup.port}, running={running})"

    def __enter__(self) -> LedgerLink:
        self.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @property
    def port(self) -> int:
        """这个属性是连接在 127.0.0.1 上监听的接口，用户要把它填在账本页面上。"""
        return self._setup.port

    @property
    def page_port(self) -> int:
        """这个属性是账本页面打开的接口，连接只收从那里来的页面。"""
        return self._setup.page_port

    def token_to_show(self) -> str:
        """这个方法返回令牌，只供界面摆在接口旁边给用户看，别处不用。"""
        return self._setup.token.reveal()

    def start(self) -> None:
        """这个方法启动连接并握手。

        握手不成就先关掉连接再抛错，因为留着它会占住接口，下一次启动会发现接口被占。

        什么时候出错：文件夹不对、Node.js 缺失或太旧、包没装、接口被占。
        握手被拒、等不到连接那行话。这些都抛 LedgerLinkError，里面带 LinkFailure。
        """
        self._check_folder()
        self._check_node()
        self._process = self._spawn()
        self._wait_until_listening()
        try:
            reply = self._request("initialize", self._hello())
        except LedgerLinkError:
            # 留着一条没握成手的连接会占住接口，下一次启动会发现接口被占（68D 发现 1）。
            self.close()
            raise
        if "error" in reply:
            self.close()
            failure = (
                LinkFailure.HANDSHAKE_REFUSED
                if _error_code(reply) == _INVALID_PARAMS
                else LinkFailure.CANNOT_START
            )
            raise self._error(failure, _error_message(reply))
        self._write({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def tools(self) -> list[dict[str, Any]]:
        """这个方法返回连接列出的工具，每个原样带名字、说明和输入 schema。"""
        result = self._result(self._request("tools/list", {}))
        listed = result.get("tools")
        if not isinstance(listed, list) or not all(isinstance(t, dict) for t in listed):
            raise self._error(LinkFailure.REPLY_UNEXPECTED, "tools/list without a list of tools")
        return listed

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolAnswer:
        """这个方法用 arguments 调名为 name 的工具，返回账本的答复原样。"""
        return self.call_within(name, arguments, self._setup.answer_seconds)

    def call_within(self, name: str, arguments: Mapping[str, Any], seconds: float) -> ToolAnswer:
        """这个方法同 call，但最多等 seconds 秒，不用 answer_seconds。

        给自带时限的调用方用：查汇率一共最多花 30 秒。
        等过头才到的答复，会被下一次调用当成编号不对的答复跳过。

        什么时候出错：seconds 不大于 0，抛 TIMED_OUT。
        答复里没有 structuredContent，抛 REPLY_UNEXPECTED。
        """
        if seconds <= 0:
            raise self._error(LinkFailure.TIMED_OUT, "no time was left to wait for an answer")
        reply = self._request("tools/call", {"name": name, "arguments": dict(arguments)}, seconds)
        result = self._result(reply)
        content = result.get("structuredContent")
        if not isinstance(content, dict):
            raise self._error(LinkFailure.REPLY_UNEXPECTED, f"{name}: no structuredContent")
        kind = AnswerKind.ERROR if result.get("isError") is True else AnswerKind.RESULT
        return ToolAnswer(kind=kind, content=content)

    def page_state(self) -> PageState:
        """这个方法说现在有没有账本页面连上。"""
        with self._lock:
            return self._page

    def running(self) -> bool:
        """这个方法说连接启动过、而且还没离开也没被关掉。"""
        process = self._process
        return process is not None and process.poll() is None

    def close(self) -> None:
        """这个方法关掉连接的输入让它自己退出，不退就强行停掉；重复调用没有害处。"""
        process = self._process
        if process is None:
            return
        self._process = None
        try:
            if process.stdin is not None:
                process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=self._setup.close_seconds)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    # --- 启动之前 ---

    def _check_folder(self) -> None:
        folder = self._setup.ledger_directory
        if not (folder / "assistant-link" / "main.ts").is_file():
            raise self._error(LinkFailure.LEDGER_FOLDER_WRONG, "no assistant-link/main.ts in it")
        if not (folder / "node_modules" / "tsx").is_dir():
            raise self._error(LinkFailure.LEDGER_FOLDER_WRONG, "its programs are not installed")
        missing = _missing_packages(folder)
        if missing:
            raise self._error(LinkFailure.PACKAGES_MISSING, ", ".join(missing))

    def _check_node(self) -> None:
        try:
            answered = subprocess.run(
                [self._setup.node, "--version"],
                capture_output=True,
                text=True,
                timeout=self._setup.start_seconds,
                env=dict(self._setup.environment),
                check=False,
            )
        except (FileNotFoundError, PermissionError, NotADirectoryError) as error:
            raise self._error(LinkFailure.NODE_MISSING) from error
        except subprocess.TimeoutExpired as error:
            raise self._error(LinkFailure.TIMED_OUT, "asking Node.js its version") from error
        found = _NODE_VERSION.fullmatch(answered.stdout.strip())
        if found is None:
            raise self._error(LinkFailure.NODE_MISSING, "it did not say its version")
        if int(found.group(1)) < MINIMUM_NODE_MAJOR:
            raise self._error(
                LinkFailure.NODE_TOO_OLD,
                f"found {found.group(0)}, the ledger needs {MINIMUM_NODE_MAJOR} or later",
            )

    def _spawn(self) -> subprocess.Popen[str]:
        setup = self._setup
        environment = {**setup.environment, TOKEN_VARIABLE: setup.token.reveal()}
        command = [
            setup.node,
            "--import",
            "tsx",
            "assistant-link/main.ts",
            f"--port={setup.port}",
            f"--page-port={setup.page_port}",
        ]
        try:
            process = subprocess.Popen(
                command,
                cwd=setup.ledger_directory,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                bufsize=1,
            )
        except OSError as error:
            raise self._error(LinkFailure.NODE_MISSING) from error
        _reader(process.stdout, self._replies.put, self._replies)
        _reader(process.stderr, self._heard, self._starting)
        return process

    def _wait_until_listening(self) -> None:
        try:
            heard = self._starting.get(timeout=self._setup.start_seconds)
        except queue.Empty:
            self.close()
            raise self._error(LinkFailure.TIMED_OUT, "waiting for the link to listen") from None
        if heard is _END:
            raise self._exit_error()
        if heard != self._setup.port:
            self.close()
            raise self._error(LinkFailure.CANNOT_START, f"it listens on port {heard}")

    def _exit_error(self) -> LedgerLinkError:
        process, self._process = self._process, None
        try:
            status = process.wait(timeout=self._setup.close_seconds) if process else None
        except subprocess.TimeoutExpired:
            # 连接说了为什么要停却不退，就强行停掉（68D 发现 2）。
            assert process is not None
            process.kill()
            process.wait()
            return self._error(LinkFailure.TIMED_OUT, "waiting for the link to leave")
        with self._lock:
            said = self._last_error
            not_installed = self._not_installed
        if not_installed:
            return self._error(LinkFailure.PACKAGES_MISSING, not_installed)
        if status == _EXIT_CANNOT_START and _PORT_TAKEN in said:
            return self._error(LinkFailure.PORT_IN_USE, said)
        return self._error(LinkFailure.CANNOT_START, f"exit status {status}. {said}".strip())

    def _heard(self, line: str) -> None:
        """这个方法处理连接写在标准错误里的一行；令牌那行只读不留。"""
        text = line.rstrip("\n")
        listening = _TOKEN_LINE.fullmatch(text)
        if listening is not None:
            self._starting.put(int(listening.group(1)))
            return
        with self._lock:
            if text == _LINE_PREFIX + "page connected":
                self._page = PageState.CONNECTED
            elif text == _LINE_PREFIX + "page disconnected":
                self._page = PageState.DISCONNECTED
            elif text.startswith(_ERROR_PREFIX):
                self._last_error = self._setup.token.hide_in(text.removeprefix(_ERROR_PREFIX))
            else:
                missing = _NOT_INSTALLED.search(text)
                if missing is not None and not self._not_installed:
                    self._not_installed = missing.group(1)

    # --- 说话 ---

    def _hello(self) -> dict[str, Any]:
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": CLIENT_NAME, "version": self._setup.hand_version},
        }

    def _request(
        self, method: str, params: Mapping[str, Any], seconds: float | None = None
    ) -> dict[str, Any]:
        with self._talking:
            self._next_id += 1
            asked = self._next_id
            self._write({"jsonrpc": "2.0", "id": asked, "method": method, "params": dict(params)})
            return self._reply(asked, self._setup.answer_seconds if seconds is None else seconds)

    def _write(self, message: Mapping[str, Any]) -> None:
        process = self._process
        if process is None or process.stdin is None:
            raise self._error(LinkFailure.NOT_STARTED)
        try:
            process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            process.stdin.flush()
        except (OSError, ValueError) as error:
            raise self._error(LinkFailure.LINK_GONE) from error

    def _reply(self, asked: int, seconds: float) -> dict[str, Any]:
        while True:
            try:
                line = self._replies.get(timeout=seconds)
            except queue.Empty:
                raise self._error(LinkFailure.TIMED_OUT, "waiting for an answer") from None
            if line is _END:
                raise self._error(LinkFailure.LINK_GONE)
            try:
                message = json.loads(str(line))
            except json.JSONDecodeError:
                raise self._error(LinkFailure.REPLY_NOT_JSON) from None
            if not isinstance(message, dict):
                raise self._error(LinkFailure.REPLY_NOT_JSON, "not a JSON object")
            if message.get("id") == asked:
                return message

    def _result(self, reply: Mapping[str, Any]) -> dict[str, Any]:
        if "error" in reply:
            raise self._error(LinkFailure.CALL_REFUSED, _error_message(reply))
        result = reply.get("result")
        if not isinstance(result, dict):
            raise self._error(LinkFailure.REPLY_UNEXPECTED, "an answer without a result")
        return result

    def _error(self, failure: LinkFailure, detail: str = "") -> LedgerLinkError:
        return LedgerLinkError(failure, self._setup.token.hide_in(detail))


def _reader(
    stream: IO[str] | None, take: Callable[[str], object], ended: queue.Queue[object]
) -> None:
    """这个函数在单独的线程里一行一行读 stream，读完往 ended 里放 _END。"""

    def read() -> None:
        if stream is not None:
            for line in stream:
                take(line)
        ended.put(_END)

    threading.Thread(target=read, daemon=True).start()


def _missing_packages(folder: Path) -> list[str]:
    """这个函数返回账本 package.json 要的、node_modules 里却没有的包。

    账本的包是在新加一个包之前装的，就缺那一个。
    这时连接会停下，说一句 Cannot find module（68C4，2026-11-25）。
    这句话也从标准错误里读。因为连接需要的包在开发依赖里，这个检查不查开发依赖。
    package.json 读不了，就当一个也没缺。
    """
    try:
        listed = json.loads((folder / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    needed = listed.get("dependencies") if isinstance(listed, dict) else None
    if not isinstance(needed, dict):
        return []
    return [name for name in needed if not (folder / "node_modules" / name).is_dir()]


def _error_code(reply: Mapping[str, Any]) -> object:
    error = reply.get("error")
    return error.get("code") if isinstance(error, dict) else None


def _error_message(reply: Mapping[str, Any]) -> str:
    error = reply.get("error")
    message = error.get("message") if isinstance(error, dict) else None
    return message if isinstance(message, str) else ""
