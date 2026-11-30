"""这个文件测助手遇到含糊的钱字（「美金」「刀」「$」「bucks」）时怎么定币种。
2026-11-25 产品负责人定的规矩：先跟这笔买卖自己写明的钱走。
没写明，就用账本里这个资产最近一天买卖的钱，并标为推断的。
推断不了就追问。例如没有买卖、查不到买卖、最近一天用了两种钱，
或那种钱不是能定价的 USDT 或美元。记账页不推断。
USDT 和美元从不互相顶替，其他钱要账本里有才算。
每条测试对应定规矩时例表的一行，名字里的数字是行号。用的是假模型，数字都是编的。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from ledger_hand.core.ledger_records import TradeFacts
from ledger_hand.core.trade import Inferred, InferredFrom, TradeRecord
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.recorded import LeftOut, RecordEnding
from ledger_hand.flows.recording import start
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import Step, scripted_record
from tests.flows.scripted_flow import copied, row, screened, table
from tests.flows.vague_money_books import bing, ding, ji, jia, wu, yi

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
GUESS = "This is a guess"
_BUDAPEST = ZoneInfo(INVENTED_ZONE)
ETH_LAST = InferredFrom(
    trade_id="t-eth",
    occurred=datetime(2026, 8, 3, 10, 0, tzinfo=_BUDAPEST),
    money="USDT",
    asset="ETH",
)
MSFT_LAST = InferredFrom(
    trade_id="t-msft",
    occurred=datetime(2026, 8, 5, 16, 0, tzinfo=_BUDAPEST),
    money="USD",
    asset="MSFT",
)
ASKS_QUOTE = "[Trade 1 of 1: pricing currency]"


def talk(
    *said: str,
    rows: Sequence[dict[str, str]],
    ledger: FakeLedger,
    answers: Sequence[Step] = (),
) -> list[Said]:
    """这个函数让用户依次说几句话，返回每一句得到的回应。"""
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", said[0][:6]))],
        extraction=[table(*rows)],
        answers=answers,
    )
    state = AssistantChat()
    seen = []
    for words in said:
        result = say(
            state,
            words,
            model=model,
            ledger=ledger,
            now=INVENTED_NOW,
            zone=INVENTED_ZONE,
            max_steps=6,
        )
        seen.append(result)
        state = result.state
    return seen


def one(said: str, cells: dict[str, str], ledger: FakeLedger) -> Said:
    """这个函数让用户说一句话，抽取结果的各格由 `cells` 给，返回这一句的回应。"""
    (result,) = talk(said, rows=[row(**cells)], ledger=ledger)
    return result


def records(said: Said) -> list[TradeRecord | None]:
    """这个函数取出回应里每笔买卖的记录，没有算出记录的是 `None`。"""
    assert said.recorded is not None
    return [state.record for state in said.recorded.progress.trades]


def sent(said: Said) -> tuple[TradeFacts, ...]:
    """这个函数检查回应是已经发出，并返回发出的买卖。"""
    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT, said.reply
    return said.recorded.trades


def asked_quote(said: Said, ledger: FakeLedger) -> None:
    """这个函数检查回应是在追问定价币种：没有发出，账本也没收到提案。"""
    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING, said.reply
    assert said.reply.startswith(ASKS_QUOTE), said.reply
    assert said.sent is None
    assert "propose_add" not in ledger.calls


def not_guessed(record: TradeRecord | None) -> None:
    """这个函数检查这笔记录的币种不是推断出来的，也没有参照账本里的哪一笔。"""
    assert record is not None
    assert record.inferred == frozenset()
    assert record.inferred_from is None


ETH_BUY = {"side": "buy", "coin": "ETH", "quantity": "0.5个ETH", "time": "今天上午10点"}
MSFT_BUY = {"side": "buy", "coin": "MSFT", "quantity": "3股MSFT", "time": "今天15:30"}


# --- 这笔买卖自己写明了钱（第 1 到 7 行） -----------------------------------------


def test_row_01_usdt_said_is_usdt() -> None:
    """成交价写「2400 USDT」，手续费 0。
    应该发出，成交价币种和手续费币种都是 USDT，不是推断的，回复里没有推断的提示。
    """
    said = one(
        "今天上午10点买了0.5个ETH，价格2400 USDT，手续费0",
        ETH_BUY | {"price": "2400 USDT", "fee": "0"},
        jia(),
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.fee_asset) == ("USDT", "USDT")
    not_guessed(records(said)[0])
    assert GUESS not in said.reply


def test_row_02_u_said_is_usdt() -> None:
    """成交价写「2400U」。
    应该发出，币种是 USDT，不是推断的，回复里没有推断的提示。
    """
    said = one(
        "今天上午10点买了0.5个ETH，价格2400U，手续费0",
        ETH_BUY | {"price": "2400U", "fee": "0"},
        jia(),
    )

    (trade,) = sent(said)
    assert trade.quote == "USDT"
    not_guessed(records(said)[0])
    assert GUESS not in said.reply


def test_row_03_dollars_said_are_usd_with_the_fee() -> None:
    """每股「400美元」，手续费「1美元」。
    应该发出，成交价和手续费都是 USD，不是推断的。
    """
    said = one(
        "今天15:30买了3股MSFT，每股400美元，手续费1美元",
        MSFT_BUY | {"price": "400美元", "fee": "1美元"},
        jia(),
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.fee_asset) == ("USD", "USD")
    not_guessed(records(said)[0])
    assert GUESS not in said.reply


def test_row_04_usd_said_is_usd() -> None:
    """成交价写「400 USD一股」，手续费 0。
    应该发出，币种是 USD，不是推断的。
    """
    said = one(
        "今天15:30买了3股MSFT，400 USD一股，手续费0",
        MSFT_BUY | {"price": "400 USD", "fee": "0"},
        jia(),
    )

    (trade,) = sent(said)
    assert trade.quote == "USD"
    not_guessed(records(said)[0])
    assert GUESS not in said.reply


def test_row_05_meijin_follows_the_usdt_the_price_names() -> None:
    """成交金额写「30美金」，成交价写「2400 USDT」。
    美金跟着 USDT 走：币种 USDT，成交金额 30，成交价 2400，不是推断的。
    不用去查账本的买卖列表，也没有单位和币种不符的问题。
    """
    ledger = jia()
    said = one(
        "今天上午10点花了30美金买ETH，成交均价2400 USDT，手续费0",
        {
            "side": "buy",
            "coin": "ETH",
            "total": "30美金",
            "price": "2400 USDT",
            "fee": "0",
            "time": "今天上午10点",
        },
        ledger,
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.total, trade.price) == ("USDT", Decimal(30), Decimal(2400))
    not_guessed(records(said)[0])
    assert GUESS not in said.reply
    assert "list_trades" not in ledger.calls
    assert said.recorded is not None
    assert all(
        issue.kind.name != "UNIT_NOT_THE_PRICE_CURRENCY" for issue in said.recorded.progress.issues
    )


def test_row_06_dao_follows_the_usdt_the_fee_names() -> None:
    """成交价写「2400刀」，手续费写「0.5 USDT」。
    刀跟着手续费的 USDT 走：成交价和手续费币种都是 USDT，不是推断的。
    """
    said = one(
        "今天上午10点买了0.5个ETH，价格2400刀，手续费0.5 USDT",
        ETH_BUY | {"price": "2400刀", "fee": "0.5 USDT"},
        jia(),
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.fee_asset) == ("USDT", "USDT")
    not_guessed(records(said)[0])
    assert GUESS not in said.reply


def test_row_07_dao_follows_the_dollars_the_fee_names() -> None:
    """成交价写「400刀」，手续费写「1美元」。
    刀跟着手续费的美元走：成交价和手续费币种都是 USD，不是推断的。
    """
    said = one(
        "今天15:30买了3股MSFT，每股400刀，手续费1美元",
        MSFT_BUY | {"price": "400刀", "fee": "1美元"},
        jia(),
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.fee_asset) == ("USD", "USD")
    not_guessed(records(said)[0])
    assert GUESS not in said.reply


# --- 没写明钱，看账本里的上一笔（第 8 到 12 行） ---------------------------------


def test_row_08_meijin_alone_is_the_usdt_of_eth_s_last_trade_marked_a_guess() -> None:
    """成交金额写「30美金」，成交价「2400」没写币种，买的是 ETH。
    应该按账本里 ETH 上一笔的 USDT 发出，标为推断的，回复里说明这一点。
    账本的买卖列表只查了一次。
    """
    ledger = jia()
    said = one(
        "今天上午10点花了30美金买了ETH，均价2400，手续费0",
        {
            "side": "buy",
            "coin": "ETH",
            "total": "30美金",
            "price": "2400",
            "fee": "0",
            "time": "今天上午10点",
        },
        ledger,
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.fee_asset) == ("USDT", "USDT")
    record = records(said)[0]
    assert record is not None
    assert record.inferred == frozenset({Inferred.QUOTE})
    assert record.inferred_from == ETH_LAST
    assert (
        "Trade 1: the money you said may mean USDT or the US dollar, so it is priced in USDT, "
        "the currency of the last ETH trade in the ledger. This is a guess; check it before "
        "you confirm."
    ) in said.reply
    assert ledger.calls.count("list_trades") == 1


def test_row_09_dao_for_price_and_fee_is_the_usd_of_msft_s_last_trade_both_guessed() -> None:
    """买 MSFT，成交价「400刀」、手续费「1刀」都没写明币种。
    应该按 MSFT 上一笔的 USD 发出，成交价币种和手续费币种都标为推断的。
    """
    said = one(
        "今天15:30买了3股MSFT，每股400刀，手续费1刀",
        MSFT_BUY | {"price": "400刀", "fee": "1刀"},
        jia(),
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.fee_asset) == ("USD", "USD")
    record = records(said)[0]
    assert record is not None
    assert record.inferred == frozenset({Inferred.QUOTE, Inferred.FEE_COIN})
    assert record.inferred_from == MSFT_LAST
    assert (
        "Trade 1: the money you said may mean USDT or the US dollar, so it is priced in USD "
        "and its fee is taken in USD, the currency of the last MSFT trade in the ledger. This "
        "is a guess; check it before you confirm."
    ) in said.reply


def test_row_10_btc_takes_the_money_of_its_latest_day() -> None:
    """买 BTC，成交价「60000美金」。
    账本里 BTC 前一天用 USD、后一天用 USDT，应该取最近一天的 USDT，标为推断的。
    """
    said = one(
        "今天上午10点买了0.01个BTC，价格60000美金，手续费0",
        {
            "side": "buy",
            "coin": "BTC",
            "quantity": "0.01个BTC",
            "price": "60000美金",
            "fee": "0",
            "time": "今天上午10点",
        },
        jia(),
    )

    (trade,) = sent(said)
    assert trade.quote == "USDT"
    record = records(said)[0]
    assert record is not None and record.inferred_from is not None
    assert record.inferred_from.trade_id == "t-btc-usdt"
    assert GUESS in said.reply


def test_row_11_bucks_is_the_usd_of_msft_s_last_trade() -> None:
    """用英文说买 3 股 MSFT，成交价「400 bucks」。
    应该按 MSFT 上一笔的 USD 发出，币种标为推断的。
    """
    said = one(
        "Bought 3 MSFT shares at 400 bucks each today at 15:30, fee 0",
        {
            "side": "buy",
            "coin": "MSFT",
            "quantity": "3 MSFT shares",
            "price": "400 bucks",
            "fee": "0",
            "time": "today at 15:30",
        },
        jia(),
    )

    (trade,) = sent(said)
    assert trade.quote == "USD"
    record = records(said)[0]
    assert record is not None and record.inferred == frozenset({Inferred.QUOTE})
    assert GUESS in said.reply


def test_row_12_dollar_sign_is_the_usdt_of_eth_s_last_trade() -> None:
    """用英文说买 0.5 ETH，成交价「$2400」。
    应该按 ETH 上一笔的 USDT 发出，标为推断的。
    """
    said = one(
        "Bought 0.5 ETH at $2400 today at 10:00, fee 0",
        {
            "side": "buy",
            "coin": "ETH",
            "quantity": "0.5 ETH",
            "price": "$2400",
            "fee": "0",
            "time": "today at 10:00",
        },
        jia(),
    )

    (trade,) = sent(said)
    assert trade.quote == "USDT"
    record = records(said)[0]
    assert record is not None and record.inferred_from == ETH_LAST
    assert GUESS in said.reply


# --- 无从推断，追问（第 13 到 19 行） -------------------------------------------


def test_row_13_dot_with_no_trade_is_asked_about() -> None:
    """买 DOT，成交价「5美金」，账本里 DOT 没有过买卖。
    应该追问定价币种，不发出，账本的买卖列表查了一次。
    """
    ledger = jia()
    said = one(
        "今天上午10点买了2个DOT，价格5美金，手续费0",
        {
            "side": "buy",
            "coin": "DOT",
            "quantity": "2个DOT",
            "price": "5美金",
            "fee": "0",
            "time": "今天上午10点",
        },
        ledger,
    )

    asked_quote(said, ledger)
    assert ledger.calls.count("list_trades") == 1


def test_row_14_pep_with_no_trade_is_asked_about() -> None:
    """买 PEP 股票，每股「$150」，账本里 PEP 没有过买卖。
    应该追问定价币种，账本的买卖列表查了一次。
    """
    ledger = jia()
    said = one(
        "今天15:30买了1股PEP，每股$150，手续费0",
        {
            "side": "buy",
            "coin": "PEP",
            "quantity": "1股PEP",
            "price": "$150",
            "fee": "0",
            "time": "今天15:30",
        },
        ledger,
    )

    asked_quote(said, ledger)
    assert ledger.calls.count("list_trades") == 1


def test_row_15_a_ledger_whose_trades_cannot_be_had_is_not_guessed_from() -> None:
    """账本查买卖列表一定失败，用户说买 ETH、成交价「2400刀」。
    应该追问定价币种，不去推断。账本的买卖列表只查了一次。
    """
    ledger = ding()
    said = one(
        "今天上午10点买了0.5个ETH，价格2400刀，手续费0",
        ETH_BUY | {"price": "2400刀", "fee": "0"},
        ledger,
    )

    asked_quote(said, ledger)
    assert ledger.calls.count("list_trades") == 1


def test_row_16_sol_s_latest_day_used_two_moneys_so_it_is_asked_about() -> None:
    """买 SOL，成交价「150刀」，账本里 SOL 最近一天既用 USDT 又用 USD。
    应该追问定价币种。
    """
    ledger = wu()
    said = one(
        "今天上午10点买了2个SOL，价格150刀，手续费0",
        {
            "side": "buy",
            "coin": "SOL",
            "quantity": "2个SOL",
            "price": "150刀",
            "fee": "0",
            "time": "今天上午10点",
        },
        ledger,
    )

    asked_quote(said, ledger)


def test_row_17_ko_last_bought_for_euros_is_never_guessed_as_euros() -> None:
    """买 KO，每股「60美金」，账本里 KO 上一笔用的是欧元。
    应该追问定价币种，不把美金当成欧元。
    """
    ledger = yi()
    said = one(
        "今天15:30买了3股KO，每股60美金，手续费0",
        {
            "side": "buy",
            "coin": "KO",
            "quantity": "3股KO",
            "price": "60美金",
            "fee": "0",
            "time": "今天15:30",
        },
        ledger,
    )

    asked_quote(said, ledger)


def test_row_18_msft_s_dollars_no_longer_pricing_are_never_swapped_for_usdt() -> None:
    """账本里 USD 已经不能定价，用户说买 MSFT、每股「400美金」。
    MSFT 上一笔用的是 USD。应该追问定价币种，不换成 USDT。
    """
    ledger = bing()
    said = one(
        "今天15:30买了3股MSFT，每股400美金，手续费0",
        MSFT_BUY | {"price": "400美金", "fee": "0"},
        ledger,
    )

    asked_quote(said, ledger)


def test_row_19_with_usdt_the_one_money_dao_is_still_guessed_and_marked() -> None:
    """账本里只剩 USDT 能定价，用户说买 ETH、成交价「2400刀」。
    应该按 USDT 发出，币种标为推断的。
    """
    said = one(
        "今天上午10点买了0.5个ETH，价格2400刀，手续费0",
        ETH_BUY | {"price": "2400刀", "fee": "0"},
        bing(),
    )

    (trade,) = sent(said)
    assert trade.quote == "USDT"
    record = records(said)[0]
    assert record is not None and record.inferred == frozenset({Inferred.QUOTE})
    assert GUESS in said.reply


# --- 一句话里两笔以上（第 20 到 23b 行） ---------------------------------------


def test_row_20_the_second_trade_does_not_follow_the_first_trade_s_usdt() -> None:
    """一句话两笔：ETH 成交价「2400 USDT」，MSFT 每股「400刀」。
    第二笔不跟第一笔的 USDT，按 MSFT 上一笔的 USD 发出并标为推断的。
    回复只提第 2 笔，第 1 笔不是推断的。
    """
    said = talk(
        "今天上午10点买了0.5个ETH，价格2400 USDT，手续费0；下午3点买了3股MSFT，每股400刀，手续费0",
        rows=[
            ETH_BUY | {"price": "2400 USDT", "fee": "0"},
            {**MSFT_BUY, "time": "下午3点", "price": "400刀", "fee": "0"},
        ],
        ledger=jia(),
    )[0]

    first, second = sent(said)
    assert (first.quote, second.quote) == ("USDT", "USD")
    eth, msft = records(said)
    not_guessed(eth)
    assert msft is not None and msft.inferred_from == MSFT_LAST
    assert "Trade 2: the money you said" in said.reply
    assert "Trade 1: the money you said" not in said.reply


def test_row_21_dollars_copied_into_the_eth_row_s_cell_neither_count_nor_stand_in_the_way() -> None:
    """两笔：MSFT「400美元」，ETH「2400刀」，抽取时把「美元」抄进了 ETH 那行的币种格。
    应该是 MSFT 用 USD，ETH 仍按它上一笔的 USDT 发出并标为推断的。
    回复只提第 2 笔。
    """
    said = talk(
        "下午3点买了3股MSFT，每股400美元，手续费0；4点买了0.5个ETH，价格2400刀，手续费0",
        rows=[
            {**MSFT_BUY, "time": "下午3点", "price": "400美元", "fee": "0"},
            {
                **ETH_BUY,
                "time": "4点",
                "price": "2400刀",
                "fee": "0",
                "price_currency": "美元",
            },
        ],
        ledger=jia(),
    )[0]

    first, second = sent(said)
    assert (first.quote, second.quote) == ("USD", "USDT")
    msft, eth = records(said)
    not_guessed(msft)
    assert eth is not None and eth.inferred_from == ETH_LAST
    assert "Trade 2: the money you said" in said.reply
    assert "Trade 1: the money you said" not in said.reply


def test_row_22_usdt_left_in_the_account_does_not_belong_to_the_trade() -> None:
    """话里提到「账户里还剩500 USDT」，买的是 MSFT、每股「400刀」。
    币种格里抄进了 USDT，但它不属于这笔买卖，应该按 MSFT 上一笔的 USD 发出并标为推断的。
    """
    said = one(
        "账户里还剩500 USDT，今天15:30买了3股MSFT，每股400刀，手续费0",
        MSFT_BUY | {"price": "400刀", "fee": "0", "price_currency": "USDT"},
        jia(),
    )

    (trade,) = sent(said)
    assert trade.quote == "USD"
    record = records(said)[0]
    assert record is not None and record.inferred_from == MSFT_LAST
    assert GUESS in said.reply


def test_row_23_ada_said_with_dao_after_two_trades_named_outright_is_its_own_last_money() -> None:
    """三笔：ETH「2400 USDT」，MSFT「400美元」，ADA「0.5刀」。
    应该依次发出 USDT、USD、USDT。
    只有第 3 笔 ADA 的币种标为推断的，回复也只提第 3 笔。
    """
    said = talk(
        "今天上午10点买了0.5个ETH，价格2400 USDT，手续费0；下午3点买了3股MSFT，每股400美元，"
        "手续费0；4点买了100个ADA，价格0.5刀，手续费0",
        rows=[
            ETH_BUY | {"price": "2400 USDT", "fee": "0"},
            {**MSFT_BUY, "time": "下午3点", "price": "400美元", "fee": "0"},
            {
                "side": "buy",
                "coin": "ADA",
                "quantity": "100个ADA",
                "price": "0.5刀",
                "fee": "0",
                "time": "4点",
            },
        ],
        ledger=jia(),
    )[0]

    trades = sent(said)
    assert [trade.quote for trade in trades] == ["USDT", "USD", "USDT"]
    eth, msft, ada = records(said)
    not_guessed(eth)
    not_guessed(msft)
    assert ada is not None and ada.inferred == frozenset({Inferred.QUOTE})
    assert "Trade 3: the money you said" in said.reply
    assert "Trade 1: the money you said" not in said.reply
    assert "Trade 2: the money you said" not in said.reply


def test_row_23a_pep_does_not_follow_the_first_trade_s_usdt() -> None:
    """两笔：ETH「2400 USDT」，PEP 每股「150刀」，PEP 没有过买卖。
    应该追问第 2 笔的定价币种，什么也不发。第 1 笔不是推断的，第 2 笔还没有记录。
    """
    ledger = jia()
    said = talk(
        "今天上午10点买了0.5个ETH，价格2400 USDT，手续费0；下午3点买了1股PEP，每股150刀，手续费0",
        rows=[
            ETH_BUY | {"price": "2400 USDT", "fee": "0"},
            {
                "side": "buy",
                "coin": "PEP",
                "quantity": "1股PEP",
                "price": "150刀",
                "fee": "0",
                "time": "下午3点",
            },
        ],
        ledger=ledger,
    )[0]

    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING
    assert said.reply.startswith("[Trade 2 of 2: pricing currency]"), said.reply
    eth, pep = records(said)
    not_guessed(eth)
    assert pep is None
    assert "propose_add" not in ledger.calls


def test_row_23b_a_fee_taken_in_a_coin_names_no_money() -> None:
    """成交金额「30美金」，成交价「2400」，手续费「0.0002个ETH」。
    手续费用的是币，不算写明了钱。
    应该成交价币种按账本里 ETH 上一笔的 USDT、手续费币种 ETH 发出，只有成交价币种标为推断的。
    """
    said = one(
        "今天上午10点花了30美金买了ETH，均价2400，手续费0.0002个ETH",
        {
            "side": "buy",
            "coin": "ETH",
            "total": "30美金",
            "price": "2400",
            "fee": "0.0002个ETH",
            "time": "今天上午10点",
        },
        jia(),
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.fee_asset) == ("USDT", "ETH")
    record = records(said)[0]
    assert record is not None and record.inferred == frozenset({Inferred.QUOTE})
    assert GUESS in said.reply


# --- 两种钱都写了（第 24 到 26 行） ---------------------------------------------


def test_row_24_a_price_in_usdt_and_a_fee_in_dollars_are_each_kept() -> None:
    """成交价「2400 USDT」，手续费「1美元」。
    应该成交价币种 USDT、手续费币种 USD 各自保留，不是推断的。
    """
    said = one(
        "今天上午10点买了0.5个ETH，价格2400 USDT，手续费1美元",
        ETH_BUY | {"price": "2400 USDT", "fee": "1美元"},
        jia(),
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.fee_asset) == ("USDT", "USD")
    not_guessed(records(said)[0])
    assert GUESS not in said.reply


def test_row_25_a_price_in_usdt_and_a_total_in_dollars_ask_which() -> None:
    """成交价「2400 USDT」，成交金额「1200美元」，两处钱不同。
    应该追问定价币种。
    """
    ledger = jia()
    said = one(
        "今天上午10点买了0.5个ETH，价格2400 USDT，总共1200美元，手续费0",
        ETH_BUY | {"price": "2400 USDT", "total": "1200美元", "fee": "0"},
        ledger,
    )

    asked_quote(said, ledger)


def test_row_26_dao_beside_both_moneys_said_is_asked_about_not_guessed() -> None:
    """成交价「2400U」，手续费「1美元」，成交金额「1200刀」。
    应该追问定价币种，不查账本的买卖列表去推断。
    """
    ledger = jia()
    said = one(
        "今天上午10点买了0.5个ETH，价格2400U，手续费1美元，总共1200刀",
        ETH_BUY | {"price": "2400U", "fee": "1美元", "total": "1200刀"},
        ledger,
    )

    asked_quote(said, ledger)
    assert "list_trades" not in ledger.calls


# --- 其他的钱，看账本里有没有（第 27 到 31 行） ---------------------------------


EURO_WORDS = (
    "Trade 1 was not sent: the ledger has no currency EUR yet, so this trade cannot be "
    "recorded. Please add it in the ledger first."
)


def test_row_27_euros_the_ledger_lacks_are_not_sent_and_said_so() -> None:
    """成交价写「2200欧元」，账本里没有 EUR。
    应该不发，记为账本里没有 EUR 这种钱，回复里这样说，也不说它是没有的资产。
    """
    ledger = jia()
    said = one(
        "今天上午10点买了0.5个ETH，价格2200欧元，手续费0",
        ETH_BUY | {"price": "2200欧元", "fee": "0"},
        ledger,
    )

    assert said.recorded is not None
    assert said.recorded.ending is RecordEnding.NOTHING_TO_SEND, said.reply
    (left,) = said.recorded.left_out
    assert (left.why, left.code) == (LeftOut.MONEY_NOT_IN_LEDGER, "EUR")
    assert EURO_WORDS in said.reply
    assert "no asset" not in said.reply
    assert "propose_add" not in ledger.calls


def test_row_28_ou_is_euros_and_meijin_does_not_follow_them() -> None:
    """成交金额「50欧」，成交价「400美金」，账本里没有 EUR。
    应该不发，记为账本里没有 EUR，回复里这样说。
    """
    ledger = jia()
    said = one(
        "今天上午10点花了50欧买了0.12股MSFT，一股400美金，手续费0",
        {
            "side": "buy",
            "coin": "MSFT",
            "quantity": "0.12股MSFT",
            "total": "50欧",
            "price": "400美金",
            "fee": "0",
            "time": "今天上午10点",
        },
        ledger,
    )

    assert said.recorded is not None
    assert said.recorded.ending is RecordEnding.NOTHING_TO_SEND, said.reply
    (left,) = said.recorded.left_out
    assert (left.why, left.code) == (LeftOut.MONEY_NOT_IN_LEDGER, "EUR")
    assert EURO_WORDS in said.reply
    assert "propose_add" not in ledger.calls


def test_row_29_euros_the_ledger_prices_in_are_taken() -> None:
    """账本里 EUR 能定价，成交价写「2200欧元」。
    应该发出，成交价币种和手续费币种都是 EUR，不是推断的。
    """
    said = one(
        "今天上午10点买了0.5个ETH，价格2200欧元，手续费0",
        ETH_BUY | {"price": "2200欧元", "fee": "0"},
        yi(),
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.fee_asset) == ("EUR", "EUR")
    not_guessed(records(said)[0])
    assert GUESS not in said.reply


def test_row_30_with_no_dollar_in_the_ledger_dao_is_still_guessed_and_marked() -> None:
    """账本里没有 USD，成交价写「2400刀」，买的是 ETH。
    应该按 USDT 发出，币种标为推断的。
    """
    said = one(
        "今天上午10点买了0.5个ETH，价格2400刀，手续费0",
        ETH_BUY | {"price": "2400刀", "fee": "0"},
        ji(),
    )

    (trade,) = sent(said)
    assert trade.quote == "USDT"
    record = records(said)[0]
    assert record is not None and record.inferred == frozenset({Inferred.QUOTE})
    assert GUESS in said.reply


def test_row_31_dollars_said_with_no_dollar_in_the_ledger_are_not_sent() -> None:
    """账本里没有 USD，成交价写「2400美元」。
    应该不发，记为账本里没有 USD，回复里这样说。
    """
    ledger = ji()
    said = one(
        "今天上午10点买了0.5个ETH，价格2400美元，手续费0",
        ETH_BUY | {"price": "2400美元", "fee": "0"},
        ledger,
    )

    assert said.recorded is not None
    assert said.recorded.ending is RecordEnding.NOTHING_TO_SEND, said.reply
    (left,) = said.recorded.left_out
    assert (left.why, left.code) == (LeftOut.MONEY_NOT_IN_LEDGER, "USD")
    assert "the ledger has no currency USD yet" in said.reply
    assert "propose_add" not in ledger.calls


# --- 英文（第 32、33 行） ---------------------------------------------------------


def test_row_32_dollars_in_english_are_usd() -> None:
    """用英文说成交价「400 dollars」、手续费「1 dollar」。
    应该发出，两处币种都是 USD，不是推断的。
    """
    said = one(
        "Bought 3 MSFT shares at 400 dollars each today at 15:30, fee 1 dollar",
        {
            "side": "buy",
            "coin": "MSFT",
            "quantity": "3 MSFT shares",
            "price": "400 dollars",
            "fee": "1 dollar",
            "time": "today at 15:30",
        },
        jia(),
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.fee_asset) == ("USD", "USD")
    not_guessed(records(said)[0])
    assert GUESS not in said.reply


def test_row_33_bucks_follow_the_usdt_the_price_names() -> None:
    """用英文说成交金额「30 bucks」，成交价「2400 USDT」。
    bucks 跟着 USDT 走：币种 USDT，成交金额 30，不是推断的。
    """
    said = one(
        "Spent 30 bucks on ETH at 2400 USDT today at 10:00, fee 0",
        {
            "side": "buy",
            "coin": "ETH",
            "total": "30 bucks",
            "price": "2400 USDT",
            "fee": "0",
            "time": "today at 10:00",
        },
        jia(),
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.total) == ("USDT", Decimal(30))
    not_guessed(records(said)[0])
    assert GUESS not in said.reply


# --- 保持原样（第 34、35 行） -----------------------------------------------------


def test_row_34_no_word_for_money_is_asked_about_and_the_ledger_is_not_looked_at() -> None:
    """成交价只写「2400」，没有任何钱字。
    应该追问定价币种，不查账本的买卖列表。
    """
    ledger = jia()
    said = one(
        "今天上午10点买了0.5个ETH，价格2400，手续费0",
        ETH_BUY | {"price": "2400", "fee": "0"},
        ledger,
    )

    asked_quote(said, ledger)
    assert "list_trades" not in ledger.calls


def test_row_35_the_record_page_s_table_reads_dao_as_usdt_with_nothing_guessed() -> None:
    """记账页拿到成交价「2400刀」。
    应该成交价币种和手续费币种都是 USDT，没有标为推断的。
    """
    passage = "今天上午10点买了0.5个ETH，价格2400刀，手续费0"
    model = RoutedModel(
        screen=[screened(("spot_trade", "今天上午10点"))],
        extraction=[table(row(**ETH_BUY, price="2400刀", fee="0"))],
    )

    progress = start(passage, model, now=INVENTED_NOW, zone=INVENTED_ZONE)

    (record,) = progress.records
    assert (record.quote, record.fee_coin) == ("USDT", "USDT")
    not_guessed(record)


# --- 回答里带了钱（第 36 到 40 行）-----------------------------------------------------
#
# 例表把这几行写成「花了30 USDT买ETH → 问成交价」。
# 只说了成交金额时，程序会先问数量。
# 所以下面的买卖都先说好数量。模型不抄成交金额，只把钱抄进定价币种那一格。
# 这样被问的就是成交价。

ETH_ASKED_PRICE = {
    "side": "buy",
    "coin": "ETH",
    "quantity": "0.0125个ETH",
    "fee": "0",
    "time": "今天上午10点",
}
SAID_USDT = "今天上午10点花了30 USDT买了0.0125个ETH，手续费0"
SAID_MEIJIN = "今天上午10点花了30美金买了0.0125个ETH，手续费0"


def test_row_36_dollars_answered_for_a_trade_in_usdt_are_asked_about_with_both_said() -> None:
    """用户说花了 30 USDT 买 ETH，被问成交价后答「2400美元」。
    应该再追问定价币种，回复里同时说出之前的 USDT 和现在的 2400 美元，成交价仍是空的。
    """
    first, second = talk(
        SAID_USDT,
        "2400美元",
        rows=[ETH_ASKED_PRICE | {"price_currency": "USDT"}],
        ledger=jia(),
        answers=[copied("2400美元")],
    )

    assert first.reply.startswith("[Trade 1 of 1: price]"), first.reply
    assert second.recorded is not None and second.recorded.ending is RecordEnding.ASKING
    assert second.reply.startswith(ASKS_QUOTE), second.reply
    assert "Before, this trade was priced in USDT; now you said 2400 美元." in second.reply
    (state,) = second.recorded.progress.trades
    assert state.draft.price is None
    assert state.draft.quote == "USDT"


def test_row_36_then_usdt_keeps_usdt_and_asks_the_price_again() -> None:
    """上一条追问币种后，用户答「USDT」。
    应该保留 USDT，再问一次成交价，成交价仍是空的。
    """
    *_, third = talk(
        SAID_USDT,
        "2400美元",
        "USDT",
        rows=[ETH_ASKED_PRICE | {"price_currency": "USDT"}],
        ledger=jia(),
        answers=[copied("2400美元")],
    )

    assert third.reply.startswith("[Trade 1 of 1: price]"), third.reply
    assert third.recorded is not None
    (state,) = third.recorded.progress.trades
    assert (state.draft.quote, state.draft.price) == ("USDT", None)


def test_row_37_dao_answered_follows_the_trade_s_usdt() -> None:
    """花了 30 USDT 买 ETH，被问成交价后答「2400刀」。
    刀跟着这笔的 USDT 走：发出，币种 USDT，成交价 2400，不是推断的，也没查账本的买卖列表。
    """
    ledger = jia()
    _, second = talk(
        SAID_USDT,
        "2400刀",
        rows=[ETH_ASKED_PRICE | {"price_currency": "USDT"}],
        ledger=ledger,
        answers=[copied("2400刀")],
    )

    (trade,) = sent(second)
    assert (trade.quote, trade.price) == ("USDT", Decimal(2400))
    not_guessed(records(second)[0])
    assert GUESS not in second.reply
    assert "list_trades" not in ledger.calls


def test_row_38_usdt_answered_for_a_guessed_usdt_takes_the_mark_away() -> None:
    """「30美金」买 ETH 被推断成 USDT，被问成交价后用户答「2400 USDT」。
    应该发出，币种 USDT，推断的标记没有了。
    """
    first, second = talk(
        SAID_MEIJIN,
        "2400 USDT",
        rows=[ETH_ASKED_PRICE | {"price_currency": "美金"}],
        ledger=jia(),
        answers=[copied("2400 USDT")],
    )

    assert first.reply.startswith("[Trade 1 of 1: price]"), first.reply
    (trade,) = sent(second)
    assert trade.quote == "USDT"
    not_guessed(records(second)[0])
    assert GUESS not in second.reply


def test_row_39_dollars_answered_for_a_guessed_usdt_are_asked_about() -> None:
    """「30美金」买 ETH 被推断成 USDT，被问成交价后用户答「2400美元」。
    应该追问定价币种，回复里提到原来的 USDT 是按账本上一笔推断的，什么也不发。
    """
    _, second = talk(
        SAID_MEIJIN,
        "2400美元",
        rows=[ETH_ASKED_PRICE | {"price_currency": "美金"}],
        ledger=jia(),
        answers=[copied("2400美元")],
    )

    assert second.recorded is not None and second.recorded.ending is RecordEnding.ASKING
    assert second.reply.startswith(ASKS_QUOTE), second.reply
    assert "USDT (a guess from the ledger's last trade)" in second.reply
    assert second.sent is None


def test_row_40_dollars_chosen_make_the_trade_usd_and_take_the_mark_away() -> None:
    """同样答「2400美元」后被追问币种，用户选「美元」。
    应该发出，币种 USD，成交价 2400，推断的标记没有了。
    """
    *_, third = talk(
        SAID_MEIJIN,
        "2400美元",
        "美元",
        rows=[ETH_ASKED_PRICE | {"price_currency": "美金"}],
        ledger=jia(),
        answers=[copied("2400美元")],
    )

    (trade,) = sent(third)
    assert (trade.quote, trade.price) == ("USD", Decimal(2400))
    not_guessed(records(third)[0])
    assert GUESS not in third.reply


# --- 平台名字（第 41 行） -----------------------------------------------------------


def test_row_41_ouyi_is_a_platform_not_euros() -> None:
    """话里的「欧易」是平台名，不是欧元。
    成交价写「2400 USDT」，应该发出，币种 USDT，平台记为欧易，不是推断的。
    """
    said = one(
        "今天上午10点在欧易买了0.5个ETH，价格2400 USDT，手续费0",
        ETH_BUY | {"price": "2400 USDT", "fee": "0", "platform": "欧易"},
        jia(),
    )

    (trade,) = sent(said)
    assert (trade.quote, trade.platform) == ("USDT", "欧易")
    not_guessed(records(said)[0])
    assert GUESS not in said.reply
