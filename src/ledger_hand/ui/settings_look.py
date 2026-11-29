"""这个文件是设置页唯一的一小段样式表：卡片的底色、边框、阴影、密钥那一块，和红棕色的提醒框。

颜色抄自账本 src/app/globals.css 开头的 --ledger-* 变量。
橙是选中和主卡，绿是在本机，红棕是要你处理，琥珀是改过（徽章的颜色在 .streamlit/config.toml）。
样式只挂在设置页自己带 key 的容器上（Streamlit 给它们 st-key-<key> 这个 class），别的页面不受影响。
这里没有脚本，也不引外部字体和图片。
为什么只许一小段、写在一个文件里：2026-11-29 定（W28 50A 第五节）。
"""

from __future__ import annotations

import streamlit as st

# 设置页的样式表；类名里的 key 和各个容器的 key 一一对应。
STYLE = """
<style>
.st-key-settings_page { max-width: 1080px; }
.st-key-settings_model_card,
.st-key-settings_screenshots_card,
.st-key-settings_data {
  background: #fffdf8;
  box-shadow: 0 8px 24px rgba(85, 59, 30, 0.07);
  padding: 1.25rem 1.5rem;
}
.st-key-settings_model_card {
  border: 1.5px solid #df8f32 !important;
  box-shadow: 0 18px 50px rgba(85, 59, 30, 0.10);
}
.st-key-settings_plug {
  background: #fbf7ef;
  border: 1px solid #eadfcd;
  border-radius: 0.5rem;
  padding: 0.75rem 1rem;
}
.st-key-settings_deepseek_key {
  background: #fbf7ef;
  border: 1px solid #eadfcd;
  border-radius: 0.5rem;
  padding: 0.75rem 1rem 0.5rem;
}
.st-key-settings_deepseek_key [data-testid="stForm"] { padding: 0; }
.st-key-settings_service_problem {
  background: rgba(165, 65, 53, 0.08);
  border-left: 4px solid #a54135;
  border-radius: 0.5rem;
  padding: 0.75rem 1rem;
  color: #a54135;
}
.st-key-settings_service_problem p { color: #a54135; }
.st-key-settings_table table { table-layout: fixed; width: 100%; }
.st-key-settings_table th,
.st-key-settings_table td,
.st-key-settings_table td * {
  white-space: normal !important;
  overflow-wrap: anywhere;
  word-break: break-word;
  vertical-align: top;
}
.st-key-settings_table td:first-child,
.st-key-settings_table td:first-child * { word-break: break-all; }
.st-key-settings_fine_tuning details,
.st-key-settings_page > div > details { background: #fffdf8; }
</style>
"""


def draw() -> None:
    """这个函数把设置页的样式表放进页面；它不占位置，也不显示任何字。"""
    st.html(STYLE)
