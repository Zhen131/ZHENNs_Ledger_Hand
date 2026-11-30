"""这个文件测在 Settings 页的 Model 卡上贴 DeepSeek 密钥：贴、用、忘、重置。

选了 DeepSeek 后，卡里有一个密码框和「Use this key」按钮，密钥只留在这个标签页的内存里。
合规矩的密钥一贴就切到 DeepSeek 并被用来发请求；不合规矩的被拒，只说规矩、不重复贴的字。
页面上贴的密钥比环境里的优先；「Forget this key」退回环境里那把，没有就退回本机。
「Reset all」也会丢掉它。
它存在是为了防密钥被回显、写进文件或带进别的标签页。
密钥都是假的，请求只发给假的传输层，没有发到网上。
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from ledger_hand import wiring
from ledger_hand.llm.connect import connect_model
from ledger_hand.ports import ModelPort
from ledger_hand.settings import (
    ModelSettings,
    Plug,
    TypedKey,
    Variable,
)
from ledger_hand.ui.cloud_notice import ASSISTANT_NOTICE_KEY
from ledger_hand.ui.session import PARTS_KEY
from ledger_hand.ui.settings_form import (
    FORGET_KEY_KEY,
    KEY_BOX_KEY,
    NOTE_KEY,
    SERVICE_KEY,
    USE_KEY_KEY,
    input_key,
)
from ledger_hand.ui.settings_model_card import KEY_BLOCK_KEY, PLUG_KEY, PROBLEM_KEY
from tests.fakes.routed_model import RoutedModel
from tests.llm.fake_server import mock_transport
from tests.ui.app_harness import APP_FILE, program_said, send
from tests.ui.assistant_harness import say_on_page
from tests.ui.page_harness import (
    Builds,
    every_text,
    note,
    open_built,
    reset,
    set_setting,
    to_record,
    to_settings,
    unescaped,
)

TYPED = "sk-invented-typed-on-page-0123456789qrst"
ENVIRONMENT = "sk-invented-environment-0123456789mnop"
PASSAGE = "Bought 0.02 BTC at 94,900 yesterday, fee 1 USDT"


def settings_now(page: AppTest) -> ModelSettings:
    """这个函数读出页面此刻在用的设置。"""
    settings = page.session_state[PARTS_KEY].settings
    assert isinstance(settings, ModelSettings)
    return settings


def key_block(page: AppTest) -> str:
    """这个函数读出 DeepSeek 密钥那一块的字（状态徽章），没有这一块就是空的。"""
    try:
        holder = page.container(key=KEY_BLOCK_KEY)
    except KeyError:
        return ""
    return " ".join(str(m.value) for m in holder.markdown)


def status(page: AppTest) -> str:
    """这个函数读出 Model 卡最上面的状态：谁在回答、哪个模型、密钥状态，连成一段字。"""
    holder = page.container(key=PLUG_KEY)
    words = [unescaped(str(m.value)) for m in [*holder.markdown, *holder.caption]]
    return " ".join(words).replace("**", "")


def problem(page: AppTest) -> str:
    """这个函数读出 Model 卡里「选了却用不了」的红棕色提示框的字，没有这个框就是空的。"""
    try:
        holder = page.container(key=PROBLEM_KEY)
    except KeyError:
        return ""
    return " ".join(unescaped(str(m.value)) for m in holder.markdown).replace("**", "")


def said_on_settings(page: AppTest) -> tuple[str, str]:
    """这个函数读出 Settings 页页头那条提示的语气和话；没有这条提示就让测试失败。"""
    found = note(page, NOTE_KEY)
    assert found is not None
    return found


def paste(page: AppTest, text: str) -> AppTest:
    """这个函数把 `text` 贴进密码框，再点「Use this key」。"""
    page.text_input(key=KEY_BOX_KEY).input(text)
    return page.button(key=USE_KEY_KEY).click().run()


def forget(page: AppTest) -> AppTest:
    """这个函数点一下「Forget this key」。"""
    return page.button(key=FORGET_KEY_KEY).click().run()


def on_deepseek(builds: Builds) -> AppTest:
    """这个函数打开 Settings 页，并在 Model 卡上点了「DeepSeek」。"""
    return set_setting(to_settings(open_built(builds)), Variable.PLUG, "deepseek")


def has_button(page: AppTest, key: str) -> bool:
    """这个函数看页面上有没有键为 `key` 的按钮。"""
    try:
        page.button(key=key)
    except KeyError:
        return False
    return True


# --- 还没有密钥 -----------------------------------------------------------------------


def test_with_no_key_deepseek_shows_key_needed_a_password_box_and_a_button(
    bare_machine: Path,
) -> None:
    """没有任何密钥时点「DeepSeek」：卡里出现红色的「Key needed」、空的密码框和「Use this key」。

    没有「Forget this key」，红棕色提示框说要贴密钥；在用的还是本机，设置没变。
    """
    builds = Builds(RoutedModel())
    page = on_deepseek(builds)

    assert not page.exception
    assert ":red-badge[:material/key_off: Key needed]" in key_block(page)
    box = page.text_input(key=KEY_BOX_KEY)
    assert box.proto.type == box.proto.PASSWORD
    assert box.proto.autocomplete == "off"
    assert box.value == ""
    assert page.button(key=USE_KEY_KEY).label == "Use this key"
    assert not has_button(page, FORGET_KEY_KEY)
    assert "Paste it below, or set DEEPSEEK_API_KEY" in problem(page)
    assert "In use now: Ollama on this machine" in status(page)
    assert settings_now(page) == ModelSettings()
    with pytest.raises(KeyError):
        page.text_input(key=input_key(Variable.DEEPSEEK_KEY))


# --- 贴上密钥，立刻切到 DeepSeek ------------------------------------------------------


def test_a_pasted_key_switches_to_deepseek_at_once(bare_machine: Path) -> None:
    """贴一把合规矩的密钥后，立刻改用 deepseek-v4-pro，密码框清空，页头说「Key taken: …」。

    卡里有绿色「Key: typed on this page」和「Forget this key」，Assistant 页的提醒有 DeepSeek 地址。
    """
    page = paste(on_deepseek(Builds(RoutedModel())), TYPED)

    assert not page.exception
    now = settings_now(page)
    assert now.plug is Plug.DEEPSEEK
    assert now.model == "deepseek-v4-pro"
    assert isinstance(now.deepseek_key, TypedKey)
    assert now.deepseek_key.reveal() == TYPED
    assert ":green-badge[:material/key: Key: typed on this page]" in key_block(page)
    assert page.text_input(key=KEY_BOX_KEY).value == ""
    assert "In use now: DeepSeek, model deepseek-v4-pro." in status(page)
    assert "Key: typed on this page." in status(page)
    assert problem(page) == ""
    assert page.segmented_control(key=SERVICE_KEY).value is Plug.DEEPSEEK
    assert said_on_settings(page) == (
        "success",
        "Key taken: DeepSeek now answers with deepseek-v4-pro, using the key typed on this "
        "page. It is kept for this browser tab only.",
    )
    assert has_button(page, FORGET_KEY_KEY)
    page = page.switch_page("assistant_page.py").run()
    (warning,) = page.container(key=ASSISTANT_NOTICE_KEY).warning
    assert "https://api.deepseek.com" in str(warning.value)


def test_spaces_around_a_pasted_key_are_dropped_as_in_the_environment(bare_machine: Path) -> None:
    """贴的密钥前面有空格、后面有制表符和空格时，用的密钥是去掉它们后的那把。"""
    page = paste(on_deepseek(Builds(RoutedModel())), f"  {TYPED}\t ")

    key = settings_now(page).deepseek_key
    assert key is not None and key.reveal() == TYPED


def test_the_pasted_key_stays_when_other_settings_change_and_services_switch(
    bare_machine: Path,
) -> None:
    """贴上密钥后把 Temperature 改成 0.3，再切到本机、又切回 DeepSeek，密钥还在。

    改 Temperature 时没有离开 DeepSeek，页面没报异常。
    """
    page = paste(on_deepseek(Builds(RoutedModel())), TYPED)

    page = set_setting(page, Variable.TEMPERATURE, "0.3")
    assert settings_now(page).temperature == 0.3
    assert settings_now(page).plug is Plug.DEEPSEEK
    page = set_setting(page, Variable.PLUG, "local")
    assert settings_now(page).plug is Plug.LOCAL
    page = set_setting(page, Variable.PLUG, "deepseek")

    now = settings_now(page)
    assert now.plug is Plug.DEEPSEEK
    assert now.deepseek_key is not None and now.deepseek_key.reveal() == TYPED
    assert not page.exception


def test_a_key_deepseek_cannot_use_yet_is_not_kept(bare_machine: Path) -> None:
    """先把 Thinking 设成 on（DeepSeek 不收这个设置）再贴密钥，红字说「The key was not kept」。

    页头那句话里没有贴的密钥；设置和原来一样，没有留下密钥，密码框清空。
    """
    builds = Builds(RoutedModel())
    page = set_setting(to_settings(open_built(builds)), Variable.THINK, "on")
    page = set_setting(page, Variable.PLUG, "deepseek")
    before = settings_now(page)

    page = paste(page, TYPED)

    tone, words = said_on_settings(page)
    assert tone == "error"
    assert "The key was not kept" in words
    assert TYPED not in words
    assert settings_now(page) == before
    assert settings_now(page).deepseek_key is None
    assert page.text_input(key=KEY_BOX_KEY).value == ""
    assert ":red-badge[:material/key_off: Key needed]" in key_block(page)


# --- 贴的密钥就是发出去的那把 ---------------------------------------------------------


Seen = list[str]


def recording_wiring(monkeypatch: pytest.MonkeyPatch, answer: Callable[[], httpx.Response]) -> Seen:
    """这个函数让建零件流程照常造模型，但请求发给假的传输层。

    每次请求头里带的密钥会被记下来。
    """
    seen: Seen = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["authorization"])
        return answer()

    def connect(settings: ModelSettings) -> ModelPort:
        return connect_model(settings, transport=mock_transport(respond), sleep=lambda _: None)

    monkeypatch.setattr(wiring, "connect_model", connect)
    return seen


def refused() -> httpx.Response:
    """这个函数造出一个假回答：服务器回 401，说密钥不对。"""
    return httpx.Response(401, json={"error": {"message": "Authentication Fails"}})


def real_settings_page() -> AppTest:
    """这个函数用真的建零件流程打开程序，再切到 Settings 页。"""
    page = AppTest.from_file(str(APP_FILE), default_timeout=30).run()
    return to_settings(page)


@pytest.fixture
def no_retries(bare_machine: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """这个夹具把重试次数设成 0，这样每次问模型只发一个请求，交回数据文件夹路径。"""
    monkeypatch.setenv(Variable.RETRIES.value, "0")
    return bare_machine


def test_the_pasted_key_is_the_one_sent_and_a_refusal_says_paste_it_again(
    no_retries: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """贴上密钥后在 Record 页发一段话，请求头里用的就是贴的那把，服务器回 401。

    Record 页和 Assistant 页的话都说「That key was pasted on the Settings page」，不让人去环境里查。
    """
    seen = recording_wiring(monkeypatch, refused)
    page = set_setting(real_settings_page(), Variable.PLUG, "deepseek")
    page = paste(page, TYPED)

    page = send(to_record(page), PASSAGE)

    assert seen == [f"Bearer {TYPED}"]
    (said,) = program_said(page)
    assert "That key was pasted on the Settings page: paste the right one there" in said
    assert "in the environment" not in said
    page = page.switch_page("assistant_page.py").run()
    page = say_on_page(page, "我现在持有哪些币？")
    assert seen[-1] == f"Bearer {TYPED}"
    assert "That key was pasted on the Settings page" in every_text(page)
    assert not page.exception


def test_the_pasted_key_beats_the_environments_and_forgetting_it_goes_back(
    no_retries: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里有一把密钥时贴的那把优先；点「Forget this key」后改用环境里那把。

    两次发话请求头里依次是贴的密钥、环境里的密钥，忘掉后仍用 DeepSeek。
    """
    monkeypatch.setenv(Variable.DEEPSEEK_KEY.value, ENVIRONMENT)
    seen = recording_wiring(monkeypatch, refused)
    page = set_setting(real_settings_page(), Variable.PLUG, "deepseek")
    assert ":green-badge[:material/key: Key: set in the environment]" in key_block(page)
    assert not has_button(page, FORGET_KEY_KEY)

    page = paste(page, TYPED)
    assert ":green-badge[:material/key: Key: typed on this page]" in key_block(page)
    page = send(to_record(page), PASSAGE)
    assert seen == [f"Bearer {TYPED}"]

    page = forget(to_settings(page))
    assert said_on_settings(page) == (
        "success",
        "Key forgotten: DeepSeek now uses the key set in DEEPSEEK_API_KEY.",
    )
    assert settings_now(page).plug is Plug.DEEPSEEK
    assert ":green-badge[:material/key: Key: set in the environment]" in key_block(page)
    page = send(to_record(page), PASSAGE)

    assert seen == [f"Bearer {TYPED}", f"Bearer {ENVIRONMENT}"]
    # 用的是环境里的密钥时，这句话照旧叫人去环境里查。
    assert "Check DEEPSEEK_API_KEY in the environment" in program_said(page)[-1]


