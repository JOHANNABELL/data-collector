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
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

import yaml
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


def get_db_session():
    """Crée une session SQLAlchemy si DATABASE_URL est configuré."""
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        logger.warning("DATABASE_URL non configurée — mode sans BDD")
        return None
    try:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        engine = create_engine(db_url, pool_pre_ping=True)
        Session = sessionmaker(bind=engine)
        return Session()
    except Exception as e:
        logger.error(f"Connexion BDD échouée: {e}")
        return None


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
    results = {}

    if source in ("worldbank", "all"):
        logger.info("═══ Collecte World Bank ═══")
        from src.collectors.worldbank import WorldBankCollector
        wb = WorldBankCollector()
        wb_results = await wb.collect_all()
        # Archiver chaque route
        for route_name, route_data in wb_results.items():
            data = route_data.get("data", route_data)
            archive_raw_data("worldbank", route_name, data)
        results["worldbank"] = wb_results
        total = sum(r.get("records_count", 0) for r in wb_results.values())
        logger.info(f"World Bank: {total} enregistrements collectés")

    if source in ("fcs", "all"):
        logger.info("═══ Collecte FCS API ═══")
        from src.collectors.fcs_collector import FCSCollector
        fcs = FCSCollector()
        fcs_results = await fcs.collect_all()
        # Archiver chaque route
        for route_name, route_data in fcs_results.items():
            data = route_data.get("data", route_data)
            archive_raw_data("fcs", route_name, data)
        results["fcs"] = fcs_results
        total = sum(r.get("records_count", 0) for r in fcs_results.values())
        logger.info(f"FCS: {total} enregistrements collectés")

    if source in ("openbb", "all"):
        logger.info("═══ Collecte OpenBB ═══")
        try:
            from src.collectors.openbb_collector import OpenBBCollector
            obb = OpenBBCollector()
            if obb.is_available:
                obb_results = await obb.collect_all()
                # Archiver chaque dataset
                for key, df in obb_results.items():
                    archive_raw_data("openbb", key, df)
                results["openbb"] = obb_results
                logger.info("OpenBB: collecte terminée")
            else:
                logger.warning("OpenBB SDK non disponible — collecte ignorée")
        except Exception as e:
            logger.error(f"Erreur collecte OpenBB: {e}")

    return results


# ═══════════════════════════════════════════════════════════════
# COMMANDE : clean
# ═══════════════════════════════════════════════════════════════

