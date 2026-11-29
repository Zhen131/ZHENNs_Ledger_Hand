"""这个文件读服务器回的 Retry-After 头，也就是它叫我们再等多久才能重新发。

这个头有两种写法：几秒（Retry-After: 2），或者一个日期。
日期按传进来的当前时间算，已经过去的日期算不用等。
两种都不是，或者没有这个头，就返回 None：服务器没说，调用方照自己的办法等。

带小数点的秒数（1.5）也收：有的服务会这么发，读了没有损失。
小数点前超过 9 位（约 31 年以上）的，一律读成 LONGEST_READ_SECONDS。
没人真想等那么久，但它肯定表示「短时间内别来」。

这个文件只读这个头，要不要真等那么久，由 retry.py 定。
"""

from __future__ import annotations

import re
from datetime import UTC
from email.utils import parsedate_to_datetime

RETRY_AFTER_HEADER = "retry-after"
LONGEST_READ_SECONDS = 999_999_999.0

_SECONDS = re.compile(r"0*([0-9]+)(?:\.[0-9]+)?")


def seconds_to_wait(value: str | None, now: float) -> float | None:
    """这个函数算出 Retry-After 的值要我们等几秒，没说就返回 None。

    举例：value 是 "2"，答 2.0 秒。
    举例：value 是 "1.5"，答 1.5 秒。
    举例：value 是一个已经过去的日期，答 0.0 秒。
    举例：value 是 "soon"，读不懂，答 None。
    """
    if value is None:
        return None
    text = value.strip()
    number = _SECONDS.fullmatch(text)
    if number is not None:
        return LONGEST_READ_SECONDS if len(number.group(1)) > 9 else float(text)
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if when.tzinfo is None:
        # HTTP 日期一律是 GMT，但老式写法不带时区，所以这里补上。
        when = when.replace(tzinfo=UTC)
    return max(0.0, when.timestamp() - now)
