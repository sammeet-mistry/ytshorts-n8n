import unittest
from types import SimpleNamespace

from app.news.scoring import validate_score
from app.news.verification import check_basic_credibility


class ScoringValidationTests(unittest.TestCase):
    def test_total_is_calculated_from_component_scores(self):
        result = validate_score({
            "public_impact_score": 25,
            "significance_score": 20,
            "recency_score": 18,
            "source_reliability_score": 19,
            "audience_interest_score": 14,
            "importance_score": 1,
            "scoring_reason": "Strong public impact.",
        }, 0)
        self.assertEqual(result["importance_score"], 96)

    def test_boolean_is_not_accepted_as_a_score(self):
        result = {
            "public_impact_score": True,
            "significance_score": 20,
            "recency_score": 18,
            "source_reliability_score": 19,
            "audience_interest_score": 14,
        }
        with self.assertRaises(ValueError):
            validate_score(result, 0)

    def test_component_score_cannot_exceed_its_weight(self):
        result = {
            "public_impact_score": 26,
            "significance_score": 20,
            "recency_score": 18,
            "source_reliability_score": 19,
            "audience_interest_score": 14,
        }
        with self.assertRaises(ValueError):
            validate_score(result, 0)


class CredibilityCheckTests(unittest.TestCase):
    def make_article(self, reliability):
        return SimpleNamespace(
            source_reliability_score=reliability,
            url="https://example.com/news/story",
            title="A reported public-interest development",
        )

    def test_reliability_threshold_is_inclusive(self):
        passed, _ = check_basic_credibility(self.make_article(12))
        self.assertTrue(passed)

    def test_below_threshold_is_not_verified(self):
        passed, reason = check_basic_credibility(self.make_article(11))
        self.assertFalse(passed)
        self.assertIn("below the minimum", reason)


if __name__ == "__main__":
    unittest.main()
