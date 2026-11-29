"""这个文件画设置页最显眼的那张 Model 卡：谁在回答、换服务、和所选服务有关的设置。

卡片最上面一行状态，用颜色标：绿色是在本机，蓝色是送到云端。
状态写现在谁在回答、用哪个模型、打的字会不会离开这台机器，只写在用的那个。
下面三个点选按钮：本机（Ollama）、DeepSeek、别的云服务。
再下面只画和所选服务有关的东西：
本机是模型、要不要先想、地址（收在小折叠里）；别的云服务是地址和模型。
DeepSeek 是密钥那一块、模型和一句「会送到 DeepSeek」。
密钥那一块有三种状态、一个密码框和 Use this key，页面上贴过还有 Forget this key。
选了用不了的服务，卡片停在它上面，红棕色的框说缺什么，在用的那个照旧。

这个文件只画，改动怎么生效交给 ``settings_form``。
本机模型的选项取 docs/choosing-a-model.md 比较过的那几个（2026-11-29 定，W28 50A 第五节）。
"""

from __future__ import annotations

import streamlit as st

from ledger_hand.settings import (
    DEEPSEEK_MODEL,
    DEFAULT_MODEL,
    ModelSettings,
    Plug,
    TypedKey,
    Variable,
    key_in_use,
)
from ledger_hand.ui import session, settings_form
from ledger_hand.ui.notes import as_markdown
from ledger_hand.ui.setting_text import SERVICE_NAMES, plug_in_use
from ledger_hand.ui.settings_controls import address, choice, help_text, thinking
from ledger_hand.ui.settings_form import (
    FORGET_KEY_KEY,
    KEY_BOX_KEY,
    KEY_FORM_KEY,
    SERVICE_KEY,
    USE_KEY_KEY,
    draft_key,
)

CARD_KEY = "settings_model_card"
PLUG_KEY = "settings_plug"
PROBLEM_KEY = "settings_service_problem"
# DeepSeek 密钥那一块的 key，样式表靠它画底色和边框。
KEY_BLOCK_KEY = "settings_deepseek_key"
# DeepSeek 还用不了时，那个灰着的模型框的 key；和别的云服务的模型框分开。
DEEPSEEK_DRAFT_KEY = "draft_deepseek_name"
# 本机模型的选项：docs/choosing-a-model.md 在 2026-11-27 比较过的本机模型，默认的排第一。
LOCAL_MODELS = (
    DEFAULT_MODEL,
    "gemma4:12b",
    "qwen3.5:9b-q4_K_M",
    "qwen3:8b",
    "qwen3.5:4b-q4_K_M",
    "qwen2.5:14b",
)
# DeepSeek 的模型：它自己的模型清单里的两个（2026-11-27 读的）。
DEEPSEEK_MODELS = (DEEPSEEK_MODEL, "deepseek-flash")
# 三个服务按钮上的字和图标。
_BUTTONS = {
    Plug.LOCAL: ":material/computer: This machine (Ollama)",
    Plug.DEEPSEEK: ":material/cloud: DeepSeek",
    Plug.CLOUD: ":material/public: Other cloud service",
}


def draw(settings: ModelSettings) -> None:
    """这个函数画整张 Model 卡；``settings`` 是在用的设置。"""
    with st.container(border=True, key=CARD_KEY):
        st.subheader(":material/smart_toy: Model")
        status(settings)
        wanted = settings_form.wanted()
        session.put(SERVICE_KEY, settings.plug if wanted is None else wanted)
        st.segmented_control(
            "Who answers",
            options=list(_BUTTONS),
            format_func=lambda plug: _BUTTONS[plug],
            key=SERVICE_KEY,
            help=help_text(Variable.PLUG),
            on_change=settings_form.pick_service,
            width="stretch",
            wrap=True,
        )
        if wanted is not None:
            _not_usable(settings, wanted)
        elif settings.plug is Plug.LOCAL:
            _local(settings)
        elif settings.plug is Plug.DEEPSEEK:
            _deepseek(settings)
        else:
            _cloud(settings)


def status(settings: ModelSettings) -> None:
    """这个函数画状态行：谁在回答、哪个模型、打的字去哪；只说在用的那个，不说密钥本身。"""
    with st.container(key=PLUG_KEY):
        with st.container(horizontal=True, gap="small"):
            if settings.plug is Plug.LOCAL:
                st.badge("Stays on this machine", icon=":material/lock:", color="green")
            else:
                st.badge("Sent to the cloud", icon=":material/cloud_upload:", color="blue")
                _key_badge(settings)
        st.markdown(
            f"In use now: **{as_markdown(SERVICE_NAMES[settings.plug])}**, "
            f"model **{as_markdown(settings.model)}**."
        )
        st.caption(as_markdown(plug_in_use(settings)))


def _key_badge(settings: ModelSettings) -> None:
    # DeepSeek 的徽章说密钥从哪来；别的云服务只有环境里那把，照旧说有没有。
    if key_in_use(settings) is None:
        st.badge("No key", icon=":material/key_off:", color="red")
    elif settings.plug is Plug.DEEPSEEK:
        st.badge(key_words(settings), icon=":material/key:", color="green")
    else:
        st.badge("Key set", icon=":material/key:", color="green")


def _local(settings: ModelSettings) -> None:
    left, right = st.columns([1, 1], gap="medium")
    with left:
        choice(Variable.NAME, settings, LOCAL_MODELS, marked=DEFAULT_MODEL)
    with right:
        thinking(settings)
    with st.expander("Server address", icon=":material/lan:"):
        address(settings)
    st.caption(
        ":material/info: The models in the list were compared in docs/choosing-a-model.md. "
        "A model has to be pulled into Ollama before it can answer."
    )


