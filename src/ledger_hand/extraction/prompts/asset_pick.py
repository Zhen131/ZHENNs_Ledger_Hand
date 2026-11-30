"""这个文件是「从账本清单里挑资产」的第一版提示词。
用的技巧是 few-shot：给指令，再带几个例子，让模型从清单里选一个。
用户说的资产名字程序认不出时，就用它从账本的清单里挑出说的是哪一个。
这是一道只能从清单里选的选择题。
模型只拿到用户说这个资产时用的原话，也就是抽取时抄下的那几个字。
那段话的其余部分不给。
它还拿到账本里能交易的资产清单，一行一个：代码、名字、种类。
模型抄出原话里说资产名字的那部分，再给出清单里的一个代码。
清单里没有用户说的那个，就给空代码。
例子摆成对话里前几轮的问答：用户说原话和清单，模型写回答。
例子里的公司和币，程序的任何一次测量都没用过；其中一个例子答的是空代码。
程序会查每个回答（``extraction.asset_picking``）。
清单里没有的代码、用户没说过的原话，一律不收。
用户原话里拿掉模型抄出的那截，剩下的除了陪衬词还有别的字，也不收。
一个版本只要测过一次，就不再改；措辞或例子要变，就在新文件里写新版本。
这个版本叫 ``asset-pick-1``。
这里定义的名字：``AssetPickPrompt``、``PickExample``、``ListedAsset``、
``listing_text`` 和 ``ASSET_PICK_PROMPT``。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ListedAsset:
    """模型挑选的清单里的一项资产：它的代码、名字和种类。"""

    code: str
    name: str
    kind: str


@dataclass(frozen=True)
class PickExample:
    """一道编出来的选择题：原话、清单，和模型应该写的回答。"""

    words: str
    listing: tuple[ListedAsset, ...]
    said: str
    code: str


@dataclass(frozen=True)
class AssetPickPrompt:
    """提示词的一个版本：它的名字、指令和例子。"""

    name: str
    instructions: str
    examples: tuple[PickExample, ...]


def listing_text(words: str, listing: tuple[ListedAsset, ...]) -> str:
    """这个函数拼出交给模型的文字：先是原话，再是清单，一行一个资产。"""
    lines = [f"Words: {words}", "List:"]
    lines.extend(f"{asset.code} | {asset.name} | {asset.kind}" for asset in listing)
    return "\n".join(lines)


_INSTRUCTIONS = """\
You match the words one person used for an asset they bought or sold to one \
asset of their own ledger. You are given the words, and the list of the \
assets in the ledger: one a line, its code, its name in the ledger and its \
kind (stock, crypto or other). People often say a company or a coin by its \
Chinese name, by its English name, or by a common short name.

Reply with one JSON object: {"said": "...", "code": "..."}.

- "said": the part of the words that names the asset, copied character for \
character.
- "code": the code of the one asset of the list those words name. Write "" \
when the list does not hold it, when the words name more than one asset, or \
when they name something other than the asset itself, such as an option, a \
future, a fund or another company.

Never pick an asset only because its name looks or sounds like the words. \
When you are not sure, write "" for the code.
"""

_LIST = (
    ListedAsset("PG", "Procter & Gamble", "stock"),
    ListedAsset("SBUX", "Starbucks", "stock"),
    ListedAsset("BA", "Boeing", "stock"),
    ListedAsset("LINK", "Chainlink", "crypto"),
)

_EXAMPLES = (
    PickExample(words="宝洁", listing=_LIST, said="宝洁", code="PG"),
    PickExample(words="星巴克公司", listing=_LIST, said="星巴克", code="SBUX"),
    PickExample(words="BOEING SHARES", listing=_LIST, said="BOEING", code="BA"),
    PickExample(words="麦当劳", listing=_LIST, said="麦当劳", code=""),
    PickExample(words="波音的期权", listing=_LIST, said="波音的期权", code=""),
)

ASSET_PICK_PROMPT = AssetPickPrompt(
    name="asset-pick-1", instructions=_INSTRUCTIONS, examples=_EXAMPLES
)
