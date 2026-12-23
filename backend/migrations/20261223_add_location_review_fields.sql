-- PostgreSQL migration: add auditable geographical classification fields.
ALTER TABLE news_articles
    ADD COLUMN IF NOT EXISTS geo_scope VARCHAR(30) NOT NULL DEFAULT 'unknown',
    ADD COLUMN IF NOT EXISTS detected_states TEXT,
    ADD COLUMN IF NOT EXISTS ai_state VARCHAR(100),
    ADD COLUMN IF NOT EXISTS location_status VARCHAR(30) NOT NULL DEFAULT 'pending',
    ADD COLUMN IF NOT EXISTS location_source VARCHAR(30),
    ADD COLUMN IF NOT EXISTS location_reviewed_at TIMESTAMP,
    ADD COLUMN IF NOT EXISTS location_review_note TEXT;

UPDATE news_articles
SET ai_state = state
WHERE ai_state IS NULL AND state IS NOT NULL;

UPDATE news_articles
SET geo_scope = CASE WHEN state IS NOT NULL THEN 'state' ELSE 'unknown' END
WHERE geo_scope = 'unknown';

UPDATE news_articles
SET detected_states = CASE
    WHEN state IS NOT NULL THEN json_build_array(state)::text
    ELSE '[]'
END
WHERE detected_states IS NULL;

UPDATE news_articles
SET location_status = CASE
    WHEN state IS NOT NULL AND extraction_status = 'completed' THEN 'ai_classified'
    WHEN extraction_status = 'completed' THEN 'needs_review'
    ELSE 'pending'
END
WHERE location_status = 'pending';
