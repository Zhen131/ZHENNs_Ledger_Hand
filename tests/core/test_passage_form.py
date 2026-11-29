"""这个文件测把一段话折成比较写法的那个函数 `comparison_form`。
它存在是为了防两种出错。
一是只差空白或全角半角的两段话被当成不同的话。
二是差了大小写、标点、数字的两段话被当成同一段。
"""

from __future__ import annotations

import pytest

from ledger_hand.core.passage_form import comparison_form

PASSAGE = "昨天买了 0.5 ETH，价格 3420"


@pytest.mark.parametrize(
    "same",
    [
        PASSAGE,
        f"  {PASSAGE}\n",
        "昨天买了   0.5\tETH，价格  3420",
        "昨天买了　0.5 ETH，价格 3420",
        "昨天买了 ０.５ ＥＴＨ，价格 ３４２０",
        "昨天买了 0.5 ETH,价格 3420",
        "\t昨天买了\n\n0.5  ＥＴＨ，价格　　3420 ",
    ],
)
def test_spacing_and_width_alone_give_the_same_form(same: str) -> None:
    """每一种只差空白、全角半角的写法，折出来都和原话 `昨天买了 0.5 ETH，价格 3420` 一样。"""
    assert comparison_form(same) == comparison_form(PASSAGE)


@pytest.mark.parametrize(
    "other",
    [
        "昨天买了 0.5 eth，价格 3420",
        "昨天买了0.5 ETH，价格 3420",
        "昨天买了 0.5 ETH。价格 3420",
        "昨天买了 0.6 ETH，价格 3420",
        "昨天买了 0.5 ETH，价格 3420！",
        "昨天买了 0.5 ETH，价格 3420²",
        "今天买了 0.5 ETH，价格 3420",
    ],
)
def test_any_other_difference_gives_another_form(other: str) -> None:
    """每一种别的差别，折出来都和原话不一样。
    例如小写 `eth`、`0.6`、「买了」后少一个空格、逗号换成句号。
    还有末尾多一个叹号、3420 后多一个上标 ²、昨天换成今天。
    """
    assert comparison_form(other) != comparison_form(PASSAGE)


def test_only_full_and_half_width_characters_are_folded() -> None:
    """只有全角、半角的字被折成普通写法。
    半角片假名 `ｱｲ` 变成 `アイ`，全角的 `￠１００` 变成 `¢100`。
    带圈的 ①、上标的 ²、连写的 ﬁ 保持原样。
    """
    assert comparison_form("ｱｲ ① ² ﬁ") == "アイ ① ² ﬁ"
    assert comparison_form("￠１００") == "¢100"


def test_the_form_is_plain_text_with_single_spaces_and_nothing_around_it() -> None:
    """折出来的话两头没有空白，中间的空白只留一个空格。
    全是空白的话，和空字符串一样，折出来是空字符串。
    """
    assert comparison_form("　 a \t\n b　") == "a b"
    assert comparison_form("") == ""
    assert comparison_form(" 　\t") == ""


def test_text_that_is_not_valid_unicode_is_kept_as_it_is() -> None:
    """话里夹着残缺的字符（`\\ud800`，不是合法的 Unicode）时，它原样留着，不报错。"""
    assert comparison_form("a\ud800 b") == "a\ud800 b"
