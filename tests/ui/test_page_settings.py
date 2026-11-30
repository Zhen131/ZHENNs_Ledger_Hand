"""这个文件测 Settings 页上的设置：每项的现值、默认值和原因，以及一动就生效的改动。

「Every setting, its default and why」那张表每项设置一行，密钥那行只写有没有。
密钥本身不出现在 Record 页和 Settings 页上。
除了密钥，每项设置都有一个名字通俗的控件，显示在用的值。控件一动就重建零件，下一次问模型就用新值。
被拒的改动说出哪项设置、什么规矩，设置不变，控件退回原样。
改动只管这个标签页，不写到任何地方。环境里的设置被拒时，页面照样打开并说明。
它存在是为了防改动没生效、改错、串到别处，或者密钥露出来。值都是编的。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.settings import (
    ABOUT,
    DEFAULT_QUESTION_TEMPERATURE,
    ModelSettings,
    Variable,
)
from ledger_hand.ui.session import PARTS_KEY
from ledger_hand.ui.setting_text import LABELS, shown
from ledger_hand.ui.settings_controls import clean
from ledger_hand.ui.settings_form import CHANGEABLE, NOTE_KEY, input_key
from ledger_hand.ui.settings_page import FOLDER_KEY
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import row, screened, table
from tests.ui.app_harness import INPUT_KEY, program_said, send
from tests.ui.page_harness import (
    Builds,
    apply,
    control,
    every_text,
    note,
    open_built,
    reset,
    set_setting,
    settings_rows,
    to_record,
    to_settings,
)

KEY = "sk-invented-page-key-0123456789"
ADDRESS = "http://127.0.0.1:59999"
SPOT = screened(("spot_trade", "Bought 0.02 BTC"))
COMPLETE = "Bought 0.02 BTC at 94,900 yesterday, fee 1 USDT"
COMPLETE_ROWS = table(
    row(side="buy", coin="BTC", quantity="0.02 BTC", price="94,900", fee="1 USDT", time="yesterday")
)
# 手续费和时间都没说：要连着问两个问题。
TWO_QUESTIONS = "Bought 0.5 ETH at 3,420"
TWO_QUESTIONS_ROWS = table(row(side="buy", coin="ETH", quantity="0.5 ETH", price="3,420"))


def settings_now(page: AppTest) -> ModelSettings:
    """这个函数读出页面此刻在用的设置。"""
    settings = page.session_state[PARTS_KEY].settings
    assert isinstance(settings, ModelSettings)
    return settings


def settings_note(page: AppTest) -> tuple[str, str]:
    """这个函数读出 Settings 页页头那条提示的语气和话；没有这条提示就让测试失败。"""
    found = note(page, NOTE_KEY)
    assert found is not None
    return found


# --- 每项设置一行：现值、默认值和原因 ----------------------------------------------


def test_every_setting_has_a_row_with_its_value_now_its_default_and_why(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """「Every setting, its default and why」那张表每项设置一行，列出现值、默认值、管什么和为什么。

    环境里把服务器地址设成 `http://127.0.0.1:59999` 时，那行的现值是它，默认值是 `http://127.0.0.1:11434`。
    """
    monkeypatch.setenv(Variable.URL.value, ADDRESS)
    page = to_settings(open_built(Builds(RoutedModel())))

    assert not page.exception
    rows = settings_rows(page)
    assert [r["Setting"] for r in rows] == [variable.value for variable in Variable]
    for variable, shown_row in zip(Variable, rows, strict=True):
        assert shown_row["Now"] == shown(settings_now(page), variable)
        assert shown_row["Default"] == shown(ModelSettings(), variable)
        assert shown_row["What it sets"] == ABOUT[variable].sets
        assert shown_row["Why this default"] == ABOUT[variable].reason
    by_name = {r["Setting"]: r for r in rows}
    assert by_name[Variable.URL.value]["Now"] == ADDRESS
    assert by_name[Variable.URL.value]["Default"] == "http://127.0.0.1:11434"
    assert by_name[Variable.TEMPERATURE.value]["Default"] == "0"
    assert by_name[Variable.KEY.value]["Now"] == "not set"


def test_a_key_shows_only_as_set_and_is_nowhere_on_the_page(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里有密钥时，表里密钥那行现值只写「set」，页面上找不到密钥本身。

    页面上唯一的文本输入框是服务器地址；两个密钥设置都没有控件。
    """
    monkeypatch.setenv(Variable.KEY.value, KEY)
    page = to_settings(open_built(Builds(RoutedModel())))

    by_name = {r["Setting"]: r for r in settings_rows(page)}
    assert by_name[Variable.KEY.value]["Now"] == "set"
    assert by_name[Variable.KEY.value]["Default"] == "not set"
    assert KEY not in every_text(page)
    assert sorted(control(page, v).key for v in CHANGEABLE) == sorted(
        input_key(v) for v in CHANGEABLE
    )
    assert [box.key for box in page.text_input] == [input_key(Variable.URL)]
    for variable in (Variable.KEY, Variable.DEEPSEEK_KEY):
        with pytest.raises(KeyError):
            control(page, variable)


