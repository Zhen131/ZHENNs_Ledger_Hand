"""这个文件管一件事：把一段话从打出来走到变成记录，一次一道追问、一个回答。

每一步都返回一个新的 Progress。起点是 start，之后 answer 读回答，remove 去掉一笔。
cancel 放弃整段话，finish 把记录定稿，retuned 换掉调用模型的参数。
先判断这段话能不能送，再抽取买卖、逐笔检查，缺什么就追问。
追问按 core.followup 定的顺序，一次问一笔买卖的一格。
凑齐的买卖马上成为记录。不能记的带着原因放到一边，不问。
助手、Record 页、截图走的路略有不同，靠 start 的几个开关区分，开关的说明在 start 里。

这个文件不写任何东西，传进来的小账只读。保存是 saving 的事。
一个决定：人确认的币只在本次运行里算已知，保存时才跟着用到它的买卖存下来。
判断或抽取时模型出错、回复读不出，这段话就在那里结束，什么都不留，也不跳过。
读回答或写追问时模型出错不结束：重新问，或换成程序自己的句子。
"""

from __future__ import annotations

import dataclasses
from datetime import datetime
from decimal import Decimal

from ledger_hand.asking.prompts.bookkeeper import BOOKKEEPER_PROMPT
from ledger_hand.core.assets import BUILT_IN_ASSETS, AssetTable, MoneyReading, UnknownAssets
from ledger_hand.core.book import EarlierSave
from ledger_hand.core.card_record import (
    CardRecord,
    card_record,
    money_doubt_fee,
    money_doubt_other,
    money_doubt_two,
)
from ledger_hand.core.coins import spoken_key
from ledger_hand.core.followup import (
    FOLLOW_UP_ORDER,
    AskCell,
    AskSaidPrice,
    CannotRecord,
    Cell,
    ConfirmCoin,
    Destination,
    FollowUp,
    follow_up_for,
    next_follow_up,
)
from ledger_hand.core.ledger_table import VAGUE_MONEY_CODES
from ledger_hand.core.marks import Field
from ledger_hand.core.stock_names import (
    NameAbsent,
    NameMatched,
    NameOutcome,
    NameSeveral,
    RememberedName,
    find_name,
)
from ledger_hand.core.time_wording import Refusal
from ledger_hand.core.timeparse import day_named
from ledger_hand.core.trade import (
    Amount,
    OccurredTime,
    PickedFrom,
    SaidPrice,
    TradeDraft,
    TradeRecord,
)
from ledger_hand.core.validation import DraftProblems, Missing, check_draft
from ledger_hand.core.zones import is_zone_name
from ledger_hand.extraction.answer_phrase import (
    AllTrades,
    AnswerProblem,
    AnswerReading,
    AnswerSetting,
    Command,
    Commanded,
    Confirmed,
    Filled,
    NotRead,
    RemoveTrade,
    Review,
    TwoTimes,
    fees_none_for,
    last_clause,
    read_answer,
    read_review_answer,
    said_right_after,
    says_no_fee,
)
from ledger_hand.extraction.asset_picking import (
    PICK_REPLY_TOKENS,
    AssetPick,
    pick_asset,
    should_pick,
)
from ledger_hand.extraction.extractor import Extracted, PassageRefused, extract
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.answer import ANSWER_PROMPT
from ledger_hand.extraction.prompts.asset_pick import ASSET_PICK_PROMPT, AssetPickPrompt
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.screen import SCREEN_PROMPT
from ledger_hand.extraction.reply_table import Field as ReplyField
from ledger_hand.extraction.screening import Decision, Screened, screen
from ledger_hand.extraction.unit_currency import currencies_in_unit
from ledger_hand.flows.coin_book import with_confirmed_coins
from ledger_hand.flows.filling import confirm, fill, fill_from_ledger, settle_clash
from ledger_hand.flows.fingerprint import passage_fingerprint
from ledger_hand.flows.guessing import fee_money_to_follow, guessed, money_not_clear
from ledger_hand.flows.last_money import LastMoneyLookup, LastMoneyMiss
from ledger_hand.flows.paid_apart import AskPrice, Taken, paid_apart
from ledger_hand.flows.progress import (
    DEFAULT_TUNING,
    Asked,
    Call,
    Failure,
    MoneyClash,
    Progress,
    Question,
    Setting,
    Stage,
    Step,
    TradeState,
    TradeStatus,
    Tuning,
)
from ledger_hand.flows.questions import make_question
from ledger_hand.flows.said_price_asking import read_said_price, said_price_question
from ledger_hand.ports import ModelErrorKind, ModelParameters, ModelPort, ReplyRecord, StoragePort
from ledger_hand.settings import (
    DEFAULT_CONTEXT_TOKENS,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_TOP_P,
    ModelSettings,
)

_PROMPT_OF = {
    Step.SCREENING: SCREEN_PROMPT.name,
    Step.EXTRACTION: FIRST_PROMPT.name,
    Step.QUESTION: BOOKKEEPER_PROMPT.name,
    Step.ANSWER: ANSWER_PROMPT.name,
    Step.ASSET_PICK: ASSET_PICK_PROMPT.name,
}


def tuning_from(settings: ModelSettings) -> Tuning:
    """这个函数按设置做出调用模型的参数：写追问用设置里自己的温度，其余照设置。

    举例：设置里 question_temperature 是 0.7，写追问就用温度 0.7。
    """
    return Tuning(
        question_parameters=ModelParameters(
            temperature=settings.question_temperature,
            top_p=settings.top_p,
            max_reply_tokens=settings.max_reply_tokens,
            context_tokens=settings.context_tokens,
            timeout_seconds=settings.timeout_seconds,
        )
    )


# --- 开始 ---


