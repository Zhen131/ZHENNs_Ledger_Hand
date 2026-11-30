"""这个文件是真模型那一档的测试，测评测程序点名服务器上没有的模型时怎么收场。
期望它在写出任何结果文件之前就停下，说那个模型不在，并以退出码 2 结束；两种读法都一样。
服务器的模型清单（`GET /api/tags`，只读）前后各读一次，必须相同：这条测试不下载、不复制、不删除。
它标了 `live_model`，平时被自动跳过；`scripts/check.sh live` 才会对设置里的服务器真的发请求。
"""

from __future__ import annotations

import io
from pathlib import Path

import httpx
import pytest

from evals import run as runner
from ledger_hand.llm.ollama_identity import MODELS_PATH
from ledger_hand.settings import load_model_settings

pytestmark = pytest.mark.live_model

# 一个模型服务器上不该有的名字；测试先确认服务器真没有它。
ABSENT = "no-such-model-for-the-check:0.1b"


def model_list() -> object:
    """这个函数读服务器的模型清单（`GET /api/tags`，只读），原样返回。"""
    settings = load_model_settings()
    answer = httpx.get(settings.base_url + MODELS_PATH, timeout=settings.timeout_seconds)
    answer.raise_for_status()
    return answer.json()


@pytest.mark.parametrize("method", ["one_list", "split_first"])
def test_a_model_the_server_does_not_have_stops_the_run_before_any_file(
    method: str, tmp_path: Path
) -> None:
    """先确认清单里没有那个模型，再用 `one_list`、`split_first` 两种读法各跑一次评测，只跑 d24。
    期望退出码是 2，输出里有 `cannot start` 和 `does not have the model`，
    结果文件夹里一个文件也没有，模型清单前后不变。"""
    before = model_list()
    names = {entry.get("name") for entry in before.get("models", [])}  # type: ignore[attr-defined]
    assert ABSENT not in names
    out = io.StringIO()

    status = runner.main(
        ["--model", ABSENT, "--method", method, "--only", "d24"], out=out, results_dir=tmp_path
    )

    print(f"\nmodels before: {sorted(str(name) for name in names)}")
    print(f"exit status:   {status}")
    print(f"said:          {out.getvalue().strip()}")
    assert status == 2
    assert "cannot start" in out.getvalue() and "does not have the model" in out.getvalue()
    assert list(tmp_path.iterdir()) == []
    assert model_list() == before
