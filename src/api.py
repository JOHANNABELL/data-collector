from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.responses import FileResponse
import asyncio
import os
from typing import Dict, Any
from src.config import REPORTS_DIR
from src.main_analysis import cmd_collect, cmd_clean, cmd_analyze, cmd_collect_news, cmd_compute_sentiment, load_config, get_db_session
from src.models import MacroIndicator, FxRate, PriceDaily, NewsArticle, NewsSentimentDaily, NewsApiUsageLog
from src.report_builder import AuditReportGenerator
from sqlalchemy import func, select, inspect, text

app = FastAPI(title="Africa Platform API", version="1.0.0")

# État global simple pour suivre les tâches
tasks_status = {}

@app.get("/")
def read_root():
    return {
        "status": "online",
        "message": "Bienvenue sur l'API Africa Platform",
        "endpoints": {
            "/stats":          "Statistiques complètes de la base de données",
            "/collect/{source}": "Lancer une collecte (fcs, worldbank, openbb, all)",
            "/news/collect":   "Lancer la collecte des news (RSS + NewsData)",
            "/news/articles":  "Récupérer les derniers articles de presse",
            "/report/audit":   "Générer le rapport d'audit complet (PDF)",
            "/report/latest":  "Télécharger le dernier rapport PDF",
        }
    }

@app.get("/stats")
def get_stats():
    """Donne l'état complet de la base de données (toutes les tables)."""
    session = get_db_session()
    if not session:
        return {"error": "BDD non connectée"}
    
    try:
        inspector = inspect(session.bind)
        stats = {"tables": {}}
        
        for table_name in inspector.get_table_names():
            try:
                count = session.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar() or 0
                stats["tables"][table_name] = count
            except Exception as e:
                stats["tables"][table_name] = f"Error: {str(e)}"
        
        # Métadonnées additionnelles
        stats["total_tables"] = len(stats["tables"])
        stats["database_url"] = os.getenv("DATABASE_URL", "hidden").split("@")[-1] if os.getenv("DATABASE_URL") else "N/A"
        
        session.close()
        return stats
    except Exception as e:
        if session: session.close()
        return {"error": str(e)}

async def run_pipeline(source: str):
    tasks_status[source] = "IN_PROGRESS"
    try:
        # 1. Collect
        collected = await cmd_collect(source)
        # 2. Clean & Save (déjà géré par cmd_clean avec ma correction)
        cmd_clean("all", collected)
        tasks_status[source] = "COMPLETED"
    except Exception as e:
        tasks_status[source] = f"FAILED: {str(e)}"

@app.post("/collect/{source}")
async def start_collect(source: str, background_tasks: BackgroundTasks):
    if source not in ["worldbank", "fcs", "openbb", "all"]:
        raise HTTPException(status_code=400, detail="Source invalide")
    
    background_tasks.add_task(run_pipeline, source)
    return {"message": f"Collecte lancée pour {source}", "task_id": source}

@app.post("/seed")
def seed_reference_data():
    """Exécute le script de seeding des données de référence."""
    from src.scripts.seed_reference_data import seed_all
    session = get_db_session()
    if not session:
        raise HTTPException(status_code=500, detail="BDD non connectée")
    try:
        seed_all(session)
        session.close()
        return {"message": "Données de référence insérées avec succès."}
    except Exception as e:
        session.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/collect/fundamentals")
async def collect_fundamentals(background_tasks: BackgroundTasks):
    """Lance la collecte des fondamentaux via yfinance en arrière-plan."""
    def run_fundamentals():
        tasks_status["fundamentals"] = "IN_PROGRESS"
        from src.collectors.yfinance_fundamentals_collector import YFinanceFundamentalsCollector
        session = get_db_session()
        if session:
            try:
                collector = YFinanceFundamentalsCollector()
                collector.collect_all_instruments(session)
                tasks_status["fundamentals"] = "COMPLETED"
            except Exception as e:
                tasks_status["fundamentals"] = f"FAILED: {str(e)}"
            finally:
                session.close()
                
    background_tasks.add_task(run_fundamentals)
    return {"message": "Collecte des fondamentaux lancée", "task_id": "fundamentals"}

