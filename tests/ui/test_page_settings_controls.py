"""Tests of the settings page's Model card and its controls, through the real wiring.

Each of the three service buttons switches the model service in one click
when the service can be used; switching brings the address and the model
back to that service's own defaults. A service that cannot be used yet
(DeepSeek without its key) stays chosen on the card, which says in
red-brown what is missing, while the line at the top still names the
service in use. A value the environment set outside a control's usual
choices is shown as it is, marked as changed, and opening the page changes
no setting. Every key below is invented; nothing reaches the network.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ledger_hand.settings import ModelSettings, Plug, Thinking, Variable, load_model_settings
from ledger_hand.ui.cloud_notice import ASSISTANT_NOTICE_KEY
from ledger_hand.ui.session import PARTS_KEY
from ledger_hand.ui.settings_form import NOTE_KEY, SERVICE_KEY, draft_key
from ledger_hand.ui.settings_model_card import PLUG_KEY, PROBLEM_KEY
from tests.fakes.routed_model import RoutedModel
from tests.ui.page_harness import (
    Builds,
    control,
    every_text,
    note,
    open_built,
    reset,
    set_setting,
    to_settings,
    unescaped,
)

DEEPSEEK_KEY = "sk-invented-controls-deepseek-0123456789"
GENERAL_KEY = "sk-invented-controls-general-0123456789"
ADDRESS = "https://api.example.com/v1"


def settings_now(page: AppTest) -> ModelSettings:
    settings = page.session_state[PARTS_KEY].settings
    assert isinstance(settings, ModelSettings)
    return settings


def status(page: AppTest) -> str:
    """The words of the line at the top of the Model card."""
    holder = page.container(key=PLUG_KEY)
    words = [unescaped(str(m.value)) for m in [*holder.markdown, *holder.caption]]
    return " ".join(words).replace("**", "")


def problem(page: AppTest) -> str:
    try:
        holder = page.container(key=PROBLEM_KEY)
    except KeyError:
        return ""
    return " ".join(unescaped(str(m.value)) for m in holder.markdown).replace("**", "")


@pytest.fixture
def both_keys(bare_machine: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(Variable.DEEPSEEK_KEY.value, DEEPSEEK_KEY)
    monkeypatch.setenv(Variable.KEY.value, GENERAL_KEY)
    return bare_machine


# --- the three service buttons ------------------------------------------------------------


def test_the_first_screen_has_the_model_card_and_three_service_buttons(bare_machine: Path) -> None:
    page = to_settings(open_built(Builds(RoutedModel())))

    service = page.segmented_control(key=SERVICE_KEY)
    assert service.options == ["This machine (Ollama)", "DeepSeek", "Other cloud service"]
    assert service.value is Plug.LOCAL
    assert "In use now: Ollama on this machine, model qwen2.5:7b." in status(page)
    assert [e.label for e in page.expander][-1] == "Every setting, its default and why"
    assert not [e for e in page.expander if e.proto.expanded]
    assert [b.key for b in page.button if b.key == "settings_apply"] == []


def test_each_service_button_switches_in_one_click_and_back(both_keys: Path) -> None:
    page = to_settings(open_built(Builds(RoutedModel())))

    page = set_setting(page, Variable.PLUG, "deepseek")
    on_deepseek = settings_now(page)
    deepseek_line = status(page)
    page = page.switch_page("assistant_page.py").run()
    (cloud_notice,) = page.container(key=ASSISTANT_NOTICE_KEY).warning
    page = to_settings(page)
    page = set_setting(page, Variable.PLUG, "cloud")
    page = page.text_input(key=draft_key(Variable.URL)).input(ADDRESS).run()
    on_cloud = settings_now(page)
    cloud_line = status(page)
    page = set_setting(page, Variable.PLUG, "local")

    assert (on_deepseek.plug, on_deepseek.model) == (Plug.DEEPSEEK, "deepseek-v4-pro")
    assert "In use now: DeepSeek, model deepseek-v4-pro." in deepseek_line
    assert str(cloud_notice.value).startswith("Model: DeepSeek (https://api.deepseek.com)")
    assert (on_cloud.plug, on_cloud.base_url) == (Plug.CLOUD, ADDRESS)
    assert "In use now: another cloud service" in cloud_line
    assert settings_now(page).plug is Plug.LOCAL
    assert "In use now: Ollama on this machine" in status(page)
    assert note(page, NOTE_KEY) == (
        "success",
        "Applied: Model service is now Ollama on this machine; Server address is now "
        "http://127.0.0.1:11434.",
    )
    assert DEEPSEEK_KEY not in every_text(page) and GENERAL_KEY not in every_text(page)
    assert not page.exception


def test_switching_service_brings_the_address_and_the_model_back_to_its_defaults(
    both_keys: Path,
) -> None:
    page = to_settings(open_built(Builds(RoutedModel())))
    page = set_setting(page, Variable.NAME, "gemma4:12b")
    assert settings_now(page).model == "gemma4:12b"

    page = set_setting(page, Variable.PLUG, "deepseek")
    assert settings_now(page).model == "deepseek-v4-pro"
    page = set_setting(page, Variable.NAME, "deepseek-flash")
    page = set_setting(page, Variable.PLUG, "local")

    assert (settings_now(page).base_url, settings_now(page).model) == (
        "http://127.0.0.1:11434",
        "qwen2.5:7b",
    )
    assert control(page, Variable.NAME).value == "qwen2.5:7b"


# --- a service that cannot be used yet ----------------------------------------------------


def test_deepseek_without_its_key_stays_chosen_and_says_what_is_missing(
    bare_machine: Path,
) -> None:
    builds = Builds(RoutedModel())
    page = to_settings(open_built(builds))

    page = set_setting(page, Variable.PLUG, "deepseek")

    assert not page.exception
    assert page.segmented_control(key=SERVICE_KEY).value is Plug.DEEPSEEK
    assert "DeepSeek needs its key" in problem(page)
    assert Variable.DEEPSEEK_KEY.value in problem(page)
    assert "Until then Ollama on this machine keeps answering." in problem(page)
    assert "In use now: Ollama on this machine" in status(page)
    assert settings_now(page) == ModelSettings()
    assert len(builds.built) == 1
    assert note(page, NOTE_KEY) == (
        "error",
        "Not applied: DeepSeek needs its key, and none is set. Ollama on this machine keeps "
        "answering.",
    )

    page = set_setting(page, Variable.PLUG, "local")

    assert problem(page) == ""
    assert page.segmented_control(key=SERVICE_KEY).value is Plug.LOCAL


def test_a_change_elsewhere_keeps_the_card_on_the_service_that_cannot_be_used(
    bare_machine: Path,
) -> None:
    page = set_setting(to_settings(open_built(Builds(RoutedModel()))), Variable.PLUG, "deepseek")

    page = set_setting(page, Variable.TEMPERATURE, "0.5")

    assert settings_now(page).temperature == 0.5
    assert settings_now(page).plug is Plug.LOCAL
    assert page.segmented_control(key=SERVICE_KEY).value is Plug.DEEPSEEK
    assert "DeepSeek needs its key" in problem(page)


def test_reset_goes_back_to_the_service_in_use_and_every_default(bare_machine: Path) -> None:
    page = to_settings(open_built(Builds(RoutedModel())))
    page = set_setting(page, Variable.THINK, "off")
    page = set_setting(page, Variable.MAX_REPLY_TOKENS, "2048")
    page = set_setting(page, Variable.PLUG, "deepseek")

    page = reset(page)

    assert settings_now(page) == ModelSettings()
    assert control(page, Variable.THINK).value is Thinking.MODEL
    assert control(page, Variable.MAX_REPLY_TOKENS).value == 1024
    assert page.segmented_control(key=SERVICE_KEY).value is Plug.LOCAL
    assert problem(page) == ""


# --- what the environment set, shown as it is ---------------------------------------------

ODD = {
    Variable.TEMPERATURE: "2.5",
    Variable.TOP_P: "0.01",
    Variable.MAX_REPLY_TOKENS: "3000",
    Variable.TIMEOUT_SECONDS: "0.5",
    Variable.NAME: "invented-model:1b",
    Variable.VISION_NAME: "invented-vision:2b",
    Variable.RETRY_WAIT_SECONDS: "0.25",
}


def test_values_outside_the_usual_choices_are_shown_as_they_are_and_nothing_changes(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for variable, text in ODD.items():
        monkeypatch.setenv(variable.value, text)
    builds = Builds(RoutedModel())

    page = to_settings(open_built(builds))
    page = page.run()

    assert not page.exception
    assert len(builds.built) == 1
    assert settings_now(page) == load_model_settings()
    assert control(page, Variable.TEMPERATURE).value == 2.5
    assert control(page, Variable.TOP_P).value == 0.01
    assert control(page, Variable.MAX_REPLY_TOKENS).value == 3000
    assert control(page, Variable.TIMEOUT_SECONDS).value == 0.5
    assert control(page, Variable.RETRY_WAIT_SECONDS).value == 0.25
    assert control(page, Variable.NAME).value == "invented-model:1b"
    assert control(page, Variable.VISION_NAME).value == "invented-vision:2b"
    for variable in ODD:
        assert control(page, variable).label.endswith(":yellow-badge[Changed]")
    assert note(page, NOTE_KEY) is None


def test_every_list_takes_a_name_that_is_not_in_it(bare_machine: Path) -> None:
    page = to_settings(open_built(Builds(RoutedModel())))

    for variable in (Variable.NAME, Variable.VISION_NAME):
        assert control(page, variable).proto.accept_new_options
