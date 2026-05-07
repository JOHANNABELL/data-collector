"""001 — Schéma initial complet de la plateforme financière africaine.

Revision ID: 001_initial_schema
Revises: (none)
Create Date: 2026-05-06
"""

from alembic import op
import sqlalchemy as sa

revision = "001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Créer les 14 tables, hypertables TimescaleDB et index."""

    # ─── 1. currencies ───
    op.create_table(
        "currencies",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(10), nullable=False),
        sa.Column("name", sa.String(100), nullable=True),
        sa.Column("country_iso3", sa.String(3), nullable=True),
        sa.Column("is_fiat", sa.Boolean(), server_default=sa.text("true")),
        sa.Column("xof_fixed", sa.Boolean(), server_default=sa.text("false")),
        sa.Column("xof_rate", sa.Numeric(20, 6), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    # ─── 2. countries ───
    op.create_table(
        "countries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("iso3", sa.String(3), nullable=False),
        sa.Column("iso2", sa.String(2), nullable=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("region", sa.String(100), nullable=True),
        sa.Column("income_level", sa.String(50), nullable=True),
        sa.Column("capital_city", sa.String(100), nullable=True),
        sa.Column("currency_code", sa.String(10), sa.ForeignKey("currencies.code"), nullable=True),
        sa.Column("longitude", sa.Numeric(10, 6), nullable=True),
        sa.Column("latitude", sa.Numeric(10, 6), nullable=True),
        sa.Column("wb_region_code", sa.String(10), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("iso3"),
    )

    # ─── 3. exchanges ───
    op.create_table(
        "exchanges",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=True),
        sa.Column("country_iso3", sa.String(3), sa.ForeignKey("countries.iso3"), nullable=True),
        sa.Column("currency_code", sa.String(10), sa.ForeignKey("currencies.code"), nullable=True),
        sa.Column("timezone", sa.String(50), nullable=True),
        sa.Column("open_time", sa.Time(), nullable=True),
        sa.Column("close_time", sa.Time(), nullable=True),
        sa.Column("eodhd_code", sa.String(20), nullable=True),
        sa.Column("fcs_exchange", sa.String(20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    # ─── 4. instruments ───
    op.create_table(
        "instruments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("symbol", sa.String(50), nullable=False),
        sa.Column("exchange_code", sa.String(20), sa.ForeignKey("exchanges.code"), nullable=True),
        sa.Column("isin", sa.String(12), nullable=True),
        sa.Column("name", sa.String(200), nullable=True),
        sa.Column("instrument_type", sa.String(20), nullable=True),
        sa.Column("currency_code", sa.String(10), sa.ForeignKey("currencies.code"), nullable=True),
        sa.Column("country_iso3", sa.String(3), sa.ForeignKey("countries.iso3"), nullable=True),
        sa.Column("sector", sa.String(100), nullable=True),
        sa.Column("industry", sa.String(100), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true")),
        sa.Column("first_trade_date", sa.Date(), nullable=True),
        sa.Column("source", sa.String(50), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("symbol", "exchange_code"),
    )

    # ─── 5. companies ───
    op.create_table(
        "companies",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("instrument_id", sa.Integer(), sa.ForeignKey("instruments.id"), nullable=True),
        sa.Column("symbol", sa.String(50), nullable=False),
        sa.Column("name", sa.String(200), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("ceo", sa.String(200), nullable=True),
        sa.Column("employees", sa.Integer(), nullable=True),
        sa.Column("hq_country", sa.String(3), sa.ForeignKey("countries.iso3"), nullable=True),
        sa.Column("hq_city", sa.String(100), nullable=True),
        sa.Column("website", sa.String(500), nullable=True),
        sa.Column("market_cap_usd", sa.BigInteger(), nullable=True),
        sa.Column("shares_outstanding", sa.BigInteger(), nullable=True),
        sa.Column("shares_float", sa.BigInteger(), nullable=True),
        sa.Column("beta", sa.Numeric(8, 4), nullable=True),
        sa.Column("dividend_yield", sa.Numeric(8, 6), nullable=True),
        sa.Column("pe_ratio", sa.Numeric(12, 4), nullable=True),
        sa.Column("data_quality", sa.String(20), server_default="OK"),
        sa.Column("source", sa.String(50), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("symbol"),
    )

    # ─── 6. price_daily (→ hypertable) ───
    op.create_table(
        "price_daily",
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("symbol", sa.String(50), nullable=False),
        sa.Column("exchange_code", sa.String(20), nullable=True),
        sa.Column("open", sa.Numeric(20, 6), nullable=True),
        sa.Column("high", sa.Numeric(20, 6), nullable=True),
        sa.Column("low", sa.Numeric(20, 6), nullable=True),
        sa.Column("close", sa.Numeric(20, 6), nullable=False),
        sa.Column("close_usd", sa.Numeric(20, 6), nullable=True),
        sa.Column("volume", sa.BigInteger(), nullable=True),
        sa.Column("adjusted_close", sa.Numeric(20, 6), nullable=True),
        sa.Column("split_ratio", sa.Numeric(10, 6), server_default="1.0"),
        sa.Column("dividend", sa.Numeric(20, 6), server_default="0.0"),
        sa.Column("is_trading_day", sa.Boolean(), server_default=sa.text("true")),
        sa.Column("data_quality", sa.String(20), server_default="OK"),
        sa.Column("source", sa.String(50), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("date", "symbol"),
    )

    # ─── 7. fx_rates (→ hypertable) ───
    op.create_table(
        "fx_rates",
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("base_currency", sa.String(10), nullable=False),
        sa.Column("quote_currency", sa.String(10), nullable=False),
        sa.Column("rate_type", sa.String(20), server_default="official"),
        sa.Column("rate", sa.Numeric(20, 6), nullable=False),
        sa.Column("source", sa.String(50), nullable=True),
        sa.Column("obs_status", sa.String(5), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("date", "base_currency", "quote_currency", "rate_type"),
    )

    # ─── 8. macro_indicators (→ hypertable) ───
    op.create_table(
        "macro_indicators",
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("country_iso3", sa.String(3), sa.ForeignKey("countries.iso3"), nullable=False),
        sa.Column("indicator_code", sa.String(50), nullable=False),
        sa.Column("indicator_name", sa.String(200), nullable=True),
        sa.Column("value", sa.Numeric(30, 6), nullable=True),
        sa.Column("value_normalized", sa.Numeric(20, 8), nullable=True),
        sa.Column("unit", sa.String(50), nullable=True),
        sa.Column("unit_multiplier", sa.String(20), nullable=True),
        sa.Column("frequency", sa.String(10), nullable=True),
        sa.Column("obs_status", sa.String(5), nullable=True),
        sa.Column("source", sa.String(50), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("date", "country_iso3", "indicator_code"),
    )

    # ─── 9. wb_revisions ───
    op.create_table(
        "wb_revisions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("country_iso3", sa.String(3), nullable=True),
        sa.Column("indicator_code", sa.String(50), nullable=True),
        sa.Column("date", sa.Date(), nullable=True),
        sa.Column("old_value", sa.Numeric(30, 6), nullable=True),
        sa.Column("new_value", sa.Numeric(30, 6), nullable=True),
        sa.Column("revision_date", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("pct_change", sa.Numeric(10, 4), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    # ─── 10. financial_statements ───
    op.create_table(
        "financial_statements",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("symbol", sa.String(50), nullable=False),
        sa.Column("period_ending", sa.Date(), nullable=False),
        sa.Column("period_type", sa.String(10), nullable=True),
        sa.Column("statement_type", sa.String(20), nullable=True),
        sa.Column("currency_code", sa.String(10), nullable=True),
        sa.Column("total_revenue", sa.Numeric(20, 2), nullable=True),
        sa.Column("operating_revenue", sa.Numeric(20, 2), nullable=True),
        sa.Column("gross_profit", sa.Numeric(20, 2), nullable=True),
        sa.Column("operating_income", sa.Numeric(20, 2), nullable=True),
        sa.Column("net_income", sa.Numeric(20, 2), nullable=True),
        sa.Column("ebit", sa.Numeric(20, 2), nullable=True),
        sa.Column("ebitda", sa.Numeric(20, 2), nullable=True),
        sa.Column("basic_eps", sa.Numeric(12, 4), nullable=True),
        sa.Column("diluted_eps", sa.Numeric(12, 4), nullable=True),
        sa.Column("total_assets", sa.Numeric(20, 2), nullable=True),
        sa.Column("total_liabilities", sa.Numeric(20, 2), nullable=True),
        sa.Column("total_equity", sa.Numeric(20, 2), nullable=True),
        sa.Column("cash_and_equivalents", sa.Numeric(20, 2), nullable=True),
        sa.Column("total_debt", sa.Numeric(20, 2), nullable=True),
        sa.Column("net_debt", sa.Numeric(20, 2), nullable=True),
        sa.Column("working_capital", sa.Numeric(20, 2), nullable=True),
        sa.Column("operating_cash_flow", sa.Numeric(20, 2), nullable=True),
        sa.Column("investing_cash_flow", sa.Numeric(20, 2), nullable=True),
        sa.Column("financing_cash_flow", sa.Numeric(20, 2), nullable=True),
        sa.Column("free_cash_flow", sa.Numeric(20, 2), nullable=True),
        sa.Column("capital_expenditure", sa.Numeric(20, 2), nullable=True),
        sa.Column("source", sa.String(50), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("symbol", "period_ending", "period_type", "statement_type"),
    )

    # ─── 11. financial_ratios ───
    op.create_table(
        "financial_ratios",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("symbol", sa.String(50), nullable=False),
        sa.Column("period_ending", sa.Date(), nullable=False),
        sa.Column("currency_code", sa.String(10), nullable=True),
        sa.Column("market_cap_usd", sa.BigInteger(), nullable=True),
        sa.Column("pe_ratio", sa.Numeric(12, 4), nullable=True),
        sa.Column("forward_pe", sa.Numeric(12, 4), nullable=True),
        sa.Column("peg_ratio", sa.Numeric(12, 4), nullable=True),
        sa.Column("price_to_book", sa.Numeric(12, 4), nullable=True),
        sa.Column("ev_to_ebitda", sa.Numeric(12, 4), nullable=True),
        sa.Column("ev_to_revenue", sa.Numeric(12, 4), nullable=True),
        sa.Column("debt_to_equity", sa.Numeric(12, 4), nullable=True),
        sa.Column("current_ratio", sa.Numeric(12, 4), nullable=True),
        sa.Column("quick_ratio", sa.Numeric(12, 4), nullable=True),
        sa.Column("gross_margin", sa.Numeric(10, 6), nullable=True),
        sa.Column("operating_margin", sa.Numeric(10, 6), nullable=True),
        sa.Column("net_margin", sa.Numeric(10, 6), nullable=True),
        sa.Column("ebitda_margin", sa.Numeric(10, 6), nullable=True),
        sa.Column("return_on_assets", sa.Numeric(10, 6), nullable=True),
        sa.Column("return_on_equity", sa.Numeric(10, 6), nullable=True),
        sa.Column("beta", sa.Numeric(8, 4), nullable=True),
        sa.Column("dividend_yield", sa.Numeric(10, 6), nullable=True),
        sa.Column("payout_ratio", sa.Numeric(10, 6), nullable=True),
        sa.Column("earnings_growth", sa.Numeric(10, 6), nullable=True),
        sa.Column("revenue_growth", sa.Numeric(10, 6), nullable=True),
        sa.Column("source", sa.String(50), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("symbol", "period_ending"),
    )

    # ─── 12. corporate_actions ───
    op.create_table(
        "corporate_actions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("symbol", sa.String(50), nullable=False),
        sa.Column("action_date", sa.Date(), nullable=False),
        sa.Column("action_type", sa.String(20), nullable=True),
        sa.Column("value", sa.Numeric(20, 6), nullable=True),
        sa.Column("currency_code", sa.String(10), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("source", sa.String(50), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
    )

    # ─── 13. wb_documents ───
    op.create_table(
        "wb_documents",
        sa.Column("id", sa.String(20), nullable=False),
        sa.Column("title", sa.String(500), nullable=True),
        sa.Column("doc_type", sa.String(100), nullable=True),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column("pdf_url", sa.String(1000), nullable=True),
        sa.Column("countries", sa.String(500), nullable=True),
        sa.Column("language", sa.String(10), nullable=True),
        sa.Column("topics", sa.Text(), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
    )

    # ─── 14. data_collection_log ───
    op.create_table(
        "data_collection_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source", sa.String(50), nullable=True),
        sa.Column("route_name", sa.String(200), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("records_fetched", sa.Integer(), nullable=True),
        sa.Column("records_inserted", sa.Integer(), nullable=True),
        sa.Column("records_updated", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(20), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("api_cost_units", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    # ═══ Hypertables TimescaleDB ═══
    op.execute("SELECT create_hypertable('price_daily', 'date', if_not_exists => TRUE)")
    op.execute("SELECT create_hypertable('fx_rates', 'date', if_not_exists => TRUE)")
    op.execute("SELECT create_hypertable('macro_indicators', 'date', if_not_exists => TRUE)")

    # ═══ Index supplémentaires ═══
    op.create_index("idx_price_daily_symbol", "price_daily", ["symbol"])
    op.create_index("idx_fx_rates_pair", "fx_rates", ["base_currency", "quote_currency"])
    op.create_index("idx_macro_country", "macro_indicators", ["country_iso3"])
    op.create_index("idx_macro_indicator", "macro_indicators", ["indicator_code"])
    op.create_index("idx_financial_stmt_symbol", "financial_statements", ["symbol"])
    op.create_index("idx_financial_ratios_symbol", "financial_ratios", ["symbol"])


def downgrade() -> None:
    """Drop toutes les tables dans l'ordre inverse des dépendances FK."""
    op.drop_index("idx_financial_ratios_symbol", table_name="financial_ratios")
    op.drop_index("idx_financial_stmt_symbol", table_name="financial_statements")
    op.drop_index("idx_macro_indicator", table_name="macro_indicators")
    op.drop_index("idx_macro_country", table_name="macro_indicators")
    op.drop_index("idx_fx_rates_pair", table_name="fx_rates")
    op.drop_index("idx_price_daily_symbol", table_name="price_daily")

    op.drop_table("data_collection_log")
    op.drop_table("wb_documents")
    op.drop_table("corporate_actions")
    op.drop_table("financial_ratios")
    op.drop_table("financial_statements")
    op.drop_table("wb_revisions")
    op.drop_table("macro_indicators")
    op.drop_table("fx_rates")
    op.drop_table("price_daily")
    op.drop_table("companies")
    op.drop_table("instruments")
    op.drop_table("exchanges")
    op.drop_table("countries")
    op.drop_table("currencies")
