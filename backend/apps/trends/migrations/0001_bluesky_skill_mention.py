from django.db import migrations


SQL = """
CREATE TABLE IF NOT EXISTS bluesky_skill_mention (
    skill_id bigint NOT NULL REFERENCES skill(id),
    window_size text NOT NULL CHECK (window_size IN ('1m', '1h', '24h')),
    window_start timestamptz NOT NULL,
    mention_count bigint NOT NULL CHECK (mention_count >= 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (skill_id, window_size, window_start)
)
"""


class Migration(migrations.Migration):
    dependencies = [
        ("profiles", "0001_initial"),
    ]

    operations = [migrations.RunSQL(SQL, "DROP TABLE IF EXISTS bluesky_skill_mention")]
