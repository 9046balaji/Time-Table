"""Static regressions for the Phase 0.1A secret exposure boundary."""

from pathlib import Path
import re
import pytest


from audit_test_support import repository_root, require_asset

REPO_ROOT = repository_root()


def _assignment_values(text: str, key: str) -> list[str]:
    pattern = rf"(?m)^\s*{re.escape(key)}\s*=\s*(.*?)\s*$"
    return re.findall(pattern, text)


def test_example_configuration_has_no_demo_credentials():
    example_path = require_asset(".env.example")
    example = example_path.read_text(encoding="utf-8")

    for key in (
        "DEMO_LOGIN_PASSWORD_HASH",
        "NEXT_PUBLIC_DEMO_PASSWORD",
    ):
        assert _assignment_values(example, key) == []


def test_demo_credentials_are_not_registered_in_application_settings():
    candidates_config = [
        REPO_ROOT / "backend/app/core/config.py",
        Path(__file__).resolve().parents[1] / "app" / "core" / "config.py",
        Path("/app/app/core/config.py"),
    ]
    config_path = next((p for p in candidates_config if p.exists()), None)
    candidates_security = [
        REPO_ROOT / "backend/app/core/security.py",
        Path(__file__).resolve().parents[1] / "app" / "core" / "security.py",
        Path("/app/app/core/security.py"),
    ]
    security_path = next((p for p in candidates_security if p.exists()), None)

    assert config_path and config_path.exists(), "config.py not found"
    assert security_path and security_path.exists(), "security.py not found"

    config = config_path.read_text(encoding="utf-8")
    security = security_path.read_text(encoding="utf-8")

    assert "DEMO_LOGIN_USERNAME" not in config
    assert "DEMO_LOGIN_PASSWORD_HASH" not in config
    assert "DEMO_LOGIN_USERNAME" not in security
    assert "DEMO_LOGIN_PASSWORD_HASH" not in security


def test_legacy_dotenv_demo_entry_is_not_loaded_or_registered():
    from app.core.config import Settings
    from app.core.security import get_bootstrap_accounts

    loaded = Settings()
    assert not hasattr(loaded, "DEMO_LOGIN_USERNAME")
    assert not hasattr(loaded, "DEMO_LOGIN_PASSWORD_HASH")
    assert "demo@local.test" not in get_bootstrap_accounts()


def test_development_compose_does_not_inject_demo_credentials():
    compose_path = require_asset("docker-compose.yml")
    compose = compose_path.read_text(encoding="utf-8")

    assert not re.search(r"(?m)^\s*-\s*DEMO_LOGIN_(?:USERNAME|PASSWORD_HASH)=", compose)
    assert not re.search(r"(?m)^\s*-\s*NEXT_PUBLIC_DEMO_(?:USERNAME|PASSWORD)=", compose)


def test_production_compose_requires_redis_and_jwt_secrets():
    compose_path = require_asset("docker-compose.prod.yml")
    compose = compose_path.read_text(encoding="utf-8")

    for key in ("REDIS_PASSWORD", "SECRET_KEY"):
        assert re.search(rf"\$\{{{key}:\?Set [^}}]+\}}", compose)
        assert not re.search(rf"\$\{{{key}:-[^}}]*\}}", compose)

    assert "NEXT_PUBLIC_DEMO_USERNAME" not in compose
    assert "NEXT_PUBLIC_DEMO_PASSWORD" not in compose


def test_frontend_does_not_embed_demo_credentials_in_public_assets():
    auth_gate = require_asset("frontend/src/components/auth/AuthGate.tsx").read_text(encoding="utf-8")
    dockerfile = require_asset("frontend/Dockerfile").read_text(encoding="utf-8")

    assert "QUICK_SIGN_IN" not in auth_gate
    assert "NEXT_PUBLIC_DEMO_USERNAME" not in auth_gate + dockerfile
    assert "NEXT_PUBLIC_DEMO_PASSWORD" not in auth_gate + dockerfile
