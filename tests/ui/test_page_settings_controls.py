"""这个文件测 Settings 页的 Model 卡和卡里的控件，走真的建零件流程。

卡上有三个服务按钮，服务能用时点一下就切过去。
地址和模型回到那个服务自己的默认值。
还用不了的服务（没有密钥的 DeepSeek）仍停在卡上，红棕色的框说缺什么，在用的服务照旧回答。
环境里设的值不在控件常见的选项里时，页面照原样显示并标上「Changed」。打开页面不改任何设置。
它存在是为了防切服务时带错地址和模型，或没密钥时悄悄切走。
密钥是假的，没有请求发到网上。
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
    """这个函数读出页面此刻在用的设置。"""
    settings = page.session_state[PARTS_KEY].settings
    assert isinstance(settings, ModelSettings)
    return settings


def status(page: AppTest) -> str:
    """这个函数读出 Model 卡最上面的状态：谁在回答、哪个模型、打的字去哪，连成一段字。"""
    holder = page.container(key=PLUG_KEY)
    words = [unescaped(str(m.value)) for m in [*holder.markdown, *holder.caption]]
    return " ".join(words).replace("**", "")


def problem(page: AppTest) -> str:
    """这个函数读出卡里「选了却用不了」的红棕色提示框的字，没有这个框就是空的。"""
    try:
        holder = page.container(key=PROBLEM_KEY)
    except KeyError:
        return ""
    return " ".join(unescaped(str(m.value)) for m in holder.markdown).replace("**", "")


@pytest.fixture
def both_keys(bare_machine: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """这个夹具给假机器设上 DeepSeek 和另一个云服务各一把假密钥，交回数据文件夹路径。"""
    monkeypatch.setenv(Variable.DEEPSEEK_KEY.value, DEEPSEEK_KEY)
    monkeypatch.setenv(Variable.KEY.value, GENERAL_KEY)
    return bare_machine


# --- 三个服务按钮 ---------------------------------------------------------------------


def test_the_first_screen_has_the_model_card_and_three_service_buttons(bare_machine: Path) -> None:
    """刚打开 Settings 页，Model 卡上有三个服务按钮，选中的是本机，折叠区都合着。
    按钮是「This machine (Ollama)」「DeepSeek」「Other cloud service」。
    状态写「In use now: Ollama on this machine, model qwen2.5:7b.」。
    """
    page = to_settings(open_built(Builds(RoutedModel())))

    service = page.segmented_control(key=SERVICE_KEY)
    assert service.options == ["This machine (Ollama)", "DeepSeek", "Other cloud service"]
    assert service.value is Plug.LOCAL
    assert "In use now: Ollama on this machine, model qwen2.5:7b." in status(page)
    assert [e.label for e in page.expander][-1] == "Every setting, its default and why"
    assert not [e for e in page.expander if e.proto.expanded]
    assert [b.key for b in page.button if b.key == "settings_apply"] == []


def test_each_service_button_switches_in_one_click_and_back(both_keys: Path) -> None:
    """环境里两把密钥都有时，依次点「DeepSeek」「Other cloud service」（填地址）、再点回本机。
    每次点一下就切过去，状态跟着变；切到 DeepSeek 那次还查了 Assistant 页顶上的提醒。
    页面上找不到这两把假密钥。
    """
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
    """本机选了 gemma4:12b，切到 DeepSeek 模型变成 deepseek-v4-pro；改选 deepseek-flash 再切回本机。

    地址和模型回到本机的默认值（`http://127.0.0.1:11434`、qwen2.5:7b），模型下拉框也显示它。
    """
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


# --- 还用不了的服务 -------------------------------------------------------------------


def test_deepseek_without_its_key_stays_chosen_and_says_what_is_missing(
    bare_machine: Path,
) -> None:
    """没有密钥时点「DeepSeek」，按钮停在 DeepSeek 上，红棕色的框说缺密钥，在用的仍是本机。

    设置没变、没重建零件，页头说「Not applied: …」。再点回本机，红棕色的框消失。
    """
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
    """DeepSeek 因缺密钥停在卡上时，再改 Temperature 为 0.5，这项改动照常生效。

    在用的仍是本机，卡还停在 DeepSeek 上，红棕色的框还在。
    """
    page = set_setting(to_settings(open_built(Builds(RoutedModel()))), Variable.PLUG, "deepseek")

    page = set_setting(page, Variable.TEMPERATURE, "0.5")

    assert settings_now(page).temperature == 0.5
    assert settings_now(page).plug is Plug.LOCAL
    assert page.segmented_control(key=SERVICE_KEY).value is Plug.DEEPSEEK
    assert "DeepSeek needs its key" in problem(page)


def test_reset_goes_back_to_the_service_in_use_and_every_default(bare_machine: Path) -> None:
    """改了 Thinking、Longest reply，又点了缺密钥的 DeepSeek，再点「Reset all」。

    设置全回默认，Thinking 回 `Thinking.MODEL`，Longest reply 回 1024，按钮回本机，红棕色框没了。
    """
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


# --- 环境里设的值，照原样显示 ---------------------------------------------------------

# 环境里设的七个值，都不在控件常见的选项或范围里。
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
    """环境里设了七个不在控件常见选项里的值，打开 Settings 页：每个控件照原样显示这个值。

    每个控件的名字后面都标「Changed」，设置和从环境读出的一样，没重建零件，页头没有提示。
    """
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
    """Model 和 Screenshot model 两个下拉框都允许填一个不在列表里的名字。"""
    page = to_settings(open_built(Builds(RoutedModel())))

    for variable in (Variable.NAME, Variable.VISION_NAME):
        assert control(page, variable).proto.accept_new_options
