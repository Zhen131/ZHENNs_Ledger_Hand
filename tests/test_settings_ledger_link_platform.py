"""这个文件测交给账本助手连接的环境变量，按系统名分开测。
Windows 上 Node.js 缺 `SYSTEMROOT` 会马上停下，所以那里也交给它。
再加 `TEMP` 和 `TMP`，让缓存放进用户自己的临时文件夹。
别的系统仍只交 `PATH` 和 `HOME`。每条测试自己写明系统名，所以在哪个系统上跑都一样。
任何名字里带 KEY、TOKEN、SECRET、PASSWORD 的变量永远不交。
"""

from __future__ import annotations

import pytest

from ledger_hand.settings import load_ledger_link_settings

# 一台 Windows 机器上连接可能用到的全部变量，加上它绝不能拿到的几个。
_EVERYTHING = {
    "PATH": "path-value",
    "HOME": "home-value",
    "SYSTEMROOT": r"C:\Windows",
    "WINDIR": r"C:\Windows",
    "SYSTEMDRIVE": "C:",
    "TEMP": "temp-value",
    "TMP": "tmp-value",
    "USERPROFILE": "profile-value",
    "APPDATA": "appdata-value",
    "LOCALAPPDATA": "localappdata-value",
    "PATHEXT": ".COM;.EXE",
    "COMSPEC": "cmd-value",
    "DEEPSEEK_API_KEY": "secret-1",
    "LEDGER_HAND_MODEL_KEY": "secret-2",
    "SOME_TOKEN": "secret-3",
    "A_SECRET": "secret-4",
    "DB_PASSWORD": "secret-5",
    "OTHER": "x",
}

_NEVER = ("KEY", "TOKEN", "SECRET", "PASSWORD")


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_on_a_mac_or_linux_only_path_and_home_are_handed_on(platform: str) -> None:
    """系统是 `darwin` 或 `linux` 时，只交 `PATH` 和 `HOME`，其余全不交。"""
    read = load_ledger_link_settings(_EVERYTHING, platform=platform)

    assert dict(read.environment) == {"PATH": "path-value", "HOME": "home-value"}


def test_on_windows_systemroot_temp_and_tmp_are_handed_on_besides_path_and_home() -> None:
    """系统是 `win32` 时，除 `PATH` 和 `HOME`，还交 `SYSTEMROOT`、`TEMP`、`TMP`，别的不交。"""
    read = load_ledger_link_settings(_EVERYTHING, platform="win32")

    assert dict(read.environment) == {
        "PATH": "path-value",
        "HOME": "home-value",
        "SYSTEMROOT": r"C:\Windows",
        "TEMP": "temp-value",
        "TMP": "tmp-value",
    }


@pytest.mark.parametrize("platform", ["darwin", "linux", "win32"])
def test_no_name_handed_on_holds_a_key_token_secret_or_password(platform: str) -> None:
    """三种系统上，交出去的变量名都不含 KEY、TOKEN、SECRET、PASSWORD。

    交出去的值也没有以 `secret` 开头的。
    """
    read = load_ledger_link_settings(_EVERYTHING, platform=platform)

    for name in read.environment:
        assert not any(word in name.upper() for word in _NEVER), name
    assert not any(value.startswith("secret") for value in read.environment.values())


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_a_variable_not_set_is_not_handed_on(platform: str) -> None:
    """环境里只有 `PATH` 时，`darwin` 和 `win32` 都只交 `PATH`，没设的变量不交。"""
    read = load_ledger_link_settings({"PATH": "path-value"}, platform=platform)

    assert dict(read.environment) == {"PATH": "path-value"}
