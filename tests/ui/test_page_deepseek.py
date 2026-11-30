"""这个文件测用 DeepSeek 或另一个云服务时的页面：顶部提醒、各种失败、助手记录、账本。

Assistant 页和 Record 页顶上有一行话，说打的字送到哪里；用本机时没有这一行。
云端服务出的每种毛病，两个页面都会说出来，而且不会改去问本机模型。
Settings 页能切到 DeepSeek 再切回；缺密钥时三个页面各说一句话，
地址不对时 Settings 页照样打开并说明为什么。
助手记录写下模型是在哪问的，账本会被告知模型自己的名字。
它存在是为了防云端出事时页面说错话、悄悄改用本机，或把密钥写出去。密钥是假的。
"""

from __future__ import annotations

import contextlib
import dataclasses
from collections.abc import Sequence
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.ledger_records import TradeFilter
from ledger_hand.flows.assistant_record import RecordRead, read_record
from ledger_hand.flows.recording import tuning_from
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ledger.link_ledger import LinkLedger
from ledger_hand.ports import (
    LedgerError,
    Message,
    ModelError,
    ModelErrorKind,
    ModelReply,
    Picture,
    ToolReply,
)
from ledger_hand.settings import DataPlaces, ModelSettings, Plug, Secret, Variable
from ledger_hand.ui.cloud_notice import ASSISTANT_NOTICE_KEY, RECORD_NOTICE_KEY
from ledger_hand.ui.session import PARTS_KEY
from ledger_hand.ui.settings_form import input_key
from ledger_hand.ui.settings_model_card import PLUG_KEY
from ledger_hand.wiring import Parts, assemble
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.ledger.test_link_ledger import SampleLink, facts, sample
from tests.llm.fake_deepseek import deepseek_settings
from tests.llm.local_requests import GOLDEN, NOW, ZONE
from tests.ui.app_harness import APP_FILE, program_said, send
from tests.ui.assistant_harness import CountingBook, open_assistant, replies, say_on_page
from tests.ui.page_harness import (
    Builds,
    apply,
    every_text,
    open_built,
    set_setting,
    to_record,
    to_settings,
    unescaped,
)
from tests.ui.screenshot_harness import PNG

KEY = "sk-invented-deepseek-0123456789abcdef"
GENERAL = "sk-invented-general-pages-0123456789"
CLOUD = ModelSettings(
    plug=Plug.CLOUD,
    base_url="https://api.example.com/v1",
    model="invented-cloud-model",
    api_key=Secret(GENERAL),
)
DEEPSEEK = deepseek_settings()
PASSAGE = "Bought 0.02 BTC at 94,900 yesterday, fee 1 USDT"


class NoLocalModel:
    """这个类假装是本机模型：只要被问到一次，测试就失败。"""

    def __init__(self) -> None:
        self.calls = 0

    def chat(self, messages: Sequence[Message], **_: object) -> ModelReply:
        self.calls += 1
        raise AssertionError("the local model was asked")

    def chat_with_pictures(
        self, messages: Sequence[Message], pictures: Sequence[Picture], **_: object
    ) -> ModelReply:
        self.calls += 1
        raise AssertionError("the local model was asked")


def parts_for(settings: ModelSettings, model: object, data: Path, local: NoLocalModel) -> Parts:
    """这个函数造一套零件：用 `settings` 和假模型，识图模型是 `local`，账本是演示账本。"""
    return Parts(
        model=model,  # type: ignore[arg-type]
        tuning=tuning_from(settings),
        book=CountingBook(),  # type: ignore[arg-type]
        assets=BUILT_IN_ASSETS,
        clock=lambda: INVENTED_NOW,
        zone=INVENTED_ZONE,
        settings=settings,
        places=DataPlaces(data),
        vision_model=local,  # type: ignore[arg-type]
        ledger=FakeLedger(),
        ledger_kind=LedgerKind.DEMO,
    )


def opened(settings: ModelSettings, model: object, data: Path, local: NoLocalModel) -> AppTest:
    """这个函数用 `parts_for` 的零件打开页面，停在 Record 页。"""
    page = AppTest.from_file(str(APP_FILE), default_timeout=30)
    page.session_state[PARTS_KEY] = parts_for(settings, model, data, local)
    return page.run().switch_page("record_page.py").run()


