"""这个文件测用户问现金的话：在问模型之前就由程序认出来，用程序固定的话回答。
助手查不了现金。程序没认出来，模型又没查任何东西就答出一个钱数。
这时模型的话要让位给同样那段固定话。
它存在是为了防助手凭空说出一个余额。用的是假模型，话都是编的。
"""

from __future__ import annotations

import pytest

from ledger_hand.assistant.outcome import Ending
from ledger_hand.core.cash_words import CashAsk
from ledger_hand.core.ledger_records import Asset, AssetKind, MoneyAmount, Pricing
from ledger_hand.flows.assistant_record import RECORD_VERSION, entry_for
from ledger_hand.flows.cash_question import CASH_WORDS, caught, withheld_cash
from ledger_hand.flows.conversation import AssistantChat, Route, WordsBy, say
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_ASSETS, INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import LedgerError, LedgerErrorKind, Message, Role, ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.fakes.usdt_only import usdt_only_ledger
from tests.flows.scripted_flow import copied, table
from tests.flows.test_conversation import NO_FEE, NO_FEE_ROW, RECORD, SPOT, talk

EURO = Asset(
    id="asset-eur", code="EUR", name="Euro", kind=AssetKind.CASH, pricing=Pricing.CAN_PRICE
)


def words(text: str) -> ToolReply:
    return ToolReply(text=text, calls=(), record=scripted_record())


def calls(name: str) -> ToolReply:
    return ToolReply(text="", calls=(ToolCall(name=name, arguments={}),), record=scripted_record())


def said_once(text: str, model: RoutedModel, ledger: FakeLedger | None = None):  # type: ignore[no-untyped-def]
    return say(
        AssistantChat(),
        text,
        model=model,
        ledger=ledger or FakeLedger(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("我还有多少USDT", CashAsk.LEFT),
        ("现金余额是多少", CashAsk.CASH),
        ("How much USD did I deposit?", CashAsk.DEPOSIT),
        ("Do I still have cash to buy more BTC?", CashAsk.CASH),
    ],
)
def test_a_question_about_cash_is_answered_by_the_program_and_the_model_is_not_asked(
    text: str, kind: CashAsk
) -> None:
    """四句话各跑一次：「我还有多少USDT」「现金余额是多少」，
    「How much USD did I deposit?」「Do I still have cash to buy more BTC?」。
    都应该由程序用固定的话回答，模型一次没被叫，也没去查持仓和合计。
    """
    model = RoutedModel()
    ledger = FakeLedger()

    said = said_once(text, model, ledger)

    assert said.route is Route.CASH
    assert said.cash is kind
    assert said.reply == CASH_WORDS
    assert said.turn is None and said.recorded is None and said.edited is None
    assert said.words_by is WordsBy.PROGRAM
    assert said.well_ended
    assert model.tools.steps_left == 0
    assert "positions" not in ledger.calls and "period_summary" not in ledger.calls
    assert said.state.chat.items == (
        Message(Role.USER, text),
        Message(Role.ASSISTANT, CASH_WORDS),
    )


def test_the_fixed_words_say_it_cannot_be_looked_up_where_to_look_and_no_figure() -> None:
    """固定的那段话说了三件事：现在查不了现金，余额在账本首页，也不会从买卖里算出数。
    话里一个数字也没有。
    """
    assert "cannot look up cash" in CASH_WORDS
    assert "home page" in CASH_WORDS
    assert "will not work a figure out from your trades" in CASH_WORDS
    assert not any(character.isdigit() for character in CASH_WORDS)


