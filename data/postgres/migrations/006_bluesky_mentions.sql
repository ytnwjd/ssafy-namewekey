BEGIN;

-- skill.id의 실제 타입에 맞춰 외래 키를 생성한다.
DO $$
DECLARE
    skill_type text;
BEGIN
    SELECT format_type(atttypid, atttypmod)
      INTO STRICT skill_type
      FROM pg_attribute
     WHERE attrelid = 'skill'::regclass
       AND attname = 'id'
       AND NOT attisdropped;

    EXECUTE format(
        'CREATE TABLE IF NOT EXISTS bluesky_skill_mention (
            skill_id %s NOT NULL,
            window_size text NOT NULL
                CHECK (window_size IN (''1m'', ''1h'', ''24h'')),
            window_start timestamptz NOT NULL,
            mention_count bigint NOT NULL CHECK (mention_count >= 0),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (skill_id, window_size, window_start)
        )', skill_type
    );
END $$;

COMMIT;

-- The external aggregate must not block Django flush.
DO $$
DECLARE
    fk record;
BEGIN
    FOR fk IN
        SELECT c.conname, c.conrelid::regclass AS relation
          FROM pg_constraint c
         WHERE c.contype = 'f'
           AND c.conrelid = to_regclass('bluesky_skill_mention')
           AND c.confrelid = to_regclass('skill')
           AND c.conkey = ARRAY[
               (SELECT attnum FROM pg_attribute
                 WHERE attrelid = c.conrelid
                   AND attname = 'skill_id' AND NOT attisdropped)
           ]
           AND c.confkey = ARRAY[
               (SELECT attnum FROM pg_attribute
                 WHERE attrelid = c.confrelid
                   AND attname = 'id' AND NOT attisdropped)
           ]
    LOOP
        EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', fk.relation, fk.conname);
    END LOOP;
END;
$$;
