"""这个文件是假的账本助手连接，也是假的 Node.js，测试把它当脚本跑起来。
当成 `node --version` 跑，它只说一个版本号，来自 `FAKE_NODE_VERSION`，默认 v25.9.0。
当成 `node --import tsx assistant-link/main.ts --port=N --page-port=M` 跑，
它像真连接一样，每行一个 JSON-RPC 2.0 对象地说话，演哪个剧本由 `FAKE_LINK_SCENARIO` 定。
各个剧本写在下面的注释里。它的标准输入一关就以 0 退出，不写任何文件，数据都是编的。
"""

from __future__ import annotations

import json
import os
import sys
import time

TOOLS = [
    {"name": "list_assets", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "list_trades", "inputSchema": {"type": "object", "properties": {}}},
    {
        "name": "get_period_summary",
        "inputSchema": {"type": "object", "required": ["startDate", "endDate"]},
    },
    {"name": "get_positions", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "propose_trade_add", "inputSchema": {"type": "object", "required": ["trades"]}},
    {
        "name": "propose_trade_update",
        "inputSchema": {"type": "object", "required": ["tradeId", "trade"]},
    },
    {"name": "propose_trade_delete", "inputSchema": {"type": "object", "required": ["tradeId"]}},
    {"name": "get_proposal_status", "inputSchema": {"type": "object", "required": ["proposalId"]}},
]

NOT_CONNECTED = {
    "code": "LEDGER_PAGE_NOT_CONNECTED",
    "category": "temporarily-unavailable",
    "message": "The ledger page is not connected.",
}


def say(message: dict[str, object]) -> None:
    """这个函数往标准输出写一行 JSON，并立刻送出去。"""
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def note(line: str) -> None:
    """这个函数往标准错误写一行字，并立刻送出去；真连接的提示都走这里。"""
    sys.stderr.write(line + "\n")
    sys.stderr.flush()


def tool_answer(name: str) -> dict[str, object]:
    """这个函数造 `name` 这个工具的答复。
    `list_assets` 答空的资产清单；`drop_page` 先说页面断开了，再答空清单。
    其余的答「账本页面没连上」的错。
    """
    if name == "list_assets":
        body: dict[str, object] = {"kind": "asset-list", "assets": []}
        return {"content": [{"type": "text", "text": json.dumps(body)}], "structuredContent": body}
    if name == "drop_page":
        note("assistant-link: page disconnected")
        body = {"kind": "asset-list", "assets": []}
        return {"content": [], "structuredContent": body}
    return {"content": [], "structuredContent": NOT_CONNECTED, "isError": True}


def from_samples(asked: object) -> None:
    """这个函数从 `FAKE_LINK_SAMPLES` 指的文件里，取下一条账本的答复，
    原样答给这一次调用。
    """
    path = os.environ["FAKE_LINK_SAMPLES"]
    with open(path, encoding="utf-8") as file:
        answers = json.load(file)
    used = int(os.environ.get("FAKE_LINK_USED", "0"))
    os.environ["FAKE_LINK_USED"] = str(used + 1)
    kept = answers[used]
    result: dict[str, object] = {
        "content": [{"type": "text", "text": json.dumps(kept["content"])}],
        "structuredContent": kept["content"],
    }
    if kept["kind"] == "error":
        result["isError"] = True
    say({"jsonrpc": "2.0", "id": asked, "result": result})


# 剧本一：连得上，能正常说话的几种。
# normal：先说在听，握手，说页面连上了，再列出八个工具。
#   `list_assets` 答一个结果，`get_positions` 答账本的错，
#   `drop_page` 答页面断开了，`echo` 把收到的参数原样答回，别的名字答「参数不对」。
#   除 `echo` 外，每次答之前先发一条通知，让客户端学会跳过它。
# late_rates：和 normal 一样，只有 `list_exchange_rates` 要等 `FAKE_LINK_LATE` 秒才答，
#   默认等 1 秒，答的是空汇率清单。这样放弃等待的一方，会在后面收到这条迟到的答复。
# samples：每次工具调用，都取 `FAKE_LINK_SAMPLES` 指的文件里的下一条答复。
#   文件是一个 JSON 列表，每项有 kind 和 content，和 `samples/` 里存的账本答复一样。
# silent：从不答工具调用。die：工具调用到一半就退出。garbage：答一行不是 JSON 的东西。
# no_structured：答的结果里没有 `structuredContent`。