def test_each_setting_but_the_key_has_a_control_showing_its_value_now(bare_machine: Path) -> None:
    """什么都没改时，除密钥外每项设置的控件显示的都是默认值。"""
    page = to_settings(open_built(Builds(RoutedModel())))

    for variable in CHANGEABLE:
        assert clean(control(page, variable).value) == shown(ModelSettings(), variable)


def test_each_control_has_a_plain_name_and_the_variable_only_in_its_help(
    bare_machine: Path,
) -> None:
    """每项设置都有一个通俗的名字，控件的名字用它，不含环境变量名。插头那个控件不查名字。

    控件的帮助文字里有那个环境变量名，还有「Default: 」。
    """
    page = to_settings(open_built(Builds(RoutedModel())))

    assert set(LABELS) == set(Variable)
    for variable in CHANGEABLE:
        found = control(page, variable)
        if variable is not Variable.PLUG:
            assert found.label == LABELS[variable]
        assert variable.value not in found.label
        assert f"`{variable.value}`" in found.help
        assert "Default: " in found.help


def test_the_page_says_the_changes_last_for_this_tab_and_shows_the_data_folder(
    bare_machine: Path,
) -> None:
    """页头小字说改动只管这个标签页、不写到文件或环境里，「Data folder」页签里写着数据文件夹。

    Settings 页上没有聊天框。
    """
    page = to_settings(open_built(Builds(RoutedModel())))

    words = " ".join(str(c.value) for c in page.caption)
    assert "last for this browser tab only" in words
    assert "Nothing is written to a file or to the environment" in words
    folder = page.container(key=FOLDER_KEY)
    assert str(bare_machine) in str(folder.text[0].value)
    assert not page.chat_input


# --- 改动一做就传到下一次问模型 ----------------------------------------------------


def test_a_new_temperature_is_the_one_the_next_call_uses(bare_machine: Path) -> None:
    """把 Temperature 改成 0.3，页头说「Applied: Temperature is now 0.3.」，控件标上「Changed」。

    之后在 Record 页发一段话，模型的两次调用用的都是 0.3；改之前建的那个模型一次没被用。
    """
    builds = Builds(RoutedModel(screen=[SPOT], extraction=[COMPLETE_ROWS]))
    page = apply(set_setting(to_settings(open_built(builds)), Variable.TEMPERATURE, "0.3"))

    assert settings_note(page) == ("success", "Applied: Temperature is now 0.3.")
    assert control(page, Variable.TEMPERATURE).label == "Temperature :yellow-badge[Changed]"
    page = send(to_record(page), COMPLETE)

    assert not page.exception
    first, latest = builds.models[0], builds.models[-1]
    assert first.used == []
    assert latest.settings.temperature == 0.3
    assert [used.temperature for used in latest.used] == [0.3, 0.3]


def test_half_way_through_a_passage_the_next_question_uses_the_new_settings(
    bare_machine: Path,
) -> None:
    """一段话正被追问手续费时，去 Settings 页把「Temperature for follow-up questions」改成 0.2。

    回来回答后，下一个追问（问时间）用的是 0.2；第一个追问用的是默认值 0.7。
    """
    routed = RoutedModel(screen=[SPOT], extraction=[TWO_QUESTIONS_ROWS])
    builds = Builds(routed)
    page = send(open_built(builds), TWO_QUESTIONS)
    assert program_said(page)[-1].startswith("[Trade 1 of 1: fee] ")
    asked = len(routed.question_parameters)

    page = apply(set_setting(to_settings(page), Variable.QUESTION_TEMPERATURE, "0.2"))
    page = send(to_record(page), "1 USDT")

    assert not page.exception
    assert program_said(page)[-1].startswith("[Trade 1 of 1: time] ")
    worded = routed.question_parameters
    assert worded[0] is not None and worded[0].temperature == DEFAULT_QUESTION_TEMPERATURE
    assert [p.temperature for p in worded[asked:] if p is not None] == [0.2]


