from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from epd.bridge_credentials import read_bridge_credentials

script_url, ingest_token = read_bridge_credentials()
os.environ["GAS_WEBAPP_URL"] = script_url
os.environ["GAS_INGEST_TOKEN"] = ingest_token
runpy.run_path(str(ROOT / "collector" / "post_codex.py"), run_name="__main__")
