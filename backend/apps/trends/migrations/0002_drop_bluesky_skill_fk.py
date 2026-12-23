from django.db import migrations

SQL = """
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
"""


class Migration(migrations.Migration):
    dependencies = [("trends", "0001_bluesky_skill_mention")]

    operations = [migrations.RunSQL(SQL, reverse_sql=migrations.RunSQL.noop)]
