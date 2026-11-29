"""这个文件测导出 JSON 的文件名怎么起：谁写的、是增量、什么时候导出的。
它存在是为了防文件名里时刻写错或带怪字符，也防没带时区的时刻被悄悄收下。
文件名里写着 incremental，是为了不让只有几笔新买卖的文件被当成完整备份。
"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.export.file_name import backup_file_name


def test_the_name_says_who_wrote_it_that_it_is_incremental_and_when() -> None:
    """2026-10-04 08:00 UTC 导出，文件名是 v3、增量、20261004-080000Z 的那个样子。"""
    moment = datetime(2026, 10, 4, 8, 0, tzinfo=timezone.utc)

    assert backup_file_name(moment) == "ledger-hand-incremental-backup-v3-20261004-080000Z.json"


def test_the_moment_in_the_name_is_in_utc_to_the_second() -> None:
    """布达佩斯 2026-01-01 00:30:05.999999 导出，文件名写成 UTC 的 20251231-233005Z，
    秒以下的部分丢掉。
    """
    moment = datetime(2026, 1, 1, 0, 30, 5, 999_999, tzinfo=ZoneInfo("Europe/Budapest"))

    assert backup_file_name(moment) == "ledger-hand-incremental-backup-v3-20251231-233005Z.json"


def test_the_name_has_no_character_a_file_system_might_refuse() -> None:
    """文件名里只有字母、数字、减号和点，并且带着 incremental 这个词。"""
    name = backup_file_name(datetime(2026, 10, 4, 8, 0, tzinfo=timezone.utc))

    assert all(character.isalnum() or character in "-." for character in name)
    assert "incremental" in name


def test_an_export_moment_without_an_offset_is_refused() -> None:
    """导出时刻没带时区偏移，就报 ValueError，说需要时区偏移。"""
    with pytest.raises(ValueError, match="needs a time zone offset"):
        backup_file_name(datetime(2026, 10, 4, 8, 0))
