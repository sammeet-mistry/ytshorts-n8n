import unittest
from datetime import datetime, date, timezone
from types import SimpleNamespace

from app.news.scripts_routes import editorial_eligibility


class ScriptEditorialEligibilityTests(unittest.TestCase):
    def make_story(self, state):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        article = SimpleNamespace(
            id=1,
            title="A current public-interest news development",
            state=state,
            ai_state=None,
            city=None,
            summary="A current development reported by the source.",
            url="https://example.com/story",
            event_description="",
            duplicate_of_id=None,
            event_date=date.today(),
            meaningful_update="unknown",
            latest_update_at=now,
            published_at=now,
            source="Example News",
            verification_status="needs_more_evidence",
            verification_notes=None,
            corroborating_sources=None,
        )
        return SimpleNamespace(article=article)

    def test_unknown_location_is_not_a_script_preflight_failure(self):
        problems = editorial_eligibility([self.make_story(None)])
        self.assertFalse(any("state" in problem.casefold() for problem in problems))

    def test_repeated_state_is_not_a_script_preflight_failure(self):
        stories = [self.make_story("Maharashtra") for _ in range(2)]
        stories[1].article.id = 2
        problems = editorial_eligibility(stories)
        self.assertFalse(any("duplicate state" in problem.casefold() for problem in problems))


if __name__ == "__main__":
    unittest.main()
