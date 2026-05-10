from src.main_analysis import get_db_session
from src.models import WbDocument

s = get_db_session()
if s:
    count = s.query(WbDocument).count()
    print(f"Docs in DB: {count}")
    docs = s.query(WbDocument).limit(5).all()
    for d in docs:
        print(f"- {d.title[:60]}... (Text length: {len(d.content_text) if d.content_text else 0})")
    s.close()
else:
    print("Failed to connect to DB")
