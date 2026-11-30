"""这个文件测 DeepSeek 插头的设置：一个开关、自己的一把密钥、固定的地址。
光设 DeepSeek 的密钥不会切过去，要插头设成 `deepseek`。地址和模型名留着默认值时，由程序填上。
换了别的地址，在造插头时被拒绝，错误点名地址变量。
读设置时 DeepSeek 密钥从 `DEEPSEEK_API_KEY` 读；改设置的 `apply_changes` 两把密钥都不收。
把密钥贴进设置页密码框的那条路不在这里测。这里的值都是编的。
它存在是防 DeepSeek 的密钥或地址配错，把别的服务的密钥发到 DeepSeek，或把它发到别处。
"""

from __future__ import annotations

import pytest

from ledger_hand.llm.connect import check_plug
from ledger_hand.settings import (
    DEEPSEEK_ADDRESS,
    DEEPSEEK_MODEL,
    SERVICES,
    ModelSettings,
    Plug,
    ReplyFormat,
    Secret,
    SettingsError,
    Variable,
    apply_changes,
    effective_settings,
    every_key,
    key_in_use,
    key_variable,
    load_model_settings,
)

KEY = "sk-invented-deepseek-settings-0123456789"
GENERAL = "sk-invented-general-settings-0123456789"


def deepseek(**more: str) -> ModelSettings:
    """这个函数读出插头设成 `deepseek` 的设置，`more` 里的变量一起设上。"""
    return load_model_settings({Variable.PLUG.value: "deepseek", **more})


def test_the_service_row_holds_what_is_fixed() -> None:
    """DeepSeek 那一行写死了：地址 `https://api.deepseek.com`、模型 `deepseek-v4-pro`、
    密钥变量是 `DEEPSEEK_API_KEY`、要 JSON 对象、请求里加思考关闭；而且服务表里只有它一行。
    """
    service = SERVICES[Plug.DEEPSEEK]

    assert (service.address, service.model) == ("https://api.deepseek.com", "deepseek-v4-pro")
    assert service.key is Variable.DEEPSEEK_KEY
    assert service.reply_format is ReplyFormat.JSON_OBJECT
    assert service.fields == {"thinking": {"type": "disabled"}}
    assert set(SERVICES) == {Plug.DEEPSEEK}


def test_only_the_plug_switches_to_deepseek() -> None:
    """只设了 DeepSeek 的密钥、没设插头时，插头仍是本地，生效的设置不变，要发的密钥是没有。"""
    read = load_model_settings({Variable.DEEPSEEK_KEY.value: KEY})

    assert read.plug is Plug.LOCAL
    assert effective_settings(read) == read
    assert key_in_use(read) is None


def test_the_address_and_the_model_are_filled_in_once() -> None:
    """插头设成 `deepseek`、地址和模型留着默认值时，生效的设置填上 DeepSeek 的地址和模型。
    再算一次结果不变，造插头前的检查也通过。
    """
    read = deepseek(**{Variable.DEEPSEEK_KEY.value: KEY})

    settings = effective_settings(read)

    assert (settings.base_url, settings.model) == (DEEPSEEK_ADDRESS, DEEPSEEK_MODEL)
    assert effective_settings(settings) == settings
    check_plug(settings)


def test_a_model_named_is_kept() -> None:
    """模型名另设成 `deepseek-flash` 时，生效的设置保留它，不换回默认模型。"""
    read = deepseek(**{Variable.DEEPSEEK_KEY.value: KEY, Variable.NAME.value: "deepseek-flash"})

    assert effective_settings(read).model == "deepseek-flash"


def test_each_plug_sends_its_own_key_and_both_are_hidden() -> None:
    """两把密钥都设着时，DeepSeek 插头发的是 DeepSeek 那把，换成云端插头发的是通用那把。
    设置里的两把密钥都能列出来，设置的 `repr` 里两把都看不到。
    """
    read = deepseek(**{Variable.DEEPSEEK_KEY.value: KEY, Variable.KEY.value: GENERAL})

    assert key_in_use(read) == Secret(KEY)
    assert key_variable(read) is Variable.DEEPSEEK_KEY
    cloud = apply_changes(read, {Variable.PLUG: "cloud"})
    assert key_in_use(cloud) == Secret(GENERAL)
    assert key_variable(cloud) is Variable.KEY
    assert set(every_key(read)) == {Secret(KEY), Secret(GENERAL)}
    assert KEY not in repr(read) and GENERAL not in repr(read)


# --- 换了别的地址 ---------------------------------------------------------


def test_another_address_is_refused_where_the_plug_is_built_naming_the_address() -> None:
    """地址设成 `https://api.example.com/v1` 时，造插头前的检查抛 `SettingsError`。
    文字以地址变量名开头，里面有 DeepSeek 的固定地址，并提示把插头改成 `cloud`。
    """
    read = deepseek(
        **{Variable.DEEPSEEK_KEY.value: KEY, Variable.URL.value: "https://api.example.com/v1"}
    )
    settings = effective_settings(read)

    with pytest.raises(SettingsError) as caught:
        check_plug(settings)

    said = str(caught.value)
    assert said.startswith(f"{Variable.URL.value}: ")
    assert "https://api.deepseek.com" in said
    assert f"{Variable.PLUG.value} to cloud" in said


def test_deepseeks_own_address_written_out_is_taken() -> None:
    """地址明写成 DeepSeek 自己的地址时，检查通过。"""
    read = deepseek(**{Variable.DEEPSEEK_KEY.value: KEY, Variable.URL.value: DEEPSEEK_ADDRESS})

    check_plug(effective_settings(read))


# --- 没有密钥 ---------------------------------------------------------------------


def test_without_its_key_it_is_refused_naming_its_key_even_with_the_general_one() -> None:
    """只设了通用密钥、没设 DeepSeek 自己的密钥时，检查抛 `SettingsError`，点名 `DEEPSEEK_API_KEY`。
    错误文字里没有那把通用密钥。
    """
    read = deepseek(**{Variable.KEY.value: GENERAL})

    with pytest.raises(SettingsError) as caught:
        check_plug(effective_settings(read))

    assert str(caught.value).startswith(f"{Variable.DEEPSEEK_KEY.value}: ")
    assert GENERAL not in str(caught.value)


# --- 两把密钥都不能当作一项设置用 `apply_changes` 改 ----------------------


@pytest.mark.parametrize("variable", [Variable.DEEPSEEK_KEY, Variable.KEY])
def test_neither_key_can_be_changed_on_the_page(variable: Variable) -> None:
    """想通过 `apply_changes` 改 DeepSeek 密钥或通用密钥，都抛 `SettingsError`。
    文字以「变量名: the key is set in the environment」开头，里面没有密钥，原来的设置不变。
    """
    read = load_model_settings({})

    with pytest.raises(SettingsError) as caught:
        apply_changes(read, {Variable.PLUG: "deepseek", variable: KEY})

    assert str(caught.value).startswith(f"{variable.value}: the key is set in the environment")
    assert KEY not in str(caught.value)
    assert read == load_model_settings({})


def test_a_key_that_is_not_printable_is_refused_without_repeating_it() -> None:
    """DeepSeek 密钥里有空格时，抛 `SettingsError`，不重复密钥。

    文字以 DeepSeek 密钥的变量名开头。
    """
    with pytest.raises(SettingsError) as caught:
        load_model_settings({Variable.DEEPSEEK_KEY.value: "sk invented with spaces"})

    assert str(caught.value).startswith(f"{Variable.DEEPSEEK_KEY.value}: ")
    assert "invented" not in str(caught.value)
