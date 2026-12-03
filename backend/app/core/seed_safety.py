"""Credential-safe target identity and explicit force-seed authorization."""

from pathlib import Path
from urllib.parse import quote


DISPOSABLE_TARGET_ALLOWLIST_ENV = "TIMETABLE_DISPOSABLE_DATABASE_ALLOWLIST"


def database_target_identity(url) -> str:
    """Return a target identity with the role name but never the password."""
    driver = str(url.drivername)
    if url.query:
        # URL options can redirect hosts, select schemas, or carry other
        # connection behavior. Refuse force mode instead of omitting them from
        # the displayed/confirmed identity.
        raise RuntimeError(
            "Forced seeding cannot identify database URLs with query options; "
            "use a plain target URL or a separately reviewed maintenance path."
        )
    if driver.startswith("sqlite"):
        database = url.database or ":memory:"
        if database == ":memory:":
            return "sqlite:///:memory:"
        return f"sqlite:///{Path(database).resolve().as_posix()}"

    missing = [
        label
        for label, value in (
            ("username", url.username),
            ("host", url.host),
            ("port", url.port),
            ("database", url.database),
        )
        if value is None or value == ""
    ]
    if missing:
        raise RuntimeError(
            "Forced seeding requires explicit database URL components: "
            + ", ".join(missing)
            + ". Defaults from PGUSER/PGHOST or driver configuration are not accepted."
        )

    username = quote(url.username, safe="")
    host = url.host
    port = str(url.port)
    database = url.database
    return f"{driver}://{username}@{host}:{port}/{database}"


def authorize_forced_seed(database_url, confirmation: str | None, allowlist: str | None) -> str:
    """Require explicit disposable-target allowlisting and exact confirmation."""
    target = database_target_identity(database_url)
    allowed_targets = {
        item.strip()
        for item in (allowlist or "").split(";")
        if item.strip()
    }
    if target not in allowed_targets:
        raise RuntimeError(
            "Forced seeding is blocked: database target is not on the disposable-target "
            f"allowlist ({target}). Passwords are intentionally omitted."
        )
    if confirmation != target:
        raise RuntimeError(
            "Forced seeding is blocked: pass --confirm-disposable-target with the exact "
            f"configured target identity ({target}). Passwords are intentionally omitted."
        )
    return target
