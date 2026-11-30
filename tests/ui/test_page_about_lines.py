"""这个文件测打开程序先看到哪一页，以及每一页标题下面那一行英文说明。

打开不带路径的网址先看到 Assistant 页，Record 页有自己的地址 `record`。
每一页都用一行短话说这页是干什么的。
它存在是为了防止页面顺序变了没人发现，或者哪一页漏掉了这行说明。
"""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from ledger_hand.ui import assistant_page, record_page, settings_page
from tests.ui.app_harness import APP_FILE


def test_an_address_without_a_path_shows_the_assistant_page_first() -> None:
    """打开不带路径的网址，页面没有异常，停在 Assistant 页。

    聊天框是它的，页面最上面是它那行说明。
    """
    page = AppTest.from_file(str(APP_FILE), default_timeout=30).run()

    assert not page.exception
    assert [box.key for box in page.chat_input] == [assistant_page.INPUT_KEY]
    assert str(page.markdown[0].value) == assistant_page.PAGE_ABOUT


def test_the_record_page_says_in_one_line_what_it_is_for() -> None:
    """切到 Record 页，页面没有异常，最上面是它那行说明。

    说明以「Type a few words or upload a screenshot.」开头。
    """
    page = AppTest.from_file(str(APP_FILE), default_timeout=30).run()
    page = page.switch_page("record_page.py").run()

    assert not page.exception
    assert str(page.markdown[0].value) == record_page.PAGE_ABOUT
    assert record_page.PAGE_ABOUT.startswith("Type a few words or upload a screenshot.")


def test_the_settings_page_says_in_one_line_what_it_is_for_under_its_title() -> None:
    """切到 Settings 页，页面没有异常，标题只有「Settings」。

    最上面是它那行说明，以「Choose the model」开头。
    """
    page = AppTest.from_file(str(APP_FILE), default_timeout=30).run()
    page = page.switch_page("settings_page.py").run()

    assert not page.exception
    assert [header.value for header in page.header] == ["Settings"]
    assert str(page.markdown[0].value) == settings_page.PAGE_ABOUT
    assert settings_page.PAGE_ABOUT.startswith("Choose the model")


def test_the_assistant_line_says_it_only_proposes() -> None:
    """Assistant 页那行说明里有「only proposes」和「confirm」，说明助手只提议、要你确认。"""
    assert "only proposes" in assistant_page.PAGE_ABOUT
    assert "confirm" in assistant_page.PAGE_ABOUT
