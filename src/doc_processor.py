"""
Processeur de documents PDF — Africa Platform.
Téléchargement, extraction de texte et stockage en BDD.
"""

import os
import logging
import httpx
import asyncio
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict
from PyPDF2 import PdfReader
from sqlalchemy.orm import Session
from src.models import WbDocument
from src.config import DATA_DIR, PROJECT_ROOT

logger = logging.getLogger(__name__)

DOCS_DIR = DATA_DIR / "documents" / "worldbank"
DOCS_DIR.mkdir(parents=True, exist_ok=True)

class DocumentProcessor:
    def __init__(self, db_session: Optional[Session] = None):
        self.db_session = db_session
        self.client = httpx.AsyncClient(timeout=60.0, follow_redirects=True)

    async def process_wb_document(self, doc_data: Dict) -> Optional[WbDocument]:
        """Traite un document World Bank à partir de son JSON."""
        doc_id = doc_data.get("id")
        pdf_url = doc_data.get("pdfurl")
        if not doc_id or not pdf_url:
            return None

        # Vérifier si déjà traité
        if self.db_session:
            existing = self.db_session.query(WbDocument).filter(WbDocument.id == doc_id).first()
            if existing and existing.content_text:
                logger.info(f"Document {doc_id} déjà traité.")
                return existing

        # Télécharger le PDF
        local_path = DOCS_DIR / f"{doc_id}.pdf"
        if not local_path.exists():
            try:
                logger.info(f"Téléchargement PDF: {pdf_url}")
                response = await self.client.get(pdf_url)
                response.raise_for_status()
                with open(local_path, "wb") as f:
                    f.write(response.content)
            except Exception as e:
                logger.error(f"Échec téléchargement {pdf_url}: {e}")
                return None

        # Extraire le texte
        content_text = self._extract_text(local_path)
        
        # Préparer l'objet
        rel_path = local_path.relative_to(PROJECT_ROOT) if local_path.is_relative_to(PROJECT_ROOT) else local_path
        wb_doc = WbDocument(
            id=doc_id,
            title=doc_data.get("display_title"),
            doc_type=doc_data.get("docty"),
            publication_date=pd_to_date(doc_data.get("docdt")),
            pdf_url=pdf_url,
            countries=doc_data.get("count"),
            abstract=doc_data.get("abstracts", {}).get("cdata!"),
            content_text=content_text,
            file_path=str(rel_path),
            language=doc_data.get("lang"),
            topics=str(doc_data.get("topics")) if doc_data.get("topics") else None
        )

        if self.db_session:
            self.db_session.merge(wb_doc)
            self.db_session.commit()
            logger.info(f"Document {doc_id} enregistré en BDD.")

        return wb_doc

    def _extract_text(self, file_path: Path) -> str:
        """Extrait le texte d'un PDF via PyPDF2."""
        text = ""
        try:
            reader = PdfReader(str(file_path))
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
        except Exception as e:
            logger.error(f"Erreur extraction texte {file_path}: {e}")
        return text

def pd_to_date(date_str: Optional[str]):
    if not date_str: return None
    try:
        # Format "2013-05-01T04:00:00Z"
        return datetime.strptime(date_str.split("T")[0], "%Y-%m-%d").date()
    except:
        return None
