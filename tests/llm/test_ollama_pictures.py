"""这个文件测本机插头带图片的调用，对着假的 Ollama 服务器。
图片只放在最后一条用户消息上，是图片字节的标准 base64，不带前缀。
不带回答格式，选项和不带图片的调用一样，回答也照常读。
形状不对的调用，在发请求前就被拒绝。图片字节只是 PNG、JPEG 文件开头的几个字节，是编的。
它存在是为了防图片放错位置、编错码，或不该发的东西发了出去。
"""

from __future__ import annotations

import base64

import pytest

from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.llm.ollama_request import chat_body, picture_body
from ledger_hand.ports import (
    FinishReason,
    Message,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    ModelPort,
    Picture,
    PictureKind,
    Role,
)
from ledger_hand.settings import DEFAULT_MODEL
from tests.llm.fake_server import SETTINGS, FakeClock, FakeServer, chat_reply, json_response

# 这段假图片字节编成标准 base64 后含「/」，网址安全的写法会把它写成「_」。
PNG = Picture(b"\x89PNG\r\n\x1a\n invented\xfb\xff", PictureKind.PNG)
JPEG = Picture(b"\xff\xd8\xff\xe0 invented", PictureKind.JPEG)
ASKED = [
    Message(Role.SYSTEM, "You read the text on an invented card, as it stands."),
    Message(Role.USER, "Read the card."),
]
UNUSUAL = ModelParameters(
    temperature=0.7, top_p=0.8, max_reply_tokens=77, context_tokens=3333, timeout_seconds=9.5
)


def plug(server: FakeServer, clock: FakeClock | None = None) -> OllamaModel:
    """造出对着假服务器的本机插头；传了假时钟就用它来量耗时。"""
    if clock is None:
        return OllamaModel(SETTINGS, transport=server.transport)
    return OllamaModel(SETTINGS, transport=server.transport, clock=clock)


def answered(content: str = "Card: invented", **fields: object) -> FakeServer:
    """造出只回一份正常回答的假服务器，回答文字默认是「Card: invented」。"""
    return FakeServer([json_response(200, chat_reply(content, **fields))])


def sent_body(server: FakeServer) -> dict[str, object]:
    """把假服务器收到的第一个请求的内容读成字典。"""
    sent = server.sent_json()
    assert isinstance(sent, dict)
    return sent


# --- 发出去的请求 ------------------------------------------------------------


def test_the_pictures_go_on_the_last_message_as_standard_base64_with_no_prefix() -> None:
    """给 PNG 和 JPEG 两张图时，只有最后一条用户消息带 `images`，里面是两张图各自的标准 base64。
    第一张的编码含「/」，不等于网址安全的写法，不带「data:」前缀，解回来是原来的字节。"""
    server = answered()

    plug(server).chat_with_pictures(ASKED, [PNG, JPEG])

    messages = sent_body(server)["messages"]
    assert messages == [
        {"role": "system", "content": ASKED[0].content},
        {
            "role": "user",
            "content": ASKED[1].content,
            "images": [
                base64.b64encode(PNG.data).decode("ascii"),
                base64.b64encode(JPEG.data).decode("ascii"),
            ],
        },
    ]
    first = messages[1]["images"][0]  # type: ignore[index]
    assert "/" in first
    assert first != base64.urlsafe_b64encode(PNG.data).decode("ascii")
    assert not first.startswith("data:")
    assert base64.b64decode(first, validate=True) == PNG.data


def test_the_media_type_is_not_sent() -> None:
    """请求内容里没有「image/png」，也没有「mime」，图片的类型不发。"""
    server = answered()

    plug(server).chat_with_pictures(ASKED, [PNG])

    text = server.requests[0].content.decode("utf-8")
    assert "image/png" not in text
    assert "mime" not in text.lower()


def test_there_is_no_schema_and_the_options_are_those_of_a_call_without_pictures() -> None:
    """带图片的请求只有模型、消息、`stream`、选项 4 个字段，没有 `format`。
    选项和同样参数的普通调用一样：温度 0.7、top_p 0.8、最多回答 77、能装下 3333。"""
    server = FakeServer([json_response(200, chat_reply()), json_response(200, chat_reply())])

    plug(server).chat_with_pictures(ASKED, [PNG], parameters=UNUSUAL)
    plug(server).chat(ASKED, parameters=UNUSUAL)

    with_pictures, without = server.sent_json(0), server.sent_json(1)
    assert isinstance(with_pictures, dict) and isinstance(without, dict)
    assert set(with_pictures) == {"model", "messages", "stream", "options"}
    assert "format" not in with_pictures
    assert with_pictures["options"] == without["options"]
    assert with_pictures["options"] == {
        "temperature": 0.7,
        "top_p": 0.8,
        "num_predict": 77,
        "num_ctx": 3333,
    }
    assert with_pictures["model"] == DEFAULT_MODEL
    assert with_pictures["stream"] is False


def test_the_body_with_pictures_is_the_body_without_them_but_for_the_images() -> None:
    """`picture_body` 写出的内容，去掉最后一条消息的 `images` 后，
    和 `chat_body` 写出的内容相同，字段顺序也相同。"""
    with_pictures = picture_body("m", ASKED, [PNG], UNUSUAL)
    without = chat_body("m", ASKED, None, UNUSUAL)

    messages = with_pictures["messages"]
    assert isinstance(messages, list)
    images = messages[-1].pop("images")
    assert images == [base64.b64encode(PNG.data).decode("ascii")]
    assert with_pictures == without
    assert list(with_pictures) == list(without)