def cmd_clean(source: str, collected_data: dict = None) -> dict:
    """Nettoie les données collectées."""
    from src.cleaner import DataCleaner

    session = get_db_session()
    cleaner = DataCleaner(db_session=session)
    cleaned = {}

    logger.info("═══ Nettoyage des données ═══")

    if not collected_data:
        logger.warning("Aucune donnée collectée à nettoyer")
        return cleaned

    # Nettoyer World Bank
    if "worldbank" in collected_data:
        from src.models import MacroIndicator
        for route_name, route_data in collected_data["worldbank"].items():
            if route_data.get("status") == "SUCCESS":
                records = route_data.get("data", [])
                config = route_data.get("route_config", {})
                indicator = config.get("indicator_code")
                
                # Si non spécifié, extraire du endpoint (ex: /indicator/NY.GDP.MKTP.CD)
                if not indicator and config.get("endpoint"):
                    parts = config["endpoint"].split("/indicator/")
                    if len(parts) > 1:
                        indicator = parts[1].split(";")[0] # Prend le premier si plusieurs
                
                if not indicator:
                    indicator = "unknown"

                if records:
                    df = cleaner.clean_worldbank(records, indicator)
                    df = cleaner.apply_general_rules(df, "worldbank")
                    cleaned[f"wb_{route_name}"] = df
                    
                    if session:
                        cnt = save_to_db(session, df, MacroIndicator, ["date", "country_iso3", "indicator_code"])
                        logger.info(f"Inséré WB/{route_name}: {cnt} lignes en BDD")

    # Nettoyer FCS (Forex)
    if "fcs" in collected_data:
        from src.models import FxRate
        import pandas as pd
        for route_name, route_data in collected_data["fcs"].items():
            if route_data.get("status") == "SUCCESS":
                records = route_data.get("data", [])
                cleaned_list = []
                for rec in records:
                    cleaned_list.append(cleaner.clean_fcs(rec))
                
                df = pd.DataFrame(cleaned_list)
                if not df.empty:
                    # Mapper les champs FCS vers FxRate
                    df_db = pd.DataFrame()
                    df_db["date"] = pd.to_datetime(df["update_time"]).dt.date
                    df_db["base_currency"] = "USD" # Par défaut dans votre collecteur FCS
                    df_db["quote_currency"] = df["pair"].str.replace("USD", "")
                    df_db["rate"] = df["close"]
                    df_db["source"] = "fcs_api"
                    
                    if session:
                        cnt = save_to_db(session, df_db, FxRate, ["date", "base_currency", "quote_currency", "rate_type"])
                        logger.info(f"Inséré FCS/{route_name}: {cnt} lignes en BDD")

    # Nettoyer OpenBB
    if "openbb" in collected_data:
        from src.models import FxRate, PriceDaily
        for key, route_data in collected_data["openbb"].items():
            if route_data.get("status") == "SUCCESS":
                df = route_data.get("data")
                if key.startswith("forex"):
                    # Adapter OpenBB Forex vers FxRate
                    df_db = pd.DataFrame()
                    df_db["date"] = pd.to_datetime(df.index).date
                    df_db["base_currency"] = "USD"
                    df_db["quote_currency"] = key.split("_")[1].upper()
                    df_db["rate"] = df["close"]
                    df_db["source"] = "openbb"
                    if session:
                        cnt = save_to_db(session, df_db, FxRate, ["date", "base_currency", "quote_currency", "rate_type"])
                        logger.info(f"Inséré OpenBB/{key}: {cnt} lignes en BDD")
                
                elif key.startswith("equity"):
                    # Adapter OpenBB Equity vers PriceDaily
                    df_db = pd.DataFrame()
                    df_db["date"] = pd.to_datetime(df.index).date
                    df_db["symbol"] = key.split("_")[1].upper()
                    df_db["close"] = df["close"]
                    df_db["open"] = df.get("open")
                    df_db["high"] = df.get("high")
                    df_db["low"] = df.get("low")
                    df_db["volume"] = df.get("volume")
                    df_db["source"] = "openbb"
                    if session:
                        cnt = save_to_db(session, df_db, PriceDaily, ["date", "symbol"])
                        logger.info(f"Inséré OpenBB/{key}: {cnt} lignes en BDD")

    if session:
        session.close()

    return cleaned


# ═══════════════════════════════════════════════════════════════
# COMMANDE : analyze
# ═══════════════════════════════════════════════════════════════

