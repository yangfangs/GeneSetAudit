"""Let the suite run from a bare checkout, without `pip install -e .` first."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
