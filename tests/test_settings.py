"""这个文件测 `load_model_settings` 读环境变量里的模型设置：默认值、每个变量、格式不对的值、密钥。
每条测试都递给它自己编的一份变量表，不读真环境。
所以不管跑测试的终端里设了什么，结果都一样。
只有一条测试专门查：没给变量表时，读的是真环境。
它存在是防设置读错、拼错的变量名被悄悄忽略、或密钥在显示出来的文字里露面。
"""

from __future__ import annotations

import os

import pytest

from ledger_hand.settings import (
    DEFAULT_BASE_URL,
    DEFAULT_CONTEXT_TOKENS,
    DEFAULT_MAX_REPLY_TOKENS,
    DEFAULT_MODEL,
    DEFAULT_RETRIES,
    DEFAULT_RETRY_WAIT_SECONDS,
    DEFAULT_TEMPERATURE,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_TOP_P,
    ENV_PREFIX,
    MAX_RETRIES,
    ModelSettings,
    Secret,
    SettingsError,
    Variable,
    load_model_settings,
)

KEY = "sk-invented-0123456789abcdef"

# 每个变量对应三样：要设的值、它落进设置的哪个字段、字段随后的内容。
# 这里的值没有一个是默认值。
EVERY_VARIABLE = {
    Variable.PLUG: ("cloud", "plug", "cloud"),
    Variable.URL: ("http://192.0.2.7:8080/", "base_url", "http://192.0.2.7:8080"),
    Variable.NAME: ("qwen2.5:14b", "model", "qwen2.5:14b"),
    Variable.KEY: (KEY, "api_key", Secret(KEY)),
    Variable.TEMPERATURE: ("0.7", "temperature", 0.7),
    Variable.TOP_P: ("0.85", "top_p", 0.85),
    Variable.MAX_REPLY_TOKENS: ("333", "max_reply_tokens", 333),
    Variable.CONTEXT_TOKENS: ("4096", "context_tokens", 4096),
    Variable.TIMEOUT_SECONDS: ("45.5", "timeout_seconds", 45.5),
    Variable.RETRIES: ("5", "retries", 5),
    Variable.RETRY_WAIT_SECONDS: ("0.25", "retry_wait_seconds", 0.25),
    Variable.QUESTION_TEMPERATURE: ("0.4", "question_temperature", 0.4),
    Variable.VISION_NAME: ("invented-vision:3b", "vision_model", "invented-vision:3b"),
    Variable.THINK: ("on", "think", "on"),
    Variable.SCREENSHOT_MAX_MB: ("7", "screenshot_max_mb", 7),
    Variable.DEEPSEEK_KEY: (KEY, "deepseek_key", Secret(KEY)),
}


def test_with_nothing_set_every_setting_is_its_named_default() -> None:
    """什么变量都没设时，每一项设置都等于它那个有名字的默认值，`api_key` 是 `None`。
    结果和不带参数造出的 `ModelSettings()` 相同。
    """
    loaded = load_model_settings({})

    assert loaded == ModelSettings(
        base_url=DEFAULT_BASE_URL,
        model=DEFAULT_MODEL,
        api_key=None,
        temperature=DEFAULT_TEMPERATURE,
        top_p=DEFAULT_TOP_P,
        max_reply_tokens=DEFAULT_MAX_REPLY_TOKENS,
        context_tokens=DEFAULT_CONTEXT_TOKENS,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        retries=DEFAULT_RETRIES,
        retry_wait_seconds=DEFAULT_RETRY_WAIT_SECONDS,
    )
    assert loaded == ModelSettings()


def test_the_defaults_point_at_the_local_model_server_and_extract_steadily() -> None:
    """默认地址是本机的（`http://127.0.0.1:` 或 `http://localhost:` 开头），默认温度是 0。"""
    assert DEFAULT_BASE_URL.startswith(("http://127.0.0.1:", "http://localhost:"))
    assert DEFAULT_TEMPERATURE == 0


def test_every_variable_is_covered_here() -> None:
    """上面那张表覆盖了每一个变量，没有漏的。
    除 DeepSeek 密钥外，变量名都以设置前缀开头；DeepSeek 密钥的变量名是 `DEEPSEEK_API_KEY`。
    """
    assert set(EVERY_VARIABLE) == set(Variable)
    assert all(
        variable.value.startswith(ENV_PREFIX)
        for variable in Variable
        if variable is not Variable.DEEPSEEK_KEY
    )
    assert Variable.DEEPSEEK_KEY.value == "DEEPSEEK_API_KEY"


