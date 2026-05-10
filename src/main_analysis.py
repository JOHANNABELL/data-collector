"""
CLI principal — Plateforme Financière Africaine.

Commandes :
  python main_analysis.py collect --source worldbank|openbb|fcs|all
  python main_analysis.py clean --source all
  python main_analysis.py analyze --output reports/
  python main_analysis.py full-pipeline
"""

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path
import yaml
from typing import Any, Dict, List, Optional
from decimal import Decimal
from datetime import datetime, date
from dotenv import load_dotenv

# ── Bootstrap : ajouter la racine du projet au path AVANT tout import src.*
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# ── Chemins absolus depuis src/config.py ──
from src.config import PROJECT_ROOT, RAW_DIR, REPORTS_DIR, LOGS_DIR, ENV_FILE, CONFIG_FILE  # noqa: E402

load_dotenv(ENV_FILE)

# ── Logging ──
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s — %(name)s — %(levelname)s — %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(str(LOGS_DIR / "africa_platform.log"), encoding="utf-8")
        if LOGS_DIR.exists() else logging.StreamHandler(),
    ],
)
logger = logging.getLogger("africa_platform")


def load_config() -> dict:
    """Charge la configuration YAML."""
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    logger.warning(f"Fichier de config non trouvé: {CONFIG_FILE}")
    return {}


from src.database import get_db_session


def save_to_db(session, df, model_class, unique_cols):
    """Insère ou met à jour les données dans la BDD (UPSERT)."""
    if df.empty:
        return 0
    
    from sqlalchemy.dialects.postgresql import insert
    
    records = df.to_dict(orient="records")
    count = 0
    
    # Pré-vérification pour MacroIndicator pour éviter ForeignKeyViolation
    if model_class.__tablename__ == "macro_indicators":
        from src.models import Country
        unique_countries = df["country_iso3"].unique()
        for iso3 in unique_countries:
            # Chercher par iso3 et non par la PK integer 'id'
            existing = session.query(Country).filter_by(iso3=iso3).first()
            if not existing:
                logger.info(f"Création automatique du pays manquant: {iso3}")
                new_country = Country(iso3=iso3, name=f"Country {iso3}", region="Africa")
                session.add(new_country)
        session.commit()

    for rec in records:
        stmt = insert(model_class).values(rec)
        # Gérer le conflit sur les clés uniques (UPSERT)
        update_dict = {c.name: stmt.excluded[c.name] for c in model_class.__table__.columns if c.name not in unique_cols and c.name != 'id'}
        
        if update_dict:
            stmt = stmt.on_conflict_do_update(
                index_elements=unique_cols,
                set_=update_dict
            )
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=unique_cols)
            
        session.execute(stmt)
        count += 1
    
    session.commit()
    return count


def archive_raw_data(source: str, route_name: str, data: Any) -> str:
    """
    Sauvegarde les données brutes en JSON dans RAW_DIR/{source}/{timestamp}/.
    Le dossier RAW_DIR doit exister (configuré dans DATA_RAW_DIR du .env ou via src/config.py).
    Si absent, l'archivage est ignoré silencieusement.
    """
    import json

    # Priorité : variable d'env explicite, sinon RAW_DIR du config
    raw_dir_str = os.getenv("DATA_RAW_DIR")
    raw_dir = (RAW_DIR if raw_dir_str is None else __import__('pathlib').Path(raw_dir_str))

    if not raw_dir.is_dir():
        logger.debug(f"Répertoire d'archivage absent ({raw_dir}) — JSON ignoré.")
        return ""

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    source_dir = raw_dir / source / timestamp

    try:
        source_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        logger.error(f"Impossible de créer {source_dir}: {e}")
        return ""

    safe_name = "".join([c if c.isalnum() else "_" for c in route_name])
    filepath = source_dir / f"{safe_name}.json"

    try:
        with filepath.open("w", encoding="utf-8") as f:
            if hasattr(data, "to_dict"):
                json.dump(data.to_dict(orient="records"), f, indent=2, default=str)
            else:
                json.dump(data, f, indent=2, default=str)
        logger.info(f"Archivé : {filepath}")
        return str(filepath)
    except Exception as e:
        logger.error(f"Erreur écriture JSON {filepath}: {e}")
        return ""


# ═══════════════════════════════════════════════════════════════
# COMMANDE : collect
# ═══════════════════════════════════════════════════════════════