# --- 被拒的改动；没改的保持原样 ------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        (
            "http://someone:invented@127.0.0.1:11434",
            "an address may not hold a user name or password",
        ),
        ("ftp://127.0.0.1:11434", "is not an address such as"),
        ("http://127.0.0.1:11434?model=x", "an address may not have a query or a fragment"),
    ],
)
def test_a_refused_change_names_the_setting_and_its_rule_and_changes_nothing(
    bare_machine: Path, text: str, rule: str
) -> None:
    """服务器地址框里填三种不合规矩的地址各被拒一次：带用户名和密码；ftp 开头；带问号和参数。

    红字说「Not applied: Server address: …」加那条规矩，设置不变，没重建零件，框退回原地址。
    """
    builds = Builds(RoutedModel())
    page = to_settings(open_built(builds))

    page = set_setting(page, Variable.URL, text)

    assert not page.exception
    tone, words = settings_note(page)
    assert tone == "error"
    assert words.startswith("Not applied: Server address: ")
    assert rule in words
    assert words.endswith("The settings were not changed.")
    assert settings_now(page) == ModelSettings()
    assert len(builds.built) == 1
    assert {r["Setting"]: r["Now"] for r in settings_rows(page)}[Variable.URL.value] == shown(
        ModelSettings(), Variable.URL
    )
    assert control(page, Variable.URL).value == shown(ModelSettings(), Variable.URL)


def test_the_controls_themselves_keep_numbers_in_range(bare_machine: Path) -> None:
    """控件自己限定范围：Temperature 最小是 0，Top-p 大于 0 且最大是 1，Retries 从 0 到 10。"""
    page = to_settings(open_built(Builds(RoutedModel())))

    temperature = control(page, Variable.TEMPERATURE)
    top_p = control(page, Variable.TOP_P)
    retries = control(page, Variable.RETRIES)

    assert temperature.min == 0
    assert top_p.min > 0 and top_p.max == 1
    assert (retries.min, retries.max) == (0, 10)


def test_a_slider_number_is_written_plainly(bare_machine: Path) -> None:
    """滑块给出 0.1 加 0.2 的浮点结果时，设置里是 0.3，页头写「Temperature is now 0.3」。

    页面上不出现 0.30000000000000004 这样的长串。
    """
    page = to_settings(open_built(Builds(RoutedModel())))

    page = control(page, Variable.TEMPERATURE).set_value(0.1 + 0.2).run()

    assert settings_now(page).temperature == 0.3
    assert settings_note(page) == ("success", "Applied: Temperature is now 0.3.")
    assert "0.30000000000000004" not in every_text(page)


