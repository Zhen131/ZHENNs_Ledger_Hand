"""这个文件管一件事：一笔买卖的时间能用哪些时区名字，每个名字对应哪个时区。

名字必须和时区数据库列出的名字一个字母不差。
另外还不能是账本不认的那几个名字。其余一律拒绝，哪怕 Python 自己能读。
有的磁盘不分大小写，"europe/budapest" 或 "FACTORY" 也能读到文件。
但账本只认标准写法，别的写法记的买卖一律拒绝。

名字清单只从时区数据库读一次，之后记住。
ZoneInfo 读时区规则用的是同一个数据库。读它是 core 允许自己看外界的唯一一处，
因为时区规则别处没有。时钟和机器自己的时区仍然不读。

这个文件不管时间怎么换算。
没有特别的决定。
"""

from __future__ import annotations

import functools
from zoneinfo import ZoneInfo, available_timezones

# 这三个名字时区数据库可能列出，但不是任何地方的时区，所以买卖时间不能用。
# 有的系统里 "localtime" 会读到机器自己的时区，core 绝不能读。
# "Factory" 和 "posixrules" 只是数据库里的文件，账本运行时不认，用了就拒绝。
NOT_ZONE_NAMES = frozenset({"localtime", "Factory", "posixrules"})


@functools.cache
def _taken_names() -> frozenset[str]:
    return frozenset(available_timezones()) - NOT_ZONE_NAMES


def is_zone_name(name: object) -> bool:
    """这个函数回答：name 是不是恰好是买卖时间能用的时区名字之一。"""
    return isinstance(name, str) and name in _taken_names()


def zone_named(name: str) -> ZoneInfo:
    """这个函数返回名字恰好是 name 的那个时区。

    什么时候出错：name 不是认的时区名字，抛 ValueError。
    """
    if not is_zone_name(name):
        raise ValueError(f"not a time zone name: {name!r}")
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError) as error:
        raise ValueError(f"not a time zone name: {name!r}") from error
