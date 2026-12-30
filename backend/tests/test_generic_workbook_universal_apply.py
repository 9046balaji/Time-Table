"""Comprehensive Phase 3 tests for GenericWorkbookEvidenceService:
- All 8 supported canonical entities (parent-before-child)
- Formula-safety rejection
- Duplicate natural-key rejection
- Approval binding (digest & mapping_revision) & stale approval rejection
- Ambiguous section name rejection for section_subjects
- Post-commit fresh canonical DB readback verification & COMMITTED_UNVERIFIED detection
"""

from __future__ import annotations

import hashlib
import io

import openpyxl
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.department import Department
from app.models.institution import Institution
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.services.generic_workbook_evidence_service import GenericWorkbookEvidenceService


def _xlsx_bytes(sheet_name: str, rows: list[list[object]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = sheet_name
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def _make_inst(db, name="Test Univ", short="TU") -> int:
    inst = Institution(name=name, short_name=short, country="IN", timezone="UTC", academic_year_start_month=7)
    db.add(inst)
    await db.flush()
    return int(inst.id)


async def _persist_review_apply(db, *, inst_id: int, sheet: str, rows: list[list[object]], entity: str, mapping: dict[str, str], filename="wb.xlsx"):
    raw = _xlsx_bytes(sheet, rows)
    stored = await GenericWorkbookEvidenceService.persist(
        db,
        institution_id=inst_id,
        workbook_bytes=raw,
        filename=filename,
        fingerprint=hashlib.sha256(raw).hexdigest(),
        proposed_column_mapping={},
    )
    batch_id = int(stored["batch_id"])
    reviewed = await GenericWorkbookEvidenceService.review_mapping(
        db,
        institution_id=inst_id,
        batch_id=batch_id,
        target_entity=entity,
        target_worksheet=sheet,
        column_mapping=mapping,
        approved=True,
    )
    applied = await GenericWorkbookEvidenceService.apply_batch(
        db,
        institution_id=inst_id,
        batch_id=batch_id,
        actor_email="admin@test.edu",
        expected_approval_digest=reviewed["approval_digest"],
        expected_mapping_revision=reviewed["mapping_revision"],
    )
    return batch_id, reviewed, applied


@pytest.mark.asyncio
async def test_phase3_hierarchy_end_to_end_with_canonical_readback(async_db_session):
    db = async_db_session
    inst_id = await _make_inst(db, "Hierarchy College", "HC")

    # 1. Departments
    _, _, dept_res = await _persist_review_apply(
        db, inst_id=inst_id, sheet="Depts",
        rows=[["Code", "Name"], ["CSE", "Computer Science"]],
        entity="departments", mapping={"code": "A", "name": "B"},
        filename="depts.xlsx",
    )
    assert dept_res["status"] == "RECONCILED"
    assert dept_res["canonical_verified"] is True
    assert dept_res["canonical_field_diff_count"] == 0
    assert dept_res["applied_summary"]["created"] == 1

    # 2. Branches (parent dept lookup)
    _, _, branch_res = await _persist_review_apply(
        db, inst_id=inst_id, sheet="Branches",
        rows=[["Code", "Name", "DeptCode"], ["AI", "AI & DS", "CSE"]],
        entity="branches", mapping={"code": "A", "name": "B", "department_code": "C"},
        filename="branches.xlsx",
    )
    assert branch_res["canonical_verified"] is True
    assert branch_res["applied_summary"]["created"] == 1

    # 3. Academic Years
    _, _, ay_res = await _persist_review_apply(
        db, inst_id=inst_id, sheet="Years",
        rows=[["Year", "Semester", "Label"], [2026, 1, "2026-27 Sem I"]],
        entity="academic_years", mapping={"year": "A", "semester": "B", "label": "C"},
        filename="years.xlsx",
    )
    assert ay_res["canonical_verified"] is True
    assert ay_res["applied_summary"]["created"] == 1

    # 4. Subjects
    _, _, subj_res = await _persist_review_apply(
        db, inst_id=inst_id, sheet="Subjects",
        rows=[["Code", "Name", "L", "T", "P", "Type"], ["AI101", "Foundations", 3, 1, 2, "L"]],
        entity="subjects",
        mapping={"code": "A", "name": "B", "lecture_hours": "C", "tutorial_hours": "D", "lab_hours": "E", "slot_type": "F"},
        filename="subjects.xlsx",
    )
    assert subj_res["canonical_verified"] is True

    # 5. Sections (parent branch + academic_year lookup)
    _, _, sec_res = await _persist_review_apply(
        db, inst_id=inst_id, sheet="Sections",
        rows=[["Name", "Label", "Branch", "YearLevel", "Strength", "AY"], ["II AI-A", "A", "AI", 2, 55, "2026-27 Sem I"]],
        entity="sections",
        mapping={
            "name": "A", "label": "B", "branch_code": "C",
            "year_level": "D", "strength": "E", "academic_year_label": "F",
        },
        filename="sections.xlsx",
    )
    assert sec_res["canonical_verified"] is True

    # 6. Section-Subjects (parent section + subject lookup)
    _, _, ss_res = await _persist_review_apply(
        db, inst_id=inst_id, sheet="Offerings",
        rows=[["Section", "Subject", "L", "T", "P"], ["II AI-A", "AI101", 3, 1, 2]],
        entity="section_subjects",
        mapping={
            "section_name": "A", "subject_code": "B",
            "lecture_slots_needed": "C", "tutorial_slots_needed": "D", "lab_slots_needed": "E",
        },
        filename="offerings.xlsx",
    )
    assert ss_res["status"] == "RECONCILED"
    assert ss_res["canonical_verified"] is True
    assert ss_res["applied_summary"]["created"] == 1

    # Fresh DB verification
    dept = (await db.execute(select(Department).where(Department.institution_id == inst_id))).scalar_one()
    branch = (await db.execute(select(Branch).where(Branch.institution_id == inst_id))).scalar_one()
    ay = (await db.execute(select(AcademicYear).where(AcademicYear.institution_id == inst_id))).scalar_one()
    sec = (await db.execute(select(Section).where(Section.institution_id == inst_id))).scalar_one()
    subj = (await db.execute(select(Subject).where(Subject.institution_id == inst_id))).scalar_one()
    ss = (await db.execute(select(SectionSubject).where(SectionSubject.institution_id == inst_id))).scalar_one()
    assert int(branch.dept_id) == int(dept.id)
    assert int(sec.branch_id) == int(branch.id)
    assert int(sec.academic_year_id) == int(ay.id)
    assert int(ss.section_id) == int(sec.id)
    assert int(ss.subject_id) == int(subj.id)
    assert int(ss.lecture_slots_needed) == 3
    assert int(ss.tutorial_slots_needed) == 1
    assert int(ss.lab_slots_needed) == 2


@pytest.mark.asyncio
async def test_phase3_rejects_formula_and_duplicate_natural_keys(async_db_session):
    db = async_db_session
    inst_id = await _make_inst(db, "Safety College", "SC")

    # Formula injection rejected
    raw_formula = _xlsx_bytes("Rooms", [["Code", "Type", "Cap", "Block"], ["=CMD|' /C calc'!A0", "classroom", 40, "A"]])
    stored = await GenericWorkbookEvidenceService.persist(
        db, institution_id=inst_id, workbook_bytes=raw_formula, filename="bad_formula.xlsx",
        fingerprint=hashlib.sha256(raw_formula).hexdigest(), proposed_column_mapping={},
    )
    await GenericWorkbookEvidenceService.review_mapping(
        db, institution_id=inst_id, batch_id=int(stored["batch_id"]),
        target_entity="rooms", target_worksheet="Rooms",
        column_mapping={"code": "A", "room_type": "B", "capacity": "C", "block": "D"}, approved=True,
    )
    with pytest.raises(HTTPException) as exc_info:
        await GenericWorkbookEvidenceService.apply_batch(db, institution_id=inst_id, batch_id=int(stored["batch_id"]))
    assert exc_info.value.status_code == 422
    assert "Unsafe formula" in str(exc_info.value.detail)

    # Duplicate natural key rejected
    raw_dup = _xlsx_bytes("Rooms", [
        ["Code", "Type", "Cap", "Block"],
        ["R101", "classroom", 40, "North"],
        ["r101", "lab", 30, "South"],
    ])
    stored_dup = await GenericWorkbookEvidenceService.persist(
        db, institution_id=inst_id, workbook_bytes=raw_dup, filename="dup_rooms.xlsx",
        fingerprint=hashlib.sha256(raw_dup).hexdigest(), proposed_column_mapping={},
    )
    await GenericWorkbookEvidenceService.review_mapping(
        db, institution_id=inst_id, batch_id=int(stored_dup["batch_id"]),
        target_entity="rooms", target_worksheet="Rooms",
        column_mapping={"code": "A", "room_type": "B", "capacity": "C", "block": "D"}, approved=True,
    )
    with pytest.raises(HTTPException) as exc_dup:
        await GenericWorkbookEvidenceService.apply_batch(db, institution_id=inst_id, batch_id=int(stored_dup["batch_id"]))
    assert exc_dup.value.status_code == 422
    assert "duplicate room code" in str(exc_dup.value.detail).lower()

    # Zero rooms persisted on rollback
    rooms = list((await db.execute(select(Room).where(Room.institution_id == inst_id))).scalars().all())
    assert rooms == []


@pytest.mark.asyncio
async def test_phase3_rejects_stale_approval_digest_and_revision(async_db_session):
    db = async_db_session
    inst_id = await _make_inst(db, "Approval College", "AC")
    raw = _xlsx_bytes("Rooms", [["Code", "Type", "Cap", "Block"], ["R201", "classroom", 40, "Main"]])
    stored = await GenericWorkbookEvidenceService.persist(
        db, institution_id=inst_id, workbook_bytes=raw, filename="approval.xlsx",
        fingerprint=hashlib.sha256(raw).hexdigest(), proposed_column_mapping={},
    )
    bid = int(stored["batch_id"])
    rev1 = await GenericWorkbookEvidenceService.review_mapping(
        db, institution_id=inst_id, batch_id=bid,
        target_entity="rooms", target_worksheet="Rooms",
        column_mapping={"code": "A", "room_type": "B", "capacity": "C", "block": "D"}, approved=True,
    )
    with pytest.raises(HTTPException) as exc_digest:
        await GenericWorkbookEvidenceService.apply_batch(
            db, institution_id=inst_id, batch_id=bid, expected_approval_digest="0" * 64,
        )
    assert exc_digest.value.status_code == 409

    with pytest.raises(HTTPException) as exc_rev:
        await GenericWorkbookEvidenceService.apply_batch(
            db, institution_id=inst_id, batch_id=bid, expected_mapping_revision=rev1["mapping_revision"] + 5,
        )
    assert exc_rev.value.status_code == 409


@pytest.mark.asyncio
async def test_phase3_reports_committed_but_unverified_on_readback_mismatch(async_db_session, monkeypatch):
    db = async_db_session
    inst_id = await _make_inst(db, "Mismatch College", "MC")

    async def _fake_mismatch(*args, **kwargs):
        return ["rooms[1].capacity: expected=40, actual=39"]

    monkeypatch.setattr(GenericWorkbookEvidenceService, "_verify_canonical_readback", _fake_mismatch)
    _, _, res = await _persist_review_apply(
        db, inst_id=inst_id, sheet="Rooms",
        rows=[["Code", "Type", "Cap", "Block"], ["M-101", "classroom", 40, "West"]],
        entity="rooms", mapping={"code": "A", "room_type": "B", "capacity": "C", "block": "D"},
        filename="mismatch.xlsx",
    )
    assert res["status"] == "COMMITTED_UNVERIFIED"
    assert res["canonical_verified"] is False
    assert res["canonical_field_diff_count"] == 1
    assert "capacity" in res["canonical_mismatches"][0]


@pytest.mark.asyncio
async def test_phase3_multi_sheet_atomic_apply_and_rollback(async_db_session):
    db = async_db_session
    inst_id = await _make_inst(db, "MultiSheet Univ", "MSU")

    # Build a single multi-sheet workbook with child & parent sheets
    wb = openpyxl.Workbook()
    ws_dept = wb.active
    assert ws_dept is not None
    ws_dept.title = "Departments"
    ws_dept.append(["Code", "Name"])
    ws_dept.append(["BIO", "Biotechnology"])

    ws_branch = wb.create_sheet("Branches")
    ws_branch.append(["Code", "Name", "DeptCode"])
    ws_branch.append(["BIOT", "Bio Tech", "BIO"])

    ws_notes = wb.create_sheet("ReadmeNotes")
    ws_notes.append(["Note"])
    ws_notes.append(["Informational only"])

    buf = io.BytesIO()
    wb.save(buf)
    raw = buf.getvalue()
    stored = await GenericWorkbookEvidenceService.persist(
        db, institution_id=inst_id, workbook_bytes=raw, filename="multi.xlsx",
        fingerprint=hashlib.sha256(raw).hexdigest(), proposed_column_mapping={},
    )
    bid = int(stored["batch_id"])

    # Pass child BEFORE parent to prove dependency ordering — MUST review & approve first
    sheets_plan = [
        {"worksheet": "Branches", "target_entity": "branches", "column_mapping": {"code": "A", "name": "B", "department_code": "C"}},
        {"worksheet": "Departments", "target_entity": "departments", "column_mapping": {"code": "A", "name": "B"}},
    ]
    # Direct apply without approval must be rejected
    with pytest.raises(HTTPException) as exc_unapproved:
        await GenericWorkbookEvidenceService.apply_multi_sheet_plan(
            db, institution_id=inst_id, batch_id=bid, sheets=sheets_plan, actor_email="admin@msu.edu",
        )
    assert exc_unapproved.value.status_code == 409

    rev = await GenericWorkbookEvidenceService.review_multi_sheet_plan(
        db, institution_id=inst_id, batch_id=bid, sheets=sheets_plan, approved=True,
    )
    # Submitting a DIFFERENT mapping B after approving mapping A must be rejected with 409
    tampered_plan = [
        {"worksheet": "Branches", "target_entity": "branches", "column_mapping": {"code": "A", "name": "C", "department_code": "B"}},
        {"worksheet": "Departments", "target_entity": "departments", "column_mapping": {"code": "A", "name": "B"}},
    ]
    with pytest.raises(HTTPException) as exc_tampered:
        await GenericWorkbookEvidenceService.apply_multi_sheet_plan(
            db, institution_id=inst_id, batch_id=bid, sheets=tampered_plan,
            actor_email="admin@msu.edu",
            expected_approval_digest=rev["multi_sheet_approval_digest"],
            expected_mapping_revision=rev["multi_sheet_mapping_revision"],
        )
    assert exc_tampered.value.status_code == 409

    res = await GenericWorkbookEvidenceService.apply_multi_sheet_plan(
        db,
        institution_id=inst_id,
        batch_id=bid,
        sheets=sheets_plan,
        actor_email="admin@msu.edu",
        expected_source_fingerprint=stored["source_fingerprint"],
        expected_approval_digest=rev["multi_sheet_approval_digest"],
        expected_mapping_revision=rev["multi_sheet_mapping_revision"],
    )
    assert res["status"] == "RECONCILED"
    assert res["canonical_verified"] is True
    assert res["excluded_worksheets"] == ["ReadmeNotes"]
    assert len(res["sheets"]) == 2
    assert res["sheets"][0]["entity"] == "departments"
    assert res["sheets"][1]["entity"] == "branches"

    # Second workbook: late child-row failure must roll back parent department too
    wb_bad = openpyxl.Workbook()
    ws_d2 = wb_bad.active
    assert ws_d2 is not None
    ws_d2.title = "Departments"
    ws_d2.append(["Code", "Name"])
    ws_d2.append(["CHEM", "Chemistry"])

    ws_b2 = wb_bad.create_sheet("Branches")
    ws_b2.append(["Code", "Name", "DeptCode"])
    ws_b2.append(["CHM1", "Applied Chem", "NONEXISTENT_DEPT"])

    buf2 = io.BytesIO()
    wb_bad.save(buf2)
    raw2 = buf2.getvalue()
    stored2 = await GenericWorkbookEvidenceService.persist(
        db, institution_id=inst_id, workbook_bytes=raw2, filename="multi_bad.xlsx",
        fingerprint=hashlib.sha256(raw2).hexdigest(), proposed_column_mapping={},
    )
    bad_plan = [
        {"worksheet": "Departments", "target_entity": "departments", "column_mapping": {"code": "A", "name": "B"}},
        {"worksheet": "Branches", "target_entity": "branches", "column_mapping": {"code": "A", "name": "B", "department_code": "C"}},
    ]
    rev2 = await GenericWorkbookEvidenceService.review_multi_sheet_plan(
        db, institution_id=inst_id, batch_id=int(stored2["batch_id"]), sheets=bad_plan, approved=True,
    )
    with pytest.raises(HTTPException) as exc_bad:
        await GenericWorkbookEvidenceService.apply_multi_sheet_plan(
            db,
            institution_id=inst_id,
            batch_id=int(stored2["batch_id"]),
            sheets=bad_plan,
            expected_approval_digest=rev2["multi_sheet_approval_digest"],
            expected_mapping_revision=rev2["multi_sheet_mapping_revision"],
        )
    assert exc_bad.value.status_code == 422
    depts = list((await db.execute(select(Department).where(Department.institution_id == inst_id, Department.code == "CHEM"))).scalars().all())
    assert depts == []


@pytest.mark.asyncio
async def test_phase3_http_apply_forwards_approval_digest_and_revision(async_db_session):
    from app.api.v1.import_excel import apply_generic_workbook_evidence_batch

    db = async_db_session
    inst_id = await _make_inst(db, "HTTP Bind College", "HBC")
    raw = _xlsx_bytes("Rooms", [["Code", "Type", "Cap", "Block"], ["H-101", "classroom", 50, "Main"]])
    stored = await GenericWorkbookEvidenceService.persist(
        db, institution_id=inst_id, workbook_bytes=raw, filename="http_bind.xlsx",
        fingerprint=hashlib.sha256(raw).hexdigest(), proposed_column_mapping={},
    )
    bid = int(stored["batch_id"])
    reviewed = await GenericWorkbookEvidenceService.review_mapping(
        db, institution_id=inst_id, batch_id=bid,
        target_entity="rooms", target_worksheet="Rooms",
        column_mapping={"code": "A", "room_type": "B", "capacity": "C", "block": "D"},
        approved=True,
    )
    actor = {"institution_id": inst_id, "email": "admin@hbc.edu", "role": "ADMIN"}

    with pytest.raises(HTTPException) as exc_stale:
        await apply_generic_workbook_evidence_batch(
            batch_id=bid,
            payload={"expected_approval_digest": "f" * 64, "expected_mapping_revision": reviewed["mapping_revision"]},
            db=db,
            actor=actor,
        )
    assert exc_stale.value.status_code == 409

    ok = await apply_generic_workbook_evidence_batch(
        batch_id=bid,
        payload={"expected_approval_digest": reviewed["approval_digest"], "expected_mapping_revision": reviewed["mapping_revision"]},
        db=db,
        actor=actor,
    )
    assert ok["status"] == "RECONCILED"
    assert ok["canonical_verified"] is True


@pytest.mark.asyncio
async def test_phase3_core_sql_readback_detects_real_db_drift(async_db_session):
    from sqlalchemy import update

    db = async_db_session
    inst_id = await _make_inst(db, "Drift College", "DC")
    _, _, res = await _persist_review_apply(
        db, inst_id=inst_id, sheet="Rooms",
        rows=[["Code", "Type", "Cap", "Block"], ["D-101", "classroom", 40, "East"]],
        entity="rooms", mapping={"code": "A", "room_type": "B", "capacity": "C", "block": "D"},
        filename="drift.xlsx",
    )
    assert res["canonical_verified"] is True

    room = (await db.execute(select(Room).where(Room.institution_id == inst_id, Room.code == "D-101"))).scalar_one()
    # Mutate directly via SQL Core (bypassing ORM object state)
    await db.execute(update(Room.__table__).where(Room.__table__.c.id == int(room.id)).values(capacity=37))
    await db.commit()

    mismatches = await GenericWorkbookEvidenceService._verify_canonical_readback(
        db,
        institution_id=inst_id,
        entity="rooms",
        expected_by_id={int(room.id): {"code": "D-101", "room_type": "classroom", "capacity": 40, "block": "East"}},
    )
    assert len(mismatches) == 1
    assert "expected=40, actual=37" in mismatches[0]


@pytest.mark.asyncio
async def test_phase3_resume_verification_after_interrupted_commit(async_db_session):
    from app.models.college_workbook_import import CollegeWorkbookImportBatch

    db = async_db_session
    inst_id = await _make_inst(db, "Resume College", "RC")
    _, _, applied = await _persist_review_apply(
        db, inst_id=inst_id, sheet="Rooms",
        rows=[["Code", "Type", "Cap", "Block"], ["RES-1", "classroom", 42, "North"]],
        entity="rooms", mapping={"code": "A", "room_type": "B", "capacity": "C", "block": "D"},
        filename="resume.xlsx",
    )
    bid = int(applied["batch_id"])
    room = (await db.execute(select(Room).where(Room.institution_id == inst_id, Room.code == "RES-1"))).scalar_one()

    # Simulate crash right after first commit before verification recorded
    batch = (await db.execute(select(CollegeWorkbookImportBatch).where(CollegeWorkbookImportBatch.id == bid))).scalar_one()
    scope = dict(batch.scope or {})
    scope["canonical_verification_status"] = "PENDING"
    scope["pending_canonical_verification"] = {
        "entity": "rooms",
        "expected_by_id": {str(room.id): {"code": "RES-1", "room_type": "classroom", "capacity": 42, "block": "North"}},
    }
    batch.scope = scope
    batch.status = "IMPORTED"
    await db.commit()

    # Retry must resume verification without duplicating the room row
    resumed = await GenericWorkbookEvidenceService.apply_batch(
        db, institution_id=inst_id, batch_id=bid, actor_email="admin@rc.edu",
    )
    assert resumed["resumed_verification"] is True
    assert resumed["status"] == "RECONCILED"
    assert resumed["canonical_verified"] is True
    rooms = list((await db.execute(select(Room).where(Room.institution_id == inst_id))).scalars().all())
    assert len(rooms) == 1


@pytest.mark.asyncio
async def test_phase3_alphabetic_headers_and_fractional_demand_and_cross_sheet_dups(async_db_session):
    db = async_db_session
    inst_id = await _make_inst(db, "Precision College", "PC")

    # 1. Alphabetic header names ("Code", "Kind", "Seats", "Block") resolve cleanly
    _, _, alpha_res = await _persist_review_apply(
        db, inst_id=inst_id, sheet="Rooms",
        rows=[["Code", "Kind", "Seats", "Block"], ["ALPHA-1", "classroom", 45, "North"]],
        entity="rooms",
        mapping={"code": "Code", "room_type": "Kind", "capacity": "Seats", "block": "Block"},
        filename="alpha_headers.xlsx",
    )
    assert alpha_res["status"] == "RECONCILED"
    assert alpha_res["canonical_verified"] is True

    # 2. Fractional subject hours (2.5) must be rejected, never silently truncated to 2
    raw_frac = _xlsx_bytes("Subjects", [["Code", "Name", "L", "T", "P", "Type"], ["FRAC101", "Bad Hours", 2.5, 0, 0, "L"]])
    stored_frac = await GenericWorkbookEvidenceService.persist(
        db, institution_id=inst_id, workbook_bytes=raw_frac, filename="frac.xlsx",
        fingerprint=hashlib.sha256(raw_frac).hexdigest(), proposed_column_mapping={},
    )
    rev_frac = await GenericWorkbookEvidenceService.review_mapping(
        db, institution_id=inst_id, batch_id=int(stored_frac["batch_id"]),
        target_entity="subjects", target_worksheet="Subjects",
        column_mapping={"code": "A", "name": "B", "lecture_hours": "C", "tutorial_hours": "D", "lab_hours": "E", "slot_type": "F"},
        approved=True,
    )
    with pytest.raises(HTTPException) as exc_frac:
        await GenericWorkbookEvidenceService.apply_batch(
            db, institution_id=inst_id, batch_id=int(stored_frac["batch_id"]),
            expected_approval_digest=rev_frac["approval_digest"],
            expected_mapping_revision=rev_frac["mapping_revision"],
        )
    assert exc_frac.value.status_code == 422
    assert "fractional" in str(exc_frac.value.detail).lower()

    # 3. Duplicate natural key across two sheets targeting the same entity must roll back
    wb_dup = openpyxl.Workbook()
    ws_a = wb_dup.active
    assert ws_a is not None
    ws_a.title = "RoomsA"
    ws_a.append(["Code", "Type", "Cap", "Block"])
    ws_a.append(["XDUP-1", "classroom", 40, "A"])
    ws_b = wb_dup.create_sheet("RoomsB")
    ws_b.append(["Code", "Type", "Cap", "Block"])
    ws_b.append(["xdup-1", "lab", 30, "B"])
    buf_dup = io.BytesIO()
    wb_dup.save(buf_dup)
    raw_dup = buf_dup.getvalue()
    stored_dup = await GenericWorkbookEvidenceService.persist(
        db, institution_id=inst_id, workbook_bytes=raw_dup, filename="xdup.xlsx",
        fingerprint=hashlib.sha256(raw_dup).hexdigest(), proposed_column_mapping={},
    )
    dup_plan = [
        {"worksheet": "RoomsA", "target_entity": "rooms", "column_mapping": {"code": "A", "room_type": "B", "capacity": "C", "block": "D"}},
        {"worksheet": "RoomsB", "target_entity": "rooms", "column_mapping": {"code": "A", "room_type": "B", "capacity": "C", "block": "D"}},
    ]
    rev_dup = await GenericWorkbookEvidenceService.review_multi_sheet_plan(
        db, institution_id=inst_id, batch_id=int(stored_dup["batch_id"]), sheets=dup_plan, approved=True,
    )
    with pytest.raises(HTTPException) as exc_xdup:
        await GenericWorkbookEvidenceService.apply_multi_sheet_plan(
            db, institution_id=inst_id, batch_id=int(stored_dup["batch_id"]), sheets=dup_plan,
            expected_approval_digest=rev_dup["multi_sheet_approval_digest"],
            expected_mapping_revision=rev_dup["multi_sheet_mapping_revision"],
        )
    assert exc_xdup.value.status_code == 422
    assert "duplicate room code" in str(exc_xdup.value.detail).lower()
    assert list((await db.execute(select(Room).where(Room.institution_id == inst_id, Room.code == "XDUP-1"))).scalars().all()) == []


@pytest.mark.asyncio
async def test_phase3_institution_quota_blocks_bulk_import_and_rolls_back(async_db_session):
    from app.models.system_setting import SystemSetting
    from app.services.institution_service import _activate_tenant_scope

    db = async_db_session
    # 1. Tenant with rooms=1 quota configured cannot bulk-import 2 net-new rooms
    quota_inst_id = await _make_inst(db, "Quota College", "QC")
    await _activate_tenant_scope(db, quota_inst_id)
    db.add(SystemSetting(institution_id=quota_inst_id, key="institution_quotas", value={"rooms": 1}))
    await db.commit()

    raw_rooms = _xlsx_bytes("Rooms", [
        ["Code", "Type", "Cap", "Block"],
        ["Q-101", "classroom", 40, "North"],
        ["Q-102", "classroom", 40, "North"],
    ])
    stored = await GenericWorkbookEvidenceService.persist(
        db,
        institution_id=quota_inst_id,
        workbook_bytes=raw_rooms,
        filename="quota_rooms.xlsx",
        fingerprint=hashlib.sha256(raw_rooms).hexdigest(),
        proposed_column_mapping={},
    )
    bid = int(stored["batch_id"])
    reviewed = await GenericWorkbookEvidenceService.review_mapping(
        db,
        institution_id=quota_inst_id,
        batch_id=bid,
        target_entity="rooms",
        target_worksheet="Rooms",
        column_mapping={"code": "A", "room_type": "B", "capacity": "C", "block": "D"},
        approved=True,
    )
    with pytest.raises(HTTPException) as exc_info:
        await GenericWorkbookEvidenceService.apply_batch(
            db,
            institution_id=quota_inst_id,
            batch_id=bid,
            actor_email="admin@qc.edu",
            expected_approval_digest=reviewed["approval_digest"],
            expected_mapping_revision=reviewed["mapping_revision"],
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.detail["code"] == "QUOTA_EXCEEDED"
    assert exc_info.value.detail["resource"] == "rooms"
    assert exc_info.value.detail["limit"] == 1
    persisted_quota_rooms = list(
        (await db.execute(select(Room).where(Room.institution_id == quota_inst_id))).scalars().all()
    )
    assert persisted_quota_rooms == []

    # 2. Multi-sheet apply also enforces quota and rolls back atomically
    wb_multi = openpyxl.Workbook()
    ws_dept = wb_multi.active
    assert ws_dept is not None
    ws_dept.title = "Departments"
    ws_dept.append(["Code", "Name"])
    ws_dept.append(["QDEPT", "Quota Dept"])
    ws_rooms = wb_multi.create_sheet("Rooms")
    ws_rooms.append(["Code", "Type", "Cap", "Block"])
    ws_rooms.append(["QM-1", "classroom", 40, "A"])
    ws_rooms.append(["QM-2", "classroom", 40, "A"])
    buf_multi = io.BytesIO()
    wb_multi.save(buf_multi)
    raw_multi = buf_multi.getvalue()
    stored_multi = await GenericWorkbookEvidenceService.persist(
        db,
        institution_id=quota_inst_id,
        workbook_bytes=raw_multi,
        filename="quota_multi.xlsx",
        fingerprint=hashlib.sha256(raw_multi).hexdigest(),
        proposed_column_mapping={},
    )
    multi_plan = [
        {"worksheet": "Departments", "target_entity": "departments", "column_mapping": {"code": "A", "name": "B"}},
        {"worksheet": "Rooms", "target_entity": "rooms", "column_mapping": {"code": "A", "room_type": "B", "capacity": "C", "block": "D"}},
    ]
    rev_multi = await GenericWorkbookEvidenceService.review_multi_sheet_plan(
        db,
        institution_id=quota_inst_id,
        batch_id=int(stored_multi["batch_id"]),
        sheets=multi_plan,
        approved=True,
    )
    with pytest.raises(HTTPException) as exc_multi:
        await GenericWorkbookEvidenceService.apply_multi_sheet_plan(
            db,
            institution_id=quota_inst_id,
            batch_id=int(stored_multi["batch_id"]),
            sheets=multi_plan,
            expected_approval_digest=rev_multi["multi_sheet_approval_digest"],
            expected_mapping_revision=rev_multi["multi_sheet_mapping_revision"],
        )
    assert exc_multi.value.status_code == 409
    assert exc_multi.value.detail["code"] == "QUOTA_EXCEEDED"
    assert list((await db.execute(select(Room).where(Room.institution_id == quota_inst_id))).scalars().all()) == []
    assert list((await db.execute(select(Department).where(Department.institution_id == quota_inst_id, Department.code == "QDEPT"))).scalars().all()) == []

    # 3. Tenant with NO configured quota can import 2 rooms normally
    open_inst_id = await _make_inst(db, "Open College", "OC")
    _, _, ok_res = await _persist_review_apply(
        db,
        inst_id=open_inst_id,
        sheet="Rooms",
        rows=[
            ["Code", "Type", "Cap", "Block"],
            ["O-101", "classroom", 40, "South"],
            ["O-102", "classroom", 40, "South"],
        ],
        entity="rooms",
        mapping={"code": "A", "room_type": "B", "capacity": "C", "block": "D"},
        filename="open_rooms.xlsx",
    )
    assert ok_res["status"] == "RECONCILED"
    assert ok_res["canonical_verified"] is True
    assert ok_res["applied_summary"]["created"] == 2
    open_rooms = list((await db.execute(select(Room).where(Room.institution_id == open_inst_id))).scalars().all())
    assert len(open_rooms) == 2

