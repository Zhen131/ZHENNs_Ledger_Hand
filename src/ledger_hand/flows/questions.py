"""这个文件管一件事：把一道追问拼起来，包括已知的事实、旁边的提示和问法。

make_question 拿到核心选好的追问、这笔买卖的草稿、抽取提出的问题和共用设置。
它返回要显示的 Question，以及为写问法而做的几次调用。
程序自己定下所有事实：第几笔（从 1 数起、共几笔）、已经知道的格。
抽取因读不出数字或时间而留空时，原话怎么说也算。还有问题旁边的提示（细节在 _notes）。
然后由模型像记账员一样写问法（asking 包），放在程序自己的标签后面。
模型写的句子不能用时，换成程序自己的那一句。

这个文件不管选问哪一格，那是核心 followup 的事。
一个决定：用账本列表做的表问价或成交金额时，用哪种钱先定好（先问计价货币）。
模型的句子点了别的钱就不用。
"""

from __future__ import annotations

from ledger_hand.asking.question_text import QuestionFacts, write_question
from ledger_hand.core.asset_words import cell_name, word_for
from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.followup import AskCell, AskWhichCell, Cell, ConfirmCoin, value_of
from ledger_hand.core.numbers import write_number
from ledger_hand.core.timeparse import write_time
from ledger_hand.core.trade import OccurredTime, Side, TradeDraft
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.reply_table import Field
from ledger_hand.extraction.unit_currency import currencies_in_unit
from ledger_hand.flows.progress import Asked, Call, Question, Setting, Step
from ledger_hand.ports import ModelPort

# 每一格对应模型表里的哪个字段，用来找抽取对它提的问题。
_FIELD_OF = {
    Cell.COIN: Field.COIN,
    Cell.QUANTITY: Field.QUANTITY,
    Cell.PRICE: Field.PRICE,
    Cell.TOTAL: Field.TOTAL,
    Cell.FEE: Field.FEE,
    Cell.FEE_COIN: Field.FEE_CURRENCY,
    Cell.OCCURRED: Field.TIME,
    Cell.PLATFORM: Field.PLATFORM,
    Cell.NOTE: Field.OPINION,
    Cell.QUOTE: Field.PRICE_CURRENCY,
}
# 这几种问题带的词，就是原话里对一个留空字段怎么说。
_QUOTED_KINDS = frozenset(
    {IssueKind.NUMBER_UNSURE, IssueKind.NOT_A_NUMBER, IssueKind.TIME_REFUSED, IssueKind.TWO_TIMES}
)
# 作为已知显示的格，按这个顺序。备注不放进来，因为它是人自己的看法，可能很长。
_KNOWN = (
    Cell.SIDE,
    Cell.COIN,
    Cell.QUANTITY,
    Cell.PRICE,
    Cell.TOTAL,
    Cell.FEE,
    Cell.FEE_COIN,
    Cell.OCCURRED,
    Cell.PLATFORM,
)

SKIP_OR_CANCEL = "Say 'skip' to leave this trade out, or 'cancel' to drop the whole passage."
USDT_ONLY = "Only trades priced in USDT are recorded; the passage may price this one in a coin."
PRICEABLE_ONLY = (
    "Only trades priced in a currency the ledger prices trades in are recorded; "
    "the passage may price this one in something else."
)
ADD_IN_LEDGER_FIRST = (
    "Answer with the asset's code as the ledger lists it. If the ledger does not have "
    "this asset yet, please add it there first; meanwhile you may skip this trade."
)
TWICE = "The clocks showed that time twice that day: answer 1 or 2, or say the time again."


def make_question(
    position: int,
    trades: int,
    asked: Asked,
    draft: TradeDraft,
    issues: tuple[Issue, ...],
    setting: Setting,
    model: ModelPort,
    candidates: tuple[OccurredTime, ...] = (),
) -> tuple[Question, tuple[Call, ...]]:
    """这个函数给第 position 笔买卖（共 trades 笔）拼出追问，并返回为写问法而做的调用。

    candidates 是一个时间出现两次时的两个候选时刻，没传就从抽取的问题里找。
    """
    quoted = _quoted(asked, draft, issues, position)
    if not candidates and isinstance(asked, AskCell) and asked.cell is Cell.OCCURRED:
        candidates = _two_times(draft, issues, position)
    choices = tuple(
        f"{number}: {_shown_time(moment)}" for number, moment in enumerate(candidates, 1)
    )
    assets = setting.assets
    facts = QuestionFacts(
        trade=position + 1,
        trades=trades,
        asked=asked,
        known=_known(draft, ledger=assets.from_ledger),
        quoted=quoted,
        notes=_notes(asked, draft, quoted, setting, candidates),
        choices=choices,
        word=_word(asked, draft),
        money=_money(asked, draft, assets) if assets.from_ledger else None,
        asset=word_for(assets, draft.coin),
    )
    tuning = setting.tuning
    written = write_question(
        facts,
        model,
        assets.coins,
        parameters=tuning.question_parameters,
        money_words=_money_words(assets) if assets.from_ledger else frozenset(),
    )
    question = Question(
        trade=position,
        asked=asked,
        label=written.label,
        sentence=written.sentence,
        writer=written.writer,
        notes=facts.notes,
        choices=choices,
        candidates=candidates,
    )
    return question, tuple(Call(Step.QUESTION, record) for record in written.calls)


def shown_value(value: Side | str | object) -> str:
    """这个函数把一格的值写成字，写法和账本一致。"""
    if isinstance(value, Side):
        return value.value
    if isinstance(value, OccurredTime):
        return _shown_time(value)
    if isinstance(value, str):
        return value
    return write_number(value)  # type: ignore[arg-type]


