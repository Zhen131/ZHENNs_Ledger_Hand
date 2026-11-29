"""这个文件管一件事：程序自带的常见公司名表，以及说出口的公司名怎么对上代码。

用户说的资产名（"微软的股票"）账本自己的清单不认识时，助手用这里的两样东西：

- ``COMPANY_NAMES``：在美国上市的常见公司的中文名，各配它的股票代码。
  这是固定数据，写在代码里，只增加行。
- ``RememberedName``：用户以前用一个代码回答过的名字，记在这台机器的一个普通文件里
  （由 ``flows.asset_names`` 读写）。这个文件只读传进来的条目。

``find_name`` 先查记下的回答，再查表，所以用户的回答压过表。
名字必须整个对上，绝不按名字的一部分或相像去对。

为什么用表，不让模型去对：模型拿到账本清单后，会乱对。
它把账本里没有的名字硬对到有的资产上（"谷歌" 对成 AAPL）。
所以这一步不交给模型（2026-11-27 定）。这个文件不读文件、时钟和设置。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.coins import BUILT_IN_COINS, USDT_WORDS, spoken_key
from ledger_hand.core.ledger_limits import is_symbol
from ledger_hand.core.ledger_table import MONEY_WORDS, VAGUE_MONEY_WORDS
from ledger_hand.core.trade import PickedBy, PickedFrom

# 在美国交易所上市的常见公司：人们叫的中文名，配上它们在那里的代码。
# 只收确定是公司通用叫法的名字。只收能写成账本代码的代码，
# 伯克希尔哈撒韦的 "BRK.B" 写不成，所以不收。加公司只加行；改行或删行要有理由。
# 2026-11-27 选的：大公司和家喻户晓的品牌，不是照任何一句测试的话选的。
COMPANY_NAMES: tuple[tuple[str, tuple[str, ...]], ...] = (
    # 科技。
    ("苹果", ("AAPL",)),  # Apple Inc.
    ("微软", ("MSFT",)),  # Microsoft Corporation
    ("谷歌", ("GOOGL", "GOOG")),  # Alphabet Inc., class A and class C shares
    ("亚马逊", ("AMZN",)),  # Amazon.com, Inc.
    ("英伟达", ("NVDA",)),  # NVIDIA Corporation
    ("特斯拉", ("TSLA",)),  # Tesla, Inc.
    ("奈飞", ("NFLX",)),  # Netflix, Inc.
    ("网飞", ("NFLX",)),  # Netflix, Inc.: its other common Chinese name
    ("英特尔", ("INTC",)),  # Intel Corporation
    ("高通", ("QCOM",)),  # QUALCOMM Incorporated
    ("博通", ("AVGO",)),  # Broadcom Inc.
    ("甲骨文", ("ORCL",)),  # Oracle Corporation
    ("思科", ("CSCO",)),  # Cisco Systems, Inc.
    ("台积电", ("TSM",)),  # Taiwan Semiconductor Manufacturing Company Limited (ADR)
    ("阿斯麦", ("ASML",)),  # ASML Holding N.V.
    ("美光", ("MU",)),  # Micron Technology, Inc.
    ("德州仪器", ("TXN",)),  # Texas Instruments Incorporated
    ("应用材料", ("AMAT",)),  # Applied Materials, Inc.
    ("戴尔", ("DELL",)),  # Dell Technologies Inc.
    ("索尼", ("SONY",)),  # Sony Group Corporation (ADR)
    # 吃的、喝的和日常买的东西。
    ("可口可乐", ("KO",)),  # The Coca-Cola Company
    ("百事", ("PEP",)),  # PepsiCo, Inc.
    ("麦当劳", ("MCD",)),  # McDonald's Corporation
    ("星巴克", ("SBUX",)),  # Starbucks Corporation
    ("耐克", ("NKE",)),  # NIKE, Inc.
    ("迪士尼", ("DIS",)),  # The Walt Disney Company
    ("沃尔玛", ("WMT",)),  # Walmart Inc.
    ("开市客", ("COST",)),  # Costco Wholesale Corporation
    ("好市多", ("COST",)),  # Costco Wholesale Corporation: its other common Chinese name
    ("家得宝", ("HD",)),  # The Home Depot, Inc.
    ("宝洁", ("PG",)),  # The Procter & Gamble Company
    ("高露洁", ("CL",)),  # Colgate-Palmolive Company
    ("雅诗兰黛", ("EL",)),  # The Estée Lauder Companies Inc.
    # 医药健康。
    ("强生", ("JNJ",)),  # Johnson & Johnson
    ("辉瑞", ("PFE",)),  # Pfizer Inc.
    ("默沙东", ("MRK",)),  # Merck & Co., Inc.
    ("礼来", ("LLY",)),  # Eli Lilly and Company
    ("艾伯维", ("ABBV",)),  # AbbVie Inc.
    ("安进", ("AMGN",)),  # Amgen Inc.
    ("吉利德", ("GILD",)),  # Gilead Sciences, Inc.
    ("莫德纳", ("MRNA",)),  # Moderna, Inc.
    ("联合健康", ("UNH",)),  # UnitedHealth Group Incorporated
    # 银行和支付。
    ("摩根大通", ("JPM",)),  # JPMorgan Chase & Co.
    ("高盛", ("GS",)),  # The Goldman Sachs Group, Inc.
    ("摩根士丹利", ("MS",)),  # Morgan Stanley
    ("美国银行", ("BAC",)),  # Bank of America Corporation
    ("花旗", ("C",)),  # Citigroup Inc.
    ("富国银行", ("WFC",)),  # Wells Fargo & Company
    ("贝莱德", ("BLK",)),  # BlackRock, Inc.
    ("黑石", ("BX",)),  # Blackstone Inc.
    ("万事达", ("MA",)),  # Mastercard Incorporated
    ("美国运通", ("AXP",)),  # American Express Company
    ("贝宝", ("PYPL",)),  # PayPal Holdings, Inc.
    # 工业、能源和汽车。
    ("波音", ("BA",)),  # The Boeing Company
    ("卡特彼勒", ("CAT",)),  # Caterpillar Inc.
    ("埃克森美孚", ("XOM",)),  # Exxon Mobil Corporation
    ("雪佛龙", ("CVX",)),  # Chevron Corporation
    ("福特", ("F",)),  # Ford Motor Company
    ("通用汽车", ("GM",)),  # General Motors Company
    ("优步", ("UBER",)),  # Uber Technologies, Inc.
    ("爱彼迎", ("ABNB",)),  # Airbnb, Inc.
    # 在美国上市的中国公司。
    ("阿里巴巴", ("BABA",)),  # Alibaba Group Holding Limited
    ("京东", ("JD",)),  # JD.com, Inc.
    ("拼多多", ("PDD",)),  # PDD Holdings Inc.
    ("百度", ("BIDU",)),  # Baidu, Inc.
    ("网易", ("NTES",)),  # NetEase, Inc.
    ("蔚来", ("NIO",)),  # NIO Inc.
    ("小鹏", ("XPEV",)),  # XPeng Inc.
    ("理想汽车", ("LI",)),  # Li Auto Inc.
    ("哔哩哔哩", ("BILI",)),  # Bilibili Inc.
    ("腾讯音乐", ("TME",)),  # Tencent Music Entertainment Group
    ("携程", ("TCOM",)),  # Trip.com Group Limited
    ("唯品会", ("VIPS",)),  # Vipshop Holdings Limited
    ("富途", ("FUTU",)),  # Futu Holdings Limited
    ("微博", ("WB",)),  # Weibo Corporation
    ("爱奇艺", ("IQ",)),  # iQIYI, Inc.
    ("好未来", ("TAL",)),  # TAL Education Group
    ("新东方", ("EDU",)),  # New Oriental Education & Technology Group Inc.
    ("百胜中国", ("YUMC",)),  # Yum China Holdings, Inc.
)

# 查名字之前，从名字末尾去掉的词，最长的排前面。
# 这样 "微软的股票" 和 "苹果公司" 查的是 "微软" 和 "苹果"。
# 每个词的意思仍是这家公司的股票，或者这家公司。词只增不减。
# 单独的 "股" 和 "的" 不去：2 股微软 里的 "股" 要留在数字旁边。
# "微软的" 后面什么也没有的说法没听过，去掉 "的" 只会放过更长的名字。
TAIL_WORDS: tuple[str, ...] = (
    # "微软的股票"、"苹果股票"：这家公司的股票。
    "的股票",
    "股票",
    # "英特尔股份"：这家公司的股份。
    "的股份",
    "股份",
    # "苹果公司"、"百事公司"：这家公司本身。
    "的公司",
    "公司",
    # "阿里巴巴集团"：这家公司本身。
    "集团",
)

# 最多去掉两个词（"微软公司的股票" → "微软公司" → "微软"），
# 没有常见说法会叠三个。没量过。
_MOST_CUTS = 2

# 名字至少 2 个字：一个字的名字（"苹"、"微"）会误对上太多别的东西。
# 2026-11-27 定，没量过。
LEAST_NAME_LENGTH = 2

# 指一类资产、一个市场或一种产品的词，从不指某一家公司。
# 即使用户在这样的词后面回答了代码，也永远不当成名字记下来。词只增不减。
GENERAL_WORDS: tuple[str, ...] = (
    # 泛指资产或股票的词。
    "股票",
    "股",
    "股份",
    "公司",
    "资产",
    "币",
    "代币",
    "币种",
    "这个",
    "那个",
    "这只",
    "那只",
    "这笔",
    "那笔",
    "stock",
    "stocks",
    "share",
    "shares",
    "coin",
    "coins",
    "token",
    "tokens",
    "asset",
    "assets",
    "crypto",
    # 指一个市场、一类资产或一种产品的词。
    "美股",
    "港股",
    "A股",
    "个股",
    "科技股",
    "蓝筹股",
    "中概股",
    "概念股",
    "龙头股",
    "基金",
    "指数",
    "ETF",
    "期权",
    "期货",
    "债券",
    "理财",
    "现货",
    "合约",
    "加密货币",
    "数字货币",
    "虚拟货币",
    "虚拟币",
    "fund",
    "funds",
    "option",
    "options",
    "future",
    "futures",
    "bond",
    "bonds",
)

_TABLE: dict[str, tuple[str, ...]] = {spoken_key(name): codes for name, codes in COMPANY_NAMES}
_TAILS = tuple(sorted((spoken_key(word) for word in TAIL_WORDS), key=len, reverse=True))
_GENERAL = frozenset(spoken_key(word) for word in GENERAL_WORDS)
_MONEY = frozenset(
    {spoken_key(word) for word, _ in MONEY_WORDS}
    | {spoken_key(word) for word in VAGUE_MONEY_WORDS}
    | set(USDT_WORDS)
)
_COIN_NAMES = frozenset(
    spoken_key(form) for coin in BUILT_IN_COINS for form in (coin.symbol, coin.name, *coin.aliases)
)


def bare_name(word: str) -> str | None:
    """这个函数给出 ``word`` 拿去查的名字：先转成查表的形式，再去掉末尾的词。

    从末尾去掉 ``TAIL_WORDS`` 里最长的那个，最多去两次。
    剩下的比 ``LEAST_NAME_LENGTH`` 短就返回 ``None``。
    举例："微软公司的股票" → 答 "微软"。"公司" → 答 None。
    """
    name = spoken_key(word)
    for _ in range(_MOST_CUTS):
        tail = next((tail for tail in _TAILS if name.endswith(tail)), None)
        if tail is None:
            break
        name = name[: -len(tail)].strip()
    return name if len(name) >= LEAST_NAME_LENGTH else None


def codes_named(name: str) -> tuple[str, ...]:
    """这个函数给出表里这个去掉尾词的 ``name`` 对应的代码；表里没有这个名字就是空。"""
    return _TABLE.get(spoken_key(name), ())


def can_remember(name: str) -> bool:
    """这个函数回答：这个去掉尾词的 ``name`` 能不能当用户回答里指一个资产的名字记下来。

    这几种不能记：短于 ``LEAST_NAME_LENGTH``，或者指一类资产（``GENERAL_WORDS``）。
    钱的词、内置币的名字也不能记。本身就能写成代码的也不能记，那样按代码去对。
    举例："小可" 能记。"美股" 和 "MSFT" 不能记。
    """
    key = spoken_key(name)
    return (
        len(key) >= LEAST_NAME_LENGTH
        and key not in _GENERAL
        and key not in _MONEY
        and key not in _COIN_NAMES
        and not is_symbol(key)
    )


@dataclass(frozen=True)
class RememberedName:
    """用户以前用一个代码回答过的名字：去掉尾词的名字、代码，和回答的日期。"""

    name: str
    code: str
    day: date


@dataclass(frozen=True)
class NameMatched:
    """这个名字指 ``code``，是账本里的资产；``source`` 说它是怎么找到的。"""

    code: str
    source: PickedFrom


@dataclass(frozen=True)
class NameAbsent:
    """表给了这个名字的代码，但账本一个也没有。"""

    codes: tuple[str, ...]


@dataclass(frozen=True)
class NameSeveral:
    """表给了这个名字不止一个代码，而且账本里这些代码有不止一个。"""

    codes: tuple[str, ...]


type NameFound = NameMatched | NameAbsent | NameSeveral


@dataclass(frozen=True)
class NameOutcome:
    """一个名字查完的结果：格子里原来的话、去掉尾词的名字，和查到了什么。"""

    word: str
    name: str
    found: NameFound


def find_name(
    word: str,
    assets: AssetTable,
    remembered: Sequence[RememberedName] = (),
    *,
    table: bool,
) -> NameOutcome | None:
    """这个函数查名字 ``word`` 指什么：先看用户的回答，再看表；都没有就返回 ``None``。

    先去掉末尾表示「股票」或「公司」的词（``TAIL_WORDS``），最多去两次。
    剩下的要和回答里或表里的一个名字完全相同。
    只有 ``assets`` 是账本做的表，并且 ``word`` 不是资产、不读成钱、
    也不是账本没有的内置币名时，才去查。
    ``remembered`` 是用户在这种账本上的回答，``table`` 说用不用表。
    回答只在它的代码还在账本表里时才算数，同一个名字取最新的回答。
    对上后，表里的代码账本都没有，就给 ``NameAbsent``（买卖不发出去，告诉用户先去账本添加）。
    账本有不止一个，就给 ``NameSeveral``（照旧问是哪个资产）。
    举例：账本里有 MSFT，"微软的股票" → 从表里得到 MSFT。
    """
    said = word.strip()
    if not assets.from_ledger or not said or assets.find(said) is not None:
        return None
    if assets.money(said).reading is not MoneyReading.NOT_MONEY or assets.is_shielded(said):
        return None
    name = bare_name(said)
    if name is None:
        return None
    for entry in reversed(remembered):
        coin = assets.find(entry.code)
        if spoken_key(entry.name) == name and coin is not None and coin.symbol == entry.code:
            source = PickedFrom(by=PickedBy.ANSWER, day=entry.day)
            return NameOutcome(said, name, NameMatched(entry.code, source))
    codes = codes_named(name) if table else ()
    if not codes:
        return None
    held = tuple(code for code in codes if _has(assets, code))
    if len(held) == 1:
        return NameOutcome(said, name, NameMatched(held[0], PickedFrom(by=PickedBy.TABLE)))
    if held:
        return NameOutcome(said, name, NameSeveral(held))
    return NameOutcome(said, name, NameAbsent(codes))


def _has(assets: AssetTable, code: str) -> bool:
    coin = assets.find(code)
    return coin is not None and coin.symbol == code


def worth_remembering(
    word: str | None, answered: str | None, passage: str, assets: AssetTable
) -> tuple[str, str] | None:
    """这个函数给出该从「是哪个资产」的回答里记下的名字和代码；不该记就返回 ``None``。

    ``word`` 是回答前资产格子里的话，``answered`` 是回答后格子里的话，
    ``passage`` 是用户说的话。要三条都满足才记。
    一是名字去掉尾词后能记（``can_remember``）。二是它是用户说的话的一部分。
    三是回答是账本表里的代码。
    举例：账本里有 KO，用户说了 "小可"，回答 "KO" → 答 ("小可", "KO")。
    """
    if word is None or answered is None or not assets.from_ledger:
        return None
    name = bare_name(word)
    if name is None or not can_remember(name) or name not in spoken_key(passage):
        return None
    code = spoken_key(answered)
    if not _has(assets, code) or assets.money(code).reading is not MoneyReading.NOT_MONEY:
        return None
    return name, code
