from typing import Optional
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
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


def _qualification_upsert_statement(institution_id: int, value: list, dialect_name: str):
    values = {"institution_id": institution_id, "key": KEY, "value": value}
    if dialect_name == "postgresql":
        insert_stmt = postgresql_insert(SystemSetting).values(**values)
    elif dialect_name == "sqlite":
        insert_stmt = sqlite_insert(SystemSetting).values(**values)
    else:
        raise RuntimeError(f"Tenant-safe qualification upsert is unsupported for {dialect_name}")
    return insert_stmt.on_conflict_do_update(
        index_elements=[SystemSetting.institution_id, SystemSetting.key],
        set_={"value": insert_stmt.excluded.value},
    )


async def read_qualifications(db):
    inst_id = _tenant_id(db)
    if inst_id is None:
        return []
    stmt = select(SystemSetting.value).where(SystemSetting.key == KEY)
    stmt = stmt.where(SystemSetting.institution_id == inst_id)
    value = await db.scalar(stmt)
    return value if isinstance(value, list) else []


async def save_qualifications(db, records):
    if not isinstance(records, list) or len(records) > 5000:
        raise ValueError("Provide up to 5000 qualification records")
    inst_id = _tenant_id(db)
    if inst_id is None:
        raise ValueError("Authenticated institution context is required")
    fac_stmt = select(Faculty.id)
    sub_stmt = select(Subject.code)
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
    await db.execute(_qualification_upsert_statement(inst_id, value, db.get_bind().dialect.name))
    await db.commit()
    return value
