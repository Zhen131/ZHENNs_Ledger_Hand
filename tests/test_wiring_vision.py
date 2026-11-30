"""这个文件测接线模块为截图造的两个零件。
一个是看图的模型，一个是检查有没有这个模型的办法。
本地插头时两个都有。看图模型用造普通模型的同一份设置造，设置页的改动也在内。
所以模型名、思考设置、地址都和设置一致。云端插头时两个都不造，零件照样接得出来。
接线时不发任何东西，普通模型的插头只造一次。
检查用的是真的那个，只有传输是假的：它问的是看图模型，不是提取用的模型。
这里的值都是编的。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from ledger_hand import wiring
from ledger_hand.flows.uploading import VisionModelPresence
from ledger_hand.llm.connect import connect_vision_model
from ledger_hand.llm.ollama_identity import ask_identity
from ledger_hand.ports import (
    Message,
    ModelError,
    ModelErrorKind,
    ModelPort,
    Picture,
    PictureKind,
    Role,
)
from ledger_hand.settings import (
    ModelSettings,
    Plug,
    Thinking,
    Variable,
)
from ledger_hand.wiring import assemble
from tests.llm.fake_server import FakeServer, chat_reply, json_response

KEY = "sk-invented-wiring-vision-0123456789"
CLOUD_ADDRESS = "https://api.example.com/v1"
PICTURE = Picture(b"\x89PNG\r\n\x1a\n invented", PictureKind.PNG)
ASKED = [Message(Role.USER, "Read the invented card.")]
FINGERPRINT = "a" * 64


class VisionPlugs:
    """这个类顶替 `connect_vision_model`：用真的那个造看图模型，但背后接的是假服务器。

    它把每次收到的设置记在 `settings` 里。
    """

    def __init__(self, server: FakeServer) -> None:
        self.server = server
        self.settings: list[ModelSettings] = []

    def __call__(self, settings: ModelSettings) -> ModelPort:
        self.settings.append(settings)
        return connect_vision_model(settings, transport=self.server.transport, sleep=lambda _: None)


@pytest.fixture
def vision_plugs(monkeypatch: pytest.MonkeyPatch) -> VisionPlugs:
    """这个夹具把接线用的看图插头换成 `VisionPlugs`，假服务器回一句 `Side: buy`，交回它。"""
    plugs = VisionPlugs(FakeServer([json_response(200, chat_reply("Side: buy"))]))
    monkeypatch.setattr(wiring, "connect_vision_model", plugs)
    return plugs


@pytest.fixture
def model_plugs(monkeypatch: pytest.MonkeyPatch) -> list[ModelSettings]:
    """这个夹具按顺序记下每个普通模型插头是用哪份设置造的，交回这份记录。"""
    built: list[ModelSettings] = []
    real = wiring.connect_model

    def connect(settings: ModelSettings) -> ModelPort:
        built.append(settings)
        return real(settings)

    monkeypatch.setattr(wiring, "connect_model", connect)
    return built


# --- 本地插头 -------------------------------------------------------------


def test_the_local_plug_gives_a_vision_model_and_a_check(machine: Path) -> None:
    """默认的本地插头下，零件里有看图模型（能带图聊天），也有检查它的办法。"""
    parts = assemble()

    assert parts.settings.plug is Plug.LOCAL
    assert parts.vision_model is not None
    assert callable(parts.vision_model.chat_with_pictures)
    assert callable(parts.vision_check)


def test_the_vision_model_is_built_from_the_settings_the_model_is_built_from(
    machine: Path, vision_plugs: VisionPlugs, model_plugs: list[ModelSettings]
) -> None:
    """看图插头用的设置，和零件里的设置是同一份。
    普通模型的插头只造了一次，用的也是零件里的设置。
    """
    parts = assemble()

    (settings,) = vision_plugs.settings
    assert settings == parts.settings
    assert (model_plugs[-1], len(model_plugs)) == (parts.settings, 1)


def test_the_vision_model_reads_with_the_vision_name_and_the_thinking_setting(
    machine: Path, monkeypatch: pytest.MonkeyPatch, vision_plugs: VisionPlugs
) -> None:
    """环境里思考设成 `off` 时，看图模型带图聊一句，回复是 `Side: buy`。
    发出去的请求里模型名是默认的看图模型，不是提取用的模型，思考是 `false`。
    """
    monkeypatch.setenv(Variable.THINK.value, "off")

    parts = assemble()
    assert parts.vision_model is not None
    reply = parts.vision_model.chat_with_pictures(ASKED, [PICTURE])

    assert reply.text == "Side: buy"
    sent = vision_plugs.server.sent_json()
    assert isinstance(sent, dict)
    assert sent["model"] == ModelSettings().vision_model
    assert sent["model"] != parts.settings.model
    assert sent["think"] is False


def test_a_change_on_the_settings_page_reaches_the_vision_model(
    machine: Path, vision_plugs: VisionPlugs, model_plugs: list[ModelSettings]
) -> None:
    """设置页把看图模型名改成 `invented-vision:3b`、思考改成 `on` 后，看图插头用的设置是这样。
    发出去的请求里模型名是这个，思考是 `true`，普通模型的插头仍只造了一次。
    """
    parts = assemble({Variable.VISION_NAME: "invented-vision:3b", Variable.THINK: "on"})
    assert parts.vision_model is not None
    parts.vision_model.chat_with_pictures(ASKED, [PICTURE])

    (settings,) = vision_plugs.settings
    assert (settings.vision_model, settings.think) == ("invented-vision:3b", Thinking.ON)
    sent = vision_plugs.server.sent_json()
    assert isinstance(sent, dict)
    assert (sent["model"], sent["think"]) == ("invented-vision:3b", True)
    assert len(model_plugs) == 1


def test_building_them_sends_nothing(machine: Path, vision_plugs: VisionPlugs) -> None:
    """接线之后，假服务器没有收到任何请求。"""
    assemble()

    assert vision_plugs.server.requests == []


def test_building_them_sends_nothing_through_the_real_transport_either(machine: Path) -> None:
    """不换假传输，直接接线也不会联网：联网防线一旦被碰到，这条测试就会失败。
    接出的零件里有看图模型。
    """
    parts = assemble()

    assert parts.vision_model is not None


# --- 云端插头 ---------------------------------------------------------------


def test_the_cloud_plug_gives_neither_and_the_parts_are_built(
    machine: Path, monkeypatch: pytest.MonkeyPatch, vision_plugs: VisionPlugs
) -> None:
    """设置页切到云端（环境里有密钥、给了 https 地址）时，零件接得出来，插头是云端。
    看图模型和检查都是 `None`，看图插头一次也没造。
    """
    monkeypatch.setenv(Variable.KEY.value, KEY)

    parts = assemble({Variable.PLUG: "cloud", Variable.URL: CLOUD_ADDRESS})

    assert parts.settings.plug is Plug.CLOUD
    assert (parts.vision_model, parts.vision_check) == (None, None)
    assert vision_plugs.settings == []


def test_a_cloud_chosen_in_the_environment_gives_neither(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里选云端时，看图模型和检查也都是 `None`。"""
    monkeypatch.setenv(Variable.PLUG.value, "cloud")
    monkeypatch.setenv(Variable.URL.value, CLOUD_ADDRESS)
    monkeypatch.setenv(Variable.KEY.value, KEY)

    parts = assemble()

    assert (parts.vision_model, parts.vision_check) == (None, None)