def start(
    passage: str,
    model: ModelPort,
    *,
    now: datetime,
    zone: str,
    assets: AssetTable = BUILT_IN_ASSETS,
    tuning: Tuning = DEFAULT_TUNING,
    book: StoragePort | None = None,
    screen_prompt: PromptVersion = SCREEN_PROMPT,
    extract_prompt: PromptVersion = FIRST_PROMPT,
    hold_other_unit: bool = False,
    pick_assets: bool = False,
    pick_prompt: AssetPickPrompt = ASSET_PICK_PROMPT,
    last_money: LastMoneyLookup | None = None,
    unfinished: bool = False,
    name_table: bool = False,
    remembered: tuple[RememberedName, ...] = (),
) -> Progress:
    """这个函数判断 passage、抽取买卖、逐笔检查，并问出第一道追问，返回 Progress。

    assets 是资产表：能交易哪些资产、能用哪些钱计价。
    传了 book，就先查这段话以前的保存。资产表允许当场确认时，再把以前确认过的币加进来。
    小账出错，会在问模型之前就抛它的 StorageError。
    screen_prompt、extract_prompt 是判断和抽取用的提示词版本，不传就用一直在用的版本。
    下面几个开关只有助手打开。Record 页都不开，不开时和以前一样：
    hold_other_unit 把数量带了别的单位的买卖先扣住，不问（held_other_unit）。
    pick_assets 把账本表里找不到的资产名先交给模型，从账本列表里选（pick_prompt）。
    last_money 查资产最后一笔买卖用的钱，用来猜含糊的钱词。
    unfinished 表示账本收有空格的买卖：只问资产和买卖方向，别的空格做成牌。
    name_table 和 remembered 先按公司名表和人以前的回答找资产名（core.stock_names）。

    什么时候出错：now 不带时区偏移，或 zone 不是时区名，抛 ValueError。
    """
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("the current moment must be a datetime that carries an offset")
    if not is_zone_name(zone):
        raise ValueError(f"not a time zone name: {zone!r}")
    seen_before: tuple[EarlierSave, ...] = ()
    if book is not None:
        seen_before = book.earlier_saves(passage_fingerprint(passage))
        if assets.unknown is UnknownAssets.CONFIRM_ON_THE_SPOT:
            assets = dataclasses.replace(
                assets, coins=with_confirmed_coins(assets.coins, book.confirmed_coins())
            )
    progress = Progress(
        Stage.REFUSED,
        passage,
        Setting(now, zone, assets, tuning, unfinished=unfinished),
        seen_before=seen_before,
    )
    screening = screen(passage, model, prompt=screen_prompt, asks_again=tuning.asks_again)
    progress = _with_calls(progress, Step.SCREENING, _calls_of(screening), screen_prompt.name)
    if isinstance(screening, PassageRefused):
        return dataclasses.replace(progress, refused=screening.problem)
    if not isinstance(screening, Screened):
        return _failed(progress, Step.SCREENING, screening)
    if screening.decision is Decision.STOP:
        return dataclasses.replace(progress, stage=Stage.STOPPED, stopped=screening.set_aside)
    if screening.decision is Decision.NO_TRADE:
        return dataclasses.replace(progress, stage=Stage.NO_TRADE)
    progress = dataclasses.replace(progress, set_aside=screening.set_aside)
    picking = pick_prompt if pick_assets else None
    naming = _Naming(table=name_table, remembered=remembered)
    return _extracted(
        progress,
        model,
        extract_prompt,
        hold=hold_other_unit,
        pick=picking,
        last=last_money,
        naming=naming,
    )


@dataclasses.dataclass(frozen=True)
class _Naming:
    """查资产名时先在程序里找的两个来源：公司名表开不开，和人以前的回答。默认都关。"""

    table: bool = False
    remembered: tuple[RememberedName, ...] = ()

    @property
    def on(self) -> bool:
        return self.table or bool(self.remembered)


def _extracted(
    progress: Progress,
    model: ModelPort,
    prompt: PromptVersion,
    *,
    hold: bool = False,
    pick: AssetPickPrompt | None = None,
    last: LastMoneyLookup | None = None,
    naming: _Naming | None = None,
) -> Progress:
    setting = progress.setting
    extraction = extract(
        progress.passage,
        model,
        now=setting.now,
        zone=setting.zone,
        assets=setting.assets,
        prompt=prompt,
        asks_again=setting.tuning.asks_again,
    )
    progress = _with_calls(progress, Step.EXTRACTION, _calls_of(extraction), prompt.name)
    if isinstance(extraction, PassageRefused):
        return dataclasses.replace(progress, stage=Stage.REFUSED, refused=extraction.problem)
    if not isinstance(extraction, Extracted):
        return _failed(progress, Step.EXTRACTION, extraction)
    if not extraction.drafts:
        return dataclasses.replace(progress, stage=Stage.NO_TRADE, issues=extraction.issues)
    drafts = extraction.drafts
    absent: frozenset[int] = frozenset()
    if naming is not None and naming.on:
        drafts, names, absent = _named(drafts, setting, naming)
        progress = dataclasses.replace(progress, names=names)
    if pick is not None:
        drafts, picks = _picked(drafts, setting, model, pick)
        for found in picks:
            progress = _with_calls(progress, Step.ASSET_PICK, found.calls, found.prompt)
        progress = dataclasses.replace(progress, picks=picks)
    totals: list[tuple[int, str]] = []
    if hold and setting.unfinished:
        drafts, totals = _totals_from_units(drafts, extraction.issues, setting.assets)
    no_fees: tuple[tuple[int, str], ...] = ()
    if setting.unfinished:
        drafts, no_fees = _fees_said_none(
            drafts, extraction.issues, progress.passage, setting.assets
        )
    taken = {position for position, _ in totals}
    trades = tuple(
        TradeState(
            draft,
            TradeStatus.CANNOT_RECORD
            if position in absent
            else _held_status(
                position,
                draft,
                extraction.issues,
                setting.assets,
                hold=hold and position not in taken,
            ),
        )
        for position, draft in enumerate(drafts)
    )
    progress = dataclasses.replace(
        progress,
        trades=trades,
        issues=extraction.issues,
        totals_from_units=tuple(totals),
        moneys_said=extraction.moneys_said,
        fees_said_none=no_fees,
    )
    return _next_question(progress, model, last)