@pytest.mark.parametrize("variable", list(Variable))
def test_each_variable_changes_its_own_setting_and_no_other(variable: Variable) -> None:
    """只设一个变量，它对应的字段变成期望的值，其余字段都还是默认值。"""
    text, field, expected = EVERY_VARIABLE[variable]

    loaded = load_model_settings({variable.value: text})

    assert getattr(loaded, field) == expected
    defaults = ModelSettings()
    for other in EVERY_VARIABLE.values():
        if other[1] != field:
            assert getattr(loaded, other[1]) == getattr(defaults, other[1])


def test_all_variables_at_once() -> None:
    """十六个变量同时设上，每个字段都是各自期望的值。"""
    loaded = load_model_settings(
        {variable.value: case[0] for variable, case in EVERY_VARIABLE.items()}
    )

    for _, field, expected in EVERY_VARIABLE.values():
        assert getattr(loaded, field) == expected


@pytest.mark.parametrize("blank", ["", " ", "\t\n"])
@pytest.mark.parametrize("variable", list(Variable))
def test_a_blank_variable_takes_its_default(variable: Variable, blank: str) -> None:
    """任何一个变量设成空字符串、一个空格或制表符加换行，都当没设，结果是全默认。"""
    assert load_model_settings({variable.value: blank}) == ModelSettings()


def test_blanks_around_a_value_are_dropped() -> None:
    """值前后的空格会去掉：温度 `"  0.3 "` 读成 0.3，模型名 `" m "` 读成 `m`。"""
    loaded = load_model_settings({Variable.TEMPERATURE.value: "  0.3 ", Variable.NAME.value: " m "})

    assert loaded.temperature == 0.3
    assert loaded.model == "m"


def test_the_real_environment_is_read_when_no_mapping_is_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """没给变量表时读真环境：重试次数变量设成 7，读出来的 `retries` 是 7。
    测试先把环境里带设置前缀的变量都清掉。
    """
    for name in list(os.environ):
        if name.startswith(ENV_PREFIX):
            monkeypatch.delenv(name)
    monkeypatch.setenv(Variable.RETRIES.value, "7")

    assert load_model_settings().retries == 7


def test_other_variables_are_left_alone() -> None:
    """不带设置前缀的变量（`PATH`、`LEDGER_HAND_PYTHON`、`OLLAMA_HOST`）不理会，结果是全默认。"""
    loaded = load_model_settings({"PATH": "/bin", "LEDGER_HAND_PYTHON": "x", "OLLAMA_HOST": "y"})

    assert loaded == ModelSettings()


@pytest.mark.parametrize("name", [ENV_PREFIX + "TEMPRATURE", ENV_PREFIX + "url", ENV_PREFIX])
def test_an_unknown_name_with_the_prefix_is_refused(name: str) -> None:
    """带设置前缀却不是已知名字的变量，抛 `SettingsError`，说明里有 `unknown setting`。
    三种：拼错的 `TEMPRATURE`、小写的 `url`、只有前缀本身。
    """
    with pytest.raises(SettingsError, match="unknown setting"):
        load_model_settings({name: "1"})


# --- 格式不对的值 -------------------------------------------------------

NOT_PLAIN_NUMBERS = ["abc", "-0.1", "+1", "1e3", "inf", "nan", "0x10", ".5", "5.", "1,5", "1_0"]
NOT_WHOLE_NUMBERS = ["1.0", "-1", "+3", "1e3", "ten", "1_000", "1234567890", "３"]
NUMBER_VARIABLES = [
    Variable.TEMPERATURE,
    Variable.TOP_P,
    Variable.TIMEOUT_SECONDS,
    Variable.RETRY_WAIT_SECONDS,
]
WHOLE_VARIABLES = [Variable.MAX_REPLY_TOKENS, Variable.CONTEXT_TOKENS, Variable.RETRIES]


