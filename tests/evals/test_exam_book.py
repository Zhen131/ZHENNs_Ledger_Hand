"""这个文件测考试账本：它在演示账本上加了什么，没动什么。

演示账本和编出来的账本这两个源文件必须一字不变。考试账本只加买卖，每笔用演示账本给这种资产计价的钱。
考试里每句记账句的「模糊的钱」（如「美金」）推出是哪种币，对着两本账本必须一样。
失败时只报句子编号。它存在是为了防止加了买卖改变别的考题的结果。不调用真模型。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from evals.exam_book import EXAM_ADDED, EXAM_TRADES, exam_ledger
from evals.spoken_set import load_spoken_set
from ledger_hand.flows.last_money import last_money_of
from ledger_hand.ledger.demo_book import DEMO_ASSETS, DEMO_TRADES, demo_ledger

REPO = Path(__file__).resolve().parents[2]
SETS = sorted((REPO / "evals" / "sets" / "spoken").glob("spoken-r*.json"))
# 两本账本源文件的指纹。编出来的账本取自加考试账本之前。
# 演示账本取自加了五个市场价之后（2026-11-25），资产和买卖没变。
# 两个指纹 2026-11-29 重取过：那天两个文件的注释改成了中文，别的没动。
BOOK_FILES = {
    "src/ledger_hand/ledger/demo_book.py": (
        "8a974098b6e2a328eedc5dd0da08412073fc923af01972e666c2a281a93759e7"
    ),
    "src/ledger_hand/ledger/invented_book.py": (
        "d98538a72d3abaa02707e49dd7d05f52b0af803c911d8c2df660512beb72d73e"
    ),
}


def test_the_demo_and_invented_books_are_unchanged() -> None:
    """演示账本和编出来的账本这两个源文件的指纹，和钉住的值一样。"""
    for name, pinned in BOOK_FILES.items():
        assert hashlib.sha256((REPO / name).read_bytes()).hexdigest() == pinned, name


# 加考试账本之前演示账本的资产和买卖，免得上面换了新指纹就看不出它们被改过。
DEMO_ASSET_CODES = [
    "USDT", "USD", "BTC", "ETH", "ADA", "MSFT", "SOL", "INTC", "KO", "AAPL", "NVDA", "PEP", "DOT",
]  # fmt: skip
DEMO_TRADE_KEYS = [f"t-{number}" for number in range(12, 21)] + [
    f"t-{number:02d}" for number in range(1, 12)
]


def test_the_demo_books_assets_and_trades_are_as_they_were() -> None:
    """演示账本的资产还是那 13 个、买卖还是那 20 笔，次序也不变。"""
    assert [asset.code for asset in DEMO_ASSETS] == DEMO_ASSET_CODES
    assert [key for key, _ in DEMO_TRADES] == DEMO_TRADE_KEYS


def test_the_exam_book_is_the_demo_book_and_seven_trades_after_it() -> None:
    """考试账本的买卖，前面是演示账本的全部买卖，后面是 t-21 到 t-27 共七笔，编号不重复。"""
    assert EXAM_TRADES[: len(DEMO_TRADES)] == DEMO_TRADES
    assert [key for key, _ in EXAM_ADDED] == [f"t-{number}" for number in range(21, 28)]
    assert len({key for key, _ in EXAM_TRADES}) == len(EXAM_TRADES)


def test_each_trade_added_uses_the_money_the_demo_book_prices_its_asset_in() -> None:
    """加进来的每笔买卖，计价的钱和演示账本里同一种资产的一样。"""
    demo_money = {facts.asset: facts.quote for _, facts in DEMO_TRADES}
    assert all(facts.quote == demo_money[facts.asset] for _, facts in EXAM_ADDED)


def test_the_ledger_takes_every_trade_added() -> None:
    """考试账本里，加进来的每一笔买卖都能被账本接受，得到每一项检查的提案编号。"""
    ledger = exam_ledger()
    for key, facts in EXAM_ADDED:
        result = ledger.propose_add((facts,), "a copy, to see the book holds it")
        assert all(check.proposal_id is not None for check in result.checks), key


def test_every_recording_sentence_guesses_the_same_money_as_against_the_demo_book() -> None:
    """六份记账考题集的每一笔标准答案，按这种资产最近一笔买卖推出「模糊的钱」。
    对着考试账本和对着演示账本推出的币必须一样。标准答案把币标成推断的，还必须等于标准答案的币。
    """
    assert len(SETS) == 6
    off: list[str] = []
    for path in SETS:
        spoken = load_spoken_set(path)
        exam = last_money_of(exam_ledger(), spoken.now)
        demo = last_money_of(demo_ledger(), spoken.now)
        for sentence in spoken.sentences:
            for trade in sentence.gold.trades:
                asset = trade.cells["asset"].value
                assert asset is not None
                found, before = exam(asset).found, demo(asset).found
                same = found is not None and before is not None and found.money == before.money
                guessed_right = "quote" not in trade.inferred or (
                    found is not None and found.money == trade.cells["quote"].value
                )
                if not (same and guessed_right):
                    off.append(sentence.id)
    assert off == []
