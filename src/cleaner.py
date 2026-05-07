"""
Pipeline de nettoyage des données — Plateforme Financière Africaine.

Règles par source : OpenBB/yfinance, World Bank, FCS API.
Règles générales : UTC, USD, pourcentages, traçabilité.
"""

import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models import FxRate, MacroIndicator, WbRevision

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════
# WB indicators dont la valeur source est déjà en %
# (CPI = 8.2 signifie 8.2%, pas 0.082)
# ═══════════════════════════════════════════════════════════════
WB_PERCENT_INDICATORS = {
    "FP.CPI.TOTL.ZG",   # Inflation (CPI annual %)
    "NY.GDP.MKTP.KD.ZG", # GDP growth (annual %)
    "SL.UEM.TOTL.ZS",   # Unemployment (% of labor force)
    "FR.INR.RINR",       # Real interest rate (%)
    "NY.GDP.PETR.RT.ZS", # Oil rents (% of GDP)
    "FX.OWN.TOTL.ZS",   # Account ownership (%)
    "IT.NET.USER.ZS",    # Internet users (%)
    "FI.RES.TOTL.CD",    # Reserves — NOT a percent, in current USD
    "PA.NUS.FCRF",       # Official exchange rate — NOT a percent
    "BX.KLT.DINV.CD.WD", # FDI — NOT a percent, in current USD
}

# Indicateurs en % qui doivent être normalisés en divisant par 100
WB_NORMALIZE_TO_DECIMAL = {
    "FP.CPI.TOTL.ZG",
    "NY.GDP.MKTP.KD.ZG",
    "SL.UEM.TOTL.ZS",
    "FR.INR.RINR",
    "NY.GDP.PETR.RT.ZS",
    "FX.OWN.TOTL.ZS",
    "IT.NET.USER.ZS",
}