# 剧本二：启动就出事或握手出事的几种。
# port_in_use：说端口被占了，那一行里带着令牌，然后以 2 退出，和真连接一样。
# bad_option：说别的参数不对，以 2 退出。
# missing_module：像 Node.js 那样说某个包没装，以 1 退出。
# refuse_handshake：用「参数不对」拒绝握手。
# never_listens：从不说在听。wrong_port：说在听的是另一个端口，不是被要求的那个。
# silent_hello：说了在听，但从不答握手。
# linger：说端口被占了，关掉输出，再等一会儿才退出，用来扮退得慢的连接。
def answer_call(scenario: str, asked: object, name: str) -> None:
    """这个函数按剧本答一次工具调用：`samples` 放样本里的答复，`silent` 不答，`die` 退出。
    `garbage` 答一行坏数据；其余的先发一条通知，再答。
    """
    if scenario == "samples":
        from_samples(asked)
        return
    if scenario == "silent":
        return
    if scenario == "die":
        sys.exit(1)
    if scenario == "garbage":
        sys.stdout.write("this is not json\n")
        sys.stdout.flush()
        return
    say({"jsonrpc": "2.0", "method": "notifications/message", "params": {}})
    if scenario == "no_structured":
        say({"jsonrpc": "2.0", "id": asked, "result": {"content": []}})
    elif name in {"list_assets", "get_positions", "drop_page"}:
        say({"jsonrpc": "2.0", "id": asked, "result": tool_answer(name)})
    else:
        error = {"code": -32602, "message": f"Tool {name} not found"}
        say({"jsonrpc": "2.0", "id": asked, "error": error})


def answer(scenario: str, message: dict[str, object]) -> None:
    """这个函数按剧本答一条收到的消息：握手、列工具、调用工具各有各的答法。"""
    method, asked = message.get("method"), message.get("id")
    if method == "initialize":
        if scenario == "silent_hello":
            return
        if scenario == "refuse_handshake":
            error = {"code": -32602, "message": "The assistant link refuses this client."}
            say({"jsonrpc": "2.0", "id": asked, "error": error})
            return
        say({"jsonrpc": "2.0", "id": asked, "result": {"protocolVersion": "2025-06-18"}})
        note("assistant-link: page connected")
    elif method == "tools/list":
        say({"jsonrpc": "2.0", "id": asked, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        params = message.get("params")
        name = str(params.get("name")) if isinstance(params, dict) else ""
        if scenario == "late_rates" and name == "list_exchange_rates":
            time.sleep(float(os.environ.get("FAKE_LINK_LATE", "1")))
            body = {"kind": "exchange-rate-list", "rates": [], "nextPageToken": None}
            say({"jsonrpc": "2.0", "id": asked, "result": {"structuredContent": body}})
            return
        if name == "echo" and isinstance(params, dict):
            body = {"echoed": params.get("arguments")}
            say({"jsonrpc": "2.0", "id": asked, "result": {"structuredContent": body}})
            return
        answer_call(scenario, asked, name)


def main() -> None:
    """这个函数是脚本的入口。
    先看是不是被当成 `--version` 跑，再按剧本开场，然后一行一行读消息来答。
    """
    if sys.argv[1:] == ["--version"]:
        print(os.environ.get("FAKE_NODE_VERSION", "v25.9.0"))
        return
    scenario = os.environ.get("FAKE_LINK_SCENARIO", "normal")
    token = os.environ.get("LEDGER_LINK_TOKEN", "")
    port = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--port="))
    if scenario == "port_in_use":
        note(f"assistant-link: ERROR: Port 127.0.0.1:{port} is already in use ({token}).")
        sys.exit(2)
    if scenario == "linger":
        note(f"assistant-link: ERROR: Port 127.0.0.1:{port} is already in use.")
        sys.stdout.close()
        sys.stderr.close()
        os.close(1)
        os.close(2)
        time.sleep(float(os.environ.get("FAKE_LINK_LINGER", "3")))
        sys.exit(2)
    if scenario == "missing_module":
        note("Error: Cannot find module '@modelcontextprotocol/server/stdio'")
        sys.exit(1)
    if scenario == "bad_option":
        note("assistant-link: ERROR: --page-port must be a whole number from 1 to 65535.")
        sys.exit(2)
    if scenario != "never_listens":
        shown = "1" if scenario == "wrong_port" else port
        note(f"ledger-link token={token} port={shown}")
    for line in sys.stdin:
        answer(scenario, json.loads(line))


if __name__ == "__main__":
    main()
