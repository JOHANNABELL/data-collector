import feedparser
import time
import json
import logging
from datetime import datetime, timezone
from typing import List, Dict
from sqlalchemy.orm import Session
from sqlalchemy import text
from src.nlp.news_processor import NewsProcessor

logger = logging.getLogger(__name__)

RSS_FEEDS = {
    'rss_nairametrics': {'url': 'https://nairametrics.com/feed/', 'country': 'NGA', 'language': 'en'},
    'rss_businessday_ng': {'url': 'https://businessday.ng/feed/', 'country': 'NGA', 'language': 'en'},
    'rss_fin24': {'url': 'https://www.fin24.com/rss/', 'country': 'ZAF', 'language': 'en'},
    'rss_moneyweb': {'url': 'https://www.moneyweb.co.za/feed/', 'country': 'ZAF', 'language': 'en'},
    'rss_myjoyonline': {'url': 'https://www.myjoyonline.com/category/business/feed/', 'country': 'GHA', 'language': 'en'},
    'rss_allafrica': {'url': 'https://allafrica.com/tools/headlines/rdf/business/', 'country': None, 'language': 'en'},
}

class RssCollector:
    def __init__(self, db_session: Session):
        self.db = db_session
        self.processor = NewsProcessor()

    def collect_all(self):
        total_new = 0
        for source_id, config in RSS_FEEDS.items():
            logger.info(f"[RSS] Collecte : {source_id} ({config['url']})")
            try:
                feed = feedparser.parse(config['url'])
                new_count = self._process_entries(feed.entries, source_id, config)
                total_new += new_count
                time.sleep(0.5) # Rate limit léger
            except Exception as e:
                logger.error(f"[RSS] Erreur {source_id}: {e}")
        return total_new

    def _process_entries(self, entries: list, source_tier: str, config: dict) -> int:
        new_count = 0
        for entry in entries:
            title = entry.get('title')
            url = entry.get('link')
            if not url or not title: continue

            # Parse date
            published_at = None
            for attr in ['published_parsed', 'updated_parsed', 'created_parsed']:
                if hasattr(entry, attr) and getattr(entry, attr):
                    published_at = datetime.fromtimestamp(time.mktime(getattr(entry, attr)), tz=timezone.utc)
                    break
            
            if not published_at:
                published_at = datetime.now(timezone.utc)

            description = entry.get('summary', entry.get('description', ''))
            nlp_result = self.processor.process(title, description, source_tier)

            article_data = {
                'published_at': published_at,
                'source_name': source_tier,
                'source_tier': source_tier,
                'title': title[:500],
                'description': description[:500] if description else None,
                'content_snippet': description[:800],
                'url': url,
                'language': config['language'],
                'relevance_score': nlp_result['relevance_score'],
                'sentiment_score': nlp_result['sentiment_score'],
                'sentiment_label': nlp_result['sentiment_label'],
                'symbols_mentioned': json.dumps(nlp_result['symbols']),
                'exchanges_mentioned': json.dumps(nlp_result['exchanges']),
                'countries_mentioned': json.dumps(list(set(nlp_result['countries'] + ([config['country']] if config['country'] else [])))),
                'topics': json.dumps(nlp_result['topics']),
                'newsdata_ai_tag': None,
                'newsdata_sentiment': None,
            }

            stmt = text("""
                INSERT INTO news_articles
                (published_at, source_name, source_tier, title, description, content_snippet, url,
                 language, relevance_score, sentiment_score, sentiment_label, symbols_mentioned,
                 exchanges_mentioned, countries_mentioned, topics)
                VALUES
                (:published_at, :source_name, :source_tier, :title, :description, :content_snippet, :url,
                 :language, :relevance_score, :sentiment_score, :sentiment_label, :symbols_mentioned,
                 :exchanges_mentioned, :countries_mentioned, :topics)
                ON CONFLICT (url, published_at) DO NOTHING
                RETURNING id
            """)
            
            inserted = self.db.execute(stmt, article_data).fetchone()
            if inserted:
                new_count += 1
        
        self.db.commit()
        return new_count
