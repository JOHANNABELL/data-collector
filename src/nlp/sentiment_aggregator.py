import logging
from datetime import date
from sqlalchemy.orm import Session
from sqlalchemy import text

logger = logging.getLogger(__name__)

class SentimentAggregator:
    def __init__(self, db_session: Session):
        self.db = db_session

    def compute_daily_sentiment(self, target_date: date):
        """Calcule les agrégats de sentiment pour une date donnée."""
        logger.info(f"Calcul sentiment quotidien pour {target_date}")
        
        query = text("""
            WITH expanded_symbols AS (
                SELECT 
                    published_at::date as news_date,
                    jsonb_array_elements_text(symbols_mentioned::jsonb) as symbol,
                    sentiment_score,
                    sentiment_label,
                    relevance_score,
                    topics::jsonb as topics_json
                FROM news_articles
                WHERE published_at::date = :target_date
                  AND relevance_score >= 0.3
                  AND symbols_mentioned IS NOT NULL
                  AND symbols_mentioned != '[]'
            )
            SELECT 
                news_date,
                symbol,
                AVG(sentiment_score) as avg_sentiment,
                COUNT(*) as article_count,
                SUM(CASE WHEN sentiment_label='positive' THEN 1 ELSE 0 END) as positive_count,
                SUM(CASE WHEN sentiment_label='negative' THEN 1 ELSE 0 END) as negative_count,
                SUM(CASE WHEN sentiment_label='neutral' THEN 1 ELSE 0 END) as neutral_count,
                MAX(relevance_score) as max_relevance
            FROM expanded_symbols
            GROUP BY news_date, symbol
        """)
        
        results = self.db.execute(query, {'target_date': target_date}).fetchall()
        
        for row in results:
            upsert_stmt = text("""
                INSERT INTO news_sentiment_daily
                (date, symbol, avg_sentiment, article_count, positive_count, negative_count, neutral_count, max_relevance, computed_at)
                VALUES
                (:date, :symbol, :avg_sentiment, :article_count, :positive_count, :negative_count, :neutral_count, :max_relevance, NOW())
                ON CONFLICT (date, symbol) DO UPDATE SET
                    avg_sentiment = EXCLUDED.avg_sentiment,
                    article_count = EXCLUDED.article_count,
                    positive_count = EXCLUDED.positive_count,
                    negative_count = EXCLUDED.negative_count,
                    neutral_count = EXCLUDED.neutral_count,
                    max_relevance = EXCLUDED.max_relevance,
                    computed_at = NOW()
            """)
            self.db.execute(upsert_stmt, {
                'date': row.news_date,
                'symbol': row.symbol,
                'avg_sentiment': row.avg_sentiment,
                'article_count': row.article_count,
                'positive_count': row.positive_count,
                'negative_count': row.negative_count,
                'neutral_count': row.neutral_count,
                'max_relevance': row.max_relevance
            })
            
        self.db.commit()
        logger.info(f"Sentiment quotidien calculé pour {len(results)} symboles.")
        return len(results)
