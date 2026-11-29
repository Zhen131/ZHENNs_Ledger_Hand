"""这个文件管一件事：算出一段话的指纹，全程序只有这一处算。

以前存过的话靠指纹认出来：指纹是这段话「比较用的样子」的 SHA-256 摘要，
写成 sha256: 加十六进制。只差空格或字符宽窄的两段话，指纹一样。
别的差别都会让指纹不一样。

这个文件不管比较用的样子怎么做，那是 core.passage_form 的事。
指纹只在比较时代表这段话，原话本身存在买卖里。
"""

from __future__ import annotations

import hashlib

from ledger_hand.core.passage_form import comparison_form

_ALGORITHM = "sha256"


def passage_fingerprint(passage: str) -> str:
    """这个函数返回一段话的指纹，共 71 个字符。

    举例：返回 sha256:3f0a…，前缀 7 个字符加 64 位十六进制。
    """
    # 不是合法 Unicode 的话也给指纹，这样拒收它的那道检查才能说出原因。
    form = comparison_form(passage).encode("utf-8", "surrogatepass")
    return f"{_ALGORITHM}:{hashlib.sha256(form).hexdigest()}"
