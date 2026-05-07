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

import yaml
from dotenv import load_dotenv

# ── Path setup ──
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

# ── Logging ──
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s — %(name)s — %(levelname)s — %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler("africa_platform.log", encoding="utf-8")],
)
logger = logging.getLogger("africa_platform")


def load_config() -> dict:
    """Charge la configuration YAML."""
    config_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "config", "analysis_config.yaml",
    )
    if os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    logger.warning(f"Fichier de config non trouvé: {config_path}")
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
        results["worldbank"] = await wb.collect_all()
        total = sum(r.get("records_count", 0) for r in results["worldbank"].values())
        logger.info(f"World Bank: {total} enregistrements collectés")

    if source in ("fcs", "all"):
        logger.info("═══ Collecte FCS API ═══")
        from src.collectors.fcs_collector import FCSCollector
        fcs = FCSCollector()
        results["fcs"] = await fcs.collect_all()
        total = sum(r.get("records_count", 0) for r in results["fcs"].values())
        logger.info(f"FCS: {total} enregistrements collectés")

    if source in ("openbb", "all"):
        logger.info("═══ Collecte OpenBB ═══")
        try:
            from src.collectors.openbb_collector import OpenBBCollector
            obb = OpenBBCollector()
            if obb.is_available:
                results["openbb"] = await asyncio.to_thread(obb.collect_all)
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
        for route_name, route_data in collected_data["worldbank"].items():
            if route_data.get("status") == "SUCCESS":
                records = route_data.get("data", [])
                config = route_data.get("route_config", {})
                indicator = config.get("indicator_code", "unknown")
                if records:
                    df = cleaner.clean_worldbank(records, indicator)
                    df = cleaner.apply_general_rules(df, "worldbank")
                    cleaned[f"wb_{route_name}"] = df
                    logger.info(f"Nettoyé WB/{route_name}: {len(df)} lignes")

    # Nettoyer FCS
    if "fcs" in collected_data:
        for route_name, route_data in collected_data["fcs"].items():
            if route_data.get("status") == "SUCCESS":
                records = route_data.get("data", [])
                cleaned_records = []
                for rec in records:
                    cleaned_records.append(cleaner.clean_fcs(rec))
                cleaned[f"fcs_{route_name}"] = cleaned_records
                logger.info(f"Nettoyé FCS/{route_name}: {len(cleaned_records)} records")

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
