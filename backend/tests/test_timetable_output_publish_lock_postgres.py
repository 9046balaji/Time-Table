"""Output-write fencing against publication on disposable PostgreSQL only."""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.academic_year import AcademicYear
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.services.timetable_output_integrity import lock_timetable_output_version


pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


async def test_output_writes_waiting_behind_publish_abort_and_published_rows_are_immutable(monkeypatch):
    raw_url = os.environ["MASTER_TEST_POSTGRES_URL"]
    parsed = make_url(raw_url)
    assert (
        parsed.host in {"localhost", "127.0.0.1"}
        and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
        and parsed.database == "master_test"
        and parsed.username == "codex"
    ), "This rehearsal is restricted to the router's fresh disposable PostgreSQL database."

    backend_root = __import__("pathlib").Path(__file__).resolve().parents[1]
    config = Config(str(backend_root / "alembic.ini"))
    config.set_main_option("script_location", str(backend_root / "alembic"))
    monkeypatch.setenv("DATABASE_URL", raw_url)
    monkeypatch.setenv("MIGRATION_DATABASE_URL", raw_url)
    engine = create_async_engine(raw_url)
    await asyncio.to_thread(command.upgrade, config, "head")

    sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with sessions() as setup:
            year = AcademicYear(
                institution_id=1,
                year=3000 + int(uuid.uuid4().hex[:6], 16),
                semester=1,
                label=f"Lock test {uuid.uuid4().hex[:6]}",
                is_current=False,
            )
            setup.add(year)
            await setup.flush()
            section = (await setup.execute(select(Section).where(Section.institution_id == 1).limit(1))).scalar_one()
            rooms = (await setup.execute(select(Room).where(Room.institution_id == 1).limit(2))).scalars().all()
            slot = (await setup.execute(select(TimeSlot).where(TimeSlot.institution_id == 1).limit(1))).scalar_one()
            other_slot = (await setup.execute(
                select(TimeSlot).where(TimeSlot.institution_id == 1, TimeSlot.id != slot.id).limit(1)
            )).scalar_one()
            faculty_rows = (await setup.execute(select(Faculty).where(Faculty.institution_id == 1).limit(2))).scalars().all()
            assert len(rooms) == 2, "The frozen disposable fixture needs two tenant rooms for the mutation check."
            assert len(faculty_rows) == 2, "The frozen disposable fixture needs two faculty rows for the link insert check."

            version = TimetableVersion(
                institution_id=1,
                academic_year_id=year.id,
                version_label=f"LOCK-{uuid.uuid4().hex[:10]}",
                source="SOLVER",
                is_current=False,
            )
            draft = TimetableVersion(
                institution_id=1,
                academic_year_id=year.id,
                version_label=f"DRAFT-{uuid.uuid4().hex[:10]}",
                source="SOLVER",
                is_current=False,
            )
            setup.add_all([version, draft])
            await setup.flush()
            entry = TimetableEntry(
                institution_id=1,
                timetable_version_id=version.id,
                section_id=section.id,
                subject_id=None,
                room_id=rooms[0].id,
                time_slot_id=slot.id,
                entry_type="L",
            )
            setup.add(entry)
            await setup.flush()
            draft_entry = TimetableEntry(
                institution_id=1,
                timetable_version_id=draft.id,
                section_id=section.id,
                subject_id=None,
                room_id=rooms[0].id,
                time_slot_id=other_slot.id,
                entry_type="L",
            )
            setup.add(draft_entry)
            await setup.flush()
            link = TimetableEntryFaculty(
                institution_id=1,
                timetable_entry_id=entry.id,
                faculty_id=faculty_rows[0].id,
                role_type="LEAD",
            )
            setup.add(link)
            await setup.commit()
            version_id, draft_id, entry_id, draft_entry_id, link_id = version.id, draft.id, entry.id, draft_entry.id, link.id
            section_id = section.id
            original_room_id = rooms[0].id
            changed_room_id = rooms[1].id
            other_slot_id = other_slot.id
            second_faculty_id = faculty_rows[1].id

        # This is the same transaction-scoped lock acquired at the beginning
        # of every application publication. Hold it while a direct SQL writer
        # reaches the database trigger after its UPDATE has started.
        publisher = sessions()
        writer = sessions()
        await publisher.begin()
        await lock_timetable_output_version(publisher, institution_id=1, version_id=version_id)
        await writer.begin()
        writer_pid = await writer.scalar(text("SELECT pg_catalog.pg_backend_pid()"))
        write_task = asyncio.create_task(writer.execute(
            text("UPDATE public.timetable_entries SET room_id=:room_id WHERE id=:entry_id"),
            {"room_id": changed_room_id, "entry_id": entry_id},
        ))
        try:
            async with sessions() as observer:
                for _ in range(100):
                    wait_event = await observer.scalar(text(
                        "SELECT wait_event FROM pg_catalog.pg_stat_activity WHERE pid=:pid"
                    ), {"pid": writer_pid})
                    if wait_event == "advisory":
                        break
                    await asyncio.sleep(0.05)
                else:
                    raise AssertionError("The output writer did not block on the publisher's advisory lock.")

            await publisher.execute(
                text("UPDATE public.timetable_versions SET is_current=true WHERE id=:version_id"),
                {"version_id": version_id},
            )
            await publisher.commit()
            with pytest.raises(DBAPIError, match="PUBLISHED_TIMETABLE_OUTPUT_IMMUTABLE"):
                await asyncio.wait_for(write_task, timeout=5)
            await writer.rollback()
        finally:
            await publisher.close()
            await writer.close()

        async with engine.connect() as conn:
            actual_room = await conn.scalar(
                text("SELECT room_id FROM public.timetable_entries WHERE id=:entry_id"),
                {"entry_id": entry_id},
            )
            assert actual_room == original_room_id, "The blocked write must roll back after publication."

        async def rejected(sql: str, params: dict[str, int]) -> None:
            async with engine.begin() as conn:
                with pytest.raises(DBAPIError, match="PUBLISHED_TIMETABLE_OUTPUT_IMMUTABLE"):
                    await conn.execute(text(sql), params)

        await rejected(
            "UPDATE public.timetable_entries SET room_id=:room_id WHERE id=:entry_id",
            {"room_id": changed_room_id, "entry_id": entry_id},
        )
        await rejected(
            "DELETE FROM public.timetable_entries WHERE id=:entry_id",
            {"entry_id": entry_id},
        )
        await rejected(
            "UPDATE public.timetable_entries SET timetable_version_id=:draft_id WHERE id=:entry_id",
            {"draft_id": draft_id, "entry_id": entry_id},
        )
        await rejected(
            "UPDATE public.timetable_entries SET timetable_version_id=:version_id WHERE id=:entry_id",
            {"version_id": version_id, "entry_id": draft_entry_id},
        )
        await rejected(
            "INSERT INTO public.timetable_entries (institution_id,timetable_version_id,section_id,time_slot_id,entry_type,span_periods,version_token,is_global_sync,created_at,updated_at) "
            "VALUES (1,:version_id,:section_id,:slot_id,'L',1,1,false,now(),now())",
            {"version_id": version_id, "section_id": section_id, "slot_id": other_slot_id},
        )
        await rejected(
            "INSERT INTO public.timetable_entry_faculty (institution_id,timetable_entry_id,faculty_id,role_type,created_at,updated_at) "
            "VALUES (1,:entry_id,:faculty_id,'LEAD',now(),now())",
            {"faculty_id": second_faculty_id, "entry_id": entry_id},
        )
        await rejected(
            "UPDATE public.timetable_entry_faculty SET role_type='TA' WHERE id=:link_id",
            {"link_id": link_id},
        )
        await rejected(
            "DELETE FROM public.timetable_entry_faculty WHERE id=:link_id",
            {"link_id": link_id},
        )
    finally:
        await engine.dispose()
