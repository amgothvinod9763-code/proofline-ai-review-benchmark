"""Deterministic scoring for human-adjudicated AI code-review findings.

The evaluator deliberately does not infer whether a review comment is correct.
A human records an assessment and rationale; this module validates and aggregates
those decisions without hiding incomplete runs or duplicate findings.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any


STATUSES = {"completed", "quota", "error", "unattempted"}
ASSESSMENTS = {
    "matched",
    "false_positive",
    "duplicate",
    "valid_unexpected",
    "needs_context",
}


class EvaluationError(ValueError):
    """Raised when an evaluation file is malformed or internally inconsistent."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EvaluationError(message)


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def _validate_document(document: Any) -> tuple[dict[str, list[str]], list[dict[str, Any]]]:
    _require(isinstance(document, dict), "top-level JSON value must be an object")
    expected = document.get("expected_findings")
    runs = document.get("runs")
    _require(isinstance(expected, dict), "'expected_findings' must be an object")
    _require(isinstance(runs, list), "'runs' must be an array")

    normalized_expected: dict[str, list[str]] = {}
    for case_id, finding_ids in expected.items():
        _require(isinstance(case_id, str) and case_id.strip(), "case IDs must be non-empty strings")
        _require(isinstance(finding_ids, list), f"expected findings for case {case_id!r} must be an array")
        _require(
            all(isinstance(item, str) and item.strip() for item in finding_ids),
            f"expected finding IDs for case {case_id!r} must be non-empty strings",
        )
        _require(
            len(finding_ids) == len(set(finding_ids)),
            f"expected finding IDs for case {case_id!r} must be unique",
        )
        normalized_expected[case_id] = list(finding_ids)

    seen_run_keys: set[tuple[str, str, str]] = set()
    for index, run in enumerate(runs):
        prefix = f"runs[{index}]"
        _require(isinstance(run, dict), f"{prefix} must be an object")
        for field in ("provider", "case", "run_id", "status"):
            _require(
                isinstance(run.get(field), str) and run[field].strip(),
                f"{prefix}.{field} must be a non-empty string",
            )
        provider, case_id, run_id, status = (
            run["provider"], run["case"], run["run_id"], run["status"]
        )
        _require(status in STATUSES, f"{prefix}.status must be one of {sorted(STATUSES)}")
        _require(case_id in normalized_expected, f"{prefix}.case has no expected-findings entry")
        key = (provider, case_id, run_id)
        _require(key not in seen_run_keys, f"duplicate run identity: {key!r}")
        seen_run_keys.add(key)

        findings = run.get("findings", [])
        _require(isinstance(findings, list), f"{prefix}.findings must be an array")
        _require(
            status == "completed" or not findings,
            f"{prefix} cannot contain findings when status is {status!r}",
        )
        seen_finding_ids: set[str] = set()
        for finding_index, finding in enumerate(findings):
            finding_prefix = f"{prefix}.findings[{finding_index}]"
            _require(isinstance(finding, dict), f"{finding_prefix} must be an object")
            finding_id = finding.get("id")
            assessment = finding.get("assessment")
            rationale = finding.get("rationale")
            _require(
                isinstance(finding_id, str) and finding_id.strip(),
                f"{finding_prefix}.id must be a non-empty string",
            )
            _require(finding_id not in seen_finding_ids, f"{prefix} has duplicate finding id {finding_id!r}")
            seen_finding_ids.add(finding_id)
            _require(assessment in ASSESSMENTS, f"{finding_prefix}.assessment must be one of {sorted(ASSESSMENTS)}")
            _require(
                isinstance(rationale, str) and rationale.strip(),
                f"{finding_prefix}.rationale must explain the adjudication",
            )
            expected_id = finding.get("expected_id")
            if assessment == "matched":
                _require(
                    isinstance(expected_id, str) and expected_id in normalized_expected[case_id],
                    f"{finding_prefix}.expected_id must identify an expected finding for case {case_id}",
                )
            else:
                _require(
                    expected_id is None,
                    f"{finding_prefix}.expected_id is only valid for 'matched' assessments",
                )
    return normalized_expected, runs


