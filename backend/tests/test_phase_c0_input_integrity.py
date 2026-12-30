import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.solver.automated_faculty_allocator import AutomatedFacultyAllocator
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver
from backend.solver.demand_ledger import CurriculumDemandLedger


def test_demand_alias_preserves_declared_required_slots_and_explicit_zero():
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        [{'id': 'A', 'name': 'II C0-A'}],
        [{'section_id': 'A', 'subject_code': 'DS', 'required_slots': 2},
         {'section_id': 'A', 'subject_code': 'OS', 'slots_needed': 0, 'weekly_hours': 3}],
    )
    assert [item.raw_required_periods for item in ledger.items] == [2, 0]


def test_hc10_twelve_period_override_applies_only_to_year_four():
    sections = [
        {"id": "Y2", "name": "II C0-A", "year_level": 2},
        {"id": "Y3", "name": "III C0-A", "year_level": 3},
        {"id": "Y4", "name": "IV C0-A", "year_level": 4},
    ]
    section_subjects = [
        {"section_id": "Y2", "subject_code": "22SL401", "subject_type": "SL_EL", "slots_needed": 5},
        {"section_id": "Y3", "subject_code": "22SL401", "subject_type": "SL_EL", "slots_needed": 9},
        {"section_id": "Y4", "subject_code": "SL_EL", "subject_type": "SL_EL", "slots_needed": 8},
    ]

    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections, section_subjects, inject_institutional_slots=False,
    )

    normalized_by_section = {item.section_id: item.normalized_solver_demand for item in ledger.items}
    assert normalized_by_section == {"Y2": 5, "Y3": 9, "Y4": 12}
    year4_sl = next(item for item in ledger.items if item.section_id == "Y4")
    assert year4_sl.span_periods == 1
    assert "individual" in year4_sl.normalization_reason
    assert ledger.items[1].normalization_reason == "Source SL/EL demand outside Year 4 (HC-10 not applicable)"


def test_year_one_library_assignment_is_preserved_but_normalized_to_empty_time():
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        [{"id": "Y1", "name": "I C0-A", "year_level": 1}],
        [{"section_id": "Y1", "subject_code": "22LB001", "subject_name": "Departmental Library Reading Slot",
          "subject_type": "LIBRARY", "slots_needed": 2}],
        inject_institutional_slots=False,
    )
    assert len(ledger.items) == 1
    item = ledger.items[0]
    assert item.raw_required_periods == 2
    assert item.normalized_solver_demand == 0
    assert "empty timetable time" in item.normalization_reason


@pytest.mark.parametrize('code', ['MACHINE LEARNING', 'DEEP LEARNING', 'REINFORCEMENT LEARNING'])
def test_solver_does_not_reclassify_learning_courses_as_self_learning(code):
    assert CPSATSolver.is_sl_subject(code, 'L', code) is False
    assert CPSATSolver.is_sl_subject('SL', 'SL') is True


def test_section_clash_in_second_occupied_period_is_detected_for_dict_entries():
    entries = [
        {'section': 'II C0-A', 'day': 'MON', 'period': p, 'subject': 'DS(P)', 'room': 'AFTF-12'}
        for p in (3, 4)
    ]
    entries.append({'section': 'II C0-A', 'day': 'MON', 'period': 4, 'subject': 'OS', 'room': '601'})
    report = ConflictChecker().detect(entries)
    assert report.student_clashes == 1
    assert not report.is_valid
    assert any(detail.clash_type == 'STUDENT' and detail.period == 4 for detail in report.details)


@pytest.mark.parametrize('qualifications', [[], [''], ['OS'], ['MLOPS']])
def test_allocator_rejects_unqualified_mandatory_teacher(qualifications):
    result = AutomatedFacultyAllocator(2).allocate(
        [{'id': 'A'}],
        [{'subject_code': 'ML', 'subject_type': 'L', 'weekly_hours': 2}],
        [{'name': 'Available Person', 'qualified_subjects': qualifications, 'max_hours': 16}],
    )
    assert result['status'] == 'INFEASIBLE'
    assert result['section_subjects'] == []


def test_allocator_preserves_qualified_assignment_without_subject_title():
    result = AutomatedFacultyAllocator(2).allocate(
        [{'id': 'A'}],
        [{'subject_code': 'ML', 'subject_type': 'L', 'weekly_hours': 2}],
        [{'name': 'Qualified Person', 'qualified_subjects': ['ML'], 'max_hours': 16}],
    )
    assert result['status'] in ('OPTIMAL', 'FEASIBLE')
    assert result['section_subjects'][0]['faculty_name'] == 'Qualified Person'


