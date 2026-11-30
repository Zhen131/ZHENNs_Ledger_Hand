"""这个文件测两个和截图、思考有关的设置：看图的模型名，和 `think`。
`LEDGER_HAND_MODEL_THINK` 只收三个词（`on`、`off`、`model`），环境里和设置页上都能写。
空值用默认值，别的词拒绝并点名变量。
`LEDGER_HAND_MODEL_VISION_NAME` 是读截图的模型名，检查得和普通模型名一样。
两个在设置页上的读法，和从环境读完全一样。这里的模型名都是编的。
"""

from __future__ import annotations

import pytest

from ledger_hand.settings import (
    ABOUT,
    DEFAULT_THINK,
    DEFAULT_VISION_MODEL,
    ModelSettings,
    SettingsError,
    Thinking,
    Variable,
    apply_changes,
    load_model_settings,
)
from ledger_hand.ui.setting_text import shown, written


def test_the_three_thinking_settings_are_these_words() -> None:
    """思考设置有三个词，按顺序是 `on`、`off`、`model`，而且 `Thinking` 本身就是字符串。"""
    assert [thinking.value for thinking in Thinking] == ["on", "off", "model"]
    assert issubclass(Thinking, str)


def test_the_variables_are_named_as_the_others() -> None:
    """两个变量名和别的模型变量一样带前缀。

    它们是 `LEDGER_HAND_MODEL_THINK` 和 `LEDGER_HAND_MODEL_VISION_NAME`。
    """
    assert Variable.THINK.value == "LEDGER_HAND_MODEL_THINK"
    assert Variable.VISION_NAME.value == "LEDGER_HAND_MODEL_VISION_NAME"


def test_the_defaults_are_the_named_constants() -> None:
    """什么都没设时，思考和看图模型都是各自有名字的默认值；看图默认模型是 `qwen3-vl:8b`。
    思考的默认是 `model` 或 `off` 之一。
    """
    settings = load_model_settings({})

    assert settings.think is DEFAULT_THINK
    assert settings.vision_model == DEFAULT_VISION_MODEL
    assert DEFAULT_VISION_MODEL == "qwen3-vl:8b"
    assert DEFAULT_THINK in (Thinking.MODEL, Thinking.OFF)


@pytest.mark.parametrize("thinking", list(Thinking))
def test_each_thinking_word_is_read_from_the_environment(thinking: Thinking) -> None:
    """三个词从环境读，前后带空格也能读成对应的思考设置。"""
    assert load_model_settings({Variable.THINK.value: f" {thinking.value} "}).think is thinking


@pytest.mark.parametrize("thinking", list(Thinking))
def test_each_thinking_word_is_read_on_the_settings_page_as_the_environment_reads_it(
    thinking: Thinking,
) -> None:
    """三个词在设置页上改，读成对应的思考设置，整份设置和从环境读出的相等。"""
    changed = apply_changes(ModelSettings(), {Variable.THINK: thinking.value})

    assert changed.think is thinking
    assert changed == load_model_settings({Variable.THINK.value: thinking.value})


@pytest.mark.parametrize("blank", ["", "  ", "\t"])
def test_a_blank_thinking_setting_takes_the_default(blank: str) -> None:
    """空值从环境读、或在设置页上改（原来是 `on`），都回到思考的默认值。"""
    assert load_model_settings({Variable.THINK.value: blank}).think is DEFAULT_THINK
    on = ModelSettings(think=Thinking.ON)
    assert apply_changes(on, {Variable.THINK: blank}).think is DEFAULT_THINK


@pytest.mark.parametrize("text", ["true", "false", "ON", "Off", "yes", "1", "none", "default"])
def test_any_other_word_is_refused_naming_the_variable_and_the_words(text: str) -> None:
    """`true`、`false`、`ON`、`Off`、`yes`、`1`、`none`、`default` 都被拒绝。
    从环境读和在设置页改，错误文字完全相同。文字以变量名开头，带着那个词，并列出 `on, off, model`。
    """
    with pytest.raises(SettingsError) as from_environment:
        load_model_settings({Variable.THINK.value: text})
    with pytest.raises(SettingsError) as from_page:
        apply_changes(ModelSettings(), {Variable.THINK: text})

    said = str(from_environment.value)
    assert said == str(from_page.value)
    assert said.startswith("LEDGER_HAND_MODEL_THINK: ")
    assert repr(text) in said
    assert "on, off, model" in said


