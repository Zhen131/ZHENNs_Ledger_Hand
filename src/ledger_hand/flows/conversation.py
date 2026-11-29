"""这个文件管一件事：助手页上用户说的每一句话进来之后，这一轮怎么走。

``say`` 是入口。它收到聊天现状（``AssistantChat``）和用户的话。
它交回这一句的结果（``Said``），和下次用的聊天。
一句话可以走不同的路（``Route``）。有回答在等的追问，有说助手不记的钱动了，有问现金。
有交给模型挑工具，有模型连错两步后程序接手，有念过的截图。
每条路的细则在 ``_said`` 和 ``_modelled`` 的说明里。

程序对用户说的话来自 ``record_words``，没有一句是模型写的。
一笔买卖的数不经过模型，只有「用别的单位说的数量」按读出的原样说回去。
这个文件不读时钟、不读时区、不读设置，都是传进来的。

一条决定：先整理用户的话，再往下走，中文数字和时间写成阿拉伯数字，意思不变。
原话照样送账本（2026-11-25 定：程序来整理，模型就读不到它可能改错的数和时间）。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal

from ledger_hand.assistant.edit_calls import EDIT_TOOLS, date_not_copied
from ledger_hand.assistant.edit_words import date_not_as_said_words, not_done_words
from ledger_hand.assistant.outcome import Chat, Ending, RefusedCall, TakenCall, TurnResult
from ledger_hand.assistant.tools import ToolName
from ledger_hand.core.assets import AssetTable
from ledger_hand.core.cash_words import CashAsk, held_names
from ledger_hand.core.followup import AskCell, Cell
from ledger_hand.core.ledger_records import Asset
from ledger_hand.core.ledger_table import names_of, table_of
from ledger_hand.core.money_asks import (
    Statement,
    asks_or_requests,
    left_asked,
    may_be_exchange,
    named_money,
    names_a_holding,
    statement,
)
from ledger_hand.core.spoken_text import Tidied, tidy_spoken
from ledger_hand.core.stock_names import worth_remembering
from ledger_hand.extraction.picture_reading import PictureRead
from ledger_hand.extraction.prompt_language import extract_prompt_for
from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.asset_pick import ASSET_PICK_PROMPT
from ledger_hand.extraction.prompts.first3 import FIRST_PROMPT_3
from ledger_hand.extraction.prompts.screen2 import SCREEN_PROMPT_2
from ledger_hand.flows import editing, recording
from ledger_hand.flows.asset_names import NamesFile, read_names, remember
from ledger_hand.flows.assisting import close_editing, close_recording, first_edit, take_turn
from ledger_hand.flows.cash_answers import (
    NOT_RECORDED_EITHER,
    TRADE_AS_CASH_WORDS,
    WITHHELD_WORDS,
    CashSeen,
    cash_words,
    look_up,
    manual_tail,
    manual_words,
    money_of_the_ledger,
)
from ledger_hand.flows.cash_question import CASH_WORDS, caught, withheld_cash
from ledger_hand.flows.editing import Edited, EditEnding, EditSent, EditWaiting
from ledger_hand.flows.last_money import last_money_of
from ledger_hand.flows.progress import DEFAULT_TUNING, Progress, Tuning
from ledger_hand.flows.proposing import propose
from ledger_hand.flows.record_words import reply_for
from ledger_hand.flows.recorded import (
    SETTLED_STAGES,
    STAGE_ENDINGS,
    Recorded,
    RecordEnding,
    Sent,
)
from ledger_hand.flows.screenshot import joined_passage, start_from_reading
from ledger_hand.ports import LedgerError, LedgerPort, Message, ModelPort, Role, ToolCall
from ledger_hand.settings import DEFAULT_PRICE_GAP_TIMES, DEFAULT_RATE_GAP_PERCENT

# 助手判断、提取用户的话时用的提示词版本。记账页留着最早的几版。
# 2026-11-25 用「用美元买一只股票」的句子量过。
# 第一版判断有的读成根本没有买卖，第一版提取把短语拆出了空隙。
# 所以助手用第二版判断、第三版提取，后者量下来最好。
ASSISTANT_SCREEN_PROMPT = SCREEN_PROMPT_2
ASSISTANT_EXTRACT_PROMPT = FIRST_PROMPT_3
# 带汉字的话，用这一版提取。
ASSISTANT_CHINESE_EXTRACT_PROMPT = FIRST_PROMPT_3
# 账本里找不到的名字，让模型从账本清单里挑资产，用这一版提示词。
# 在名字集的练习那一半上量过三个版本，成绩一样，所以留第一版。
ASSISTANT_PICK_PROMPT = ASSET_PICK_PROMPT
# 助手到底要不要把这样的名字交给模型：关。
# 2026-11-25 量过，每个版本都会为账本没有的名字，挑出清单里的资产。
# 比如「谷歌」挑成 AAPL，「柚子币」挑成 SOL，那样会送出错的资产。
# 这一步留在代码里、关着，等有办法通过名字集再开。
ASSISTANT_PICKS_ASSETS = False
# 调用方没说时，要不要用程序自己的常见公司名表，去认账本表里找不到的名字：关。
# 每次调用 ``say`` 时现读。
# 2026-11-27 在名字集的练习那一半上量过：整个助手对「2股微软和英特尔」送出了两只股票。
# 因为提取把这句话拆成了两笔买卖，名字表又各认出一个名字。
# 按合同里「退路」那一条，名字表留在代码里、默认关，等有办法通过名字集再开。
ASSISTANT_NAME_TABLE = False

# 接手之后，只有这一种结局算根本做不成。
_NOT_A_TRADE = frozenset({RecordEnding.NO_TRADE})
# 模型这一轮收场时告诉了用户一些话，而且没有失败。
_TOLD = frozenset({Ending.ANSWERED, Ending.ANSWERED_BY_PROGRAM})
# 摆了钱却从不含现金的表：页面在每张表下面都这样说。
_WITHOUT_CASH = frozenset({ToolName.GET_POSITIONS, ToolName.GET_PERIOD_SUMMARY})
# 问入金或出金的问题；旁边有买卖时，这个问题跳过不管。
_MOVED = frozenset({CashAsk.DEPOSIT, CashAsk.WITHDRAWAL})


class Route(enum.Enum):
    """这个枚举说的是：用户说的话走了哪条路。"""

    # # 模型挑了工具。
    MODEL = "the model chose the tools"
    # # 当作在等的那个追问的回答。
    ANSWER = "taken as the answer to the question waiting"
    # # 模型连错两步，程序接手。
    TAKEOVER = "the program took over after two wrong steps"
    # # 用念过的截图记账，不问挑工具的模型。
    SCREENSHOT = "recorded from a screenshot read, the model that chooses tools not asked"
    # # 程序自己答：一个现金问题。
    CASH = "answered by the program itself: a question about cash"
    # # 程序自己答：助手不记的钱动了，请用户去账本手记。
    MANUAL = (
        "answered by the program itself: money moved that the assistant does not record, "
        "to be recorded in the ledger by hand"
    )


class WordsBy(enum.Enum):
    """这个枚举说的是：用户看到的话是谁写的。"""

    # # 模型。
    MODEL = "the model"
    # # 程序自己的固定话。
    PROGRAM = "the program's own words"
    # # 记账流程的追问。
    QUESTION = "the recording's question"


@dataclass(frozen=True, kw_only=True)
class AssistantChat:
    """这个类是聊天到现在的样子，加上在等用户回答的东西（有的话）。

    ``recording`` 是追问在等回答的那段话；``editing`` 是在等选哪一笔、
    或哪个金额跟着变的改动。同一时间最多一件在等。
    """

    chat: Chat = Chat()
    recording: Progress | None = None
    editing: EditWaiting | None = None

    def __post_init__(self) -> None:
        if self.recording is not None and self.editing is not None:
            raise ValueError("only one thing waits for the user's answer at a time")


@dataclass(frozen=True, kw_only=True)
class Said:
    """这个类是用户说的一句话的结果。

    ``turn`` 是模型这一轮，问过模型才有。``recorded`` 是记账怎么收场。
    ``edited`` 是改或删怎么收场。``cash`` 是抓到的是哪一种现金问题。
    ``cash_seen`` 是这次问了账本时它说的现金情况（余额，或没有这个工具）。
    ``manual`` 是说出来的、助手不记的钱的动向。
    ``reply`` 是告诉用户的话；``state`` 是下次用的聊天。
    ``read_as`` 是原话和整理后的话，打的字或回答才有；截图念出的字不整理，是 ``None``。
    """

    route: Route
    reply: str
    state: AssistantChat
    turn: TurnResult | None = None
    recorded: Recorded | None = None
    edited: Edited | None = None
    read_as: Tidied | None = None
    cash: CashAsk | None = None
    cash_seen: CashSeen | None = None
    manual: Statement | None = None

    @property
    def edit_sent(self) -> EditSent | None:
        """这一次到了账本的改或删；没有就返回 ``None``。"""
        return self.edited.sent if self.edited is not None else None

    @property
    def sent(self) -> Sent | None:
        """这一次到了账本的东西，按程序自己的话；没有就返回 ``None``。"""
        return self.recorded.sent if self.recorded is not None else None

    @property
    def words_by(self) -> WordsBy:
        """这个属性说 ``reply`` 是谁写的：只有模型回答、它的话也显示了，才算模型。

        追问的那句话仍可能是模型写的，由追问自己说明（``Question.writer``）。
        """
        if self.recorded is not None and self.recorded.question is not None:
            return WordsBy.QUESTION
        turn = self.turn
        if self.recorded is not None or self.edited is not None or turn is None:
            return WordsBy.PROGRAM
        if turn.ending is Ending.ANSWERED and turn.withheld is None:
            return WordsBy.MODEL
        return WordsBy.PROGRAM

    @property
    def well_ended(self) -> bool:
        """这个属性说有没有做成，或说清了为什么没做成，而且没有失败。"""
        if self.route in (Route.CASH, Route.MANUAL):
            return True
        if self.edited is not None:
            return self.edited.ending is not EditEnding.LEDGER_FAILED
        if self.recorded is not None:
            if self.route is Route.TAKEOVER and self.recorded.ending in _NOT_A_TRADE:
                return False
            return self.recorded.well_ended
        return self.turn is not None and self.turn.ending in _TOLD


@dataclass(frozen=True, kw_only=True)
class ScreenshotText:
    """这个类是念过的截图，和据此要记的两段字：用户留下的念出的字，加旁边打的备注。"""

    reading: PictureRead
    text: str
    note: str = ""


@dataclass(frozen=True)
class _Around:
    """这个类是一件事里每个部分都拿到的东西：接口、此刻、时区，和几个设置。

    ``raw_text`` 是用户的原话，只有整理改了它才有；据此记的买卖，送原话。
    ``chinese`` 是带汉字的话用的提取版本。``gap`` 是成交价和市场价差几倍算远。
    ``rate_gap`` 是用别的钱付的买卖的汇率，和上一笔差百分之几算远。
    ``name_table`` 说要不要用程序的常见公司名表认名字。
    ``names`` 是用户答过的名字文件；``None`` 就不读不存。
    """

    model: ModelPort
    ledger: LedgerPort
    now: datetime
    zone: str
    tuning: Tuning
    raw_text: str | None = None
    chinese: PromptVersion = ASSISTANT_CHINESE_EXTRACT_PROMPT
    gap: Decimal = DEFAULT_PRICE_GAP_TIMES
    rate_gap: Decimal = DEFAULT_RATE_GAP_PERCENT
    name_table: bool = ASSISTANT_NAME_TABLE
    names: NamesFile | None = None


def say(
    state: AssistantChat,
    said: str,
    *,
    model: ModelPort,
    ledger: LedgerPort,
    now: datetime,
    zone: str,
    max_steps: int,
    tuning: Tuning = DEFAULT_TUNING,
    extract_for_chinese: PromptVersion | None = None,
    price_gap: Decimal = DEFAULT_PRICE_GAP_TIMES,
    rate_gap: Decimal = DEFAULT_RATE_GAP_PERCENT,
    name_table: bool | None = None,
    names: NamesFile | None = None,
) -> Said:
    """这个函数处理用户在 ``state`` 之后说的 ``said``，交回这一句的结果。

    先整理 ``said``，往下走的都是整理后的话。
    ``tuning`` 是记账流程怎么叫模型把追问说成话，调用方从设置里取（``recording.tuning_from``）。
    ``extract_for_chinese`` 有就替掉助手自己的版本，给带汉字的话用。
    ``price_gap`` 是成交价和市场价差几倍算远（``settings.load_price_gap_times``）。
    ``rate_gap`` 是汇率和上一笔差百分之几算远（``settings.load_rate_gap_percent``）。
    ``name_table`` 说要不要用常见公司名表认账本表里找不到的名字，不传就按
    ``ASSISTANT_NAME_TABLE``（关），每次调用时现读。
    ``names`` 是用户答过的名字文件，要读也要存；``None`` 就都不做。
    """
    read_as = tidy_spoken(said, zone)
    chinese = extract_for_chinese or ASSISTANT_CHINESE_EXTRACT_PROMPT
    raw_text = said if read_as.changed else None
    around = _Around(
        model,
        ledger,
        now,
        zone,
        tuning,
        raw_text,
        chinese,
        price_gap,
        rate_gap,
        name_table=ASSISTANT_NAME_TABLE if name_table is None else name_table,
        names=names,
    )
    done = _said(state, read_as.text, around, max_steps)
    return replace(_cash_known(done, ledger), read_as=read_as)


def _cash_known(done: Said, ledger: LedgerPort) -> Said:
    """这个函数在摆了持仓表或合计表时，补上账本有没有现金工具；页面只读它，从不去问。"""
    if done.cash_seen is not None or done.turn is None:
        return done
    if not any(lookup.tool in _WITHOUT_CASH for lookup in done.turn.lookups):
        return done
    return replace(done, cash_seen=look_up(ledger))


def _said(state: AssistantChat, said: str, around: _Around, max_steps: int) -> Said:
    """这个函数返回整理后的话 ``said`` 在 ``state`` 之后的结果，按这个顺序挑路。

    1. 有追问或改动在等：这句话就是回答，不问模型（``Route.ANSWER``）。同一时间只有一件事在等。
    2. 助手不记的钱动了，旁边没点到币、股票也没说买卖：程序先答，什么都不送（``Route.MANUAL``）。
    3. 问现金：程序向账本要余额，说自己的固定话（``Route.CASH``）。
    4. 其余交给挑工具的模型（``Route.MODEL``）。

    钱的动向旁边有买卖时，买卖照记，回复末尾加一行说那部分请用户去账本手记。
    没记到买卖时再加一行，所以不会悄悄只做一半（2026-11-26 定）。
    """
    ledger = around.ledger
    if state.recording is not None:
        return _answered(state, state.recording, said, around)
    if state.editing is not None:
        return _edit_answered(state, state.editing, said, around)
    manual = _manual(said, ledger)
    if manual is not None and not manual.with_trade:
        reply = manual_words(manual.kinds)
        words = (Message(Role.USER, said), Message(Role.ASSISTANT, reply))
        chat = AssistantChat(chat=_with_words(state.chat, words))
        return Said(route=Route.MANUAL, reply=reply, state=chat, manual=manual)
    asked = caught(said, ledger)
    if manual is not None and asked in _MOVED:
        asked = None
    if asked is None and left_asked(said):
        asked = CashAsk.LEFT
    if asked is not None:
        cashed = _cash_answered(state, said, asked, ledger)
        return _with_trade_line(cashed) if _trade_named(said, ledger) else cashed
    done = _modelled(state, said, around, max_steps)
    return done if manual is None else _with_tail(done, manual)


def _manual(said: str, ledger: LedgerPort) -> Statement | None:
    """这个函数返回说出来的、助手不记的钱的动向，没有就返回 ``None``。

    点到币或股票、或说了买卖的，是旁边带着买卖的，买卖接着交给模型。
    话可能是钱互换，或是还没看到旁边有买卖的动向，才去问账本的资产。
    这样才知道它有哪些币和股票；问不了时用内置币的名字。
    """
    built_in = _built_in_names()
    found = statement(said, built_in)
    if not may_be_exchange(said) and (found is None or found.with_trade):
        return found
    assets = _assets_or_none(ledger)
    return statement(said, (*built_in, *held_names(assets)), money_of_the_ledger(assets))


def _built_in_names() -> tuple[str, ...]:
    return tuple(name for name, _ in names_of(()).built_in)


def _assets_or_none(ledger: LedgerPort) -> tuple[Asset, ...]:
    """这个函数返回账本的资产清单；账本问不了就是空的。"""
    try:
        return ledger.list_assets()
    except LedgerError:
        return ()


def _trade_named(said: str, ledger: LedgerPort) -> bool:
    """这个函数判断 ``said`` 是不是被当成现金问题的、点到币或股票的话。

    话是说的、不是问，又点到币或股票，可能其实是买卖（「今天现金买了2股KO」）。
    话没有问或请求的样子时，才去问账本的资产。
    """
    if asks_or_requests(said):
        return False
    held = (*_built_in_names(), *held_names(_assets_or_none(ledger)))
    return names_a_holding(said, held)


def _with_trade_line(done: Said) -> Said:
    """这个函数给现金问题的回复末尾加 ``TRADE_AS_CASH_WORDS``。"""
    reply = f"{done.reply}\n{TRADE_AS_CASH_WORDS}"
    items = (*done.state.chat.items[:-1], Message(Role.ASSISTANT, reply))
    chat = Chat(items=items, proposals=done.state.chat.proposals)
    return replace(done, reply=reply, state=replace(done.state, chat=chat))


def _cash_answered(state: AssistantChat, said: str, asked: CashAsk, ledger: LedgerPort) -> Said:
    """这个函数回答一个现金问题：有账本余额就用，没有就照实说查不到。

    现金问题在问模型之前就抓住（``cash_question.caught``），用整理后的话读，和模型读的一样。
    没抓到时，再看是不是问某种钱还剩多少（``money_asks.left_asked``），比如「我还有多少欧元」。
    抓到后，程序向账本要一次现金余额，说自己的固定话，绝不用模型的话。
    有余额就摆每种钱的余额表，不加总不换算；账本没有这个工具（旧版），说 ``CASH_WORDS``。
    话是说的、不是问，又点到币或股票，回复末尾加一行，请用户要记买卖就单独再说一遍。
    （这条路 2026-11-25 定；余额的做法 2026-11-26 定。）
    """
    seen = look_up(ledger)
    if seen.balances is not None:
        moneys = tuple(
            (word, row.code) for row in seen.balances.balances for word in (row.code, row.name)
        )
        seen = replace(seen, named=named_money(said, moneys))
    reply, seen = cash_words(asked, seen)
    words = (Message(Role.USER, said), Message(Role.ASSISTANT, reply))
    chat = AssistantChat(chat=_with_words(state.chat, words))
    return Said(route=Route.CASH, reply=reply, state=chat, cash=asked, cash_seen=seen)


def _with_tail(done: Said, manual: Statement) -> Said:
    """这个函数给回复末尾加上助手不记的钱的动向，请用户去账本手记。没记到买卖就再加一行说明。"""
    lines = [manual_tail(manual.kinds)]
    recorded = done.recorded is not None and done.recorded.ending is not RecordEnding.NO_TRADE
    if not recorded:
        lines.append(NOT_RECORDED_EITHER)
    reply = "\n".join((done.reply, *lines)) if done.reply else "\n".join(lines)
    items = done.state.chat.items
    if items and items[-1] == Message(Role.ASSISTANT, done.reply):
        items = (*items[:-1], Message(Role.ASSISTANT, reply))
    else:
        items = (*items, Message(Role.ASSISTANT, "\n".join(lines)))
    chat = Chat(items=items, proposals=done.state.chat.proposals)
    return replace(done, reply=reply, state=replace(done.state, chat=chat), manual=manual)


def _modelled(state: AssistantChat, said: str, around: _Around, max_steps: int) -> Said:
    """这个函数把 ``said`` 交给挑工具的模型，并处理它的结果。

    模型要记买卖时，用户的原话交给记账流程，只交一次，不论模型发了几个这样的调用。
    流程判断、提取买卖、追问缺的东西。这一轮不再问模型。
    程序告诉用户追问、提议已送出，或为什么没送。
    模型要改或删一笔，程序接着办（``editing.start``），这一轮也不再问模型。
    模型连错两步，程序接手一次（``_taken_over``）。
    停在步数上限或因失败而停的，不接手（2026-11-24 定）。
    连错的第二步若是改或删，不当成买卖试，只从那个调用接着办（``editing.taken_over``）。
    """
    model, ledger, now, zone = around.model, around.ledger, around.now, around.zone
    turn = take_turn(
        state.chat, said, model=model, ledger=ledger, now=now, zone=zone, max_steps=max_steps
    )
    turn, seen = _cash_checked(turn, ledger, around.raw_text)
    if seen is not None:
        return Said(
            route=Route.MODEL,
            reply=turn.reply,
            state=AssistantChat(chat=turn.chat),
            turn=turn,
            cash_seen=seen,
        )
    if turn.ending is Ending.EDITING:
        return _edit_begun(turn, said, around)
    if turn.ending is Ending.RECORDING:
        recorded = _begun(said, around)
        reply = reply_for(recorded, begun=True)
        closed = close_recording(turn, recorded.ending.value, reply, _proposals(recorded))
        state = AssistantChat(chat=closed.chat, recording=_waiting(recorded))
        return Said(route=Route.MODEL, reply=reply, state=state, turn=closed, recorded=recorded)
    if turn.ending is Ending.TWO_MISSTEPS:
        edit = first_edit([handled.call for handled in turn.steps[-1].calls])
        if edit is not None:
            return _edit_taken_over(turn, edit, around)
        return _taken_over(turn, said, around)
    turn = _with_date_line(turn, around)
    return Said(route=Route.MODEL, reply=turn.reply, state=AssistantChat(chat=turn.chat), turn=turn)


def _with_date_line(turn: TurnResult, around: _Around) -> TurnResult:
    """这个函数给模型自己的回答补上程序的一行：有一个日期没被用上。

    模型用自己的话收场，而它改或删一笔的调用，有一个因日期不是用户原话而判错。
    这时在已经说的话后面，告诉用户为什么没用这个日期。
    模型的话照留，因为它可能问对了（2026-11-27 派活会话定）。
    """
    if turn.ending is not Ending.ANSWERED:
        return turn
    user_said = turn.chat.user_said
    written = None
    for step in turn.steps:
        for handled in step.calls:
            if isinstance(handled, RefusedCall) and handled.call.name in EDIT_TOOLS:
                found = date_not_copied(handled.call, user_said, now=around.now, zone=around.zone)
                written = found if found is not None else written
    if written is None:
        return turn
    said = around.raw_text if around.raw_text is not None else user_said[-1]
    line = date_not_as_said_words(written, user_said, said, now=around.now, zone=around.zone)
    reply = f"{turn.reply}\n{line}" if turn.reply else line
    items = turn.chat.items
    if items and items[-1] == Message(Role.ASSISTANT, turn.reply):
        items = (*items[:-1], Message(Role.ASSISTANT, reply))
    else:
        items = (*items, Message(Role.ASSISTANT, reply))
    chat = Chat(items=items, proposals=turn.chat.proposals)
    return replace(turn, reply=reply, chat=chat)


def _cash_checked(
    turn: TurnResult, ledger: LedgerPort, raw_text: str | None
) -> tuple[TurnResult, CashSeen | None]:
    """这个函数在模型的话带了用户没说过的数时，换成程序的话，并交回账本的现金情况。

    没换就返回 ``None``。只检查模型自己的话、又什么都没查的一轮；查过东西的原样不动。
    用户说过的话两种都算：整理后的（聊天里存的），和这一句的原话（整理改了它才有 ``raw_text``）。
    换上的是 ``CASH_WORDS``；账本有现金余额工具时是 ``WITHHELD_WORDS``，因为前者那时不再对。
    """
    if turn.ending is not Ending.ANSWERED or turn.withheld is not None or turn.lookups:
        return turn, None
    user_said = (*turn.chat.user_said, *((raw_text,) if raw_text is not None else ()))
    withheld = withheld_cash(turn.reply, ledger, user_said)
    if withheld is None:
        return turn, None
    seen = look_up(ledger)
    words = WITHHELD_WORDS if seen.tool is True else CASH_WORDS
    items = (*turn.chat.items[:-1], Message(Role.ASSISTANT, words))
    chat = Chat(items=items, proposals=turn.chat.proposals)
    return replace(turn, reply=words, chat=chat, withheld=withheld), seen


def say_from_reading(
    state: AssistantChat,
    shot: ScreenshotText,
    *,
    model: ModelPort,
    ledger: LedgerPort,
    now: datetime,
    zone: str,
    tuning: Tuning = DEFAULT_TUNING,
    price_gap: Decimal = DEFAULT_PRICE_GAP_TIMES,
    rate_gap: Decimal = DEFAULT_RATE_GAP_PERCENT,
    name_table: bool | None = None,
    names: NamesFile | None = None,
) -> Said:
    """这个函数把念过的截图 ``shot`` 当成打出来的话来记，返回结果。

    念出的字（照用户留下的样子）和旁边打的备注，拼成一段话（``screenshot.start_from_reading``）。
    用同样的资产表、提示词版本和拦下规则记账，都在 ``_start`` 里定一次。
    不问挑工具的模型，也不给小账。它进聊天算用户说的，程序的回复算助手的（``Route.SCREENSHOT``）。

    什么时候出错：有追问或改动在等回答，抛 ValueError，调用方那时不该给截图。
    """
    if state.recording is not None or state.editing is not None:
        raise ValueError("something waits for the user's answer; answer it first")
    around = _Around(
        model,
        ledger,
        now,
        zone,
        tuning,
        gap=price_gap,
        rate_gap=rate_gap,
        name_table=ASSISTANT_NAME_TABLE if name_table is None else name_table,
        names=names,
    )
    recorded = _begun("", around, shot)
    passage = recorded.progress.passage
    reply = reply_for(recorded, begun=True)
    chat = _with_words(state.chat, (Message(Role.USER, passage), Message(Role.ASSISTANT, reply)))
    chat = _with_proposal(chat, recorded)
    return Said(
        route=Route.SCREENSHOT,
        reply=reply,
        state=AssistantChat(chat=chat, recording=_waiting(recorded)),
        recorded=recorded,
    )


def _begun(said: str, around: _Around, shot: ScreenshotText | None = None) -> Recorded:
    """这个函数把用户的原话交给记账流程，不给它小账。

    有 ``shot`` 时，话是截图念出的字和备注拼起来的，``said`` 不用。
    先问一次账本的资产清单，造成流程用的资产表；这一轮末尾的提议用同一份清单。
    只有账本里的资产能记，成交价只用账本定价的钱。
    账本问不了，或账本不给任何钱定成交价，在这里就结束，不问模型。
    流程自己调模型不算进步数上限，它的进度另外记。
    记账流程没有小账：助手记的都送账本。
    所以不会提醒这句话以前存过，用户确认的币也只管这一段话。
    """
    if shot is not None:
        said = joined_passage(shot.text, shot.note)
    try:
        listed = around.ledger.list_assets()
    except LedgerError as error:
        unbegun = recording.unbegun(said, now=around.now, zone=around.zone, tuning=around.tuning)
        return Recorded(ending=RecordEnding.LEDGER_FAILED, progress=unbegun, failure=error)
    table = table_of(listed)
    if table is None:
        unbegun = recording.unbegun(said, now=around.now, zone=around.zone, tuning=around.tuning)
        return Recorded(ending=RecordEnding.NO_PRICING_MONEY, progress=unbegun)
    return _onward(_start(said, around, table, shot), around, listed)


def _start(said: str, around: _Around, table: AssetTable, shot: ScreenshotText | None) -> Progress:
    """这个函数用助手的办法开始记账流程，打字的话和截图一样。

    下面几样在这里定一次，两条路不会各走各的。
    它们是判断用的提示词版本，和拦下用别的单位说数量的买卖（ETH 写成「25U」）。
    还有去账本查资产最近一笔买卖用的钱，和账本收不收带空格子的牌。
    含糊的钱（「美金」「刀」「$」）买卖自己定不下来，
    就按这个资产在账本里最近一笔买卖猜（2026-11-25 定）。
    账本表里找不到的名字，程序先自己认，不问模型。
    先看用户以前的回答，再看常见公司名表（默认关）。
    账本收牌时，只问是哪个资产、买还是卖（81A 第二节第 1 条）；否则每个空都问，和以前一样。
    """
    assistant_way = {
        "screen_prompt": ASSISTANT_SCREEN_PROMPT,
        "hold_other_unit": True,
        "pick_assets": ASSISTANT_PICKS_ASSETS,
        "pick_prompt": ASSISTANT_PICK_PROMPT,
        "last_money": last_money_of(around.ledger, around.now),
        "unfinished": around.ledger.takes_unfinished(),
        "name_table": around.name_table,
        "remembered": read_names(around.names).names if around.names is not None else (),
    }
    if shot is None:
        progress = recording.start(
            said,
            around.model,
            now=around.now,
            zone=around.zone,
            assets=table,
            tuning=around.tuning,
            extract_prompt=extract_prompt_for(said, around.chinese),
            **assistant_way,
        )
        if around.raw_text is None:
            return progress
        return replace(progress, raw_text=around.raw_text)
    return start_from_reading(
        shot.reading,
        around.model,
        now=around.now,
        zone=around.zone,
        text=shot.text,
        note=shot.note,
        assets=table,
        tuning=around.tuning,
        extract_prompt=ASSISTANT_EXTRACT_PROMPT,
        **assistant_way,
    )


def _onward(
    progress: Progress, around: _Around, listed: tuple[Asset, ...] | None = None
) -> Recorded:
    """这个函数把定好的买卖送给账本；别的情况就停在流程现在的地方。

    ``listed`` 是这一轮问到的账本资产清单。
    没有就让提议再问一次，因为追问在等的时候，账本可能变了。
    """
    if progress.stage in SETTLED_STAGES:
        return propose(progress, around.ledger, listed, gap=around.gap, rate_gap=around.rate_gap)
    return Recorded(ending=STAGE_ENDINGS[progress.stage], progress=progress)


def _answered(state: AssistantChat, waiting: Progress, said: str, around: _Around) -> Said:
    last_money = last_money_of(around.ledger, around.now)
    progress = recording.answer(waiting, said, around.model, last_money=last_money)
    _remembered(waiting, progress, around.names)
    recorded = _onward(progress, around)
    reply = reply_for(recorded)
    chat = _with_words(state.chat, (Message(Role.USER, said), Message(Role.ASSISTANT, reply)))
    chat = _with_proposal(chat, recorded)
    return Said(
        route=Route.ANSWER,
        reply=reply,
        state=AssistantChat(chat=chat, recording=_waiting(recorded)),
        recorded=recorded,
    )


def _remembered(waiting: Progress, answered: Progress, names: NamesFile | None) -> None:
    """这个函数记住格子里原来的名字和用户答的代码。

    只在追问问的是「这笔是哪个资产」、回答又是账本表里的代码时才记。

    依据是 ``stock_names.worth_remembering``；没有名字文件就什么都不做。
    名字文件按它对应的账本种类存。
    举例：「小可」被问到、答「KO」，账本里有 KO → 把「小可」记成 KO，日期取这段话自己的那一刻。
    """
    question = waiting.question
    if names is None or question is None:
        return
    asked = question.asked
    if not isinstance(asked, AskCell) or asked.cell is not Cell.COIN:
        return
    before = waiting.trades[question.trade].draft.coin
    after = answered.trades[question.trade].draft.coin
    if before is None or after is None or before == after:
        return
    kept = worth_remembering(before, after, waiting.passage, waiting.setting.assets)
    if kept is not None:
        remember(names, kept[0], kept[1], waiting.setting.now.date())


def _taken_over(turn: TurnResult, said: str, around: _Around) -> Said:
    """这个函数在连错两步之后，把用户的话当成一笔买卖试着记一次。"""
    recorded = _begun(said, around)
    if recorded.ending in _NOT_A_TRADE:
        state = AssistantChat(chat=turn.chat)
        return Said(
            route=Route.TAKEOVER, reply=turn.reply, state=state, turn=turn, recorded=recorded
        )
    reply = reply_for(recorded, begun=True)
    # 模型为连错两步道的歉，让位给程序的话。
    kept = Chat(items=turn.chat.items[:-1], proposals=turn.chat.proposals)
    chat = _with_proposal(_with_words(kept, (Message(Role.ASSISTANT, reply),)), recorded)
    return Said(
        route=Route.TAKEOVER,
        reply=reply,
        state=AssistantChat(chat=chat, recording=_waiting(recorded)),
        turn=turn,
        recorded=recorded,
    )


def _waiting(recorded: Recorded) -> Progress | None:
    return recorded.progress if recorded.ending is RecordEnding.ASKING else None


def _proposals(recorded: Recorded) -> tuple[str, ...]:
    return recorded.sent.proposals if recorded.sent is not None else ()


def _with_words(chat: Chat, said: tuple[Message, ...]) -> Chat:
    return Chat(items=(*chat.items, *said), proposals=chat.proposals)


def _with_proposal(chat: Chat, recorded: Recorded) -> Chat:
    proposals = _proposals(recorded)
    if not proposals:
        return chat
    return Chat(items=chat.items, proposals=(*chat.proposals, proposals))


def _edit_begun(turn: TurnResult, said: str, around: _Around) -> Said:
    """这个函数把模型要改或删一笔的调用，交给程序接着办。"""
    taken = next(call for call in turn.steps[-1].calls if isinstance(call, TakenCall))
    edited = editing.begun(
        taken.call,
        around.ledger,
        turn.chat.user_said,
        now=around.now,
        zone=around.zone,
        raw_text=around.raw_text,
    )
    left = [
        (
            one.call.name,
            _text(one.call.arguments.get("field")),
            _text(one.call.arguments.get("new_value")),
        )
        for one in turn.steps[-1].calls
        if one.call.name in EDIT_TOOLS and one.call is not taken.call
    ]
    reply = edited.reply if not left else f"{edited.reply}\n{not_done_words(left)}"
    proposals = (edited.sent.proposal,) if edited.sent is not None else ()
    closed = close_editing(turn, edited.ending.value, reply, proposals)
    state = AssistantChat(chat=closed.chat, editing=edited.waiting)
    return Said(route=Route.MODEL, reply=reply, state=state, turn=closed, edited=edited)


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _edit_answered(state: AssistantChat, waiting: EditWaiting, said: str, around: _Around) -> Said:
    edited = editing.answer(waiting, said, around.ledger, now=around.now, zone=around.zone)
    chat = _with_words(
        state.chat, (Message(Role.USER, said), Message(Role.ASSISTANT, edited.reply))
    )
    if edited.sent is not None:
        chat = Chat(items=chat.items, proposals=(*chat.proposals, (edited.sent.proposal,)))
    return Said(
        route=Route.ANSWER,
        reply=edited.reply,
        state=AssistantChat(chat=chat, editing=edited.waiting),
        edited=edited,
    )


def _edit_taken_over(turn: TurnResult, call: ToolCall, around: _Around) -> Said:
    """这个函数在连错两步、最后一步是改或删时，程序只从那个调用接着办。"""
    user_said = turn.chat.user_said
    edited = editing.taken_over(
        call, around.ledger, user_said, now=around.now, zone=around.zone, raw_text=around.raw_text
    )
    if edited is None:
        return Said(
            route=Route.TAKEOVER, reply=turn.reply, state=AssistantChat(chat=turn.chat), turn=turn
        )
    # 模型为连错两步道的歉，让位给程序的话。
    kept = Chat(items=turn.chat.items[:-1], proposals=turn.chat.proposals)
    chat = _with_words(kept, (Message(Role.ASSISTANT, edited.reply),))
    if edited.sent is not None:
        chat = Chat(items=chat.items, proposals=(*chat.proposals, (edited.sent.proposal,)))
    return Said(
        route=Route.TAKEOVER,
        reply=edited.reply,
        state=AssistantChat(chat=chat, editing=edited.waiting),
        turn=turn,
        edited=edited,
    )
