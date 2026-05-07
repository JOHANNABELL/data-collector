import os
from pathlib import Path

path = Path('src/report_builder.py')
if path.exists():
    content = path.read_text(encoding='utf-8')
    content = content.replace('"BodyText"', '"AuditBody"')
    content = content.replace('"SmallGrey"', '"AuditSmall"')
    path.write_text(content, encoding='utf-8')
    print("Replacement complete.")
else:
    print("File not found.")
