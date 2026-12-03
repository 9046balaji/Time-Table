import asyncio
from sqlalchemy import select, text
from sqlalchemy.orm import selectinload
from app.core.database import async_session_factory
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.faculty import Faculty

async def main():
    async with async_session_factory() as session:
        await session.execute(text("SET app.current_institution_id = '1'"))
        fac_names = ["DR. B. N. NAVEEN KUMAR", "Mr. PLN Manoj Kumar", "GUNTI VASANTHI"]
        q = await session.execute(
            select(SectionSubject, Subject, Section, Faculty)
            .join(Subject, SectionSubject.subject_id == Subject.id)
            .join(Section, SectionSubject.section_id == Section.id)
            .outerjoin(Faculty, SectionSubject.lecture_faculty_id == Faculty.id)
            .where(Faculty.name.in_(fac_names))
        )
        print("=== LECTURE ALLOCATIONS ===")
        for ss, sub, sec, fac in q.all():
            print(f"{fac.name} -> {sec.name} | {sub.code} | L={ss.lecture_slots_needed}, T={ss.tutorial_slots_needed}, P={ss.lab_slots_needed}")

        q_lab = await session.execute(
            select(SectionSubject, Subject, Section, Faculty)
            .join(Subject, SectionSubject.subject_id == Subject.id)
            .join(Section, SectionSubject.section_id == Section.id)
            .outerjoin(Faculty, SectionSubject.lab_lead_faculty_id == Faculty.id)
            .where(Faculty.name.in_(fac_names))
        )
        print("=== LAB ALLOCATIONS ===")
        for ss, sub, sec, fac in q_lab.all():
            print(f"{fac.name} -> {sec.name} | {sub.code} | L={ss.lecture_slots_needed}, T={ss.tutorial_slots_needed}, P={ss.lab_slots_needed}")

if __name__ == "__main__":
    asyncio.run(main())
