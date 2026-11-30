"""这个文件是 Export、Settings 页、失败提示和提醒这几块界面测试共用的帮手。

它给两种假装打开页面的办法，时钟和时区都固定。
`open_with` 放进测试自己造的零件，可以指定设置和数据文件夹，让 Export 有地方写文件。
`open_built` 放进一个 `Builds`，让页面走真的建零件流程，再换成 `PlugLikeModel`。
这样能看到 Settings 页上的改动传到了模型。
另有几个读页面的小函数，读 Settings 页的表、提示、Export 旁边的警告和页面上的全部文字。
控件只靠键找。Settings 页的控件一动就生效，所以 `set_setting` 改设置，`apply` 只是把页面原样交回。
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from streamlit.testing.v1 import AppTest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.flows.recording import tuning_from
from ledger_hand.llm.ollama import parameters_from
from ledger_hand.ports import JsonSchema, Message, ModelParameters, ModelReply, StoragePort
from ledger_hand.settings import DataPlaces, ModelSettings, Plug, Secret, Thinking, Variable
from ledger_hand.ui.export_panel import RESULT_KEY, WARNING_KEY
from ledger_hand.ui.session import BUILDER_KEY, PARTS_KEY
from ledger_hand.ui.settings_form import RESET_KEY, input_key
from ledger_hand.ui.settings_page import TABLE_KEY
from ledger_hand.wiring import Parts, assemble
from tests.fakes.routed_model import RoutedModel
from tests.ui.app_harness import APP_FILE, NOW, ZONE


class PlugLikeModel:
    """这个类是照剧本回答的假模型。

    它记下每次调用该用的参数：没给参数时，记 `settings` 对应插头的默认参数。
    回答时把原样的参数交给剧本 `routed`。
    """

    def __init__(self, settings: ModelSettings, routed: RoutedModel) -> None:
        self.settings = settings
        self.routed = routed
        self.used: list[ModelParameters] = []

    def chat(
        self,
        messages: Sequence[Message],
        *,
        reply_schema: JsonSchema | None = None,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        """这个方法记下这次调用该用的参数（没给就记设置的默认参数），再照剧本回一句。"""
        chosen = parameters_from(self.settings) if parameters is None else parameters
        self.used.append(chosen)
        return self.routed.chat(messages, reply_schema=reply_schema, parameters=parameters)


class Builds:
    """这个类是页面要零件时用的建造办法：先走真的建零件流程，再把模型换成 `PlugLikeModel`。

    建出过的每一套零件都存在 `built` 里，它们的模型都照同一份剧本 `routed` 回答。
    给了 `book` 就换掉建零件流程原本给的小账（手自己存在本机的那份买卖记录）。
    `deepseek_key` 是在 Settings 页上贴的密钥，照页面的做法交给建零件流程。
    """

    def __init__(self, routed: RoutedModel, *, book: StoragePort | None = None) -> None:
        self.routed = routed
        self.book = book
        self.built: list[Parts] = []

    def __call__(
        self, changes: Mapping[Variable, str], *, deepseek_key: Secret | None = None
    ) -> Parts:
        parts = assemble(changes, deepseek_key=deepseek_key)
        model = PlugLikeModel(parts.settings, self.routed)
        built = dataclasses.replace(
            parts,
            model=model,
            clock=lambda: NOW,
            zone=ZONE,
            book=parts.book if self.book is None else self.book,
        )
        self.built.append(built)
        return built

    @property
    def models(self) -> list[PlugLikeModel]:
        """这个属性交回建出过的零件里的 `PlugLikeModel`，按建的先后。"""
        return [parts.model for parts in self.built if isinstance(parts.model, PlugLikeModel)]


def open_with(
    model: object,
    book: StoragePort,
    data: Path,
    *,
    settings: ModelSettings | None = None,
    clock: Callable[[], datetime] = lambda: NOW,
) -> AppTest:
    """这个函数造出一个打开过的页面：用测试造的零件，停在 Record 页。

    数据文件夹是 `data`，这里不建它。
    """
    chosen = ModelSettings() if settings is None else settings
    page = AppTest.from_file(str(APP_FILE), default_timeout=30)
    page.session_state[PARTS_KEY] = Parts(
        model=model,  # type: ignore[arg-type]
        tuning=tuning_from(chosen),
        book=book,
        assets=BUILT_IN_ASSETS,
        clock=clock,
        zone=ZONE,
        settings=chosen,
        places=DataPlaces(data),
    )
    return page.run().switch_page("record_page.py").run()


def open_built(builds: Builds) -> AppTest:
    """这个函数造出一个打开过的页面：页面自己用 `builds` 建零件，停在 Record 页。"""
    page = AppTest.from_file(str(APP_FILE), default_timeout=30)
    page.session_state[BUILDER_KEY] = builds
    return page.run().switch_page("record_page.py").run()


def to_settings(page: AppTest) -> AppTest:
    """这个函数把页面切到 Settings 页。"""
    return page.switch_page("settings_page.py").run()


def to_record(page: AppTest) -> AppTest:
    """这个函数把页面切到 Record 页。"""
    return page.switch_page("record_page.py").run()


# Settings 页上会画的控件种类，用测试运行器给它们起的名字。
_KINDS = ("segmented_control", "selectbox", "slider", "select_slider", "text_input")


def control(page: AppTest, variable: Variable) -> Any:
    """这个函数找出 Settings 页上为 `variable` 画的那个控件，不管它是哪种。"""
    for kind in _KINDS:
        try:
            return getattr(page, kind)(key=input_key(variable))
        except KeyError:
            continue
    raise KeyError(f"no control for {variable.value} on the page")


def set_setting(page: AppTest, variable: Variable, text: str) -> AppTest:
    """这个函数把 `variable` 的控件设成 `text` 说的值，改动马上生效。

    服务和思考的点选按钮取名字对得上的那一项，滑块和一排档位取数字。
    下拉框取列表里的名字，地址输入框取这段文字。
    """
    found = control(page, variable)
    kind = type(found).__name__
    if variable is Variable.PLUG:
        return found.set_value(Plug(text)).run()
    if variable is Variable.THINK:
        return found.set_value(Thinking(text)).run()
    if kind == "TextInput":
        return found.input(text).run()
    if kind in ("Slider", "SelectSlider"):
        return found.set_value(type(found.value)(text)).run()
    return found.set_value(text).run()


def apply(page: AppTest) -> AppTest:
    """这个函数把页面原样交回，因为每次改动在改的时候就已经生效了。"""
    return page


def reset(page: AppTest) -> AppTest:
    """这个函数点一下 Settings 页上的重置按钮，交回重跑后的页面。"""
    return page.button(key=RESET_KEY).click().run()


def settings_rows(page: AppTest) -> list[dict[str, str]]:
    """这个函数读出 Settings 页那张表的每一行，每个格子都转成文字。"""
    frame = page.container(key=TABLE_KEY).table[0].value
    return [
        {str(name): str(value) for name, value in row.items()}
        for row in frame.to_dict(orient="records")
    ]


def note(page: AppTest, key: str = RESULT_KEY) -> tuple[str, str] | None:
    """这个函数读出键为 `key` 的那块区域里的提示：语气和写出来的话。

    语气是 success、info、error 之一；没有这块区域就交回 `None`。
    """
    try:
        holder = page.container(key=key)
    except KeyError:
        return None
    found = [
        (tone, str(element.value))
        for tone in ("success", "info", "error")
        for element in getattr(holder, tone)
    ]
    ((tone, value),) = found
    return tone, unescaped(value)


def _elements(node: object) -> list[object]:
    found = [node]
    for child in getattr(node, "children", {}).values():
        found += _elements(child)
    return found


def unescaped(markdown: str) -> str:
    """这个函数把一条提示的 Markdown 还原成页面上读到的话：去掉转义的反斜杠，硬换行变回换行。"""
    return re.sub(r"\\(.)", r"\1", markdown).replace("  \n", "\n")


def warning(page: AppTest) -> str:
    """这个函数读出 Export 旁边一直显示的那段警告。"""
    (shown,) = page.container(key=WARNING_KEY).markdown
    return str(shown.value)


def every_text(page: AppTest) -> str:
    """这个函数读出页面画出的全部文字，包括主区域和侧边栏，也包括表格里的格子。"""
    pieces: list[str] = []
    for node in [*_elements(page.main), *_elements(page.sidebar)]:
        proto = getattr(node, "proto", None)
        if proto is not None:
            pieces.append(str(proto))
        if type(node).__name__ in ("Dataframe", "Table"):
            pieces.append(node.value.to_csv())  # type: ignore[attr-defined]
    return "\n".join(pieces)
