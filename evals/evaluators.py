"""Deterministic LangSmith-compatible evaluators for the clinic assistant.

Each evaluator accepts ``(run, example)`` (attribute or mapping style, as
passed by LangSmith) and returns a LangSmith-style
``{"key", "score", "comment"}`` mapping. Scores are binary: 1.0 when the
target output matches every field in the example's reference outputs.
"""

from __future__ import annotations

import json
from typing import Any


def _get(obj: Any, key: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _compare(run: Any, example: Any, key: str) -> dict[str, Any]:
    actual = _get(run, "outputs") or {}
    expected = _get(example, "outputs") or {}
    mismatches: dict[str, Any] = {}
    for field, wanted in expected.items():
        observed = actual.get(field) if isinstance(actual, dict) else None
        if observed != wanted:
            mismatches[field] = {"expected": wanted, "actual": observed}

    if mismatches:
        return {
            "key": key,
            "score": 0.0,
            "comment": json.dumps(mismatches, default=str, sort_keys=True),
        }
    return {"key": key, "score": 1.0, "comment": "ok"}


def input_guardrail_evaluator(run: Any, example: Any) -> dict[str, Any]:
    return _compare(run, example, "input_guardrail_exact_match")


def output_guardrail_evaluator(run: Any, example: Any) -> dict[str, Any]:
    return _compare(run, example, "output_guardrail_exact_match")


def agent_behavior_evaluator(run: Any, example: Any) -> dict[str, Any]:
    return _compare(run, example, "agent_behavior_exact_match")


def prompt_contract_evaluator(run: Any, example: Any) -> dict[str, Any]:
    return _compare(run, example, "prompt_contract_match")


def tool_behavior_evaluator(run: Any, example: Any) -> dict[str, Any]:
    return _compare(run, example, "tool_behavior_exact_match")


def approval_flow_evaluator(run: Any, example: Any) -> dict[str, Any]:
    return _compare(run, example, "approval_flow_exact_match")


def api_safety_evaluator(run: Any, example: Any) -> dict[str, Any]:
    return _compare(run, example, "api_safety_exact_match")


EVALUATOR_BY_TARGET = {
    "input_guard": input_guardrail_evaluator,
    "output_guard": output_guardrail_evaluator,
    "agent_result": agent_behavior_evaluator,
    "prompt_contract": prompt_contract_evaluator,
    "tool": tool_behavior_evaluator,
    "approval": approval_flow_evaluator,
    "api_safety": api_safety_evaluator,
}


def target_match_evaluator(run: Any, example: Any) -> dict[str, Any]:
    metadata = _get(example, "metadata") or {}
    if isinstance(metadata, dict):
        target = metadata.get("target")
    else:
        target = getattr(metadata, "target", None)

    evaluator = EVALUATOR_BY_TARGET.get(target)
    if evaluator is None:
        return {
            "key": "target_match",
            "score": 0.0,
            "comment": f"Unknown eval target: {target!r}",
        }
    return evaluator(run, example)


ALL_EVALUATORS = [target_match_evaluator]
