"""这个文件管一件事：按设置和这台机器的情况，把程序的各个零件接在一起。

assemble 返回 Parts：模型、小账、资产表、时钟、时区，和造它们用的设置。
界面拿到 Parts，交给各个 flows。flows 自己从不读设置、时钟和时区。
造零件时不发请求、不打开文件。
模型第一次被调用才碰服务器，小账第一次用才打开或新建。
设置或改动被拒、机器时区没有程序认的名字，都抛 AssemblyError。
ledger_link、link_ledger、link_keeper 管和真账本的助手连接。
只有这个文件可以引入 tzlocal，也只有界面可以引入这个文件。

一个决定：Parts 里的设置是 effective_settings 算过的。
指名服务（比如 deepseek）的地址和模型，在这里填好一次。
这样各处说到地址和模型，说的都是同一个。
每次造都从环境重新开始。所以设置页把插头切回本机，就回到环境里的地址和模型。
设置页上贴的 DeepSeek 密钥单独交进来（deepseek_key），不当作文字改动。
"""

from __future__ import annotations

import atexit
import enum
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from decimal import Decimal

import tzlocal

from ledger_hand import __version__
from ledger_hand.core.assets import BUILT_IN_ASSETS, AssetTable
from ledger_hand.core.zones import is_zone_name
from ledger_hand.flows.progress import Tuning
from ledger_hand.flows.recording import tuning_from
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.flows.uploading import VisionModelCheck, VisionModelPresence
from ledger_hand.ledger.demo_euro import demo_ledger_with_euro_rates
from ledger_hand.ledger.link_client import LedgerLink, LinkSetup
from ledger_hand.ledger.link_failures import LinkToken
from ledger_hand.ledger.link_keeper import LinkKeeper
from ledger_hand.ledger.link_ledger import LinkLedger, ToolCaller
from ledger_hand.llm.connect import check_plug, connect_model, connect_vision_model
from ledger_hand.llm.ollama_identity import ask_identity
from ledger_hand.ports import LedgerPort, ModelError, ModelErrorKind, ModelPort, StoragePort
from ledger_hand.settings import (
    DEFAULT_ASSISTANT_STEPS,
    DEFAULT_NAME_TABLE,
    DEFAULT_PRICE_GAP_TIMES,
    DEFAULT_RATE_GAP_PERCENT,
    DEFAULT_REMEMBER_NAMES,
    LEDGER_DIRECTORY_VARIABLE,
    AssistantLedger,
    DataPlaces,
    LedgerLinkSettings,
    ModelSettings,
    Plug,
    Secret,
    SettingsError,
    Switch,
    Variable,
    apply_changes,
    effective_settings,
    load_assistant_ledger,
    load_assistant_steps,
    load_data_places,
    load_ledger_link_settings,
    load_model_settings,
    load_name_table,
    load_price_gap_times,
    load_rate_gap_percent,
    load_remember_names,
)
from ledger_hand.storage.sqlite_store import SqliteStore


@dataclass(frozen=True)
class Parts:
    """这个类是界面交给 flows 的全部零件。

    模型和小账：model、tuning、book；assets 是记每段话用的资产表，目前一直是内置那张。
    时间：clock 给带偏移的现在时刻，zone 是读一段话时用的时区名。
    settings 是造模型和 tuning 用的设置，places 是数据放哪里（导出文件夹在其中）。
    places 是 None 时没有数据文件夹，也就不提供导出。
    念截图：vision_model 念图，vision_check 问服务器有没有这个模型。云端插头下两个都是 None。
    助手页：ledger 是助手找的账本，ledger_kind 是哪一种账本，没交进来就都是 None。
    assistant_steps 是助手一轮最多问几次模型，price_gap 是成交价和市场价差几倍算差得远。
    rate_gap 是另一种钱付的买卖，汇率和上次差百分之几算差得远。
    name_table 和 remember_names：账本名单不认识的名字，是否按公司名对照表、按用户以前的回答去配。
    带 _refused 的是这项设置被拒的原因，有就说明被拒了，助手页不发任何东西并说明原因。
    first_ledger 是助手页新开一页先找哪个账本。
    """

    model: ModelPort
    tuning: Tuning
    book: StoragePort
    assets: AssetTable
    clock: Callable[[], datetime]
    zone: str
    settings: ModelSettings = field(default_factory=ModelSettings)
    places: DataPlaces | None = None
    vision_model: ModelPort | None = None
    vision_check: VisionModelCheck | None = None
    ledger: LedgerPort | None = None
    ledger_kind: LedgerKind | None = None
    assistant_steps: int = DEFAULT_ASSISTANT_STEPS
    steps_refused: str | None = None
    price_gap: Decimal = DEFAULT_PRICE_GAP_TIMES
    price_gap_refused: str | None = None
    rate_gap: Decimal = DEFAULT_RATE_GAP_PERCENT
    rate_gap_refused: str | None = None
    name_table: bool = DEFAULT_NAME_TABLE is Switch.ON
    remember_names: bool = DEFAULT_REMEMBER_NAMES is Switch.ON
    names_refused: str | None = None
    first_ledger: AssistantLedger = AssistantLedger.DEMO
    first_ledger_refused: str | None = None


