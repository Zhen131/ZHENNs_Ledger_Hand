"""这个文件画设置页的 Screenshots 卡和默认收起的 Fine tuning 折叠区。

Screenshots 卡：读截图用哪个模型（下拉框），截图最大多少 MB（滑块）。
Fine tuning 分三组：回答风格（三个 temperature 类的滑块）、长度（两排档位）、
等待（超时、重试几次、重试前等多久）。
每个滑块的范围包住常用的值；环境变量设的值超出范围时，控件自己放宽（``settings_controls``）。

这个文件只摆控件，改动怎么生效交给 ``settings_form``。
滑块范围和档位是派活会话按常用值定的，规矩本身仍由 settings.py 查（2026-11-29，W28 50A 第四节）。
"""

from __future__ import annotations

import streamlit as st

from ledger_hand.settings import (
    DEFAULT_VISION_MODEL,
    MAX_RETRIES,
    MAX_SCREENSHOT_MB,
    ModelSettings,
    Variable,
)
from ledger_hand.ui.settings_controls import choice, slider, steps, whole_slider

SCREENSHOTS_KEY = "settings_screenshots_card"
TUNING_KEY = "settings_fine_tuning"
# 读截图的模型：两个本机能看图的模型，默认的排第一。
VISION_MODELS = (DEFAULT_VISION_MODEL, "qwen2.5vl:7b")
# 最长回复的档位，单位 token；1024 是默认值。
REPLY_STEPS = (256, 512, 1024, 2048, 4096, 8192)
# 一次读多少的档位，单位 token；16384 是默认值。
WINDOW_STEPS = (4096, 8192, 16384, 32768, 65536)


def screenshots(settings: ModelSettings) -> None:
    """这个函数画 Screenshots 卡：读截图的模型和截图上限。"""
    with st.container(border=True, key=SCREENSHOTS_KEY):
        st.subheader(":material/screenshot_monitor: Screenshots")
        left, right = st.columns([3, 2], gap="medium")
        with left:
            choice(Variable.VISION_NAME, settings, VISION_MODELS, marked=DEFAULT_VISION_MODEL)
        with right:
            whole_slider(Variable.SCREENSHOT_MAX_MB, settings, (1, MAX_SCREENSHOT_MB), unit=" MB")
        st.caption(
            ":material/info: A screenshot is read only by a model on this machine, so only "
            "while Ollama on this machine answers."
        )


def fine_tuning(settings: ModelSettings) -> None:
    """这个函数画 Fine tuning 折叠区，默认收起。"""
    with (
        st.container(key=TUNING_KEY),
        st.expander("Fine tuning", icon=":material/tune:"),
    ):
        st.caption("Change these only when you know why. Hover over ? for what each one does.")
        st.markdown("**:material/palette: Answer style**")
        first, second, third = st.columns(3, gap="medium")
        with first:
            slider(Variable.TEMPERATURE, settings, (0.0, 2.0), 0.05)
        with second:
            slider(Variable.TOP_P, settings, (0.05, 1.0), 0.05)
        with third:
            slider(Variable.QUESTION_TEMPERATURE, settings, (0.0, 2.0), 0.05)
        st.markdown("**:material/straighten: Length**")
        first, second = st.columns(2, gap="medium")
        with first:
            steps(Variable.MAX_REPLY_TOKENS, settings, REPLY_STEPS)
        with second:
            steps(Variable.CONTEXT_TOKENS, settings, WINDOW_STEPS)
        st.markdown("**:material/hourglass_top: Waiting**")
        first, second, third = st.columns(3, gap="medium")
        with first:
            slider(Variable.TIMEOUT_SECONDS, settings, (5.0, 600.0), 5.0, unit=" s")
        with second:
            whole_slider(Variable.RETRIES, settings, (0, MAX_RETRIES))
        with third:
            slider(Variable.RETRY_WAIT_SECONDS, settings, (0.0, 10.0), 0.5, unit=" s")
