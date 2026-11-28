from typing import Optional
from sqlalchemy import select
from app.core.tenant_context import current_institution_id
from app.models.faculty import Faculty
from app.models.subject import Subject
from app.models.system_setting import SystemSetting

KEY = "studio_substitute_qualifications"


def _tenant_id(db) -> Optional[int]:
    info = getattr(db, "info", {})
    inst_id = info.get("institution_id") if isinstance(info, dict) else None
    if inst_id is None:
        inst_id = current_institution_id()
    return inst_id if isinstance(inst_id, int) and not isinstance(inst_id, bool) and inst_id >= 1 else None


async def read_qualifications(db):
    inst_id = _tenant_id(db)
    stmt = select(SystemSetting.value).where(SystemSetting.key == KEY)
    if inst_id is not None:
        stmt = stmt.where(SystemSetting.institution_id == inst_id)
    value = await db.scalar(stmt)
    return value if isinstance(value, list) else []


async def save_qualifications(db, records):
    if not isinstance(records, list) or len(records) > 5000:
        raise ValueError("Provide up to 5000 qualification records")
    inst_id = _tenant_id(db)
    fac_stmt = select(Faculty.id)
    sub_stmt = select(Subject.code)
    if inst_id is not None:
        fac_stmt = fac_stmt.where(Faculty.institution_id == inst_id)
        sub_stmt = sub_stmt.where(Subject.institution_id == inst_id)
    faculty = set((await db.scalars(fac_stmt)).all())
    subjects = set((await db.scalars(sub_stmt)).all())
    clean = {}
    for item in records:
        if not isinstance(item, dict):
            raise ValueError("Each qualification must be an object")
        fid, code = item.get("faculty_id"), item.get("subject")
        if type(fid) is not int or fid not in faculty or not isinstance(code, str) or code not in subjects:
            raise ValueError("Every qualification needs an existing faculty ID and subject code")
        clean[fid, code] = {"faculty_id": fid, "subject": code}
    value = list(clean.values())
    row_stmt = select(SystemSetting).where(SystemSetting.key == KEY)
    if inst_id is not None:
        row_stmt = row_stmt.where(SystemSetting.institution_id == inst_id)
    row = await db.scalar(row_stmt.with_for_update())
    if row:
        row.value = value
    else:
        db.add(SystemSetting(institution_id=inst_id or 1, key=KEY, value=value))
    await db.commit()
    return value