def notice(page: AppTest, key: str) -> list[str]:
    """这个函数读出键为 `key` 的那行顶部提醒；没有这块区域就是空的。"""
    try:
        return [str(w.value) for w in page.container(key=key).warning]
    except KeyError:
        return []


# --- 页面顶上的提醒 ------------------------------------------------------------


@pytest.mark.parametrize("settings", [DEEPSEEK, CLOUD], ids=["deepseek", "cloud"])
def test_both_pages_keep_a_line_saying_what_is_sent_where(
    settings: ModelSettings, tmp_path: Path
) -> None:
    """DeepSeek 和另一个云服务各一组：两个页面顶上都有一行提醒，说话送到哪个地址。

    Record 页那行含模型名；两页的结尾分别是「…sent to 地址.」，页面没报异常。
    """
    page = opened(settings, RoutedModel(), tmp_path / "data", NoLocalModel())

    (record,) = notice(page, RECORD_NOTICE_KEY)
    page = page.switch_page("assistant_page.py").run()
    (assistant,) = notice(page, ASSISTANT_NOTICE_KEY)

    assert record.endswith(f"Every passage you type here is sent to {settings.base_url}.")
    assert settings.model in record
    assert assistant.endswith(
        "Everything you say here, and what the assistant looks up in your ledger (holdings, "
        f"trades, cash balances), is sent to {settings.base_url}."
    )
    assert not page.exception


def test_the_deepseek_line_names_the_service_its_address_and_model(tmp_path: Path) -> None:
    """用 DeepSeek 时，Record 页那行提醒写明服务、地址和模型。

    它以「Model: DeepSeek (https://api.deepseek.com), deepseek-v4-pro.」开头。
    """
    page = opened(DEEPSEEK, RoutedModel(), tmp_path / "data", NoLocalModel())

    (record,) = notice(page, RECORD_NOTICE_KEY)

    assert record.startswith("Model: DeepSeek (https://api.deepseek.com), deepseek-v4-pro.")


def test_the_local_plug_has_no_such_line_on_either_page(tmp_path: Path) -> None:
    """用默认的本机设置时，Record 页和 Assistant 页顶上都没有这行提醒。"""
    page = opened(ModelSettings(), RoutedModel(), tmp_path / "data", NoLocalModel())

    assert notice(page, RECORD_NOTICE_KEY) == []
    page = page.switch_page("assistant_page.py").run()
    assert notice(page, ASSISTANT_NOTICE_KEY) == []


# --- 每种失败在两个页面上的说法，而且不改去问本机模型 -----------------------------------

FAILURES = {
    "unreachable": ModelError(ModelErrorKind.UNREACHABLE, "invented: no answer"),
    "timed out": ModelError(ModelErrorKind.TIMED_OUT, "invented: too slow"),
    "no money": ModelError(ModelErrorKind.SERVER_ERROR, "refused", status=402),
    "key 401": ModelError(ModelErrorKind.SERVER_ERROR, "refused", status=401),
    "key 403": ModelError(ModelErrorKind.SERVER_ERROR, "refused", status=403),
    "too often, a wait": ModelError(
        ModelErrorKind.RATE_LIMITED, "too often", status=429, retry_after_seconds=2.5
    ),
    "too often": ModelError(ModelErrorKind.RATE_LIMITED, "too often", status=429),
    "no such model": ModelError(ModelErrorKind.MODEL_NOT_FOUND, "no model", status=400),
}


def expected(name: str, settings: ModelSettings) -> list[str]:
    """这个函数列出 `name` 那种失败的话里必须有的几个词，地址和模型名取 `settings` 的。"""
    key = "DEEPSEEK_API_KEY" if settings.plug is Plug.DEEPSEEK else "LEDGER_HAND_MODEL_KEY"
    return {
        "unreachable": ["this machine can reach the internet", settings.base_url],
        "timed out": ["No whole reply came from", "allow more time"],
        "no money": ["no money left on it (status 402)", "LEDGER_HAND_MODEL_PLUG to local"],
        "key 401": [f"Check {key} in the environment", "(status 401)"],
        "key 403": [f"Check {key} in the environment", "(status 403)"],
        "too often, a wait": ["asked to wait 3 seconds"],
        "too often": ["called too often. Wait a little"],
        "no such model": [f"has no model named {settings.model}", "list of models"],
    }[name]