async def cmd_collect(source: str) -> dict:
    """Collecte les données depuis les sources spécifiées."""
    from src.models import DataCollectionLog
    session = get_db_session()
    
    log_entry = DataCollectionLog(
        source=source,
        status="RUNNING",
        started_at=datetime.now()
    )
    if session:
        session.add(log_entry)
        session.commit()

    results = {}

    if source in ("mansa", "all"):
        logger.info("═══ Collecte Mansa Markets ═══")
        from src.collectors.mansa_collector import MansaCollector
        mc = MansaCollector()
        try:
            # 1. Prices du jour
            prices = await mc.collect_all_exchanges()
            archive_raw_data("mansa", "daily_prices", prices)
            results["mansa_prices"] = {"data": prices, "status": "SUCCESS", "records_count": len(prices)}
            
            # 2. Movers
            movers = await mc.collect_pan_african_movers()
            archive_raw_data("mansa", "pan_african_movers", movers)
            
            # 3. Forex
            fx = await mc.collect_forex_rates()
            archive_raw_data("mansa", "forex_rates", fx)
            results["mansa_forex"] = {"data": fx, "status": "SUCCESS", "records_count": len(fx)}
            
        except Exception as e:
            logger.error(f"Erreur collecte Mansa: {e}")
        finally:
            await mc.close()

    if source in ("worldbank", "all"):
        logger.info("═══ Collecte World Bank ═══")
        from src.collectors.worldbank import WorldBankCollector
        wb = WorldBankCollector()
        wb_results = await wb.collect_all()
        for route_name, route_data in wb_results.items():
            data = route_data.get("data", route_data)
            archive_raw_data("worldbank", route_name, data)
        results["worldbank"] = wb_results
        await wb.close()

    if source in ("openbb", "all"):
        logger.info("═══ Collecte OpenBB ═══")
        from src.collectors.openbb_collector import OpenBBCollector
        obb = OpenBBCollector()
        if obb.is_available:
            obb_results = await obb.collect_all()
            for key, data in obb_results.items():
                archive_raw_data("openbb", key, data)
            results["openbb"] = obb_results
        else:
            logger.warning("OpenBB SDK non disponible")

    if session:
        log_entry.status = "SUCCESS"
        log_entry.completed_at = datetime.now()
        session.commit()
        session.close()

    return results


# ═══════════════════════════════════════════════════════════════
# COMMANDES : News & Sentiment
# ═══════════════════════════════════════════════════════════════

async def cmd_collect_news(source: str):
    """Collecte les news depuis RSS et/ou NewsData.io."""
    session = get_db_session()
    if not session: return
    
    total = 0
    
    if source in ("rss", "all"):
        from src.collectors.rss_collector import RssCollector
        collector = RssCollector(session)
        cnt = collector.collect_all()
        logger.info(f"Collecte RSS terminée: {cnt} nouveaux articles.")
        total += cnt
        
    if source in ("newsdata", "all"):
        import os
        api_key = os.getenv("NEWSDATA_API_KEY")
        if api_key:
            from src.collectors.newsdata_collector import NewsdataCollector
            collector = NewsdataCollector(api_key, session)
            cnt = collector.collect_all()
            logger.info(f"Collecte NewsData terminée: {cnt} nouveaux articles.")
            total += cnt
        else:
            logger.warning("NEWSDATA_API_KEY non trouvée dans .env")
            
    session.close()
    return total

def cmd_compute_sentiment(target_date_str: str):
    """Calcule les agrégats de sentiment pour une date."""
    session = get_db_session()
    if not session: return
    
    from src.nlp.sentiment_aggregator import SentimentAggregator
    target_date = datetime.strptime(target_date_str, "%Y-%m-%d").date()
    agg = SentimentAggregator(session)
    cnt = agg.compute_daily_sentiment(target_date)
    
    session.close()
    return cnt

def cmd_check_quota():
    """Affiche les crédits NewsData utilisés aujourd'hui."""
    session = get_db_session()
    if not session: return
    
    from sqlalchemy import text
    query = text("SELECT * FROM news_api_credits_today")
    rows = session.execute(query).fetchall()
    
    print("\n--- NewsData.io Quota Today ---")
    if not rows:
        print("Aucune utilisation enregistrée aujourd'hui.")
    else:
        for r in rows:
            print(f"Source: {r.source}")
            print(f"  Crédits consommés : {r.credits_consumed}")
            print(f"  Crédits restants   : {r.credits_remaining}")
            print(f"  Total articles    : {r.total_articles}")
            print(f"  Nombre requêtes   : {r.request_count}")
            print("-" * 30)
    
    session.close()