def evaluate(document: Any) -> dict[str, Any]:
    """Validate an adjudication document and return run/provider scorecards.

    Precision includes matched and valid-unexpected findings among all resolved
    findings. Explicit duplicates and false positives are incorrect findings.
    'needs_context' is reported separately and excluded from the precision
    denominator. Recall is measured only against the predeclared expected IDs.
    Repeated runs remain separate observations and are never silently deduped.
    """
    expected_by_case, runs = _validate_document(document)
    provider_runs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    run_results: list[dict[str, Any]] = []

    for run in runs:
        expected_ids = set(expected_by_case[run["case"]])
        if run["status"] != "completed":
            result = {
                "provider": run["provider"],
                "case": run["case"],
                "run_id": run["run_id"],
                "status": run["status"],
                "expected": len(expected_ids),
                "matched": 0,
                "missed": None,
                "false_positives": 0,
                "duplicates": 0,
                "valid_unexpected": 0,
                "needs_context": 0,
                "precision": None,
                "recall": None,
                "f1": None,
            }
            run_results.append(result)
            provider_runs[run["provider"]].append(result)
            continue

        matched_ids: set[str] = set()
        false_positives = duplicates = valid_unexpected = needs_context = 0
        for finding in run.get("findings", []):
            assessment = finding["assessment"]
            if assessment == "matched":
                expected_id = finding["expected_id"]
                if expected_id in matched_ids:
                    duplicates += 1
                else:
                    matched_ids.add(expected_id)
            elif assessment == "false_positive":
                false_positives += 1
            elif assessment == "duplicate":
                duplicates += 1
            elif assessment == "valid_unexpected":
                valid_unexpected += 1
            elif assessment == "needs_context":
                needs_context += 1

        missed = len(expected_ids - matched_ids)
        correct = len(matched_ids) + valid_unexpected
        resolved = correct + false_positives + duplicates
        precision = _rate(correct, resolved)
        recall = _rate(len(matched_ids), len(expected_ids))
        f1 = (
            round(2 * precision * recall / (precision + recall), 4)
            if precision is not None and recall is not None and precision + recall
            else (0.0 if precision == 0 or recall == 0 else None)
        )
        result = {
            "provider": run["provider"],
            "case": run["case"],
            "run_id": run["run_id"],
            "status": run["status"],
            "expected": len(expected_ids),
            "matched": len(matched_ids),
            "missed": missed,
            "false_positives": false_positives,
            "duplicates": duplicates,
            "valid_unexpected": valid_unexpected,
            "needs_context": needs_context,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        }
        run_results.append(result)
        provider_runs[run["provider"]].append(result)

    provider_results: list[dict[str, Any]] = []
    for provider, observations in sorted(provider_runs.items()):
        completed = [item for item in observations if item["status"] == "completed"]
        expected_total = sum(item["expected"] for item in completed)
        matched_total = sum(item["matched"] for item in completed)
        unexpected_total = sum(item["valid_unexpected"] for item in completed)
        false_positive_total = sum(item["false_positives"] for item in completed)
        duplicate_total = sum(item["duplicates"] for item in completed)
        resolved_total = matched_total + unexpected_total + false_positive_total + duplicate_total
        precision = _rate(matched_total + unexpected_total, resolved_total)
        recall = _rate(matched_total, expected_total)
        f1 = (
            round(2 * precision * recall / (precision + recall), 4)
            if precision is not None and recall is not None and precision + recall
            else (0.0 if precision == 0 or recall == 0 else None)
        )
        provider_results.append({
            "provider": provider,
            "attempts": len(observations),
            "completed": len(completed),
            "quota": sum(item["status"] == "quota" for item in observations),
            "errors": sum(item["status"] == "error" for item in observations),
            "unattempted": sum(item["status"] == "unattempted" for item in observations),
            "expected": expected_total,
            "matched": matched_total,
            "missed": expected_total - matched_total,
            "false_positives": false_positive_total,
            "duplicates": duplicate_total,
            "valid_unexpected": unexpected_total,
            "needs_context": sum(item["needs_context"] for item in completed),
            "precision": precision,
            "recall": recall,
            "f1": f1,
        })

    return {
        "definitions": {
            "precision": "(matched + valid_unexpected) / (matched + valid_unexpected + false_positives + duplicates)",
            "recall": "matched expected findings / all expected findings in completed runs",
            "needs_context": "excluded from precision and recall; reported separately",
            "incomplete_runs": "quota, error, and unattempted runs have no quality score",
            "repeats": "each run_id is a separate observation; repeats are not deduplicated",
        },
        "runs": run_results,
        "providers": provider_results,
    }
