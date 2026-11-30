"""这个文件测仓库顶层 `.streamlit/config.toml` 里的设置：不往外送统计，只在本机监听。

这个配置文件必须保留三项：不收集使用统计；服务只听本机地址 `127.0.0.1`；以无界面方式启动。
无界面启动，是为了不在终端里停下来问邮箱地址，也不往用户文件夹里写凭据文件。
还测写在里面的每个选项 Streamlit 都认得，以及这个文件夹里只有这一个文件。
它存在是为了防配置被悄悄改成往外发数据、对外开放，或拼错了没人发现。
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from streamlit import config

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / ".streamlit"
CONFIG_FILE = CONFIG_DIR / "config.toml"


def settings() -> dict[str, dict[str, object]]:
    """这个函数把 `.streamlit/config.toml` 读成分了段的字典。"""
    with CONFIG_FILE.open("rb") as handle:
        return tomllib.load(handle)


def test_no_usage_statistics_are_gathered() -> None:
    """配置里 `browser` 段的 `gatherUsageStats` 是关的（`False`）。"""
    assert settings()["browser"]["gatherUsageStats"] is False


def test_the_server_listens_on_this_machine_only() -> None:
    """配置里 `server` 段的 `address` 是 `127.0.0.1`，只听本机。"""
    assert settings()["server"]["address"] == "127.0.0.1"


def test_the_server_starts_headless() -> None:
    """配置里 `server` 段的 `headless` 是开的（`True`）。"""
    assert settings()["server"]["headless"] is True


def test_streamlit_knows_every_option_set_here() -> None:
    """配置里写的每个选项，Streamlit 在对应的段里都认得。"""
    # 拼错或已经取消的选项，Streamlit 会一声不响地忽略。
    for section, options in settings().items():
        known = config.get_options_for_section(section)
        assert set(options) <= set(known), (section, set(options) - set(known))


def test_the_folder_holds_only_the_settings_file() -> None:
    """`.streamlit` 文件夹里只有 `config.toml` 这一个文件。"""
    assert sorted(path.name for path in CONFIG_DIR.iterdir()) == ["config.toml"]
