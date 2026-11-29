"""这个文件测数后面那句「一个」的说法（「一股」「每个」「each」），和把它去掉后读剩下的数。
它存在是为了防止「412.5美元一股」里的「一股」被当成数的一部分。
也防止「一个」去掉后，剩下的数读成别的值。
读数本身怎么读，由 `test_numbers.py` 管。
"""

from __future__ import annotations

import pytest

from ledger_hand.core.numbers import NotANumber, is_per_one, per_one_readings, read_number

UNITS = ("股", "share", "shares")


@pytest.mark.parametrize(
    "text",
    [
        "一股",
        "每股",
        "一个",
        "每个",
        "一枚",
        "一颗",
        "一個",
        " 一股 ",
        "each",
        " Each",
        "per share",
        "a share",
        "per coin",
        "a token",
    ],
)
def test_one_a_piece_word_after_a_figure_is_per_one(text: str) -> None:
    """「一股」「每个」「一個」「each」「per share」「a token」这些说法，都算「一个」。
    两头多一个空格、英文大小写不同，也一样算。
    """
    assert is_per_one(text, UNITS)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "股",
        "个",
        "一股左右",
        "一个一个",
        "一个转到冷钱包",
        "两股",
        "一",
        "each one",
        "per",
        "a",
        "per meter",
        "每",
    ],
)
def test_anything_else_is_not_per_one(text: str) -> None:
    """别的话都不算「一个」，原因各不相同。例如空字符串、只有量词的「股」、开头是「两」的「两股」。
    还有后面多了字的「一股左右」「each one」，只有开头没有量词的「一」「per」。
    还有量词不认得的「per meter」。
    """
    assert not is_per_one(text, UNITS)


def test_a_counter_the_caller_does_not_pass_is_not_taken() -> None:
    """调用方没传「股」和 share 时，「一个」还算，「一股」和 `per share` 就不算了。"""
    assert is_per_one("一个")
    assert not is_per_one("一股")
    assert not is_per_one("per share")


def test_reading_a_number_is_not_changed_by_it() -> None:
    """把「412.5美元一股」交给 `read_number`，结果是「不是数」。
    它不会把「一股」当成数的一部分，读出一个别的数来。
    """
    assert isinstance(read_number("412.5美元一股", extra_units=UNITS), NotANumber)


# --- 把头上或尾上的「一个」去掉，读剩下的部分 ---


def readings_of(
    text: str, units: tuple[str, ...] = ()
) -> tuple[list[tuple[str, str | None]], bool]:
    """这个函数给出 `per_one_readings` 对 `text` 读出的各个值和单位，再加上它说有没有「一个」。"""
    found, said = per_one_readings(text, units, UNITS)
    return [(str(one.reading.value), one.reading.unit) for one in found], said


@pytest.mark.parametrize(
    ("text", "units", "expected"),
    [
        ("一个65000", (), [("65000", None)]),
        ("65000一个", (), [("65000", None)]),
        ("412.5美元一股", ("美元",), [("412.5", "美元")]),
        ("一股70.5美元", ("美元",), [("70.5", "美元")]),
        ("每股69.5美元", ("美元",), [("69.5", "美元")]),
        ("2650 USDT一个", (), [("2650", "USDT")]),
        ("412.5 USD each", ("USD",), [("412.5", "USD")]),
        ("412.5 USD per share", ("USD",), [("412.5", "USD")]),
        ("30万一个", (), [("300000", None)]),
        ("十一个", (), [("10", None)]),
        ("六万五一个", (), [("65000", None)]),
    ],
)
def test_the_rest_after_one_a_piece_is_read(
    text: str, units: tuple[str, ...], expected: list[tuple[str, str | None]]
) -> None:
    """去掉头上或尾上的「一个」后，剩下的读成期望的值和单位，并且说有「一个」。
    例如「412.5美元一股」读出 412.5 美元，「30万一个」读出 300000，「十一个」读出 10。
    """
    assert readings_of(text, units) == (expected, True)


@pytest.mark.parametrize(
    "text", ["一个", "一 个", "一个ETH", "一个65000左右", "一个65000一个", "each"]
)
def test_an_a_piece_with_nothing_read_beside_it_is_still_said(text: str) -> None:
    """整段只有「一个」，或剩下的部分读不出确定的数时，没有读法，但还是说有「一个」。
    例如「一个」「each」，「一个ETH」「一个65000左右」「一个65000一个」。
    """
    assert readings_of(text) == ([], True)


@pytest.mark.parametrize("text", ["65000", "一BTC", "1个", "30万一", "一", "一万", "一共6000"])
def test_a_text_without_an_a_piece_at_either_end_gives_nothing(text: str) -> None:
    """两头都没有「一个」的话，没有读法，也不说有「一个」。
    例如「65000」「一BTC」「1个」「30万一」「一万」「一共6000」。
    """
    assert readings_of(text, ("BTC",)) == ([], False)


def test_where_the_number_read_stands_leaves_the_a_piece_and_the_spaces_out() -> None:
    """「一个 65000 」里读出的数，位置从 3 到 8（从 0 数起，不含 8），正好是 65000。
    「一个」和两头的空格都不算在里面。
    """
    found, _ = per_one_readings("一个 65000 ", (), UNITS)

    assert [(one.start, one.end) for one in found] == [(3, 8)]


def test_the_whole_text_is_never_read() -> None:
    """整段「30万一个」交给 `read_number`，读出的结果和「30万」不同。
    但去掉「一个」后读剩下的，只给出「30万」的 300000，不给整段读出的那个。
    """
    assert read_number("30万一个") != read_number("30万")
    assert readings_of("30万一个") == ([("300000", None)], True)
