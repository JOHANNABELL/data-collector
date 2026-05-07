import os
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

load_dotenv()

def test_connection():
    url = os.getenv("DATABASE_URL")
    print(f"Tentative de connexion a : {url.split('@')[1]}")
    
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"))
            count = result.scalar()
            print(f"SUCCES : Connexion reussie !")
            print(f"Nombre de tables trouvees : {count}")
            
            ts_result = conn.execute(text("SELECT extname FROM pg_extension WHERE extname = 'timescaledb'"))
            if ts_result.scalar():
                print("TimescaleDB : ACTIF")
            else:
                print("TimescaleDB : NON TROUVE")
                
    except Exception as e:
        print(f"ERREUR : {e}")

if __name__ == "__main__":
    test_connection()
