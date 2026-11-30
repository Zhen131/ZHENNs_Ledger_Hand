"""这个文件测一个模型设置都不填时，发给本机模型的请求有没有变。
它们要和接上 DeepSeek 前一模一样，黄金样例是那时在旧代码上记下的（见 `local_requests`）。
每个请求整个比：方式、地址、每个请求头和内容，逐字节。设置页里说明当前插头的那一行也比。
它存在是为了防加云端功能时，不小心改了本机模型的请求。这些测试不许改。
"""

from __future__ import annotations

import json

from tests.llm.local_requests import GOLDEN, capture


def _golden() -> dict[str, object]:
    """读出黄金样例文件里记下的内容。"""
    loaded = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_the_default_settings_send_the_same_three_kinds_of_request() -> None:
    """默认设置发出 3 个请求（抽取、带工具的助手、看图），
    整体和黄金样例里记的完全相同。"""
    captured = capture()
    golden = _golden()

    assert len(captured["requests"]) == 3  # type: ignore[arg-type]
    assert captured["requests"] == golden["requests"]


def test_each_request_is_the_same_in_its_four_parts() -> None:
    """3 个请求各自的方式、地址、请求头、内容，逐项和黄金样例相同。
    有不同时，能看出是哪一项。"""
    captured = capture()["requests"]
    golden = _golden()["requests"]
    assert isinstance(captured, list)
    assert isinstance(golden, list)

    for now, before in zip(captured, golden, strict=True):
        for part in ("method", "url", "headers", "body"):
            assert now[part] == before[part], part


def test_the_settings_page_line_on_the_plug_is_the_same() -> None:
    """设置页里说明当前插头的那一行，和黄金样例里记的相同。"""
    assert capture()["plug_line"] == _golden()["plug_line"]
