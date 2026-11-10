"""Static regressions for the Phase 0.1A secret exposure boundary."""

from pathlib import Path
import re


REPO_ROOT = Path(__file__).resolve().parents[2]


def _assignment_values(text: str, key: str) -> list[str]:
    pattern = rf"(?m)^\s*{re.escape(key)}\s*=\s*(.*?)\s*$"
    return re.findall(pattern, text)


def test_example_configuration_has_no_demo_credentials():
    example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")

    for key in (
        "DEMO_LOGIN_PASSWORD_HASH",
        "NEXT_PUBLIC_DEMO_PASSWORD",
    ):
        assert _assignment_values(example, key) == []


def test_demo_credentials_are_not_registered_in_application_settings():
    config = (REPO_ROOT / "backend/app/core/config.py").read_text(encoding="utf-8")
    security = (REPO_ROOT / "backend/app/core/security.py").read_text(encoding="utf-8")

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
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert not re.search(r"(?m)^\s*-\s*DEMO_LOGIN_(?:USERNAME|PASSWORD_HASH)=", compose)
    assert not re.search(r"(?m)^\s*-\s*NEXT_PUBLIC_DEMO_(?:USERNAME|PASSWORD)=", compose)


def test_production_compose_requires_redis_and_jwt_secrets():
    compose = (REPO_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")

    for key in ("REDIS_PASSWORD", "SECRET_KEY"):
        assert re.search(rf"\$\{{{key}:\?Set [^}}]+\}}", compose)
        assert not re.search(rf"\$\{{{key}:-[^}}]*\}}", compose)
