"""Tests of DeepSeek's key pasted on the settings page, through the real wiring.

With DeepSeek chosen on the Model card, a password box and a button take a
key for this browser tab. A key that keeps the rule switches to DeepSeek at
once and is the one sent; one that breaks it is turned down, naming the
rule without repeating what was pasted. The key lives in this tab only:
another tab has none, nothing is written and the environment is untouched.
A key pasted on the page beats the one in the environment; "Forget this
key" goes back to that one, or to the model on this machine when there is
none; "Reset all" drops it too. Every key below is invented; the requests
go to a fake transport and nothing reaches the network.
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
    settings = page.session_state[PARTS_KEY].settings
    assert isinstance(settings, ModelSettings)
    return settings


def key_block(page: AppTest) -> str:
    """The words of the key block on the DeepSeek card: its badge, and nothing typed."""
    try:
        holder = page.container(key=KEY_BLOCK_KEY)
    except KeyError:
        return ""
    return " ".join(str(m.value) for m in holder.markdown)


def status(page: AppTest) -> str:
    holder = page.container(key=PLUG_KEY)
    words = [unescaped(str(m.value)) for m in [*holder.markdown, *holder.caption]]
    return " ".join(words).replace("**", "")


def problem(page: AppTest) -> str:
    try:
        holder = page.container(key=PROBLEM_KEY)
    except KeyError:
        return ""
    return " ".join(unescaped(str(m.value)) for m in holder.markdown).replace("**", "")


def said_on_settings(page: AppTest) -> tuple[str, str]:
    found = note(page, NOTE_KEY)
    assert found is not None
    return found


def paste(page: AppTest, text: str) -> AppTest:
    """Paste ``text`` into the password box and press Use this key."""
    page.text_input(key=KEY_BOX_KEY).input(text)
    return page.button(key=USE_KEY_KEY).click().run()


def forget(page: AppTest) -> AppTest:
    return page.button(key=FORGET_KEY_KEY).click().run()


def on_deepseek(builds: Builds) -> AppTest:
    """The settings page with DeepSeek pressed on the Model card."""
    return set_setting(to_settings(open_built(builds)), Variable.PLUG, "deepseek")


def has_button(page: AppTest, key: str) -> bool:
    try:
        page.button(key=key)
    except KeyError:
        return False
    return True


# --- scenario 1: no key yet ---------------------------------------------------------------


def test_with_no_key_deepseek_shows_key_needed_a_password_box_and_a_button(
    bare_machine: Path,
) -> None:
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


# --- scenario 2: a key pasted switches to DeepSeek at once -------------------------------


def test_a_pasted_key_switches_to_deepseek_at_once(bare_machine: Path) -> None:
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
    page = paste(on_deepseek(Builds(RoutedModel())), f"  {TYPED}\t ")

    key = settings_now(page).deepseek_key
    assert key is not None and key.reveal() == TYPED


def test_the_pasted_key_stays_when_other_settings_change_and_services_switch(
    bare_machine: Path,
) -> None:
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


# --- scenarios 3 and 8: the key pasted is the one sent ------------------------------------


Seen = list[str]


def recording_wiring(monkeypatch: pytest.MonkeyPatch, answer: Callable[[], httpx.Response]) -> Seen:
    """The wiring module's plug, built for real but on a fake transport that notes each key."""
    seen: Seen = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["authorization"])
        return answer()

    def connect(settings: ModelSettings) -> ModelPort:
        return connect_model(settings, transport=mock_transport(respond), sleep=lambda _: None)

    monkeypatch.setattr(wiring, "connect_model", connect)
    return seen


def refused() -> httpx.Response:
    return httpx.Response(401, json={"error": {"message": "Authentication Fails"}})


def real_settings_page() -> AppTest:
    page = AppTest.from_file(str(APP_FILE), default_timeout=30).run()
    return to_settings(page)


@pytest.fixture
def no_retries(bare_machine: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(Variable.RETRIES.value, "0")
    return bare_machine


def test_the_pasted_key_is_the_one_sent_and_a_refusal_says_paste_it_again(
    no_retries: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    # With the environment's key, the sentence still says to check the environment.
    assert "Check DEEPSEEK_API_KEY in the environment" in program_said(page)[-1]


# --- scenario 5: another tab, the environment, the disk -----------------------------------


def test_another_tab_has_no_key_and_nothing_is_written(bare_machine: Path, tmp_path: Path) -> None:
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


# --- scenario 6: a key that breaks the rule ----------------------------------------------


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
    builds = Builds(RoutedModel())
    page = on_deepseek(builds)

    page = paste(page, "   ")

    tone, words = said_on_settings(page)
    assert tone == "info"
    assert words.startswith("No key typed")
    assert settings_now(page) == ModelSettings()
    assert len(builds.built) == 1


# --- scenario 7: forgetting the key with none in the environment --------------------------


def test_forgetting_the_key_goes_back_to_this_machine_and_says_why(bare_machine: Path) -> None:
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
    page = set_setting(to_settings(open_built(Builds(RoutedModel()))), Variable.TOP_P, "0.5")
    page = paste(set_setting(page, Variable.PLUG, "deepseek"), TYPED)

    page = forget(page)

    assert settings_now(page).top_p == 0.5
    assert settings_now(page).plug is Plug.LOCAL


# --- scenario 9: Reset all drops the key too ---------------------------------------------


def test_reset_all_goes_back_to_this_machine_and_drops_the_key(bare_machine: Path) -> None:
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
