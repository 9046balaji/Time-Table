"""Also enable routing when pytest is invoked from backend/."""
import sys
from pathlib import Path
from dotenv import load_dotenv

# Settings otherwise resolves .env relative to cwd, which differs when pytest
# starts in backend/. Preserve explicitly supplied CI/shell values.
load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
sys.path.insert(0, str(Path(__file__).resolve().parent / "tests"))
pytest_plugins = ["pytest_environment_router"]
