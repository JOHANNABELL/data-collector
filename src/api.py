from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.responses import FileResponse
import asyncio
import os
from typing import Dict, Any
from src.config import REPORTS_DIR
from src.main_analysis import cmd_collect, cmd_clean, cmd_analyze, load_config, get_db_session
from src.models import MacroIndicator, FxRate, PriceDaily
from src.report_builder import AuditReportGenerator
from sqlalchemy import func, select

app = FastAPI(title="Africa Platform API", version="1.0.0")

# État global simple pour suivre les tâches
tasks_status = {}

@app.get("/")
def read_root():
    return {
        "status": "online",
        "message": "Bienvenue sur l'API Africa Platform",
        "endpoints": {
            "/stats":          "Statistiques de la base de données",
            "/collect/{source}": "Lancer une collecte",
            "/report/audit":   "Générer le rapport d'audit complet (PDF)",
            "/report/latest":  "Télécharger le dernier rapport PDF",
        }
    }

@app.get("/stats")
def get_stats():
    session = get_db_session()
    if not session:
        return {"error": "BDD non connectée"}
    
    try:
        stats = {
            "macro_indicators": session.scalar(select(func.count()).select_from(MacroIndicator)),
            "fx_rates":         session.scalar(select(func.count()).select_from(FxRate)),
            "price_daily":      session.scalar(select(func.count()).select_from(PriceDaily)),
        }
        session.close()
        return stats
    except Exception as e:
        session.close()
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

@app.get("/collect/status/{source}")
def get_task_status(source: str):
    return {"source": source, "status": tasks_status.get(source, "NOT_STARTED")}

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