# 手续费格里模型抄了原话、却没读出数的那几种问题，比如「no fee」「零手续费」。
_FEE_NOT_READ = frozenset({IssueKind.NOT_A_NUMBER, IssueKind.NUMBER_UNSURE})


def _fees_said_none(
    drafts: tuple[TradeDraft, ...], issues: tuple[Issue, ...], passage: str, assets: AssetTable
) -> tuple[tuple[TradeDraft, ...], tuple[tuple[int, str], ...]]:
    """这个函数把人说了「没有手续费」的那几笔，手续费填成 0，并返回人说的原话。

    只在手续费为空、人的原话又明说没有时才填 0。有三种情况：
    - 模型把「no fee」「零手续费」「手续费是零」抄进了这一笔的手续费格。
    - 整段话只有一笔，最后一个分句说了「…，没有手续费」。
    - 最后一个分句对每一笔都这么说（都没有手续费），或说的笔数正好等于买卖笔数。
      这时每个空的手续费都填 0。但有一笔手续费大于 0，或模型写了读不出数的，就都不填。
    后两种还要求前一个分句以某笔自己的数字结尾（said_right_after）。别的都留空。
    比如转账后说「没有手续费」，那可能说的是转账。
    举例：「…412.5美元一股，没有手续费」→ 手续费填 0，原话是 (0, "没有手续费")。

    为什么放在这里：什么算「没有手续费」只在 extraction.answer_phrase 写一次。
    只有这一步同时有整段话和买卖笔数。只在账本收牌时才跑，Record 页照旧问手续费。
    2026-11-28 产品负责人定：说了没有手续费，就是 0，并做标记。
    """
    said: dict[int, str] = {}
    empty: list[int] = []
    other = False
    for position, draft in enumerate(drafts):
        if draft.fee is not None:
            other = other or not draft.fee.is_zero()
            continue
        copied = next(
            (
                issue
                for issue in issues
                if issue.draft == position
                and issue.field is ReplyField.FEE
                and issue.phrase is not None
            ),
            None,
        )
        if copied is None:
            empty.append(position)
        elif copied.kind in _FEE_NOT_READ and says_no_fee(copied.phrase or ""):
            said[position] = copied.phrase or ""
        elif fees_none_for(copied.phrase or "") is not None:
            empty.append(position)
        else:
            other = True
    clause = last_clause(passage)
    if clause is None or not said_right_after(passage, _stated(drafts), _units(drafts, assets)):
        clause = None
    if clause is not None and len(drafts) == 1 and empty and says_no_fee(clause):
        said[0] = clause
    elif (
        clause is not None and not other and fees_none_for(clause) in (AllTrades.EVERY, len(drafts))
    ):
        said.update(dict.fromkeys(empty, clause))
    filled = tuple(
        dataclasses.replace(draft, fee=Decimal(0)) if position in said else draft
        for position, draft in enumerate(drafts)
    )
    return filled, tuple(sorted(said.items()))


def _units(drafts: tuple[TradeDraft, ...], assets: AssetTable) -> tuple[str, ...]:
    """这个函数返回读数字时用的单位词，和抽取读格里的数字时用的一样。

    顺序是：每笔买卖的资产和手续费的币，人叫资产用的词，再接表里的单位词和钱。
    """
    said = (word for draft in drafts for word in (draft.coin, draft.picked, draft.fee_coin))
    return (*(word for word in said if word), *assets.extra_units, *assets.money_units)


def _stated(drafts: tuple[TradeDraft, ...]) -> list[Decimal]:
    """这个函数返回人亲口给的数量、价和成交金额，程序算出来的不算。"""
    figures = (draft.stated(amount) for draft in drafts for amount in Amount)
    return [figure for figure in figures if figure is not None]


def _totals_from_units(
    drafts: tuple[TradeDraft, ...], issues: tuple[Issue, ...], assets: AssetTable
) -> tuple[tuple[TradeDraft, ...], list[tuple[int, str]]]:
    """这个函数把用钱说的数量（ETH 的「25U」）改成成交金额。

    数量因单位不对被扣住，单位又是一种钱，而且人没说成交金额，就这样改。
    数量清空，成交金额是那个数，没说钱就用那个单位的钱。
    单位不是钱，或和已说的钱不一样，仍然扣住。
    举例：「25U买了点ETH」→ 成交金额 25（USDT），数量留空。

    为什么：「数量带了别的单位，那个数当总花费」。
    出处是 81A 第 5 节第 9 条，2026-11-25 的合同。账本接受数量为空。
    """
    changed = list(drafts)
    taken: list[tuple[int, str]] = []
    for position, draft in enumerate(drafts):
        issue = held_other_unit(position, draft, issues, assets)
        if issue is None or issue.phrase is None or draft.quantity is None:
            continue
        if draft.total is not None:
            continue
        words = currencies_in_unit(issue.phrase, assets)
        if len(words) != 1:
            continue
        unit = words[0].text
        found = assets.money(unit)
        if found.reading not in (MoneyReading.ONE, MoneyReading.VAGUE):
            continue
        if draft.quote is not None and assets.money(draft.quote).code != found.code:
            continue
        said = f"{format(draft.quantity, 'f')}{issue.phrase}"
        changed[position] = dataclasses.replace(
            draft,
            quantity=None,
            total=draft.quantity,
            quote=draft.quote if draft.quote is not None else unit,
            derived=frozenset(),
        )
        taken.append((position, said))
    return tuple(changed), taken