# --- 接线模块造的那个检查 ---------------------------------------


def tags(*names: str) -> httpx.Response:
    """这个函数造一个假回话：服务器的模型清单里列着 `names` 里的每个模型，状态 200。"""
    models = [{"name": name, "model": name, "digest": FINGERPRINT} for name in names]
    return json_response(200, {"models": models})


def with_server(monkeypatch: pytest.MonkeyPatch, server: FakeServer) -> list[ModelSettings]:
    """这个函数让接线模块的检查去问 `server`，交回检查每次问时用的设置。"""
    asked: list[ModelSettings] = []

    def asking(settings: ModelSettings) -> object:
        asked.append(settings)
        return ask_identity(settings, transport=server.transport)

    monkeypatch.setattr(wiring, "ask_identity", asking)
    return asked


def checked(machine: Path, changes: dict[Variable, str] | None = None) -> Callable[[], object]:
    """这个函数接一次线，交回零件里的看图模型检查；`changes` 是设置页的改动。"""
    parts = assemble(changes)
    assert parts.vision_check is not None
    return parts.vision_check


def test_a_server_that_lists_the_vision_model_has_it(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """服务器清单里有 `qwen3-vl:8b` 时，检查的结果是有。
    检查问的模型名是默认的看图模型，依次请求了 `/api/version` 和 `/api/tags`。
    """
    server = FakeServer([json_response(200, {"version": "0.34.3"}), tags("qwen3-vl:8b")])
    asked = with_server(monkeypatch, server)

    assert checked(machine)() is VisionModelPresence.PRESENT
    (settings,) = asked
    assert settings.model == ModelSettings().vision_model
    assert [request.url.path for request in server.requests] == ["/api/version", "/api/tags"]


def test_a_server_that_lists_only_the_model_that_extracts_does_not_have_it(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """服务器清单里只有提取用的模型时，检查的结果是没有。"""
    server = FakeServer([json_response(200, {"version": "0.34.3"}), tags(ModelSettings().model)])
    with_server(monkeypatch, server)

    assert checked(machine)() is VisionModelPresence.MISSING


def test_the_vision_name_changed_on_the_page_is_the_one_asked_for(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """设置页把看图模型名改成 `invented-vision:3b`，检查问的就是这个名字，清单里有它，结果是有。"""
    server = FakeServer([json_response(200, {"version": "0.34.3"}), tags("invented-vision:3b")])
    asked = with_server(monkeypatch, server)

    assert checked(machine, {Variable.VISION_NAME: "invented-vision:3b"})() is (
        VisionModelPresence.PRESENT
    )
    assert asked[0].model == "invented-vision:3b"


def test_a_server_that_cannot_say_raises_its_error(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """服务器回 500 时，检查把模型错误原样抛出，种类是服务端出错，状态码 500。"""
    server = FakeServer([json_response(500, {"error": "invented trouble"})])
    with_server(monkeypatch, server)

    with pytest.raises(ModelError) as raised:
        checked(machine)()

    assert raised.value.kind is ModelErrorKind.SERVER_ERROR
    assert raised.value.status == 500


def test_asking_uses_the_real_ask_identity_by_default() -> None:
    """接线模块默认用的就是真的 `ask_identity`，没有被换掉。"""
    assert wiring.ask_identity is ask_identity
