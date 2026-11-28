"""Read-only automated cutover and staging security readiness auditor."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession


class CutoverReadinessService:
    """Evaluate database security, schema parity, infrastructure, and publication gates."""

    @staticmethod
    def _alembic_code_heads() -> List[str]:
        try:
            from alembic.config import Config
            from alembic.script import ScriptDirectory

            backend_dir = Path(__file__).resolve().parents[2]
            alembic_ini = backend_dir / "alembic.ini"
            script_dir = backend_dir / "alembic"
            if not script_dir.exists():
                return []
            cfg = Config(str(alembic_ini)) if alembic_ini.exists() else Config()
            cfg.set_main_option("script_location", str(script_dir))
            return list(ScriptDirectory.from_config(cfg).get_heads())
        except Exception:
            return []

    @classmethod
    async def evaluate(
        cls,
        db: AsyncSession,
        *,
        include_infra: bool = True,
        simulated_catalog: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Run non-mutating readiness checks across DB role, RLS, migrations, secrets, and active versions."""
        checks: List[Dict[str, Any]] = []
        dialect_name = getattr(getattr(getattr(db, "bind", None), "dialect", None), "name", "unknown")

        def add_check(
            check_id: str,
            name: str,
            status_val: str,
            summary: str,
            *,
            blocking: bool = True,
            details: Optional[Dict[str, Any]] = None,
        ) -> None:
            checks.append({
                "id": check_id,
                "name": name,
                "status": status_val,  # PASS | FAIL | WARN
                "blocking": blocking,
                "summary": summary,
                "details": details or {},
            })

        # 1. Runtime DB Role & RLS / Trigger / Migration Checks
        if simulated_catalog is not None:
            role_info = simulated_catalog.get("role", {})
            is_pg_like = True
            missing_rls = list(simulated_catalog.get("missing_forced_rls", []))
            no_policy = list(simulated_catalog.get("rls_without_policy", []))
            triggers = list(simulated_catalog.get("snapshot_triggers", []))
            db_heads = list(simulated_catalog.get("alembic_version", []))
            code_heads = list(simulated_catalog.get("code_heads", []))
        elif dialect_name == "postgresql":
            is_pg_like = True
            role_row = (
                await db.execute(
                    text(
                        "SELECT current_user, "
                        "(SELECT rolsuper FROM pg_roles WHERE rolname = current_user) AS rolsuper, "
                        "(SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user) AS rolbypassrls, "
                        "(SELECT rolcreatedb FROM pg_roles WHERE rolname = current_user) AS rolcreatedb, "
                        "(SELECT rolcreaterole FROM pg_roles WHERE rolname = current_user) AS rolcreaterole"
                    )
                )
            ).mappings().first()
            role_info = dict(role_row) if role_row else {}

            missing_rls = list(
                (
                    await db.execute(
                        text(
                            "SELECT c.relname FROM pg_class c "
                            "JOIN pg_namespace n ON n.oid = c.relnamespace "
                            "WHERE n.nspname = 'public' AND c.relkind = 'r' "
                            "AND (NOT c.relrowsecurity OR NOT c.relforcerowsecurity) "
                            "AND EXISTS (SELECT 1 FROM information_schema.columns ic "
                            "WHERE ic.table_schema = 'public' AND ic.table_name = c.relname "
                            "AND ic.column_name = 'institution_id') "
                            "ORDER BY c.relname"
                        )
                    )
                ).scalars().all()
            )
            no_policy = list(
                (
                    await db.execute(
                        text(
                            "SELECT c.relname FROM pg_class c "
                            "JOIN pg_namespace n ON n.oid = c.relnamespace "
                            "WHERE n.nspname = 'public' AND c.relkind = 'r' "
                            "AND c.relrowsecurity "
                            "AND NOT EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid) "
                            "ORDER BY c.relname"
                        )
                    )
                ).scalars().all()
            )
            triggers = list(
                (
                    await db.execute(
                        text("SELECT tgname FROM pg_trigger WHERE tgname = 'trg_protect_timetable_snapshots'")
                    )
                ).scalars().all()
            )
            try:
                db_heads = list(
                    (await db.execute(text("SELECT version_num FROM alembic_version"))).scalars().all()
                )
            except Exception:
                db_heads = []
            code_heads = cls._alembic_code_heads()
        else:
            is_pg_like = False
            role_info = {}
            missing_rls = []
            no_policy = []
            triggers = []
            db_heads = []
            code_heads = cls._alembic_code_heads()

        if is_pg_like:
            least_priv_ok = (
                bool(role_info)
                and role_info.get("rolsuper") is False
                and role_info.get("rolbypassrls") is False
                and role_info.get("rolcreatedb") is False
                and role_info.get("rolcreaterole") is False
            )
            add_check(
                "db_least_privilege",
                "Least-Privilege Runtime DB Role",
                "PASS" if least_priv_ok else "FAIL",
                (
                    f"Connected as restricted role '{role_info.get('current_user')}' (NOSUPERUSER, NOBYPASSRLS)."
                    if least_priv_ok
                    else f"Unsafe or elevated database role '{role_info.get('current_user')}' detected."
                ),
                details=role_info,
            )

            rls_ok = not missing_rls and not no_policy
            add_check(
                "rls_forced_coverage",
                "Forced PostgreSQL Row-Level Security",
                "PASS" if rls_ok else "FAIL",
                (
                    "All tenant tables enforce FORCE ROW LEVEL SECURITY with active policies."
                    if rls_ok
                    else f"{len(missing_rls)} table(s) missing FORCE RLS, {len(no_policy)} missing policies."
                ),
                details={"missing_forced_rls": missing_rls, "rls_without_policy": no_policy},
            )

            trig_ok = "trg_protect_timetable_snapshots" in triggers
            add_check(
                "snapshot_immutability_trigger",
                "Snapshot Immutability Trigger",
                "PASS" if trig_ok else "FAIL",
                (
                    "Trigger trg_protect_timetable_snapshots is installed."
                    if trig_ok
                    else "Snapshot protection trigger trg_protect_timetable_snapshots is missing."
                ),
            )

            head_ok = bool(db_heads) and bool(code_heads) and set(db_heads) == set(code_heads)
            add_check(
                "alembic_head_parity",
                "Alembic Migration Head Parity",
                "PASS" if head_ok else "FAIL",
                (
                    f"Database matches Alembic head {code_heads[0]}."
                    if head_ok
                    else f"Alembic revision mismatch: db={db_heads}, code={code_heads}."
                ),
                details={"db_heads": db_heads, "code_heads": code_heads},
            )
        else:
            add_check(
                "db_least_privilege",
                "PostgreSQL Production Role & Forced RLS",
                "FAIL",
                f"Non-PostgreSQL dialect '{dialect_name}' cannot certify production PostgreSQL RLS/role isolation.",
                details={"dialect": dialect_name},
            )

        # 2. SECRET_KEY Strength & Asyncpg Pool Hygiene
        from app.core.config import settings

        secret_val = str(getattr(settings, "SECRET_KEY", "") or "")
        weak_tokens = ("changeme", "secret", "password", "default", "dev_key", "test_key")
        secret_ok = len(secret_val) >= 32 and not any(tok in secret_val.lower() for tok in weak_tokens)
        add_check(
            "secret_key_hardening",
            "JWT Secret Entropy & Length",
            "PASS" if secret_ok else "FAIL",
            "SECRET_KEY meets >=32 character non-placeholder requirement." if secret_ok else "SECRET_KEY is short or placeholder-like.",
            details={"length": len(secret_val)},
        )

        # 3. Redis & Celery Worker Liveness
        if include_infra:
            from app.core.celery_health import get_celery_worker_status
            from app.core.redis_cache import RedisCacheManager

            redis_ok = False
            redis_client = RedisCacheManager.get_client()
            if redis_client is not None:
                try:
                    await redis_client.ping()
                    redis_ok = True
                except Exception:
                    redis_ok = False
            celery_status = await get_celery_worker_status()
            celery_ok = celery_status.get("status") == "ready"
            add_check(
                "redis_session_store",
                "Redis Shared Session & Revocation Store",
                "PASS" if redis_ok else "FAIL",
                "Redis shared store responds to PING." if redis_ok else "Redis session/revocation store is unreachable.",
            )
            add_check(
                "celery_worker_pool",
                "Durable Celery Solver Workers",
                "PASS" if celery_ok else "WARN",
                (
                    f"Celery worker pool ready ({celery_status.get('workers', 0)} active)."
                    if celery_ok
                    else "No Celery worker responded to inspect ping."
                ),
                blocking=False,
                details=celery_status,
            )

        # 4. Published Active Timetable Safety Check (Phase 1 invariant)
        from app.models.section import Section
        from app.models.timetable import TimetableEntry, TimetableVersion
        from app.services.version_lifecycle_service import VersionLifecycleService

        inst_id = db.info.get("institution_id")
        ver_stmt = select(TimetableVersion).where(TimetableVersion.is_current.is_(True))
        if type(inst_id) is int and inst_id >= 1:
            ver_stmt = ver_stmt.where(TimetableVersion.institution_id == inst_id)
        active_ver = (await db.execute(ver_stmt.order_by(TimetableVersion.id.desc()).limit(1))).scalar_one_or_none()

        if active_ver is None:
            add_check(
                "active_timetable_publication",
                "Active Published Timetable Safety",
                "WARN",
                "No timetable version is currently marked active (is_current=True); schedule requires explicit complete publication.",
                blocking=False,
            )
        else:
            slot_count = int(
                (
                    await db.execute(
                        select(func.count(TimetableEntry.id)).where(
                            TimetableEntry.timetable_version_id == active_ver.id
                        )
                    )
                ).scalar()
                or 0
            )
            sec_covered = int(
                (
                    await db.execute(
                        select(func.count(func.distinct(TimetableEntry.section_id))).where(
                            TimetableEntry.timetable_version_id == active_ver.id
                        )
                    )
                ).scalar()
                or 0
            )
            total_active = int(
                (
                    await db.execute(
                        select(func.count(Section.id)).where(
                            Section.institution_id == active_ver.institution_id,
                            Section.is_active.is_(True),
                        )
                    )
                ).scalar()
                or 0
            )
            cls_state = VersionLifecycleService.classify_version_state(
                slots_count=slot_count,
                sections_covered=sec_covered,
                total_active_sections=total_active,
                hard_violations_count=getattr(active_ver, "hard_violations_count", 0) or 0,
                is_current=True,
                source=getattr(active_ver, "source", None),
                notes=getattr(active_ver, "notes", None),
                period_config_snapshot=getattr(active_ver, "period_config_snapshot", None),
                constraint_config_snapshot=getattr(active_ver, "constraint_config_snapshot", None),
                session_contract_snapshot=getattr(active_ver, "session_contract_snapshot", None),
            )
            pub_ok = cls_state["publication_status"] == "PUBLISHED_COMPLETE"
            add_check(
                "active_timetable_publication",
                "Active Published Timetable Safety",
                "PASS" if pub_ok else "FAIL",
                (
                    f"Active version '{active_ver.version_label}' is PUBLISHED_COMPLETE ({sec_covered}/{total_active} sections)."
                    if pub_ok
                    else f"Active version '{active_ver.version_label}' has unsafe status '{cls_state['publication_status']}'."
                ),
                details={"version_id": active_ver.id, **cls_state},
            )

        passed_count = sum(1 for c in checks if c["status"] == "PASS")
        failed_count = sum(1 for c in checks if c["status"] == "FAIL")
        warning_count = sum(1 for c in checks if c["status"] == "WARN")
        has_blocker = any(c["status"] == "FAIL" and c["blocking"] for c in checks)

        return {
            "overall_verdict": "NO-GO" if has_blocker else "GO",
            "passed_count": passed_count,
            "failed_count": failed_count,
            "warning_count": warning_count,
            "total_checks": len(checks),
            "checks": checks,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