@pytest.mark.parametrize("name", list(FAILURES))
@pytest.mark.parametrize("settings", [DEEPSEEK, CLOUD], ids=["deepseek", "cloud"])
def test_each_failure_is_said_on_the_record_page(
    settings: ModelSettings, name: str, tmp_path: Path
) -> None:
    """八种云端失败、两种服务，各发一段话；聊天里程序只说一句话，含该失败的几个词。

    话里有「Nothing was sent to the local model instead.」，没有「Ollama」，本机模型一次没被问。
    """
    local = NoLocalModel()
    page = opened(settings, RoutedModel(screen=[FAILURES[name]]), tmp_path / "data", local)

    page = send(page, PASSAGE)

    (said,) = program_said(page)
    for words in expected(name, settings):
        assert words in said, (words, said)
    assert "Nothing was sent to the local model instead." in said
    assert "Ollama" not in said and "load it into memory" not in said
    assert local.calls == 0
    assert not page.exception


@pytest.mark.parametrize("name", list(FAILURES))
@pytest.mark.parametrize("settings", [DEEPSEEK, CLOUD], ids=["deepseek", "cloud"])
def test_each_failure_is_said_on_the_assistant_page(
    settings: ModelSettings, name: str, tmp_path: Path
) -> None:
    """八种云端失败、两种服务，在 Assistant 页问「我现在持有哪些币？」，页面出现该失败的几个词。

    页面上有「Nothing was sent to the local model instead.」，选工具的模型只被问一次。
    """
    local = NoLocalModel()
    model = RoutedModel(tools=[FAILURES[name]])
    page = opened(settings, model, tmp_path / "data", local)
    page = page.switch_page("assistant_page.py").run()

    page = say_on_page(page, "我现在持有哪些币？")

    said = every_text(page)
    for words in expected(name, settings):
        assert words in said, (words, said)
    assert "Nothing was sent to the local model instead." in said
    assert local.calls == 0
    assert len(model.tools.calls) == 1
    assert not page.exception


# --- 助手记录写下模型是在哪问的 -------------------------------------------------------


def test_the_record_says_the_plug_the_service_the_address_and_the_model(tmp_path: Path) -> None:
    """用 DeepSeek 问一句后，助手记录里有一条，写明模型 deepseek-v4-pro 在哪问的。

    写的是插头 deepseek、服务 DeepSeek、地址 https://api.deepseek.com，找不到那把假密钥。
    """
    data = tmp_path / "data"
    answered = ToolReply(text="Invented answer.", calls=(), record=scripted_record())
    page = opened(DEEPSEEK, RoutedModel(tools=[answered]), data, NoLocalModel())
    page = page.switch_page("assistant_page.py").run()

    say_on_page(page, "我现在持有哪些币？")

    read = read_record(DataPlaces(data).assistant_record)
    assert isinstance(read, RecordRead)
    (entry,) = read.entries
    assert entry["models"] == {
        "tools": "deepseek-v4-pro",
        "vision": None,
        "plug": "deepseek",
        "service": "DeepSeek",
        "address": "https://api.deepseek.com",
    }
    written = DataPlaces(data).assistant_record.read_text(encoding="utf-8")
    assert KEY not in written and KEY[-4:] not in written


# --- 截图不往任何地方送 ---------------------------------------------------------------


def test_a_screenshot_with_deepseek_is_turned_down_on_both_pages(tmp_path: Path) -> None:
    """用 DeepSeek 时往 Record 页和 Assistant 页的上传框各放一张截图，页面都拒绝。

    两页都出现「LEDGER_HAND_MODEL_PLUG is deepseek, so nothing was sent anywhere」。
    """
    local = NoLocalModel()
    page = opened(DEEPSEEK, RoutedModel(), tmp_path / "data", local)

    page = (
        page.file_uploader(key="screenshot_upload_0")
        .set_value(("order.png", PNG, "image/png"))
        .run()
    )
    shown = every_text(page)
    page = page.switch_page("assistant_page.py").run()
    page = (
        page.file_uploader(key="assistant_screenshot_upload_0")
        .set_value(("order.png", PNG, "image/png"))
        .run()
    )
    shown_too = every_text(page)

    for text in (shown, shown_too):
        assert "LEDGER_HAND_MODEL_PLUG is deepseek, so nothing was sent anywhere" in text
    assert local.calls == 0


