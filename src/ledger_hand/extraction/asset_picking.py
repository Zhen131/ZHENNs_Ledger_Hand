"""这个文件管一件事：资产表认不出一个名字时，让模型从账本的资产清单里挑一个。

资产表只认完整的名字：代码、账本里的名字，或内置币表借给它的名字。
「微软的股票」对 MSFT 来说三样都不是，所以这笔买卖会被追问。
助手用账本自己的资产表记账时，表认不出的名字先连同清单交给模型（pick_asset）。
模型挑的结果由程序再核对。
清单只放能交易的资产的代码、名字和种类，不放钱，也不放原话的其余部分。

这个文件不决定记不记这笔买卖，挑不中就当什么也没问过，买卖照常往下走。
一条决定：用户用中文名叫股票，模型从清单里选，程序核对选择。
2026-11-25 定；核对「剩下的字」那一条当天加上。
"""

from __future__ import annotations

import enum
import json
from dataclasses import dataclass

from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.coins import spoken_key
from ledger_hand.core.ledger_limits import is_symbol
from ledger_hand.extraction.prompts.asset_pick import (
    ASSET_PICK_PROMPT,
    AssetPickPrompt,
    ListedAsset,
    listing_text,
)
from ledger_hand.ports import (
    FinishReason,
    Message,
    ModelError,
    ModelParameters,
    ModelPort,
    ModelReply,
    ReplyRecord,
    Role,
)

# 清单最多 500 行，每行约 12 个 token，共约 6000 个。
# 不到模型默认读入的 16384 个的一半，给提示词和回答留够地方。
# 2026-11-25 定，没有量过。
MOST_LISTED = 500

# 一个回答是一个代码加用户的几个字，约 20 到 40 个 token。
# 定成 100，够放长名字，又能截住写个没完的回答。
PICK_REPLY_TOKENS = 100

# 放在资产名旁边也还是指这个资产的词，写成查表用的样子，每个附上原因。
# 这张表只许往里加，而且要少加。
FILLER_WORDS: tuple[tuple[str, str], ...] = (
    ("的", "the joining word in 微软的股票"),
    ("股票", "微软股票, 苹果的股票: the company's shares"),
    ("股份", "英特尔股份: still the company's shares"),
    ("股", "这只股, 2股微软: the counter copied with the name"),
    ("公司", "苹果公司, 百事公司: the company itself"),
    ("集团", "阿里巴巴集团 and the like: the company itself"),
    ("这只", "这只英伟达: this one"),
    ("那只", "那只英伟达: that one"),
    ("STOCK", "Apple stock, written in capitals for lookup"),
    ("STOCKS", "Apple stocks"),
    ("SHARE", "an NVIDIA share"),
    ("SHARES", "NVIDIA shares"),
)

_SAID = "said"
_CODE = "code"
PICK_TABLE = {
    "type": "object",
    "properties": {_SAID: {"type": "string"}, _CODE: {"type": "string"}},
    "required": [_SAID, _CODE],
    "additionalProperties": False,
}
# 回答比一次选择长得多时，根本不读。
_MAX_REPLY_CHARACTERS = 2000


class PickMiss(enum.Enum):
    """这个类列出清单里什么也没挑中的各种原因。"""

    NONE_ON_LIST = "the model said the list does not hold it"
    CODE_NOT_ON_LIST = "the model gave a code that is not an asset of the list"
    SAID_NOT_IN_WORDS = "the words the model picked out are not in what was said"
    WORDS_LEFT_OVER = "more was said than the asset's name"
    REPLY_UNREADABLE = "the model's reply was not the agreed shape"
    MODEL_FAILED = "the model could not be asked"
    LIST_TOO_LONG = "the ledger lists too many assets to hand the model"


@dataclass(frozen=True)
class AssetPick:
    """这个类是为 word（草稿里的资产格）挑资产的结果。

    code 是挑中的资产，没挑中就是 None，这时 miss 说明原因。
    said 和 answered 是模型给的，回答读得出才有。
    calls 是调用记录，prompt 是用的提示词版本名。
    """

    word: str
    code: str | None
    miss: PickMiss | None
    prompt: str
    said: str | None = None
    answered: str | None = None
    calls: tuple[ReplyRecord, ...] = ()

    @property
    def picked(self) -> bool:
        """这个属性说清单里的资产有没有被挑中。"""
        return self.code is not None


def picking_list(assets: AssetTable) -> tuple[ListedAsset, ...]:
    """这个函数按表里的顺序，列出能交易的资产：代码、名字、种类（不知道就写 other）。"""
    return tuple(
        ListedAsset(coin.symbol, coin.name, assets.kind_of(coin.symbol) or "other")
        for coin in assets.coins.coins
    )


