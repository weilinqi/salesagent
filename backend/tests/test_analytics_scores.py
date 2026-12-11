"""画像评分规则测试：维度折算、1-10 换算、最强项/待提升文案。"""

import unittest

from app.services.analytics import scores


class ConversionTests(unittest.TestCase):
    def test_report_scale_is_converted_before_ability_bonuses(self):
        self.assertEqual(scores.report_percentages(5, 5, 6, 5), (50, 50, 60, 50))
        self.assertEqual(scores.report_percentages(5, 80, 60, 0), (5, 80, 60, 0))
        self.assertEqual(scores.report_percentages(0, 0, 0, 0), (0, 0, 0, 0))

    def test_zero_becomes_one(self):
        self.assertEqual(scores.to_ten(0), 1)

    def test_hundred_becomes_ten(self):
        self.assertEqual(scores.to_ten(100), 10)

    def test_midpoint_rounds(self):
        self.assertEqual(scores.to_ten(75), 8)
        self.assertEqual(scores.to_ten(74), 7)

    def test_out_of_range_is_clamped(self):
        self.assertEqual(scores.to_ten(180), 10)
        self.assertEqual(scores.to_ten(-20), 1)


class ComputeTests(unittest.TestCase):
    def test_returns_all_dimensions(self):
        result = scores.compute_scores(situation=60, problem=60, implication=60, need_payoff=60)
        self.assertEqual(set(result), set(scores.DIMENSION_KEYS))

    def test_trial_agreement_boosts_closing(self):
        base = scores.compute_scores(situation=50, problem=50, implication=50, need_payoff=50)
        boosted = scores.compute_scores(
            situation=50, problem=50, implication=50, need_payoff=50, trial_agreed=True,
        )
        self.assertGreater(boosted["closing"], base["closing"])

    def test_coverage_moves_discovery_toward_coverage(self):
        base = scores.compute_scores(situation=40, problem=40)
        covered = scores.compute_scores(situation=40, problem=40, coverage_pct=100)
        self.assertGreater(covered["discovery"], base["discovery"])

    def test_scores_are_clamped(self):
        result = scores.compute_scores(
            situation=100, problem=100, implication=100, need_payoff=100,
            course_introduced=True, trial_agreed=True, deal_result="won",
        )
        for value in result.values():
            self.assertLessEqual(value, 100)
            self.assertGreaterEqual(value, 0)


class ExtremesTests(unittest.TestCase):
    def test_picks_highest_and_lowest(self):
        strongest, weakest = scores.pick_extremes({
            "opening": 80, "discovery": 30, "presentation": 50,
            "objection": 60, "closing": 20, "rapport": 70,
        })
        self.assertEqual(strongest, "opening")
        self.assertEqual(weakest, "closing")

    def test_all_zero_falls_back(self):
        strongest, weakest = scores.pick_extremes({key: 0 for key in scores.DIMENSION_KEYS})
        self.assertIn(strongest, scores.DIMENSION_KEYS)
        self.assertIn(weakest, scores.DIMENSION_KEYS)

    def test_descriptions_are_specific(self):
        text = scores.describe("closing", 20, strength=False)
        self.assertIn("推进", text)
        text2 = scores.describe("opening", 90, strength=True)
        self.assertIn("开场", text2)


if __name__ == "__main__":
    unittest.main()
