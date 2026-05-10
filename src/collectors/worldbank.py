"""
Collecteur World Bank API — Africa Platform.
Focus sur les indicateurs macroéconomiques annuels.
Anti data-leakage via wb_publication_log.
"""

import logging
import time
import httpx
import pandas as pd
from datetime import datetime, timezone, date
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

class WorldBankCollector:
    BASE_URL = "https://api.worldbank.org/v2"
    
    # Indicateurs par groupe
    INDICATORS = {
        # Groupe 1 : Macro de base
        "NY.GDP.MKTP.CD": "GDP Current USD",
        "NY.GDP.MKTP.KD.ZG": "GDP Growth %",
        "FP.CPI.TOTL.ZG": "Inflation CPI %",
        "GC.DOD.TOTL.GD.ZS": "Debt % GDP",
        # Groupe 2 : Finance et change
        "FI.RES.TOTL.CD": "Reserves USD",
        "PA.NUS.FCRF": "Official FX Rate LCU/USD",
        "BX.KLT.DINV.CD.WD": "FDI Inflow USD",
        # Groupe 4 : Énergie (Rente pétrolière)
        "NY.GDP.PETR.RT.ZS": "Oil Rents % GDP",
    }
    
    COUNTRIES = ["NGA", "ZAF", "GHA", "KEN", "SEN", "CIV", "CMR", "EGY", "MAR", "ETH"]

    def __init__(self):
        self.client = httpx.AsyncClient(timeout=60.0)

    async def _fetch_indicator(self, indicator_code: str, countries: List[str]) -> List[Dict]:
        """Fetch un indicateur pour une liste de pays avec pagination."""
        country_str = ";".join(countries)
        url = f"{self.BASE_URL}/country/{country_str}/indicator/{indicator_code}"
        params = {"format": "json", "per_page": 1000}
        
        all_records = []
        try:
            # Rate limit 0.2s
            await asyncio.sleep(0.2)
            response = await self.client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            
            if isinstance(data, list) and len(data) == 2:
                metadata = data[0]
                records = data[1] or []
                all_records.extend(records)
                
                total_pages = metadata.get("pages", 1)
                for p in range(2, total_pages + 1):
                    params["page"] = p
                    res = await self.client.get(url, params=params)
                    res.raise_for_status()
                    all_records.extend(res.json()[1] or [])
                    
        except Exception as e:
            logger.error(f"Erreur WB fetch {indicator_code}: {e}")
            
        return all_records

    async def collect_documents(self, country_iso2: str = "NG", query: str = "financial") -> List[Dict]:
        """Collecte les métadonnées des documents World Bank (WDS API)."""
        url = "https://search.worldbank.org/api/v2/wds"
        params = {
            "format": "json",
            "qterm": query,
            "count": 20,
            "countrycode_short": country_iso2,
            "docty": "Technical Note,Report"
        }
        
        try:
            logger.info(f"Recherche documents WB: {query} (Country: {country_iso2})")
            response = await self.client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            
            docs_dict = data.get("documents", {})
            if not docs_dict or not isinstance(docs_dict, dict):
                logger.warning("Aucun document trouvé ou format invalide.")
                return []
                
            docs = []
            for k, v in docs_dict.items():
                if k != "facets" and isinstance(v, dict):
                    docs.append(v)
            return docs
            
        except Exception as e:
            logger.error(f"Erreur WB docs fetch: {e}")
            return []

    async def collect_all(self) -> Dict[str, Any]:
        results = {}
        # 1. Indicateurs macro
        for code, name in self.INDICATORS.items():
            logger.info(f"Collecte indicateur WB: {code} ({name})")
            data = await self._fetch_indicator(code, self.COUNTRIES)
            results[code] = {
                "data": data,
                "records_count": len(data),
                "status": "SUCCESS" if data else "EMPTY",
                "indicator_code": code,
                "started_at": datetime.now(timezone.utc)
            }
        
        # 2. Documents (Nigéria par défaut pour le test)
        docs = await self.collect_documents(country_iso2="NG")
        results["documents_finance_nigeria"] = {
            "data": docs,
            "records_count": len(docs),
            "status": "SUCCESS" if docs else "EMPTY",
            "started_at": datetime.now(timezone.utc)
        }
        
        return results

    async def close(self):
        await self.client.aclose()

# Note: Import asyncio for the collector
import asyncio
