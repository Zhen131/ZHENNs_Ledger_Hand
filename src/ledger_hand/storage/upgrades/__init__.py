"""这个文件列出小账的升级脚本，按编号排好，每个脚本管从一个版本升到下一个。

第 n 号脚本把版本 n - 1 的小账升到版本 n，第一号把空文件变成版本 1 的小账。
它们按顺序跑，每个脚本放在自己的一次事务里。
提交过的脚本永远不改，因为它写出的小账可能在任何地方。
要改表，就加一个下一号的新脚本，登记进 UPGRADES，并给它造出的版本再加一份黄金样例。

每个脚本是一个文件 upgrade_NNNN.py，里面有 NUMBER 和它要跑的 SQL 语句 STATEMENTS。
写小账的版本号、和「这是本程序的小账」的记号，由跑脚本的 book_file 去做，脚本不管。
"""

from __future__ import annotations

from dataclasses import dataclass

from ledger_hand.storage.upgrades import upgrade_0001


@dataclass(frozen=True)
class Upgrade:
    """这个类是一步升级：它升到哪个版本，以及用哪些语句升。"""

    number: int
    statements: tuple[str, ...]


UPGRADES: tuple[Upgrade, ...] = (Upgrade(upgrade_0001.NUMBER, upgrade_0001.STATEMENTS),)
