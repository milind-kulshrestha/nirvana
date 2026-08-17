from dataclasses import dataclass
from typing import Callable

from app.lib.agent.tool_protocol import (
    MutationTrigger,
    Tool,
    ToolClassification,
    ToolContext,
)


@dataclass(frozen=True)
class RuleViolation:
    rule: str
    message: str


RuleEvaluator = Callable[[Tool, dict, ToolContext], RuleViolation | None]


@dataclass(frozen=True)
class MutationRule:
    name: str
    evaluator: RuleEvaluator


def _require_trigger(
    tool: Tool, tool_input: dict, context: ToolContext
) -> RuleViolation | None:
    if context.trigger not in MutationTrigger:
        return RuleViolation(
            rule="trigger_provenance",
            message="Mutation has no recorded trigger provenance.",
        )
    return None


def _enum_violation(schema: dict, value, path: tuple[str, ...]) -> str | None:
    domain = schema.get("enum")
    if domain is not None and value not in domain:
        return ".".join(path) or "$"

    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key, item in value.items():
            child_schema = properties.get(key)
            if isinstance(child_schema, dict):
                violation = _enum_violation(child_schema, item, (*path, key))
                if violation is not None:
                    return violation
    elif isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            violation = _enum_violation(
                schema["items"], item, (*path, str(index))
            )
            if violation is not None:
                return violation
    return None


def _validate_enum_domains(
    tool: Tool, tool_input: dict, context: ToolContext
) -> RuleViolation | None:
    path = _enum_violation(getattr(tool, "input_schema", {}), tool_input, ())
    if path is None:
        return None
    return RuleViolation(
        rule="enum_domain_validation",
        message=f"Enum value at {path} is outside the declared domain.",
    )


RULES = (
    MutationRule(name="trigger_provenance", evaluator=_require_trigger),
    MutationRule(name="enum_domain_validation", evaluator=_validate_enum_domains),
)


def evaluate_pre_mutation_rules(
    tool: Tool,
    tool_input: dict,
    context: ToolContext,
    classification: ToolClassification,
) -> RuleViolation | None:
    if classification == ToolClassification.READ:
        return None

    for rule in RULES:
        try:
            violation = rule.evaluator(tool, tool_input, context)
        except Exception:
            return RuleViolation(
                rule=rule.name,
                message=f"Rule {rule.name} failed closed due to an engine error.",
            )
        if violation is not None:
            return violation
    return None
