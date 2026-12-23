"""Run the clinic assistant eval suite, optionally publishing to LangSmith.

Offline mode (default) is deterministic and needs no credentials, network, or
database. ``--push`` syncs the dataset to LangSmith (create, update, delete),
and ``--langsmith`` runs the local suite through ``Client.evaluate`` against
the synced dataset.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EVALS_DIR = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(EVALS_DIR) not in sys.path:
    sys.path.insert(0, str(EVALS_DIR))

# Keep the offline suite credential-free even when a local .env is present.
os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

import evaluators  # noqa: E402
import targets  # noqa: E402

DEFAULT_CASES = EVALS_DIR / "cases.jsonl"
DEFAULT_DATASET_NAME = "clinic-assistant-evals"


def load_cases(path: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                cases.append(json.loads(line))
    return cases


def validate_cases(cases: list[dict[str, Any]]) -> None:
    seen: set[str] = set()
    for case in cases:
        case_id = case["id"]
        if case_id in seen:
            raise ValueError(f"Duplicate case id: {case_id}")
        seen.add(case_id)
        if case["metadata"]["target"] not in targets.TARGETS:
            raise ValueError(f"Unknown target for {case_id}: {case['metadata']['target']}")


def run_local(cases: list[dict[str, Any]], *, verbose: bool = True) -> list[dict[str, Any]]:
    failures: list[dict[str, Any]] = []
    totals: Counter[str] = Counter()
    passed_by_category: Counter[str] = Counter()

    for case in cases:
        case_id = case["id"]
        category = case["metadata"]["category"]
        target_name = case["metadata"]["target"]
        totals[category] += 1
        try:
            actual = targets.TARGETS[target_name](
                case["inputs"],
                case.get("mock", {}),
            )
            result = evaluators.EVALUATOR_BY_TARGET[target_name](
                {"outputs": actual},
                {"inputs": case["inputs"], "outputs": case["outputs"]},
            )
        except Exception as exc:  # pragma: no cover - surfaced as a failed case
            result = {
                "key": "runner_exception",
                "score": 0.0,
                "comment": f"{type(exc).__name__}: {exc}",
            }

        passed = result["score"] == 1.0
        if passed:
            passed_by_category[category] += 1
        else:
            failures.append({"id": case_id, "category": category, "result": result})
        if verbose:
            status = "PASS" if passed else "FAIL"
            line = f"[{status}] {case_id} ({category})"
            if not passed:
                line += f" — {result['comment']}"
            print(line)

    if verbose:
        print("\nSummary:")
        for category in sorted(totals):
            print(
                f"  {category}: {passed_by_category[category]}/{totals[category]} passed"
            )
        print(
            f"  TOTAL: {len(cases) - len(failures)}/{len(cases)} passed"
        )

    return failures


def example_payload(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "inputs": {
            **case["inputs"],
            "_target": case["metadata"]["target"],
            "_mock": case.get("mock", {}),
        },
        "outputs": case["outputs"],
        "metadata": {
            **case["metadata"],
            "case_id": case["id"],
            "description": case.get("description", ""),
        },
    }


def push_dataset(
    client: Any,
    cases: list[dict[str, Any]],
    dataset_name: str,
) -> tuple[Any, int, int, int]:
    if client.has_dataset(dataset_name=dataset_name):
        dataset = client.read_dataset(dataset_name=dataset_name)
    else:
        dataset = client.create_dataset(
            dataset_name=dataset_name,
            description=(
                "Clinic assistant evaluation cases: input/output guardrails, "
                "tool and prompt contracts, HITL approvals, API safety."
            ),
        )

    existing_by_case_id: dict[str, Any] = {}
    duplicate_ids: list[Any] = []
    for example in client.list_examples(dataset_id=dataset.id):
        metadata = getattr(example, "metadata", None) or {}
        case_id = metadata.get("case_id")
        if not case_id:
            continue
        if case_id in existing_by_case_id:
            duplicate_ids.append(example.id)
        else:
            existing_by_case_id[case_id] = example

    desired_ids = {case["id"] for case in cases}
    stale_ids = [
        example.id
        for case_id, example in existing_by_case_id.items()
        if case_id not in desired_ids
    ]
    stale_ids.extend(duplicate_ids)

    to_create: list[dict[str, Any]] = []
    updated = 0
    for case in cases:
        payload = example_payload(case)
        existing = existing_by_case_id.get(case["id"])
        if existing is None:
            to_create.append(payload)
            continue
        existing_inputs = getattr(existing, "inputs", None)
        existing_outputs = getattr(existing, "outputs", None)
        existing_metadata = getattr(existing, "metadata", None) or {}
        # LangSmith adds server-managed keys such as dataset_split, so only
        # compare the metadata fields owned by the eval cases.
        metadata_changed = any(
            existing_metadata.get(key) != value
            for key, value in payload["metadata"].items()
        )
        if (
            existing_inputs != payload["inputs"]
            or existing_outputs != payload["outputs"]
            or metadata_changed
        ):
            client.update_example(example_id=existing.id, **payload)
            updated += 1

    if to_create:
        client.create_examples(dataset_id=dataset.id, examples=to_create)
    if stale_ids:
        client.delete_examples(example_ids=stale_ids)

    return dataset, len(to_create), updated, len(stale_ids)


def langsmith_target(inputs: dict[str, Any]) -> dict[str, Any]:
    payload = dict(inputs)
    target_name = payload.pop("_target")
    mock = payload.pop("_mock", {})
    return targets.TARGETS[target_name](payload, mock)


def _score(result: Any) -> Any:
    if isinstance(result, dict):
        return result.get("score")
    return getattr(result, "score", None)


def _case_id(row: dict[str, Any]) -> str:
    example = row.get("example")
    metadata = getattr(example, "metadata", None)
    if metadata is None and isinstance(example, dict):
        metadata = example.get("metadata")
    if isinstance(metadata, dict) and metadata.get("case_id"):
        return metadata["case_id"]
    example_id = getattr(example, "id", None)
    if example_id is None and isinstance(example, dict):
        example_id = example.get("id")
    return str(example_id)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cases",
        type=Path,
        default=DEFAULT_CASES,
        help=f"Path to the JSONL eval cases (default: {DEFAULT_CASES})",
    )
    parser.add_argument(
        "--push",
        action="store_true",
        help="Upload cases to the LangSmith dataset.",
    )
    parser.add_argument(
        "--langsmith",
        action="store_true",
        help="Run the suite through LangSmith Client.evaluate.",
    )
    parser.add_argument(
        "--dataset-name",
        default=DEFAULT_DATASET_NAME,
        help=f"LangSmith dataset name (default: {DEFAULT_DATASET_NAME})",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress per-case PASS/FAIL output.",
    )
    args = parser.parse_args(argv)

    cases = load_cases(args.cases)
    validate_cases(cases)

    failures = run_local(cases, verbose=not args.quiet)
    if failures:
        return 1

    if not args.push and not args.langsmith:
        return 0

    from langsmith import Client

    client = Client()
    if args.push:
        dataset, added, updated, deleted = push_dataset(
            client, cases, args.dataset_name
        )
        print(
            f"LangSmith dataset '{dataset.name}': added {added}, "
            f"updated {updated}, deleted {deleted} "
            f"({len(cases)} total cases)."
        )

    if args.langsmith:
        if not client.has_dataset(dataset_name=args.dataset_name):
            print(
                f"LangSmith dataset '{args.dataset_name}' does not exist. "
                "Run with --push first.",
                file=sys.stderr,
            )
            return 1
        experiment = client.evaluate(
            langsmith_target,
            data=args.dataset_name,
            evaluators=evaluators.ALL_EVALUATORS,
            experiment_prefix="clinic-assistant-offline-evals",
            max_concurrency=0,
        )
        print(f"LangSmith experiment: {experiment.url or experiment.experiment_name}")

        failures: list[str] = []
        total_runs = 0
        for row in experiment:
            total_runs += 1
            evaluation_results = row.get("evaluation_results", {})
            if isinstance(evaluation_results, dict):
                results = evaluation_results.get("results", [])
            else:
                results = getattr(evaluation_results, "results", [])
            for result in results:
                score = _score(result)
                if score is None or score < 1.0:
                    key = (
                        result.get("key")
                        if isinstance(result, dict)
                        else getattr(result, "key", None)
                    )
                    failures.append(f"{_case_id(row)}: {key} score={score}")

        if failures:
            print(
                f"LangSmith eval failed: {len(failures)} failing result(s) "
                f"across {total_runs} run(s).",
                file=sys.stderr,
            )
            for failure in failures:
                print(f"  {failure}", file=sys.stderr)
            return 1
        print(f"LangSmith eval passed: {total_runs} run(s), all scores 1.0.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