def _named(
    drafts: tuple[TradeDraft, ...], setting: Setting, naming: _Naming
) -> tuple[tuple[TradeDraft, ...], tuple[NameOutcome, ...], frozenset[int]]:
    """这个函数把程序配上的资产名换成代码。返回新草稿、每个名字的结果、被扣住的买卖位置。

    账本里没有的名字，那一笔扣住，不问。
    同一个名字出现在好几笔里只查一次，结果大家共用。
    举例：「微软的股票」，账本里有 MSFT，就换成 MSFT，原话记在 picked。
    举例：「特斯拉」，账本里没有 TSLA，那一笔扣住。
    查的顺序：先看人以前的回答，再看公司名表，不调用模型。
    名字后面的「股」「公司」这类词先去掉。账本里有不止一个代码的名字，照旧追问并附代码。
    """
    found: dict[str, NameOutcome | None] = {}
    named: list[TradeDraft] = []
    absent: set[int] = set()
    for position, draft in enumerate(drafts):
        word = draft.coin
        if word is None:
            named.append(draft)
            continue
        key = spoken_key(word)
        if key not in found:
            found[key] = find_name(word, setting.assets, naming.remembered, table=naming.table)
        outcome = found[key]
        if outcome is not None and isinstance(outcome.found, NameMatched):
            matched = outcome.found
            named.append(dataclasses.replace(draft, coin=matched.code, picked=outcome.word))
            continue
        if outcome is not None and isinstance(outcome.found, NameAbsent):
            absent.add(position)
        named.append(draft)
    outcomes = tuple(outcome for outcome in found.values() if outcome is not None)
    return tuple(named), outcomes, frozenset(absent)


def matched_source(progress: Progress, draft: TradeDraft) -> PickedFrom | None:
    """这个函数返回程序自己配上 draft 的资产时，那个名字是从哪来的。

    来源是公司名表，或人以前的回答。模型从列表里选的不算，不是程序配的就返回 None。
    举例：draft 的 picked 是「微软的股票」，由公司名表配上 → 答公司名表那一项。
    """
    if draft.picked is None or draft.coin is None:
        return None
    return next(
        (
            outcome.found.source
            for outcome in progress.names
            if isinstance(outcome.found, NameMatched)
            and outcome.word == draft.picked
            and outcome.found.code == draft.coin
        ),
        None,
    )


def _sourced[Kept: (TradeRecord, CardRecord)](
    progress: Progress, draft: TradeDraft, kept: Kept
) -> Kept:
    """这个函数给 kept（由 draft 做成的记录或牌）带上程序配出资产的来源，不是程序配的就原样返回。"""
    source = matched_source(progress, draft)
    return kept if source is None else dataclasses.replace(kept, picked_from=source)


def several_named(progress: Progress, position: int) -> NameOutcome | None:
    """这个函数返回 position 位置买卖的资产名，条件是表给了账本里不止一个代码。

    资产格里还是这个名字才算。否则返回 None。
    """
    coin = progress.trades[position].draft.coin
    if coin is None:
        return None
    return next(
        (
            outcome
            for outcome in progress.names
            if isinstance(outcome.found, NameSeveral) and outcome.word == coin.strip()
        ),
        None,
    )


def absent_named(progress: Progress, position: int) -> NameOutcome | None:
    """这个函数返回 position 位置买卖的资产名，条件是账本里没有它的代码，买卖因此被扣住。

    否则返回 None。
    """
    trade = progress.trades[position]
    coin = trade.draft.coin
    if coin is None or trade.status is not TradeStatus.CANNOT_RECORD or trade.reason is not None:
        return None
    return next(
        (
            outcome
            for outcome in progress.names
            if isinstance(outcome.found, NameAbsent) and outcome.word == coin.strip()
        ),
        None,
    )


def _picked(
    drafts: tuple[TradeDraft, ...], setting: Setting, model: ModelPort, prompt: AssetPickPrompt
) -> tuple[tuple[TradeDraft, ...], tuple[AssetPick, ...]]:
    """这个函数把从账本列表里选出的资产填进草稿，并返回每个名字的结果。

    同一个名字出现在好几笔里只交给模型一次，结果大家共用。
    选不中的，那一笔照旧。用到的调用记成 Step.ASSET_PICK，结果记在 Progress.picks。
    """
    assets = setting.assets
    found: dict[str, AssetPick] = {}
    picked: list[TradeDraft] = []
    for draft in drafts:
        word = draft.coin
        if word is None or not should_pick(word, assets):
            picked.append(draft)
            continue
        key = spoken_key(word)
        if key not in found:
            found[key] = pick_asset(
                word, assets, model, prompt=prompt, parameters=_pick_parameters(setting)
            )
        code = found[key].code
        if code is None:
            picked.append(draft)
            continue
        words = (found[key].said or word).strip()
        picked.append(dataclasses.replace(draft, coin=code, picked=words))
    return tuple(picked), tuple(found.values())


def _pick_parameters(setting: Setting) -> ModelParameters:
    """这个函数给选资产的那次调用配参数：温度 0，回复很短。

    为什么温度 0：不管设置里写追问用多少温度，同样的话每次选出同一个资产，才量得准。
    2026-11-25 定。其余照写追问的设置，没有就用设置里的默认值。
    """
    base = setting.tuning.question_parameters
    return ModelParameters(
        temperature=0.0,
        top_p=base.top_p if base is not None else DEFAULT_TOP_P,
        max_reply_tokens=PICK_REPLY_TOKENS,
        context_tokens=base.context_tokens if base is not None else DEFAULT_CONTEXT_TOKENS,
        timeout_seconds=base.timeout_seconds if base is not None else DEFAULT_TIMEOUT_SECONDS,
    )


def _held_status(
    position: int,
    draft: TradeDraft,
    issues: tuple[Issue, ...],
    assets: AssetTable,
    *,
    hold: bool,
) -> TradeStatus:
    if hold and held_other_unit(position, draft, issues, assets) is not None:
        return TradeStatus.CANNOT_RECORD
    return TradeStatus.OPEN


def held_other_unit(
    position: int, draft: TradeDraft, issues: tuple[Issue, ...], assets: AssetTable
) -> Issue | None:
    """这个函数找出 position 位置买卖「数量用了别的单位」的提醒，要扣住就返回它。

    不扣就返回 None。话里说了资产（ETH 的「25U」），才扣。
    没说资产而单位是钱（单说「25U」），也扣。
    没说资产而单位是个资产（「0.1个BTC」）不扣，照旧去问是哪个资产。

    为什么：助手曾把「25U买了点ETH」送成 25 个 ETH、总价 59700 USDT，而人只付了 25 USDT。
    提醒当时有，但没人说出来。2026-11-25 助手验收时发现。
    """
    for issue in issues:
        if issue.kind is not IssueKind.UNIT_NOT_THE_COIN or issue.draft != position:
            continue
        if draft.coin is not None or _is_money(issue.phrase, assets):
            return issue
    return None


