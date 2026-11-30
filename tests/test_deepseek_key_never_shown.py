"""这个文件测 DeepSeek 的密钥绝不会显示出来：整把不会，DeepSeek 回话里带的末四位也不会。
密钥是编的，假的 DeepSeek 用八种方式失败，在回话和抛出的错误里把它写回来。
有的写回整把，有的照 2026-11-27 DeepSeek 写被拒密钥的样子，只写「****」加末四位。
查的地方有页面文字、本机的记录、日志、打印的内容、错误的文字和 `repr`。
还有设置的 `repr`、试用脚本的输出、实验的结果文件。
密钥先设在 `DEEPSEEK_API_KEY` 里查一遍；另有两条把它粘贴在设置页上、环境里不设，再查一遍。
两种放法各有一条先查密钥确实发出去了，免得其余测试因为没发而白白通过。
"""

from __future__ import annotations

import io
import json
import logging
import os
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from evals import run as runner
from ledger_hand import wiring
from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.flows.recording import tuning_from
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.llm.cloud import CloudModel, forget_dropped_formats
from ledger_hand.llm.connect import connect_model
from ledger_hand.ports import Message, ModelError, ModelPort, Role
from ledger_hand.settings import (
    ENV_PREFIX,
    DataPlaces,
    ModelSettings,
    Plug,
    Variable,
    effective_settings,
    load_model_settings,
)
from ledger_hand.ui.session import PARTS_KEY
from ledger_hand.ui.settings_form import KEY_BOX_KEY, SERVICE_KEY, USE_KEY_KEY
from ledger_hand.wiring import Parts
from scripts import try_assistant
from tests.llm.fake_server import mock_transport
from tests.ui.app_harness import APP_FILE, send
from tests.ui.assistant_harness import CountingBook, say_on_page
from tests.ui.page_harness import every_text

KEY = "sk-invented-never-shown-0123456789wxyz"
FORMS = (KEY, f"****{KEY[-4:]}", KEY[-4:])
WHOLE = json.dumps({"error": {"message": f"Authentication Fails, your api key: ****{KEY[-4:]} "}})


def echoed(status: int, headers: dict[str, str] | None = None) -> Callable[[], httpx.Response]:
    """这个函数造一个假回话：状态码是 `status`，正文把整把密钥和「****」加末四位都写回来。"""

    def make() -> httpx.Response:
        body = WHOLE[:-2] + f' and {KEY}"}}}}'
        return httpx.Response(status, content=body.encode("utf-8"), headers=headers or {})

    return make


def raising(error: type[Exception]) -> Callable[[], httpx.Response]:
    """这个函数造一个假回话：不回话，直接抛 `error`，错误文字里带着整把密钥和末四位。"""

    def make() -> httpx.Response:
        raise error(f"failed with Bearer {KEY} (****{KEY[-4:]})")

    return make


# 八种失败，每种造出一个假回话。
# 它们是连不上、超时、没钱（402）、密钥被拒（401、403）。
# 还有请求太频繁（有或没有 `Retry-After`）、没有这个模型（400，只写回「****」加末四位）。
FAILURES: dict[str, Callable[[], httpx.Response]] = {
    "unreachable": raising(httpx.ConnectError),
    "timed out": raising(httpx.ReadTimeout),
    "no money": echoed(402),
    "key 401": echoed(401),
    "key 403": echoed(403),
    "too often, a wait": echoed(429, {"Retry-After": "2"}),
    "too often": echoed(429),
    "no such model": lambda: httpx.Response(
        400,
        content=json.dumps(
            {
                "error": {
                    "message": "The supported API model names are deepseek-flash, "
                    f"deepseek-v4-pro, but you passed deepseek-v4-pro. ****{KEY[-4:]}"
                }
            }
        ).encode("utf-8"),
    ),
}


@pytest.fixture(autouse=True)
def deepseek_with_the_invented_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """这个夹具让每条测试都在这样的环境里跑。

    设置前缀的变量清空，插头是 DeepSeek，密钥是编的，重试 0 次。

    测试前后各清一次「被丢掉的格式」记录。
    """
    import os

    for name in list(os.environ):
        if name.startswith(ENV_PREFIX):
            monkeypatch.delenv(name)
    monkeypatch.setenv(Variable.PLUG.value, "deepseek")
    monkeypatch.setenv(Variable.DEEPSEEK_KEY.value, KEY)
    monkeypatch.setenv(Variable.RETRIES.value, "0")
    forget_dropped_formats()
    yield
    forget_dropped_formats()


def transport(failure: str, seen: list[str] | None = None) -> httpx.MockTransport:
    """这个函数造一个假传输：每次请求都按 `failure` 那种失败回话，请求头里的授权内容记进 `seen`。"""

    def answer(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request.headers["authorization"])
        return FAILURES[failure]()

    return mock_transport(answer)


def settings() -> ModelSettings:
    """这个函数按当前环境读出模型设置，交回生效的那份。"""
    return effective_settings(load_model_settings())


