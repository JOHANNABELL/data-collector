import requests
import time
import json
import logging
from datetime import datetime, date, timezone
from typing import Optional, List, Dict
from sqlalchemy.orm import Session
from src.config import PROJECT_ROOT

logger = logging.getLogger(__name__)

NEWSDATA_BASE = "https://newsdata.io/api/1"

class NewsdataCollector:
    
    MAX_CREDITS_PER_DAY = 200
    MAX_CREDITS_PER_15MIN = 30
    MIN_DELAY_BETWEEN_REQUESTS = 35  # secondes

    QUERIES = [
        {
            'endpoint': '/market',
            'params': {
                'country': 'ng,gh,sn,ci',
                'q': 'stock exchange NGX GSE BRVM',
                'language': 'en',
                'size': 10,
                'removeduplicate': 1,
            },
            'source_tier': 'newsdata_market',
            'description': 'West Africa equity news'
        },
        {
            'endpoint': '/market',
            'params': {
                'country': 'za,zm,zw,ke',
                'q': 'JSE NGX stock market invest',
                'language': 'en',
                'size': 10,
                'removeduplicate': 1,
            },
            'source_tier': 'newsdata_market',
            'description': 'Southern + East Africa equity'
        },
        {
            'endpoint': '/market',
            'params': {
                'country': 'eg,ma,dz,tn',
                'q': 'EGX CSE stock bourse economy',
                'language': 'en,ar,fr',
                'size': 10,
                'removeduplicate': 1,
            },
            'source_tier': 'newsdata_market',
            'description': 'North Africa equity'
        },
        {
            'endpoint': '/market',
            'params': {
                'country': 'sn,ci,ml,bf,cm',
                'q': 'bourse BRVM actions finance',
                'language': 'fr',
                'size': 10,
                'removeduplicate': 1,
            },
            'source_tier': 'newsdata_market',
            'description': 'Francophone Africa (BRVM focus)'
        },
        {
            'endpoint': '/market',
            'params': {
                'country': 'ng,za,gh',
                'tag': 'banking,markets',
                'language': 'en',
                'size': 10,
                'removeduplicate': 1,
            },
            'source_tier': 'newsdata_market',
            'description': 'Banking & Markets AI-tagged'
        },
        {
            'endpoint': '/latest',
            'params': {
                'country': 'ng',
                'category': 'business',
                'q': 'central bank CBN interest',
                'language': 'en',
                'size': 10,
                'removeduplicate': 1,
                'prioritydomain': 'top',
            },
            'source_tier': 'newsdata_latest',
            'description': 'CBN Nigeria monetary policy'
        },
        {
            'endpoint': '/latest',
            'params': {
                'country': 'za',
                'category': 'business',
                'q': 'SARB interest rate rand',
                'language': 'en',
                'size': 10,
                'removeduplicate': 1,
                'prioritydomain': 'top',
            },
            'source_tier': 'newsdata_latest',
            'description': 'SARB South Africa monetary policy'
        },
        {
            'endpoint': '/latest',
            'params': {
                'country': 'ng,za,gh,ke',
                'category': 'business',
                'q': 'IMF World Bank inflation GDP',
                'language': 'en',
                'size': 10,
                'removeduplicate': 1,
            },
            'source_tier': 'newsdata_latest',
            'description': 'Pan-African macro news'
        },
    ]

    def __init__(self, api_key: str, db_session: Session):
        self.api_key = api_key
        self.db = db_session
        self._credits_used_today = self._get_credits_used_today()

    def _get_credits_used_today(self) -> int:
        from sqlalchemy import text
        result = self.db.execute(text("""
            SELECT COALESCE(SUM(credits_used), 0)
            FROM news_api_usage_log
            WHERE log_date = CURRENT_DATE
              AND source LIKE 'newsdata%'
        """)).scalar()
        return int(result or 0)

    def _check_credits(self, needed: int = 1) -> bool:
        if self._credits_used_today + needed > self.MAX_CREDITS_PER_DAY:
            logger.warning(f"Quota NewsData.io atteint: {self._credits_used_today}/200")
            return False
        return True

    def _make_request(self, endpoint: str, params: dict, source_tier: str) -> Optional[dict]:
        if not self._check_credits():
            return None

        full_params = {**params, 'apikey': self.api_key}
        url = f"{NEWSDATA_BASE}{endpoint}"

        try:
            resp = requests.get(url, params=full_params, timeout=30)
            
            if resp.status_code == 422:
                error_data = resp.json()
                logger.error(f"NewsData quota épuisé ou erreur 422: {error_data}")
                self._log_usage(source_tier, endpoint, 0, 0, 422, params, str(error_data))
                return None

            resp.raise_for_status()
            data = resp.json()
            articles = data.get('results', [])
            nb_articles = len(articles)

            self._log_usage(source_tier, endpoint, 1, nb_articles, 200, params)
            self._credits_used_today += 1

            logger.info(f"[NewsData] {source_tier} : {nb_articles} articles. Attente {self.MIN_DELAY_BETWEEN_REQUESTS}s...")
            time.sleep(self.MIN_DELAY_BETWEEN_REQUESTS)
            return data

        except Exception as e:
            logger.error(f"[NewsData] Erreur: {e}")
            self._log_usage(source_tier, endpoint, 0, 0, 0, params, str(e))
            return None

    def _log_usage(self, source: str, endpoint: str, credits: int, articles: int, status: int, params: dict, error: str = None):
        from sqlalchemy import text
        self.db.execute(text("""
            INSERT INTO news_api_usage_log
            (source, endpoint, credits_used, articles_fetched, query_params, status_code, error_message)
            VALUES (:source, :endpoint, :credits, :articles, :params, :status, :error)
        """), {
            'source': source, 'endpoint': endpoint, 'credits': credits,
            'articles': articles, 'params': json.dumps(params), 'status': status, 'error': error
        })
        self.db.commit()

    def collect_all(self):
        total_new = 0
        for query_config in self.QUERIES:
            logger.info(f"[NewsData] Collecte : {query_config['description']}")
            data = self._make_request(query_config['endpoint'], query_config['params'], query_config['source_tier'])
            if data and data.get('results'):
                new_count = self._process_articles(data['results'], query_config['source_tier'])
                total_new += new_count
        return total_new

    def _process_articles(self, articles: list, source_tier: str) -> int:
        from src.nlp.news_processor import NewsProcessor
        from sqlalchemy import text
        processor = NewsProcessor()
        new_count = 0

        for article in articles:
            title = article.get('title')
            url = article.get('link')
            if not url or not title: continue

            pub_date_str = article.get('pubDate')
            published_at = self._parse_date(pub_date_str)
            if not published_at: continue

            description = article.get('description', '')
            newsdata_sentiment = article.get('sentiment')
            ai_tag = article.get('ai_tag')
            countries_api = article.get('country', []) or []

            nlp_result = processor.process(title, description, article.get('source_id', ''))

            if newsdata_sentiment:
                sentiment_label = newsdata_sentiment
                sentiment_score = {'positive': 0.5, 'negative': -0.5, 'neutral': 0.0}.get(newsdata_sentiment, 0.0)
            else:
                sentiment_score = nlp_result['sentiment_score']
                sentiment_label = nlp_result['sentiment_label']

            article_data = {
                'published_at': published_at,
                'source_name': article.get('source_id', source_tier),
                'source_tier': source_tier,
                'title': title[:500],
                'description': description[:500] if description else None,
                'content_snippet': (article.get('content', description) or '')[:800],
                'url': url,
                'language': article.get('language', 'en'),
                'relevance_score': nlp_result['relevance_score'],
                'sentiment_score': sentiment_score,
                'sentiment_label': sentiment_label,
                'symbols_mentioned': json.dumps(nlp_result['symbols']),
                'exchanges_mentioned': json.dumps(nlp_result['exchanges']),
                'countries_mentioned': json.dumps(list(set(nlp_result['countries'] + [c.upper() for c in countries_api]))),
                'topics': json.dumps(nlp_result['topics']),
                'newsdata_ai_tag': str(ai_tag) if ai_tag else None,
                'newsdata_sentiment': newsdata_sentiment,
            }

            stmt = text("""
                INSERT INTO news_articles
                (published_at, source_name, source_tier, title, description, content_snippet, url,
                 language, relevance_score, sentiment_score, sentiment_label, symbols_mentioned,
                 exchanges_mentioned, countries_mentioned, topics, newsdata_ai_tag, newsdata_sentiment)
                VALUES
                (:published_at, :source_name, :source_tier, :title, :description, :content_snippet, :url,
                 :language, :relevance_score, :sentiment_score, :sentiment_label, :symbols_mentioned,
                 :exchanges_mentioned, :countries_mentioned, :topics, :newsdata_ai_tag, :newsdata_sentiment)
                ON CONFLICT (url, published_at) DO NOTHING
                RETURNING id
            """)
            
            inserted = self.db.execute(stmt, article_data).fetchone()
            if inserted:
                new_count += 1
                self._check_market_event_trigger(article_data, inserted[0])

        self.db.commit()
        return new_count

    def _check_market_event_trigger(self, article: dict, article_id: int):
        from sqlalchemy import text
        if (article.get('relevance_score', 0) >= 0.8 and 
            article.get('sentiment_score', 0) <= -0.6 and 
            article.get('symbols_mentioned') != '[]'):
            
            self.db.execute(text("""
                INSERT INTO market_events
                (event_date, country_iso3, event_type, severity, description, affected_symbols, auto_detected, source_url)
                SELECT :event_date, :country, 'news_shock', 2, :description, :symbols, TRUE, :url
                WHERE NOT EXISTS (SELECT 1 FROM market_events WHERE source_url = :url)
            """), {
                'event_date': article['published_at'].date(),
                'country': json.loads(article['countries_mentioned'])[0] if json.loads(article['countries_mentioned']) else 'UNK',
                'description': article['title'][:500],
                'symbols': article['symbols_mentioned'],
                'url': article['url']
            })

    @staticmethod
    def _parse_date(date_str: str):
        if not date_str: return None
        for fmt in ['%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%SZ', '%Y-%m-%dT%H:%M:%S%z']:
            try:
                dt = datetime.strptime(date_str, fmt)
                return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
            except: continue
        return None