# ═══════════════════════════════════════════════════════════════
# COMMANDE : backfill
# ═══════════════════════════════════════════════════════════════

async def cmd_backfill(tickers: List[str], exchanges: List[str], from_date: str):
    """Effectue un backfill historique pour une liste de tickers."""
    from src.collectors.mansa_collector import MansaCollector
    from src.models import PriceDaily, BackfillStatus
    from src.cleaner import DataCleaner
    
    session = get_db_session()
    if not session: return
    
    mc = MansaCollector()
    cleaner = DataCleaner(db_session=session)
    
    for ticker, exchange in zip(tickers, exchanges):
        # Vérifier si déjà fait
        existing = session.query(BackfillStatus).filter_by(ticker=ticker, exchange=exchange).first()
        if existing:
            logger.info(f"Skipping backfill pour {ticker}:{exchange} (déjà fait le {existing.completed_at})")
            continue
            
        logger.info(f"Backfill historique pour {ticker}:{exchange} depuis {from_date}")
        df = await mc.backfill_historical(ticker, exchange, from_date)
        
        if not df.empty:
            df_cleaned = cleaner.clean_mansa_prices(df)
            cnt = save_to_db(session, df_cleaned, PriceDaily, ["date", "symbol"])
            
            # Enregistrer le statut
            status = BackfillStatus(
                ticker=ticker,
                exchange=exchange,
                source="mansa",
                from_date=datetime.strptime(from_date, "%Y-%m-%d").date(),
                records_count=cnt
            )
            session.merge(status)
            session.commit()
            logger.info(f"Backfill terminé: {cnt} records insérés.")
            
    await mc.close()
    session.close()


# ═══════════════════════════════════════════════════════════════
# COMMANDE : clean
# ═══════════════════════════════════════════════════════════════