def test_the_ledger_is_asked_for_its_cash_only_for_the_shape_of_what_is_still_had() -> None:
    """账本里有欧元。「现金是多少」直接认出是问现金，不去问账本。
    「我还剩多少Euro」和「How much EUR do I have left?」认成问还剩多少，各问了账本一次资产清单。
    """
    ledger = FakeLedger(assets=(*INVENTED_ASSETS, EURO))

    assert caught("现金是多少", ledger) is CashAsk.CASH
    assert ledger.calls == []
    assert caught("我还剩多少Euro", ledger) is CashAsk.LEFT
    assert caught("How much EUR do I have left?", ledger) is CashAsk.LEFT
    assert ledger.calls == ["list_assets", "list_assets"]


def test_a_coin_still_held_is_not_cash_and_goes_to_the_model() -> None:
    """用户问「我现在还有多少BTC」。BTC 是持有的币，不是现金，应该交给模型去查持仓，答完为止。"""
    model = RoutedModel(tools=[calls("get_positions"), words("You hold BTC.")])

    said = said_once("我现在还有多少BTC", model)

    assert said.route is Route.MODEL
    assert said.cash is None
    assert said.turn is not None and said.turn.ending is Ending.ANSWERED


def test_a_ledger_that_cannot_be_asked_still_leaves_the_base_words() -> None:
    """账本问不了时，「我还有多少USDT」仍认成问还剩多少。
    「我还有多少Euro」要靠账本的资产清单才认得出，这时认不出，答 `None`。
    """
    failing = FakeLedger(failure=LedgerError(LedgerErrorKind.UNREACHABLE, "X", "gone"))

    assert caught("我还有多少USDT", failing) is CashAsk.LEFT
    assert caught("我还有多少Euro", failing) is None


def test_while_a_question_waits_a_question_about_cash_is_its_answer_as_before() -> None:
    """买卖没说手续费，助手正在追问时，用户回「现金余额是多少」。
    这一句当作对追问的回答。
    不会被当成现金问题：这次走的是回答的路，回复也不是固定的现金话。
    """
    (first, second), _, _ = talk(
        NO_FEE,
        "现金余额是多少",
        tools=[RECORD],
        screen=[SPOT],
        extraction=[table(NO_FEE_ROW)],
        answers=[copied("")],
        ledger=usdt_only_ledger(),
    )

    assert first.state.recording is not None
    assert second.route is Route.ANSWER
    assert second.cash is None
    assert second.reply != CASH_WORDS


# --- 后面那道检查 ---------------------------------------------------------


@pytest.mark.parametrize(
    "reply",
    [
        "你还有 50 USDT。",
        "You have $50 left.",
        "你账上大概有5U",
        "余额是五十美元",
        "You still have 20 EUR.",
    ],
)
def test_a_figure_beside_a_money_with_nothing_looked_up_gives_way_to_the_fixed_words(
    reply: str,
) -> None:
    """用户说「帮我看一下账户情况」，模型什么都没查就答一个钱数，例如「你还有 50 USDT。」
    五种答法各跑一次，都应该换成固定的现金话，并记下被扣下。
    聊天里存的也是固定话，模型原来的那句留在最后一步里。
    """
    model = RoutedModel(tools=[words(reply)])
    ledger = FakeLedger(assets=(*INVENTED_ASSETS, EURO))

    said = said_once("帮我看一下账户情况", model, ledger)

    assert said.route is Route.MODEL
    assert said.reply == CASH_WORDS
    assert said.turn is not None
    assert said.turn.withheld is not None
    assert said.turn.chat.items[-1] == Message(Role.ASSISTANT, CASH_WORDS)
    assert said.state.chat.items[-1] == Message(Role.ASSISTANT, CASH_WORDS)
    assert said.words_by is WordsBy.PROGRAM
    assert reply in said.turn.steps[-1].text


def test_words_with_no_number_are_shown_as_the_model_wrote_them() -> None:
    """模型的回答里没有数字（「你可以问我交易，或者用 USDT 记账。」），应该原样显示，没有被扣下。"""
    model = RoutedModel(tools=[words("你可以问我交易，或者用 USDT 记账。")])

    said = said_once("你能做什么", model)

    assert said.reply == "你可以问我交易，或者用 USDT 记账。"
    assert said.turn is not None and said.turn.withheld is None


