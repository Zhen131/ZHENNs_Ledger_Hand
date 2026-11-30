"""这个文件测接线模块怎么造账本助手连接的客户端。
它只造、不启动；没设账本文件夹就没有连接。
每个连接都有一个新的 32 个字符的口令，任何 `repr` 都不显示它。
它存在是防口令外泄，或连接在造的时候就偷偷启动。
"""

from __future__ import annotations

from pathlib import Path

from ledger_hand import __version__
from ledger_hand.settings import LedgerLinkSettings
from ledger_hand.wiring import ledger_link, make_link_token


def test_without_a_ledger_folder_there_is_no_link() -> None:
    """设置里没有账本文件夹时，造连接得到 `None`。"""
    assert ledger_link(LedgerLinkSettings(directory=None)) is None


def test_the_link_is_built_from_the_settings_and_not_started(tmp_path: Path) -> None:
    """按设置造出的连接没有启动：`repr` 是 `LedgerLink(port=47668, running=False)`。
    它带着设置里的账本文件夹、两个端口 47668 和 3068、本程序的版本号，和交给它的环境变量。
    """
    settings = LedgerLinkSettings(
        directory=tmp_path, link_port=47668, page_port=3068, environment={"PATH": "/usr/bin"}
    )

    link = ledger_link(settings)

    assert link is not None
    assert repr(link) == "LedgerLink(port=47668, running=False)"
    setup = link._setup  # noqa: SLF001
    assert (setup.ledger_directory, setup.port, setup.page_port) == (tmp_path, 47668, 3068)
    assert setup.hand_version == __version__
    assert dict(setup.environment) == {"PATH": "/usr/bin"}


def test_every_link_gets_a_fresh_token_of_32_characters(tmp_path: Path) -> None:
    """造两个连接，口令各是 32 个字符，而且两个不同；口令不在连接设置的 `repr` 里。"""
    first = ledger_link(LedgerLinkSettings(directory=tmp_path))
    second = ledger_link(LedgerLinkSettings(directory=tmp_path))

    assert first is not None and second is not None
    assert len(first.token_to_show()) == 32
    assert first.token_to_show() != second.token_to_show()
    assert first.token_to_show() not in repr(first._setup)  # noqa: SLF001


def test_a_made_token_shows_only_a_placeholder() -> None:
    """新造的口令是 32 个字符；它的 `str` 和 `repr` 里都看不到口令本身。"""
    token = make_link_token()

    assert len(token.reveal()) == 32
    assert token.reveal() not in f"{token} {token!r}"
