import logging
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import text

logger = logging.getLogger(__name__)

class NewsContextBuilder:
    def __init__(self, db_session: Session):
        self.db = db_session

    def get_news_for_claude(self, symbol: str, cutoff_date: datetime, n: int = 10) -> dict:
        """Retourne un contexte news structuré pour Claude (anti-lookahead bias)."""
        
        # 1. Articles récents (derniers 7 jours jusqu'au cutoff)
        lookback = cutoff_date - timedelta(days=7)
        
        query = text("""
            SELECT published_at, source_name, title, sentiment_label, relevance_score, url, topics, newsdata_ai_tag
            FROM news_articles
            WHERE published_at <= :cutoff
              AND published_at >= :lookback
              AND relevance_score >= 0.5
              AND (
                  symbols_mentioned::jsonb ? :symbol
                  OR exchanges_mentioned::jsonb ?| ARRAY(
                      SELECT exchange_code FROM instruments WHERE symbol = :symbol LIMIT 1
                  )
              )
            ORDER BY relevance_score DESC, published_at DESC
            LIMIT :n
        """)
        
        articles = self.db.execute(query, {
            'cutoff': cutoff_date,
            'lookback': lookback,
            'symbol': symbol,
            'n': n
        }).fetchall()
        
        # 2. Sentiment agrégé
        sentiment_query = text("""
            SELECT AVG(avg_sentiment) as s7d, SUM(article_count) as total_articles
            FROM news_sentiment_daily
            WHERE date <= :cutoff_date
              AND date >= :lookback_date
              AND symbol = :symbol
        """)
        
        sentiment_res = self.db.execute(sentiment_query, {
            'cutoff_date': cutoff_date.date(),
            'lookback_date': lookback.date(),
            'symbol': symbol
        }).fetchone()
        
        s7d = float(sentiment_res.s7d or 0)
        
        return {
            'note': 'News avec ~12h de délai (plan gratuit NewsData.io)',
            'articles': [
                {
                    'date': str(a.published_at.date()),
                    'source': a.source_name,
                    'title': a.title,
                    'sentiment': a.sentiment_label,
                    'relevance': round(float(a.relevance_score), 2),
                    'topics': a.topics,
                    'ai_tag': a.newsdata_ai_tag,
                } for a in articles
            ],
            'sentiment_7d': {
                'avg': round(s7d, 3),
                'total_articles': int(sentiment_res.total_articles or 0),
                'signal': ('BULLISH' if s7d > 0.1 else 'BEARISH' if s7d < -0.1 else 'NEUTRAL')
            }
        }
