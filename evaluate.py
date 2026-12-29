"""Evaluate human-adjudicated reviewer findings from a JSON file."""

import argparse
import json
import sys
from pathlib import Path

from scoring import EvaluationError, evaluate


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Score AI code-review findings using explicit human adjudications."
    )
    parser.add_argument("input", type=Path, help="Path to the evaluation JSON document")
    parser.add_argument("--output", type=Path, help="Write the scorecard to this path")
    args = parser.parse_args()

    try:
        document = json.loads(args.input.read_text(encoding="utf-8"))
        result = evaluate(document)
    except (OSError, json.JSONDecodeError, EvaluationError) as exc:
        print(f"evaluation failed: {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
