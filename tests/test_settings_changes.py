"""这个文件测两件事：设置本身当数据看的说明，和在设置页上改设置。
`ABOUT` 为每个变量写了一次「它设什么、默认值为什么这样定」。
`apply_changes` 把改动放进读好的设置里，读法和检查与从环境读同一个变量完全一样。
空值用默认值，两把密钥都不收。没改的保持原样，也不会往环境里写回任何东西。这里的值都是编的。
它存在是防设置页改出来的结果，和环境变量读出来的结果不一致。
"""

from __future__ import annotations

import dataclasses
import os

import pytest

from ledger_hand.settings import (
    ABOUT,
    DEFAULT_TEMPERATURE,
    KEY_VARIABLES,
    ModelSettings,
    Secret,
    SettingsError,
    Variable,
    apply_changes,
    load_model_settings,
)

KEY = "sk-invented-page-0123456789"
CHANGEABLE = [variable for variable in Variable if variable not in KEY_VARIABLES]

# 一批有的合格、有的会被拒绝的文字，每个变量都试一遍。
SAMPLES = [
    "0",
    "0.3",
    "  0.3  ",
    "1",
    "45",
    "120.5",
    "1.0000000001",
    "-1",
    "abc",
    "1e3",
    "+2",
    "0.",
    "11",
    "9999999999",
    "qwen2.5:14b",
    "has space",
    "http://127.0.0.1:59999",
    "http://127.0.0.1:59999/",
    "https://model.invalid/v1",
    "http://user:secret@127.0.0.1:11434",
    "http://127.0.0.1:11434?x=1",
    "ftp://127.0.0.1",
    "http://127.0.0.1:0",
    "中文",
]


def outcome(read: object) -> object:
    """这个函数交回读一次的结果：读出的设置，或被拒绝时的错误文字。"""
    try:
        return read() if callable(read) else read
    except SettingsError as error:
        return ("refused", str(error))


# --- 设置当数据看 --------------------------------------------------


def test_every_variable_says_what_it_sets_and_why_its_default() -> None:
    """`ABOUT` 覆盖每个变量；每个变量的「设什么」和「默认值为什么」都不是空的，都以句号结尾。"""
    assert set(ABOUT) == set(Variable)
    for variable, about in ABOUT.items():
        assert about.sets.strip(), variable
        assert about.reason.strip(), variable
        assert about.sets.endswith("."), variable
        assert about.reason.endswith("."), variable


def test_each_variable_names_its_own_field_of_the_settings() -> None:
    """各个变量指的设置字段，合起来正好是 `ModelSettings` 的全部字段。

    没有两个变量指向同一个字段。
    """
    fields = [about.field for about in ABOUT.values()]

    assert sorted(fields) == sorted(field.name for field in dataclasses.fields(ModelSettings))
    assert len(set(fields)) == len(fields)


# 每个变量一个不是默认值的值。
NOT_THE_DEFAULT = {
    Variable.PLUG: "cloud",
    Variable.URL: "http://192.0.2.7:8080",
    Variable.NAME: "another-model",
    Variable.KEY: KEY,
    Variable.TEMPERATURE: "0.4",
    Variable.TOP_P: "0.5",
    Variable.MAX_REPLY_TOKENS: "7",
    Variable.CONTEXT_TOKENS: "7",
    Variable.TIMEOUT_SECONDS: "7",
    Variable.RETRIES: "7",
    Variable.RETRY_WAIT_SECONDS: "7",
    Variable.QUESTION_TEMPERATURE: "0.1",
    Variable.VISION_NAME: "invented-vision:3b",
    Variable.THINK: "on",
    Variable.SCREENSHOT_MAX_MB: "7",
    Variable.DEEPSEEK_KEY: KEY,
}


@pytest.mark.parametrize("variable", list(Variable))
def test_the_field_named_is_the_one_the_environment_sets(variable: Variable) -> None:
    """只设一个变量，设置里变了的字段正好只有一个，就是 `ABOUT` 里写的那个。"""
    loaded = load_model_settings({variable.value: NOT_THE_DEFAULT[variable]})

    changed = [
        field.name
        for field in dataclasses.fields(ModelSettings)
        if getattr(loaded, field.name) != getattr(ModelSettings(), field.name)
    ]
    assert changed == [ABOUT[variable].field]


# --- 改动的读法和从环境读一样 ----------------------------


@pytest.mark.parametrize("text", SAMPLES)
@pytest.mark.parametrize("variable", CHANGEABLE)
def test_a_change_is_read_and_checked_as_the_environment_is(variable: Variable, text: str) -> None:
    """对每个可改的变量和每个样例文字，用 `apply_changes` 改、和从环境读，结果相同。
    合格的得到相同的设置，被拒绝的得到相同的错误文字。
    """
    from_the_page = outcome(lambda: apply_changes(ModelSettings(), {variable: text}))
    from_the_environment = outcome(lambda: load_model_settings({variable.value: text}))

    assert from_the_page == from_the_environment


@pytest.mark.parametrize("variable", CHANGEABLE)
@pytest.mark.parametrize("blank", ["", "   ", "\t"])
def test_a_blank_change_takes_the_default(variable: Variable, blank: str) -> None:
    """把一个变量改成空字符串、几个空格或制表符，它回到默认值，别的字段保持原来的值。"""
    started = load_model_settings(
        {variable.value: text for variable, text in NOT_THE_DEFAULT.items()}
    )
    field = ABOUT[variable].field

    changed = apply_changes(started, {variable: blank})

    assert getattr(changed, field) == getattr(ModelSettings(), field)
    for other in dataclasses.fields(ModelSettings):
        if other.name != field:
            assert getattr(changed, other.name) == getattr(started, other.name)


