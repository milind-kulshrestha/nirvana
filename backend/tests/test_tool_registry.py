# backend/tests/test_tool_registry.py
import pytest
from app.lib.agent.tool_registry import ToolRegistry, RegistryFrozenError
from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification


async def _dummy_handler(input: dict, ctx) -> ToolResult:
    return ToolResult(output="ok")


def test_register_and_get():
    reg = ToolRegistry()
    tool = Tool(
        name="test", description="t", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    )
    reg.register(tool)
    assert reg.get("test") is tool
    assert reg.get("nonexistent") is None


def test_duplicate_registration_raises():
    reg = ToolRegistry()
    tool = Tool(
        name="test", description="t", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    )
    reg.register(tool)
    with pytest.raises(ValueError, match="already registered"):
        reg.register(tool)


def test_to_api_schemas():
    reg = ToolRegistry()
    for name in ("a", "b", "c"):
        reg.register(Tool(
            name=name, description=name, input_schema={},
            classification=ToolClassification.READ, handler=_dummy_handler,
        ))
    schemas = reg.to_api_schemas()
    assert len(schemas) == 3
    assert all("name" in s for s in schemas)


def test_names():
    reg = ToolRegistry()
    reg.register(Tool(
        name="x", description="x", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    ))
    assert "x" in reg.names


def test_merge():
    reg = ToolRegistry()
    reg.register(Tool(
        name="native", description="native", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    ))
    external = Tool(
        name="fmp_news", description="FMP news", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    )
    reg.merge([external])
    assert reg.get("fmp_news") is external
    assert len(reg.to_api_schemas()) == 2


def test_freeze_blocks_register():
    reg = ToolRegistry()
    reg.register(Tool(
        name="a", description="a", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    ))
    reg.freeze()
    assert reg.is_frozen
    with pytest.raises(RegistryFrozenError):
        reg.register(Tool(
            name="b", description="b", input_schema={},
            classification=ToolClassification.READ, handler=_dummy_handler,
        ))


def test_freeze_blocks_merge():
    reg = ToolRegistry()
    reg.freeze()
    external = Tool(
        name="ext", description="ext", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    )
    with pytest.raises(RegistryFrozenError):
        reg.merge([external])


def test_freeze_allows_reads():
    reg = ToolRegistry()
    reg.register(Tool(
        name="a", description="a", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    ))
    reg.freeze()
    assert reg.get("a") is not None
    assert "a" in reg.names
    assert len(reg.to_api_schemas()) == 1
