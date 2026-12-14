from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT / "data"
DB_URL = f"sqlite:///{DATA_DIR / 'drishti.db'}"
DOCS_STATE_DIR = ROOT / "docs_state"
TRACE_LOG = DOCS_STATE_DIR / "TRACE_LOG.jsonl"
MAX_REPAIR_RETRIES = 2
MARKET_DATA_STALENESS_HOURS = 24
