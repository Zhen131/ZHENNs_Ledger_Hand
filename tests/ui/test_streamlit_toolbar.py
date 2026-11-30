"""这个文件测页面右上角的菜单里不显示开发者选项，其中包括「Deploy」按钮。

「Deploy」会提议把程序发布到 Streamlit 的云上，这里从不发布任何东西。
所以 `.streamlit/config.toml` 把工具栏设成 `minimal`。
它存在是为了防这个设置被改掉，让「Deploy」按钮冒出来。
"""

from __future__ import annotations

import tomllib
from pathlib import Path

CONFIG_FILE = Path(__file__).resolve().parents[2] / ".streamlit" / "config.toml"


def test_the_menu_shows_no_developer_options() -> None:
    """配置里 `client` 段的 `toolbarMode` 是 `minimal`。"""
    with CONFIG_FILE.open("rb") as handle:
        settings = tomllib.load(handle)

    assert settings["client"]["toolbarMode"] == "minimal"