class DataCleaner:
    """Pipeline de nettoyage multi-source pour les données financières africaines."""

    def __init__(self, db_session: Optional[Session] = None):
        """
        Args:
            db_session: Session SQLAlchemy pour les opérations de détection
                        de révisions WB et de conversion USD.
        """
        self.db_session = db_session

    # ═══════════════════════════════════════════════════════════════
    # OPENBB / YFINANCE
    # ═══════════════════════════════════════════════════════════════

    def clean_openbb_prices(self, df: pd.DataFrame, currency: str = "USD") -> pd.DataFrame:
        """
        Nettoie les données de prix OpenBB/yfinance.

        Règles appliquées:
        - Gaps de trading marqués is_trading_day=False (pas d'interpolation)
        - split_ratio NULL → 1.0
        - dividend NULL → 0.0
        - Détection outliers (variation >50% en 1j) → data_quality='SUSPECT'
        - Normalisation USD si devise source connue
        """
        if df.empty:
            logger.warning("clean_openbb_prices: DataFrame vide reçu")
            return df

        df = df.copy()

        # ── Remplir split_ratio et dividend ──
        if "split_ratio" in df.columns:
            df["split_ratio"] = df["split_ratio"].fillna(1.0)
        else:
            df["split_ratio"] = 1.0

        if "dividend" in df.columns:
            df["dividend"] = df["dividend"].fillna(0.0)
        else:
            df["dividend"] = 0.0

        # ── Marquer les gaps de trading ──
        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"])
            df = df.sort_values("date")

            # Générer tous les jours ouvrés dans la plage
            if len(df) > 1:
                business_days = pd.bdate_range(
                    start=df["date"].min(), end=df["date"].max()
                )
                existing_dates = set(df["date"].dt.date)
                missing_dates = [d for d in business_days.date if d not in existing_dates]

                if missing_dates:
                    logger.info(
                        f"Détecté {len(missing_dates)} gaps de trading "
                        f"({df['date'].min().date()} → {df['date'].max().date()})"
                    )
                    # Créer des lignes pour les jours manquants
                    gap_rows = []
                    for d in missing_dates:
                        gap_row = {col: None for col in df.columns}
                        gap_row["date"] = pd.Timestamp(d)
                        gap_row["is_trading_day"] = False
                        gap_row["data_quality"] = "OK"
                        if "symbol" in df.columns:
                            gap_row["symbol"] = df["symbol"].iloc[0]
                        gap_rows.append(gap_row)

                    if gap_rows:
                        gaps_df = pd.DataFrame(gap_rows)
                        df = pd.concat([df, gaps_df], ignore_index=True)
                        df = df.sort_values("date").reset_index(drop=True)

        # ── Flag is_trading_day pour les lignes existantes ──
        if "is_trading_day" not in df.columns:
            df["is_trading_day"] = True
        df["is_trading_day"] = df["is_trading_day"].fillna(True)

        # ── Détecter les outliers ──
        df = self._detect_price_outliers(df)

        # ── Normaliser en USD ──
        if currency.upper() != "USD" and "close" in df.columns:
            df["close_local"] = df["close"]
            df = self._convert_to_usd(df, currency)
        elif "close" in df.columns:
            df["close_usd"] = df["close"]

        # ── Métadonnées ──
        df["source"] = "openbb_yfinance"
        df["collected_at"] = datetime.now(timezone.utc)

        return df

    def _detect_price_outliers(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Détecte les prix aberrants: close[t]/close[t-1] > 1.5 ou < 0.5.
        Marque data_quality='SUSPECT', ne supprime pas.
        """
        if "close" not in df.columns or len(df) < 2:
            return df

        if "data_quality" not in df.columns:
            df["data_quality"] = "OK"

        # Filtrer uniquement les jours de trading pour le calcul
        trading_mask = df.get("is_trading_day", pd.Series(True, index=df.index))
        trading_df = df[trading_mask == True].copy()  # noqa: E712

        if len(trading_df) < 2:
            return df

        close_vals = pd.to_numeric(trading_df["close"], errors="coerce")
        ratios = close_vals / close_vals.shift(1)

        suspect_idx = trading_df.index[
            (ratios > 1.5) | (ratios < 0.5)
        ]

        for idx in suspect_idx:
            prev_idx = trading_df.index[trading_df.index.get_loc(idx) - 1]
            logger.warning(
                f"Prix SUSPECT détecté: index={idx}, "
                f"close={df.loc[idx, 'close']}, "
                f"prev_close={df.loc[prev_idx, 'close']}, "
                f"ratio={ratios.loc[idx]:.4f}"
            )
            df.loc[idx, "data_quality"] = "SUSPECT"

        return df

    def _convert_to_usd(self, df: pd.DataFrame, currency: str) -> pd.DataFrame:
        """Convertit close en USD via fx_rates. Stocke close_local et close_usd."""
        if self.db_session is None:
            logger.warning(
                f"Pas de session DB pour la conversion {currency}→USD, "
                "close_usd sera NULL"
            )
            df["close_usd"] = None
            return df

        # Charger les taux de change depuis la BDD
        stmt = select(FxRate).where(
            FxRate.base_currency == "USD",
            FxRate.quote_currency == currency.upper(),
        )
        fx_rows = self.db_session.execute(stmt).scalars().all()

        if not fx_rows:
            logger.warning(f"Aucun taux de change USD/{currency} en BDD")
            df["close_usd"] = None
            return df

        fx_map = {r.date: float(r.rate) for r in fx_rows}

        def convert_row(row: pd.Series) -> Optional[float]:
            d = row["date"].date() if hasattr(row["date"], "date") else row["date"]
            rate = fx_map.get(d)
            if rate and rate != 0 and pd.notna(row["close"]):
                return float(row["close"]) / rate
            return None

        df["close_usd"] = df.apply(convert_row, axis=1)
        return df

    # ═══════════════════════════════════════════════════════════════
    # WORLD BANK
    # ═══════════════════════════════════════════════════════════════

    def clean_worldbank(
        self,
        records: List[Dict[str, Any]],
        indicator_code: str,
    ) -> pd.DataFrame:
        """
        Nettoie les données World Bank.

        Règles:
        - value NULL → stocker NULL (pas d'imputation)
        - obs_status stocké tel quel ('E', 'P', '')
        - date → YYYY-12-31
        - Détection des révisions via comparaison avec données existantes
        - Indicateurs % → divisés par 100 pour normalisation
        """
        if not records:
            logger.warning("clean_worldbank: aucun enregistrement reçu")
            return pd.DataFrame()

        ISO2_TO_ISO3 = {
            "NG": "NGA", "ZA": "ZAF", "GH": "GHA", "KE": "KEN", 
            "CM": "CMR", "SN": "SEN", "CI": "CIV", "EG": "EGP",
            "MA": "MAR", "DZ": "DZA", "TN": "TUN", "MU": "MUS"
        }

        rows = []
        for rec in records:
            # Extraire le pays
            country_info = rec.get("country", {})
            country_iso3 = country_info.get("id", "") if isinstance(country_info, dict) else ""
            
            # Conversion ISO2 -> ISO3 si nécessaire
            if len(country_iso3) == 2:
                country_iso3 = ISO2_TO_ISO3.get(country_iso3.upper(), country_iso3)

            # Extraire l'indicateur
            indicator_info = rec.get("indicator", {})
            ind_name = indicator_info.get("value", "") if isinstance(indicator_info, dict) else ""

            # Extraire la valeur — NULL explicite si absente
            raw_value = rec.get("value")
            value = None
            if raw_value is not None:
                try:
                    value = float(raw_value)
                except (ValueError, TypeError):
                    value = None

            # Normaliser les pourcentages WB → décimales
            value_normalized = None
            if value is not None and indicator_code in WB_NORMALIZE_TO_DECIMAL:
                value_normalized = value / 100.0

            # Date → YYYY-12-31
            year = rec.get("date", "")
            try:
                date = pd.Timestamp(f"{int(year)}-12-31").date()
            except (ValueError, TypeError):
                logger.warning(f"Date invalide ignorée: {year}")
                continue

            # obs_status
            obs_status = rec.get("obs_status", "")

            # Déterminer l'unité
            unit = "USD" if indicator_code in {"FI.RES.TOTL.CD", "BX.KLT.DINV.CD.WD"} else "%"
            if indicator_code == "PA.NUS.FCRF":
                unit = "LCU per USD"

            rows.append({
                "date": date,
                "country_iso3": country_iso3,
                "indicator_code": indicator_code,
                "indicator_name": ind_name,
                "value": value,
                "value_normalized": value_normalized,
                "unit": unit,
                "frequency": "annual",
                "obs_status": obs_status,
                "source": "worldbank",
                "collected_at": datetime.now(timezone.utc),
            })

        df = pd.DataFrame(rows)

        # ── Détecter les révisions ──
        if self.db_session is not None and not df.empty:
            self._detect_wb_revisions(df)

        return df

    def _detect_wb_revisions(self, new_data: pd.DataFrame) -> None:
        """Compare les nouvelles données WB avec les existantes et log les révisions."""
        for _, row in new_data.iterrows():
            if row["value"] is None:
                continue

            stmt = select(MacroIndicator).where(
                MacroIndicator.country_iso3 == row["country_iso3"],
                MacroIndicator.indicator_code == row["indicator_code"],
                MacroIndicator.date == row["date"],
            )
            existing = self.db_session.execute(stmt).scalar_one_or_none()

            if existing and existing.value is not None:
                old_val = float(existing.value)
                new_val = float(row["value"])

                if abs(old_val - new_val) > 1e-6:
                    pct = ((new_val - old_val) / abs(old_val)) * 100 if old_val != 0 else None
                    revision = WbRevision(
                        country_iso3=row["country_iso3"],
                        indicator_code=row["indicator_code"],
                        date=row["date"],
                        old_value=Decimal(str(old_val)),
                        new_value=Decimal(str(new_val)),
                        pct_change=Decimal(str(round(pct, 4))) if pct else None,
                    )
                    self.db_session.add(revision)
                    logger.info(
                        f"Révision WB détectée: {row['country_iso3']}/{row['indicator_code']}"
                        f" {row['date']}: {old_val} → {new_val} ({pct:.2f}%)"
                    )

            # Commit des révisions
        try:
            self.db_session.commit()
        except Exception as e:
            logger.error(f"Erreur commit révisions WB: {e}")
            self.db_session.rollback()

    # ═══════════════════════════════════════════════════════════════
    # FCS API
    # ═══════════════════════════════════════════════════════════════

    def clean_fcs(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Nettoie les données FCS API.

        Règles:
        - Aplatir active/previous: active.o→open, active.h→high, etc.
        - Convertir updateTime (string) en datetime UTC naive
        - Nettoyer ticker: "FCM:USDZAR" → pair="USDZAR", exchange="FCM"
        - Vérifier cohérence update (Unix ts) vs updateTime (±60s)
        """
        if not data:
            logger.warning("clean_fcs: données vides reçues")
            return {}

        result: Dict[str, Any] = {}

        # ── Aplatir active ──
        active = data.get("active", {})
        if isinstance(active, dict):
            result["open"] = self._safe_float(active.get("o"))
            result["high"] = self._safe_float(active.get("h"))
            result["low"] = self._safe_float(active.get("l"))
            result["close"] = self._safe_float(active.get("c"))
            result["volume"] = self._safe_int(active.get("v"))

        # ── Aplatir previous ──
        previous = data.get("previous", {})
        if isinstance(previous, dict):
            result["prev_open"] = self._safe_float(previous.get("o"))
            result["prev_high"] = self._safe_float(previous.get("h"))
            result["prev_low"] = self._safe_float(previous.get("l"))
            result["prev_close"] = self._safe_float(previous.get("c"))
            result["prev_volume"] = self._safe_int(previous.get("v"))

        # ── Convertir updateTime ──
        update_time_str = data.get("updateTime", "")
        update_ts = data.get("update")
        parsed_time = None

        if update_time_str:
            try:
                parsed_time = datetime.strptime(update_time_str, "%Y-%m-%d %H:%M:%S")
                result["update_time"] = parsed_time
            except ValueError:
                logger.warning(f"Format updateTime invalide: {update_time_str}")
                result["update_time"] = None

        # ── Vérifier cohérence Unix ts vs updateTime ──
        if update_ts and parsed_time:
            try:
                ts_datetime = datetime.utcfromtimestamp(int(update_ts))
                diff_seconds = abs((ts_datetime - parsed_time).total_seconds())
                if diff_seconds > 60:
                    logger.warning(
                        f"Incohérence FCS: update={update_ts} ({ts_datetime}) "
                        f"vs updateTime={update_time_str} (diff={diff_seconds:.0f}s). "
                        f"Utilisation de updateTime."
                    )
            except (ValueError, OSError):
                logger.warning(f"Unix timestamp invalide: {update_ts}")

        # ── Nettoyer le ticker ──
        raw_ticker = data.get("s", data.get("symbol", ""))
        if ":" in raw_ticker:
            parts = raw_ticker.split(":", 1)
            result["exchange"] = parts[0]
            result["pair"] = parts[1]
        else:
            result["exchange"] = None
            result["pair"] = raw_ticker

        # ── Métadonnées ──
        result["source"] = "fcs_api"
        result["collected_at"] = datetime.now(timezone.utc)

        return result

    # ═══════════════════════════════════════════════════════════════
    # RÈGLES GÉNÉRALES
    # ═══════════════════════════════════════════════════════════════

    def apply_general_rules(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """
        Applique les règles générales transversales.

        - Toutes les dates en UTC
        - collected_at TIMESTAMPTZ ajouté
        - source VARCHAR(50) ajouté
        - Pourcentages → décimaux (sauf WB déjà traité)
        """
        if df.empty:
            return df

        df = df.copy()

        # ── Source ──
        if "source" not in df.columns:
            df["source"] = source

        # ── collected_at ──
        if "collected_at" not in df.columns:
            df["collected_at"] = datetime.now(timezone.utc)

        # ── Dates en UTC ──
        for col in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                if df[col].dt.tz is None:
                    df[col] = df[col].dt.tz_localize("UTC")

        return df

    # ═══════════════════════════════════════════════════════════════
    # UTILITAIRES
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def _safe_float(val: Any) -> Optional[float]:
        """Conversion sûre en float."""
        if val is None:
            return None
        try:
            return float(val)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _safe_int(val: Any) -> Optional[int]:
        """Conversion sûre en int."""
        if val is None:
            return None
        try:
            return int(float(val))
        except (ValueError, TypeError):
            return None
