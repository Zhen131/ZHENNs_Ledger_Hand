"""这个文件测记一段话的进度，说下一步能做什么：哪几笔能删、能不能存、能不能放弃。
界面上的按钮就是照这些显示的，界面自己不做判断。
它存在是为了防进度说能删、能存，而 `remove`、`finish` 实际不收。
话和回答都是编的。
"""

from __future__ import annotations

import pytest

from ledger_hand.flows.progress import Progress, Stage
from ledger_hand.flows.recording import cancel, finish, remove
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import begin, row, screened, table, walk

SPOT = screened(("spot_trade", "买了 0.5 ETH"))
COMPLETE_TWO = "昨天买了 0.5 ETH，价格 3,420，手续费 0；卖了 2 SOL，价格 150，手续费 0.2 USDT"
COMPLETE_ROWS = table(
    row(side="buy", coin="ETH", quantity="0.5 ETH", price="3,420", fee="0", time="昨天"),
    row(side="sell", coin="SOL", quantity="2 SOL", price="150", fee="0.2 USDT", time="昨天"),
)
TWO_TRADES = "今天下午 3 点买了 0.5 ETH，又卖了 2 个 SOL，价格 150"
TWO_ROWS = table(
    row(side="buy", coin="ETH", quantity="0.5 ETH", time="今天下午 3 点"),
    row(side="sell", coin="SOL", quantity="2 个", price="150"),
)


def settled_two() -> Progress:
    """这个函数造一段记完了、等复核的话：买 0.5 ETH、卖 2 SOL，两笔都记全了。"""
    return begin(COMPLETE_TWO, RoutedModel(screen=[SPOT], extraction=[COMPLETE_ROWS]))


def test_two_settled_records_can_each_be_removed_and_saved() -> None:
    """两笔都记全了、在复核时，第 1 笔和第 2 笔都能删，也能存。"""
    progress = settled_two()

    assert progress.stage is Stage.REVIEWING
    assert progress.removable == (1, 2)
    assert progress.can_save


def test_a_removed_trade_is_no_longer_removable_and_the_rest_can_still_be_saved() -> None:
    """删掉第 2 笔以后，只剩第 1 笔能删，剩下的仍然能存。"""
    progress = remove(settled_two(), 2)

    assert progress.removable == (1,)
    assert progress.can_save


def test_with_every_record_removed_nothing_can_be_saved() -> None:
    """两笔都删光以后，还在复核，没有能删的，也不能存，但还能放弃。"""
    progress = remove(remove(settled_two(), 2), 1)

    assert progress.stage is Stage.REVIEWING
    assert progress.removable == ()
    assert not progress.can_save
    assert progress.can_cancel


def test_the_removable_numbers_are_exactly_those_remove_accepts() -> None:
    """删掉第 1 笔后，对编号 0 到 3 各删一次：只有进度说能删的编号才删得成。
    删不成的会留一句说明（`note`）。
    """
    progress = remove(settled_two(), 1)

    for number in range(0, len(progress.trades) + 2):
        after = remove(progress, number)
        assert (after.note is None) == (number in progress.removable), number


def test_while_a_question_waits_nothing_can_be_removed_or_saved() -> None:
    """两笔买卖有的格子没填，助手在等回答时，什么都不能删、不能存，但能放弃。"""
    model = RoutedModel(screen=[SPOT], extraction=[TWO_ROWS])
    progress = begin(TWO_TRADES, model)

    assert progress.stage is Stage.ASKING
    assert progress.removable == ()
    assert not progress.can_save
    assert progress.can_cancel


def test_a_skipped_trade_is_not_removable() -> None:
    """问第 1 笔时答「skip」把它跳过，再答完第 2 笔的追问后，复核时只有第 2 笔能删，也能存。"""
    model = RoutedModel(screen=[SPOT], extraction=[TWO_ROWS])
    seen = walk(begin(TWO_TRADES, model), model, "skip", "0.2 USDT", "昨天下午 4 点")

    last = seen[-1]
    assert last.stage is Stage.REVIEWING
    assert last.removable == (2,)
    assert last.can_save


@pytest.mark.parametrize("ending", [finish, cancel])
def test_once_the_passage_is_over_nothing_can_be_removed_or_saved(ending: object) -> None:
    """这段话定稿（`finish`）或放弃（`cancel`）以后，都已经结束，不能删、不能存。"""
    progress = ending(settled_two())  # type: ignore[operator]

    assert progress.over
    assert progress.removable == ()
    assert not progress.can_save


def test_a_stopped_passage_offers_nothing() -> None:
    """话里只是打算明天买、还没买，助手停下不记时，不能删、不能存，也不能放弃。"""
    model = RoutedModel(screen=[screened(("plan", "打算明天买"))])
    progress = begin("打算明天买 1 个 ETH", model)

    assert progress.stage is Stage.STOPPED
    assert progress.removable == ()
    assert not progress.can_save
    assert not progress.can_cancel