def test_changing_the_temperature_leaves_the_address_and_the_key_of_the_environment(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里设了密钥和服务器地址时，把 Temperature 改成 0.4，地址和密钥还是环境里的。

    新建的模型用的就是这套设置，页面上找不到密钥。
    """
    monkeypatch.setenv(Variable.KEY.value, KEY)
    monkeypatch.setenv(Variable.URL.value, ADDRESS)
    builds = Builds(RoutedModel())
    page = to_settings(open_built(builds))
    before = settings_now(page)

    page = apply(set_setting(page, Variable.TEMPERATURE, "0.4"))

    after = settings_now(page)
    assert after.temperature == 0.4
    assert after.base_url == ADDRESS
    assert after.api_key == before.api_key
    assert after.api_key is not None and after.api_key.reveal() == KEY
    assert builds.models[-1].settings == after
    assert KEY not in every_text(page)


def test_a_blank_address_takes_the_default(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里设了别的服务器地址，把地址框清空，用回默认的 `http://127.0.0.1:11434`，框里也是它。"""
    monkeypatch.setenv(Variable.URL.value, ADDRESS)
    page = to_settings(open_built(Builds(RoutedModel())))
    assert settings_now(page).base_url == ADDRESS

    page = set_setting(page, Variable.URL, "")

    assert settings_now(page).base_url == "http://127.0.0.1:11434"
    assert control(page, Variable.URL).value == "http://127.0.0.1:11434"


def test_back_to_the_environment_and_the_defaults_drops_every_change(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """改了服务器地址和 Retries（改成 0）后点「Reset all」，两项都回到程序启动时的样子。

    地址回到环境里的那个、Retries 回到 2，控件跟着变，页头说「Reset: …」。
    """
    monkeypatch.setenv(Variable.URL.value, ADDRESS)
    page = to_settings(open_built(Builds(RoutedModel())))
    page = apply(set_setting(page, Variable.URL, "http://127.0.0.1:11434"))
    page = apply(set_setting(page, Variable.RETRIES, "0"))
    assert (settings_now(page).base_url, settings_now(page).retries) == (
        "http://127.0.0.1:11434",
        0,
    )

    page = reset(page)

    assert (settings_now(page).base_url, settings_now(page).retries) == (ADDRESS, 2)
    assert control(page, Variable.URL).value == ADDRESS
    assert control(page, Variable.RETRIES).value == 2
    tone, words = settings_note(page)
    assert tone == "success"
    assert words.startswith("Reset: Server address is now ")


def test_reset_without_a_change_says_so(bare_machine: Path) -> None:
    """一项都没改就点「Reset all」，页头说「Nothing to reset: …」，不当成成功。"""
    page = reset(to_settings(open_built(Builds(RoutedModel()))))

    assert settings_note(page) == (
        "info",
        "Nothing to reset: every setting is already as the program started.",
    )


# --- 只管这个标签页，什么都不写 ---------------------------------------------------


def test_a_change_lasts_for_this_tab_only_and_is_written_nowhere(
    bare_machine: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """在一个标签页把 Top-p 改成 0.5，另开的标签页里 Top-p 还是 1.0。

    环境变量没变，临时文件夹里也没多出文件。
    """
    monkeypatch.setenv(Variable.KEY.value, KEY)
    environment = dict(os.environ)
    files = sorted(tmp_path.rglob("*"))

    changed = apply(
        set_setting(to_settings(open_built(Builds(RoutedModel()))), Variable.TOP_P, "0.5")
    )
    assert settings_now(changed).top_p == 0.5
    another_tab = to_settings(open_built(Builds(RoutedModel())))

    assert settings_now(another_tab).top_p == 1.0
    assert dict(os.environ) == environment
    assert sorted(tmp_path.rglob("*")) == files


# --- 环境里的设置被拒：页面照样打开 ------------------------------------------------


def test_with_a_refused_setting_in_the_environment_the_settings_page_still_opens(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里把温度设成「warm」被拒时，Settings 页照样打开，只有一条红字，点名那项设置。

    表照样列出每项设置，但没有「Now」那列；页面上没有任何输入框、按钮和滑块。
    """
    monkeypatch.setenv(Variable.TEMPERATURE.value, "warm")

    page = to_settings(open_built(Builds(RoutedModel())))

    assert not page.exception
    (error,) = page.error
    assert error.value.startswith("The program cannot start: a setting was refused: ")
    assert Variable.TEMPERATURE.value in error.value
    assert "start the program again" in error.value
    rows = settings_rows(page)
    assert [r["Setting"] for r in rows] == [variable.value for variable in Variable]
    assert list(rows[0]) == ["Setting", "Default", "What it sets", "Why this default"]
    assert len(page.text_input) == 0
    assert len(page.button) == 0
    assert len(page.slider) == len(page.selectbox) == len(page.select_slider) == 0
    assert len(page.segmented_control) == 0


# --- 密钥：走遍每个页面和每种失败 ----------------------------------------------------


def test_the_key_appears_on_no_page_whatever_happens(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里有一把假密钥，让模型连报六种夹着密钥的错，再在 Settings 页改地址和 Top-p、重置。

    每一步读到的页面文字（聊天、表格、输入框）里都找不到那把假密钥。
    """
    monkeypatch.setenv(Variable.KEY.value, KEY)
    monkeypatch.setenv(Variable.URL.value, ADDRESS)
    # 这些错误自己的话里夹着密钥（真的插头不会放进来），页面上也照样不能出现。
    errors = [ModelError(kind, f"invented {KEY}", snippet=KEY) for kind in ModelErrorKind]
    page = open_built(Builds(RoutedModel(screen=errors)))
    seen = [every_text(page)]
    for _ in errors:
        page = send(page, COMPLETE)
        seen.append(every_text(page))
    page = to_settings(page)
    seen.append(every_text(page))
    # 把密钥错贴进地址框：被拒时的话不重复它，框退回在用的地址。
    # 贴的那串字本身不算进要查的页面文字。
    typed = f"http://x:{KEY}@127.0.0.1"
    page = apply(set_setting(page, Variable.URL, typed))
    assert KEY not in settings_note(page)[1]
    seen.append(every_text(page).replace(typed, ""))
    page = apply(set_setting(page, Variable.TOP_P, "0.9"))
    page = apply(set_setting(page, Variable.URL, ADDRESS))
    seen.append(every_text(page))
    seen.append(every_text(reset(page)))

    assert all(KEY not in text for text in seen)
    # 查的页面文字包括聊天、表格和输入框。
    assert "No model answered at" in seen[1]
    assert ABOUT[Variable.KEY].reason in seen[len(errors) + 1]
    assert ADDRESS in seen[len(errors) + 1]
    unreachable = [line for line in program_said(to_record(page)) if "No model answered" in line]
    assert unreachable and ADDRESS in unreachable[0]
    assert page.chat_input(key=INPUT_KEY) is not None