@pytest.mark.parametrize("text", NOT_PLAIN_NUMBERS + ["１", "0.５", "9" * 5000])
@pytest.mark.parametrize("variable", NUMBER_VARIABLES)
def test_a_number_setting_takes_only_plain_digits(variable: Variable, text: str) -> None:
    """可带小数的四项设置（温度、top_p、超时、重试等待）只收朴素数字，其余抛 `SettingsError`。
    被拒的有字母、正负号、指数、`inf`、`nan`、十六进制、缺整数或小数部分。
    还有逗号、下划线、全角数字、5000 位的长数。
    """
    with pytest.raises(SettingsError, match=variable.value):
        load_model_settings({variable.value: text})


@pytest.mark.parametrize("text", NOT_WHOLE_NUMBERS + ["9" * 5000])
@pytest.mark.parametrize("variable", WHOLE_VARIABLES)
def test_a_whole_number_setting_takes_only_digits(variable: Variable, text: str) -> None:
    """三项整数设置（回复长度、一次读多长、重试次数）只收最多 9 位的数字，其余抛 `SettingsError`。
    被拒的有小数、负号、正号、指数、字母、下划线、10 位数字、全角数字、5000 位的长数。
    """
    with pytest.raises(SettingsError, match=variable.value):
        load_model_settings({variable.value: text})


@pytest.mark.parametrize(
    ("variable", "text"),
    [
        (Variable.TOP_P, "0"),
        (Variable.TOP_P, "1.01"),
        (Variable.MAX_REPLY_TOKENS, "0"),
        (Variable.CONTEXT_TOKENS, "0"),
        (Variable.TIMEOUT_SECONDS, "0"),
        (Variable.TIMEOUT_SECONDS, "0.0"),
        (Variable.RETRIES, str(MAX_RETRIES + 1)),
    ],
)
def test_a_value_out_of_range_is_refused(variable: Variable, text: str) -> None:
    """格式对但超出范围的值抛 `SettingsError`，说明里有 `out of range`。
    top_p 是 0 或 1.01，回复长度和一次读多长是 0，超时是 0 或 0.0。
    重试次数比上限 `MAX_RETRIES` 多 1。
    """
    with pytest.raises(SettingsError, match="out of range"):
        load_model_settings({variable.value: text})


@pytest.mark.parametrize(
    ("variable", "text", "field", "expected"),
    [
        (Variable.TEMPERATURE, "0", "temperature", 0.0),
        (Variable.TOP_P, "1", "top_p", 1.0),
        (Variable.TOP_P, "0.000000001", "top_p", 0.000000001),
        (Variable.MAX_REPLY_TOKENS, "1", "max_reply_tokens", 1),
        (Variable.RETRIES, "0", "retries", 0),
        (Variable.RETRIES, str(MAX_RETRIES), "retries", MAX_RETRIES),
        (Variable.RETRY_WAIT_SECONDS, "0", "retry_wait_seconds", 0.0),
        (Variable.TIMEOUT_SECONDS, "0.001", "timeout_seconds", 0.001),
    ],
)
def test_the_edges_of_each_range_are_taken(
    variable: Variable, text: str, field: str, expected: object
) -> None:
    """范围边上的值被收下：温度 0，top_p 1 和 0.000000001，回复长度 1，
    重试次数 0 和上限，重试等待 0，超时 0.001。
    """
    assert getattr(load_model_settings({variable.value: text}), field) == expected


@pytest.mark.parametrize(
    "url",
    [
        "localhost:11434",
        "127.0.0.1",
        "ftp://127.0.0.1",
        "http://",
        "http:///path",
        "http://user:pw@127.0.0.1:11434",
        "http://user@127.0.0.1",
        "http://127.0.0.1:11434?x=1",
        "http://127.0.0.1:11434?",
        "http://127.0.0.1:11434#top",
        "http://127.0.0.1:0",
        "http://127.0.0.1:70000",
        "http://127.0.0.1:port",
        "http://[::1",
        "http://exa mple",
        "http://例子.测试",
        "http://127.0.0.1\x00",
        "///",
    ],
)
def test_an_address_that_is_not_a_plain_web_address_is_refused(url: str) -> None:
    """不是朴素网址的地址抛 `SettingsError`，点名地址变量。
    原因各不相同。有不是 http 或 https 开头、没有主机名、带用户名或密码、带查询或片段。
    还有端口不是 1 到 65535 的数、括号不成对、含空格、含非 ASCII 字符或空字符。
    """
    with pytest.raises(SettingsError, match=Variable.URL.value):
        load_model_settings({Variable.URL.value: url})


