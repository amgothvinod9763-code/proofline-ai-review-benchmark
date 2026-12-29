import unittest

from scoring import EvaluationError, evaluate


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.document = {
            "expected_findings": {"01": ["cursor-order", "cursor-tie-breaker"]},
            "runs": [{
                "provider": "reviewer-a",
                "case": "01",
                "run_id": "attempt-1",
                "status": "completed",
                "findings": [
                    {"id": "c1", "assessment": "matched", "expected_id": "cursor-order",
                     "rationale": "The query sorts by scheduled_at but cursor filtering uses id."},
                    {"id": "c2", "assessment": "false_positive", "rationale": "The claimed null crash is not reachable."},
                    {"id": "c3", "assessment": "duplicate", "rationale": "Repeats the first finding without a distinct defect."},
                    {"id": "c4", "assessment": "valid_unexpected", "rationale": "A separately reproduced CSV regression."},
                    {"id": "c5", "assessment": "needs_context", "rationale": "Impact depends on an unavailable production constraint."},
                ],
            }],
        }

    def test_scores_findings_and_keeps_unresolved_separate(self):
        result = evaluate(self.document)
        run = result["runs"][0]
        self.assertEqual(run["matched"], 1)
        self.assertEqual(run["missed"], 1)
        self.assertEqual(run["false_positives"], 1)
        self.assertEqual(run["duplicates"], 1)
        self.assertEqual(run["valid_unexpected"], 1)
        self.assertEqual(run["needs_context"], 1)
        self.assertEqual(run["precision"], 0.5)
        self.assertEqual(run["recall"], 0.5)
        self.assertEqual(run["f1"], 0.5)

    def test_second_match_for_same_expected_issue_is_counted_as_duplicate(self):
        self.document["runs"][0]["findings"].append({
            "id": "c6", "assessment": "matched", "expected_id": "cursor-order",
            "rationale": "Same expected defect reported again.",
        })
        result = evaluate(self.document)["runs"][0]
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["duplicates"], 2)

    def test_incomplete_runs_are_not_given_quality_scores(self):
        self.document["runs"] = [{
            "provider": "reviewer-b", "case": "01", "run_id": "attempt-1",
            "status": "quota", "findings": [],
        }]
        result = evaluate(self.document)
        self.assertIsNone(result["runs"][0]["precision"])
        self.assertEqual(result["providers"][0]["quota"], 1)
        self.assertEqual(result["providers"][0]["completed"], 0)

    def test_repeated_runs_remain_separate_observations(self):
        repeated = dict(self.document["runs"][0], run_id="attempt-2")
        self.document["runs"].append(repeated)
        result = evaluate(self.document)
        self.assertEqual(result["providers"][0]["attempts"], 2)
        self.assertEqual(result["providers"][0]["completed"], 2)
        self.assertEqual(result["providers"][0]["expected"], 4)

    def test_rejects_unknown_expected_finding(self):
        self.document["runs"][0]["findings"][0]["expected_id"] = "not-in-answer-key"
        with self.assertRaises(EvaluationError):
            evaluate(self.document)

    def test_rejects_findings_on_failed_attempt(self):
        self.document["runs"][0]["status"] = "error"
        with self.assertRaises(EvaluationError):
            evaluate(self.document)

    def test_rejects_duplicate_run_identity(self):
        self.document["runs"].append(dict(self.document["runs"][0]))
        with self.assertRaises(EvaluationError):
            evaluate(self.document)

    def test_empty_expected_set_has_no_recall(self):
        self.document["expected_findings"]["01"] = []
        self.document["runs"][0]["findings"] = [{
            "id": "c1", "assessment": "valid_unexpected",
            "rationale": "Confirmed issue outside the predeclared answer key.",
        }]
        result = evaluate(self.document)["runs"][0]
        self.assertIsNone(result["recall"])
        self.assertIsNone(result["f1"])


if __name__ == "__main__":
    unittest.main()
