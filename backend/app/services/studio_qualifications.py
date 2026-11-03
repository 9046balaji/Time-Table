from sqlalchemy import select
from app.models.faculty import Faculty
from app.models.subject import Subject
from app.models.system_setting import SystemSetting

KEY = "studio_substitute_qualifications"


async def read_qualifications(db):
    value = await db.scalar(select(SystemSetting.value).where(SystemSetting.key == KEY))
    return value if isinstance(value, list) else []


async def save_qualifications(db, records):
    if not isinstance(records, list) or len(records) > 5000:
        raise ValueError("Provide up to 5000 qualification records")
    faculty = set((await db.scalars(select(Faculty.id))).all())
    subjects = set((await db.scalars(select(Subject.code))).all())
    clean = {}
    for item in records:
        if not isinstance(item, dict):
            raise ValueError("Each qualification must be an object")
        fid, code = item.get("faculty_id"), item.get("subject")
        if type(fid) is not int or fid not in faculty or not isinstance(code, str) or code not in subjects:
            raise ValueError("Every qualification needs an existing faculty ID and subject code")
        clean[fid, code] = {"faculty_id": fid, "subject": code}
    value = list(clean.values())
    row = await db.scalar(select(SystemSetting).where(SystemSetting.key == KEY).with_for_update())
    if row:
        row.value = value
    else:
        db.add(SystemSetting(key=KEY, value=value))
    await db.commit()
    return value