@pytest.mark.parametrize(
    ("url", "kept"),
    [
        ("http://localhost:11434", "http://localhost:11434"),
        ("https://models.example:443/ollama/", "https://models.example:443/ollama"),
        ("http://[::1]:11434", "http://[::1]:11434"),
        ("http://127.0.0.1:11434///", "http://127.0.0.1:11434"),
    ],
)
def test_a_plain_web_address_is_taken_without_trailing_slashes(url: str, kept: str) -> None:
    """朴素网址被收下，末尾的斜杠去掉。
    例如 `https://models.example:443/ollama/` 去掉一个，`http://127.0.0.1:11434///` 去掉三个。
    本机地址和 `[::1]` 地址原样收下。
    """
    assert load_model_settings({Variable.URL.value: url}).base_url == kept


@pytest.mark.parametrize("name", ["has space", "tab\tname", "名字", "x" * 2049])
def test_a_model_name_must_be_printable_ascii(name: str) -> None:
    """模型名只许是不含空格的可打印 ASCII，最长 2048 个字符，否则抛 `SettingsError` 并点名变量。
    被拒的是含空格、含制表符、中文、2049 个字符。
    """
    with pytest.raises(SettingsError, match=Variable.NAME.value):
        load_model_settings({Variable.NAME.value: name})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("temperature", float("nan")),
        ("temperature", float("inf")),
        ("temperature", True),
        ("top_p", "0.5"),
        ("max_reply_tokens", 2.0),
        ("retries", -1),
        ("retry_wait_seconds", -0.5),
        ("api_key", KEY),
        ("model", None),
        ("base_url", 1),
    ],
)
def test_settings_built_in_code_are_checked_the_same_way(field: str, value: object) -> None:
    """直接在代码里造 `ModelSettings` 也照同样的规矩查，不合格抛 `SettingsError`。
    例如温度是 `nan` 或 `inf` 或布尔值，重试次数是 -1，密钥没装进 `Secret`，模型名是 `None`。
    """
    with pytest.raises(SettingsError):
        ModelSettings(**{field: value})  # type: ignore[arg-type]


# --- 密钥 ----------------------------------------------------------------


def test_the_key_is_kept_out_of_every_printed_form() -> None:
    """设置和密钥用 `repr`、`str`、格式化文字打出来，都没有密钥，设置的 `repr` 里是 `<hidden>`。
    只有 `reveal()` 能拿回真密钥。
    """
    loaded = load_model_settings({Variable.KEY.value: KEY})
    assert loaded.api_key is not None

    for shown in (
        repr(loaded),
        str(loaded),
        f"{loaded}",
        repr(loaded.api_key),
        f"{loaded.api_key}",
    ):
        assert KEY not in shown
    assert "<hidden>" in repr(loaded)
    assert loaded.api_key.reveal() == KEY


@pytest.mark.parametrize("bad", [KEY + " tail", KEY[:5] + "\n" + KEY[5:], "\x01" + KEY, KEY + "é"])
def test_a_malformed_key_is_refused_without_repeating_it(bad: str) -> None:
    """格式不对的密钥抛 `SettingsError`，说明里有变量名，但不重复密钥。
    四种：后面带空格和别的字、中间有换行、前面有控制字符、后面有非 ASCII 字符。
    """
    with pytest.raises(SettingsError) as caught:
        load_model_settings({Variable.KEY.value: bad})

    message = str(caught.value)
    assert Variable.KEY.value in message
    assert KEY not in message
    assert bad.strip() not in message


def test_an_unknown_variable_error_does_not_repeat_the_values() -> None:
    """拼错的带前缀变量报错时，错误文字里不重复变量的值。

    同时设着的密钥也不重复。
    """
    with pytest.raises(SettingsError) as caught:
        load_model_settings({Variable.KEY.value: KEY, ENV_PREFIX + "KYE": KEY})

    assert KEY not in str(caught.value)


def test_secrets_compare_by_value() -> None:
    """`Secret` 按装的值比较：值相同就相等，值不同或和普通文字比都不相等；相同的两个只算一个。"""
    assert Secret("a") == Secret("a")
    assert Secret("a") != Secret("b")
    assert Secret("a") != "a"
    assert len({Secret("a"), Secret("a")}) == 1
