import logging
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.faculty import Faculty

logger = logging.getLogger(__name__)


def _seed_fallback_allowed(db: Optional[AsyncSession]) -> bool:
    if db is None:
        return True
    bind = getattr(db, "bind", None)
    return getattr(getattr(bind, "dialect", None), "name", None) == "sqlite"


class FacultyService:
    @staticmethod
    async def get_all_faculty(
        db: Optional[AsyncSession],
        dept_id: Optional[int] = None,
        designation: Optional[str] = None,
        cadre: Optional[str] = None,
        is_external: Optional[bool] = None,
        search: Optional[str] = None
    ) -> Dict[str, Any]:
        """Fetch all faculty members with workload stats and academic cadres from DB asynchronously."""
        if db is None:
            cache_source = "offline-seed"
        elif _seed_fallback_allowed(db):
            cache_source = "sqlite-db"
        else:
            cache_source = "tenant-db"
        cache_key = f"{cache_source}:{dept_id or 'all'}:{designation or 'all'}:{cadre or 'all'}:{is_external}:{search or 'all'}"
        inst_id = (getattr(db, "info", {}) or {}).get("institution_id") if db is not None else None
        from app.core.redis_cache import RedisCacheManager
        try:
            cached_data = await RedisCacheManager.get_entities_cache("faculty", cache_key, institution_id=inst_id)
            if cached_data is not None:
                return cached_data
        except Exception:
            pass

        total_db = 0
        if db is not None:
            try:
                from sqlalchemy import func
                cnt_stmt = select(func.count(Faculty.id))
                if type(inst_id) is int and inst_id > 0:
                    cnt_stmt = cnt_stmt.where(Faculty.institution_id == inst_id)
                total_db = (await db.execute(cnt_stmt)).scalar() or 0
                if total_db > 0:
                    stmt = select(Faculty)
                    if type(inst_id) is int and inst_id > 0:
                        stmt = stmt.where(Faculty.institution_id == inst_id)
                    if dept_id:
                        stmt = stmt.where(Faculty.dept_id == dept_id)
                    if designation:
                        stmt = stmt.where(Faculty.designation == designation)
                    if cadre:
                        stmt = stmt.where(Faculty.cadre == cadre)
                    if is_external is not None:
                        stmt = stmt.where(Faculty.is_external == is_external)
                    if search:
                        stmt = stmt.where(Faculty.name.ilike(f"%{search}%"))

                    res = await db.execute(stmt)
                    faculty_members = res.scalars().all()
                    items = [
                        {
                            "id": f.id,
                            "name": f.name,
                            "employee_id": f.employee_id,
                            "designation": f.designation,
                            "cadre": f.cadre,
                            "admin_role": f.admin_role,
                            "relief_hours": f.relief_hours,
                            "max_hours": f.max_hours_per_week,
                            "is_external": f.is_external,
                            "hours_this_week": getattr(f, "hours_this_week", 0),
                            "dept_id": f.dept_id,
                        }
                        for f in faculty_members
                    ]
                    result = {"total": len(items), "count": len(items), "items": items}
                    try:
                        await RedisCacheManager.set_entities_cache("faculty", result, cache_key, ttl_seconds=3600, institution_id=inst_id)
                    except Exception:
                        pass
                    return result
            except Exception as ex:
                logger.error("[FacultyService] Error querying faculty from DB: %s", ex)
                raise

        # Seed data is only an offline fallback for callers without a DB
        # session. A tenant session with zero visible rows must remain empty.
        if not _seed_fallback_allowed(db):
            return {"total": 0, "count": 0, "items": []}

        from app.core.seed_cache import get_seed_data
        seed = get_seed_data()
        raw_facs = seed.get("faculty", [])
        items = []
        for idx, f in enumerate(raw_facs, start=1):
            if isinstance(f, dict):
                name = f.get("name", "")
                desig = f.get("designation", "Assistant Professor")
                c_cadre = f.get("cadre")
                a_role = f.get("admin_role")
                r_hours = f.get("relief_hours", 0)
                emp_id = f.get("employee_id")
                is_ext = f.get("is_external", False)
                max_h = f.get("max_hours_per_week", 16)
            else:
                name = str(f)
                desig = "Assistant Professor"
                c_cadre = None
                a_role = None
                r_hours = 0
                emp_id = None
                is_ext = False
                max_h = 16
            if name:
                items.append({
                    "id": idx,
                    "name": name,
                    "employee_id": emp_id,
                    "designation": desig,
                    "cadre": c_cadre,
                    "admin_role": a_role,
                    "relief_hours": r_hours,
                    "max_hours": max_h,
                    "is_external": is_ext,
                    "hours_this_week": 12,
                    "dept_id": 1
                })

        if designation:
            items = [f for f in items if f["designation"] == designation]
        if cadre:
            items = [f for f in items if f.get("cadre") == cadre]
        if is_external is not None:
            items = [f for f in items if f.get("is_external") == is_external]
        if search:
            items = [f for f in items if search.lower() in str(f.get("name") or "").lower()]

        result = {"total": len(items), "count": len(items), "items": items}
        try:
            await RedisCacheManager.set_entities_cache("faculty", result, cache_key, ttl_seconds=3600, institution_id=inst_id)
        except Exception:
            pass
        return result

    @staticmethod
    async def get_by_id(db: AsyncSession, faculty_id: int) -> Optional[Faculty]:
        stmt = select(Faculty).where(Faculty.id == faculty_id)
        res = await db.execute(stmt)
        return res.scalar_one_or_none()