def assert_none_in(text: str) -> None:
    """这个函数查 `text` 里没有密钥的三种样子：整把、「****」加末四位、末四位。"""
    for form in FORMS:
        assert form not in text, form


def test_the_key_is_really_sent() -> None:
    """密钥被 DeepSeek 拒（401）时，请求头里确实带着 `Bearer` 加那把编的密钥，而且只发了一次。"""
    seen: list[str] = []

    with pytest.raises(ModelError):
        connect_model(settings(), transport=transport("key 401", seen)).chat(
            [Message(Role.USER, "hi")]
        )

    assert seen == [f"Bearer {KEY}"]


@pytest.mark.parametrize("failure", list(FAILURES))
def test_no_error_shows_it(failure: str, caplog: pytest.LogCaptureFixture) -> None:
    """八种失败里的每一种，普通聊天和带工具的聊天都抛出 `ModelError`。
    错误的文字、`repr`、`snippet`，日志，和设置的 `repr` 里，都找不到密钥的三种样子。
    """
    caplog.set_level(logging.DEBUG)
    model = connect_model(settings(), transport=transport(failure), sleep=lambda _: None)

    with pytest.raises(ModelError) as caught:
        model.chat([Message(Role.USER, "hi")], reply_schema={"type": "object"})
    with pytest.raises(ModelError) as caught_with_tools:
        model.chat_with_tools([Message(Role.USER, "hi")], _tools())

    for error in (caught.value, caught_with_tools.value):
        assert_none_in(str(error))
        assert_none_in(repr(error))
        assert_none_in(error.snippet or "")
    assert_none_in(caplog.text)
    assert_none_in(repr(settings()))


def _tools() -> list[object]:
    """这个函数交回助手的全部工具说明，给带工具的聊天用。"""
    from ledger_hand.assistant.tools import tool_specs

    return list(tool_specs())


def page_with(failure: str, data: Path) -> AppTest:
    """这个函数造一个跑着真页面的测试台，停在记录页。

    模型接的是按 `failure` 失败的假 DeepSeek，账本是假的，数据放在 `data`。
    """
    chosen = settings()
    page = AppTest.from_file(str(APP_FILE), default_timeout=30)
    page.session_state[PARTS_KEY] = Parts(
        model=connect_model(chosen, transport=transport(failure), sleep=lambda _: None),
        tuning=tuning_from(chosen),
        book=CountingBook(),  # type: ignore[arg-type]
        assets=BUILT_IN_ASSETS,
        clock=lambda: INVENTED_NOW,
        zone=INVENTED_ZONE,
        settings=chosen,
        places=DataPlaces(data),
        ledger=FakeLedger(),
        ledger_kind=LedgerKind.DEMO,
    )
    return page.run().switch_page("record_page.py").run()


