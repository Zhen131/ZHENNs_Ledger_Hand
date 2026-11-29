"""这个文件管一件事：念截图用的提示词，一个版本长什么样。

一个版本有名字、发给模型的系统消息，和附上图的那条用户消息的话。
它不要表，只要屏幕上订单的文字，模型写成普通文字。
各个版本放在 prompts 文件夹里，这个文件只定形状。
这样版本和念图的那一步都能引用它，不用互相引用。
没有特别的决定。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PicturePromptVersion:
    """这个类是念截图的一版提示词。

    instructions 是系统消息，ask 是附上图的那条用户消息。
    name、instructions、ask 都不能是空白。
    """

    name: str
    instructions: str
    ask: str

    def __post_init__(self) -> None:
        for field in ("name", "instructions", "ask"):
            text = getattr(self, field)
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"a reading prompt's {field} must be text that is not blank")
