"""Tests of the first page and the one line of English under each page's title.

The Assistant page comes first and is the one an address without a path
shows; Record has its own address ``record``. Each page says in one short
line what it is for. Nothing reaches the network.
"""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from ledger_hand.ui import assistant_page, record_page, settings_page
from tests.ui.app_harness import APP_FILE


def test_an_address_without_a_path_shows_the_assistant_page_first() -> None:
    page = AppTest.from_file(str(APP_FILE), default_timeout=30).run()

    assert not page.exception
    assert [box.key for box in page.chat_input] == [assistant_page.INPUT_KEY]
    assert str(page.markdown[0].value) == assistant_page.PAGE_ABOUT


def test_the_record_page_says_in_one_line_what_it_is_for() -> None:
    page = AppTest.from_file(str(APP_FILE), default_timeout=30).run()
    page = page.switch_page("record_page.py").run()

    assert not page.exception
    assert str(page.markdown[0].value) == record_page.PAGE_ABOUT
    assert record_page.PAGE_ABOUT.startswith("Type a few words or upload a screenshot.")


def test_the_settings_page_says_in_one_line_what_it_is_for_under_its_title() -> None:
    page = AppTest.from_file(str(APP_FILE), default_timeout=30).run()
    page = page.switch_page("settings_page.py").run()

    assert not page.exception
    assert [header.value for header in page.header] == ["Settings"]
    assert str(page.markdown[0].value) == settings_page.PAGE_ABOUT
    assert settings_page.PAGE_ABOUT.startswith("Choose the model")


def test_the_assistant_line_says_it_only_proposes() -> None:
    assert "only proposes" in assistant_page.PAGE_ABOUT
    assert "confirm" in assistant_page.PAGE_ABOUT
