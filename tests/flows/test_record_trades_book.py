"""这个文件测命令行脚本带着小账时的三件事：问完后存下、列出已存的买卖、导出。
小账是手自己存在本机的那份买卖记录。
每次都用编的话、假模型，数据文件夹放在临时目录里；工作目录是另一个空文件夹，要一直保持为空。
不带 `--save`、`--list`、`--export` 时脚本和以前一样，那部分测试在 `test_record_trades.py` 里。
它存在是为了防存、列、导出这三步出错，或者把文件写到不该写的地方。
"""

from __future__ import annotations

import io
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from ledger_hand.export.file_name import backup_file_name
from ledger_hand.flows.progress import Tuning
from ledger_hand.settings import DATA_DIRECTORY_VARIABLE, DataPlaces, SettingsError
from scripts import record_trades
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import NOW, ZONE, row, screened, table

TWO_TRADES = "今天下午 3 点买了 0.5 ETH，又卖了 2 个 SOL，价格 150"
TWO_ROWS = table(
    row(side="buy", coin="ETH", quantity="0.5 ETH", time="今天下午 3 点"),
    row(side="sell", coin="SOL", quantity="2 个", price="150"),
)
SPOT = screened(("spot_trade", "买了 0.5 ETH"))
ANSWERS = ["3420", "none", "0.2 USDT", "昨天下午 4 点"]
LATER = NOW + timedelta(hours=1)


def two_trades() -> RoutedModel:
    """这个函数造一个假模型，把那句话读成买 0.5 ETH、卖 2 SOL 两笔，都缺几格。"""
    return RoutedModel(screen=[SPOT], extraction=[TWO_ROWS])


