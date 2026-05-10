"""
Collecteur yfinance pour les données fondamentales.
Remplace Mansa pour companies + financial_ratios + financial_statements.
Gratuit, sans clé API, couvre JSE très bien.
"""

import yfinance as yf
import logging
from datetime import date, datetime, timezone
from src.models import Company, FinancialRatio, FinancialStatement, Instrument
from src.config import PROJECT_ROOT

logger = logging.getLogger(__name__)


class YFinanceFundamentalsCollector:

    # Mapping yfinance .info → colonnes Company
    INFO_TO_COMPANY = {
        "longName":            "name",
        "longBusinessSummary": "description",
        "fullTimeEmployees":   "employees",
        "city":                "hq_city",
        "website":             "website",
        "marketCap":           "market_cap_usd",
        "sharesOutstanding":   "shares_outstanding",
        "floatShares":         "shares_float",
        "beta":                "beta",
        "dividendYield":       "dividend_yield",
        "trailingPE":          "pe_ratio",
    }

    # Mapping yfinance .info → colonnes FinancialRatio
    INFO_TO_RATIO = {
        "trailingPE":          "pe_ratio",
        "forwardPE":           "forward_pe",
        "pegRatio":            "peg_ratio",
        "priceToBook":         "price_to_book",
        "enterpriseToEbitda":  "ev_to_ebitda",
        "enterpriseToRevenue": "ev_to_revenue",
        "debtToEquity":        "debt_to_equity",
        "currentRatio":        "current_ratio",
        "quickRatio":          "quick_ratio",
        "grossMargins":        "gross_margin",
        "operatingMargins":    "operating_margin",
        "profitMargins":       "net_margin",
        "ebitdaMargins":       "ebitda_margin",
        "returnOnAssets":      "return_on_assets",
        "returnOnEquity":      "return_on_equity",
        "beta":                "beta",
        "dividendYield":       "dividend_yield",
        "payoutRatio":         "payout_ratio",
        "earningsGrowth":      "earnings_growth",
        "revenueGrowth":       "revenue_growth",
    }

    def collect_company_profile(self, symbol: str,
                                db_session) -> bool:
        """
        Récupère le profil complet d'une société via yfinance.
        Peuple companies + financial_ratios en une seule requête.
        """
        try:
            ticker = yf.Ticker(symbol)
            info = ticker.info

            if not info or info.get("regularMarketPrice") is None:
                logger.warning(f"Pas de données yfinance pour {symbol}")
                return False

            # ── Company ──────────────────────────────────────
            company_data = {"symbol": symbol, "source": "openbb_yfinance",
                           "collected_at": datetime.now(timezone.utc)}
            for yf_key, db_col in self.INFO_TO_COMPANY.items():
                val = info.get(yf_key)
                if val is not None:
                    # Normalisation dividend_yield
                    if db_col == "dividend_yield" and val > 1:
                        val = val / 100
                    company_data[db_col] = val

            # Pays depuis le code pays yfinance
            country_yf = info.get("country", "")
            company_data["hq_country"] = self._country_to_iso3(country_yf)

            db_session.merge(Company(**company_data))

            # ── FinancialRatio ────────────────────────────────
            ratio_data = {"symbol": symbol,
                         "period_ending": date.today(),
                         "source": "openbb_yfinance",
                         "collected_at": datetime.now(timezone.utc)}

            market_cap = info.get("marketCap")
            if market_cap:
                ratio_data["market_cap_usd"] = market_cap

            for yf_key, db_col in self.INFO_TO_RATIO.items():
                val = info.get(yf_key)
                if val is not None:
                    # Normaliser les marges (yfinance les retourne en décimal)
                    if db_col in ("gross_margin", "operating_margin",
                                  "net_margin", "ebitda_margin",
                                  "return_on_assets", "return_on_equity",
                                  "dividend_yield", "payout_ratio") and val > 1:
                        val = val / 100
                    ratio_data[db_col] = val

            db_session.merge(FinancialRatio(**ratio_data))
            db_session.commit()
            logger.info(f"✓ Company + Ratio collectés pour {symbol}")
            return True

        except Exception as e:
            logger.error(f"Erreur yfinance pour {symbol}: {e}")
            db_session.rollback()
            return False

    def collect_financial_statements(self, symbol: str,
                                     db_session) -> bool:
        """
        Collecte income, balance, cashflow annuels et trimestriels.
        """
        try:
            ticker = yf.Ticker(symbol)
            currency = ticker.info.get("currency", "USD")

            for period_type, attr_suffix in [("annual", ""),
                                              ("quarter", "ly")]:
                # Income Statement
                self._save_statement(
                    ticker.income_stmt if period_type == "annual"
                    else ticker.quarterly_income_stmt,
                    symbol, period_type, "income", currency, db_session
                )
                # Balance Sheet
                self._save_statement(
                    ticker.balance_sheet if period_type == "annual"
                    else ticker.quarterly_balance_sheet,
                    symbol, period_type, "balance", currency, db_session
                )
                # Cash Flow
                self._save_statement(
                    ticker.cashflow if period_type == "annual"
                    else ticker.quarterly_cashflow,
                    symbol, period_type, "cashflow", currency, db_session
                )

            db_session.commit()
            return True

        except Exception as e:
            logger.error(f"Erreur statements pour {symbol}: {e}")
            db_session.rollback()
            return False

    def _save_statement(self, df, symbol, period_type,
                        statement_type, currency, db_session):
        if df is None or df.empty:
            return

        # Mapping colonnes yfinance → modèle
        INCOME_MAP = {
            "Total Revenue": "total_revenue",
            "Operating Revenue": "operating_revenue",
            "Gross Profit": "gross_profit",
            "Operating Income": "operating_income",
            "Net Income": "net_income",
            "EBIT": "ebit",
            "EBITDA": "ebitda",
            "Basic EPS": "basic_eps",
            "Diluted EPS": "diluted_eps",
        }
        BALANCE_MAP = {
            "Total Assets": "total_assets",
            "Total Liabilities Net Minority Interest": "total_liabilities",
            "Total Equity Gross Minority Interest": "total_equity",
            "Cash And Cash Equivalents": "cash_and_equivalents",
            "Total Debt": "total_debt",
            "Net Debt": "net_debt",
            "Working Capital": "working_capital",
        }
        CASH_MAP = {
            "Operating Cash Flow": "operating_cash_flow",
            "Investing Cash Flow": "investing_cash_flow",
            "Financing Cash Flow": "financing_cash_flow",
            "Free Cash Flow": "free_cash_flow",
            "Capital Expenditure": "capital_expenditure",
        }
        MAP = {"income": INCOME_MAP, "balance": BALANCE_MAP,
               "cashflow": CASH_MAP}[statement_type]

        for col in df.columns:  # chaque colonne = une période
            period_date = col.date() if hasattr(col, 'date') else col
            row_data = {
                "symbol": symbol,
                "period_ending": period_date,
                "period_type": period_type,
                "statement_type": statement_type,
                "currency_code": currency,
                "source": "openbb_yfinance",
                "collected_at": datetime.now(timezone.utc),
            }
            for yf_row, db_col in MAP.items():
                if yf_row in df.index:
                    val = df.loc[yf_row, col]
                    if val is not None and str(val) != "nan":
                        row_data[db_col] = float(val)

            db_session.merge(FinancialStatement(**row_data))

    def _country_to_iso3(self, country_name: str) -> str:
        MAP = {
            "South Africa": "ZAF", "Nigeria": "NGA",
            "Ghana": "GHA", "Kenya": "KEN",
            "Egypt": "EGY", "Morocco": "MAR",
            "United States": "USA", "United Kingdom": "GBR",
            "Senegal": "SEN", "Ivory Coast": "CIV",
        }
        return MAP.get(country_name, "UNK")

    def collect_all_instruments(self, db_session):
        """
        Collecte les fondamentaux pour tous les instruments
        actifs de type 'equity' dans notre table instruments.
        """
        instruments = db_session.query(Instrument).filter(
            Instrument.is_active == True,
            Instrument.instrument_type == "equity"
        ).all()

        results = {"success": 0, "failed": 0}
        for inst in instruments:
            ok = self.collect_company_profile(inst.symbol, db_session)
            if ok:
                self.collect_financial_statements(inst.symbol, db_session)
                results["success"] += 1
            else:
                results["failed"] += 1

        logger.info(f"Fondamentaux collectés: {results}")
        return results
