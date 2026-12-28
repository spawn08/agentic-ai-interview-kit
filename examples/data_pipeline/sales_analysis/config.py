from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./sample_data.db")

MAX_ROWS = 1000
SQL_TIMEOUT_SECONDS = 30
SANDBOX_TIMEOUT_SECONDS = 30
SANDBOX_MEMORY_LIMIT = "512m"
OUTPUT_DIR = Path("output")
