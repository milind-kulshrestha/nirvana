# backend/tests/test_tool_protocol.py
import pytest
from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification, ToolContext


def test_tool_has_required_fields():
    tool = Tool(
        name="test_tool",
        description="A test",
        input_schema={"type": "object", "properties": {}},
        classification=ToolClassification.READ,
        handler=lambda input, ctx: ToolResult(output="ok"),
    )
    assert tool.name == "test_tool"
    assert tool.classification == ToolClassification.READ
    assert tool.is_read_only
    assert not tool.is_destructive


def test_write_tool_classification():
    tool = Tool(
        name="write_tool",
        description="Writes data",
        input_schema={"type": "object", "properties": {}},
        classification=ToolClassification.WRITE,
        handler=lambda input, ctx: ToolResult(output="ok"),
    )
    assert not tool.is_read_only
    assert not tool.is_destructive


def test_destructive_tool_classification():
    tool = Tool(
        name="delete_tool",
        description="Deletes data",
        input_schema={"type": "object", "properties": {}},
        classification=ToolClassification.DESTRUCTIVE,
        handler=lambda input, ctx: ToolResult(output="ok"),
    )
    assert not tool.is_read_only
    assert tool.is_destructive


def test_tool_result_structure():
    result = ToolResult(output={"data": 123}, error=None)
    assert result.output == {"data": 123}
    assert result.error is None
    assert str(result) == '{\n  "data": 123\n}'


def test_tool_result_error():
    result = ToolResult(output=None, error="Something broke")
    assert result.is_error
    assert "Something broke" in str(result)


def test_tool_to_api_schema():
    tool = Tool(
        name="get_quote",
        description="Get a quote",
        input_schema={"type": "object", "properties": {"symbol": {"type": "string"}}},
        classification=ToolClassification.READ,
        handler=lambda input, ctx: ToolResult(output="ok"),
    )
    schema = tool.to_api_schema()
    assert schema["name"] == "get_quote"
    assert schema["description"] == "Get a quote"
    assert schema["input_schema"]["properties"]["symbol"]["type"] == "string"
