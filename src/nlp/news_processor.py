import logging
import json
import re
from typing import Dict, List, Optional
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
from src.models import Instrument, Exchange
from sqlalchemy import select
from src.database import get_db_session

logger = logging.getLogger(__name__)

class NewsProcessor:
    """Processeur NLP pour les articles de presse (Sentiment + Entités)."""

    FINANCE_KW_EN = [
        'stock', 'share', 'dividend', 'earnings', 'profit',
        'revenue', 'market cap', 'IPO', 'listing', 'bond',
        'interest rate', 'devaluation', 'inflation', 'forex',
        'naira', 'rand', 'cedi', 'shilling', 'exchange rate',
        'central bank', 'CBN', 'SARB', 'BOG', 'CBK',
        'NGX', 'JSE', 'BRVM', 'GSE', 'NSE', 'EGX',
        'Dangote', 'Naspers', 'MTN', 'Zenith', 'Access Bank'
    ]
    FINANCE_KW_FR = [
        'bourse', 'action', 'dividende', 'résultat',
        'franc CFA', 'BRVM', 'UEMOA', 'taux', 'banque centrale'
    ]

    TOPIC_KEYWORDS = {
        'earnings': ['earnings', 'profit', 'revenue', 'results', 'résultats', 'bénéfice'],
        'rates': ['interest rate', 'taux', 'monetary policy', 'CBN', 'SARB', 'rate hike', 'rate cut'],
        'forex': ['naira', 'rand', 'devaluation', 'exchange rate', 'forex', 'currency', 'FX'],
        'ipo': ['IPO', 'listing', 'introduction en bourse'],
        'macro': ['GDP', 'inflation', 'CPI', 'IMF', 'World Bank', 'PIB', 'croissance'],
        'debt': ['bond', 'eurobond', 'debt', 'default', 'restructuring'],
        'commodity': ['oil', 'gold', 'crude', 'Brent', 'pétrole'],
        'dividends': ['dividend', 'dividende', 'payout'],
    }

    AFRICAN_SOURCES = {
        'nairametrics', 'businessday', 'fin24', 'moneyweb',
        'myjoyonline', 'graphic', 'allafrica', 'businesslive'
    }

    def __init__(self):
        self.analyzer = SentimentIntensityAnalyzer()
        self.entity_cache = self._load_entities()

    def _load_entities(self) -> Dict[str, List[str]]:
        """Charge les symboles et bourses depuis la BDD pour le matching."""
        cache = {'symbols': [], 'exchanges': [], 'countries': []}
        session = get_db_session()
        if session:
            try:
                # Symboles
                stmt = select(Instrument.symbol)
                symbols = session.execute(stmt).scalars().all()
                cache['symbols'] = [s.upper() for s in symbols if s]
                
                # Bourses
                stmt = select(Exchange.code)
                exchanges = session.execute(stmt).scalars().all()
                cache['exchanges'] = [e.upper() for e in exchanges if e]
                
                # Pays (ISO3 depuis Exchange)
                stmt = select(Exchange.country_iso3).distinct()
                countries = session.execute(stmt).scalars().all()
                cache['countries'] = [c.upper() for c in countries if c]
                
            except Exception as e:
                logger.error(f"Erreur chargement entités cache: {e}")
            finally:
                session.close()
        return cache

    def process(self, title: str, description: Optional[str], source_name: str = "") -> Dict:
        """Traite un article et retourne les scores et entités."""
        full_text = f"{title} {description or ''}"
        
        # 1. Sentiment (VADER)
        # Pondération : titre 60%, description 40%
        t_score = self.analyzer.polarity_scores(title)['compound']
        d_score = self.analyzer.polarity_scores(description or '')['compound']
        compound = t_score * 0.6 + d_score * 0.4
        
        sentiment_label = ('positive' if compound >= 0.05 
                          else 'negative' if compound <= -0.05 
                          else 'neutral')
        
        # 2. Entités
        mentions = self._extract_mentions(full_text)
        
        # 3. Relevance Score
        relevance = self._calculate_relevance(title, description or "", mentions, source_name)
        
        # 4. Topics
        topics = self._extract_topics(full_text)
        
        return {
            'relevance_score': relevance,
            'sentiment_score': compound,
            'sentiment_label': sentiment_label,
            'symbols': mentions['symbols'],
            'exchanges': mentions['exchanges'],
            'countries': mentions['countries'],
            'topics': topics
        }

    def _extract_mentions(self, text: str) -> Dict[str, List[str]]:
        """Extrait les symboles et bourses mentionnés par matching simple."""
        text_upper = text.upper()
        found = {'symbols': [], 'exchanges': [], 'countries': []}
        
        # Matching symboles (mot entier pour éviter les faux positifs)
        for s in self.entity_cache['symbols']:
            if re.search(rf'\b{re.escape(s)}\b', text_upper):
                found['symbols'].append(s)
                
        for e in self.entity_cache['exchanges']:
            if re.search(rf'\b{re.escape(e)}\b', text_upper):
                found['exchanges'].append(e)
                
        for c in self.entity_cache['countries']:
            if re.search(rf'\b{re.escape(c)}\b', text_upper):
                found['countries'].append(c)
                
        return {k: list(set(v)) for k, v in found.items()}

    def _calculate_relevance(self, title: str, description: str, mentions: Dict, source_name: str) -> float:
        """Calcule un score de pertinence 0.0-1.0."""
        score = 0.0
        
        # 40% - Entités financières
        if mentions['symbols']: score += 0.40
        elif mentions['exchanges']: score += 0.25
        elif mentions['countries']: score += 0.10
        
        # 35% - Mots-clés
        text_lower = (title + " " + description).lower()
        kw_match = sum(1 for kw in self.FINANCE_KW_EN + self.FINANCE_KW_FR if kw.lower() in text_lower)
        score += min(0.35, kw_match * 0.07)
        
        # 15% - Source africaine connue
        if any(s in source_name.lower() for s in self.AFRICAN_SOURCES):
            score += 0.15
            
        return min(1.0, score)

    def _extract_topics(self, text: str) -> List[str]:
        """Détecte les thématiques de l'article."""
        text_lower = text.lower()
        found = []
        for topic, keywords in self.TOPIC_KEYWORDS.items():
            if any(kw.lower() in text_lower for kw in keywords):
                found.append(topic)
        return list(set(found))