# --- 另一个标签页、环境、磁盘 ----------------------------------------------------------


def test_another_tab_has_no_key_and_nothing_is_written(bare_machine: Path, tmp_path: Path) -> None:
    """一个标签页贴了密钥后，另开的标签页没有这把密钥，还是本机。

    贴的过程没改环境变量，临时文件夹里也没多出文件。
    """
    environment = dict(os.environ)
    files = sorted(tmp_path.rglob("*"))

    page = paste(on_deepseek(Builds(RoutedModel())), TYPED)
    assert settings_now(page).plug is Plug.DEEPSEEK
    another_tab = to_settings(open_built(Builds(RoutedModel())))

    assert settings_now(another_tab).deepseek_key is None
    assert settings_now(another_tab).plug is Plug.LOCAL
    assert TYPED not in every_text(another_tab)
    assert dict(os.environ) == environment
    assert sorted(tmp_path.rglob("*")) == files


# --- 不合规矩的密钥 --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pasted", "rule"),
    [
        ("sk-invented with-a-space-0123456789", "a key has no spaces inside"),
        ("sk-invented-" + "x" * 2040, "a key is at most 2048 characters"),
        ("sk-invented-密钥-0123456789", "a key is printable ASCII without spaces"),
    ],
    ids=["space inside", "too long", "not ASCII"],
)
def test_a_key_that_breaks_the_rule_is_refused_without_repeating_it(
    bare_machine: Path, pasted: str, rule: str
) -> None:
    """三种不合规矩的密钥各被拒一次：中间有空格；2052 个字符；含汉字。

    红字说「Not taken: DeepSeek key: …」加那条规矩，贴的字不在红字和页面上，设置不变。
    """
    builds = Builds(RoutedModel())
    page = on_deepseek(builds)

    page = paste(page, pasted)

    tone, words = said_on_settings(page)
    assert tone == "error"
    assert words.startswith("Not taken: DeepSeek key: ")
    assert rule in words
    assert words.endswith("Nothing was changed.")
    for piece in pasted.split():
        assert piece not in words
        assert piece not in every_text(page)
    assert page.text_input(key=KEY_BOX_KEY).value == ""
    assert settings_now(page) == ModelSettings()
    assert len(builds.built) == 1
    assert ":red-badge[:material/key_off: Key needed]" in key_block(page)


