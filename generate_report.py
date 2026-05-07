"""Script de test : génère le rapport d'audit directement."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.report_builder import AuditReportGenerator
from src.main_analysis import get_db_session

session = get_db_session()
gen = AuditReportGenerator()
path = gen.generate(session=session)
print(f"\nRapport généré : {path}\n")
if session:
    session.close()