def should_pick(word: str | None, assets: AssetTable) -> bool:
    """这个函数说资产格 word 要不要交给模型从清单里挑。

    五个条件要同时成立。表是账本自己的表（AssetTable.from_ledger）。
    资产格不空。表认不出它。它不是钱，也不是内置币表认得、账本里却没有的币名。
    它写不成账本的代码（is_symbol）：能写成的（"TSLA"、"GOOGLE"）已经能直接告诉用户账本里没有。
    """
    if not assets.from_ledger or word is None or not spoken_key(word):
        return False
    if assets.find(word) is not None:
        return False
    if assets.money(word).reading is not MoneyReading.NOT_MONEY or assets.is_shielded(word):
        return False
    return not is_symbol(spoken_key(word))


def only_filler(rest: str) -> bool:
    """这个函数查 rest 去掉空格后，是不是只由「陪衬词」组成；什么都没有也算。

    举例：「的股票」「公司」是；「经典」"ETF"「和英特尔」不是。
    """
    text = "".join(spoken_key(rest).split())
    words = sorted({spoken_key(word) for word, _ in FILLER_WORDS}, key=len, reverse=True)
    reachable = [True] + [False] * len(text)
    for end in range(1, len(text) + 1):
        reachable[end] = any(
            end >= len(word) and reachable[end - len(word)] and text[end - len(word) : end] == word
            for word in words
        )
    return reachable[len(text)]


def pick_asset(
    word: str,
    assets: AssetTable,
    model: ModelPort,
    *,
    prompt: AssetPickPrompt = ASSET_PICK_PROMPT,
    parameters: ModelParameters | None = None,
) -> AssetPick:
    """这个函数让模型为 word 从 assets 里挑一个资产，再由程序核对。

    word 是草稿里的资产格。模型只问一次，清单超过 MOST_LISTED 行就不问。
    挑中要四条同时成立：一，代码在清单里。二，模型挑出的那几个字不空，
    而且是资产格里连着的一段。三，资产格里除了这段，剩下的只有陪衬词或什么都没有。
    举例：「以太坊经典」被读成「以太坊」，剩「经典」，不是陪衬词，所以不挑。
    四，回答形状对，没被截断。其余都算没挑中，带原因，不抛错。
    """
    key = spoken_key(word)
    listing = picking_list(assets)
    if len(listing) > MOST_LISTED:
        return AssetPick(word=key, code=None, miss=PickMiss.LIST_TOO_LONG, prompt=prompt.name)
    try:
        reply = model.chat(
            _messages(prompt, key, listing), reply_schema=PICK_TABLE, parameters=parameters
        )
    except ModelError:
        return AssetPick(word=key, code=None, miss=PickMiss.MODEL_FAILED, prompt=prompt.name)
    calls = (reply.record,)
    read = _read(reply)
    if read is None:
        return AssetPick(
            word=key, code=None, miss=PickMiss.REPLY_UNREADABLE, prompt=prompt.name, calls=calls
        )
    said, answered = read
    miss = _miss(key, said, answered, listing)
    code = None if miss is not None else spoken_key(answered)
    return AssetPick(
        word=key,
        code=code,
        miss=miss,
        prompt=prompt.name,
        said=said,
        answered=answered,
        calls=calls,
    )


def _messages(
    prompt: AssetPickPrompt, word: str, listing: tuple[ListedAsset, ...]
) -> tuple[Message, ...]:
    messages = [Message(Role.SYSTEM, prompt.instructions)]
    for example in prompt.examples:
        messages.append(Message(Role.USER, listing_text(example.words, example.listing)))
        reply = json.dumps({_SAID: example.said, _CODE: example.code}, ensure_ascii=False)
        messages.append(Message(Role.ASSISTANT, reply))
    messages.append(Message(Role.USER, listing_text(word, listing)))
    return tuple(messages)


def _read(reply: ModelReply) -> tuple[str, str] | None:
    """这个函数取出回答里的那几个字和代码；形状不对就返回 None。"""
    if reply.record.finish is FinishReason.LENGTH_LIMIT or len(reply.text) > _MAX_REPLY_CHARACTERS:
        return None
    try:
        parsed = json.loads(reply.text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(parsed, dict) or set(parsed) != {_SAID, _CODE}:
        return None
    said, code = parsed[_SAID], parsed[_CODE]
    if not isinstance(said, str) or not isinstance(code, str):
        return None
    return said, code


def _miss(word: str, said: str, answered: str, listing: tuple[ListedAsset, ...]) -> PickMiss | None:
    """这个函数说回答为什么不收；每条核对都过了就返回 None。"""
    code = spoken_key(answered)
    if not code:
        return PickMiss.NONE_ON_LIST
    if code not in {spoken_key(asset.code) for asset in listing}:
        return PickMiss.CODE_NOT_ON_LIST
    picked_out = spoken_key(said)
    if not picked_out or picked_out not in word:
        return PickMiss.SAID_NOT_IN_WORDS
    if not _leaves_only_filler(word, picked_out):
        return PickMiss.WORDS_LEFT_OVER
    return None


def _leaves_only_filler(word: str, picked_out: str) -> bool:
    """这个函数查 picked_out 在 word 里出现的某个位置，两边剩下的是不是都是陪衬词。"""
    start = word.find(picked_out)
    while start != -1:
        if only_filler(word[:start] + word[start + len(picked_out) :]):
            return True
        start = word.find(picked_out, start + 1)
    return False
