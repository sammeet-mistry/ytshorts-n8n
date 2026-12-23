-- Allow unlimited episodes to share the same edition date.
-- Run once against the PostgreSQL database used by Publicnewsbrief.
DO $$
DECLARE
    constraint_record RECORD;
BEGIN
    FOR constraint_record IN
        SELECT c.conname
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        JOIN unnest(c.conkey) AS key(attnum) ON TRUE
        JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = key.attnum
        WHERE n.nspname = current_schema()
          AND t.relname = 'episodes'
          AND c.contype = 'u'
        GROUP BY c.conname
        HAVING array_agg(a.attname ORDER BY a.attname) = ARRAY['edition_date']::name[]
    LOOP
        EXECUTE format('ALTER TABLE episodes DROP CONSTRAINT %I', constraint_record.conname);
    END LOOP;
END $$;

CREATE INDEX IF NOT EXISTS ix_episodes_edition_date
    ON episodes (edition_date);