def test_the_assistant_page_with_deepseek_runs_the_tools_and_its_input_is_open() -> None:
    """用 DeepSeek 时 Assistant 页照常能问：问一句，第 1 轮回话是「你持有 BTC。」。

    选工具的模型被问了一次，页面没报异常。
    """
    answered = ToolReply(text="你持有 BTC。", calls=(), record=scripted_record())
    model = RoutedModel(tools=[answered])

    page = open_assistant(model, ledger=FakeLedger(), settings=DEEPSEEK)
    page = say_on_page(page, "我现在持有哪些币？")

    assert replies(page, 1)[0] == "你持有 BTC。"
    assert len(model.tools.calls) == 1
    assert not page.exception


# --- 走真的建零件流程 -----------------------------------------------------------------


@pytest.fixture
def deepseek_key(bare_machine: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """这个夹具在假机器的环境里设上一把 DeepSeek 假密钥，交回数据文件夹路径。"""
    monkeypatch.setenv(Variable.DEEPSEEK_KEY.value, KEY)
    return bare_machine


def plug_line(page: AppTest) -> str:
    """这个函数读出 Settings 页 Model 卡里那行说现在用哪个插头的小字。"""
    (line,) = page.container(key=PLUG_KEY).caption
    return unescaped(str(line.value))


def test_switching_to_deepseek_and_back_on_the_settings_page(deepseek_key: Path) -> None:
    """环境里有 DeepSeek 密钥时，在 Settings 页点「DeepSeek」再点回本机。

    切过去后地址、模型是 DeepSeek 的；切回后除了留着密钥，其余都是本机默认，页面上没有假密钥。
    """
    builds = Builds(RoutedModel())
    page = to_settings(open_built(builds))

    page = apply(set_setting(page, Variable.PLUG, "deepseek"))
    on_deepseek = page.session_state[PARTS_KEY].settings
    line = plug_line(page)
    page = apply(set_setting(page, Variable.PLUG, "local"))
    back = page.session_state[PARTS_KEY].settings

    assert (on_deepseek.base_url, on_deepseek.model) == (
        "https://api.deepseek.com",
        "deepseek-v4-pro",
    )
    assert line == (
        "Model plug now: deepseek, DeepSeek's chat endpoint at https://api.deepseek.com; what "
        "is typed is sent there. Model: deepseek-v4-pro. Key: DEEPSEEK_API_KEY set."
    )
    assert back == dataclasses.replace(ModelSettings(), deepseek_key=Secret(KEY))
    assert plug_line(page) == (
        "Model plug now: local, Ollama's own chat endpoint at http://127.0.0.1:11434. Key: not set."
    )
    assert KEY not in every_text(page)
    assert not page.exception


def test_after_switching_back_the_local_model_is_sent_what_it_was_before(
    deepseek_key: Path,
) -> None:
    """切到 DeepSeek 再切回本机后，用现在的设置去问本机模型，发出的请求和以前一样。

    它的方法、地址、请求头、正文，和事先存好的本机请求样本文件里的第一条一字不差。
    """
    import json

    from ledger_hand.extraction.extractor import extract
    from ledger_hand.llm.connect import connect_model
    from tests.llm.fake_server import mock_transport

    builds = Builds(RoutedModel())
    page = to_settings(open_built(builds))
    page = apply(set_setting(page, Variable.PLUG, "deepseek"))
    page = apply(set_setting(page, Variable.PLUG, "local"))
    settings = page.session_state[PARTS_KEY].settings
    seen: list[dict[str, object]] = []

    def answer(request: object) -> object:
        import httpx

        assert isinstance(request, httpx.Request)
        seen.append(
            {
                "method": request.method,
                "url": str(request.url),
                "headers": dict(request.headers.items()),
                "body": request.content.decode("utf-8"),
            }
        )
        return httpx.Response(400, content=b'{"error": "invented refusal"}')

    model = connect_model(settings, transport=mock_transport(answer), sleep=lambda _: None)  # type: ignore[arg-type]
    extract("昨天买了 0.5 个 BTC，单价 60000 美元", model, now=NOW, zone=ZONE)

    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert seen == golden["requests"][:1]


def test_another_address_stops_the_plug_but_the_settings_page_opens_and_says_why(
    deepseek_key: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里选了 DeepSeek 却又设了别的地址，DeepSeek 用不了，但 Settings 页照样能打开。

    页面上有一条红字，点名 `LEDGER_HAND_MODEL_URL`，并说「DeepSeek's address is fixed」。
    """
    monkeypatch.setenv(Variable.PLUG.value, "deepseek")
    monkeypatch.setenv(Variable.URL.value, "https://api.example.com/v1")

    page = to_settings(open_built(Builds(RoutedModel())))

    (shown,) = [str(error.value) for error in page.error]
    assert "LEDGER_HAND_MODEL_URL" in shown
    assert "DeepSeek's address is fixed" in shown
    assert not page.exception


def test_with_deepseek_the_page_offers_no_address_to_change(deepseek_key: Path) -> None:
    """在 Settings 页点选「DeepSeek」后，页面上没有地址输入框，地址是 https://api.deepseek.com。"""
    page = to_settings(open_built(Builds(RoutedModel())))
    page = set_setting(page, Variable.PLUG, "deepseek")

    assert page.session_state[PARTS_KEY].settings.plug is Plug.DEEPSEEK
    assert input_key(Variable.URL) not in [box.key for box in page.text_input]
    assert page.session_state[PARTS_KEY].settings.base_url == "https://api.deepseek.com"
    assert not page.exception


@pytest.mark.parametrize("where", ["record", "assistant", "settings"])
def test_without_its_key_every_page_says_so_in_one_sentence(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    """环境里选了 DeepSeek，只设了另一个云服务的密钥。三个页面各一组，都只有一条红字。

    红字点名 `DEEPSEEK_API_KEY`，页面上没有那把别的密钥，也没建出任何零件。
    """
    monkeypatch.setenv(Variable.PLUG.value, "deepseek")
    monkeypatch.setenv(Variable.KEY.value, GENERAL)
    builds = Builds(RoutedModel())

    page = open_built(builds)
    if where == "assistant":
        page = page.switch_page("assistant_page.py").run()
    if where == "settings":
        page = to_settings(page)
    else:
        page = to_record(page) if where == "record" else page

    (error,) = [str(shown.value) for shown in page.error]
    assert "DEEPSEEK_API_KEY" in error
    assert GENERAL not in every_text(page)
    assert builds.built == []
    assert not page.exception


# --- 账本被告知模型自己的名字 -----------------------------------------------------------


def test_the_ledger_is_told_deepseeks_model_for_each_proposal(
    deepseek_key: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """用 DeepSeek 时，向账本提「新增、改一笔、删一笔」三种提议，都带上模型名 deepseek-v4-pro。

    账本这边的回答是编的，只看发出去的三次请求。
    """
    monkeypatch.setenv(Variable.PLUG.value, "deepseek")
    name = assemble().settings.model
    link = SampleLink(
        ("list_assets", sample("list-assets")),
        ("propose_trade_add", sample("propose-add-one-refused")),
        ("list_trades", sample("list-trades-no-filter")),
        ("list_assets", sample("list-assets")),
        ("propose_trade_update", sample("propose-update-fee-only")),
        ("propose_trade_delete", sample("propose-update-fee-only")),
    )
    ledger = LinkLedger(link, model_name=name, today=lambda: INVENTED_NOW.date())

    # 这里只看发出去了什么，账本样本的回答合不合用不重要。
    with contextlib.suppress(LedgerError):
        ledger.propose_add((facts(),), "买了")
    (listed, *_) = ledger.list_trades(TradeFilter()).trades
    with contextlib.suppress(LedgerError):
        ledger.propose_update(listed.id, listed.facts, "改一下")
    with contextlib.suppress(LedgerError):
        ledger.propose_delete(listed.id, "删掉")

    sent = [arguments for tool, arguments in link.asked if tool.startswith("propose_")]
    assert name == "deepseek-v4-pro"
    assert [arguments["modelName"] for arguments in sent] == ["deepseek-v4-pro"] * 3