def _is_money(unit: str | None, assets: AssetTable) -> bool:
    """这个函数判断 unit 是不是 assets 里的一种钱，比如 U、USDT、美元。"""
    if unit is None:
        return False
    return any(
        assets.money(word.text).reading is not MoneyReading.NOT_MONEY
        for word in currencies_in_unit(unit, assets)
    )


def _failed(progress: Progress, step: Step, result: object) -> Progress:
    """这个函数让这段话在这里结束：模型出错，或它的回复一条也读不出来。"""
    error = getattr(result, "error", None)
    problems = tuple(problem.value for problem in getattr(result, "problems", ()))
    return dataclasses.replace(progress, stage=Stage.FAILED, failure=Failure(step, error, problems))


def _calls_of(result: object) -> tuple[ReplyRecord, ...]:
    calls: tuple[ReplyRecord, ...] = getattr(result, "calls", ())
    return calls


def _with_calls(
    progress: Progress, step: Step, records: tuple[ReplyRecord, ...], prompt: str | None = None
) -> Progress:
    """这个函数把 step 这一步的调用记进 progress，调用过就再记下这一步用的提示词版本。

    prompt 是调用方选的版本名。没传，就用这一步唯一的版本。
    """
    if not records:
        return progress
    calls = (*progress.calls, *(Call(step, record) for record in records))
    prompts = progress.prompts
    if all(used != step for used, _ in prompts):
        prompts = (*prompts, (step, prompt if prompt is not None else _PROMPT_OF[step]))
    return dataclasses.replace(progress, calls=calls, prompts=prompts)


def unbegun(passage: str, *, now: datetime, zone: str, tuning: Tuning = DEFAULT_TUNING) -> Progress:
    """这个函数返回一段话什么都还没做时的样子：没判断，没追问。

    给在流程开始前就结束的调用方用，比如账本给不出资产列表时的助手。
    设置里放内置资产表，没人会读它。
    """
    return Progress(Stage.REFUSED, passage, Setting(now, zone, BUILT_IN_ASSETS, tuning))


# --- 一次处理一笔买卖 ---


def _next_question(
    progress: Progress, model: ModelPort, last: LastMoneyLookup | None = None
) -> Progress:
    """这个函数按顺序处理还开着的买卖，直到某一笔要追问，或没有要问的了。

    检查一笔之前，先在能猜的地方，按账本猜它含糊的钱词（guessing）。
    这样账本最后一笔已经能定下的钱，就不会再问人。
    账本收牌时（unfinished），只问资产和买卖方向，还有账本定不下的含糊钱词，别的空格做成牌。
    """
    trades = list(progress.trades)
    assets = progress.setting.assets
    for position, trade in enumerate(trades):
        if trade.status is not TradeStatus.OPEN:
            continue
        draft, progress = guessed(progress, position, trade.draft, last)
        draft, said, asked, progress = _paid_apart(progress, position, draft, last)
        checked = check_draft(draft, assets, progress.setting.now)
        if asked is None and said is None:
            asked = _worked_across(progress, position, draft, checked)
        if asked is not None:
            trades[position] = TradeState(draft, TradeStatus.OPEN)
            progress = dataclasses.replace(progress, trades=tuple(trades))
            return _asking(progress, position, asked, model)
        if isinstance(checked, TradeRecord):
            if said is not None:
                checked = dataclasses.replace(checked, said_price=said)
            trades[position] = TradeState(
                draft, TradeStatus.RECORDED, _sourced(progress, draft, checked)
            )
            continue
        follow_up = next_follow_up(draft, checked)
        trades[position] = TradeState(draft, TradeStatus.OPEN)
        if isinstance(follow_up, CannotRecord):
            trades[position] = TradeState(
                draft, TradeStatus.CANNOT_RECORD, reason=follow_up.because
            )
            continue
        if progress.setting.unfinished:
            carded = _carded(progress, position, draft, checked, said)
            if isinstance(carded, TradeState):
                trades[position] = carded
                continue
            follow_up = carded
        progress = dataclasses.replace(progress, trades=tuple(trades))
        return _asking(progress, position, follow_up, model)
    return dataclasses.replace(progress, stage=Stage.REVIEWING, trades=tuple(trades), question=None)


def _carded(
    progress: Progress,
    position: int,
    draft: TradeDraft,
    checked: DraftProblems,
    said: SaidPrice | None,
) -> TradeState | Asked:
    """这个函数在账本收牌时，把一笔买卖做成牌，还有要问的就返回要问的。"""
    asked, doubts = _still_asked(progress, position, draft, checked)
    if asked is not None:
        return asked
    card = card_record(
        draft,
        checked,
        progress.setting.assets,
        progress.setting.now,
        money_doubts=doubts,
        taken_as_total=dict(progress.totals_from_units).get(position),
        after_today=_after_today(progress, position),
    )
    if said is not None:
        card = dataclasses.replace(card, said_price=said)
    return TradeState(draft, TradeStatus.UNFINISHED, card=_sourced(progress, draft, card))


def _paid_apart(
    progress: Progress, position: int, draft: TradeDraft, last: LastMoneyLookup | None
) -> tuple[TradeDraft, SaidPrice | None, Asked | None, Progress]:
    """这个函数处理一笔用另一种钱付的买卖，返回草稿、单独存的价、要问的东西和进度。

    不是这样送的买卖原样返回。该这样送、却没说用资产自己的钱的价，就去问这个价。
    这样送而没有数量的，问数量，即使账本收牌也问，因为没有数量就算不出汇率。
    """
    apart, progress = paid_apart(progress, position, draft, last)
    if isinstance(apart, AskPrice):
        return draft, None, apart.asked, progress
    if not isinstance(apart, Taken):
        return draft, None, None, progress
    if apart.draft.quantity is None:
        asked = AskCell(Cell.QUANTITY, Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL)
        return apart.draft, apart.said, asked, progress
    return apart.draft, apart.said, None, progress


