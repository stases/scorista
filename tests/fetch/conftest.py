import sys
from pathlib import Path

# Match the import path of "uv run scripts/fetch/<dataset>.py".
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "fetch"))
