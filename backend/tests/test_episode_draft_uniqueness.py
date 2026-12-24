import unittest
from datetime import date

from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.news.models import Episode, NewsArticle
from app.news.selection_routes import create_episode_draft


class EpisodeDraftUniquenessTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        # Match the legacy/local SQLite schema that raised the reported error.
        with self.engine.begin() as connection:
            connection.execute(text(
                "CREATE UNIQUE INDEX uq_episodes_edition_date "
                "ON episodes (edition_date)"
            ))
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db = self.Session()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def add_article(self, title, url, fingerprint):
        article = NewsArticle(
            title=title,
            url=url,
            extraction_status="completed",
            event_fingerprint=fingerprint,
        )
        self.db.add(article)
        self.db.commit()
        return article

    def test_second_draft_for_same_date_updates_existing_draft(self):
        first = self.add_article(
            "First story", "https://example.com/first", "event-first"
        )
        second = self.add_article(
            "Second story", "https://example.com/second", "event-second"
        )

        first_result = create_episode_draft([first.id], self.db)
        first_episode_id = first_result["episode"]["id"]

        second_result = create_episode_draft([second.id], self.db)
        self.assertEqual(second_result["episode"]["id"], first_episode_id)
        self.assertEqual(second_result["episode"]["edition_date"], date.today().isoformat())
        self.assertEqual(
            [item["article"]["id"] for item in second_result["episode"]["stories"]],
            [second.id],
        )
        self.assertEqual(self.db.query(Episode).count(), 1)

    def test_approved_daily_episode_is_not_overwritten(self):
        article = self.add_article(
            "First story", "https://example.com/first", "event-first"
        )
        self.db.add(Episode(
            edition_date=date.today(),
            title="Publicnewsbrief.com",
            status="ready",
        ))
        self.db.commit()

        with self.assertRaises(HTTPException) as raised:
            create_episode_draft([article.id], self.db)

        self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(self.db.query(Episode).count(), 1)


if __name__ == "__main__":
    unittest.main()