@pytest.mark.asyncio
@pytest.mark.parametrize('faculty_case', ['recorded', 'all_missing', 'lecture_only'])
async def test_wizard_requires_exact_ltp_component_faculty_mapping(async_test_engine, monkeypatch, faculty_case):
    from app.api.v1 import wizard_solve
    from app.models.faculty import Faculty
    from app.models.section import Section
    from app.models.subject import Subject
    from app.models.section_subject import SectionSubject
    from app.schemas.wizard import TimetableGenerationRequest

    factory = async_sessionmaker(async_test_engine, expire_on_commit=False)
    async with factory() as session:
        from wizard_persistence_support import ensure_synthetic_calendar, seed_approved_policy_bundle
        from app.models.branch import Branch
        from app.models.department import Department
        await ensure_synthetic_calendar(session, institution_id=1, academic_year_id=1)
        if await session.get(Department, 1) is None:
            session.add(Department(id=1, institution_id=1, code='C0', name='C0 Dept'))
            await session.flush()
        if await session.get(Branch, 1) is None:
            session.add(Branch(id=1, institution_id=1, dept_id=1, code='C0', name='C0 Branch'))
            await session.flush()
        session.add(Section(id=1, institution_id=1, branch_id=1, academic_year_id=1,
                            name='II C0-A', label='A', year_level=2, strength=32))
        session.add(Subject(id=1, institution_id=1, code='C0DS', full_name='Data Structures',
                            lecture_hours=2, tutorial_hours=1, lab_hours=2))
        session.add(Subject(id=2, institution_id=1, code='LIBRARY', full_name='Library',
                            slot_type='LIBRARY', lecture_hours=1, tutorial_hours=0, lab_hours=0))
        session.add_all([Faculty(id=i, institution_id=1, name=name) for i, name in
                         [(1, 'Dr Lecture'), (2, 'Dr Tutorial'), (3, 'Dr Practical')]])
        session.add(SectionSubject(institution_id=1, section_id=1, subject_id=1,
                                   lecture_slots_needed=2, tutorial_slots_needed=1, lab_slots_needed=2,
                                   lecture_faculty_id=None if faculty_case == 'all_missing' else 1,
                                   tutorial_faculty_id=None if faculty_case != 'recorded' else 2,
                                   lab_lead_faculty_id=None if faculty_case != 'recorded' else 3))
        session.add(SectionSubject(institution_id=1, section_id=1, subject_id=2,
                                   lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0))
        await seed_approved_policy_bundle(
            session,
            institution_id=1,
            academic_year_id=1,
            section_ids={1},
            year_levels={2},
            # This synthetic source curriculum is L2 + T1 + P2; keep the
            # approved test quota exact so the test reaches its faculty gate.
            quota_by_section={1: 6},
            policy_overrides={"LIBRARY": {
                "required_periods_by_section": {"1": 1},
                "allowed_days": ["WED"],
                "allowed_periods": [3, 4, 5],
            }},
        )
        await session.commit()
    from app.services.wizard_defaults_service import WizardDefaultsService
    async with factory() as session:
        defaults = await WizardDefaultsService.get_wizard_defaults(session)
    components = defaults['section_curricula']['II C0-A']
    expected_faculty = (
        {'L': ('', 2), 'T': ('', 1), 'P': ('', 2)}
        if faculty_case == 'all_missing'
        else {'L': ('Dr Lecture', 2), 'T': ('', 1), 'P': ('', 2)}
        if faculty_case == 'lecture_only'
        else {'L': ('Dr Lecture', 2), 'T': ('Dr Tutorial', 1), 'P': ('Dr Practical', 2)}
    )
    assert {r['subject_type']: (r['faculty_name'], r['weekly_hours']) for r in components
            if r['subject_code'].startswith('C0DS')} == expected_faculty
    monkeypatch.setattr(wizard_solve, 'async_session_factory', factory)

    class CapturedSolverInput(Exception):
        pass

    def capture(self, *args, **kwargs):
        rows = kwargs['section_subjects']
        teachers = {r['subject_type']: r['faculty_name'] for r in rows if r['subject_code'].startswith('C0DS')}
        assert teachers == {'L': 'Dr Lecture', 'T': 'Dr Tutorial', 'P': 'Dr Practical'}
        raise CapturedSolverInput

    monkeypatch.setattr(wizard_solve.CPSATSolver, 'solve', capture)
    request = TimetableGenerationRequest(sections=['II C0-A'], generation_mode='fresh',
                                         enforce_ltp_bundling=False,
                                         rooms=[{'id': 1, 'code': '601', 'capacity': 70, 'room_type': 'classroom'}])
    if faculty_case != 'recorded':
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc:
            await wizard_solve.generate_from_wizard(request)
        assert exc.value.status_code == 422
        assert 'No recorded subject-qualified faculty' in exc.value.detail
        if faculty_case == 'lecture_only':
            assert 'Same-subject faculty matches are unapproved candidates only' in exc.value.detail
            assert 'Dr Lecture' in exc.value.detail
    else:
        with pytest.raises(CapturedSolverInput):
            await wizard_solve.generate_from_wizard(request)

        # Legitimately self-directed activities must not require an invented teacher.
        from app.schemas.wizard import CourseAssignmentInput
        request.assignments = [
            CourseAssignmentInput(section_name='II C0-A', subject_code='C0DS', subject_name='Data Structures',
                                 subject_type='L', faculty_name='Dr Lecture', weekly_hours=2),
            CourseAssignmentInput(section_name='II C0-A', subject_code='C0DS(T)', subject_name='Data Structures Tutorial',
                                 subject_type='T', faculty_name='Dr Tutorial', weekly_hours=1),
            CourseAssignmentInput(section_name='II C0-A', subject_code='C0DS(P)', subject_name='Data Structures Practical',
                                 subject_type='P', faculty_name='Dr Practical', weekly_hours=2, continuous_slots=2),
            CourseAssignmentInput(section_name='II C0-A', subject_code='LIBRARY', subject_name='Library',
                                 subject_type='LIBRARY', faculty_name='', weekly_hours=1),
        ]

        def capture_library(self, *args, **kwargs):
            library = [r for r in kwargs['section_subjects'] if r['subject_code'] == 'LIBRARY']
            assert library and all(not r['faculty_name'] for r in library)
            raise CapturedSolverInput

        monkeypatch.setattr(wizard_solve.CPSATSolver, 'solve', capture_library)
        # This test isolates the self-directed activity's faculty-input shape;
        # Library policy execution is separately covered by the P05 gate tests.
        from app.services import academic_policy_solver_bridge
        monkeypatch.setattr(
            academic_policy_solver_bridge,
            "policy_topic_execution_coverage",
            lambda *args, **kwargs: {
                "status": "CONNECTED", "topics": [], "blockers": [], "combined_groups": []
            },
        )
        with pytest.raises(CapturedSolverInput):
            await wizard_solve.generate_from_wizard(request)