# 要跨两种钱去算的那一样，改成问的是哪一格。
_AMOUNT_CELL = {Amount.QUANTITY: Cell.QUANTITY, Amount.PRICE: Cell.PRICE, Amount.TOTAL: Cell.TOTAL}

# 说明一笔买卖的价或成交金额点了另一种钱的那几种问题。
_ACROSS = frozenset({IssueKind.UNIT_NOT_THE_PRICE_CURRENCY, IssueKind.MONEY_NOT_CLEAR})


def _worked_across(
    progress: Progress, position: int, draft: TradeDraft, checked: TradeRecord | DraftProblems
) -> AskCell | None:
    """这个函数在要跨两种钱去算第三样时，改成返回要问的那一格，不去算。

    看的是价或成交金额点了另一种钱的买卖，而且数量、价、成交金额只说了两样。
    抽取会说明：用了别的钱的单位，或含糊词旁边有别的钱。
    第三样不拿两种钱的数去算，改成问，即使账本收牌也问。
    钱是账本不计价的，那笔根本记不了，照旧先告诉人，不问。
    举例：「用欧元买了2股KO，一股69.5美元」→ 问成交金额，绝不算成 139。

    为什么：「任何时候不许跨两种钱去算第三样」（87B 第 4 部分第 4 条，2026-11-25）。
    按 paid_apart 送的买卖到不了这里，它的价不是用付款的钱说的。
    """
    if isinstance(checked, TradeRecord):
        blank = checked.derived
    elif isinstance(next_follow_up(draft, checked), CannotRecord):
        # 根本记不了的买卖照旧先告诉人，不问。
        return None
    else:
        stated = [amount for amount in Amount if draft.stated(amount) is not None]
        blank = next(iter(set(Amount) - set(stated))) if len(stated) == 2 else None
    if blank is None:
        return None
    across = any(
        issue.draft == position
        and issue.kind in _ACROSS
        and (
            issue.kind is IssueKind.UNIT_NOT_THE_PRICE_CURRENCY
            or issue.field is ReplyField.PRICE_CURRENCY
        )
        for issue in progress.issues
    )
    if not across:
        return None
    return AskCell(_AMOUNT_CELL[blank], Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL)


# 账本收牌之后仍要问的两种问题：哪个资产，买还是卖。
# 账本两样都不收空的（81A 第 2 节第 1 条）。含糊的钱词另外判断（_vague_verdict）。
_STILL_ASKED = frozenset({Destination.ASK_SIDE, Destination.ASK_COIN, Destination.CONFIRM_COIN})

# 含糊的钱词所在的牌上格子，按检查记下的问题分。
_VAGUE_CELLS = {
    Missing.QUOTE: (Field.QUOTE_ASSET_ID, ReplyField.PRICE_CURRENCY),
    Missing.FEE_COIN: (Field.FEE_ASSET_ID, ReplyField.FEE_CURRENCY),
}


def _still_asked(
    progress: Progress, position: int, draft: TradeDraft, problems: DraftProblems
) -> tuple[Asked | None, dict[Field, str]]:
    """这个函数返回账本收牌之后一笔买卖还要问的问题，没有就返回 None。

    没有问题时，也一并返回每个含糊钱词被怀疑的原因，按牌上的格子分，给牌用。
    举例：ETH 买了「30刀」，而它最近一天既用了 USDT 又用了美元 → 不问，用的钱标成可疑。
    """
    found = set(problems.missing) | set(problems.violations)
    doubts: dict[Field, str] = {}
    for problem, destination in FOLLOW_UP_ORDER:
        if problem not in found:
            continue
        if destination in _STILL_ASKED:
            return _asked(follow_up_for(problem, draft)), doubts
        if problem in _VAGUE_CELLS:
            field, reply_field = _VAGUE_CELLS[problem]
            word = draft.quote if problem is Missing.QUOTE else draft.fee_coin
            verdict = _vague_verdict(progress, position, draft, word, reply_field)
            if verdict is _ASK:
                return _asked(follow_up_for(problem, draft)), doubts
            if isinstance(verdict, str):
                doubts[field] = verdict
    return None, doubts


def _asked(follow_up: FollowUp) -> Asked:
    """这个函数把 follow_up 当作一道追问返回。

    表里不通向任何追问的问题是程序错误，抛 AssertionError。
    """
    if isinstance(follow_up, CannotRecord):
        raise AssertionError(f"{follow_up.because} leads to no question")
    return follow_up


def _after_today(progress: Progress, position: int) -> str | None:
    """这个函数返回 position 位置买卖说的时间里，被读时间拒绝的那个「今天之后」的日子。

    话里点了日子，就返回日期，比如 2026-11-25。没点日子，就返回原话。没有这种情况返回 None。
    """
    setting = progress.setting
    for issue in progress.issues:
        if (
            issue.kind is IssueKind.TIME_REFUSED
            and issue.draft == position
            and issue.cause is Refusal.IN_THE_FUTURE
            and issue.phrase is not None
        ):
            day = day_named(issue.phrase, setting.now, setting.zone)
            return day.isoformat() if day is not None else f'"{issue.phrase}"'
    return None


class _Ask:
    """这个类表示：这个钱词照旧要问人。"""


_ASK = _Ask()


