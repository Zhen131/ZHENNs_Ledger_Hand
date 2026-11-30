"""这个文件测一段话的指纹：前后和多出来的空格、全角半角不算差别，指纹相同。
别的差别指纹就不同，例如大小写不同、两个字之间少了一个空格。
指纹用来认出同一段话被再说了一遍。
它存在是为了防止空格、全角字符让同一句话被当成两句。
话都是编的。
"""

from __future__ import annotations

import hashlib

import pytest

from ledger_hand.flows.fingerprint import passage_fingerprint

PASSAGE = "昨天买了 0.5 ETH，价格 3420"


def test_the_fingerprint_is_the_sha256_of_the_comparison_form() -> None:
    """「昨天买了 0.5 ETH，价格 3420」的指纹，应该是「sha256:」加它比较用的样子的 SHA-256。
    这里比较用的样子，是把全角逗号写成半角逗号。整个指纹长 71 个字符。
    """
    digest = hashlib.sha256("昨天买了 0.5 ETH,价格 3420".encode()).hexdigest()

    assert passage_fingerprint(PASSAGE) == f"sha256:{digest}"
    assert len(passage_fingerprint(PASSAGE)) == 71


@pytest.mark.parametrize(
    "same", [f" {PASSAGE} ", "昨天买了  0.5　ETH，价格 3420", "昨天买了 ０.５ ＥＴＨ，价格 3420"]
)
def test_spacing_and_width_alone_keep_the_fingerprint(same: str) -> None:
    """前后多空格、中间多空格或全角空格、数字字母写成全角，指纹都应该和原话相同。"""
    assert passage_fingerprint(same) == passage_fingerprint(PASSAGE)


@pytest.mark.parametrize("other", ["昨天买了 0.5 eth，价格 3420", "昨天买了0.5 ETH，价格 3420", ""])
def test_any_other_difference_changes_the_fingerprint(other: str) -> None:
    """ETH 写成小写 eth，或「了」和数字之间少一个空格，或空字符串，
    指纹都应该和原话不同。
    """
    assert passage_fingerprint(other) != passage_fingerprint(PASSAGE)


def test_text_that_is_not_valid_unicode_still_has_one() -> None:
    """话里有不合法的 Unicode 字符（只有半边的字符）时，也应该有指纹，仍以「sha256:」开头。"""
    assert passage_fingerprint("a\ud800").startswith("sha256:")
