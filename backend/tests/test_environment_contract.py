import importlib.util
from pathlib import Path

import pytest


def _load_contract_module():
    """Load the checkout script from either the host or `/app` container root."""
    test_file = Path(__file__).resolve()
    candidate_roots = (test_file.parents[1], test_file.parents[2])
    module_path = next(
        (root / "scripts" / "check_environment_contract.py"
         for root in candidate_roots
         if (root / "scripts" / "check_environment_contract.py").is_file()),
        None,
    )
    if module_path is None:
        raise ImportError(
            "Could not locate scripts/check_environment_contract.py relative to the test checkout"
        )
    spec = importlib.util.spec_from_file_location("check_environment_contract", module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load environment contract checker at {module_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pytestmark = pytest.mark.no_db


@pytest.fixture(scope="module")
def contract():
    # Resolve the checkout script when a test executes. Backend Docker collection
    # imports tests from /app/tests, but only host execution has the root scripts/
    # tree available; the auto-router sends this module to that host lane.
    return _load_contract_module()


def _write(root: Path, relative: str, content: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def test_contract_detects_missing_stale_and_does_not_read_private_env(tmp_path, monkeypatch, contract):
    monkeypatch.setattr(contract, "UNDOCUMENTED_EXCEPTIONS", {})
    _write(
        tmp_path,
        ".env.example",
        "DOCUMENTED_USED=placeholder\nDOCUMENTED_STALE=placeholder\n",
    )
    _write(
        tmp_path,
        "backend/app/core/config.py",
        "class Settings:\n    DOCUMENTED_USED: str = ''\n    PYDANTIC_MISSING: str = ''\n",
    )
    _write(
        tmp_path,
        "backend/app/services/runtime.py",
        'import os\nvalue = os.getenv("PYTHON_MISSING")\n',
    )
    _write(tmp_path, "frontend/src/runtime.ts", "const url = process.env.FRONTEND_MISSING;\n")
    _write(
        tmp_path,
        "docker-compose.prod.yml",
        "services:\n  api:\n    environment:\n      UNDOCUMENTED_DEPLOYMENT: ${UNDOCUMENTED_DEPLOYMENT:?required}\n"
        "    build:\n      args:\n        NEXT_PUBLIC_ORIGIN: ${UNDOCUMENTED_BUILD}\n",
    )
    _write(tmp_path, ".env", "PRIVATE_SECRET_VALUE=must-not-be-read-or-printed\n")

    original_read_text = Path.read_text

    def deny_private_env(path: Path, *args, **kwargs):
        if path.name == ".env":
            raise AssertionError("the checker must never open .env")
        return original_read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", deny_private_env)
    missing, stale, stale_exceptions = contract.check_contract(tmp_path)

    assert missing == {
        "PYDANTIC_MISSING",
        "PYTHON_MISSING",
        "FRONTEND_MISSING",
        "UNDOCUMENTED_DEPLOYMENT",
        "UNDOCUMENTED_BUILD",
    }
    assert stale == {"DOCUMENTED_STALE"}
    assert stale_exceptions == set()


def test_documented_variables_are_compared_by_name_only(tmp_path, contract):
    _write(tmp_path, ".env.example", "SAFE_NAME=token-shaped-example\n# COMMENTED_NAME=ignored\n")
    assert contract.documented_names(tmp_path) == {"SAFE_NAME"}


def test_intentional_undocumented_exception_requires_a_live_reference(tmp_path, monkeypatch, contract):
    monkeypatch.setattr(contract, "UNDOCUMENTED_EXCEPTIONS", {
        "GIT_COMMIT": "build metadata injected by deployment tooling",
    })
    _write(tmp_path, ".env.example", "\n")
    _write(
        tmp_path,
        "backend/app/services/build.py",
        'import os\nvalue = os.getenv("GIT_COMMIT")\n',
    )
    missing, stale, stale_exceptions = contract.check_contract(tmp_path)
    assert missing == set()
    assert stale == set()
    assert stale_exceptions == set()