def _vague_verdict(
    progress: Progress,
    position: int,
    draft: TradeDraft,
    word: str | None,
    reply_field: ReplyField,
) -> _Ask | str | None:
    """这个函数判断一个含糊的钱词：要问人、要怀疑（并说原因），还是根本不含糊。

    手续费的钱词先判断：买卖自己的钱没定成 USDT 或美元时，它永远不猜。
    账本最后一笔也帮不上，直接怀疑（21B 第 5 部分 2a）。
    举例：「一股410，手续费1美金」→ 手续费的钱留空，标成可疑。
    账本里没有这个资产的买卖，或问不成，要问人。因为这时没法排除「没有买卖」。
    规矩没点到的情况也要问人（81A 第 2 节第 2 条，合同复审必改第 5 条）。
    资产最近一天用了 USDT 和美元两种，或最后一笔用了别的钱，就怀疑（合同表 B，2026-11-25）。
    """
    assets = progress.setting.assets
    if word is None or assets.money(word).reading is not MoneyReading.VAGUE:
        return None
    coin = assets.find(draft.coin) if draft.coin is not None else None
    if money_not_clear(progress, position, reply_field) or coin is None:
        return _ASK
    if reply_field is ReplyField.FEE_CURRENCY and fee_money_to_follow(draft.quote, assets) is None:
        return money_doubt_fee(word)
    last = dict(progress.last_moneys).get(coin.symbol)
    if last is None:
        return _ASK
    if last.miss is LastMoneyMiss.TWO_MONEYS:
        return money_doubt_two(word, coin.symbol)
    found = last.found
    if found is not None and found.money not in VAGUE_MONEY_CODES:
        return money_doubt_other(word, found)
    return _ASK


def _asking_said_price(
    progress: Progress, position: int, asked: AskSaidPrice, again: str | None = None
) -> Progress:
    """这个函数追问「一个单位用资产自己的钱值多少」：问的是程序自己的话，不经过模型。"""
    question = said_price_question(position, len(progress.trades), asked, again)
    return dataclasses.replace(progress, stage=Stage.ASKING, question=question, note=None)


def _said_price_answered(
    progress: Progress,
    question: Question,
    asked: AskSaidPrice,
    text: str,
    model: ModelPort,
    last: LastMoneyLookup | None,
) -> Progress:
    """这个函数处理对这道追问的回答，由程序读，不由模型读。"""
    read = read_said_price(text, asked, progress.setting.assets)
    if read.command is Command.CANCEL:
        return cancel(progress)
    if read.command is Command.SKIP:
        return _settle(progress, question.trade, TradeStatus.SKIPPED, model, last)
    if read.price is None:
        return _asking_said_price(progress, question.trade, asked, again=read.not_used)
    said = SaidPrice(amount=read.price, money=asked.money, paid=asked.paid)
    prices = tuple(pair for pair in progress.said_prices if pair[0] != question.trade)
    progress = dataclasses.replace(progress, said_prices=(*prices, (question.trade, said)))
    return _next_question(progress, model, last)


def _asking(
    progress: Progress,
    position: int,
    asked: Asked,
    model: ModelPort,
    candidates: tuple[OccurredTime, ...] = (),
) -> Progress:
    if isinstance(asked, AskSaidPrice):
        return _asking_said_price(progress, position, asked)
    question, calls = make_question(
        position,
        len(progress.trades),
        asked,
        progress.trades[position].draft,
        progress.issues,
        progress.setting,
        model,
        candidates,
    )
    progress = _with_calls(progress, Step.QUESTION, tuple(call.record for call in calls))
    several = several_named(progress, position)
    if several is not None and isinstance(asked, AskCell) and asked.cell is Cell.COIN:
        question = dataclasses.replace(question, notes=(*question.notes, several_note(several)))
    return dataclasses.replace(progress, stage=Stage.ASKING, question=question, note=None)


def several_note(outcome: NameOutcome) -> str:
    """这个函数写一条程序自己的提示，放在「哪个资产」这道追问下面。

    用在资产名在表里对应账本里不止一个代码的时候。写好问法之后才加，不送给模型。
    举例：名字是「谷歌」→ 答下面这句：
    "谷歌" may be GOOGL or GOOG in your ledger; please answer with the code.
    """
    codes = " or ".join(outcome.found.codes) if isinstance(outcome.found, NameSeveral) else ""
    return f'"{outcome.word}" may be {codes} in your ledger; please answer with the code.'


# --- 回答 ---


def answer(
    progress: Progress,
    text: str,
    model: ModelPort,
    *,
    last_money: LastMoneyLookup | None = None,
) -> Progress:
    """这个函数把 text 读成对等待中的追问的回答，全都定下来之后读成命令。

    last_money 和 start 里的一样，调用方每次传同一个。

    什么时候出错：现在没有在问的追问，也没到全部定下来的阶段，抛 ValueError。
    """
    if progress.stage is Stage.REVIEWING:
        return _reviewed(progress, text)
    question = progress.question
    if progress.stage is not Stage.ASKING or question is None:
        raise ValueError(f"nothing is being asked: {progress.stage.value}")
    if isinstance(question.asked, AskSaidPrice):
        return _said_price_answered(progress, question, question.asked, text, model, last_money)
    trade = progress.trades[question.trade]
    setting = progress.setting
    reading = read_answer(
        text,
        question.asked,
        model,
        AnswerSetting(
            now=setting.now,
            zone=setting.zone,
            assets=setting.assets,
            coin=trade.draft.coin,
            fee_coin=trade.draft.fee_coin,
            candidates=question.candidates,
        ),
        asks_again=setting.tuning.asks_again,
    )
    progress = _with_calls(progress, Step.ANSWER, reading.calls)
    return _answered(progress, question, reading, model, last_money)


