"""Enable the repository's pytest environment router at startup."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend" / "tests"))
pytest_plugins = ["pytest_environment_router"]
