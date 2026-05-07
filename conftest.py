"""Pytest configuration.

Adds the project root to sys.path so that `from src.crawler import ...`
works regardless of where pytest is invoked from.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