def _deepseek(settings: ModelSettings) -> None:
    _key_block(settings)
    choice(Variable.NAME, settings, DEEPSEEK_MODELS, marked=DEEPSEEK_MODEL)
    st.caption(
        ":material/info: What you type, and what the assistant looks up in your ledger, "
        "is sent to DeepSeek."
    )


def _cloud(settings: ModelSettings) -> None:
    left, right = st.columns([3, 2], gap="medium")
    with left:
        address(settings)
    with right:
        choice(Variable.NAME, settings, ())
    st.caption(
        ":material/info: What you type, and what the assistant looks up in your ledger, "
        f"is sent to {as_markdown(settings.base_url)}."
    )


def _not_usable(settings: ModelSettings, wanted: Plug) -> None:
    """这个函数画选了但用不了的服务：红棕色的框说缺什么，在用的那个照旧回答。"""
    with st.container(key=PROBLEM_KEY):
        st.markdown(f":material/error: {as_markdown(_why_not(settings, wanted))}")
        st.markdown(f"Until then **{as_markdown(SERVICE_NAMES[settings.plug])}** keeps answering.")
    if wanted is Plug.CLOUD:
        _cloud_draft()
    elif wanted is Plug.DEEPSEEK:
        _key_block(settings)
        st.selectbox("Model", DEEPSEEK_MODELS, disabled=True, key=DEEPSEEK_DRAFT_KEY)


def _why_not(settings: ModelSettings, wanted: Plug) -> str:
    if wanted is Plug.DEEPSEEK and settings.deepseek_key is None:
        return (
            "DeepSeek needs its key, and none is set. Paste it below, or set "
            f"{Variable.DEEPSEEK_KEY.value} before you start the program."
        )
    refused = settings_form.refusal() or "This service cannot be used with these settings."
    return refused.removeprefix("Not applied: ").removesuffix(" The settings were not changed.")


def key_words(settings: ModelSettings) -> str:
    """这个函数用几个字说 DeepSeek 的密钥从哪来；绝不说密钥本身。

    举例：页面上贴的 → 答 "Key: typed on this page"；都没有 → 答 "Key needed"。
    两处都有时，用的是页面上贴的那把，所以说 typed on this page。
    """
    key = settings.deepseek_key
    if key is None:
        return "Key needed"
    if isinstance(key, TypedKey):
        return "Key: typed on this page"
    return "Key: set in the environment"


def _key_block(settings: ModelSettings) -> None:
    """这个函数画 DeepSeek 密钥那一块：状态、密码框和 Use this key，贴过还有 Forget this key。

    密码框放在表单里，点按钮之前浏览器什么都不发给程序。
    autocomplete 写 off，请浏览器别自动填、别存；浏览器听不听，程序管不了。
    """
    typed = isinstance(settings.deepseek_key, TypedKey)
    with st.container(key=KEY_BLOCK_KEY):
        with st.container(horizontal=True, gap="small", vertical_alignment="center"):
            if settings.deepseek_key is None:
                st.badge(key_words(settings), icon=":material/key_off:", color="red")
            else:
                st.badge(key_words(settings), icon=":material/key:", color="green")
            if typed:
                st.button(
                    "Forget this key",
                    key=FORGET_KEY_KEY,
                    icon=":material/delete:",
                    type="tertiary",
                    help="Drop the key typed on this page. DeepSeek then uses the key set "
                    f"in {Variable.DEEPSEEK_KEY.value}, or, with none, this machine answers.",
                    on_click=settings_form.forget_typed_key,
                )
        with (
            st.form(KEY_FORM_KEY, border=False, enter_to_submit=True),
            st.container(horizontal=True, gap="small", vertical_alignment="bottom"),
        ):
            st.text_input(
                "DeepSeek API key" if settings.deepseek_key is None else "Paste another key",
                key=KEY_BOX_KEY,
                type="password",
                autocomplete="off",
                placeholder="The key DeepSeek gave you",
                help=help_text(Variable.DEEPSEEK_KEY),
            )
            st.form_submit_button(
                "Use this key",
                key=USE_KEY_KEY,
                type="primary",
                icon=":material/key:",
                on_click=settings_form.use_typed_key,
            )
        st.caption(
            ":material/lock: Kept in this browser tab's memory only: never shown, never "
            "written to a file. Closing or refreshing the tab stops using it."
        )


def _cloud_draft() -> None:
    session.offer(draft_key(Variable.URL), "")
    session.offer(draft_key(Variable.NAME), "")
    left, right = st.columns([3, 2], gap="medium")
    with left:
        st.text_input(
            "Server address",
            key=draft_key(Variable.URL),
            placeholder="https://api.example.com/v1",
            help=help_text(Variable.URL),
            on_change=_try_cloud,
        )
    with right:
        st.text_input(
            "Model",
            key=draft_key(Variable.NAME),
            placeholder="The service's model name",
            help=help_text(Variable.NAME),
            on_change=_try_cloud,
        )
    st.caption(
        ":material/info: Another cloud service also needs a key, set in "
        f"{Variable.KEY.value} before the program starts."
    )


def _try_cloud() -> None:
    url = st.session_state.get(draft_key(Variable.URL))
    model = st.session_state.get(draft_key(Variable.NAME))
    settings_form.try_draft(
        Plug.CLOUD, url if isinstance(url, str) else "", model if isinstance(model, str) else ""
    )