def test_pressing_the_button_with_nothing_pasted_changes_nothing(bare_machine: Path) -> None:
    """密码框里只有三个空格就点「Use this key」，页头说「No key typed」，设置不变。"""
    builds = Builds(RoutedModel())
    page = on_deepseek(builds)

    page = paste(page, "   ")

    tone, words = said_on_settings(page)
    assert tone == "info"
    assert words.startswith("No key typed")
    assert settings_now(page) == ModelSettings()
    assert len(builds.built) == 1


# --- 环境里没有密钥时忘掉它 ------------------------------------------------------------


def test_forgetting_the_key_goes_back_to_this_machine_and_says_why(bare_machine: Path) -> None:
    """环境里没有密钥时，点「Forget this key」就退回本机，页头说为什么。

    页头是「Key forgotten. DeepSeek has no other key, …」。卡上还选着 DeepSeek，显示「Key needed」。
    """
    page = paste(on_deepseek(Builds(RoutedModel())), TYPED)

    page = forget(page)

    assert not page.exception
    now = settings_now(page)
    assert now.plug is Plug.LOCAL
    assert now.deepseek_key is None
    assert said_on_settings(page) == (
        "success",
        "Key forgotten. DeepSeek has no other key, so Ollama on this machine answers again, "
        "with qwen2.5:7b.",
    )
    assert "In use now: Ollama on this machine" in status(page)
    assert page.segmented_control(key=SERVICE_KEY).value is Plug.DEEPSEEK
    assert ":red-badge[:material/key_off: Key needed]" in key_block(page)
    assert "DeepSeek needs its key" in problem(page)
    assert not has_button(page, FORGET_KEY_KEY)