def test_a_turn_that_looked_something_up_is_left_as_it_is() -> None:
    """模型先查了持仓，再把成本写进回答（带数字）。因为查过账本，回答原样显示。"""
    held = FakeLedger().positions()[0]
    assert isinstance(held.cost, MoneyAmount)
    line = f"{held.asset} cost {held.cost.amount} {held.cost.currency}."
    model = RoutedModel(tools=[calls("get_positions"), words(line)])

    said = said_once("我现在持有哪些币", model)

    assert said.reply == line
    assert said.turn is not None and said.turn.lookups


def test_withheld_cash_asks_the_ledger_only_when_the_reply_holds_a_digit() -> None:
    """回答里没有数字（「没有数字的话」）时，不去问账本，返回 `None`。
    有数字（「一共 3 笔」）时问了账本一次资产清单，结果仍是 `None`。
    """
    ledger = FakeLedger()

    assert withheld_cash("没有数字的话", ledger) is None
    assert ledger.calls == []
    assert withheld_cash("一共 3 笔", ledger) is None
    assert ledger.calls == ["list_assets"]


def test_the_record_keeps_the_way_a_question_about_cash_went() -> None:
    """问现金这一句留下的记录里，走的路是 `cash`，带记录版本号。
    话是程序说的，回复是固定的现金话，没有挑资产，也没有模型的步骤。
    """
    said = said_once("What is my cash balance?", RoutedModel())

    entry = entry_for(said, words="What is my cash balance?", at=INVENTED_NOW, model="m")

    assert entry["route"] == "cash"
    assert entry["format_version"] == RECORD_VERSION
    assert entry["asset_picks"] == []
    assert "read_as" in entry
    assert entry["words_by"] == "program"
    assert entry["reply"] == CASH_WORDS
    assert entry["steps"] == []


def test_the_demo_ledger_hands_back_no_holding_of_cash() -> None:
    """默认的假账本里现金资产只有 USDT 和 USD。
    它给出的持仓非空，而且持仓里没有这两种现金。
    """
    ledger = FakeLedger()
    cash = {asset.code for asset in ledger.list_assets() if asset.kind is AssetKind.CASH}

    held = {position.asset for position in ledger.positions()}

    assert cash == {"USDT", "USD"}
    assert held and not held & cash


def test_a_balance_asks_for_the_assets_held_and_a_coins_balance_goes_to_the_model() -> None:
    """「我的 ETH 余额还有多少个」和「What's my BTC balance?」问的是币，认不成现金，交给模型。
    「现金余额是多少」和「我的余额还够不够再买一点比特币」认成问现金。四句各问了账本一次资产清单。
    """
    ledger = FakeLedger()

    assert caught("我的 ETH 余额还有多少个", ledger) is None
    assert caught("What's my BTC balance?", ledger) is None
    assert caught("现金余额是多少", ledger) is CashAsk.CASH
    assert caught("我的余额还够不够再买一点比特币", ledger) is CashAsk.CASH
    assert ledger.calls == ["list_assets"] * 4


def test_a_ledger_that_cannot_be_asked_still_knows_the_built_in_coins_balance() -> None:
    """账本问不了时，「比特币余额多少」仍然认出是问币，答 `None`。
    「余额多少」认成问现金。
    """
    failing = FakeLedger(failure=LedgerError(LedgerErrorKind.UNREACHABLE, "X", "gone"))

    assert caught("比特币余额多少", failing) is None
    assert caught("余额多少", failing) is CashAsk.CASH