def test_only_what_is_changed_changes_and_the_key_and_address_stay() -> None:
    """只改温度（0.4）时，只有温度变；原来的密钥和地址 `http://192.0.2.7:8080` 都留着。"""
    started = load_model_settings(
        {Variable.KEY.value: KEY, Variable.URL.value: "http://192.0.2.7:8080"}
    )

    changed = apply_changes(started, {Variable.TEMPERATURE: "0.4"})

    assert changed == dataclasses.replace(started, temperature=0.4)
    assert changed.api_key == Secret(KEY)
    assert changed.base_url == "http://192.0.2.7:8080"


def test_several_changes_are_put_in_together() -> None:
    """一次改三个变量，三个都生效：温度 0.2、重试次数 0，地址末尾的 `/` 去掉。"""
    changed = apply_changes(
        ModelSettings(),
        {
            Variable.TEMPERATURE: "0.2",
            Variable.URL: "http://127.0.0.1:59999/",
            Variable.RETRIES: "0",
        },
    )

    assert (changed.temperature, changed.base_url, changed.retries) == (
        0.2,
        "http://127.0.0.1:59999",
        0,
    )


def test_no_change_gives_the_same_settings() -> None:
    """一项都没改，得到的设置和原来的相等。"""
    started = load_model_settings({Variable.KEY.value: KEY})

    assert apply_changes(started, {}) == started


# --- 被拒绝的改动 ----------------------------------------------------------


@pytest.mark.parametrize(
    ("variable", "text", "rule"),
    [
        (Variable.TEMPERATURE, "-1", "no sign or exponent"),
        (Variable.TEMPERATURE, "abc", "is not a plain number"),
        (Variable.URL, "http://user:secret@127.0.0.1:11434", "may not hold a user name"),
        (Variable.TOP_P, "1.5", "at most 1"),
        (Variable.RETRIES, "11", "at most 10"),
        (Variable.TIMEOUT_SECONDS, "0", "above 0"),
    ],
)
def test_a_refused_change_names_the_variable_and_its_rule(
    variable: Variable, text: str, rule: str
) -> None:
    """被拒绝的改动，错误文字以变量名加冒号开头，并写明违反的规则。
    原来的设置不受影响。六组各违反一条规则。
    它们是温度带负号、温度不是数字、地址带用户名、top_p 超过 1、重试次数超上限、超时是 0。
    """
    started = ModelSettings()

    with pytest.raises(SettingsError) as refused:
        apply_changes(started, {variable: text})

    assert str(refused.value).startswith(f"{variable.value}: ")
    assert rule in str(refused.value)
    assert started == ModelSettings()


def test_one_refused_change_refuses_them_all() -> None:
    """一次改两项，其中温度写成 `warm` 不合格，整次改动都被拒绝，抛 `SettingsError`。"""
    with pytest.raises(SettingsError):
        apply_changes(ModelSettings(), {Variable.TOP_P: "0.5", Variable.TEMPERATURE: "warm"})


def test_the_key_cannot_be_changed_and_the_refusal_does_not_repeat_it() -> None:
    """想用 `apply_changes` 改密钥，抛 `SettingsError`，文字以密钥变量名开头，里面没有新密钥。"""
    started = load_model_settings({Variable.KEY.value: KEY})

    with pytest.raises(SettingsError) as refused:
        apply_changes(started, {Variable.KEY: "sk-invented-other-key"})

    message = str(refused.value)
    assert message.startswith(f"{Variable.KEY.value}: ")
    assert "sk-invented" not in message


@pytest.mark.parametrize("name", ["LEDGER_HAND_MODEL_TEMPERATURE", "temperature", None])
def test_a_name_that_is_not_a_variable_is_refused(name: object) -> None:
    """改动里的名字不是 `Variable`（文字形式的变量全名、`temperature`、`None`），
    抛 `SettingsError`，说明里有 `unknown setting`。
    """
    with pytest.raises(SettingsError) as refused:
        apply_changes(ModelSettings(), {name: "0.3"})  # type: ignore[dict-item]

    assert "unknown setting" in str(refused.value)


def test_a_value_that_is_not_text_is_refused() -> None:
    """温度的值给成小数 0.3 而不是文字，抛 `SettingsError`，文字以温度的变量名开头。"""
    with pytest.raises(SettingsError) as refused:
        apply_changes(ModelSettings(), {Variable.TEMPERATURE: 0.3})  # type: ignore[dict-item]

    assert str(refused.value).startswith(f"{Variable.TEMPERATURE.value}: ")


def test_settings_that_are_not_settings_are_a_mistake_of_the_caller() -> None:
    """第一个参数是普通字典而不是 `ModelSettings`，是调用方的错，抛 `TypeError`。"""
    with pytest.raises(TypeError):
        apply_changes({"temperature": 0.0}, {})  # type: ignore[arg-type]


# --- 什么也不往别处写 -----------------------------------------------


def test_a_change_writes_nothing_back_to_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """环境里温度是 0.6，把设置里的温度改成 0.1 之后，环境一点没变，再从环境读仍是 0.6。"""
    assert DEFAULT_TEMPERATURE != 0.6
    monkeypatch.setenv(Variable.TEMPERATURE.value, "0.6")
    before = dict(os.environ)

    changed = apply_changes(load_model_settings(), {Variable.TEMPERATURE: "0.1"})

    assert changed.temperature == 0.1
    assert dict(os.environ) == before
    assert load_model_settings().temperature == 0.6
