"""这个文件管一件事：资产表，也就是什么可以买卖、买卖可以用哪种钱定价。

记一笔买卖时反复要问四件事，每件都问传进来的资产表，不问写死的清单：

- 一个词指哪个资产（"比特币"、"BTC"、"msft"），或者不指任何资产；
- 一个词指哪种钱（"U"、"美元"、"$"、"刀"），分五种答案，见 ``MoneyReading``；
- 表不认识的资产怎么办：用户当场确认，或者记不了（``UnknownAssets``）；
- 数字后面还有哪些词能当单位（"股"、"shares"），这些词不算钱。

``BUILT_IN_ASSETS`` 是现在调用方传进来的表，只用 USDT 定价。
用它时，程序各处的行为和 USDT 写死在各处时一模一样。
这个文件只放数据和查找。一份草稿的资产和钱行不行，由 validation.py 判断。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, replace

from ledger_hand.core.coins import BUILT_IN_TABLE, USDT_WORDS, Coin, CoinTable, spoken_key
from ledger_hand.core.ledger_limits import QUOTE_CURRENCY


class MoneyUse(enum.Enum):
    """一笔买卖能不能用表里的某种钱定价。"""

    CAN_PRICE = "trades may be priced in it"
    CANNOT_PRICE = "it is money, but no trade may be priced in it"


class MoneyReading(enum.Enum):
    """一个词对一张资产表来说，作为钱是什么。"""

    ONE = "exactly one money the table prices trades in"
    SEVERAL = "more than one money the table prices trades in"
    CANNOT_PRICE = "money the table does not price trades in"
    VAGUE = "a vague word that may mean USDT or the US dollar; never read as one by itself"
    NOT_MONEY = "not money"


class UnknownAssets(enum.Enum):
    """表不认识的资产怎么办。"""

    CONFIRM_ON_THE_SPOT = "the user may confirm it as a new asset"
    REFUSE = "the trade cannot be recorded; the asset is added in the ledger first"


@dataclass(frozen=True)
class Money:
    """一种钱：它的代码、人们用来称呼它的词，以及能不能用它给买卖定价。

    代码本身也是这种钱的一个称呼。

    什么时候出错：代码是空的，或者不是首尾无空白的大写，抛 ValueError。
    """

    code: str
    words: tuple[str, ...]
    use: MoneyUse

    def __post_init__(self) -> None:
        if not self.code or spoken_key(self.code) != self.code:
            raise ValueError(f"a money code is written in capitals, trimmed: {self.code!r}")

    def spoken_keys(self) -> frozenset[str]:
        """这个方法给出这种钱所有能拿来查的形式：代码和各个称呼。"""
        return frozenset(spoken_key(word) for word in (self.code, *self.words))


@dataclass(frozen=True)
class MoneyFound:
    """一个词作为钱是什么，以及它只指一种钱时的代码。

    ``reading`` 是 ``ONE`` 时有 ``code``；是 ``CANNOT_PRICE`` 且词正好指一种钱时也有；
    其余情况是 ``None``。
    """

    reading: MoneyReading
    code: str | None = None


@dataclass(frozen=True, kw_only=True)
class AssetTable:
    """可以买卖的资产、能用来定价的钱，以及两条规矩。

    ``coins`` 是资产，``moneys`` 里至少有一种表能定价的钱。
    一个词不能既是资产又是钱，多出的单位词也不能是钱。
    表建好就不变，确认资产得到的是新表。各个字段的意思写在字段上方。

    允许当场确认不认识的资产的表，不能含有买卖不能用它定价的钱。
    因为这种钱被当成资产说出来，永远确认不了。

    什么时候出错：表里没有能定价的钱，或者出了上面那种不合规矩的组合，抛 ValueError。
    代码重复、一个词既是资产又是钱、单位词是钱，也抛 ValueError。
    """

    # 表里的资产。
    coins: CoinTable
    # 表里的钱。
    moneys: tuple[Money, ...]
    # 表不认识的资产怎么办。
    unknown: UnknownAssets
    # 读数字的那段还可以当单位的词。
    extra_units: tuple[str, ...]
    # 表是不是用账本自己的清单做的（``ledger_table``）。是的话不说点名 USDT 的老话。
    from_ledger: bool = False
    # 表里没有、内置币表里有的币名（查表的形式）。
    # 这样的名字永远不是资产，记录时会说账本里没有这个资产。
    shields: frozenset[str] = frozenset()
    # 账本清单做的表里每个资产的种类（"stock"、"crypto"），好让追问把股票叫股票。
    kinds: tuple[tuple[str, str], ...] = ()
    # 下面几项只在用账本清单做的表里才有值。
    # 含糊的钱的词（"美金"、"刀"、"$"，查表的形式）。
    # 它们可能指 USDT 也可能指美元，表不替它选，指哪个要从这笔买卖算，或者追问。
    vague_words: frozenset[str] = frozenset()
    # 账本里没有的钱的说法配上代码（没有欧元时，"欧元"配 EUR）。
    absent_moneys: tuple[tuple[str, str], ...] = ()
    # 给读数字的那段多加的钱的词，这样 "60000欧元"、"30 bucks" 才读得出。
    money_units: tuple[str, ...] = ()
    # 资产的代码配上账本说它自己用哪种钱定价的代码（KO 配 USD）。账本没说的资产不在里面。
    priced_in: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not self.pricing_codes:
            raise ValueError("an asset table prices trades in at least one money")
        if self.unknown is UnknownAssets.CONFIRM_ON_THE_SPOT and any(
            money.use is MoneyUse.CANNOT_PRICE for money in self.moneys
        ):
            raise ValueError(
                "a table whose unknown assets may be confirmed holds no money it cannot price in:"
                " such money, said as the asset traded, could never be confirmed"
            )
        codes = [money.code for money in self.moneys]
        if len(set(codes)) != len(codes):
            raise ValueError(f"a money code is used twice: {codes}")
        money_keys = {key for money in self.moneys for key in money.spoken_keys()}
        money_keys |= self.vague_words | {key for key, _ in self.absent_moneys}
        for key in sorted(money_keys):
            if self.coins.find(key) is not None:
                raise ValueError(f"{key!r} names both an asset and a money")
        for word in self.extra_units:
            if spoken_key(word) in money_keys:
                raise ValueError(f"the unit word {word!r} is a word for money")

    @property
    def pricing_codes(self) -> tuple[str, ...]:
        """这个方法给出买卖能用来定价的钱的代码，按表里的顺序排。"""
        return tuple(money.code for money in self.moneys if money.use is MoneyUse.CAN_PRICE)

    @property
    def sole_pricing_code(self) -> str | None:
        """这个方法给出买卖唯一用来定价的钱；正好一种时才有，不然是 ``None``。"""
        codes = self.pricing_codes
        return codes[0] if len(codes) == 1 else None

    def prices_only_in_usdt(self) -> bool:
        """这个方法回答：USDT 是不是这张表唯一用来定价的钱。

        老的「记不了」原因是用 USDT 的口气说的。
        所以只对这样的表、并且表不是用账本清单做的才说（``speaks_of_usdt_only``）。
        别的表拿到的是不点名任何钱的原因。
        """
        return self.pricing_codes == (QUOTE_CURRENCY,)

    def speaks_of_usdt_only(self) -> bool:
        """这个方法回答：要不要说点名 USDT 的老话，即内置那样只用 USDT 定价的表才说。

        用账本清单做的表说不点名任何钱的话，哪怕它也只用 USDT 定价。
        """
        return self.prices_only_in_usdt() and not self.from_ledger

    def is_shielded(self, spoken: str) -> bool:
        """这个方法回答：``spoken`` 是不是内置币表认识、这张表没有的币。"""
        return spoken_key(spoken) in self.shields

    def kind_of(self, code: str) -> str | None:
        """这个方法给出账本里资产 ``code`` 的种类（"stock"、"crypto"），不知道就是 ``None``。"""
        return next((kind for known, kind in self.kinds if known == code), None)

    def price_money_of(self, code: str) -> str | None:
        """这个方法给出账本说资产 ``code`` 自己用哪种钱定价：KO 答 USD。

        账本没说，或者表不是用账本清单做的，就返回 ``None``。
        """
        return next((money for known, money in self.priced_in if known == code), None)

    def find(self, spoken: str) -> Coin | None:
        """这个方法给出 ``spoken`` 指的资产；表里不认识就返回 ``None``。"""
        return self.coins.find(spoken)

    def money(self, spoken: str) -> MoneyFound:
        """这个方法回答：``spoken`` 对这张表来说作为钱是什么。"""
        key = spoken_key(spoken)
        if not key:
            return MoneyFound(MoneyReading.NOT_MONEY)
        if key in self.vague_words:
            return MoneyFound(MoneyReading.VAGUE)
        named = [money for money in self.moneys if key in money.spoken_keys()]
        pricing = [money.code for money in named if money.use is MoneyUse.CAN_PRICE]
        if len(pricing) == 1:
            return MoneyFound(MoneyReading.ONE, pricing[0])
        if pricing:
            return MoneyFound(MoneyReading.SEVERAL)
        if named:
            code = named[0].code if len(named) == 1 else None
            return MoneyFound(MoneyReading.CANNOT_PRICE, code)
        return MoneyFound(MoneyReading.NOT_MONEY)

    def missing_money(self, spoken: str) -> str | None:
        """这个方法给出 ``spoken`` 指的、账本里没有的那种钱的代码；不是这种就返回 ``None``。

        举例："欧元" 在账本没有欧元时答 EUR；账本有欧元时答 ``None``（那由 ``money`` 去读）。
        """
        if self.money(spoken).reading is not MoneyReading.NOT_MONEY:
            return None
        key = spoken_key(spoken)
        return next((code for word, code in self.absent_moneys if word == key), None)

    def with_confirmed(self, spoken: str) -> AssetTable:
        """这个方法给出一张也认识用户确认的这个资产的新表。

        只有允许当场确认的表才收。问别的表，或者确认的是一个钱的词，
        都是调用方用错了。

        什么时候出错：表不收当场确认的资产，或者 ``spoken`` 是钱的词，抛 ValueError。
        """
        if self.unknown is not UnknownAssets.CONFIRM_ON_THE_SPOT:
            raise ValueError("this table does not take assets confirmed on the spot")
        if self.money(spoken).reading is not MoneyReading.NOT_MONEY:
            raise ValueError(f"{spoken!r} is a word for money, never an asset")
        coins = self.coins.with_confirmed(spoken)
        return self if coins is self.coins else replace(self, coins=coins)


BUILT_IN_ASSETS = AssetTable(
    coins=BUILT_IN_TABLE,
    moneys=(Money(QUOTE_CURRENCY, tuple(sorted(USDT_WORDS)), MoneyUse.CAN_PRICE),),
    unknown=UnknownAssets.CONFIRM_ON_THE_SPOT,
    extra_units=(),
)
