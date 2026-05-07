"""
Configuration centrale des chemins du projet.

Tous les fichiers du projet doivent importer leurs chemins depuis ce module.
Ne jamais utiliser os.getcwd(), os.path.join("data", ...) ou Path("dossier/...")
sans partir de PROJECT_ROOT.
"""

from pathlib import Path

# Racine du projet : parent du dossier src/
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent

# Répertoires principaux
DATA_DIR: Path = PROJECT_ROOT / "data"
RAW_DIR: Path = DATA_DIR / "raw"
REPORTS_DIR: Path = PROJECT_ROOT / "reports"
LOGS_DIR: Path = PROJECT_ROOT / "logs"
CONFIG_DIR: Path = PROJECT_ROOT / "config"

# Fichiers de configuration
ENV_FILE: Path = PROJECT_ROOT / ".env"
CONFIG_FILE: Path = CONFIG_DIR / "config.yaml"
