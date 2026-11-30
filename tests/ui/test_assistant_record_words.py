"""这个文件测页面上关于助手记录的话：每一种问题都有一句。

它存在是为了防止新增一种记录问题却没人配话。
也防止回答没存进记录时说的话变了样。
"""

from __future__ import annotations

import pytest

from ledger_hand.flows.assistant_record import NotKept, RecordProblem, RecordRead, Unreadable
from ledger_hand.ui import assistant_record_words as words


def test_every_problem_has_a_sentence() -> None:
    """话表里的问题种类，和 `RecordProblem` 的全部成员一一对上。"""
    assert set(words.PROBLEMS) == set(RecordProblem)


@pytest.mark.parametrize(
    "problem", [p for p in RecordProblem if p is not RecordProblem.NO_DATA_FOLDER]
)
def test_a_reply_not_kept_says_it_was_still_done_and_where_to_look(
    problem: RecordProblem,
) -> None:
    """除了没有数据文件夹的每一种问题，回答没存进记录时都说事照样做了。

    这句话带上原因、细节「(invented detail)」，并指向 Settings 页。
    """
    said = words.not_kept_words(NotKept(problem, "invented detail"))

    assert said.startswith("This was done, but it was not kept in the assistant's record: ")
    assert words.PROBLEMS[problem] in said
    assert "(invented detail)" in said
    assert "Settings page" in said


def test_no_data_folder_is_said_as_no_record_this_time() -> None:
    """问题是没有数据文件夹时，说的是「No record this time」那一句，不是「This was done」那一句。"""
    assert words.not_kept_words(NotKept(RecordProblem.NO_DATA_FOLDER)) == words.NO_RECORD
    assert words.NO_RECORD.startswith("No record this time")


def test_the_count_says_none_one_many_or_why_it_cannot_be_read() -> None:
    """记录里 0 条说「none yet」，1 条说「1 entry」，1000 条说「1,000 entries」。

    读不了时说读不了、原因和细节「line 2」。
    """
    one = {"format_version": 1}
    assert words.count_words(RecordRead(())).startswith("Entries: none yet.")
    assert words.count_words(RecordRead((one,))).startswith("Entries: 1 entry.")
    assert words.count_words(RecordRead((one,) * 1000)).startswith("Entries: 1,000 entries.")
    unreadable = Unreadable(RecordProblem.LINE_NOT_READ, "line 2")
    assert words.count_words(unreadable) == (
        f"Entries: cannot be read: {words.PROBLEMS[RecordProblem.LINE_NOT_READ]} (line 2)."
    )
