"""add_new_tables_and_columns

Revision ID: 4c1b89d58bb1
Revises: 8ca400740307
Create Date: 2026-05-07 16:53:08.743666

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4c1b89d58bb1'
down_revision: Union[str, None] = '8ca400740307'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Table oil_prices
    op.create_table(
        'oil_prices',
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('brent_usd', sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column('wti_usd', sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column('nat_gas_usd', sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column('gold_usd', sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column('source', sa.String(length=50), server_default='openbb_yfinance', nullable=True),
        sa.Column('collected_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.PrimaryKeyConstraint('date')
    )
    op.execute("SELECT create_hypertable('oil_prices', 'date', if_not_exists => TRUE);")

    # 2. Table market_sentiment
    op.create_table(
        'market_sentiment',
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('vix', sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column('vix_change', sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column('em_spread_bps', sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column('source', sa.String(length=50), nullable=True),
        sa.Column('collected_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.PrimaryKeyConstraint('date')
    )
    op.execute("SELECT create_hypertable('market_sentiment', 'date', if_not_exists => TRUE);")

    # 3. Table central_bank_rates
    op.create_table(
        'central_bank_rates',
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('country_iso3', sa.CHAR(length=3), nullable=False),
        sa.Column('rate_type', sa.String(length=30), nullable=False),
        sa.Column('rate_value', sa.Numeric(precision=8, scale=4), nullable=False),
        sa.Column('decision_type', sa.String(length=10), nullable=True),
        sa.Column('source', sa.String(length=50), nullable=True),
        sa.Column('collected_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.PrimaryKeyConstraint('date', 'country_iso3', 'rate_type')
    )
    op.execute("SELECT create_hypertable('central_bank_rates', 'date', if_not_exists => TRUE);")

    # 4. Table market_events
    op.create_table(
        'market_events',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('event_date', sa.Date(), nullable=False),
        sa.Column('country_iso3', sa.CHAR(length=3), nullable=False),
        sa.Column('event_type', sa.String(length=50), nullable=False),
        sa.Column('severity', sa.SmallInteger(), nullable=True),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('affected_symbols', sa.String(length=500), nullable=True),
        sa.Column('impact_forex', sa.Boolean(), server_default='false', nullable=True),
        sa.Column('impact_equity', sa.Boolean(), server_default='false', nullable=True),
        sa.Column('source_url', sa.Text(), nullable=True),
        sa.Column('auto_detected', sa.Boolean(), server_default='false', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_market_events_country', 'market_events', ['country_iso3', 'event_date'], unique=False)

    # 5. Table backfill_status
    op.create_table(
        'backfill_status',
        sa.Column('ticker', sa.String(length=50), nullable=False),
        sa.Column('exchange', sa.String(length=20), nullable=False),
        sa.Column('source', sa.String(length=50), nullable=False),
        sa.Column('from_date', sa.Date(), nullable=True),
        sa.Column('to_date', sa.Date(), nullable=True),
        sa.Column('records_count', sa.Integer(), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.PrimaryKeyConstraint('ticker', 'exchange', 'source')
    )

    # 6. Table wb_publication_log
    op.create_table(
        'wb_publication_log',
        sa.Column('indicator_code', sa.String(length=50), nullable=False),
        sa.Column('country_iso3', sa.CHAR(length=3), nullable=False),
        sa.Column('data_year', sa.SmallInteger(), nullable=False),
        sa.Column('first_seen_date', sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint('indicator_code', 'country_iso3', 'data_year')
    )

    # 7. Add columns to macro_indicators
    # On utilise batch_alter_table pour plus de sécurité si on était sur SQLite, 
    # mais sur Postgres add_column est fine.
    op.add_column('macro_indicators', sa.Column('yoy_change', sa.Numeric(precision=12, scale=6), nullable=True))
    op.add_column('macro_indicators', sa.Column('mom_change', sa.Numeric(precision=12, scale=6), nullable=True))


def downgrade() -> None:
    op.drop_column('macro_indicators', 'mom_change')
    op.drop_column('macro_indicators', 'yoy_change')
    op.drop_table('wb_publication_log')
    op.drop_table('backfill_status')
    op.drop_index('idx_market_events_country', table_name='market_events')
    op.drop_table('market_events')
    op.drop_table('central_bank_rates')
    op.drop_table('market_sentiment')
    op.drop_table('oil_prices')
