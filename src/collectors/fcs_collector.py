"""
Collecteur FCS API — Plateforme Financière Africaine.

Routes forex et stocks pour les marchés africains.
"""

import logging
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import asyncio
import httpx

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 30.0


class FCSCollector:
    """Collecteur de données FCS API (forex, stocks africains)."""

    BASE_URL = "https://api-v4.fcsapi.com"

    ROUTES: List[Dict[str, Any]] = [
        {
            "name": "Forex Latest — African pairs",
            "endpoint": "/forex/latest",
            "params": {
                "symbol": "USDNGN,USDXOF,USDZAR,USDKES,USDGHS,USDMAD,USDEGP",
                "period": "1d",
            },
        },
        {
            "name": "Forex History — NGN/USD daily",
            "endpoint": "/forex/history",
            "params": {
                "symbol": "USDNGN",
                "period": "1d",
                "from": "2024-01-01",
                "to": "2025-01-01",
            },
        },
        {
            "name": "Currency Converter — USD to NGN",
            "endpoint": "/forex/converter",
            "params": {"pair1": "USD", "pair2": "NGN", "amount": "1000"},
        },
        {
            "name": "Currency Profile — NGN",
            "endpoint": "/forex/profile",
            "params": {"symbol": "NGN"},
        },
        {
            "name": "Stock List — Nigeria",
            "endpoint": "/stock/list",
            "params": {"country": "nigeria", "per_page": "50"},
        },
        {
            "name": "Stock Indices — Nigeria",
            "endpoint": "/stock/indices",
            "params": {"country": "nigeria"},
        },
    ]

    def __init__(self, api_key: Optional[str] = None) -> None:
        self.api_key = api_key or os.getenv("FCS_API_KEY", "")

    async def collect_all(self) -> Dict[str, Any]:
        """Exécute toutes les routes FCS."""
        if not self.api_key:
            logger.error("FCS_API_KEY non configurée")
            return {}

        results: Dict[str, Any] = {}

        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            for route in self.ROUTES:
                # Respecter le rate limit
                await asyncio.sleep(1.0)
                
                route_name = route["name"]
                started_at = datetime.now(timezone.utc)
                start_time = time.time()

                try:
                    data = await self._fetch_route(client, route)
                    duration_ms = int((time.time() - start_time) * 1000)

                    results[route_name] = {
                        "data": data,
                        "records_count": len(data) if isinstance(data, list) else 0,
                        "status": "SUCCESS" if data else "EMPTY",
                        "duration_ms": duration_ms,
                        "started_at": started_at,
                    }
                    logger.info(f"[FCS] {route_name}: {results[route_name]['records_count']} records en {duration_ms}ms")

                except Exception as e:
                    duration_ms = int((time.time() - start_time) * 1000)
                    results[route_name] = {
                        "data": [],
                        "records_count": 0,
                        "status": "ERROR",
                        "error": str(e),
                        "duration_ms": duration_ms,
                        "started_at": started_at,
                    }
                    logger.error(f"[FCS] {route_name}: ERREUR — {e}")

        return results

    async def _fetch_route(
        self, client: httpx.AsyncClient, route: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Fetch une route FCS avec gestion du format {status, response}."""
        url = f"{self.BASE_URL}{route['endpoint']}"
        params = dict(route["params"])
        params["access_key"] = self.api_key

        response = await client.get(url, params=params)
        response.raise_for_status()
        data = response.json()

        if not data.get("status", False):
            msg = data.get("msg", "Unknown FCS API error")
            logger.warning(f"FCS API error: {msg}")
            return []

        response_data = data.get("response", [])

        if isinstance(response_data, dict):
            return [response_data]
        elif isinstance(response_data, list):
            return response_data
        return []
