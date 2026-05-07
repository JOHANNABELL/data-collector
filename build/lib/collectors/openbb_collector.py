"""
Collecteur OpenBB — Plateforme Financière Africaine.

Wraps OpenBB SDK calls pour equity, forex, economy.
Toutes les données sont retournées en DataFrames pandas.
"""

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd

logger = logging.getLogger(__name__)


class OpenBBCollector:
    """Collecteur de données via OpenBB SDK (yfinance, ecb, imf, econdb)."""

    def __init__(self) -> None:
        """Initialise OpenBB. Peut échouer si le SDK n'est pas installé."""
        try:
            from openbb import obb
            self.obb = obb
            self._available = True
            logger.info("OpenBB SDK initialisé avec succès")
        except ImportError:
            self.obb = None
            self._available = False
            logger.warning("OpenBB SDK non disponible — collecteur désactivé")

    @property
    def is_available(self) -> bool:
        """Vérifie si le SDK OpenBB est disponible."""
        return self._available

    async def collect_all(self) -> Dict[str, Any]:
        """Exécute toutes les collectes OpenBB."""
        if not self._available:
            logger.error("OpenBB non disponible")
            return {}

        results: Dict[str, Any] = {}

        # ── Forex ──
        forex_tasks = [
            ("forex_ngn", "NGNUSD=X", "2024-01-01"),
            ("forex_zar", "ZARUSD=X", "2024-01-01"),
            ("forex_ghs", "GHSUSD=X", "2024-01-01"),
            ("forex_kes", "KESUSD=X", "2024-01-01"),
        ]
        for name, symbol, start in forex_tasks:
            results[name] = self._collect_forex(symbol, start)

        # ── Equity ──
        equity_tasks = [
            ("equity_npn", "NPN.JO", "2024-01-01"),
        ]
        for name, symbol, start in equity_tasks:
            results[name] = self._collect_equity_price(symbol, start)

        # ── Profils ──
        results["profile_npn"] = self._collect_profile("NPN.JO")

        # ── Fondamentaux ──
        results["income_npn"] = self._collect_fundamentals("NPN.JO", "income")
        results["balance_npn"] = self._collect_fundamentals("NPN.JO", "balance")
        results["cashflow_npn"] = self._collect_fundamentals("NPN.JO", "cash")

        # ── Economy ──
        results["cpi_nigeria"] = self._collect_cpi("nigeria")
        results["ecb_rates"] = self._collect_ecb_rates()

        return results

    def _collect_forex(self, symbol: str, start_date: str) -> Dict[str, Any]:
        """Collecte l'historique forex via yfinance."""
        start = time.time()
        try:
            res = self.obb.currency.price.historical(
                symbol=symbol, start_date=start_date, provider="yfinance"
            )
            df = self._result_to_df(res)
            return {
                "data": df,
                "records_count": len(df),
                "status": "SUCCESS" if not df.empty else "EMPTY",
                "duration_ms": int((time.time() - start) * 1000),
                "source": "openbb_yfinance",
            }
        except Exception as e:
            logger.error(f"Erreur forex {symbol}: {e}")
            return {
                "data": pd.DataFrame(),
                "records_count": 0,
                "status": "ERROR",
                "error": str(e),
                "duration_ms": int((time.time() - start) * 1000),
                "source": "openbb_yfinance",
            }

    def _collect_equity_price(self, symbol: str, start_date: str) -> Dict[str, Any]:
        """Collecte l'historique equity via yfinance."""
        start = time.time()
        try:
            res = self.obb.equity.price.historical(
                symbol=symbol, start_date=start_date, provider="yfinance"
            )
            df = self._result_to_df(res)
            return {
                "data": df,
                "records_count": len(df),
                "status": "SUCCESS" if not df.empty else "EMPTY",
                "duration_ms": int((time.time() - start) * 1000),
                "source": "openbb_yfinance",
            }
        except Exception as e:
            logger.error(f"Erreur equity {symbol}: {e}")
            return {
                "data": pd.DataFrame(),
                "records_count": 0,
                "status": "ERROR",
                "error": str(e),
                "duration_ms": int((time.time() - start) * 1000),
                "source": "openbb_yfinance",
            }

    def _collect_profile(self, symbol: str) -> Dict[str, Any]:
        """Collecte le profil d'entreprise."""
        start = time.time()
        try:
            res = self.obb.equity.profile(symbol=symbol, provider="yfinance")
            df = self._result_to_df(res)
            return {
                "data": df,
                "records_count": len(df),
                "status": "SUCCESS" if not df.empty else "EMPTY",
                "duration_ms": int((time.time() - start) * 1000),
                "source": "openbb_yfinance",
            }
        except Exception as e:
            logger.error(f"Erreur profil {symbol}: {e}")
            return {"data": pd.DataFrame(), "records_count": 0, "status": "ERROR",
                    "error": str(e), "duration_ms": int((time.time() - start) * 1000),
                    "source": "openbb_yfinance"}

    def _collect_fundamentals(self, symbol: str, stmt_type: str) -> Dict[str, Any]:
        """Collecte les états financiers."""
        start = time.time()
        try:
            if stmt_type == "income":
                res = self.obb.equity.fundamental.income(
                    symbol=symbol, period="annual", provider="yfinance"
                )
            elif stmt_type == "balance":
                res = self.obb.equity.fundamental.balance(
                    symbol=symbol, period="annual", provider="yfinance"
                )
            else:
                res = self.obb.equity.fundamental.cash(
                    symbol=symbol, period="annual", provider="yfinance"
                )
            df = self._result_to_df(res)
            return {
                "data": df,
                "records_count": len(df),
                "status": "SUCCESS" if not df.empty else "EMPTY",
                "duration_ms": int((time.time() - start) * 1000),
                "source": "openbb_yfinance",
            }
        except Exception as e:
            logger.error(f"Erreur fundamentals {symbol}/{stmt_type}: {e}")
            return {"data": pd.DataFrame(), "records_count": 0, "status": "ERROR",
                    "error": str(e), "duration_ms": int((time.time() - start) * 1000),
                    "source": "openbb_yfinance"}

    def _collect_cpi(self, country: str) -> Dict[str, Any]:
        """Collecte CPI via IMF."""
        start = time.time()
        try:
            res = self.obb.economy.cpi(
                country=country, frequency="annual", provider="imf"
            )
            df = self._result_to_df(res)
            return {
                "data": df,
                "records_count": len(df),
                "status": "SUCCESS" if not df.empty else "EMPTY",
                "duration_ms": int((time.time() - start) * 1000),
                "source": "openbb_imf",
            }
        except Exception as e:
            logger.error(f"Erreur CPI {country}: {e}")
            return {"data": pd.DataFrame(), "records_count": 0, "status": "ERROR",
                    "error": str(e), "duration_ms": int((time.time() - start) * 1000),
                    "source": "openbb_imf"}

    def _collect_ecb_rates(self) -> Dict[str, Any]:
        """Collecte les taux de référence BCE."""
        start = time.time()
        try:
            res = self.obb.currency.reference_rates(provider="ecb")
            df = self._result_to_df(res)
            return {
                "data": df,
                "records_count": len(df),
                "status": "SUCCESS" if not df.empty else "EMPTY",
                "duration_ms": int((time.time() - start) * 1000),
                "source": "openbb_ecb",
            }
        except Exception as e:
            logger.error(f"Erreur ECB rates: {e}")
            return {"data": pd.DataFrame(), "records_count": 0, "status": "ERROR",
                    "error": str(e), "duration_ms": int((time.time() - start) * 1000),
                    "source": "openbb_ecb"}

    @staticmethod
    def _result_to_df(res: Any) -> pd.DataFrame:
        """Convertit un résultat OpenBB en DataFrame."""
        try:
            return res.to_df()
        except Exception:
            try:
                data = res.to_dict("records")
                return pd.DataFrame(data)
            except Exception:
                results = getattr(res, "results", [])
                if results:
                    if hasattr(results[0], "model_dump"):
                        return pd.DataFrame([r.model_dump() for r in results])
                    return pd.DataFrame(results)
                return pd.DataFrame()