@pytest.mark.parametrize("value", ["on", True, None, 1])
def test_a_thinking_setting_built_in_code_must_be_a_thinking(value: object) -> None:
    """在代码里造设置时，思考给成文字 `"on"`、布尔值、`None`、数字，都抛 `SettingsError`。

    错误文字点名思考变量。
    """
    with pytest.raises(SettingsError, match="LEDGER_HAND_MODEL_THINK"):
        ModelSettings(think=value)  # type: ignore[arg-type]


def test_the_vision_model_is_read_from_the_environment_and_the_page_alike() -> None:
    """看图模型名 `invented-vl:2b` 从环境读（前后带空格）和在设置页改，得到相同的设置。
    普通模型名不受影响。
    """
    from_environment = load_model_settings({Variable.VISION_NAME.value: " invented-vl:2b "})
    from_page = apply_changes(ModelSettings(), {Variable.VISION_NAME: "invented-vl:2b"})

    assert from_environment.vision_model == "invented-vl:2b"
    assert from_page == from_environment
    assert from_environment.model == ModelSettings().model


def test_a_blank_vision_model_takes_the_default() -> None:
    """看图模型名改成空格、或环境里是空字符串，都回到默认的看图模型。"""
    other = ModelSettings(vision_model="invented-vl:2b")

    assert apply_changes(other, {Variable.VISION_NAME: " "}).vision_model == DEFAULT_VISION_MODEL
    assert load_model_settings({Variable.VISION_NAME.value: ""}).vision_model == (
        DEFAULT_VISION_MODEL
    )


@pytest.mark.parametrize("text", ["invented vl", "invented\tvl", "视觉"])
def test_a_vision_model_name_is_checked_as_the_model_name_is(text: str) -> None:
    """看图模型名带空格、带制表符、是中文，都被拒绝，错误文字以看图变量名开头。
    除去变量名，文字和普通模型名遇到同样的值时的错误一样。
    """
    with pytest.raises(SettingsError) as vision:
        load_model_settings({Variable.VISION_NAME.value: text})
    with pytest.raises(SettingsError) as name:
        load_model_settings({Variable.NAME.value: text})

    assert str(vision.value).startswith("LEDGER_HAND_MODEL_VISION_NAME: ")
    assert str(vision.value).removeprefix(Variable.VISION_NAME.value) == str(
        name.value
    ).removeprefix(Variable.NAME.value)


def test_both_say_what_they_set_and_why_their_default() -> None:
    """两个变量的说明各指向 `think` 和 `vision_model` 字段。
    思考的「设什么」里有三个词、`cloud plug never sends it` 和 `400`。
    看图的里面有 `local plug only` 和普通模型名变量。
    """
    assert ABOUT[Variable.THINK].field == "think"
    assert ABOUT[Variable.VISION_NAME].field == "vision_model"
    sets = ABOUT[Variable.THINK].sets
    for word in ("on", "off", "model", "cloud plug never sends it", "400"):
        assert word in sets
    assert "local plug only" in ABOUT[Variable.VISION_NAME].sets
    assert Variable.NAME.value in ABOUT[Variable.VISION_NAME].sets


@pytest.mark.parametrize("thinking", list(Thinking))
def test_the_settings_page_writes_each_thinking_setting_as_it_is_typed(thinking: Thinking) -> None:
    """设置页把思考设置写成输入时的词；看图模型显示默认的看图模型。"""
    settings = ModelSettings(think=thinking)

    assert written(thinking) == thinking.value
    assert shown(settings, Variable.THINK) == thinking.value
    assert shown(settings, Variable.VISION_NAME) == DEFAULT_VISION_MODEL
