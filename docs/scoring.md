# Adjudicated scoring format

The benchmark must score claims that can be checked, not guess correctness from a reviewer's wording. A human evaluator assigns each finding one assessment and records a rationale. Keep this file, expected findings, and adjudication notes out of every reviewer's accessible repositories and prompts.

## Input format

Create a JSON file with an expected-finding catalog and one record per actual attempt:

```json
{
  "expected_findings": {
    "01": ["cursor-order", "cursor-tie-breaker"]
  },
  "runs": [
    {
      "provider": "reviewer-name",
      "case": "01",
      "run_id": "attempt-001",
      "status": "completed",
      "findings": [
        {
          "id": "comment-1",
          "assessment": "matched",
          "expected_id": "cursor-order",
          "rationale": "The cursor predicate is inconsistent with the sort order."
        },
        {
          "id": "comment-2",
          "assessment": "false_positive",
          "rationale": "The reported path is prevented by the existing validation."
        }
      ]
    }
  ]
}
```

Every run needs a unique `provider + case + run_id` identity. Finding IDs must be unique within a run. A completed run may have zero findings. Runs ending in `quota`, `error`, or `unattempted` must have an empty findings array.

## Assessments

| Assessment | Meaning | Scoring treatment |
| --- | --- | --- |
| `matched` | Correctly identifies one predeclared expected finding | True positive; counts toward recall |
| `false_positive` | Claim is incorrect or unsupported | False positive |
| `duplicate` | Repeats an issue already identified in the same review | False positive, also counted separately |
| `valid_unexpected` | Independently verified issue not in the expected catalog | True positive for precision; does not change expected-finding recall |
| `needs_context` | Cannot be resolved from the available evidence | Reported separately; excluded from precision and recall |

If two comments map to the same expected ID, only the first receives credit; subsequent matches are counted as duplicates. This prevents multiple comments about one defect from inflating recall.

## Run the evaluator

The evaluator uses only the Python standard library:

```sh
python3 evaluate.py path/to/adjudications.json
python3 evaluate.py path/to/adjudications.json --output scorecard.json
python3 -m unittest discover -s tests -v
```

## Metric definitions and limitations

- **Precision** = (matched + valid unexpected) / (matched + valid unexpected + false positives + duplicates).
- **Recall** = matched expected findings / all expected findings for completed runs.
- **F1** is the harmonic mean when both precision and recall are defined.
- Findings marked `needs_context` are excluded from the precision denominator and reported separately. Reviewers with many unresolved findings should therefore be discussed alongside the raw unresolved count.
- Quota, error, and unattempted runs have no precision/recall score. They remain visible in the provider coverage table.
- Repeated runs are separate observations. Provider-level counts sum observations; do not interpret them as independent cases. Report unique cases and repeats alongside aggregate metrics.
- A zero denominator produces JSON `null`, not a misleading zero score.

This is a transparent human-adjudication layer, not an automated oracle. Preserve the original review comment, evidence, evaluator rationale, and (where practical) a second-reader decision for disputed findings.