def cmd_clean(source: str, collected_data: dict = None) -> dict:
    """Nettoie les données collectées et insère en BDD."""
    from src.cleaner import DataCleaner
    from src.models import PriceDaily, FxRate, MacroIndicator, OilPrice, MarketSentiment
    import pandas as pd

    session = get_db_session()
    cleaner = DataCleaner(db_session=session)
    cleaned = {}

    if not collected_data: return {}

    # 1. Mansa Prices
    if "mansa_prices" in collected_data:
        df = collected_data["mansa_prices"]["data"]
        df_c = cleaner.clean_mansa_prices(df)
        if session:
            cnt = save_to_db(session, df_c, PriceDaily, ["date", "symbol"])
            logger.info(f"Inséré Mansa Prices: {cnt} lignes")

    # 2. World Bank
    if "worldbank" in collected_data:
        for code, res in collected_data["worldbank"].items():
            if res["status"] == "SUCCESS":
                if code.startswith("documents"):
                    # Traiter les documents
                    from src.doc_processor import DocumentProcessor
                    proc = DocumentProcessor(db_session=session)
                    docs = res["data"]
                    for d in docs:
                        if d and d.get("id"):
                            import asyncio
                            try:
                                loop = asyncio.get_running_loop()
                                loop.create_task(proc.process_wb_document(d))
                            except RuntimeError:
                                asyncio.run(proc.process_wb_document(d))
                            except Exception as e:
                                logger.error(f"Erreur traitement document {d.get('id')}: {e}")
                else:
                    df = cleaner.clean_worldbank(res["data"], code)
                    if session:
                        cnt = save_to_db(session, df, MacroIndicator, ["date", "country_iso3", "indicator_code"])
                        logger.info(f"Inséré WB {code}: {cnt} lignes")

    # 3. OpenBB
    if "openbb" in collected_data:
        obb_res = collected_data["openbb"]
        for key, res in obb_res.items():
            df = res["data"]
            if not isinstance(df, pd.DataFrame) or df.empty: continue
            
            if key.startswith("commodity"):
                df_db = pd.DataFrame()
                df_db["date"] = pd.to_datetime(df.index).date
                df_db["oil_type"] = key.split("_")[1].upper()
                df_db["price"] = df["close"]
                df_db["currency"] = "USD"
                df_db["source"] = "openbb"
                if session:
                    save_to_db(session, df_db, OilPrice, ["date", "oil_type"])
            elif key == "vix":
                df_db = pd.DataFrame()
                df_db["date"] = pd.to_datetime(df.index).date
                df_db["indicator_name"] = "VIX"
                df_db["value"] = df["close"]
                df_db["source"] = "openbb"
                if session:
                    save_to_db(session, df_db, MarketSentiment, ["date", "indicator_name"])
            elif key.startswith("forex"):
                pair = key.split("_")[1].upper() # ex: USDNGN
                df_db = pd.DataFrame()
                df_db["date"] = pd.to_datetime(df.index).date
                df_db["base_currency"] = pair[:3]
                df_db["quote_currency"] = pair[3:]
                df_db["rate"] = df["close"]
                df_db["rate_type"] = "official"
                
                df_cleaned = cleaner.clean_fx_rates(df_db, source="openbb_yfinance")
                if session:
                    save_to_db(session, df_cleaned, FxRate, ["date", "base_currency", "quote_currency", "rate_type"])
            elif key.startswith("equity"):
                df_c = cleaner.clean_openbb_prices(df)
                if session:
                    save_to_db(session, df_c, PriceDaily, ["date", "symbol"])

    # 4. FCS API
    if "fcs" in collected_data:
        fcs_res = collected_data["fcs"]
        for route, res in fcs_res.items():
            df = pd.DataFrame(res["data"]) if isinstance(res["data"], list) else pd.DataFrame()
            if df.empty: continue
            
            if "Forex" in route:
                fx_rows = []
                for _, row in df.iterrows():
                    sym = row.get("symbol", "")
                    if "/" in sym:
                        base, quote = sym.split("/")
                    else:
                        base, quote = sym[:3], sym[3:]
                    
                    fx_rows.append({
                        "date": pd.to_datetime(row.get("date", datetime.now())).date(),
                        "base_currency": base,
                        "quote_currency": quote,
                        "rate": row.get("price", 0),
                        "rate_type": "official"
                    })
                
                if fx_rows:
                    df_fx = pd.DataFrame(fx_rows)
                    df_cleaned = cleaner.clean_fx_rates(df_fx, source="fcs_api")
                    if session:
                        save_to_db(session, df_cleaned, FxRate, ["date", "base_currency", "quote_currency", "rate_type"])
                logger.info(f"Inséré FCS Forex {route}")
            
            elif "Stock" in route:
                for _, row in df.iterrows():
                    price_entry = PriceDaily(
                        date=pd.to_datetime(row.get("date", datetime.now())).date(),
                        symbol=row.get("symbol", "UNKNOWN"),
                        close=Decimal(str(row.get("price", 0))),
                        volume=int(row.get("volume", 0)) if row.get("volume") else None,
                        source="fcs_api"
                    )
                    if session: session.merge(price_entry)
                if session: session.commit()
                logger.info(f"Inséré FCS Stocks {route}")

    # 5. Mansa Forex
    if "mansa_forex" in collected_data:
        fx_data = collected_data["mansa_forex"]["data"]
        if fx_data:
            for item in fx_data:
                # Mansa format: {base, quote, rate, ...}
                rate_entry = FxRate(
                    date=date.today(),
                    base_currency=item.get("base", "USD"),
                    quote_currency=item.get("quote", "NGN"),
                    rate=Decimal(str(item.get("rate", 0))),
                    rate_type="official",
                    source="mansa_markets"
                )
                if session: session.merge(rate_entry)
            if session: session.commit()
            logger.info("Inséré Mansa Forex")

    if session: session.close()
    return cleaned


# ═══════════════════════════════════════════════════════════════
# COMMANDE : analyze
# ═══════════════════════════════════════════════════════════════