@app.post("/collect/prices")
async def collect_prices(background_tasks: BackgroundTasks, start_date: str = "2020-01-01"):
    """Lance la collecte des prix quotidiens via yfinance en arrière-plan."""
    def run_prices():
        tasks_status["prices"] = "IN_PROGRESS"
        from src.collectors.price_collector import PriceCollector
        session = get_db_session()
        if session:
            try:
                collector = PriceCollector()
                collector.collect_all_prices(start_date=start_date, db_session=session)
                tasks_status["prices"] = "COMPLETED"
            except Exception as e:
                tasks_status["prices"] = f"FAILED: {str(e)}"
            finally:
                session.close()
                
    background_tasks.add_task(run_prices)
    return {"message": "Collecte des prix lancée", "task_id": "prices"}

@app.get("/collect/status/{source}")
def get_task_status(source: str):
    return {"source": source, "status": tasks_status.get(source, "NOT_STARTED")}

# ─── ROUTES NEWS ────────────────────────────────────────────────

@app.post("/news/collect")
async def start_collect_news(background_tasks: BackgroundTasks, source: str = "all"):
    """Lance la collecte des news en arrière-plan."""
    async def run_news_pipeline():
        tasks_status["news_collect"] = "IN_PROGRESS"
        try:
            await cmd_collect_news(source)
            tasks_status["news_collect"] = "COMPLETED"
        except Exception as e:
            tasks_status["news_collect"] = f"FAILED: {str(e)}"

    background_tasks.add_task(run_news_pipeline)
    return {"message": "Collecte des news lancée", "task_id": "news_collect"}

@app.get("/news/articles")
def get_news_articles(limit: int = 20, sentiment: str = None):
    """Récupère les derniers articles de presse de la BDD."""
    session = get_db_session()
    if not session: return {"error": "BDD non connectée"}
    
    try:
        query = select(NewsArticle).order_by(NewsArticle.published_at.desc()).limit(limit)
        if sentiment:
            query = query.where(NewsArticle.sentiment_label == sentiment)
        
        articles = session.execute(query).scalars().all()
        result = []
        for a in articles:
            result.append({
                "id": a.id,
                "title": a.title,
                "published_at": a.published_at,
                "source": a.source_name,
                "sentiment": a.sentiment_label,
                "sentiment_score": float(a.sentiment_score) if a.sentiment_score else 0.0,
                "url": a.url,
                "relevance": float(a.relevance_score) if a.relevance_score else 0.0,
                "symbols": a.symbols_mentioned
            })
        session.close()
        return result
    except Exception as e:
        if session: session.close()
        return {"error": str(e)}

@app.get("/report/audit")
def generate_audit_report():
    """Génère un rapport d'audit complet depuis les données réelles."""
    session = get_db_session()
    try:
        generator = AuditReportGenerator()
        pdf_path = generator.generate(session=session)
        if session:
            session.close()
        from pathlib import Path
        p = Path(pdf_path)
        return FileResponse(path=pdf_path, filename=p.name, media_type="application/pdf")
    except FileNotFoundError as e:
        if session:
            session.close()
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        if session:
            session.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/report/latest")
def get_latest_report():
    if not REPORTS_DIR.is_dir():
        raise HTTPException(status_code=503, detail=f"Dossier rapports absent: {REPORTS_DIR}")
    
    files = [f for f in REPORTS_DIR.iterdir() if f.suffix == ".pdf"]
    if not files:
        raise HTTPException(status_code=404, detail="Aucun rapport trouvé")

    latest = sorted(files)[-1]
    return FileResponse(path=str(latest), filename=latest.name, media_type="application/pdf")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
