import logging
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.models.section import Section
from app.models.branch import Branch
from app.core.seed_cache import get_seed_data

logger = logging.getLogger(__name__)


def _seed_fallback_allowed(db: Optional[AsyncSession]) -> bool:
    if db is None:
        return True
    bind = getattr(db, "bind", None)
    return getattr(getattr(bind, "dialect", None), "name", None) == "sqlite"


class SectionService:
    @classmethod
    def _get_seed_sections(cls) -> List[Dict[str, Any]]:
        seed = get_seed_data()
        sec_list = seed.get("sections", [])
        if sec_list:
            res = []
            for idx, s in enumerate(sec_list, start=1):
                sname = str(s.get("name") or s.get("id"))
                clean_name = sname.replace(" ", "").upper()
                if clean_name.startswith("IV"):
                    y_val = 4
                elif clean_name.startswith("III"):
                    y_val = 3
                elif clean_name.startswith("II"):
                    y_val = 2
                elif clean_name.startswith("I"):
                    y_val = 1
                else:
                    y_val = int(s.get("year_level", 2))

                if "BS(DS)" in clean_name:
                    bcode = "BS(DS)"
                elif "MSC(DS)" in clean_name:
                    bcode = "MSC(DS)"
                elif "MTECH" in clean_name or "M.TECH" in clean_name:
                    bcode = "M.TECH"
                elif "CSBS" in clean_name:
                    bcode = "CSBS"
                elif "AIML" in clean_name:
                    bcode = "AIML"
                elif "IOT" in clean_name:
                    bcode = "IOT"
                elif "DS" in clean_name:
                    bcode = "DS"
                elif "CS" in clean_name:
                    bcode = "CS"
                else:
                    bcode = "OTHER"

                res.append({
                    "id": s.get("id", idx),
                    "name": sname,
                    "label": s.get("label", "A"),
                    "branch": bcode,
                    "year": y_val,
                    "year_level": f"{y_val}st Year" if y_val == 1 else (f"{y_val}nd Year" if y_val == 2 else (f"{y_val}rd Year" if y_val == 3 else f"{y_val}th Year")),
                    "strength": int(s.get("strength", 60)),
                    "is_active": s.get("is_active", True)
                })
            return res
        return []

    @classmethod
    async def list_sections(
        cls,
        db: Optional[AsyncSession],
        branch: Optional[str] = None,
        year: Optional[int] = None,
        is_active: Optional[bool] = None
    ) -> Dict[str, Any]:
        if db is None:
            cache_source = "offline-seed"
        elif _seed_fallback_allowed(db):
            cache_source = "sqlite-db"
        else:
            cache_source = "tenant-db"
        cache_key = f"{cache_source}:{branch or 'all'}:{year or 'all'}:{is_active}"
        inst_id = (getattr(db, "info", {}) or {}).get("institution_id") if db is not None else None
        from app.core.redis_cache import RedisCacheManager
        try:
            cached_data = await RedisCacheManager.get_entities_cache("sections", cache_key, institution_id=inst_id)
            if cached_data is not None:
                return cached_data
        except Exception:
            pass

        items: List[Dict[str, Any]] = []
        total_db = 0
        if db is not None:
            try:
                import re as _re
                from sqlalchemy import func
                cnt_stmt = select(func.count(Section.id))
                if type(inst_id) is int and inst_id > 0:
                    cnt_stmt = cnt_stmt.where(Section.institution_id == inst_id)
                total_db = (await db.execute(cnt_stmt)).scalar() or 0
                if total_db > 0:
                    stmt = select(Section).options(selectinload(Section.branch)).order_by(Section.name)
                    if type(inst_id) is int and inst_id > 0:
                        stmt = stmt.where(Section.institution_id == inst_id)
                    if is_active is not None:
                        stmt = stmt.where(Section.is_active == is_active)
                    res = await db.execute(stmt)
                    db_sections = res.scalars().all()
                    for s in db_sections:
                        s_name = s.name or ""
                        clean_name = s_name.replace(" ", "").upper()
                        if s.branch and s.branch.code:
                            b_code = s.branch.code
                        elif "BS(DS)" in clean_name:
                            b_code = "BS(DS)"
                        elif "MSC(DS)" in clean_name:
                            b_code = "MSC(DS)"
                        elif "MTECH" in clean_name or "M.TECH" in clean_name:
                            b_code = "M.TECH"
                        elif _re.search(r"\bCSBS\b", s_name.upper()):
                            b_code = "CSBS"
                        elif _re.search(r"\bAIML\b", s_name.upper()):
                            b_code = "AIML"
                        elif _re.search(r"\bIOT\b", s_name.upper()):
                            b_code = "IOT"
                        elif _re.search(r"\bDS\b", s_name.upper()):
                            b_code = "DS"
                        elif _re.search(r"\bCS\b", s_name.upper()):
                            b_code = "CS"
                        else:
                            b_code = "OTHER"

                        if getattr(s, "year_level", None) in (1, 2, 3, 4):
                            y_num = int(s.year_level)
                        elif _re.match(r"^IV(?:\b|[\s\-])", s_name.strip().upper()):
                            y_num = 4
                        elif _re.match(r"^III(?:\b|[\s\-])", s_name.strip().upper()):
                            y_num = 3
                        elif _re.match(r"^II(?:\b|[\s\-])", s_name.strip().upper()):
                            y_num = 2
                        elif _re.match(r"^I(?:\b|[\s\-])", s_name.strip().upper()):
                            y_num = 1
                        else:
                            y_num = 2

                        items.append({
                            "id": s.id,
                            "name": s.name,
                            "label": getattr(s, "label", "A"),
                            "branch": b_code,
                            "year": y_num,
                            "year_level": f"{y_num}st Year" if y_num == 1 else (f"{y_num}nd Year" if y_num == 2 else (f"{y_num}rd Year" if y_num == 3 else f"{y_num}th Year")),
                            "strength": getattr(s, "strength", 60),
                            "is_active": getattr(s, "is_active", True)
                        })
                elif _seed_fallback_allowed(db):
                    items = cls._get_seed_sections()
            except Exception as ex:
                logger.error("[SectionService] Error querying sections from DB: %s", ex)
                raise
        else:
            items = cls._get_seed_sections()

        filtered = items
        if branch and branch != "ALL":
            b_target = branch.strip().upper()
            filtered = [s for s in filtered if str(s.get("branch") or "").strip().upper() == b_target]
        if year and year != "ALL":
            y_target = str(year).strip()
            filtered = [s for s in filtered if str(s.get("year") or "").strip() == y_target]
        if is_active is not None:
            filtered = [s for s in filtered if s.get("is_active") == is_active]

        result = {
            "total": len(items),
            "count": len(filtered),
            "items": filtered
        }
        try:
            await RedisCacheManager.set_entities_cache("sections", result, cache_key, ttl_seconds=3600, institution_id=inst_id)
        except Exception:
            pass
        return result

    @staticmethod
    async def get_by_id(db: AsyncSession, section_id: int) -> Optional[Section]:
        stmt = select(Section).options(selectinload(Section.branch)).where(Section.id == section_id)
        res = await db.execute(stmt)
        return res.scalar_one_or_none()
