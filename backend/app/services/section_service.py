import logging
import re
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.models.section import Section
from app.core.seed_cache import get_seed_data

logger = logging.getLogger(__name__)


def _seed_fallback_allowed(db: Optional[AsyncSession]) -> bool:
    if db is None:
        return True
    bind = getattr(db, "bind", None)
    return getattr(getattr(bind, "dialect", None), "name", None) == "sqlite"


class SectionService:
    @staticmethod
    def _section_context_fields(section: Any) -> Dict[str, Any]:
        """Expose persisted section scope; never infer hierarchy from display text."""
        branch = getattr(section, "branch", None)
        raw_code = getattr(branch, "code", None) if branch is not None else None
        raw_name = getattr(branch, "name", None) if branch is not None else None
        code = str(raw_code).strip() if raw_code is not None and str(raw_code).strip() else None
        name = str(raw_name).strip() if raw_name is not None and str(raw_name).strip() else None
        return {
            "branch_id": getattr(section, "branch_id", None),
            "branch_code": code,
            "branch_name": name,
            "branch": code,
            "academic_year_id": getattr(section, "academic_year_id", None),
        }

    @staticmethod
    def _resolve_year_number(year_level: Any, section_name: Any = None) -> Optional[int]:
        """Parse an explicit persisted academic level without inferring it from a display name."""
        def parse_level(value: Any) -> Optional[int]:
            if type(value) is int:
                return value if value >= 1 else None
            raw = re.sub(r"[_-]+", " ", str(value or "").strip().upper())
            raw = " ".join(raw.split())
            if not raw:
                return None
            numeric = re.fullmatch(r"(?:YEAR\s*)?([1-9][0-9]*)(ST|ND|RD|TH)?(?:\s*YEAR)?", raw)
            if numeric:
                number = int(numeric.group(1))
                suffix = numeric.group(2)
                expected = (
                    "TH" if 10 <= number % 100 <= 13
                    else {1: "ST", 2: "ND", 3: "RD"}.get(number % 10, "TH")
                )
                return number if suffix is None or suffix == expected else None

            roman = re.fullmatch(r"(?:YEAR\s*)?([IVXLCDM]+)(?:\s*YEAR)?", raw)
            if not roman:
                return None
            symbols = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
            token = roman.group(1)
            total = sum(
                -symbols[token[index]] if index + 1 < len(token) and symbols[token[index]] < symbols[token[index + 1]]
                else symbols[token[index]]
                for index in range(len(token))
            )
            digits = [
                (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
                (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
                (5, "V"), (4, "IV"), (1, "I"),
            ]
            remaining = total
            canonical = ""
            for amount, symbol in digits:
                while remaining >= amount:
                    canonical += symbol
                    remaining -= amount
            return total if 1 <= total <= 3999 and canonical == token else None

        if year_level is not None:
            # A present-but-invalid explicit field must remain unknown instead
            # of being replaced by a guess from the section display name.
            return parse_level(year_level)
        return None

    @staticmethod
    def _year_label(year_level: Optional[int]) -> str:
        if year_level is None:
            return "Year not recorded"
        suffix = "th" if 11 <= year_level % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(year_level % 10, "th")
        return f"{year_level}{suffix} Year"

    @classmethod
    def _get_seed_sections(cls) -> List[Dict[str, Any]]:
        seed = get_seed_data()
        sec_list = seed.get("sections", [])
        if sec_list:
            res = []
            for idx, s in enumerate(sec_list, start=1):
                sname = str(s.get("name") or s.get("id"))
                y_val = cls._resolve_year_number(s.get("year_level"), sname)

                branch_code = s.get("branch_code") or s.get("branch")
                branch_name = s.get("branch_name")
                branch_code = str(branch_code).strip() if branch_code is not None and str(branch_code).strip() else None
                branch_name = str(branch_name).strip() if branch_name is not None and str(branch_name).strip() else None

                res.append({
                    "id": s.get("id", idx),
                    "name": sname,
                    "label": s.get("label"),
                    "branch_id": s.get("branch_id"),
                    "branch_code": branch_code,
                    "branch_name": branch_name,
                    "branch": branch_code,
                    "academic_year_id": s.get("academic_year_id"),
                    "year": y_val,
                    "year_level": cls._year_label(y_val),
                    "strength": s.get("strength"),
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
        # Bump the payload cache namespace because this response now carries
        # authoritative branch and academic-period identifiers.
        cache_key = f"section-context-v2:{cache_source}:{branch or 'all'}:{year or 'all'}:{is_active}"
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
                        section_context = cls._section_context_fields(s)

                        y_num = cls._resolve_year_number(getattr(s, "year_level", None), s_name)

                        items.append({
                            "id": s.id,
                            "name": s.name,
                            "label": getattr(s, "label", None),
                            **section_context,
                            "year": y_num,
                            "year_level": cls._year_label(y_num),
                            "strength": getattr(s, "strength", None),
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
