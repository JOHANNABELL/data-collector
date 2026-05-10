import yfinance as yf
import pandas as pd
import time
import logging
from datetime import date, datetime, timezone
from src.models import PriceDaily, OilPrice, MarketSentiment, FxRate
from src.config_symbols import DAILY_PRICE_SYMBOLS, YFINANCE_SYMBOLS

logger = logging.getLogger(__name__)


class PriceCollector:
    """
    Collecte quotidienne des prix depuis yfinance.
    Remplace complètement Mansa pour price_daily.
    """

    def collect_all_prices(self, start_date: str,
                           db_session) -> dict:
        """
        Point d'entrée principal. Collecte tout en batch.
        yfinance supporte le téléchargement multi-symboles
        en une seule requête HTTP → très efficace.
        """
        results = {"inserted": 0, "errors": 0}

        # Téléchargement batch (1 seule requête pour N symboles)
        symbols = DAILY_PRICE_SYMBOLS
        logger.info(f"Téléchargement de {len(symbols)} symboles...")

        df = yf.download(
            tickers=symbols,
            start=start_date,
            auto_adjust=True,      # ajusté splits et dividendes
            progress=False,
            threads=True,          # parallèle
        )

        if df.empty:
            logger.error("yfinance a retourné un DataFrame vide")
            return results

        # Restructurer le DataFrame multi-symboles
        for symbol in symbols:
            try:
                sym_df = self._extract_symbol_df(df, symbol)
                if sym_df is None or sym_df.empty:
                    continue

                inserted = self._save_price_daily(sym_df, symbol,
                                                  db_session)
                results["inserted"] += inserted

            except Exception as e:
                logger.error(f"Erreur prix {symbol}: {e}")
                results["errors"] += 1

        db_session.commit()

        # Séparer oil prices et market sentiment
        self._save_oil_prices(df, db_session)
        self._save_market_sentiment(df, db_session)
        self._save_fx_rates(df, db_session)

        logger.info(f"Prix collectés: {results}")
        return results

    def _extract_symbol_df(self, df, symbol):
        """Extrait les colonnes d'un symbole depuis le DF multi-index."""
        try:
            if isinstance(df.columns, pd.MultiIndex):
                sym_df = df.xs(symbol, axis=1, level=1).dropna(how='all')
            else:
                sym_df = df.dropna(how='all')
            return sym_df
        except KeyError:
            return None

    def _save_price_daily(self, sym_df, symbol, db_session) -> int:
        """Sauvegarde dans price_daily avec upsert."""
        count = 0
        exchange_code = self._symbol_to_exchange(symbol)

        for idx, row in sym_df.iterrows():
            close_val = row.get("Close")
            if close_val is None or pd.isna(close_val):
                continue

            price = PriceDaily(
                date=idx.date(),
                symbol=symbol,
                exchange_code=exchange_code,
                open=float(row["Open"]) if not pd.isna(row.get("Open", float('nan'))) else None,
                high=float(row["High"]) if not pd.isna(row.get("High", float('nan'))) else None,
                low=float(row["Low"])  if not pd.isna(row.get("Low", float('nan'))) else None,
                close=float(close_val),
                volume=int(row["Volume"]) if not pd.isna(row.get("Volume", float('nan'))) else None,
                is_trading_day=True,
                data_quality="OK",
                source="openbb_yfinance",
                collected_at=datetime.now(timezone.utc),
            )
            db_session.merge(price)
            count += 1
        return count

    def _save_oil_prices(self, df, db_session):
        """Extrait Brent et Gold dans oil_prices."""
        brent_df = self._extract_symbol_df(df, "BZ=F")
        gold_df  = self._extract_symbol_df(df, "GC=F")
        nat_df   = self._extract_symbol_df(df, "NG=F")

        # Union des dates
        all_dates = set()
        for d in [brent_df, gold_df, nat_df]:
            if d is not None:
                all_dates.update(d.index)

        for idx in all_dates:
            oil = OilPrice(
                date=idx.date(),
                brent_usd=float(brent_df.loc[idx, "Close"]) if brent_df is not None and idx in brent_df.index else None,
                gold_usd= float(gold_df.loc[idx, "Close"])  if gold_df  is not None and idx in gold_df.index  else None,
                nat_gas_usd=float(nat_df.loc[idx, "Close"]) if nat_df   is not None and idx in nat_df.index   else None,
                source="openbb_yfinance",
                collected_at=datetime.now(timezone.utc),
            )
            db_session.merge(oil)
        db_session.commit()

    def _save_market_sentiment(self, df, db_session):
        """Extrait VIX dans market_sentiment."""
        vix_df = self._extract_symbol_df(df, "^VIX")
        if vix_df is None or vix_df.empty:
            return

        prev_vix = None
        for idx, row in vix_df.iterrows():
            vix_val = row.get("Close")
            if pd.isna(vix_val):
                continue

            sentiment = MarketSentiment(
                date=idx.date(),
                vix=float(vix_val),
                vix_change=float(vix_val - prev_vix) if prev_vix else None,
                source="openbb_yfinance",
                collected_at=datetime.now(timezone.utc),
            )
            db_session.merge(sentiment)
            prev_vix = vix_val
        db_session.commit()

    def _save_fx_rates(self, df, db_session):
        """Extrait les taux forex dans fx_rates."""
        FOREX_PAIRS = {
            "USDNGN=X": ("USD", "NGN"),
            "USDZAR=X": ("USD", "ZAR"),
            "USDXOF=X": ("USD", "XOF"),
            "USDKES=X": ("USD", "KES"),
            "USDGHS=X": ("USD", "GHS"),
            "EURUSD=X": ("EUR", "USD"),
        }
        for symbol, (base, quote) in FOREX_PAIRS.items():
            sym_df = self._extract_symbol_df(df, symbol)
            if sym_df is None or sym_df.empty:
                continue

            for idx, row in sym_df.iterrows():
                close = row.get("Close")
                if pd.isna(close):
                    continue

                # Note XOF: taux fixe à 655.957/EUR → obs_status 'FIXED'
                obs = "FIXED" if quote == "XOF" and base == "EUR" else ""

                rate = FxRate(
                    date=idx.date(),
                    base_currency=base,
                    quote_currency=quote,
                    rate_type="market",
                    rate=float(close),
                    obs_status=obs,
                    source="openbb_yfinance",
                    collected_at=datetime.now(timezone.utc),
                )
                db_session.merge(rate)
        db_session.commit()

    def _symbol_to_exchange(self, symbol: str) -> str:
        if symbol.endswith(".JO"):   return "JSE"
        if symbol.endswith(".LG"):   return "NGX"
        if symbol.endswith(".BRVM"): return "BRVM"
        if "=X" in symbol:           return "FOREX"
        if symbol in ("BZ=F","CL=F","GC=F","NG=F"): return "FOREX"
        if symbol.startswith("^"):   return "FOREX"
        return "UNKNOWN"
