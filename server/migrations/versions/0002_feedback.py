"""Отзывы пользователей: оценка 1–5 и текст. Собираются в боте и на сайте, сводка — на странице /stats."""

from alembic import op

revision = "0002_feedback"
down_revision = "0001_init"

UPGRADE = """
CREATE TABLE feedback (
    id         bigserial PRIMARY KEY,
    user_id    bigint REFERENCES users(id) ON DELETE SET NULL,
    rating     smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
    text       text NOT NULL DEFAULT '' CHECK (length(text) <= 1000),
    source     text NOT NULL CHECK (source IN ('app', 'site', 'bot', 'operator')),
    created_at timestamptz NOT NULL DEFAULT now()
);
"""

DOWNGRADE = "DROP TABLE feedback;"


def upgrade():
    op.execute(UPGRADE)


def downgrade():
    op.execute(DOWNGRADE)
