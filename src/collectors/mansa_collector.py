"""
Collecteur Mansa Markets API — Plateforme Financière Africaine.
Source primaire pour les données des marchés africains (20 exchanges).
"""

import logging
import time
import os
import asyncio
from datetime import datetime, date, timezone
from typing import Any, Dict, List, Optional
import httpx
import pandas as pd
from pathlib import Path
from dotenv import load_dotenv

# Import PROJECT_ROOT pour la portabilité
from src.config import PROJECT_ROOT

load_dotenv(PROJECT_ROOT / ".env")

logger = logging.getLogger(__name__)

class MansaCollector:
    BASE_URL = "https://www.mansaapi.com/api/v1"
    
    EXCHANGES = [
        "NGX", "GSE", "NSE", "JSE", "BRVM", "EGX",
        "DSE", "LuSE", "BSE", "USE", "ZSE", "SEM",
        "MSE", "RSE", "CSE", "NSX"
    ]
    
    FOREX_PAIRS = [
        "NGN-USD", "GHS-USD", "KES-USD", "ZAR-USD",
        "XOF-USD", "MAD-USD", "EGP-USD", "TZS-USD",
        "ZMW-USD", "UGX-USD", "MWK-USD", "RWF-USD"
    ]

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("MANSA_API_KEY")
        if not self.api_key:
            logger.warning("MANSA_API_KEY non configurée. Les requêtes échoueront.")
        
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        self.client = httpx.AsyncClient(timeout=30.0)

    async def _get(self, endpoint: str, params: Optional[Dict] = None) -> Dict:
        """Méthode helper pour les requêtes GET avec rate limiting."""
        url = f"{self.BASE_URL}{endpoint}"
        
        # Rate limiting : max 2 req/s (0.5s entre chaque)
        await asyncio.sleep(0.5)
        
        try:
            response = await self.client.get(url, headers=self.headers, params=params)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            logger.error(f"Erreur HTTP sur {url}: {e.response.status_code} - {e.response.text}")
            raise
        except Exception as e:
            logger.error(f"Erreur sur {url}: {e}")
            raise

    async def collect_all_exchanges(self) -> pd.DataFrame:
        """Collecte tous les prix du jour pour tous les exchanges configurés."""
        all_stocks = []
        
        for ex in self.EXCHANGES:
            try:
                logger.info(f"Collecte des titres pour l'exchange: {ex}")
                # Selon la doc détaillée : /api/v1/markets/exchanges/{exchange_code}/stocks
                endpoint = f"/markets/exchanges/{ex}/stocks"
                data = await self._get(endpoint)
                
                # Le format peut varier, on suppose une liste de dicts
                stocks = data if isinstance(data, list) else data.get("data", [])
                
                for s in stocks:
                    s["exchange_code"] = ex
                    all_stocks.append(s)
                    
            except Exception as e:
                logger.error(f"Échec de la collecte pour {ex}: {e}")
                continue
                
        if not all_stocks:
            return pd.DataFrame()
            
        return pd.DataFrame(all_stocks)

    async def backfill_historical(self, ticker: str, exchange: str, from_date: str, to_date: Optional[str] = None) -> pd.DataFrame:
        """Collecte l'historique OHLCV pour un ticker spécifique."""
        try:
            # Selon Part 2: /stocks/{ticker}/history
            # Mais selon la logique de namespace: /markets/exchanges/{exchange}/stocks/{ticker}/history
            endpoint = f"/markets/exchanges/{exchange}/stocks/{ticker}/history"
            params = {"from": from_date, "interval": "1d"}
            if to_date:
                params["to"] = to_date
                
            data = await self._get(endpoint, params=params)
            history = data if isinstance(data, list) else data.get("data", [])
            
            if not history:
                return pd.DataFrame()
                
            df = pd.DataFrame(history)
            df["symbol"] = ticker
            df["exchange_code"] = exchange
            return df
            
        except Exception as e:
            logger.error(f"Échec du backfill pour {ticker} ({exchange}): {e}")
            return pd.DataFrame()

    async def collect_indices(self) -> List[Dict]:
        """Collecte les indices pour tous les exchanges."""
        indices = []
        try:
            endpoint = "/markets/indices"
            data = await self._get(endpoint)
            indices = data if isinstance(data, list) else data.get("data", [])
        except Exception as e:
            logger.error(f"Échec de la collecte des indices: {e}")
            
        return indices

    async def collect_pan_african_movers(self) -> Dict:
        """Collecte les top gainers/losers à l'échelle du continent."""
        try:
            endpoint = "/markets/movers/pan-african"
            return await self._get(endpoint)
        except Exception as e:
            logger.error(f"Échec de la collecte des movers pan-africains: {e}")
            return {"gainers": [], "losers": []}

    async def collect_forex_rates(self) -> List[Dict]:
        """Collecte les taux forex actuels."""
        try:
            endpoint = "/markets/forex"
            data = await self._get(endpoint)
            return data if isinstance(data, list) else data.get("data", [])
        except Exception as e:
            logger.error(f"Échec de la collecte forex: {e}")
            return []

    async def close(self):
        await self.client.aclose()

if __name__ == "__main__":
    # Test rapide
    async def test():
        collector = MansaCollector()
        try:
            # Test health ou exchanges
            print("Test MansaCollector...")
            # data = await collector.collect_pan_african_movers()
            # print(data)
        finally:
            await collector.close()
            
    asyncio.run(test())