class AssemblyProblem(enum.Enum):
    """这个类说明零件为什么造不出来。"""

    SETTING_REFUSED = "a setting was refused"
    CHANGE_REFUSED = "a change made on the settings page was refused"
    NO_ZONE_NAME = "the machine's time zone has no name the program takes"


class AssemblyError(Exception):
    """这个类是「零件造不出来」的错误，problem 说明是哪一种，detail 多说几句。"""

    def __init__(self, problem: AssemblyProblem, detail: str = "") -> None:
        self.problem = problem
        self.detail = detail
        super().__init__(f"{problem.value}: {detail}" if detail else problem.value)


def assemble(
    changes: Mapping[Variable, str] | None = None, *, deepseek_key: Secret | None = None
) -> Parts:
    """这个函数按设置、changes 里的改动和机器的时区，造出全部零件。

    changes 是设置页交来的改动（变量到文字）。
    先从环境读模型设置，再用 apply_changes 把改动放进去，读法和检查和环境里的值完全一样。
    所以设置页没改的东西（比如密钥）仍然是环境里设的样子。
    deepseek_key 是设置页上贴的 DeepSeek 密钥，有就顶替环境里那把，没有就用环境的。
    它走单独的路，因为文字改动会被存着、会出现在提示句里，密钥不能走那条路。
    先查环境本身，再放密钥：启动时插头设成 deepseek 却没有密钥，照旧拒绝。
    整套零件从结果重新造，改动就传到每个由设置来的零件。
    改动不会写回环境，也不写到别的地方。

    什么时候出错：环境里的设置被拒，或设置和所选插头不配，抛 AssemblyError（SETTING_REFUSED）。
    改动被拒，或改动使设置和插头不配，抛 AssemblyError（CHANGE_REFUSED）。
    机器的时区没有程序认的名字，抛 AssemblyError（NO_ZONE_NAME）。
    """
    try:
        read = load_model_settings()
        places = load_data_places()
        check_plug(effective_settings(read))
    except SettingsError as error:
        raise AssemblyError(AssemblyProblem.SETTING_REFUSED, str(error)) from error
    try:
        if deepseek_key is not None:
            read = replace(read, deepseek_key=deepseek_key)
        settings = effective_settings(apply_changes(read, changes or {}))
        model = connect_model(settings)
    except SettingsError as error:
        raise AssemblyError(AssemblyProblem.CHANGE_REFUSED, str(error)) from error
    zone = machine_zone()
    if zone is None:
        raise AssemblyError(AssemblyProblem.NO_ZONE_NAME)
    local = settings.plug is Plug.LOCAL
    steps, steps_refused = _steps()
    gap, gap_refused = _price_gap()
    rate_gap, rate_gap_refused = _rate_gap()
    table, remembering, names_refused = _names()
    first, first_refused = _first_ledger()
    return Parts(
        model=model,
        tuning=tuning_from(settings),
        book=SqliteStore(places.book),
        assets=BUILT_IN_ASSETS,
        clock=read_clock,
        zone=zone,
        settings=settings,
        places=places,
        vision_model=connect_vision_model(settings) if local else None,
        vision_check=_vision_model_check(settings) if local else None,
        # 演示账本和真账本一样收有空格的牌。
        # 它有查现金余额的工具（demo_cash）。
        # 它也有欧元，每个资产标明用哪种钱计价。
        # 它还有查汇率的工具，里面是两个编出来的汇率（demo_euro）。
        ledger=demo_ledger_with_euro_rates(),
        ledger_kind=LedgerKind.DEMO,
        assistant_steps=steps,
        steps_refused=steps_refused,
        price_gap=gap,
        price_gap_refused=gap_refused,
        rate_gap=rate_gap,
        rate_gap_refused=rate_gap_refused,
        name_table=table,
        remember_names=remembering,
        names_refused=names_refused,
        first_ledger=first,
        first_ledger_refused=first_refused,
    )


def _first_ledger() -> tuple[AssistantLedger, str | None]:
    """这个函数读新开一页先找哪个账本，设置被拒就用演示账本，并带回原因。"""
    try:
        return load_assistant_ledger(), None
    except SettingsError as error:
        return AssistantLedger.DEMO, str(error)


def _steps() -> tuple[int, str | None]:
    """这个函数读助手一轮最多问几次模型，设置被拒就用默认值，并带回原因。

    步数被拒只会让助手页停发，它会说明原因，记买卖页和设置页照常。
    """
    try:
        return load_assistant_steps(), None
    except SettingsError as error:
        return DEFAULT_ASSISTANT_STEPS, str(error)


def _price_gap() -> tuple[Decimal, str | None]:
    """这个函数读成交价和市场价差几倍算差得远，设置被拒就用默认值，并带回原因。

    和步数一样，被拒只会让助手页停发，它会说明原因。
    """
    try:
        return load_price_gap_times(), None
    except SettingsError as error:
        return DEFAULT_PRICE_GAP_TIMES, str(error)


