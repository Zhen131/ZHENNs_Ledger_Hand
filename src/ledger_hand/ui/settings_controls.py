"""这个文件画设置页上的单个控件：滑块、档位、下拉框、点选按钮、地址框。

每个控件画之前，先把在用的值放进它的 key（``session.put``）。
所以被拒的改动在下一次画时自动回到在用的值，恢复默认后也跟着变。
环境变量里设的值不在选项里、或超出滑块范围时，把它加进选项、把范围放宽。
这样页面照实显示它，打开页面本身也不会改动任何设置。
每个控件旁边的问号写着它管什么、默认值、启动前用哪个环境变量设。
值不是所选服务的默认值时，标签后面带一个琥珀色的「Changed」。

这个文件只画，改动怎么生效交给 ``settings_form``。
为什么滑块的值要先四舍五入到 6 位：滑块会交来 0.30000000000000004 这种数。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import streamlit as st

from ledger_hand.settings import ABOUT, ModelSettings, Plug, Thinking, Variable, effective_settings
from ledger_hand.ui import session
from ledger_hand.ui.setting_text import LABELS, said, shown, written
from ledger_hand.ui.settings_form import changed_control, input_key

_DEFAULTS = ModelSettings()
# 「要不要先想」三个按钮上的字和图标。
_THINKING_BUTTONS = {
    Thinking.MODEL: ":material/auto_awesome: Model's default",
    Thinking.ON: ":material/psychology: Think first",
    Thinking.OFF: ":material/bolt: Don't think",
}


def label(variable: Variable, settings: ModelSettings) -> str:
    """这个函数给出控件的标签：人话的名字，值不是所选服务的默认值时后面带「Changed」。

    举例：用 DeepSeek 时模型是 deepseek-v4-pro → 不带；temperature 是 0.3 → 带。
    别的云服务没有默认的地址和模型，这两项不带。
    """
    name = LABELS[variable]
    if settings.plug is Plug.CLOUD and variable in (Variable.URL, Variable.NAME):
        return name
    defaults = effective_settings(replace(_DEFAULTS, plug=settings.plug))
    if shown(settings, variable) == shown(defaults, variable):
        return name
    return f"{name} :yellow-badge[Changed]"


def help_text(variable: Variable) -> str:
    """这个函数给出问号里的话：管什么、默认值、启动前用哪个环境变量设。"""
    return (
        f"{ABOUT[variable].sets}\n\nDefault: {said(_DEFAULTS, variable)}. "
        f"Before the program starts, it can be set with `{variable.value}`."
    )


def clean(value: object) -> str:
    """这个函数把控件交来的值写成设置认的文字，小数先四舍五入到 6 位。

    举例：滑块交来 0.30000000000000004 → 答 "0.3"；整数 45 → 答 "45"。
    """
    if isinstance(value, float):
        return written(round(value, 6))
    return written(value)


def slider(
    variable: Variable,
    settings: ModelSettings,
    span: tuple[float, float],
    step: float,
    *,
    unit: str = "",
) -> None:
    """这个函数画一个小数滑块，范围是 ``span``，在用的值超出范围就把范围放宽。"""
    value = float(getattr(settings, ABOUT[variable].field))
    low, high = min(span[0], value), max(span[1], value)
    places = max(_places(step), _places(value))
    _put(variable, value)
    st.slider(
        label(variable, settings),
        min_value=low,
        max_value=high,
        step=step,
        format=f"%.{places}f{unit}",
        key=input_key(variable),
        help=help_text(variable),
        on_change=changed_control,
        args=(variable, clean),
    )


def whole_slider(
    variable: Variable, settings: ModelSettings, span: tuple[int, int], *, unit: str = ""
) -> None:
    """这个函数画一个整数滑块，范围是 ``span``，在用的值超出范围就把范围放宽。"""
    value = int(getattr(settings, ABOUT[variable].field))
    _put(variable, value)
    st.slider(
        label(variable, settings),
        min_value=min(span[0], value),
        max_value=max(span[1], value),
        step=1,
        format=f"%d{unit}",
        key=input_key(variable),
        help=help_text(variable),
        on_change=changed_control,
        args=(variable, clean),
    )


def steps(variable: Variable, settings: ModelSettings, options: Sequence[int]) -> None:
    """这个函数画一排档位（select_slider），在用的值不在档位里就把它加进去。"""
    value = int(getattr(settings, ABOUT[variable].field))
    _put(variable, value)
    st.select_slider(
        label(variable, settings),
        options=sorted({*options, value}),
        format_func=lambda option: f"{option:,}",
        key=input_key(variable),
        help=help_text(variable),
        on_change=changed_control,
        args=(variable, clean),
    )


def choice(
    variable: Variable,
    settings: ModelSettings,
    options: Sequence[str],
    *,
    marked: str | None = None,
) -> None:
    """这个函数画一个下拉框，可以另打一个不在列表里的名字；在用的名字不在列表里就加进去。

    ``marked`` 是这个服务默认的那个名字，它后面写「default」。
    """
    value = str(getattr(settings, ABOUT[variable].field))
    _put(variable, value)
    st.selectbox(
        label(variable, settings),
        options=[*options, value] if value not in options else list(options),
        format_func=lambda option: f"{option}  ·  default" if option == marked else option,
        key=input_key(variable),
        help=f"{help_text(variable)} Type another name to use a model not in the list.",
        accept_new_options=True,
        on_change=changed_control,
        args=(variable, clean),
    )


def thinking(settings: ModelSettings) -> None:
    """这个函数画「要不要先想」的三个点选按钮。"""
    _put(Variable.THINK, settings.think)
    st.segmented_control(
        label(Variable.THINK, settings),
        options=list(_THINKING_BUTTONS),
        format_func=lambda option: _THINKING_BUTTONS[option],
        key=input_key(Variable.THINK),
        help=help_text(Variable.THINK),
        on_change=changed_control,
        args=(Variable.THINK, _thinking_text),
        wrap=True,
    )


def address(settings: ModelSettings) -> None:
    """这个函数画在用服务的地址框；地址只能打字，按回车或点开别处就生效。"""
    _put(Variable.URL, settings.base_url)
    st.text_input(
        label(Variable.URL, settings),
        key=input_key(Variable.URL),
        help=help_text(Variable.URL),
        on_change=changed_control,
        args=(Variable.URL, str),
    )


def _thinking_text(value: object) -> str:
    return value.value if isinstance(value, Thinking) else str(value)


def _put(variable: Variable, value: object) -> None:
    session.put(input_key(variable), value)


def _places(number: float) -> int:
    """这个函数数 ``number`` 写出来有几位小数，最少 0 位。举例：0.05 → 答 2。"""
    text = written(round(number, 6))
    return len(text.split(".")[1]) if "." in text else 0