def test_without_parameters_the_defaults_are_sent_and_the_time_allowed_is_used() -> None:
    """不传参数时，选项用设置里的默认值，读的期限用设置里的秒数。"""
    server = answered()

    plug(server).chat_with_pictures(ASKED, [PNG])

    assert sent_body(server)["options"] == {
        "temperature": SETTINGS.temperature,
        "top_p": SETTINGS.top_p,
        "num_predict": SETTINGS.max_reply_tokens,
        "num_ctx": SETTINGS.context_tokens,
    }
    assert server.requests[0].extensions["timeout"]["read"] == SETTINGS.timeout_seconds


# --- 回来的回答 ------------------------------------------------------------


def test_the_reply_comes_back_with_its_record_as_any_other() -> None:
    """回答文字是「Side: Buy」时，和普通调用一样带着记录。
    默认模型，提问用了 44 个 token，回答用了 14 个，正常停止，耗时大于 0。"""
    server = answered("Side: Buy")

    reply = plug(server, FakeClock(step=0.5)).chat_with_pictures(ASKED, [PNG])

    assert reply.text == "Side: Buy"
    assert reply.record.model == DEFAULT_MODEL
    assert reply.record.prompt_tokens == 44
    assert reply.record.reply_tokens == 14
    assert reply.record.finish is FinishReason.STOPPED
    assert reply.record.elapsed_seconds > 0


def test_a_reply_cut_off_says_so() -> None:
    """服务器说回答因长度上限而停时，结束原因记成 `LENGTH_LIMIT`。"""
    server = answered("Side: Bu", done_reason="length")

    reply = plug(server).chat_with_pictures(ASKED, [PNG])

    assert reply.record.finish is FinishReason.LENGTH_LIMIT


@pytest.mark.parametrize(
    "fields",
    [{"content": ""}, {"content": "  \n"}, {"content": "Side: Buy", "done": False}],
    ids=["empty", "blank", "unfinished"],
)
def test_an_empty_or_unfinished_reply_is_malformed(fields: dict[str, object]) -> None:
    """回答文字是空的、只有空白，或没有写完（`done` 是假）时，
    各报 `MALFORMED_REPLY`。"""
    rest = dict(fields)
    content = str(rest.pop("content"))
    server = answered(content, **rest)

    with pytest.raises(ModelError) as caught:
        plug(server).chat_with_pictures(ASKED, [PNG])

    assert caught.value.kind is ModelErrorKind.MALFORMED_REPLY


def test_a_model_that_cannot_see_pictures_is_a_refused_request() -> None:
    """模型不能看图时，服务器回 400，报 `SERVER_ERROR`，带状态码 400。"""
    # 这是 Ollama 在收到图片、而模型不能看图时回的话。
    said = {
        "error": {
            "code": 400,
            "message": "Multimodal data provided, but model does not support multimodal requests.",
            "type": "invalid_request_error",
        }
    }
    server = FakeServer([json_response(400, said)])

    with pytest.raises(ModelError) as caught:
        plug(server).chat_with_pictures(ASKED, [PNG])

    assert caught.value.kind is ModelErrorKind.SERVER_ERROR
    assert caught.value.status == 400


def test_a_missing_model_is_said_as_for_any_other_call() -> None:
    """服务器回 404 说没有这个模型时，和普通调用一样报 `MODEL_NOT_FOUND`。"""
    server = FakeServer([json_response(404, {"error": "model 'invented' not found"})])

    with pytest.raises(ModelError) as caught:
        plug(server).chat_with_pictures(ASKED, [PNG])

    assert caught.value.kind is ModelErrorKind.MODEL_NOT_FOUND


def test_the_plug_fits_the_model_port() -> None:
    """本机插头可以当 `ModelPort` 用：带一张图问一句，拿回服务器回的「red」。"""
    model: ModelPort = plug(answered("red"))

    assert model.chat_with_pictures([Message(Role.USER, "Which colour?")], [PNG]).text == "red"


# --- 形状不对的调用 --------------------------------------------------------


@pytest.mark.parametrize(
    ("messages", "pictures", "error"),
    [
        ([Message(Role.SYSTEM, "Read it.")], [PNG], ValueError),
        ([Message(Role.USER, "Read it."), Message(Role.ASSISTANT, "Yes.")], [PNG], ValueError),
        (ASKED, [], ValueError),
        (ASKED, (), ValueError),
        (ASKED, [PNG.data], TypeError),
        (ASKED, PNG.data, TypeError),
        (ASKED, PNG, TypeError),
        (ASKED, [PNG, "picture"], TypeError),
        ([], [PNG], ValueError),
        ("Read it.", [PNG], TypeError),
    ],
)
def test_a_call_in_the_wrong_shape_is_refused_before_anything_is_sent(
    messages: object, pictures: object, error: type[Exception]
) -> None:
    """10 种形状不对的调用，在发请求前就被拒绝，服务器一个请求也没收到。
    最后一条不是用户说的、没有图片、消息是空列表，报 `ValueError`。
    图片是裸字节或字符串、单张没放进列表、消息是字符串，报 `TypeError`。"""
    server = FakeServer([])

    with pytest.raises(error):
        plug(server).chat_with_pictures(messages, pictures)  # type: ignore[arg-type]

    assert server.requests == []


def test_a_last_message_that_is_not_the_users_is_named_in_the_refusal() -> None:
    """最后一条消息是助手说的时，报 `ValueError`，
    信息里写明「must be the user's, not the assistant's」。"""
    server = FakeServer([])

    with pytest.raises(ValueError, match="must be the user's, not the assistant's"):
        plug(server).chat_with_pictures(
            [Message(Role.USER, "Read it."), Message(Role.ASSISTANT, "Yes.")], [PNG]
        )