def _answered(
    progress: Progress,
    question: Question,
    reading: AnswerReading,
    model: ModelPort,
    last: LastMoneyLookup | None = None,
) -> Progress:
    outcome = reading.outcome
    if isinstance(outcome, Commanded):
        progress = dataclasses.replace(progress, clash=None)
        if outcome.command is Command.CANCEL:
            return cancel(progress)
        return _settle(progress, question.trade, TradeStatus.SKIPPED, model, last)
    if isinstance(outcome, NotRead):
        return _asked_again(progress, question, outcome)
    if isinstance(outcome, TwoTimes):
        return _asking(
            progress, question.trade, question.asked, model, (outcome.earlier, outcome.later)
        )
    trades = list(progress.trades)
    draft = trades[question.trade].draft
    assets = progress.setting.assets
    clash = progress.clash
    if isinstance(outcome, Confirmed) and isinstance(question.asked, ConfirmCoin):
        draft, assets = confirm(draft, assets, question.asked, outcome.confirmation)
    elif isinstance(outcome, Filled) and clash is not None and isinstance(outcome.value, str):
        draft = settle_clash(draft, clash, outcome.value, assets)
        clash = None
    elif isinstance(outcome, Filled) and assets.from_ledger:
        filled = fill_from_ledger(draft, outcome, assets, question.trade)
        if isinstance(filled, MoneyClash):
            progress = dataclasses.replace(progress, clash=filled)
            return _asking_which_money(progress, filled, model)
        draft = filled
    elif isinstance(outcome, Filled):
        draft = fill(draft, outcome)
    trades[question.trade] = TradeState(draft, TradeStatus.OPEN)
    setting = dataclasses.replace(progress.setting, assets=assets)
    progress = dataclasses.replace(progress, trades=tuple(trades), setting=setting, clash=clash)
    return _next_question(progress, model, last)


def _asking_which_money(progress: Progress, clash: MoneyClash, model: ModelPort) -> Progress:
    """这个函数在回答点了另一种钱时，问这笔买卖（或手续费）原来到底是哪种钱。

    问的是计价货币空着时的那道问题，旁边加一条提示。
    提示说清买卖原来用什么钱、回答说了什么钱。
    举例：Before, this trade was priced in USDT; now you said 2400 美元. Which is it?
    """
    if clash.cell is Cell.FEE:
        asked = AskCell(Cell.FEE_COIN, Missing.FEE_COIN)
        what = "its fee was taken"
    else:
        asked = AskCell(Cell.QUOTE, Missing.QUOTE)
        what = "this trade was priced"
    guess = " (a guess from the ledger's last trade)" if clash.guessed else ""
    note = (
        f"Before, {what} in {clash.before}{guess}; now you said "
        f"{format(clash.value, 'f')} {clash.said}. Which is it?"
    )
    progress = _asking(progress, clash.trade, asked, model)
    question = progress.question
    if question is None:
        return progress
    return dataclasses.replace(
        progress, question=dataclasses.replace(question, notes=(note, *question.notes))
    )


# 回答没被采用的原因里，字面带「币」的那一种，换成账本自己的表的说法。
_LEDGER_ANSWER_WORDS = {
    AnswerProblem.UNIT_NOT_THE_COIN: "the quantity names an asset other than the trade's",
}


def _reason(outcome: NotRead, *, ledger: bool = False) -> str:
    reason = outcome.problem.value
    if ledger:
        reason = _LEDGER_ANSWER_WORDS.get(outcome.problem, reason)
    if outcome.cause is not None:
        reason += f" ({outcome.cause.value})"
    return reason


def _asked_again(progress: Progress, question: Question, outcome: NotRead) -> Progress:
    ledger = progress.setting.assets.from_ledger
    again = dataclasses.replace(
        question, again=_reason(outcome, ledger=ledger), model_failure=_model_failure(outcome)
    )
    return dataclasses.replace(progress, question=again)


def _model_failure(outcome: NotRead) -> ModelErrorKind | None:
    """这个函数返回模型出错的类型，仅当回答读不出的原因就是模型出错。"""
    if outcome.problem is AnswerProblem.MODEL_FAILED and isinstance(outcome.cause, ModelErrorKind):
        return outcome.cause
    return None


def _settle(
    progress: Progress,
    position: int,
    status: TradeStatus,
    model: ModelPort,
    last: LastMoneyLookup | None = None,
) -> Progress:
    trades = list(progress.trades)
    trades[position] = TradeState(trades[position].draft, status)
    return _next_question(dataclasses.replace(progress, trades=tuple(trades)), model, last)


# --- 所有买卖都定下来之后 ---


def _reviewed(progress: Progress, text: str) -> Progress:
    said = read_review_answer(text)
    if said is Review.DONE:
        return finish(progress)
    if said is Review.CANCEL:
        return cancel(progress)
    if isinstance(said, RemoveTrade):
        return remove(progress, said.number)
    return dataclasses.replace(progress, note=_reason(said))


def remove(progress: Progress, number: int) -> Progress:
    """这个函数把编号为 number（从 1 数起）的已记录买卖去掉，算作跳过。

    什么时候出错：还没全部定下来，抛 ValueError。
    没有这笔已记录的买卖，不抛错，只在 note 里写一句。
    """
    if progress.stage is not Stage.REVIEWING:
        raise ValueError(f"a trade can be removed only once all is settled: {progress.stage.value}")
    position = number - 1
    if not 0 <= position < len(progress.trades) or (
        progress.trades[position].status is not TradeStatus.RECORDED
    ):
        return dataclasses.replace(progress, note=f"there is no recorded trade {number}")
    trades = list(progress.trades)
    trades[position] = TradeState(trades[position].draft, TradeStatus.SKIPPED)
    return dataclasses.replace(progress, trades=tuple(trades), note=None)


def cancel(progress: Progress) -> Progress:
    """这个函数放弃整段话，什么都不留。

    什么时候出错：现在不能放弃（只有追问中和复核时可以），抛 ValueError。
    """
    if not progress.can_cancel:
        raise ValueError(f"the passage cannot be dropped now: {progress.stage.value}")
    return dataclasses.replace(progress, stage=Stage.CANCELLED, question=None, note=None)


def finish(progress: Progress) -> Progress:
    """这个函数把记录定稿。

    什么时候出错：还没全部定下来，抛 ValueError。
    """
    if progress.stage is not Stage.REVIEWING:
        raise ValueError(f"the records are final only once all is settled: {progress.stage.value}")
    return dataclasses.replace(progress, stage=Stage.DONE, note=None)


def retuned(progress: Progress, tuning: Tuning) -> Progress:
    """这个函数返回从下一步起按新的 tuning 调用模型的 progress，别的都不变。

    tuning 没变就原样返回。
    """
    if progress.setting.tuning == tuning:
        return progress
    setting = dataclasses.replace(progress.setting, tuning=tuning)
    return dataclasses.replace(progress, setting=setting)