def _shown_time(moment: OccurredTime) -> str:
    return f"{write_time(moment)} ({moment.precision.value})"


def _known(draft: TradeDraft, *, ledger: bool) -> tuple[tuple[str, str], ...]:
    return tuple(
        (cell_name(cell, ledger=ledger), shown_value(value))
        for cell in _KNOWN
        if (value := value_of(draft, cell)) is not None
    )


def _word(asked: Asked, draft: TradeDraft) -> str | None:
    if not isinstance(asked, ConfirmCoin):
        return None
    word = value_of(draft, asked.cell)
    return word if isinstance(word, str) else None


def _quoted(
    asked: Asked, draft: TradeDraft, issues: tuple[Issue, ...], position: int
) -> str | None:
    """这个函数返回所问字段在原话里的说法，抽取因某个原因把它留空时才有。"""
    if not isinstance(asked, AskCell) or asked.cell not in _FIELD_OF:
        return None
    if value_of(draft, asked.cell) is not None:
        return None
    field = _FIELD_OF[asked.cell]
    for issue in issues:
        if issue.draft == position and issue.field is field and issue.kind in _QUOTED_KINDS:
            return issue.phrase
    return None


def _two_times(
    draft: TradeDraft, issues: tuple[Issue, ...], position: int
) -> tuple[OccurredTime, ...]:
    if draft.occurred is not None:
        return ()
    for issue in issues:
        if issue.draft == position and issue.kind is IssueKind.TWO_TIMES:
            return issue.candidates
    return ()


def _notes(
    asked: Asked,
    draft: TradeDraft,
    quoted: str | None,
    setting: Setting,
    candidates: tuple[OccurredTime, ...],
) -> tuple[str, ...]:
    """这个函数列出问题旁边的提示，最后一条永远是怎么跳过或取消。

    有原话就先摆原话。问价或成交金额，而原话点的钱账本不计价，就说只记能计价的买卖。
    问计价货币，列出能答的代码。用账本列表做的表问资产，说明答账本里的代码。
    账本里没有这个资产，要先去账本加。问哪一格有毛病，摆出各格现值和回答的写法。
    确认币答是或否。手续费答 none 表示没有。时间出现两次，给出两个时刻让人选。
    """
    notes: list[str] = []
    if quoted is not None:
        notes.append(f"The passage says: {quoted!r}.")
        if _prices_in_a_coin(asked, quoted, draft, setting):
            notes.append(USDT_ONLY if setting.assets.speaks_of_usdt_only() else PRICEABLE_ONLY)
    if isinstance(asked, AskWhichCell):
        ledger = setting.assets.from_ledger
        now = ", ".join(
            f"{cell_name(cell, ledger=ledger)} {_value_or_blank(draft, cell)}"
            for cell in asked.cells
        )
        notes.append(f"Now: {now}.")
        notes.append(
            "Answer with the one that is wrong and its right value (such as 'price <value>'), "
            "or say the passage did not say it (such as 'price not said')."
        )
    if isinstance(asked, ConfirmCoin):
        notes.append("Answer yes or no.")
    if isinstance(asked, AskCell) and asked.cell is Cell.FEE:
        notes.append("Answer 'none' if there was no fee.")
    if isinstance(asked, AskCell) and asked.cell is Cell.QUOTE:
        notes.append(f"Answer with one of: {', '.join(setting.assets.pricing_codes)}.")
    if setting.assets.from_ledger and isinstance(asked, AskCell) and asked.cell is Cell.COIN:
        notes.append(ADD_IN_LEDGER_FIRST)
    if candidates:
        notes.append(TWICE)
    notes.append(SKIP_OR_CANCEL)
    return tuple(notes)


def _money(asked: Asked, draft: TradeDraft, assets: AssetTable) -> str | None:
    """这个函数返回问价或成交金额时用的钱的代码，还没定下来就返回空字符串。"""
    if not isinstance(asked, AskCell) or asked.cell not in (Cell.PRICE, Cell.TOTAL):
        return None
    said = assets.money(draft.quote) if draft.quote is not None else None
    if said is not None and said.reading is MoneyReading.ONE and said.code is not None:
        return said.code
    if said is None or said.reading is MoneyReading.SEVERAL:
        return assets.sole_pricing_code or ""
    return ""


def _money_words(assets: AssetTable) -> frozenset[str]:
    """这个函数返回表里所有钱的说法，写成查找用的样子。"""
    return frozenset(key for money in assets.moneys for key in money.spoken_keys())


def _value_or_blank(draft: TradeDraft, cell: Cell) -> str:
    value = value_of(draft, cell)
    return "(blank)" if value is None else shown_value(value)


def _prices_in_a_coin(asked: Asked, quoted: str, draft: TradeDraft, setting: Setting) -> bool:
    """这个函数判断是不是在问价或成交金额，而原话对它点的钱不是账本计价的钱。

    点明账本计价的一种钱、好几种钱，或含糊的钱词（刀），都不算。
    点了别的东西（一个币、别的钱）才算。
    """
    if not isinstance(asked, AskCell) or asked.cell not in (Cell.PRICE, Cell.TOTAL):
        return False
    allowed = tuple(word for word in (draft.coin, draft.fee_coin) if word is not None)
    assets = setting.assets
    named = currencies_in_unit(quoted, assets, allowed)
    pricing = (MoneyReading.ONE, MoneyReading.SEVERAL, MoneyReading.VAGUE)
    return any(assets.money(word.text).reading not in pricing for word in named)
