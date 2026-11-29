"""这个文件管一件事：用账本自己的资产清单做资产表，并列出每个资产的各种叫法。

助手往账本里记。所以什么能买卖、买卖用哪种钱定价，都取自账本的清单（``list_assets``），
不取内置的币表。``table_of`` 用清单做出 ``AssetTable``。
``names_of`` 给出清单里每个资产的所有叫法，用来找一句话里说到的资产。
这两样只在这里算一次，记录、追问、修改买卖才会用同一种办法认资产。

钱的说法（``SPOKEN_MONEYS``）只在这里写一遍，别处都从这里取。
记录和修改买卖，通过 ``table_of`` 做的表读它。
问现金的追问，通过 money_asks.py 和 cash_words.py 读它。
stock_names.py 读 ``MONEY_WORDS`` 和 ``VAGUE_MONEY_WORDS``，把名字像钱的资产挡在外面。
有两份清单不在这里：``coins.USDT_WORDS``，和 spoken_text.py 里整理口语认识的单位。

这个文件不读时钟，也不问账本，清单是传进来的。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ledger_hand.core.assets import AssetTable, Money, MoneyUse, UnknownAssets
from ledger_hand.core.coins import BUILT_IN_COINS, USDT_WORDS, Coin, CoinTable, spoken_key
from ledger_hand.core.ledger_limits import is_symbol
from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing

_USDT = "USDT"
_USD = "USD"

# 只指一种钱的词，每个词配上那种钱的代码。
# 账本清单里有这种钱，词才指它。没有的话，它就是账本里还没有的钱的词。
# 用这种钱定价的买卖不发出去。想多认一个词，加一行就行。（2026-11-25 定。）
MONEY_WORDS: tuple[tuple[str, str], ...] = (
    # 交易的人写 "U" 指 USDT（"100U"）。
    ("U", _USDT),
    ("USDT", _USDT),
    # USDT 背后那家公司的名字，英文和中文。
    ("Tether", _USDT),
    ("泰达币", _USDT),
    # "dollar(s)" 和 "美元" 指美元本身，从不指 USDT。
    ("USD", _USD),
    ("dollar", _USD),
    ("dollars", _USD),
    ("美元", _USD),
    # 欧元。"欧" 是产品负责人的说法（"0.46 欧"）。它自己是一个词，
    # 所以 "欧易" 这样的平台名不会被读成欧元。
    ("EUR", "EUR"),
    ("euro", "EUR"),
    ("euros", "EUR"),
    ("€", "EUR"),
    ("欧元", "EUR"),
    ("欧", "EUR"),
    # 人民币。"块"、"元"、"¥" 不收：它们也用来说别的钱（美元、港元、日元）。
    ("CNY", "CNY"),
    ("RMB", "CNY"),
    ("人民币", "CNY"),
    # 匈牙利福林，因为产品负责人住在匈牙利。
    ("HUF", "HUF"),
    ("forint", "HUF"),
    ("forints", "HUF"),
    ("福林", "HUF"),
)

# 含糊的钱的词：每个都可能指 USDT 或美元，自己从不被读成其中一个。
# 指哪个，先看同一笔买卖里明说的钱。
# 再看这个资产在账本里最近一笔用的钱（标成猜的）。都没有就问用户。
# （2026-11-25 产品负责人定。）
VAGUE_MONEY_WORDS: tuple[str, ...] = (
    # 产品负责人的规矩里点名的含糊词。
    "美金",
    # 说中文时，"刀" 和 "美刀" 指美元，也指 USDT。
    "刀",
    "美刀",
    # 交易的人写 "$"，指 USDT 和指美元一样常见。
    "$",
    # 说英文，和 "刀" 一样含糊。
    "buck",
    "bucks",
)

# 含糊的词可能指的两种钱。
VAGUE_MONEY_CODES = frozenset({_USDT, _USD})

# 所有钱的说法，配上它们可能指的代码，顺序同上面两份清单。
# ``MONEY_WORDS`` 里的词配它的一个代码，含糊的词配 USDT 和美元两个。
# 记录、问现金的追问（``cash_words``）、问到某种钱（``money_asks``）都从这里取词。
# 这样谁也不会认识别人不认识的词。（2026-11-28 定。）
SPOKEN_MONEYS: tuple[tuple[str, frozenset[str]], ...] = (
    *((word, frozenset({code})) for word, code in MONEY_WORDS),
    *((word, VAGUE_MONEY_CODES) for word in VAGUE_MONEY_WORDS),
)


def words_naming(codes: frozenset[str]) -> tuple[str, ...]:
    """这个函数给出只指 ``codes`` 里的钱的所有说法，顺序同 ``SPOKEN_MONEYS``。

    举例：codes 是 USDT 和 USD，答 "U"、"USDT"、"美元" 和含糊的词（"美金"、"刀"），
    不含 "欧元"。
    举例：codes 只有 USD，答 "USD"、"dollar"、"dollars"、"美元"，
    不含 "美金"，因为它可能指 USDT。
    """
    return tuple(word for word, named in SPOKEN_MONEYS if named <= codes)


# 读到账本里有股票时，数字后面可以跟的、表示股数的词。
SHARE_UNITS = ("股", "share", "shares")


@dataclass(frozen=True)
class AssetNames:
    """内置币和账本资产的所有叫法，每个叫法配上它的代码。

    ``built_in`` 是每个内置币的符号、全名和别名，顺序同币表。
    ``ledger`` 是每个资产的代码和名字，顺序同账本。``codes`` 是账本的所有代码。

    规矩：资产用代码和名字叫，不分大小写。
    内置币的别名（"比特币"、"大饼"）只借给账本里代码相同的资产。
    账本里没有 BTC，"比特币" 就什么也不指。
    账本没有的内置币，名字单独收着，只用来遮盖（``shields``）。
    "比特币现金" 这样更长的名字，仍会遮住里面更短的 "比特币"。
    这样记录时会说这个币不在账本里，而不是问用户指的是哪个币。
    """

    built_in: tuple[tuple[str, str], ...]
    ledger: tuple[tuple[str, str], ...]
    codes: frozenset[str]

    def sayings(self) -> tuple[tuple[str, str], ...]:
        """这个方法给出账本资产的叫法：账本有的代码借来内置的叫法，再加账本自己的。"""
        lent = tuple(pair for pair in self.built_in if pair[1] in self.codes)
        return (*lent, *self.ledger)

    def shields(self) -> tuple[tuple[str, str], ...]:
        """这个方法给出账本没有的内置币的名字：只用来遮盖，从不当资产。"""
        return tuple(pair for pair in self.built_in if pair[1] not in self.codes)

    def in_lookup_order(self) -> tuple[tuple[str, str], ...]:
        """这个方法给出所有叫法：先内置币的，按币表的顺序，再账本自己的。

        两个叫法抢同一个名字时，后面的赢，所以账本自己的叫法压过币表的。
        """
        return (*self.built_in, *self.ledger)


def names_of(assets: Sequence[Asset]) -> AssetNames:
    """这个函数给出内置币和账本列出的 ``assets`` 的所有叫法。"""
    built_in = tuple(
        (form, coin.symbol)
        for coin in BUILT_IN_COINS
        for form in (coin.symbol, coin.name, *coin.aliases)
    )
    ledger = tuple(
        pair for asset in assets for pair in ((asset.code, asset.code), (asset.name, asset.code))
    )
    return AssetNames(built_in, ledger, frozenset(asset.code for asset in assets))


@dataclass(frozen=True)
class SameCode:
    """账本里共用一个代码的两个或更多资产，顺序同账本。"""

    code: str
    assets: tuple[Asset, ...]


def same_codes(assets: Sequence[Asset]) -> tuple[SameCode, ...]:
    """这个函数给出不止一个资产共用的每个代码，连同这些资产，按代码排序。"""
    by_code: dict[str, list[Asset]] = {}
    for asset in assets:
        by_code.setdefault(asset.code, []).append(asset)
    return tuple(
        SameCode(code=code, assets=tuple(found))
        for code, found in sorted(by_code.items())
        if len(found) > 1
    )


def same_code_words(same: SameCode) -> str:
    """这个函数给出两个资产共用一个代码时程序说的话：两个都点名，不替用户选。"""
    named = " and ".join(f"{asset.name} ({asset.kind.value})" for asset in same.assets)
    return (
        f"The ledger has more than one asset with the code {same.code}: {named}. "
        "I cannot tell which one you mean, so I did nothing with it. Please tell them "
        "apart in the ledger itself."
    )


def table_of(assets: Sequence[Asset]) -> AssetTable | None:
    """这个函数用账本的 ``assets`` 做资产表；清单里没有一个能定价的钱，就返回 ``None``。

    表是这样做的：
    - 钱：种类为 "cash" 的资产，加上账本能用来给买卖定价的资产。
      各用代码、名字和 ``MONEY_WORDS`` 里指它代码的词来叫。
    - 含糊的词（``VAGUE_MONEY_WORDS``）不指任何一种钱，不管账本有什么钱都读成含糊。
    - ``MONEY_WORDS`` 里账本没有那种钱的词，连同代码单收着。
      这笔买卖就说成用账本里还没有的钱。
    - 买卖的资产：其余所有资产。账本没有的资产记不了，用户要先去那里加。
    - 账本有股票时，"股"、"share"、"shares" 可以跟在数字后面当单位。
    - 每个资产带种类（"stock"、"crypto"），和账本说的它自己用哪种钱定价。
      比如 KO 用 USD（2026-11-26）。这样才认得出用别种钱付的买卖。
    """
    names = names_of(assets)
    moneys = _moneys(assets)
    if not any(money.use is MoneyUse.CAN_PRICE for money in moneys):
        return None
    vague = frozenset(spoken_key(word) for word in VAGUE_MONEY_WORDS)
    absent = _absent(moneys)
    taken = {key for money in moneys for key in money.spoken_keys()} | set(USDT_WORDS)
    taken |= vague | {key for key, _ in absent}
    # 币和股票共用一个代码时，两个都不进表，免得替用户选一个。哪两个另外记在 same_codes。
    # 一句话里说到这个代码，既不记也不查：程序把两个都点名，不问账本。（2026-11-25 定。）
    shared = {same.code for same in same_codes(assets)}
    coins: list[Coin] = []
    # 放不进表的资产被剔掉，其余照留。放不进的有两种：
    # 代码写不成账本符号（如 "BRK.B"），或者名字同时是钱的词（代码是 "U" 的股票）。
    # 这样的资产助手记不了。
    for asset in assets:
        if _is_money(asset) or asset.code in shared:
            continue
        coin = _coin(asset, names)
        if coin is None or coin.spoken_keys() & taken:
            continue
        coins.append(coin)
        taken |= coin.spoken_keys()
    shields = frozenset(spoken_key(form) for form, _ in names.shields()) - taken
    stocks = any(asset.kind is AssetKind.STOCK and asset.code in _codes(coins) for asset in assets)
    return AssetTable(
        coins=CoinTable(tuple(coins)),
        moneys=moneys,
        unknown=UnknownAssets.REFUSE,
        extra_units=SHARE_UNITS if stocks else (),
        from_ledger=True,
        shields=shields,
        kinds=tuple((coin.symbol, _kind(coin.symbol, assets)) for coin in coins),
        vague_words=vague,
        absent_moneys=absent,
        money_units=tuple(word for word, _ in SPOKEN_MONEYS),
        priced_in=_priced_in(coins, assets),
    )


def _is_money(asset: Asset) -> bool:
    return asset.kind is AssetKind.CASH or asset.pricing is Pricing.CAN_PRICE


def _moneys(assets: Sequence[Asset]) -> tuple[Money, ...]:
    moneys: list[Money] = []
    for asset in assets:
        code = asset.code
        if not _is_money(asset) or not code or spoken_key(code) != code:
            continue
        if any(money.code == code for money in moneys):
            continue
        nicknames = tuple(word for word, named in MONEY_WORDS if named == code)
        use = MoneyUse.CAN_PRICE if asset.pricing is Pricing.CAN_PRICE else MoneyUse.CANNOT_PRICE
        moneys.append(Money(code, (asset.name, *nicknames), use))
    return tuple(moneys)


def _absent(moneys: Sequence[Money]) -> tuple[tuple[str, str], ...]:
    """这个函数给出 ``MONEY_WORDS`` 里账本没有那种钱的词，用查表的形式。"""
    had = {money.code for money in moneys}
    return tuple((spoken_key(word), code) for word, code in MONEY_WORDS if code not in had)


def _coin(asset: Asset, names: AssetNames) -> Coin | None:
    """这个函数把资产做成表里的币；代码或名字做不成币就返回 ``None``。"""
    lent = tuple(form for form, code in names.built_in if code == asset.code)
    aliases = tuple(dict.fromkeys(form for form in lent if form not in (asset.code, asset.name)))
    if not is_symbol(asset.code):
        return None
    try:
        return Coin(symbol=asset.code, name=asset.name, aliases=aliases)
    except ValueError:
        return None


def _kind(code: str, assets: Sequence[Asset]) -> str:
    """这个函数给出代码 ``code`` 指的资产的种类。这里一个代码只指一个资产。"""
    return next(asset.kind.value for asset in assets if asset.code == code)


def _priced_in(coins: Sequence[Coin], assets: Sequence[Asset]) -> tuple[tuple[str, str], ...]:
    """这个函数给出表里每个资产和账本说它用哪种钱定价，账本没说的不给。"""
    kept = _codes(coins)
    return tuple(
        (asset.code, asset.price_currency)
        for asset in assets
        if asset.code in kept and asset.price_currency is not None
    )


def _codes(coins: Sequence[Coin]) -> frozenset[str]:
    return frozenset(coin.symbol for coin in coins)
