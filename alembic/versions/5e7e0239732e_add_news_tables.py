"""add_news_tables

Revision ID: 5e7e0239732e
Revises: fee6e1041f94
Create Date: 2026-05-09 22:42:01.670042

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5e7e0239732e'
down_revision: Union[str, None] = 'fee6e1041f94'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. news_articles
    op.create_table(
        'news_articles',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('source_name', sa.String(length=100), nullable=False),
        sa.Column('source_tier', sa.String(length=30), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('content_snippet', sa.String(length=800), nullable=True),
        sa.Column('url', sa.Text(), nullable=False),
        sa.Column('language', sa.String(length=5), server_default='en', nullable=True),
        sa.Column('relevance_score', sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column('sentiment_score', sa.Numeric(precision=5, scale=3), nullable=True),
        sa.Column('sentiment_label', sa.String(length=10), nullable=True),
        sa.Column('symbols_mentioned', sa.Text(), nullable=True),
        sa.Column('exchanges_mentioned', sa.Text(), nullable=True),
        sa.Column('countries_mentioned', sa.Text(), nullable=True),
        sa.Column('topics', sa.Text(), nullable=True),
        sa.Column('newsdata_ai_tag', sa.Text(), nullable=True),
        sa.Column('newsdata_sentiment', sa.String(length=10), nullable=True),
        sa.Column('collector_version', sa.String(length=20), server_default='1.0', nullable=True),
        sa.Column('collected_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()'), nullable=True),
        sa.Column('triggered_event_id', sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(['triggered_event_id'], ['market_events.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', 'published_at'), # Needed for TimescaleDB if not just id
        sa.UniqueConstraint('url', 'published_at')
    )

    # 2. news_sentiment_daily
    op.create_table(
        'news_sentiment_daily',
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('symbol', sa.String(length=50), nullable=False),
        sa.Column('article_count', sa.Integer(), server_default='0', nullable=True),
        sa.Column('avg_sentiment', sa.Numeric(precision=5, scale=3), nullable=True),
        sa.Column('positive_count', sa.Integer(), server_default='0', nullable=True),
        sa.Column('negative_count', sa.Integer(), server_default='0', nullable=True),
        sa.Column('neutral_count', sa.Integer(), server_default='0', nullable=True),
        sa.Column('max_relevance', sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column('dominant_topic', sa.String(length=50), nullable=True),
        sa.Column('computed_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()'), nullable=True),
        sa.PrimaryKeyConstraint('date', 'symbol')
    )

    # 3. news_api_usage_log
    op.create_table(
        'news_api_usage_log',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('log_date', sa.Date(), server_default=sa.text('CURRENT_DATE'), nullable=False),
        sa.Column('source', sa.String(length=50), nullable=False),
        sa.Column('endpoint', sa.String(length=100), nullable=True),
        sa.Column('credits_used', sa.Integer(), server_default='1', nullable=True),
        sa.Column('articles_fetched', sa.Integer(), server_default='0', nullable=True),
        sa.Column('query_params', sa.Text(), nullable=True),
        sa.Column('status_code', sa.Integer(), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('requested_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()'), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )

    # 4. TimescaleDB Hypertable
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
                PERFORM create_hypertable('news_articles', 'published_at', if_not_exists => TRUE);
            END IF;
        END $$;
    """)

    # 5. Indexes
    op.create_index('idx_news_pub_date', 'news_articles', [sa.text('published_at DESC')])
    op.create_index('idx_news_relevance', 'news_articles', ['relevance_score'], postgresql_where=sa.text('relevance_score >= 0.5'))
    op.create_index('idx_news_source_tier', 'news_articles', ['source_tier', sa.text('published_at DESC')])
    op.create_index('idx_api_usage_date', 'news_api_usage_log', ['log_date', 'source'])

    # GIN index
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE INDEX IF NOT EXISTS idx_news_symbols_trgm ON news_articles USING gin(symbols_mentioned gin_trgm_ops) WHERE symbols_mentioned IS NOT NULL")

    # 6. View
    op.execute("""
        CREATE OR REPLACE VIEW news_api_credits_today AS
        SELECT
            source,
            SUM(credits_used) as credits_consumed,
            200 - SUM(credits_used) as credits_remaining,
            SUM(articles_fetched) as total_articles,
            COUNT(*) as request_count
        FROM news_api_usage_log
        WHERE log_date = CURRENT_DATE
          AND source LIKE 'newsdata%'
        GROUP BY source;
    """)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS news_api_credits_today")
    op.drop_table('news_api_usage_log')
    op.drop_table('news_sentiment_daily')
    op.drop_table('news_articles')
