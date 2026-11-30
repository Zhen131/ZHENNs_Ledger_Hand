"""这个文件测选插头的那个设置：默认用本地，只有明说才用云端。
读设置时只检查插头变量自己的值，拼错的当场拒绝并点名。
地址和密钥配不配得上云服务，不在读设置时查，而在造插头时查。
所以插头设成云端、地址还是本机地址或没有密钥，读设置时不会报错。
光设地址或密钥，永远不会自动切到云端。这里的值都是编的。
"""

from __future__ import annotations

import pytest

from ledger_hand.settings import (
    ABOUT,
    DEFAULT_BASE_URL,
    DEFAULT_PLUG,
    ModelSettings,
    Plug,
    SettingsError,
    Variable,
    apply_changes,
    load_model_settings,
)

KEY = "sk-invented-plug-0123456789"


def test_the_plug_is_local_by_default() -> None:
    """什么都没设时，插头是本地；默认值常量、读出的设置、直接造的设置都是这样。"""
    assert DEFAULT_PLUG is Plug.LOCAL
    assert load_model_settings({}).plug is Plug.LOCAL
    assert ModelSettings().plug is Plug.LOCAL


def test_the_plugs_are_local_cloud_and_deepseek() -> None:
    """插头有三种，按顺序是 `local`、`cloud`、`deepseek`；插头变量名是 `LEDGER_HAND_MODEL_PLUG`。"""
    assert [plug.value for plug in Plug] == ["local", "cloud", "deepseek"]
    assert Variable.PLUG.value == "LEDGER_HAND_MODEL_PLUG"


@pytest.mark.parametrize(("text", "plug"), [("local", Plug.LOCAL), ("cloud", Plug.CLOUD)])
def test_each_plug_is_read_by_its_name(text: str, plug: Plug) -> None:
    """`local` 和 `cloud` 照名字读成对应的插头，前后有空格也行。"""
    assert load_model_settings({Variable.PLUG.value: text}).plug is plug
    assert load_model_settings({Variable.PLUG.value: f"  {text} "}).plug is plug


@pytest.mark.parametrize(
    "text", ["Cloud", "LOCAL", "remote", "openai", "ollama", "cloud,local", "1"]
)
def test_a_plug_misspelt_is_refused_by_name_when_the_settings_are_read(text: str) -> None:
    """插头写成 `Cloud`、`LOCAL`、`remote`、`openai`、`ollama`、`cloud,local`、`1` 都被拒绝。
    抛 `SettingsError`，文字以插头变量名开头，里面列出可选的插头。
    """
    with pytest.raises(SettingsError) as refused:
        load_model_settings({Variable.PLUG.value: text})

    message = str(refused.value)
    assert message.startswith(f"{Variable.PLUG.value}: ")
    assert "local or cloud" in message


@pytest.mark.parametrize(
    "environ",
    [
        {Variable.PLUG.value: "cloud"},
        {Variable.PLUG.value: "cloud", Variable.URL.value: "http://192.0.2.7:8080/v1"},
        {Variable.PLUG.value: "cloud", Variable.URL.value: "https://api.example.com/v1"},
    ],
    ids=["the local address", "http off this machine", "no key"],
)
def test_a_cloud_plug_that_does_not_fit_its_address_or_key_is_still_read(
    environ: dict[str, str],
) -> None:
    """插头设成 `cloud`，读设置时都不报错，插头读成云端。
    三组地址和密钥各不相同：地址是本机默认地址；
    地址是不在本机的 http 地址；地址是 https 地址但没有密钥。
    """
    loaded = load_model_settings(environ)

    assert loaded.plug is Plug.CLOUD


def test_an_address_or_a_key_alone_never_switches_to_the_cloud() -> None:
    """只设了云服务的地址和密钥、没设插头时，插头仍是本地。"""
    loaded = load_model_settings(
        {Variable.URL.value: "https://api.example.com/v1", Variable.KEY.value: KEY}
    )

    assert loaded.plug is Plug.LOCAL


def test_the_plug_can_be_changed_on_the_settings_page_as_the_environment_reads_it() -> None:
    """在设置页把插头改成 `cloud` 就是云端，地址不变；再改成空值，回到本地。"""
    changed = apply_changes(ModelSettings(), {Variable.PLUG: "cloud"})

    assert changed.plug is Plug.CLOUD
    assert changed.base_url == DEFAULT_BASE_URL
    assert apply_changes(changed, {Variable.PLUG: ""}).plug is Plug.LOCAL


def test_a_plug_built_in_code_must_be_a_plug() -> None:
    """在代码里造设置时，插头给成文字 `"cloud"` 而不是 `Plug`，抛 `SettingsError`。

    文字以插头变量名开头。
    """
    with pytest.raises(SettingsError) as refused:
        ModelSettings(plug="cloud")  # type: ignore[arg-type]

    assert str(refused.value).startswith(f"{Variable.PLUG.value}: ")


def test_the_plug_says_what_it_sets_and_why_its_default() -> None:
    """插头变量的说明（`ABOUT`）指向 `plug` 字段，「设什么」里提到云端和本地。
    默认值的理由里有 `nothing that is typed leaves it` 和 `only this does` 两句。
    """
    about = ABOUT[Variable.PLUG]

    assert about.field == "plug"
    assert "cloud" in about.sets and "local" in about.sets
    assert "nothing that is typed leaves it" in about.reason
    assert "only this does" in about.reason