@pytest.mark.asyncio
async def test_ordinary_wizard_preserves_year_four_22am201_ltp_demand(async_test_engine, monkeypatch):
    """A historical course-code heuristic must not erase positive Year-4 L/T/P rows."""
    from app.api.v1 import wizard_solve
    from app.models.faculty import Faculty
    from app.models.section import Section
    from app.models.subject import Subject
    from app.models.section_subject import SectionSubject
    from app.schemas.wizard import TimetableGenerationRequest
    from wizard_persistence_support import ensure_synthetic_calendar, seed_approved_policy_bundle

    factory = async_sessionmaker(async_test_engine, expire_on_commit=False)
    async with factory() as session:
        await ensure_synthetic_calendar(session, institution_id=1, academic_year_id=1)
        session.add(Section(id=1, institution_id=1, branch_id=1, academic_year_id=1,
                            name='IV C0-A', label='A', year_level=4, strength=32))
        session.add(Subject(id=1, institution_id=1, code='22AM201', full_name='Mathematics',
                            lecture_hours=2, tutorial_hours=1, lab_hours=2))
        session.add_all([
            Faculty(id=1, institution_id=1, name='Dr Lecture'),
            Faculty(id=2, institution_id=1, name='Dr Tutorial'),
            Faculty(id=3, institution_id=1, name='Dr Practical'),
        ])
        session.add(SectionSubject(
            institution_id=1, section_id=1, subject_id=1,
            lecture_slots_needed=2, tutorial_slots_needed=1, lab_slots_needed=2,
            lecture_faculty_id=1, tutorial_faculty_id=2, lab_lead_faculty_id=3,
        ))
        # Five source periods plus the explicit Year-4 SL exception (12).
        await seed_approved_policy_bundle(
            session, institution_id=1, academic_year_id=1, section_ids={1},
            year_levels={4}, quota_by_section={1: 17},
        )
        await session.commit()

    monkeypatch.setattr(wizard_solve, 'async_session_factory', factory)
    from app.services import academic_policy_solver_bridge
    monkeypatch.setattr(
        academic_policy_solver_bridge, 'policy_topic_execution_coverage',
        lambda *args, **kwargs: {
            'status': 'CONNECTED', 'topics': [], 'blockers': [], 'combined_groups': []
        },
    )

    class CapturedSolverInput(Exception):
        pass

    def capture(self, *args, **kwargs):
        rows = kwargs['section_subjects']
        math = [row for row in rows if row.get('section_subject_record_id') == 1]
        assert len(math) == 3
        assert {row['activity_type']: row['total_slots_needed'] for row in math} == {
            'L': 2, 'T': 1, 'P': 2,
        }
        assert sum(row['total_slots_needed'] for row in rows
                   if row.get('subject_type') == 'SL_EL') == 12
        assert all(row.get('continuous_slots') == 1 for row in rows if row.get('subject_type') == 'SL_EL')
        raise CapturedSolverInput

    monkeypatch.setattr(wizard_solve.CPSATSolver, 'solve', capture)
    request = TimetableGenerationRequest(
        sections=['IV C0-A'], generation_mode='fresh', enforce_ltp_bundling=False,
        rooms=[{'id': 1, 'code': '601', 'capacity': 70, 'room_type': 'classroom'}],
    )
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        await wizard_solve.generate_from_wizard(request)
    assert exc.value.status_code == 422
    assert exc.value.detail["code"] == "APPROVED_WEEKLY_QUOTA_SOURCE_DEMAND_MISMATCH"
