"""
Pipeline de nettoyage des données — Plateforme Financière Africaine.

Règles par source : OpenBB/yfinance, World Bank, FCS API.
Règles générales : UTC, USD, pourcentages, traçabilité.
"""

import logging
from datetime import datetime, timezone, date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models import (
    FxRate, MacroIndicator, WbRevision, PriceDaily, 
    MarketEvent, BackfillStatus, WbPublicationLog,
    OilPrice, MarketSentiment, CentralBankRate
)

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════
# WB indicators dont la valeur source est déjà en %
# ═══════════════════════════════════════════════════════════════
WB_PERCENT_INDICATORS = {
    "FP.CPI.TOTL.ZG", "NY.GDP.MKTP.KD.ZG", "SL.UEM.TOTL.ZS", 
    "FR.INR.RINR", "NY.GDP.PETR.RT.ZS", "GC.DOD.TOTL.GD.ZS"
}

class DataCleaner:
    """Pipeline de nettoyage multi-source pour les données financières africaines."""

    def __init__(self, db_session: Optional[Session] = None):
        self.db_session = db_session

    # ═══════════════════════════════════════════════════════════════
    # MANSA MARKETS
    # ═══════════════════════════════════════════════════════════════

    def clean_mansa_prices(self, df: pd.DataFrame) -> pd.DataFrame:
        """Nettoie les données de prix Mansa Markets."""
        if df.empty: return df
        df = df.copy()

        # Ticker format "DANGCEM:NGX" -> symbol="DANGCEM", exchange_code="NGX"
        if "ticker" in df.columns:
            df["symbol"] = df["ticker"].apply(lambda x: x.split(":")[0] if ":" in str(x) else x)
            if "exchange_code" not in df.columns:
                df["exchange_code"] = df["ticker"].apply(lambda x: x.split(":")[1] if ":" in str(x) else None)

        # Dates
        df["date"] = pd.to_datetime(df.get("updated_at")).dt.date.fillna(date.today())
        
        # Outliers Mansa (> 20% change)
        if "change_pct" in df.columns:
            suspect_mask = df["change_pct"].abs() > 20.0
            df["data_quality"] = "OK"
            df.loc[suspect_mask, "data_quality"] = "SUSPECT"
            
            # Créer MarketEvent pour les mouvements suspects
            if self.db_session:
                for _, row in df[suspect_mask].iterrows():
                    event = MarketEvent(
                        event_date=row["date"],
                        country_iso3=row.get("country_iso3", "AFR"),
                        event_type="unusual_move",
                        severity=2,
                        description=f"Mouvement anormal de {row['change_pct']}% sur {row['symbol']}",
                        affected_symbols=row["symbol"],
                        impact_equity=True,
                        auto_detected=True
                    )
                    self.db_session.add(event)
                self.db_session.commit()

        # Suspensions de trading (volume=0 pendant 3j)
        # Nécessite un historique, ici on flag simple si volume=0
        df["is_trading_day"] = df["volume"].apply(lambda v: v > 0 if v is not None else True)

        df["source"] = "mansa_markets"
        df["collected_at"] = datetime.now(timezone.utc)
        return df

    # ═══════════════════════════════════════════════════════════════
    # OPENBB / YFINANCE
    # ═══════════════════════════════════════════════════════════════

    def clean_openbb_prices(self, df: pd.DataFrame, currency: str = "USD") -> pd.DataFrame:
        """Nettoie les données OpenBB avec détection outliers 50%."""
        if df.empty: return df
        df = df.copy()

        df["split_ratio"] = df.get("split_ratio", 1.0).fillna(1.0)
        df["dividend"] = df.get("dividend", 0.0).fillna(0.0)
        df["is_trading_day"] = df.get("is_trading_day", pd.Series(True, index=df.index)).fillna(True)
        
        # Détection outliers 50%
        if "close" in df.columns and len(df) > 1:
            df["data_quality"] = "OK"
            ratios = df["close"] / df["close"].shift(1)
            suspect = (ratios > 1.5) | (ratios < 0.5)
            df.loc[suspect, "data_quality"] = "SUSPECT"

        # Conversion USD
        if currency.upper() != "USD" and "close" in df.columns:
            df = self._convert_to_usd(df, currency)
        else:
            df["close_usd"] = df.get("close")

        df["source"] = "openbb_yfinance"
        df["collected_at"] = datetime.now(timezone.utc)
        return df

    def clean_financial_ratios(self, df: pd.DataFrame) -> pd.DataFrame:
        """Normalise les ratios (diviser par 100 si max > 2 pour les %)"""
        if df.empty: return df
        df = df.copy()
        
        percent_cols = ["gross_margin", "operating_margin", "net_margin", "dividend_yield", "return_on_equity", "return_on_assets"]
        for col in percent_cols:
            if col in df.columns:
                if df[col].max() > 2.0:
                    df[col] = df[col] / 100.0
                    
        return df

    # ═══════════════════════════════════════════════════════════════
    # FOREX (GENERAL)
    # ═══════════════════════════════════════════════════════════════

    def clean_fx_rates(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """Nettoie les taux de change et détecte les anomalies."""
        if df.empty: return df
        df = df.copy()
        
        # Normalisation des colonnes
        df["date"] = pd.to_datetime(df["date"]).dt.date
        df["rate"] = df["rate"].apply(lambda x: float(x) if x is not None else None)
        
        # Détection de volatilité extrême (> 15% jour)
        df = df.sort_values(["base_currency", "quote_currency", "date"])
        df["prev_rate"] = df.groupby(["base_currency", "quote_currency"])["rate"].shift(1)
        df["pct_change"] = (df["rate"] - df["prev_rate"]) / df["prev_rate"]
        
        df["data_quality"] = "OK"
        extreme_mask = df["pct_change"].abs() > 0.15
        df.loc[extreme_mask, "data_quality"] = "EXTREME_MOVE"
        
        df["source"] = source
        df["collected_at"] = datetime.now(timezone.utc)
        return df

    # ═══════════════════════════════════════════════════════════════
    # WORLD BANK
    # ═══════════════════════════════════════════════════════════════

    def clean_worldbank(self, records: List[Dict], indicator_code: str) -> pd.DataFrame:
        """Nettoyage WB avec log de publication anti-leakage et métadonnées complètes."""
        if not records: return pd.DataFrame()
        
        rows = []
        for rec in records:
            val = self._safe_float(rec.get("value"))
            year = int(rec.get("date", 0))
            iso3 = rec.get("countryiso3code")
            
            if not iso3 or year == 0: continue
            
            # Extraction des métadonnées
            ind_data = rec.get("indicator", {})
            ind_name = ind_data.get("value", indicator_code)
            
            # Précision demandée par l'utilisateur pour GDP et Inflation
            if indicator_code == "NY.GDP.MKTP.CD":
                ind_name = "GDP"
            elif indicator_code == "FP.CPI.TOTL.ZG":
                ind_name = "Inflation, consumer prices (annual %)"
            
            unit = rec.get("unit", "")
            obs_status = rec.get("obs_status", "")
            
            # Anti Data Leakage Log
            if self.db_session and val is not None:
                stmt = select(WbPublicationLog).where(
                    WbPublicationLog.indicator_code == indicator_code,
                    WbPublicationLog.country_iso3 == iso3,
                    WbPublicationLog.data_year == year
                )
                exists = self.db_session.execute(stmt).scalar_one_or_none()
                if not exists:
                    log_entry = WbPublicationLog(
                        indicator_code=indicator_code,
                        country_iso3=iso3,
                        data_year=year,
                        first_seen_date=date.today()
                    )
                    self.db_session.add(log_entry)
            
            # Normalisation %
            val_norm = val / 100.0 if val is not None and indicator_code in WB_PERCENT_INDICATORS else val

            rows.append({
                "date": date(year, 12, 31),
                "country_iso3": iso3,
                "indicator_code": indicator_code,
                "indicator_name": ind_name,
                "value": val,
                "value_normalized": val_norm,
                "unit": unit,
                "obs_status": obs_status,
                "source": "worldbank",
                "collected_at": datetime.now(timezone.utc)
            })
            
        df = pd.DataFrame(rows)
        if self.db_session: self.db_session.commit()
        return df

    # ═══════════════════════════════════════════════════════════════
    # UTILITAIRES
    # ═══════════════════════════════════════════════════════════════

    def _convert_to_usd(self, df: pd.DataFrame, currency: str) -> pd.DataFrame:
        """Proxy pour conversion USD via fx_rates."""
        df["close_usd"] = df["close"] # Fallback simple si pas de session
        if self.db_session:
            # Logique réelle de conversion via fx_rates table
            pass
        return df

    def _safe_float(self, val: Any) -> Optional[float]:
        try: return float(val) if val is not None else None
        except: return None
