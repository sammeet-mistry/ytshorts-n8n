
from app.news.extraction import extract_article_batch

sample_articles = [
    {
        "title": "Heavy rainfall disrupts transport in Mumbai",
        "source": "Test Source",
        "summary": (
            "Heavy rainfall caused waterlogging and "
            "traffic disruption in several parts of Mumbai, "
            "Maharashtra."
        ),
        "published_at": "2026-12-17"
    },
    {
        "title": "New infrastructure project announced in Bengaluru",
        "source": "Test Source",
        "summary": (
            "The Karnataka government announced a new "
            "urban infrastructure project in Bengaluru."
        ),
        "published_at": "2026-12-17"
    }
]

results = extract_article_batch(sample_articles)
for index, result in enumerate(results, start=1):
    print(f"\nARTICLE {index}")
    print(result)
