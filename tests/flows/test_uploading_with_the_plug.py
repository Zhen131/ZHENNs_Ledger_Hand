"""这个文件测经过真的本地插头读上传的截图，插头后面的服务器是假的。
视觉模型用的是程序为它造的插头（`connect_vision_model`），只有传输那一层是假的。
回答的文字是空白时，旁边有没有模型的思考都一样。
插头都按自己的话回一个格式不对的回复，这里把它判成读出来是空的。
插头的那句话一改，这些测试就会变红。
回答写到最长限度被截断时，判成被截断。回答都是编的。
"""

from __future__ import annotations

from ledger_hand.flows.uploading import (
    UploadNotRead,
    UploadProblem,
    UploadRead,
    VisionModelPresence,
    read_upload,
)
from ledger_hand.llm.connect import connect_vision_model
from tests.llm.fake_server import SETTINGS, FakeServer, chat_reply, json_response

PNG = b"\x89PNG\r\n\x1a\n" + b"invented picture bytes" * 3
THOUGHT = "The picture shows an order: a purchase of bitcoin, so"


def through_the_plug(answer: dict[str, object]) -> tuple[object, FakeServer]:
    """这个函数让假服务器回 `answer`，经过真插头读那张假图，返回读图结果和那个假服务器。"""
    server = FakeServer([json_response(200, answer)])
    model = connect_vision_model(SETTINGS, transport=server.transport, sleep=lambda _: None)
    outcome = read_upload(
        PNG, SETTINGS, vision_model=model, check=lambda: VisionModelPresence.PRESENT
    )
    return outcome, server


def test_an_answer_with_blank_text_is_an_empty_reading() -> None:
    """回答的文字是空的、只有空格、或只有换行、制表符和空格时，都算读出来是空的。
    服务器只被问了 1 次。
    """
    for content in ("", "   ", "\n\t "):
        outcome, server = through_the_plug(chat_reply(content))

        assert isinstance(outcome, UploadNotRead), content
        assert outcome.problem is UploadProblem.EMPTY
        assert len(server.requests) == 1


def test_an_answer_of_only_thinking_is_an_empty_reading() -> None:
    """回答只有模型的思考、正文是空的时，都算读出来是空的。
    结束原因是正常停止，或到了长度限制，两种都试。
    """
    for done_reason in ("stop", "length"):
        answer = chat_reply(
            message={"role": "assistant", "content": "", "thinking": THOUGHT},
            done_reason=done_reason,
        )

        outcome, _ = through_the_plug(answer)

        assert isinstance(outcome, UploadNotRead), done_reason
        assert outcome.problem is UploadProblem.EMPTY


def test_an_answer_cut_off_at_the_longest_reply_is_cut_off() -> None:
    """回答有半截文字、结束原因是到了长度限制时，判成被截断。"""
    outcome, _ = through_the_plug(chat_reply("Side: buy\nPair: BT", done_reason="length"))

    assert isinstance(outcome, UploadNotRead)
    assert outcome.problem is UploadProblem.CUT_OFF


def test_an_answer_with_text_is_read_and_the_picture_was_sent_once() -> None:
    """回答有文字时读成了，文字原样交回；图只送了 1 次，送到聊天接口，用的是设置里的视觉模型。"""
    outcome, server = through_the_plug(chat_reply("Side: buy\nPair: BTC/USDT\n"))

    assert isinstance(outcome, UploadRead)
    assert outcome.reading.text == "Side: buy\nPair: BTC/USDT\n"
    (request,) = server.requests
    assert request.url.path == "/api/chat"
    assert server.sent_json()["model"] == SETTINGS.vision_model  # type: ignore[index]
