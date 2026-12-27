import unittest

from app.eligibility import evaluate_eligibility


class EligibilityTests(unittest.TestCase):
    def test_includes_exact_minimum_cgpa(self) -> None:
        eligible, note = evaluate_eligibility(
            batch=2027, cgpa=7.0, min_cgpa=7.0, eligible_batches=[2027]
        )

        self.assertTrue(eligible)
        self.assertIsNone(note)

    def test_rejects_batch_before_checking_cgpa(self) -> None:
        eligible, note = evaluate_eligibility(
            batch=2028, cgpa=9.5, min_cgpa=7.0, eligible_batches=[2027]
        )

        self.assertFalse(eligible)
        self.assertIn("2027", note)

    def test_empty_batch_list_is_open_to_all_batches(self) -> None:
        eligible, note = evaluate_eligibility(
            batch=2028, cgpa=6.4, min_cgpa=6.5, eligible_batches=[]
        )

        self.assertFalse(eligible)
        self.assertIn("Minimum CGPA", note)
