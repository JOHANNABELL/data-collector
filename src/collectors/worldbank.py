"""
Collecteur World Bank API — Plateforme Financière Africaine.

12 routes (5 originales + 7 nouvelles A-G).
Gestion de la pagination automatique, format [0]/[1], gapfill=Y.
"""

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

# Timeout pour les requêtes HTTP
REQUEST_TIMEOUT = 30.0


class WorldBankCollector:
    """Collecteur de données World Bank avec pagination automatique."""

    BASE_URL = "https://api.worldbank.org/v2"
    SEARCH_URL = "https://search.worldbank.org/api/v3/wds"

    # ═══ Définition des routes ═══
    ROUTES: List[Dict[str, Any]] = [
        # ── Routes originales ──
        {
            "name": "Country — Nigeria",
            "endpoint": "/country/NGA",
            "params": {"format": "json"},
            "type": "country",
        },
        {
            "name": "Multi-pays africains — PIB",
            "endpoint": "/country/NGA;ZAF;GHA;KEN;CMR/indicator/NY.GDP.MKTP.CD",
            "params": {"format": "json", "mrv": "10"},
            "type": "indicator",
        },
        {
            "name": "Multi-indicateurs simultanés",
            "endpoint": "/country/NGA;ZAF/indicator/NY.GDP.MKTP.CD;FP.CPI.TOTL.ZG",
            "params": {"format": "json", "source": "2", "mrv": "5"},
            "type": "indicator",
        },
        {
            "name": "Gapfill — CPI multi-pays",
            "endpoint": "/country/NGA;GHA;CMR/indicator/FP.CPI.TOTL.ZG",
            "params": {"format": "json", "mrv": "7", "gapfill": "Y"},
            "type": "indicator",
        },
        {
            "name": "Documents — marchés financiers Nigeria",
            "endpoint": None,  # uses SEARCH_URL
            "url": "https://search.worldbank.org/api/v3/wds",
            "params": {
                "format": "json",
                "qterm": "nigeria stock market",
                "rows": "10",
                "fl": "docdt,display_title,pdfurl",
            },
            "type": "document",
        },
        # ── Route A — Réserves de change (CRITIQUE) ──
        {
            "name": "Réserves de change — Afrique",
            "endpoint": "/country/NGA;ZAF;GHA;KEN;SEN/indicator/FI.RES.TOTL.CD",
            "params": {"format": "json", "mrv": "15", "gapfill": "Y"},
            "type": "indicator",
            "indicator_code": "FI.RES.TOTL.CD",
            "priority": "CRITICAL",
        },
        # ── Route B — Taux de change officiel ──
        {
            "name": "Taux de change officiel — cross-validation",
            "endpoint": "/country/NGA;ZAF;GHA;KEN/indicator/PA.NUS.FCRF",
            "params": {"format": "json", "mrv": "15", "gapfill": "Y"},
            "type": "indicator",
            "indicator_code": "PA.NUS.FCRF",
        },
        # ── Route C — IDE entrants ──
        {
            "name": "IDE entrants — flux capitaux Afrique",
            "endpoint": "/country/NGA;ZAF;GHA;SEN;KEN;CIV/indicator/BX.KLT.DINV.CD.WD",
            "params": {"format": "json", "mrv": "20", "gapfill": "Y"},
            "type": "indicator",
            "indicator_code": "BX.KLT.DINV.CD.WD",
        },
        # ── Route D — Taux d'intérêt réel ──
        {
            "name": "Taux d'intérêt réel — différentiel",
            "endpoint": "/country/NGA;ZAF;GHA;KEN/indicator/FR.INR.RINR",
            "params": {"format": "json", "mrv": "15", "gapfill": "Y"},
            "type": "indicator",
            "indicator_code": "FR.INR.RINR",
        },
        # ── Route E — Rente pétrolière Nigeria ──
        {
            "name": "Rente pétrolière Nigeria — proxy pétrole",
            "endpoint": "/country/NGA/indicator/NY.GDP.PETR.RT.ZS",
            "params": {"format": "json", "mrv": "25", "gapfill": "Y"},
            "type": "indicator",
            "indicator_code": "NY.GDP.PETR.RT.ZS",
        },
        # ── Route F — Bancarisation mobile ──
        {
            "name": "Bancarisation mobile — maturité marchés",
            "endpoint": "/country/NGA;ZAF;GHA;KEN;SEN/indicator/FX.OWN.TOTL.ZS",
            "params": {"format": "json", "mrv": "10", "gapfill": "Y"},
            "type": "indicator",
            "indicator_code": "FX.OWN.TOTL.ZS",
        },
        # ── Route G — Accès internet ──
        {
            "name": "Accès internet — proxy digitalisation",
            "endpoint": "/country/NGA;ZAF;GHA;KEN;SEN;CIV/indicator/IT.NET.USER.ZS",
            "params": {"format": "json", "mrv": "15", "gapfill": "Y"},
            "type": "indicator",
            "indicator_code": "IT.NET.USER.ZS",
        },
    ]

    async def collect_all(self) -> Dict[str, Any]:
        """
        Exécute toutes les routes et retourne les résultats collectés.

        Returns:
            Dict avec clé = nom de route, valeur = liste d'enregistrements.
        """
        results: Dict[str, Any] = {}

        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            for route in self.ROUTES:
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
                        "route_config": route,
                    }
                    logger.info(
                        f"[WB] {route_name}: {results[route_name]['records_count']} "
                        f"enregistrements en {duration_ms}ms"
                    )

                except Exception as e:
                    duration_ms = int((time.time() - start_time) * 1000)
                    results[route_name] = {
                        "data": [],
                        "records_count": 0,
                        "status": "ERROR",
                        "error": str(e),
                        "duration_ms": duration_ms,
                        "started_at": started_at,
                        "route_config": route,
                    }
                    logger.error(f"[WB] {route_name}: ERREUR — {e}")

        return results

    async def collect_route(self, route_name: str) -> Optional[Dict[str, Any]]:
        """Collecte une seule route par nom."""
        route = next((r for r in self.ROUTES if r["name"] == route_name), None)
        if not route:
            logger.error(f"Route inconnue: {route_name}")
            return None

        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            data = await self._fetch_route(client, route)
            return {"data": data, "records_count": len(data) if isinstance(data, list) else 0}

    async def _fetch_route(
        self, client: httpx.AsyncClient, route: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Fetch une route avec gestion du format [0]/[1] et pagination."""
        route_type = route.get("type", "indicator")

        if route_type == "document":
            return await self._fetch_documents(client, route)

        url = f"{self.BASE_URL}{route['endpoint']}"
        params = dict(route["params"])

        # Pagination automatique
        all_records: List[Dict[str, Any]] = []
        page = 1
        total_pages = 1

        while page <= total_pages:
            params["page"] = str(page)
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

            # Format WB standard : [metadata, records]
            if isinstance(data, list) and len(data) == 2:
                metadata = data[0]
                records = data[1] or []

                if page == 1 and isinstance(metadata, dict):
                    total_pages = metadata.get("pages", 1)
                    total_records = metadata.get("total", 0)
                    logger.debug(
                        f"Pagination: page {page}/{total_pages}, "
                        f"total={total_records}"
                    )

                all_records.extend(records)
            else:
                logger.warning(f"Format inattendu pour {route['name']}: {type(data)}")
                break

            page += 1

        return all_records

    async def _fetch_documents(
        self, client: httpx.AsyncClient, route: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Fetch des documents WB (format différent)."""
        url = route.get("url", self.SEARCH_URL)
        params = dict(route["params"])

        response = await client.get(url, params=params)
        response.raise_for_status()
        data = response.json()

        if isinstance(data, dict) and "documents" in data:
            docs = data["documents"]
            if isinstance(docs, dict):
                return list(docs.values())
        return []