@pytest.mark.parametrize("failure", list(FAILURES))
def test_no_page_and_no_record_shows_it(
    failure: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """八种失败里的每一种，用户在记录页发「Bought 0.02 BTC at 94,900 yesterday, fee 1 USDT」，
    在助手页问「我现在持有哪些币？」，再回设置页。三页的文字、助手的记录文件、打印的内容里
    都没有密钥，页面没有抛异常。记录页和助手页都说「Nothing was sent to the local model instead.」。
    """
    data = tmp_path / "data"
    page = send(page_with(failure, data), "Bought 0.02 BTC at 94,900 yesterday, fee 1 USDT")
    record_page = every_text(page)
    page = page.switch_page("assistant_page.py").run()
    page = say_on_page(page, "我现在持有哪些币？")
    assistant_page = every_text(page)
    page = page.switch_page("settings_page.py").run()

    assert "Nothing was sent to the local model instead." in record_page
    assert "Nothing was sent to the local model instead." in assistant_page
    for shown in (record_page, assistant_page, every_text(page)):
        assert_none_in(shown)
    written = DataPlaces(data).assistant_record.read_text(encoding="utf-8")
    assert written
    assert_none_in(written)
    printed = capsys.readouterr()
    assert_none_in(printed.out + printed.err)
    assert not page.exception


@pytest.mark.parametrize("failure", list(FAILURES))
def test_the_try_out_script_does_not_show_it(failure: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """八种失败里的每一种，试用脚本 `try_assistant` 问一句「我现在持有哪些币？」。
    它的输出里有「failure: ModelError」，而且找不到密钥的三种样子。
    """

    def connect(chosen: ModelSettings) -> CloudModel:
        return CloudModel(chosen, transport=transport(failure))

    monkeypatch.setattr(try_assistant, "connect_model", connect)
    out = io.StringIO()

    try_assistant.main(["我现在持有哪些币？"], out=out)

    assert "failure: ModelError" in out.getvalue()
    assert_none_in(out.getvalue())


@pytest.mark.parametrize("failure", list(FAILURES))
def test_an_experiments_results_file_does_not_hold_it(
    failure: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """八种失败里的每一种，实验程序只跑 `d01` 那一句，退出状态都是 0。
    那一句的失败种类是 `unreachable`、`timed_out`、`server_error`、`rate_limited`、
    `model_not_found` 之一；结果文件和打印的内容里都找不到密钥。
    """

    def connect(chosen: ModelSettings) -> CloudModel:
        return CloudModel(chosen, transport=transport(failure))

    monkeypatch.setattr(runner, "connect_model", connect)
    out = io.StringIO()

    assert runner.main(["--only", "d01"], out=out, results_dir=tmp_path) == 0
    (path,) = tmp_path.glob("*.jsonl")
    _, sentence, *_ = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    assert sentence["failure"]["kind"] in {
        "unreachable",
        "timed_out",
        "server_error",
        "rate_limited",
        "model_not_found",
    }
    for written in (path.read_text("utf-8"), out.getvalue()):
        assert_none_in(written)


# --- 同一把密钥，这次是粘贴在设置页上，不是设在环境变量里 ----------


def no_key_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """这个函数把环境弄成：没有密钥，也没有指定插头，重试 0 次。"""
    monkeypatch.delenv(Variable.DEEPSEEK_KEY.value, raising=False)
    monkeypatch.delenv(Variable.PLUG.value, raising=False)
    monkeypatch.setenv(Variable.RETRIES.value, "0")


def pasted_on_the_page(
    failure: str, monkeypatch: pytest.MonkeyPatch, seen: list[str] | None = None
) -> AppTest:
    """这个函数跑真页面：环境里没有密钥，那把编的密钥是粘贴在设置页上的。

    接线模块真的去造插头，用的是按 `failure` 失败、并把密钥写回来的假传输。
    交回的是密钥被收下之后的设置页。
    """
    no_key_in_the_environment(monkeypatch)

    def connect(chosen: ModelSettings) -> ModelPort:
        return connect_model(chosen, transport=transport(failure, seen), sleep=lambda _: None)

    monkeypatch.setattr(wiring, "connect_model", connect)
    page = AppTest.from_file(str(APP_FILE), default_timeout=30).run()
    page = page.switch_page("settings_page.py").run()
    page = page.segmented_control(key=SERVICE_KEY).set_value(Plug.DEEPSEEK).run()
    page.text_input(key=KEY_BOX_KEY).input(KEY)
    return page.button(key=USE_KEY_KEY).click().run()


def kept_in_the_tab(page: AppTest) -> str:
    """这个函数交回标签页在两次运行之间留着的每个值的 `repr`，控件的值也在内。"""
    return "\n".join(f"{name}={value!r}" for name, value in page.session_state.items())


def test_the_pasted_key_is_really_sent(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """密钥粘贴在设置页上、环境里没有密钥时，记录页发一句话。
    请求头里确实带着那把密钥，而且只发了一次。"""
    seen: list[str] = []
    page = pasted_on_the_page("key 401", monkeypatch, seen)

    send(page.switch_page("record_page.py").run(), "Bought 0.02 BTC at 94,900 yesterday")

    assert seen == [f"Bearer {KEY}"]


@pytest.mark.parametrize("failure", list(FAILURES))
def test_no_page_no_record_and_nothing_kept_shows_a_pasted_key(
    failure: str,
    machine: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """八种失败里的每一种，密钥粘贴在设置页上后走完三页，哪里都找不到它。
    查三页的文字、标签页留着的值、临时文件夹里的文件、日志、打印的内容。
    粘贴框收下后是空的，环境变量没变，`.streamlit` 里只有 `config.toml`。
    """
    caplog.set_level(logging.DEBUG)
    streamlit_folder = Path(__file__).resolve().parents[1] / ".streamlit"
    no_key_in_the_environment(monkeypatch)
    environment = dict(os.environ)
    page = pasted_on_the_page(failure, monkeypatch)
    settings_page = every_text(page)
    kept = [kept_in_the_tab(page)]
    assert page.text_input(key=KEY_BOX_KEY).value == ""

    page = send(page.switch_page("record_page.py").run(), "Bought 0.02 BTC at 94,900 yesterday")
    record_page = every_text(page)
    kept.append(kept_in_the_tab(page))
    page = page.switch_page("assistant_page.py").run()
    page = say_on_page(page, "我现在持有哪些币？")
    assistant_page = every_text(page)
    kept.append(kept_in_the_tab(page))
    page = page.switch_page("settings_page.py").run()

    assert "Nothing was sent to the local model instead." in record_page
    assert "Nothing was sent to the local model instead." in assistant_page
    for shown in (settings_page, record_page, assistant_page, every_text(page), *kept):
        assert_none_in(shown)
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert_none_in(path.read_bytes().decode("utf-8", errors="replace"))
    written = DataPlaces(machine).assistant_record.read_text(encoding="utf-8")
    assert written
    assert_none_in(caplog.text)
    printed = capsys.readouterr()
    assert_none_in(printed.out + printed.err)
    assert dict(os.environ) == environment
    assert sorted(p.name for p in streamlit_folder.iterdir()) == ["config.toml"]
    assert not page.exception
