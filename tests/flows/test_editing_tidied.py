"""这个文件测改买卖时，新值用中文数字说的情形。
用户的话先整理成阿拉伯数字，模型照抄的数字就等于用户说的。
发给账本的是用户的原话，不是整理后的话。
它存在是为了防中文数字读错，或原话被整理后的话顶掉。
用的是假模型和假账本，句子和数字都是编的。
"""

from __future__ import annotations

from decimal import Decimal

from tests.flows.test_editing import delete, proposed, talk, update


def test_a_new_value_said_in_number_words_is_known_once_tidied_and_proposed() -> None:
    """用户说「数量改成六百四十一」，整理后是「641」，模型照抄 641。
    应该先追问跟着改哪一个，答「total」后对 t-03 发出提案，数量 641。
    """
    (said, answered), _, ledger = talk(
        "把9月25号那笔ADA的数量改成六百四十一",
        "total",
        steps=[update(period="9月25号", asset="ADA", field="quantity", new_value="641")],
    )

    assert said.read_as is not None
    assert said.read_as.text == "把9月25号那笔ADA的数量改成641"
    assert said.edit_sent is None
    assert answered.edit_sent is not None
    assert answered.edit_sent.trade == "t-03"
    assert answered.edited is not None and answered.edited.after is not None
    assert answered.edited.after.quantity == Decimal("641")
    assert proposed(ledger) == ["propose_update"]


def test_a_change_said_in_number_words_reaches_the_ledger_as_said() -> None:
    """同样的修改，账本里记下的是用户的原话「数量改成六百四十一」，不是整理后的。"""
    words = "把9月25号那笔ADA的数量改成六百四十一"
    (_said, answered), _, ledger = talk(
        words,
        "total",
        steps=[update(period="9月25号", asset="ADA", field="quantity", new_value="641")],
    )

    assert answered.edit_sent is not None
    assert ledger.said == [words]


def test_a_deletion_said_in_number_words_reaches_the_ledger_as_said() -> None:
    """用户说「把二六年九月二十五号那笔ADA删掉」，整理成「2026年9月25号」。
    应该发出删除提案，账本里记下的是原话。
    """
    words = "把二六年九月二十五号那笔ADA删掉"
    (said,), _, ledger = talk(words, steps=[delete(period="2026年9月25号", asset="ADA")])

    assert said.read_as is not None
    assert said.read_as.text == "把2026年9月25号那笔ADA删掉"
    assert said.edit_sent is not None
    assert ledger.said == [words]
