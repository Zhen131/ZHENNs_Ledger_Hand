"""这个文件测「截图最大多少 MB」这个设置。
它从环境和从设置页读，读法一样。
收 1 到 `MAX_SCREENSHOT_MB` 的整数；空值用默认值；别的都拒绝并点名变量。
设置最高能要的上限，不超过 Streamlit 自己的上传上限。
这样介于两者之间的文件，是被程序自己的检查用自己的话拒绝，而不是被 Streamlit 拒绝。
这里的值都是编的。
"""

from __future__ import annotations

import pytest
from streamlit import config

from ledger_hand.settings import (
    ABOUT,
    DEFAULT_SCREENSHOT_MAX_MB,
    MAX_SCREENSHOT_MB,
    ModelSettings,
    SettingsError,
    Variable,
    apply_changes,
    load_model_settings,
)

LIMIT = Variable.SCREENSHOT_MAX_MB


def from_the_environment(text: str) -> object:
    """这个函数按环境变量的读法读 `text`，交回截图上限，或被拒绝时的错误文字。"""
    try:
        return load_model_settings({LIMIT.value: text}).screenshot_max_mb
    except SettingsError as error:
        return ("refused", str(error))


def from_the_page(text: str) -> object:
    """这个函数按设置页改动的读法读 `text`，交回截图上限，或被拒绝时的错误文字。"""
    try:
        return apply_changes(ModelSettings(), {LIMIT: text}).screenshot_max_mb
    except SettingsError as error:
        return ("refused", str(error))


@pytest.mark.parametrize(
    "text", ["1", "7", "200", " 35 ", "0", "201", "-3", "2.5", "abc", "1e2", "", "   "]
)
def test_the_environment_and_the_page_read_it_alike(text: str) -> None:
    """十二个样例文字，从环境读和从设置页读，结果都相同，被拒绝的错误文字也相同。
    样例有 1、7、200、带空格的 35，也有 0、201、负数、小数、字母、`1e2`、空值。
    """
    assert from_the_environment(text) == from_the_page(text)


@pytest.mark.parametrize("blank", ["", "   ", "\t"])
def test_a_blank_value_takes_the_default(blank: str) -> None:
    """空字符串、几个空格、制表符，从环境读和在设置页改，都回到默认值，哪怕原来设的是 7。"""
    started = load_model_settings({LIMIT.value: "7"})

    assert load_model_settings({LIMIT.value: blank}).screenshot_max_mb == DEFAULT_SCREENSHOT_MAX_MB
    assert apply_changes(started, {LIMIT: blank}).screenshot_max_mb == DEFAULT_SCREENSHOT_MAX_MB


def test_nothing_set_is_the_named_default() -> None:
    """什么都没设时，截图上限是那个有名字的默认值，而且默认值在 1 到上限之间。"""
    assert ModelSettings().screenshot_max_mb == DEFAULT_SCREENSHOT_MAX_MB
    assert load_model_settings({}).screenshot_max_mb == DEFAULT_SCREENSHOT_MAX_MB
    assert 1 <= DEFAULT_SCREENSHOT_MAX_MB <= MAX_SCREENSHOT_MB


@pytest.mark.parametrize("text", ["1", str(MAX_SCREENSHOT_MB)])
def test_the_lowest_and_the_highest_are_taken(text: str) -> None:
    """最低的 1 和最高的 `MAX_SCREENSHOT_MB` 都被收下。"""
    assert load_model_settings({LIMIT.value: text}).screenshot_max_mb == int(text)


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("0", "1 or more"),
        (str(MAX_SCREENSHOT_MB + 1), f"at most {MAX_SCREENSHOT_MB}"),
        ("2.5", "not a whole number"),
        ("abc", "not a whole number"),
        ("-3", "not a whole number"),
    ],
)
def test_a_value_out_of_range_or_not_whole_is_refused_naming_the_variable(
    text: str, rule: str
) -> None:
    """错误文字以变量名加冒号开头，并写明违反的规则。
    `0` 说要 1 或更多，比上限多 1 说至多上限，`2.5`、`abc`、`-3` 说不是整数。
    """
    with pytest.raises(SettingsError) as raised:
        load_model_settings({LIMIT.value: text})

    assert str(raised.value).startswith(f"{LIMIT.value}: ")
    assert rule in str(raised.value)


@pytest.mark.parametrize("value", [0, MAX_SCREENSHOT_MB + 1, 2.5, "20", True])
def test_settings_made_in_code_are_checked_too(value: object) -> None:
    """在代码里造设置时，截图上限是 0、比上限多 1、小数 2.5、文字 `"20"`、布尔值，
    都抛 `SettingsError`，文字里点名这个变量。
    """
    with pytest.raises(SettingsError) as raised:
        ModelSettings(screenshot_max_mb=value)  # type: ignore[arg-type]

    assert LIMIT.value in str(raised.value)


def test_it_says_what_it_sets_and_why_its_default() -> None:
    """这个变量的说明指向 `screenshot_max_mb` 字段。
    「设什么」里有 `1,048,576 bytes` 和上限数字，默认值的理由里提到手机（`phone`）。
    """
    about = ABOUT[LIMIT]

    assert about.field == "screenshot_max_mb"
    assert "1,048,576 bytes" in about.sets
    assert str(MAX_SCREENSHOT_MB) in about.sets
    assert "phone" in about.reason


def test_the_highest_limit_is_no_more_than_streamlits_own() -> None:
    """Streamlit 自己的上传上限（`server.maxUploadSize`）不小于 `MAX_SCREENSHOT_MB`。

    后者是设置最高能要的截图上限。
    """
    assert config.get_option("server.maxUploadSize") >= MAX_SCREENSHOT_MB
