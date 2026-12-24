import unittest
from datetime import date

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.database_migrations import migrate_episode_date_uniqueness
from app.news.models import Episode, EpisodeStory, NewsArticle, StoryScript
from app.news.selection_routes import create_episode_draft


class EpisodeDateMigrationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db = self.Session()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def add_article(self, title, slug, fingerprint):
        article = NewsArticle(
            title=title,
            url=f"https://example.com/{slug}",
            extraction_status="completed",
            event_fingerprint=fingerprint,
        )
        self.db.add(article)
        self.db.commit()
        return article

    def add_legacy_unique_constraint(self):
        with self.engine.begin() as connection:
            connection.execute(text(
                "CREATE UNIQUE INDEX uq_episodes_edition_date "
                "ON episodes (edition_date)"
            ))

    def test_migration_preserves_approved_episode_and_scripts_and_allows_second(self):
        existing_article = self.add_article(
            "Previously approved story", "approved", "event-approved"
        )
        new_article = self.add_article(
            "New episode story", "new", "event-new"
        )
        existing = Episode(
            edition_date=date.today(),
            title="Previously approved edition",
            status="ready",
        )
        self.db.add(existing)
        self.db.flush()
        existing_id = existing.id
        self.db.add(EpisodeStory(
            episode_id=existing_id,
            article_id=existing_article.id,
            position=1,
        ))
        script = StoryScript(
            episode_id=existing_id,
            article_id=existing_article.id,
            script_text="Existing approved script",
            status="approved",
        )
        self.db.add(script)
        self.db.commit()
        script_id = script.id

        self.add_legacy_unique_constraint()
        # Release the in-memory SQLite connection before the migration opens
        # its own connection to rebuild the table.
        self.db.close()
        self.assertTrue(migrate_episode_date_uniqueness(self.engine))
        self.assertFalse(migrate_episode_date_uniqueness(self.engine))
        self.db = self.Session()

        result = create_episode_draft([new_article.id], self.db)
        self.assertNotEqual(result["episode"]["id"], existing_id)
        self.assertEqual(result["episode"]["edition_date"], date.today().isoformat())
        self.assertEqual(self.db.query(Episode).count(), 2)

        preserved = self.db.query(Episode).filter(Episode.id == existing_id).one()
        preserved_script = self.db.query(StoryScript).filter(
            StoryScript.id == script_id
        ).one()
        self.assertEqual(preserved.status, "ready")
        self.assertEqual(preserved.stories[0].article_id, existing_article.id)
        self.assertEqual(preserved_script.script_text, "Existing approved script")

    def test_multiple_new_episodes_can_share_the_same_date(self):
        first_article = self.add_article("First", "first", "event-first")
        second_article = self.add_article("Second", "second", "event-second")

        first = create_episode_draft([first_article.id], self.db)
        second = create_episode_draft([second_article.id], self.db)

        self.assertNotEqual(first["episode"]["id"], second["episode"]["id"])
        self.assertEqual(first["episode"]["edition_date"], second["episode"]["edition_date"])
        self.assertEqual(self.db.query(Episode).count(), 2)


if __name__ == "__main__":
    unittest.main()
