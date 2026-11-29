"""这个文件测交给模型的八个工具：模型在里面填不了任何数字，也填不了日期。

每个工具的每个参数，要么从固定的选项里选，要么照抄用户的原话。
没有哪个参数是数字，也没有哪个要求按某种格式写日期。
工具名就是账本的那八个，每个工具的格式也不允许多出没写名字的参数。
它存在是为了防模型自己编数、编日期，写进账本。
"""

from __future__ import annotations

import re

from ledger_hand.assistant.tools import TOOLS, ArgumentKind, ToolName, tool_specs

# 这些词会要求模型按某种格式自己写日期或时间。
DATE_FORMATS = re.compile(r"YYYY|MM-DD|HH:MM|ISO|date-time|format", re.IGNORECASE)


def test_the_eight_tools_have_the_ledgers_names() -> None:
    """工具一共八个，名字依次和账本的八个工具名一致。"""
    assert [spec.name for spec in tool_specs()] == [name.value for name in ToolName]
    assert {name.value for name in ToolName} == {
        "list_assets",
        "list_trades",
        "get_period_summary",
        "get_positions",
        "propose_trade_add",
        "propose_trade_update",
        "propose_trade_delete",
        "get_proposal_status",
    }


def test_every_argument_is_a_choice_or_copied_text_never_a_number_or_a_date() -> None:
    """每个参数都是文字，不带格式或写法限制，说明里也没有日期格式的词。

    选项参数列出固定的选项；抄写参数没有选项，说明里写「word for word」（一字不差）。
    """
    for tool, spec in zip(TOOLS, tool_specs(), strict=True):
        properties = spec.parameters["properties"]
        assert isinstance(properties, dict)
        assert set(properties) == {argument.name for argument in tool.arguments}
        for argument in tool.arguments:
            schema = properties[argument.name]
            assert schema["type"] == "string", (tool.name, argument.name)
            assert "format" not in schema and "pattern" not in schema
            assert not DATE_FORMATS.search(schema["description"]), (tool.name, argument.name)
            if argument.kind is ArgumentKind.CHOICE:
                assert schema["enum"] == list(argument.choices)
            else:
                assert argument.kind is ArgumentKind.COPIED
                assert "enum" not in schema
                assert "word for word" in schema["description"]


def test_no_schema_allows_an_argument_it_does_not_name() -> None:
    """每个工具的参数格式都不允许多出没写名字的参数。"""
    for spec in tool_specs():
        assert spec.parameters["additionalProperties"] is False


def test_recording_takes_nothing_and_changing_needs_a_field_and_a_new_value() -> None:
    """记账工具不带任何参数；改买卖的工具必填栏名和新值。

    改、删工具都有时间、资产、方向、指哪一笔四个参数；栏名的选项里有记价的钱和手续费资产。
    """
    specs = {spec.name: spec.parameters for spec in tool_specs()}

    assert specs["propose_trade_add"]["properties"] == {}
    assert specs["propose_trade_update"]["required"] == ["field", "new_value"]
    for name in ("propose_trade_update", "propose_trade_delete"):
        assert {"period", "asset", "side", "trade"} <= set(specs[name]["properties"])  # type: ignore[arg-type]
    field = specs["propose_trade_update"]["properties"]["field"]  # type: ignore[index]
    assert {"quote_currency", "fee_currency"} <= set(field["enum"])
