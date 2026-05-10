"""
Collecteur OpenBB — Plateforme Financière Africaine.
Version corrigée pour OpenBB v4.4.
"""

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import pandas as pd

logger = logging.getLogger(__name__)

class OpenBBCollector:
    """Collecteur de données via OpenBB SDK (yfinance, fred, ecb, imf)."""

    def __init__(self) -> None:
        try:
            import os
            from openbb import obb
            self.obb = obb
            self._available = True
            
            # Configuration explicite des clés API
            fred_key = os.getenv("OPENBB_FRED_API_KEY")
            if fred_key:
                try: self.obb.account.credentials.set("fred", fred_key)
                except: pass
            
            fmp_key = os.getenv("OPENBB_FMP_API_KEY")
            if fmp_key:
                try: self.obb.account.credentials.set("fmp", fmp_key)
                except: pass

            logger.info("OpenBB SDK v4.4 initialisé avec credentials")
        except ImportError:
            self.obb = None
            self._available = False
            logger.warning("OpenBB SDK non disponible")

    @property
    def is_available(self) -> bool:
        return self._available

    def _result_to_df(self, res: Any) -> pd.DataFrame:
        """Helper pour extraire un DataFrame d'un résultat OBB."""
        if not res: return pd.DataFrame()
        try:
            return res.to_df()
        except Exception:
            try:
                # Fallback pour certains types de retours
                if hasattr(res, "results"):
                    data = [r.model_dump() if hasattr(r, "model_dump") else r for r in res.results]
                    return pd.DataFrame(data)
                return pd.DataFrame()
            except Exception as e:
                logger.error(f"Erreur conversion DataFrame: {e}")
                return pd.DataFrame()

    async def collect_equity_prices(self, symbols: List[str], start_date: str) -> Dict[str, pd.DataFrame]:
        results = {}
        for sym in symbols:
            try:
                # Rate limit 1s/ticker pour yfinance
                time.sleep(1)
                res = self.obb.equity.price.historical(symbol=sym, start_date=start_date, provider="yfinance")
                results[sym] = self._result_to_df(res)
            except Exception as e:
                logger.error(f"Erreur prix equity {sym}: {e}")
        return results

    async def collect_forex_rates(self, pairs: List[str], start_date: str) -> Dict[str, pd.DataFrame]:
        results = {}
        for pair in pairs:
            try:
                # yfinance forex symbols like USDNGN=X
                res = self.obb.currency.price.historical(symbol=pair, start_date=start_date, provider="yfinance")
                results[pair] = self._result_to_df(res)
            except Exception as e:
                logger.error(f"Erreur forex {pair}: {e}")
        return results

    async def collect_financial_ratios(self, symbol: str) -> pd.DataFrame:
        """CORRECTION V4.4 : Utilise .metrics() au lieu de .multiples()"""
        try:
            res = self.obb.equity.fundamental.metrics(symbol=symbol, provider="yfinance")
            return self._result_to_df(res)
        except Exception as e:
            logger.error(f"Erreur ratios {symbol}: {e}")
            return pd.DataFrame()

    async def collect_yield_curve(self, provider: str = "fred") -> pd.DataFrame:
        """CORRECTION V4.4 : Nouvel endpoint unifié"""
        try:
            res = self.obb.fixedincome.government.yield_curve(provider=provider)
            return self._result_to_df(res)
        except Exception as e:
            logger.error(f"Erreur yield curve {provider}: {e}")
            return pd.DataFrame()

    async def collect_oil_prices(self, start_date: str) -> pd.DataFrame:
        """Collecte Brent (BZ=F) et WTI (CL=F)"""
        results = {}
        for sym in ["BZ=F", "CL=F", "GC=F"]:
            try:
                res = self.obb.equity.price.historical(symbol=sym, start_date=start_date, provider="yfinance")
                results[sym] = self._result_to_df(res)
            except Exception as e:
                logger.error(f"Erreur commodité {sym}: {e}")
        
        # Merge into single DF if possible or return dict
        return results

    async def collect_market_sentiment(self, start_date: str) -> pd.DataFrame:
        """Collecte le VIX (^VIX)"""
        try:
            res = self.obb.equity.price.historical(symbol="^VIX", start_date=start_date, provider="yfinance")
            return self._result_to_df(res)
        except Exception as e:
            logger.error(f"Erreur sentiment VIX: {e}")
            return pd.DataFrame()

    async def collect_central_bank_rates(self) -> pd.DataFrame:
        """Collecte les taux directeurs via IMF (POLIR)"""
        try:
            res = self.obb.economy.indicators(symbol="POLIR", country="ng,za,gh,ke", provider="imf")
            return self._result_to_df(res)
        except Exception as e:
            logger.error(f"Erreur taux banques centrales: {e}")
            return pd.DataFrame()

    async def collect_all(self) -> Dict[str, Any]:
        """Orchestration pour compatibilité avec l'ancien main_analysis."""
        if not self._available: return {}
        
        results = {}
        start_date = "2024-01-01"
        
        # Forex
        fx = await self.collect_forex_rates(["USDNGN=X", "USDZAR=X", "EURUSD=X"], start_date)
        for k, v in fx.items():
            results[f"forex_{k.replace('=X', '').lower()}"] = {"data": v, "status": "SUCCESS", "source": "openbb_yfinance"}

        # Equity Afrique (JSE)
        eq = await self.collect_equity_prices(["NPN.JO", "SOL.JO"], start_date)
        for k, v in eq.items():
            results[f"equity_{k.lower()}"] = {"data": v, "status": "SUCCESS", "source": "openbb_yfinance"}

        # Yield Curve
        yc = await self.collect_yield_curve()
        results["yield_curve"] = {"data": yc, "status": "SUCCESS", "source": "openbb_fred"}

        # Oil & Gold
        commods = await self.collect_oil_prices(start_date)
        for k, v in commods.items():
            results[f"commodity_{k.replace('=F', '').lower()}"] = {"data": v, "status": "SUCCESS", "source": "openbb_yfinance"}

        # VIX
        vix = await self.collect_market_sentiment(start_date)
        results["vix"] = {"data": vix, "status": "SUCCESS", "source": "openbb_yfinance"}

        return results
