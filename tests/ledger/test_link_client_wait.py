"""这个文件测「调用账本助手连接时，调用方自己设一个更短的等待时间」。
假的连接（`fake_link.py` 的 `late_rates` 剧本）答查汇率要等一会儿，其余调用马上答。
它存在是为了防两种出错。
一是调用方等不及放弃后，那条迟到的答复被当成了下一次调用的答复。
二是等待时间已经用完，这次调用还发出去。数据都是编的。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ledger_hand.ledger.link_client import LedgerLink
from ledger_hand.ledger.link_failures import LedgerLinkError, LinkFailure
from tests.ledger.test_link_client import ledger_folder, node, setup, started

__all__ = ["ledger_folder", "node", "started"]  # 假连接的几个夹具，下面要用。


def test_a_call_with_a_shorter_wait_times_out_and_its_late_answer_is_never_the_next_ones(
    ledger_folder: Path, node: str
) -> None:
    """查汇率的答复要等 1 秒，调用方只肯等 0.2 秒，所以报超时（`TIMED_OUT`）。
    接着调 `echo`，拿到的是 `echo` 自己的答复，不是那条迟到的汇率答复。
    """
    with LedgerLink(setup(ledger_folder, node, "late_rates", FAKE_LINK_LATE="1")) as link:
        with pytest.raises(LedgerLinkError) as raised:
            link.call_within("list_exchange_rates", {}, 0.2)
        answer = link.call("echo", {"asked": "propose_trade_add"})

    assert raised.value.failure is LinkFailure.TIMED_OUT
    assert answer.content == {"echoed": {"asked": "propose_trade_add"}}


def test_a_call_with_no_time_left_is_not_sent(started: LedgerLink) -> None:
    """等待时间给 0 时，这次调用连发都不发，直接报超时。
    再调一次 `echo`，答复正常。
    """
    with pytest.raises(LedgerLinkError) as raised:
        started.call_within("echo", {}, 0)

    assert raised.value.failure is LinkFailure.TIMED_OUT
    assert started.call("echo", {"one": 1}).content == {"echoed": {"one": 1}}
