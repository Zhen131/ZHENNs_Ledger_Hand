"""这个文件测零件由真的建零件流程造出时，Record 页的截图区是什么样。

用本机插头时，零件里有识图模型和它的检查，上传框在。打开页面时一次也没去问服务器。
用云端插头时零件里没有识图模型，上传框也在。传一张截图，聊天里程序回一句话，没有请求发出去。
它存在是为了防真的建零件流程和截图区接不上。值都是编的。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ledger_hand.flows.uploading import UploadNotRead, UploadProblem
from ledger_hand.settings import Variable
from ledger_hand.ui.failure_words import screenshot_not_read
from ledger_hand.wiring import Parts
from tests.fakes.routed_model import RoutedModel
from tests.ui.app_harness import APP_FILE, PARTS_KEY, program_said
from tests.ui.page_harness import Builds, open_built
from tests.ui.screenshot_harness import PNG, upload, upload_box

KEY = "sk-invented-page-wiring-0123456789"


def test_the_built_page_offers_the_upload_box_and_asks_nothing(
    bare_machine: Path, tmp_path: Path
) -> None:
    """不设任何东西，让页面自己建零件。零件里有识图模型和它的检查，上传框能用。

    页面没有红字，临时文件夹里没有多出任何文件或文件夹。
    """
    page = (
        AppTest.from_file(str(APP_FILE), default_timeout=30)
        .run()
        .switch_page("record_page.py")
        .run()
    )

    assert not page.exception
    assert not page.error
    parts = page.session_state[PARTS_KEY]
    assert isinstance(parts, Parts)
    assert parts.vision_model is not None and parts.vision_check is not None
    assert not upload_box(page).disabled
    assert list(tmp_path.iterdir()) == []


def test_with_the_cloud_plug_an_upload_is_answered_and_nothing_is_sent(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里设了云端插头：零件里没有识图模型，往上传框放一张 PNG，聊天里程序回一句话。

    话是「截图只在本机插头下念」的原话；模型一次没被调用，没有图片发给任何模型。
    """
    monkeypatch.setenv(Variable.PLUG.value, "cloud")
    monkeypatch.setenv(Variable.URL.value, "https://api.example.com/v1")
    monkeypatch.setenv(Variable.KEY.value, KEY)
    routed = RoutedModel()
    builds = Builds(routed)
    page = open_built(builds)
    (parts,) = builds.built
    assert (parts.vision_model, parts.vision_check) == (None, None)

    page = upload(page, PNG)

    assert not page.exception
    expected = UploadNotRead(UploadProblem.CLOUD_PLUG, len(PNG), parts.settings.screenshot_max_mb)
    assert program_said(page) == [screenshot_not_read(expected, parts.settings)]
    assert all(model.used == [] for model in builds.models)
    assert routed.pictures.calls == []
