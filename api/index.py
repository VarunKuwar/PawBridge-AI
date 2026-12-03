"""Vercel Serverless entrypoint exposing the FastAPI app."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.main import app  # noqa: E402, F401
from backend.seed import seed_database  # noqa: E402

# Ensure SQLite DB in /tmp is seeded on serverless cold start
seed_database()