@pytest.fixture
def places(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> DataPlaces:
    """这个固定配置在临时目录里给出数据文件夹的位置。
    它另造一个空文件夹，当工作目录。
    """
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    return DataPlaces(tmp_path / "data")


def run(
    arguments: list[str],
    places: DataPlaces | None,
    *,
    stdin: str = "",
    model: RoutedModel | None = None,
    now: datetime = NOW,
) -> tuple[int, str]:
    """这个函数用 `arguments` 和 `stdin` 跑一遍脚本，当前时间是 `now`，返回状态码和显示的文字。"""
    out = io.StringIO()
    status = record_trades.main(
        arguments,
        stdin=io.StringIO(stdin),
        out=out,
        model=model or RoutedModel(),
        tuning=Tuning(),
        now=now,
        zone=ZONE,
        places=places,
    )
    return status, out.getvalue()


def everything_in(folder: Path) -> list[str]:
    """这个函数列出 `folder` 里所有文件和子文件夹的相对路径，排好序。"""
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*"))


def record_and_save(places: DataPlaces, *answers: str) -> tuple[int, str]:
    """这个函数带 `--save` 记那段话，按顺序给出 `answers` 里的回答，返回状态码和显示的文字。"""
    return run(
        ["--save", "--answers", "-", TWO_TRADES],
        places,
        stdin="\n".join(answers) + "\n",
        model=two_trades(),
    )


def test_records_are_listed_then_one_removed_then_saved_listed_and_exported(
    places: DataPlaces, tmp_path: Path
) -> None:
    """从记两笔、删掉第 2 笔、存下、列出、导出，到再导出一次，整条路走一遍。
    存下的只有第 1 笔（买 0.5 ETH，成交价 3420，成交金额 1710，手续费 0 USDT）。
    导出的文件里只有 ETH，第二次导出说没有新的可导；走完工作目录仍是空的。
    """
    status, shown = record_and_save(places, *ANSWERS, "remove 2", "done", "save")

    assert status == record_trades.DONE
    asked = shown.index("Save 1 record(s) to the book?")
    assert shown.index("Records:") < shown.index("> remove 2") < asked
    assert shown.index("1 record(s); nothing is saved yet.") < asked
    assert "> save" in shown[asked:]
    assert "saved 1 record(s):" in shown

    status, listed = run(["--list"], places)

    assert status == 0
    assert "1. hand-" in listed
    assert ": buy 0.5 ETH at 3420, total 1710 (total worked out), fee 0 USDT," in listed
    assert "saved 2026-10-07T21:00:00+02:00; not exported" in listed
    assert "1 trade(s) saved; 1 not exported yet." in listed
    assert "SOL" not in listed

    status, exported = run(["--export"], places, now=LATER)

    assert status == 0
    assert "exported: the file was written and its trades are marked as exported" in exported
    assert "1 trade(s) in it" in exported
    file = places.exports / backup_file_name(LATER)
    trades = json.loads(file.read_text(encoding="utf-8"))["ledgerData"]["trades"]
    assert [trade["assetSymbol"] for trade in trades] == ["ETH"]

    status, listed = run(["--list"], places)

    assert "exported 2026-10-07T22:00:00+02:00" in listed
    assert "1 trade(s) saved; 0 not exported yet." in listed

    status, again = run(["--export"], places, now=LATER + timedelta(seconds=5))

    assert status == 0
    assert "nothing_new: there is nothing new to export" in again
    assert everything_in(places.directory) == [
        "exports",
        str(Path("exports", backup_file_name(LATER))),  # 路径按本机系统的写法
        "ledger-hand-book.sqlite3",
    ]
    assert list((tmp_path / "work").iterdir()) == []


@pytest.mark.parametrize("last", [[], ["no"], ["later"], ["  "]])
def test_without_the_answer_save_nothing_is_saved(places: DataPlaces, last: list[str]) -> None:
    """问「存不存」时，没有回答，或回答「no」「later」、只答空格，都不存。
    脚本说什么都没留，状态码 1，再列出来是 0 笔。
    """
    status, shown = record_and_save(places, *ANSWERS, "done", *last)

    assert status == record_trades.NOTHING_KEPT
    assert "Save 2 record(s) to the book?" in shown
    assert "not saved: nothing was kept" in shown
    _, listed = run(["--list"], places)
    assert "0 trade(s) saved; 0 not exported yet." in listed


@pytest.mark.parametrize("said", ["save", "SAVE", " yes ", "y", "存", "保存"])
def test_these_answers_save(places: DataPlaces, said: str) -> None:
    """问「存不存」时，回答「save」「SAVE」「 yes 」「y」「存」「保存」任一个。
    两笔都存下，状态码 0。
    """
    status, _ = record_and_save(places, *ANSWERS, "done", said)

    assert status == 0
    _, listed = run(["--list"], places)
    assert "2 trade(s) saved" in listed


def test_the_same_passage_again_is_reminded_and_not_held_back(places: DataPlaces) -> None:
    """同一段话已经存过，再记一次时，先提醒它 2026-10-07 存过、2 笔，然后照样往下问。
    提醒出现在第一个追问之前；这次回答「no」，所以状态码 1。
    """
    record_and_save(places, *ANSWERS, "done", "save")

    status, shown = record_and_save(places, *ANSWERS, "done", "no")

    assert status == record_trades.NOTHING_KEPT
    reminder = shown.index("Reminder: this passage, or one that differs from it only in spacing")
    assert "was saved on 2026-10-07, 2 trade(s)" in shown
    assert reminder < shown.index("[Trade 1 of 2: price]")


def test_records_dropped_are_not_asked_about(places: DataPlaces) -> None:
    """整段话被放弃（答「cancel」）时，不再问存不存，状态码 1。"""
    status, shown = record_and_save(places, "3420", "cancel")

    assert status == record_trades.NOTHING_KEPT
    assert "Save" not in shown


def test_a_book_that_cannot_be_used_stops_with_its_own_status(places: DataPlaces) -> None:
    """数据文件夹的位置上放着一个普通文件，小账打不开时，列出、导出、存下三种都停下。
    它们都给状态码 4，并说小账出错、打不开。
    """
    places.directory.parent.mkdir(parents=True, exist_ok=True)
    places.directory.write_text("a file where the data folder should be", encoding="utf-8")

    for arguments in (["--list"], ["--export"], ["--save", "--answers", "-", TWO_TRADES]):
        status, shown = run(arguments, places, model=two_trades())
        assert status == record_trades.BOOK_FAILED == 4, arguments
        assert "the book failed: inaccessible:" in shown, arguments


def test_an_export_that_is_refused_says_why_and_keeps_nothing(places: DataPlaces) -> None:
    """存下的买卖按时区算，日期比导出当天还晚（导出的时间早了 3 天）时，导出被拒绝。
    脚本说明原因，状态码 1，导出文件夹没有建出来。
    """
    record_and_save(places, *ANSWERS, "done", "save")

    status, shown = run(["--export"], places, now=NOW - timedelta(days=3))

    assert status == record_trades.NOTHING_KEPT
    assert "refused: the trades cannot be exported as they are" in shown
    assert "a trade's date, in its own time zone, is after today: hand-" in shown
    assert not places.exports.exists()


def test_a_data_folder_setting_that_is_refused_stops_the_script(
    places: DataPlaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    """数据文件夹的设置被拒绝时，列出和存下两种都不开始。
    它们都给状态码 2，并说设置被拒绝。
    """

    def refused() -> DataPlaces:
        raise SettingsError(f"{DATA_DIRECTORY_VARIABLE}: refused (staged)")

    monkeypatch.setattr(record_trades, "load_data_places", refused)

    for arguments in (["--list"], ["--save", TWO_TRADES]):
        status, shown = run(arguments, None, model=two_trades())
        assert status == record_trades.CANNOT_START, arguments
        assert "setting refused" in shown


def test_the_data_folder_is_read_from_the_setting(
    places: DataPlaces, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """没有直接给数据文件夹时，脚本读环境设置里的位置。
    小账文件就建在那个位置，工作目录里没有东西。
    """
    monkeypatch.setenv(DATA_DIRECTORY_VARIABLE, str(tmp_path / "named"))

    status, shown = run(["--list"], None)

    assert status == 0
    assert (tmp_path / "named" / "ledger-hand-book.sqlite3").is_file()
    assert list((tmp_path / "work").iterdir()) == []


def test_without_an_option_no_book_is_opened_and_no_folder_made(
    places: DataPlaces, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """三个选项都不带时，脚本不开小账、不问存不存，也不建数据文件夹，状态码 0。"""
    monkeypatch.setenv(DATA_DIRECTORY_VARIABLE, str(tmp_path / "named"))

    status, shown = run(
        ["--answers", "-", TWO_TRADES], None, stdin="\n".join(ANSWERS), model=two_trades()
    )

    assert status == 0
    assert "2 record(s); nothing is saved yet." in shown
    assert "Save" not in shown
    assert not (tmp_path / "named").exists()
    assert not places.directory.exists()
    assert list((tmp_path / "work").iterdir()) == []


def test_saving_listing_and_exporting_are_one_at_a_time(places: DataPlaces) -> None:
    """`--save` 和 `--list` 一起给时，命令行参数出错，脚本以退出码 2 结束。"""
    with pytest.raises(SystemExit) as raised:
        run(["--save", "--list"], places)

    assert raised.value.code == 2