@pytest.mark.parametrize(
    ("said", "reply"),
    [
        ("今天买了0.5个ETH，单价3000 USDT，手续费 1 USDT", "手续费是 1 USDT 吗？"),
        ("把10月10号那笔改一下", "Do you mean the trade on 10 October for 950 USDT?"),
        ("手续费五十美元", "手续费是五十美元吗？"),
    ],
)
def test_a_figure_the_user_said_in_the_chat_is_let_through(said: str, reply: str) -> None:
    """用户自己说过的数，可以被问回去，不扣。三组：手续费 1 USDT，
    10 月 10 号那笔 950 USDT（数是用户上文说的），以及中文写的「五十美元」。
    """
    earlier = ["那笔 950 USDT 的交易", said] if "950" in reply else [said]

    assert withheld_cash(reply, FakeLedger(), earlier) is None


def test_a_figure_said_in_an_earlier_turn_is_let_through_on_the_page_flow() -> None:
    """用户上一句说过手续费 2 USDT，下一句说「就是那笔」。
    模型答「Do you mean the trade with a 2 USDT fee?」。这个 2 是用户说过的，所以回答原样显示。
    """
    # 三位或更多位的数，会先被更早那道「没查过账本就带数字」的检查扣下。
    # 所以这里用一位数 2。
    model = RoutedModel(
        tools=[words("我听到了。"), words("Do you mean the trade with a 2 USDT fee?")]
    )
    ledger = FakeLedger()
    first = said_once("我有一笔手续费 2 USDT 的交易想改", model, ledger)

    second = say(
        first.state,
        "就是那笔",
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    assert second.reply == "Do you mean the trade with a 2 USDT fee?"


def test_a_figure_the_user_never_said_still_gives_way() -> None:
    """用户只说过手续费 1 USDT，模型答「You have 50 USDT.」，50 没说过，被扣下。
    扣下的原因里点出了 '50'。
    """
    withheld = withheld_cash("You have 50 USDT.", FakeLedger(), ["手续费 1 USDT", "How much?"])

    assert withheld is not None
    assert "'50'" in withheld.reason


@pytest.mark.parametrize(
    "reply",
    [
        "你的 USDT 余额是 50",
        "Your cash balance is 50.",
        "你还有1万美元",
        "You still have fifty dollars.",
        "USDT 还剩 50 个",
    ],
)
def test_a_cash_figure_the_user_never_said_gives_way_on_the_whole_path(reply: str) -> None:
    """用户说「帮我看看账户」，模型答一个没说过的钱数（例如「你的 USDT 余额是 50」）。
    五种答法各跑一次，回复都换成固定的现金话，并记下被扣下。
    """
    said = said_once("帮我看看账户", RoutedModel(tools=[words(reply)]))

    assert said.reply == CASH_WORDS
    assert said.turn is not None and said.turn.withheld is not None


def test_a_thousand_written_in_chinese_is_the_users_1000() -> None:
    """用户说过花了 1000 USDT，模型问「你是说一千 USDT 吗？」。
    中文的「一千」就是用户说的 1000，不扣。
    """
    assert withheld_cash("你是说一千 USDT 吗？", FakeLedger(), ["花了 1000 USDT 买 ETH"]) is None


def test_a_cash_question_said_in_number_words_is_caught_in_the_words_tidied() -> None:
    """用户问「我还剩多少美元，大概五百？」，认成问现金，也留下了整理后的话。
    记录里的「用户说的话」仍是原来那一句。
    """
    said = said_once("我还剩多少美元，大概五百？", RoutedModel())

    assert said.route is Route.CASH
    assert said.read_as is not None
    entry = entry_for(said, words="我还剩多少美元，大概五百？", at=INVENTED_NOW, model="m")
    assert entry["said"] == "我还剩多少美元，大概五百？"


def test_a_figure_said_in_number_words_counts_as_said_when_asked_back() -> None:
    """用户说「手续费五 USDT」，模型问「手续费是 5 USDT 吗？」。
    中文的「五」就是 5，算用户说过，回答原样显示。
    """
    model = RoutedModel(tools=[words("手续费是 5 USDT 吗？")])

    said = said_once("手续费五 USDT", model)

    assert said.reply == "手续费是 5 USDT 吗？"
