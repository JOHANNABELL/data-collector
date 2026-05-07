import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from src.config import RAW_DIR, LOGS_DIR

print(f"RAW_DIR  = {RAW_DIR}")
print(f"exists   = {RAW_DIR.is_dir()}")
print(f"LOGS_DIR = {LOGS_DIR}")
print(f"exists   = {LOGS_DIR.is_dir()}")