def test_forgetting_keeps_the_other_changes(bare_machine: Path) -> None:
    """先把 Top-p 改成 0.5、贴上密钥，再点「Forget this key」，Top-p 还是 0.5，改回用本机。"""
    page = set_setting(to_settings(open_built(Builds(RoutedModel()))), Variable.TOP_P, "0.5")
    page = paste(set_setting(page, Variable.PLUG, "deepseek"), TYPED)

    page = forget(page)

    assert settings_now(page).top_p == 0.5
    assert settings_now(page).plug is Plug.LOCAL


# --- 「Reset all」也丢掉密钥 ----------------------------------------------------------


def test_reset_all_goes_back_to_this_machine_and_drops_the_key(bare_machine: Path) -> None:
    """贴上密钥后点「Reset all」，设置回到默认、密钥没了，页头说「Reset: …」。

    页面上找不到那把密钥；再点「DeepSeek」也切不过去，卡里又是「Key needed」。
    """
    page = paste(on_deepseek(Builds(RoutedModel())), TYPED)

    page = reset(page)

    now = settings_now(page)
    assert now == ModelSettings()
    assert now.deepseek_key is None
    tone, words = said_on_settings(page)
    assert tone == "success" and words.startswith("Reset: ")
    assert TYPED not in every_text(page)
    page = set_setting(page, Variable.PLUG, "deepseek")
    assert settings_now(page).plug is Plug.LOCAL
    assert ":red-badge[:material/key_off: Key needed]" in key_block(page)
