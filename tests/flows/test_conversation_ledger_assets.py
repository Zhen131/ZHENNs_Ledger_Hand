"""这个文件测助手记账时，用账本自己的资产清单和定价的钱来核对每笔买卖。
账本里有的资产才能记，账本拿来定价的钱才能当成交价的币种。
它存在是为了防三种出错。
一是把一种钱当成另一种钱，二是漏问该问的币种，三是把账本没有的资产发出去。
用的是假模型和假账本，句子、回复和买卖都是编的。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing
from ledger_hand.core.trade import Side
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.recorded import LeftOut, RecordEnding
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_ASSETS, INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import Step, scripted_record
from tests.fakes.usdt_only import USDT_ONLY_ASSETS, usdt_only_ledger
from tests.flows.scripted_flow import copied, row, screened, table

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
EURO = Asset(
    id="asset-eur", code="EUR", name="Euro", kind=AssetKind.CASH, pricing=Pricing.CANNOT_PRICE
)
# 编的账本里只让 USD 能定价，USDT 还在，但不能拿来定价。
USD_ONLY_ASSETS = tuple(
    Asset(id=one.id, code=one.code, name=one.name, kind=one.kind, pricing=Pricing.CANNOT_PRICE)
    if one.code == "USDT"
    else one
    for one in INVENTED_ASSETS
)

SHARES = "今天15:30在IBKR买了2股MSFT，410美元一股，手续费1美元"
SHARES_ROW = row(
    side="buy",
    coin="MSFT",
    quantity="2股",
    price="410美元",
    fee="1美元",
    time="今天15:30",
    platform="IBKR",
)
ONE_BUY = "今天上午9:40在币安买了0.02 BTC，价格94900，手续费2 USDT"
ONE_BUY_ROW = row(
    side="buy",
    coin="BTC",
    quantity="0.02 BTC",
    price="94900",
    fee="2 USDT",
    time="今天上午9:40",
    platform="币安",
)


def talk(
    *said: str,
    rows: Sequence[dict[str, str]],
    ledger: FakeLedger,
    answers: list[Step] = (),  # type: ignore[assignment]
) -> list[Said]:
    """这个函数让用户依次说几句话，返回每一句得到的回应。
    模型用假的，抽取结果由 `rows` 给，账本由调用方给。
    """
    evidence = said[0].split("，")[0]
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", evidence))],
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


# --- 用美元买股票 -----------------------------------------------------------------------


def test_a_share_bought_with_dollars_is_one_proposal_priced_in_usd() -> None:
    """用户说「2股MSFT，410美元一股，手续费1美元」。
    应该发出一笔买入：MSFT、2 股、成交价 410、成交金额 820、手续费 1，币种都是 USD，
    平台 IBKR，时间 2026-11-24 15:30。账本依次被问清单、市场价，再收到提案。
    """
    ledger = FakeLedger()

    (said,) = talk(SHARES, rows=[SHARES_ROW], ledger=ledger)

    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT
    (trade,) = said.recorded.trades
    assert trade.occurred == datetime(2026, 11, 24, 15, 30, tzinfo=trade.occurred.tzinfo)
    assert (trade.side, trade.asset, trade.quote, trade.fee_asset) == (
        Side.BUY,
        "MSFT",
        "USD",
        "USD",
    )
    assert (trade.quantity, trade.price, trade.total, trade.fee) == (
        Decimal("2"),
        Decimal("410"),
        Decimal("820"),
        Decimal("1"),
    )
    assert trade.platform == "IBKR"
    assert ledger.calls == ["list_assets", "market_prices", "propose_add"]


def test_a_price_with_no_money_is_asked_about_and_the_answer_prices_the_trade() -> None:
    """用户说买 0.02 BTC，成交价 94900，没写用哪种钱。
    应该先追问定价币种，选项是 USDT、USD。答「USDT」后发出，成交金额 1898 USDT。
    """
    first, second = talk(ONE_BUY, "USDT", rows=[ONE_BUY_ROW], ledger=FakeLedger())

    assert first.recorded is not None and first.recorded.ending is RecordEnding.ASKING
    assert first.reply.startswith("[Trade 1 of 1: pricing currency]")
    assert "Answer with one of: USDT, USD." in first.reply
    assert second.recorded is not None and second.recorded.ending is RecordEnding.SENT
    (trade,) = second.recorded.trades
    assert (trade.asset, trade.quote, trade.price, trade.total) == (
        "BTC",
        "USDT",
        Decimal("94900"),
        Decimal("1898"),
    )


def test_with_usdt_the_one_money_a_price_with_no_money_is_sent_without_a_question() -> None:
    """账本里只有 USDT 能定价。
    用户说买 0.02 BTC、成交价 94900，没写用哪种钱。应该不追问，直接按 USDT 发出。
    """
    (said,) = talk(ONE_BUY, rows=[ONE_BUY_ROW], ledger=usdt_only_ledger())

    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT
    (trade,) = said.recorded.trades
    assert trade.quote == "USDT"


def test_dao_said_with_two_moneys_to_price_in_asks_which() -> None:
    """用户说「花了100刀买了0.001 BTC」，账本有两种钱能定价。
    应该追问定价币种，不发给账本。
    """
    words = "今天上午9:40花了100刀买了0.001 BTC，手续费0"
    model_row = row(
        side="buy", coin="BTC", quantity="0.001 BTC", total="100刀", fee="0", time="今天上午9:40"
    )

    (said,) = talk(words, rows=[model_row], ledger=FakeLedger(trades=()))

    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING
    assert said.reply.startswith("[Trade 1 of 1: pricing currency]")
    assert said.sent is None


def test_a_price_in_u_and_a_total_in_dollars_ask_which_money() -> None:
    """用户说成交价 90000U、总共 900 美元，两处用的钱不同。
    应该追问定价币种。
    """
    words = "今天上午9:40买了0.01 BTC，价格90000U，总共900美元，手续费0"
    model_row = row(
        side="buy",
        coin="BTC",
        quantity="0.01 BTC",
        price="90000U",
        total="900美元",
        fee="0",
        time="今天上午9:40",
    )

    (said,) = talk(words, rows=[model_row], ledger=FakeLedger())

    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING
    assert said.reply.startswith("[Trade 1 of 1: pricing currency]")


def test_a_fee_in_dao_with_two_moneys_asks_what_the_fee_was_paid_in() -> None:
    """用户说「2股MSFT，410美元一股，手续费1刀」，账本有两种钱能定价。
    应该直接发出，成交价和手续费都按 USD 记。
    这笔没有程序推断出来的字段，回复里也没有「This is a guess」。
    """
    words = "今天15:30在IBKR买了2股MSFT，410美元一股，手续费1刀"
    model_row = SHARES_ROW | {"fee": "1刀"}

    (said,) = talk(words, rows=[model_row], ledger=FakeLedger())

    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT
    (trade,) = said.recorded.trades
    assert (trade.quote, trade.fee_asset) == ("USD", "USD")
    (state,) = said.recorded.progress.trades
    assert state.record is not None and state.record.inferred == frozenset()
    assert "This is a guess" not in said.reply


def test_a_fee_in_dao_when_the_trade_names_both_moneys_is_still_asked_about() -> None:
    """用户说成交价 410 美元，总共 820 USDT，手续费 1 刀。
    应该先追问定价币种，答「美元」后还要追问手续费用哪种钱付，不去查账本的买卖列表。
    """
    words = "今天15:30在IBKR买了2股MSFT，410美元一股，总共820 USDT，手续费1刀"
    model_row = SHARES_ROW | {"total": "820 USDT", "fee": "1刀"}
    ledger = FakeLedger()

    first, second = talk(words, "美元", rows=[model_row], ledger=ledger)

    assert first.reply.startswith("[Trade 1 of 1: pricing currency]")
    assert second.recorded is not None and second.recorded.ending is RecordEnding.ASKING
    assert second.reply.startswith("[Trade 1 of 1: fee asset]")
    assert "list_trades" not in ledger.calls


# --- 一种钱不当成另一种钱 ---------------------------------------------------------------


def test_a_price_in_u_when_only_usd_prices_is_not_sent_and_never_taken_for_usd() -> None:
    """账本只能用 USD 定价，用户说「410U一股」。
    应该不把 U 当成 USD：这笔不发，记为账本不能用 USDT 定价，回复里这样说。
    """
    words = "今天15:30在IBKR买了2股MSFT，410U一股，手续费1美元"
    model_row = SHARES_ROW | {"price": "410U"}
    ledger = FakeLedger(assets=USD_ONLY_ASSETS)

    (said,) = talk(words, rows=[model_row], ledger=ledger)

    assert said.recorded is not None and said.recorded.ending is RecordEnding.NOTHING_TO_SEND
    (left,) = said.recorded.left_out
    assert (left.why, left.code) == (LeftOut.QUOTE_CANNOT_PRICE, "USDT")
    assert "Trade 1 was not sent: the ledger does not price trades in USDT." in said.reply
    assert "propose_add" not in ledger.calls


def test_a_price_in_dollars_when_only_usdt_prices_is_not_sent_and_never_taken_for_usdt() -> None:
    """账本只能用 USDT 定价，用户说「410美元一股」。
    应该不把美元当成 USDT：这笔不发，记为账本不能用 USD 定价，回复里这样说。
    """
    ledger = usdt_only_ledger()

    (said,) = talk(SHARES, rows=[SHARES_ROW], ledger=ledger)

    assert said.recorded is not None and said.recorded.ending is RecordEnding.NOTHING_TO_SEND
    (left,) = said.recorded.left_out
    assert (left.why, left.code) == (LeftOut.QUOTE_CANNOT_PRICE, "USD")
    assert "the ledger does not price trades in USD." in said.reply
    assert "propose_add" not in ledger.calls


def test_a_missing_price_is_asked_in_the_money_the_trade_is_priced_in() -> None:
    """用户说买 2 股 MSFT，手续费 1 美元，没说成交价。
    应该先追问定价币种，答「美元」后用 USD 问成交价，不提 USDT。答「410」后发出，成交金额 820。
    """
    words = "今天15:30在IBKR买了2股MSFT，手续费1美元"
    model_row = row(
        side="buy", coin="MSFT", quantity="2股", fee="1美元", time="今天15:30", platform="IBKR"
    )

    first, second, third = talk(
        words, "美元", "410", rows=[model_row], ledger=FakeLedger(), answers=[copied("410")]
    )

    assert first.reply.startswith("[Trade 1 of 1: pricing currency]")
    assert second.reply.startswith("[Trade 1 of 1: price] What was the price of one unit, in USD?")
    assert "USDT" not in second.reply
    assert third.recorded is not None and third.recorded.ending is RecordEnding.SENT
    (trade,) = third.recorded.trades
    assert (trade.quote, trade.price, trade.total) == ("USD", Decimal("410"), Decimal("820"))


# --- 账本没有的资产，和把钱当资产买 -----------------------------------------------------


def test_a_coin_known_by_name_but_not_in_the_ledger_is_named_as_said() -> None:
    """用户说买了 100 狗狗币，成交价 0.2 USDT。
    账本里没有这个资产，应该不发，回复里按用户的原话写「狗狗币」。
    """
    words = "今天上午9:40买了100狗狗币，价格0.2 USDT，手续费0"
    model_row = row(
        side="buy", coin="狗狗币", quantity="100", price="0.2 USDT", fee="0", time="今天上午9:40"
    )

    (said,) = talk(words, rows=[model_row], ledger=FakeLedger())

    assert said.recorded is not None and said.recorded.ending is RecordEnding.NOTHING_TO_SEND
    (left,) = said.recorded.left_out
    assert (left.why, left.code) == (LeftOut.NOT_IN_LEDGER, "狗狗币")
    assert "Trade 1 was not sent: the ledger has no asset 狗狗币 yet." in said.reply


def test_a_share_the_ledger_lacks_is_not_sent_and_the_user_is_asked_to_add_it() -> None:
    """用户说买了 2 股 AAPL，而账本里没有 AAPL。
    应该不发，回复请用户先去账本里添加。
    """
    words = "今天15:30在IBKR买了2股AAPL，230美元一股，手续费1美元"
    model_row = SHARES_ROW | {"coin": "AAPL", "price": "230美元"}

    (said,) = talk(words, rows=[model_row], ledger=FakeLedger())

    assert said.recorded is not None and said.recorded.ending is RecordEnding.NOTHING_TO_SEND
    (left,) = said.recorded.left_out
    assert (left.why, left.code) == (LeftOut.NOT_IN_LEDGER, "AAPL")
    assert "the ledger has no asset AAPL yet. Please add it in the ledger first." in said.reply


def test_money_the_ledger_prices_nothing_in_bought_as_an_asset_is_an_exchange() -> None:
    """用户说用 1.08 美元一个买了 100 EUR，账本里 EUR 是钱，不能定价。
    应该不发，记为换汇，回复说 EUR 是账本里的货币，不说它不是资产。
    """
    words = "今天上午9:40买了100 EUR，价格1.08美元，手续费0"
    model_row = row(
        side="buy", coin="EUR", quantity="100 EUR", price="1.08美元", fee="0", time="今天上午9:40"
    )
    ledger = FakeLedger(assets=(*INVENTED_ASSETS, EURO))

    (said,) = talk(words, rows=[model_row], ledger=ledger)

    assert said.recorded is not None and said.recorded.ending is RecordEnding.NOTHING_TO_SEND
    (left,) = said.recorded.left_out
    assert (left.why, left.code) == (LeftOut.MONEY_TRADED, "EUR")
    assert "EUR is a currency in the ledger" in said.reply
    assert "no asset" not in said.reply


def test_usdt_bought_with_dollars_is_an_exchange_and_is_not_sent() -> None:
    """用户说用美元买了 500 USDT，成交价 1 美元。
    应该不发，记为换汇，回复说账本不记货币互换。
    """
    words = "今天上午9:40用美元买了500 USDT，价格1美元，手续费0"
    model_row = row(
        side="buy", coin="USDT", quantity="500 USDT", price="1美元", fee="0", time="今天上午9:40"
    )

    (said,) = talk(words, rows=[model_row], ledger=FakeLedger())

    assert said.recorded is not None and said.recorded.ending is RecordEnding.NOTHING_TO_SEND
    (left,) = said.recorded.left_out
    assert (left.why, left.code) == (LeftOut.MONEY_TRADED, "USDT")
    assert "does not record an exchange of currencies" in said.reply


def test_money_written_after_a_number_that_the_reader_does_not_know_is_never_usdt_or_usd() -> None:
    """用户说买了 0.1 BTC，成交价 60000 欧元，账本里 EUR 不能定价。
    应该没有发给账本的买卖，这笔也没有生成记录。
    """
    words = "今天上午9:40买了0.1 BTC，价格60000欧元，手续费0"
    model_row = row(
        side="buy", coin="BTC", quantity="0.1 BTC", price="60000欧元", fee="0", time="今天上午9:40"
    )
    ledger = FakeLedger(assets=(*USDT_ONLY_ASSETS, EURO))

    (said,) = talk(words, rows=[model_row], ledger=ledger)

    assert said.recorded is not None
    assert said.sent is None
    assert "propose_add" not in ledger.calls
    (state,) = said.recorded.progress.trades
    assert state.record is None


# --- 第二道关：发出买卖时再问一次账本的清单 ---------------------------------------------


class ChangingLedger(FakeLedger):
    """这个类是假账本：资产清单第一次问是一份，第二次起换成另一份。"""

    def __init__(self, first: tuple[Asset, ...], later: tuple[Asset, ...]) -> None:
        super().__init__(assets=first)
        self._lists = [first, later]

    def list_assets(self) -> tuple[Asset, ...]:
        """这个方法记下一次调用，第一次返回前一份清单，之后返回后一份。"""
        self.calls.append("list_assets")
        return self._lists[0] if len(self._lists) == 1 else self._lists.pop(0)


def test_money_the_ledger_stopped_pricing_in_while_a_question_waited_is_not_sent() -> None:
    """用户没说手续费，被追问时账本的清单变了，只剩 USDT 能定价。
    用户答「1美元」后，应该不发，记为账本不能用 USD 定价。
    账本被问了两次清单。
    """
    words = "今天15:30在IBKR买了2股MSFT，410美元一股"
    model_row = SHARES_ROW | {"fee": ""}
    ledger = ChangingLedger(INVENTED_ASSETS, USDT_ONLY_ASSETS)

    first, second = talk(words, "1美元", rows=[model_row], ledger=ledger, answers=[copied("1美元")])

    assert first.reply.startswith("[Trade 1 of 1: fee]")
    assert second.recorded is not None and second.recorded.ending is RecordEnding.NOTHING_TO_SEND
    (left,) = second.recorded.left_out
    assert (left.why, left.code) == (LeftOut.QUOTE_CANNOT_PRICE, "USD")
    assert ledger.calls == ["list_assets", "list_assets"]


def test_a_price_in_u_and_a_total_in_dollars_when_only_usdt_prices_is_not_sent() -> None:
    """账本只能用 USDT 定价，用户说成交价 90000U、总共 900 美元。
    应该不发，记为账本不能用 USD 定价。
    """
    words = "今天上午9:40买了0.01 BTC，价格90000U，总共900美元，手续费0"
    model_row = row(
        side="buy",
        coin="BTC",
        quantity="0.01 BTC",
        price="90000U",
        total="900美元",
        fee="0",
        time="今天上午9:40",
    )
    ledger = usdt_only_ledger()

    (said,) = talk(words, rows=[model_row], ledger=ledger)

    assert said.recorded is not None and said.recorded.ending is RecordEnding.NOTHING_TO_SEND
    (left,) = said.recorded.left_out
    assert (left.why, left.code) == (LeftOut.QUOTE_CANNOT_PRICE, "USD")
    assert "propose_add" not in ledger.calls