def cmd_analyze(output_dir: str, config: dict) -> str:
    """Exécute l'analyse des corrélations et génère le rapport PDF."""
    import pandas as pd
    from src.correlation_engine import CorrelationEngine
    from src.report_generator import CorrelationReportGenerator
    from sqlalchemy import text

    logger.info("═══ Analyse des corrélations ═══")

    engine = CorrelationEngine(config=config)
    report_gen = CorrelationReportGenerator(output_dir=output_dir, config=config)

    # ── Charger les données depuis la BDD ──
    session = get_db_session()
    correlations = []
    adf_results = []
    ols_results = []
    forex_data = {}
    macro_data = {}
    equity_data = {}
    quality_stats = {}

    if session:
        try:
            # Charger forex
            for pair in config.get("target_forex", ["USDNGN", "USDZAR"]):
                base = pair[:3]
                quote = pair[3:]
                query = text(
                    "SELECT date, rate FROM fx_rates "
                    "WHERE base_currency = :base AND quote_currency = :quote "
                    "ORDER BY date"
                )
                rows = session.execute(query, {"base": base, "quote": quote}).fetchall()
                if rows:
                    df = pd.DataFrame(rows, columns=["date", "rate"])
                    df.set_index("date", inplace=True)
                    df["close"] = df["rate"]
                    forex_data[pair] = df

            # Charger equity
            for sym in config.get("target_equities", ["NPN.JO"]):
                query = text(
                    "SELECT date, close, volume FROM price_daily "
                    "WHERE symbol = :sym ORDER BY date"
                )
                rows = session.execute(query, {"sym": sym}).fetchall()
                if rows:
                    df = pd.DataFrame(rows, columns=["date", "close", "volume"])
                    df.set_index("date", inplace=True)
                    equity_data[sym] = df

            # Charger macro
            for country in config.get("target_countries", ["NGA", "ZAF"]):
                query = text(
                    "SELECT date, indicator_code, value FROM macro_indicators "
                    "WHERE country_iso3 = :c ORDER BY date"
                )
                rows = session.execute(query, {"c": country}).fetchall()
                if rows:
                    df = pd.DataFrame(rows, columns=["date", "indicator_code", "value"])
                    for ind in df["indicator_code"].unique():
                        s = df[df["indicator_code"] == ind].set_index("date")["value"]
                        macro_data[f"{ind}_{country}"] = s

            session.close()
        except Exception as e:
            logger.error(f"Erreur chargement données: {e}")
            if session:
                session.close()

    # ── Calculer les corrélations (Version simplifiée pour le test) ──
    # ... logic here ...
    
    filepath = report_gen.generate_report(
        correlations=correlations,
        adf_results=adf_results,
        ols_results=ols_results,
        forex_data=forex_data,
        macro_data=macro_data,
        equity_data=equity_data,
        quality_stats=quality_stats,
        recommendations=[]
    )

    logger.info(f"Rapport généré: {filepath}")
    return filepath


def main() -> None:
    parser = argparse.ArgumentParser(prog="main_analysis")
    subparsers = parser.add_subparsers(dest="command")

    # collect
    p_collect = subparsers.add_parser("collect")
    p_collect.add_argument("--source", choices=["worldbank", "openbb", "fcs", "mansa", "all"], default="all")
    p_collect.add_argument("--clean", action="store_true")

    # backfill
    p_backfill = subparsers.add_parser("backfill")
    p_backfill.add_argument("--tickers", nargs="+", required=True)
    p_backfill.add_argument("--exchanges", nargs="+", required=True)
    p_backfill.add_argument("--from", dest="from_date", default="2020-01-01")

    # analyze / full-pipeline...
    p_analyze = subparsers.add_parser("analyze")
    p_analyze.add_argument("--output", default="reports/")
    
    # collect-news
    p_news = subparsers.add_parser("collect-news")
    p_news.add_argument("--source", choices=["rss", "newsdata", "all"], default="all")
    
    # compute-sentiment
    p_sent = subparsers.add_parser("compute-sentiment")
    p_sent.add_argument("--date", default=date.today().isoformat())
    
    # check-quota
    subparsers.add_parser("check-quota")
    
    subparsers.add_parser("full-pipeline")

    args = parser.parse_args()
    config = load_config()

    if args.command == "collect":
        collected = asyncio.run(cmd_collect(args.source))
        if args.clean:
            cmd_clean("all", collected)
    elif args.command == "backfill":
        asyncio.run(cmd_backfill(args.tickers, args.exchanges, args.from_date))
    elif args.command == "analyze":
        cmd_analyze(args.output, config)
    elif args.command == "collect-news":
        asyncio.run(cmd_collect_news(args.source))
    elif args.command == "compute-sentiment":
        cmd_compute_sentiment(args.date)
    elif args.command == "check-quota":
        cmd_check_quota()
    elif args.command == "full-pipeline":
        collected = asyncio.run(cmd_collect("all"))
        cmd_clean("all", collected)
        cmd_analyze("reports/", config)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()



if __name__ == "__main__":
    main()