def _rate_gap() -> tuple[Decimal, str | None]:
    """这个函数读汇率差百分之几算差得远，设置被拒就用默认值，并带回原因。

    和价差一样，被拒只会让助手页停发，它会说明原因。
    """
    try:
        return load_rate_gap_percent(), None
    except SettingsError as error:
        return DEFAULT_RATE_GAP_PERCENT, str(error)


def _names() -> tuple[bool, bool, str | None]:
    """这个函数读名字要不要按对照表配、按用户以前的回答配。
    设置被拒就用默认值，并带回原因。

    和价差一样，被拒只会让助手页停发。
    """
    try:
        return load_name_table(), load_remember_names(), None
    except SettingsError as error:
        return DEFAULT_NAME_TABLE is Switch.ON, DEFAULT_REMEMBER_NAMES is Switch.ON, str(error)


def _vision_model_check(settings: ModelSettings) -> VisionModelCheck:
    """这个函数造出一个检查：问设置里那台服务器，有没有念截图用的模型。

    问的办法是 ollama_identity.ask_identity，只是把模型名换成 vision_model。
    模型不在服务器的清单里，答 MISSING；有，答 PRESENT；别的失败原样抛 ModelError。
    """
    vision = replace(settings, model=settings.vision_model)

    def check() -> VisionModelPresence:
        try:
            ask_identity(vision)
        except ModelError as error:
            if error.kind is ModelErrorKind.MODEL_NOT_FOUND:
                return VisionModelPresence.MISSING
            raise
        return VisionModelPresence.PRESENT

    return check


def read_clock() -> datetime:
    """这个函数读这台机器的钟，返回现在的时刻，用 UTC。"""
    return datetime.now(timezone.utc)


def machine_zone() -> str | None:
    """这个函数读这台机器的时区名，程序认这个名字才返回，不认或读不出就返回 None。

    举例：机器在上海，答 "Asia/Shanghai"。
    """
    try:
        name = tzlocal.get_localzone_name()
    except (LookupError, OSError, ValueError):
        return None
    return name if is_zone_name(name) else None


def make_link_token() -> LinkToken:
    """这个函数造一个新的助手连接口令：24 个随机字节写成 base64url，共 32 个字符。

    每次都是新的，只放在内存里。口令由连接和账本页共用。
    """
    return LinkToken(secrets.token_urlsafe(24))


def link_ledger(link: LedgerLink, model_name: str) -> LinkLedger:
    """这个函数在已经启动的 link 上，造出真账本的插头。

    「今天」用这台机器的日期。
    model_name 是账本在改动历史里写的、助手背后的模型名。
    """
    return LinkLedger(
        link, model_name=model_name, today=lambda: datetime.now().date(), timer=time.monotonic
    )


def ledger_link(settings: LedgerLinkSettings | None = None) -> LedgerLink | None:
    """这个函数造出助手连接的客户端，只造不启动；没设账本文件夹就返回 None。

    设置没传就从环境读。
    读的有账本文件夹、两个端口、启动连接用的变量，和握手时用的这个程序的版本。
    口令每次现造（make_link_token）。
    端口被拒，抛设置模块的 SettingsError。
    """
    read = load_ledger_link_settings() if settings is None else settings
    if read.directory is None:
        return None
    return LedgerLink(
        LinkSetup(
            ledger_directory=read.directory,
            token=make_link_token(),
            hand_version=__version__,
            port=read.link_port,
            page_port=read.page_port,
            environment=read.environment,
        )
    )


class LinkNotSet(enum.Enum):
    """这个类说明为什么没有助手连接可启动。"""

    NO_FOLDER = f"{LEDGER_DIRECTORY_VARIABLE} is not set"
    SETTING_REFUSED = "a setting of the assistant link was refused"


@dataclass(frozen=True)
class NoLink:
    """这个类说明没有助手连接的原因，设置被拒时带上设置自己说的话。"""

    reason: LinkNotSet
    detail: str = ""


def link_keeper() -> LinkKeeper | NoLink:
    """这个函数造出整个程序唯一的助手连接保管者，造不了就说明原因。

    助手页的各个浏览器标签共用它：每次启动都用 ledger_link 造一条新连接（新口令），
    每个插头都是 link_ledger。程序退出时（atexit）把它停掉。
    就算不停，输入一关，连接自己也会走。整个程序只造一次，因为它的端口是固定的。

    没有账本文件夹，或端口被拒，返回 NoLink 并说明是哪一种。
    """
    try:
        settings = load_ledger_link_settings()
    except SettingsError as error:
        return NoLink(LinkNotSet.SETTING_REFUSED, str(error))
    if settings.directory is None:
        return NoLink(LinkNotSet.NO_FOLDER)

    def make_link() -> LedgerLink:
        built = ledger_link(settings)
        assert built is not None  # 账本文件夹刚才已经查过了
        return built

    def make_plug(caller: ToolCaller, model_name: str) -> LedgerPort:
        return LinkLedger(
            caller, model_name=model_name, today=lambda: datetime.now().date(), timer=time.monotonic
        )

    keeper = LinkKeeper(make_link, make_plug)
    atexit.register(keeper.stop)
    return keeper
