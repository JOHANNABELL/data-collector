import os
import logging
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv
from src.config import ENV_FILE

logger = logging.getLogger("africa_platform")
load_dotenv(ENV_FILE)

def get_db_session():
    """Crée une session SQLAlchemy si DATABASE_URL est configuré."""
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        logger.warning("DATABASE_URL non configurée — mode sans BDD")
        return None
    try:
        engine = create_engine(db_url, pool_pre_ping=True)
        Session = sessionmaker(bind=engine)
        return Session()
    except Exception as e:
        logger.error(f"Connexion BDD échouée: {e}")
        return None
