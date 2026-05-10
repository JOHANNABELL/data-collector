import asyncio
import json
import logging
from pathlib import Path
from src.main_analysis import get_db_session
from src.doc_processor import DocumentProcessor

logging.basicConfig(level=logging.INFO)

async def test_doc_processing():
    session = get_db_session()
    if not session:
        print("No session")
        return
        
    proc = DocumentProcessor(db_session=session)
    
    # Path to the user's file
    file_path = Path("data/raw/worldbank/20260507_025909/Documents___marchés_financiers_Nigeria.json")
    if not file_path.exists():
        print(f"File not found: {file_path}")
        return
        
    with open(file_path, "r", encoding="utf-8") as f:
        docs = json.load(f)
        
    print(f"Processing {len(docs)} documents...")
    for d in docs[:3]: # Test with first 3
        if d and d.get("id"):
            await proc.process_wb_document(d)
            
    session.close()

if __name__ == "__main__":
    asyncio.run(test_doc_processing())
