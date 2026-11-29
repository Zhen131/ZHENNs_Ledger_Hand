"""这个文件管一件事：调用失败、等一等可能就好时，再试一次。

RetryingModel 包住任何一个模型接口。
超时、被限流、服务器出错这三种失败会重试，每次等的时间翻倍。
举例：第一次等 1 秒、重试 3 次，三次等的是 1、2、4 秒。
次数用完，就把最后一次的错误原样抛出。

等也没用的失败（连不上、找不到模型、回的格式不对）马上抛出。
状态码 400 到 499 的服务器出错也马上抛出：服务器说请求本身不对，再发还是不对。
429 是唯一值得等的 4xx，它有自己的一种失败。
「连不上」故意不重试：它表示模型服务没开，人该马上知道。
等待用的是传进来的函数，所以测试只记下等了多久，不真等。
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence

from ledger_hand.ports import (
    ChatItem,
    JsonSchema,
    Message,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    ModelPort,
    ModelReply,
    Picture,
    ToolReply,
    ToolSpec,
)

RETRYABLE = frozenset(
    {ModelErrorKind.TIMED_OUT, ModelErrorKind.RATE_LIMITED, ModelErrorKind.SERVER_ERROR}
)

# 服务器叫等多久，最多肯等 60 秒。
# 按分钟计的限流最常见，一分钟内就解除，值得让人看着程序等。
# 更长的（按小时或按天的配额）马上交回，并带着要等多久，免得页面忙上好几分钟。
LONGEST_ASKED_WAIT_SECONDS = 60.0


def worth_retrying(error: ModelError) -> bool:
    """这个函数判断一个错误等一等有没有可能好。

    举例：超时（TIMED_OUT）答 True。
    举例：SERVER_ERROR 而状态码是 403（请求被拒），答 False。
    举例：连不上（UNREACHABLE），答 False。

    什么样的错误值得等：种类在 RETRYABLE 里，而且状态码不在 400 到 499。
    """
    if error.kind not in RETRYABLE:
        return False
    request_refused = error.status is not None and 400 <= error.status <= 499
    return not (error.kind is ModelErrorKind.SERVER_ERROR and request_refused)


class RetryingModel:
    """这个类是一个模型接口，它在 RETRYABLE 里那几种失败后，把 inner 再调一次。

    retries 是最多重试几次（0 或更大的整数），first_wait_seconds 是第一次等几秒。
    sleep 是传进来的等待函数，测试用它代替真等。

    什么时候出错：retries 不是 0 或更大的整数，或 first_wait_seconds 不是
    0 或更大的有限数，创建时抛 ValueError。
    """

    def __init__(
        self,
        inner: ModelPort,
        *,
        retries: int,
        first_wait_seconds: float,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if isinstance(retries, bool) or not isinstance(retries, int) or retries < 0:
            raise ValueError("retries must be a whole number, 0 or more")
        if isinstance(first_wait_seconds, bool) or not isinstance(first_wait_seconds, int | float):
            raise ValueError("first_wait_seconds must be a number")
        if not math.isfinite(first_wait_seconds) or first_wait_seconds < 0:
            raise ValueError("first_wait_seconds must be a finite number, 0 or more")
        self._inner = inner
        self._retries = retries
        self._first_wait = first_wait_seconds
        self._sleep = sleep

    def chat(
        self,
        messages: Sequence[Message],
        *,
        reply_schema: JsonSchema | None = None,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        """这个方法发一次聊天，遇到值得等的失败就重试。"""
        return self._tried(
            lambda: self._inner.chat(messages, reply_schema=reply_schema, parameters=parameters)
        )

    def chat_with_pictures(
        self,
        messages: Sequence[Message],
        pictures: Sequence[Picture],
        *,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        """这个方法发一次带图片的聊天，遇到值得等的失败就重试。"""
        return self._tried(
            lambda: self._inner.chat_with_pictures(messages, pictures, parameters=parameters)
        )

    def chat_with_tools(
        self,
        items: Sequence[ChatItem],
        tools: Sequence[ToolSpec],
        *,
        parameters: ModelParameters | None = None,
    ) -> ToolReply:
        """这个方法发一次带工具的聊天，遇到值得等的失败就重试。"""
        return self._tried(lambda: self._inner.chat_with_tools(items, tools, parameters=parameters))

    def _tried[R](self, call: Callable[[], R]) -> R:
        """这个方法调用 call，遇到值得等的失败就等一等再调。

        什么时候出错：不值得等，或重试次数用完，把最后一次的 ModelError 原样抛出。
        """
        attempt = 0
        while True:
            try:
                return call()
            except ModelError as error:
                wait = self._wait_before_retry(error, attempt)
                if wait is None:
                    raise
            self._sleep(wait)
            attempt += 1

    def _wait_before_retry(self, error: ModelError, attempt: int) -> float | None:
        """这个方法算出出错后要等几秒再试，不该再试就返回 None。

        举例：first_wait 是 1 秒，第 3 次出错（attempt 为 2）又没有服务器的指示，答 4.0 秒。
        举例：服务器叫等 30 秒，答 30.0 秒。服务器叫等 120 秒，超过 60 秒的上限，答 None。

        被限流时，服务器说了要等多久（retry_after_seconds），就照它说的等，不用翻倍的时间。
        但最多只等到 LONGEST_ASKED_WAIT_SECONDS 秒。
        要等更久的不等，马上抛错，错误里仍带着那个时间，好告诉人多久后再试。
        每等一次，不管哪一种，都算一次重试。
        """
        if not worth_retrying(error) or attempt >= self._retries:
            return None
        asked = error.retry_after_seconds
        if asked is None:
            return self._first_wait * 2**attempt
        return asked if asked <= LONGEST_ASKED_WAIT_SECONDS else None
