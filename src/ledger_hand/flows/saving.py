"""这个文件管一件事：人点保存后，把一段话的最终记录写进小账。

每条记录变成一笔存下的买卖，带一个新编号。创建和最后修改的时间，都是传进来的当前时刻。
这些买卖用到的、人确认过的币，和这段话的指纹，一起存进去。
这样同一段话再来时能认出来。资产表不接受当场确认的币时，就没有币要存。
所有东西一次存完，要么都存，要么都不存。

这个文件不管问不问人，那是命令行或界面的事。保存只在人要求时才做。
没有特别的决定。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ledger_hand.core.assets import UnknownAssets
from ledger_hand.core.book import ConfirmedCoin, PassageSave
from ledger_hand.core.stored import StoredTrade
from ledger_hand.flows.coin_book import coins_to_keep
from ledger_hand.flows.fingerprint import passage_fingerprint
from ledger_hand.flows.identifiers import new_identifier
from ledger_hand.flows.progress import Progress, Stage
from ledger_hand.ports import StoragePort


@dataclass(frozen=True)
class Saved:
    """存下了什么：小账里的那些买卖，和跟着存下的币。"""

    trades: tuple[StoredTrade, ...]
    coins: tuple[ConfirmedCoin, ...]


def save(progress: Progress, book: StoragePort, *, now: datetime) -> Saved:
    """这个函数把 progress 里的最终记录存进 book，保存时刻记为 now。

    举例：进度里有 2 条最终记录，now 是 2026-11-28 10:00（东八区）。
    答：Saved 里有 2 笔买卖，各有一个 hand- 开头的新编号，创建和修改时间都是 now。
    一条记录也没有，就什么都不存，不碰小账，答空的 Saved。

    什么时候出错：记录还没定稿，或 now 不带时区偏移，抛 ValueError。
    小账存不进去，抛小账的 StorageError。这两种情况都什么也没存。
    """
    if progress.stage is not Stage.DONE:
        raise ValueError(f"only final records are saved: {progress.stage.value}")
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("the current moment must be a datetime that carries an offset")
    records = progress.records
    if not records:
        return Saved((), ())
    trades = tuple(
        StoredTrade(id=new_identifier(), record=record, created_at=now, updated_at=now)
        for record in records
    )
    assets = progress.setting.assets
    coins = (
        coins_to_keep(records, assets.coins, now)
        if assets.unknown is UnknownAssets.CONFIRM_ON_THE_SPOT
        else ()
    )
    passage = PassageSave(
        fingerprint=passage_fingerprint(progress.passage),
        saved_at=now,
        trades=trades,
        coins=coins,
    )
    return Saved(book.save(passage), coins)