def cmd_analyze(output_dir: str, config: dict) -> str:
    """Exécute l'analyse des corrélations et génère le rapport PDF."""
    import pandas as pd
    from src.correlation_engine import CorrelationEngine
    from src.report_generator import CorrelationReportGenerator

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
            from sqlalchemy import text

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

            # Qualité des données
            tables = ["price_daily", "fx_rates", "macro_indicators", "financial_statements"]
            for tbl in tables:
                try:
                    cnt = session.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar()
                    nulls = session.execute(text(f"SELECT COUNT(*) FROM {tbl} WHERE source IS NULL")).scalar()
                    quality_stats[tbl] = {
                        "null_count": nulls or 0,
                        "suspect_count": 0,
                        "revision_count": 0,
                        "completeness_pct": ((cnt - (nulls or 0)) / cnt * 100) if cnt else 0,
                    }
                except Exception:
                    pass

            session.close()
        except Exception as e:
            logger.error(f"Erreur chargement données: {e}")
            if session:
                session.close()

    # ── Calculer les corrélations ──
    all_series = {}

    # Log-returns pour forex
    for name, df in forex_data.items():
        if "close" in df.columns:
            s = pd.to_numeric(df["close"], errors="coerce").dropna()
            log_ret = engine.compute_log_returns(s)
            log_ret.name = name
            all_series[name] = log_ret
            adf_results.append(engine.test_stationarity(log_ret, name))

    # Log-returns pour equity
    for name, df in equity_data.items():
        if "close" in df.columns:
            s = pd.to_numeric(df["close"], errors="coerce").dropna()
            log_ret = engine.compute_log_returns(s)
            log_ret.name = name
            all_series[name] = log_ret
            adf_results.append(engine.test_stationarity(log_ret, name))

    # YoY growth pour macro
    for name, s in macro_data.items():
        numeric_s = pd.to_numeric(s, errors="coerce").dropna()
        if len(numeric_s) > 2:
            growth = engine.yoy_growth_rate(numeric_s)
            growth.name = name
            all_series[name] = growth

    # Corrélations pairwise
    series_names = list(all_series.keys())
    for i in range(len(series_names)):
        for j in range(i + 1, len(series_names)):
            a_name, b_name = series_names[i], series_names[j]
            a_s, b_s = all_series[a_name], all_series[b_name]
            corr = engine.full_correlation_analysis(a_s, b_s, a_name, b_name)
            if corr.r_squared and corr.r_squared >= engine.min_r2:
                correlations.append(corr)

    logger.info(f"Corrélations significatives: {len(correlations)}")

    # OLS sur paires les plus corrélées
    top_corrs = sorted(correlations, key=lambda c: abs(c.pearson_r or 0), reverse=True)[:5]
    for c in top_corrs:
        if c.series_a in all_series and c.series_b in all_series:
            ols = engine.ols_regression(all_series[c.series_a], all_series[c.series_b])
            if ols:
                ols_results.append(ols)

    # Recommandations
    recommendations = engine.generate_recommendations(correlations)

    # ── Générer le PDF ──
    if not correlations:
        logger.warning("Aucune corrélation calculée — rapport avec sections vides")

    filepath = report_gen.generate_report(
        correlations=correlations,
        adf_results=adf_results,
        ols_results=ols_results,
        forex_data=forex_data if forex_data else None,
        macro_data=macro_data if macro_data else None,
        equity_data=equity_data if equity_data else None,
        quality_stats=quality_stats if quality_stats else None,
        recommendations=recommendations,
    )

    logger.info(f"Rapport généré: {filepath}")
    return filepath


# ═══════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="main_analysis",
        description="Plateforme Financière Africaine — CLI",
    )
    subparsers = parser.add_subparsers(dest="command", help="Commande à exécuter")

    # collect
    p_collect = subparsers.add_parser("collect", help="Collecter les données")
    p_collect.add_argument("--source", choices=["worldbank", "openbb", "fcs", "all"], default="all")
    p_collect.add_argument("--clean", action="store_true", help="Nettoyer et insérer en BDD après collecte")

    # clean
    p_clean = subparsers.add_parser("clean", help="Nettoyer les données")
    p_clean.add_argument("--source", choices=["all"], default="all")

    # analyze
    p_analyze = subparsers.add_parser("analyze", help="Analyser et générer le rapport PDF")
    p_analyze.add_argument("--output", default="reports/")

    # full-pipeline
    subparsers.add_parser("full-pipeline", help="collect + clean + analyze")

    args = parser.parse_args()
    config = load_config()

    if args.command == "collect":
        collected = asyncio.run(cmd_collect(args.source))
        if args.clean:
            cleaned = cmd_clean("all", collected)
            logger.info(f"Données collectées et insérées pour {args.source}")

    elif args.command == "clean":
        logger.info("Nettoyage nécessite des données collectées en mémoire. Utilisez collect --clean ou full-pipeline.")

    elif args.command == "analyze":
        cmd_analyze(args.output, config)

    elif args.command == "full-pipeline":
        logger.info("═══════════════════════════════════════")
        logger.info("  FULL PIPELINE — collect + clean + analyze")
        logger.info("═══════════════════════════════════════")

        # 1. Collect & Clean (Modular)
        collected = asyncio.run(cmd_collect("all"))
        cleaned = cmd_clean("all", collected)
        logger.info(f"Données nettoyées et insérées: {len(cleaned)} jeux de données")

        # 2. Analyze
        output_dir = config.get("report_output", "reports/")
        filepath = cmd_analyze(output_dir, config)
        logger.info(f"Pipeline complet terminé. Rapport: {filepath}")

    else:
        parser.print_help()



if __name__ == "__main__":
    main()
