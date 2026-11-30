"""这个文件测 `scripts/cloud_balance.py`：它查 DeepSeek 账户还剩多少钱，每种货币只打一行。
查余额的地址换成假传输，密钥是编的。
脚本只打每种货币的代码和余额合计（`total_balance`）。
密钥只放在请求头里，绝不打印。失败时只说失败的种类或状态码。
它存在是防脚本把密钥或 DeepSeek 回的别的内容打到屏幕上。
"""

from __future__ import annotations

import io
import json

import httpx
import pytest

from ledger_hand.settings import Variable
from scripts import cloud_balance
from tests.llm.fake_server import mock_transport

KEY = "sk-invented-balance-0123456789abcdef"
ENVIRON = {Variable.DEEPSEEK_KEY.value: KEY}
BALANCE = {
    "is_available": True,
    "balance_infos": [
        {
            "currency": "CNY",
            "total_balance": "100.11",
            "granted_balance": "0.00",
            "topped_up_balance": "100.11",
        },
        {
            "currency": "USD",
            "total_balance": "0.00",
            "granted_balance": "0.00",
            "topped_up_balance": "0.00",
        },
    ],
}


def run(answer: httpx.Response, seen: list[httpx.Request] | None = None) -> tuple[int, str]:
    """这个函数让脚本拿到一个固定回答，交回脚本的退出状态和它打出的全部文字。

    脚本发出的请求记进 `seen`。
    """

    def reply(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return answer

    out = io.StringIO()
    status = cloud_balance.main([], out=out, environ=ENVIRON, transport=mock_transport(reply))
    return status, out.getvalue()


def test_each_money_is_one_line_of_its_code_and_its_total() -> None:
    """余额里有 CNY 100.11 和 USD 0.00 时，打出这两行、退出状态 0。
    请求是对 `https://api.deepseek.com/user/balance` 的一次 GET，请求头带那把假密钥。
    打出的文字里没有密钥。
    """
    seen: list[httpx.Request] = []

    status, printed = run(httpx.Response(200, content=json.dumps(BALANCE).encode()), seen)

    assert status == 0
    assert printed == "CNY 100.11\nUSD 0.00\n"
    (request,) = seen
    assert (request.method, str(request.url)) == ("GET", "https://api.deepseek.com/user/balance")
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in printed


@pytest.mark.parametrize("status", [401, 402, 500])
def test_a_refusal_is_said_by_its_status_alone(status: int) -> None:
    """DeepSeek 回 401、402 或 500 时，只打「状态 N」，退出状态 1。
    回话里带着密钥末四位，这四位不许出现在打出的文字里。
    """
    body = json.dumps({"error": {"message": f"Authentication Fails, key ****{KEY[-4:]}"}})

    code, printed = run(httpx.Response(status, content=body.encode()))

    assert code == 1
    assert printed == f"the balance could not be read: status {status}\n"
    assert KEY[-4:] not in printed


@pytest.mark.parametrize(
    "body",
    [b"not json", b'{"balance_infos": [{"currency": "CNY"}]}', b'{"balance_infos": "x"}'],
)
def test_an_answer_in_another_shape_prints_no_part_of_it(body: bytes) -> None:
    """回话状态是 200 但内容不合要求时，只打「回话的样子不对」，退出状态 1。
    三种内容：不是 JSON；有一种货币缺余额合计；余额清单不是列表。
    """
    code, printed = run(httpx.Response(200, content=body))

    assert code == 1
    assert printed == "the balance could not be read: an answer in another shape\n"


def test_without_the_key_nothing_is_sent() -> None:
    """环境里没有 `DEEPSEEK_API_KEY` 时，什么也不发出去，只打「没设置」，退出状态 2。"""
    out = io.StringIO()

    status = cloud_balance.main([], out=out, environ={}, transport=mock_transport(_never))

    assert status == 2
    assert out.getvalue() == "DEEPSEEK_API_KEY is not set\n"


def test_help_reads_no_key_and_sends_nothing() -> None:
    """带 `--help` 时不读密钥、什么也不发，打出的说明里提到 `DEEPSEEK_API_KEY`，退出状态 0。"""
    out = io.StringIO()

    status = cloud_balance.main(["--help"], out=out, environ=None, transport=mock_transport(_never))

    assert status == 0
    assert "DEEPSEEK_API_KEY" in out.getvalue()


def _never(request: httpx.Request) -> httpx.Response:
    """这个函数顶替不该被用到的假传输：一被调用就让测试失败。"""
    raise AssertionError("nothing is to be sent")
