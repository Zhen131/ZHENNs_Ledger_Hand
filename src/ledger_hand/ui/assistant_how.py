"""这个文件管助手页上讲「这句话是怎么做出来的」：谁写的回答、送了什么、怎么做的。

这里每一行都是从流程交回来的结果（``conversation.Said``）里直接读的，不重新算。

- ``words_by_line``：说给人听的话是谁写的。追问还说它那一句是谁写的。
- ``sent_line``：这一次有什么到了账本，每条回答下面都说。
  可能是一个记录提议、一个修改、一个删除，或者什么都没有。
- ``how_lines``：点开才看到的那一块，说走的哪条路、模型每一步要了哪个工具和参数。
  还说交回来什么、是不是程序接手、模型用了几步。

这个文件不管这些行怎么摆，那是 ``assistant_view`` 的事。
没有特别的决定。
"""

from __future__ import annotations

import json

from ledger_hand.assistant.outcome import NotRunCall, RefusedCall, Step
from ledger_hand.flows.cash_answers import seen_words
from ledger_hand.flows.conversation import Route, Said, WordsBy
from ledger_hand.ui.assistant_card_words import card_contents, named

# 交回来的东西可能是一整张清单；一行就够看出是什么，上面的表有其余的。
RESULT_SHOWN = 160


def words_by_line(said: Said) -> str:
    """这个函数说回答是谁写的，照结果里记的。"""
    by = said.words_by
    if by is WordsBy.QUESTION and said.recorded is not None:
        question = said.recorded.question
        writer = question.writer.value if question is not None else WordsBy.PROGRAM.value
        return f"Words: {by.value}; its sentence by {writer}"
    return f"Words: {by.value}"


def sent_line(said: Said) -> str:
    """这个函数照程序自己的话，说这一次有什么到了账本，和牌上写的一样。

    举例：有一个提议 → 答 "Sent to the ledger: proposal-1 (1 trade to record), waiting
    for you to confirm"。
    举例：什么都没有 → 答 "Sent to the ledger: nothing"。
    """
    contents = card_contents(said)
    if not contents:
        return "Sent to the ledger: nothing"
    first = contents[0]
    return f"Sent to the ledger: {named(first)} ({first.holds}), waiting for you to confirm"


def _short(text: str) -> str:
    one_line = " ".join(text.split())
    if len(one_line) <= RESULT_SHOWN:
        return one_line
    return f"{one_line[:RESULT_SHOWN]}... ({len(one_line)} characters in all)"


def _step_lines(number: int, step: Step) -> list[str]:
    if not step.calls:
        return [f"Step {number}: the model answered"]
    lines = [f"Step {number}: the model asked for {len(step.calls)} tool(s)"]
    for handled in step.calls:
        arguments = json.dumps(dict(handled.call.arguments), ensure_ascii=False)
        lines.append(f"Tool: {handled.call.name} {arguments}")
        if isinstance(handled, RefusedCall):
            misstep = handled.misstep
            lines.append(f"Wrong step ({misstep.kind.value}): {misstep.detail}")
        elif isinstance(handled, NotRunCall):
            lines.append(f"Not run: {_short(handled.result)}")
        else:
            if handled.dropped:
                lines.append(f"Dropped, unread: {', '.join(handled.dropped)}")
            lines.append(f"Handed back: {_short(handled.result)}")
    return lines


def how_lines(said: Said, steps: int) -> tuple[str, ...]:
    """这个函数把 ``said`` 是怎么做出来的，一行一行列出来；``steps`` 是一轮最多几步。"""
    lines = [f"Way: {said.route.value}"]
    if said.cash is not None:
        lines.append(f"Caught as a question about cash: {said.cash.value}")
    if said.manual is not None:
        kinds = ", ".join(kind.value for kind in said.manual.kinds)
        beside = "; a trade was spoken of beside it" if said.manual.with_trade else ""
        lines.append(f"Money moved that the assistant does not record: {kinds}{beside}")
    if said.cash_seen is not None:
        lines.append(f"Cash balances in the ledger: {seen_words(said.cash_seen, said.cash)}")
    turn = said.turn
    if turn is not None:
        for number, step in enumerate(turn.steps, start=1):
            lines += _step_lines(number, step)
        lines.append(f"Steps of the model: {len(turn.steps)} of at most {steps}")
    else:
        lines.append("Steps of the model: none; the model that chooses tools was not asked")
    took_over = "yes" if said.route is Route.TAKEOVER else "no"
    lines.append(f"Taken over by the program: {took_over}")
    if said.recorded is not None:
        asked = len(said.recorded.progress.calls)
        lines.append(f"Calls to the model by the recording so far: {asked}, apart from the steps")
    return tuple(lines)
