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
@pytest.mark.parametrize('unassigned', [False, True])
async def test_wizard_preserves_recorded_ltp_teachers(async_test_engine, monkeypatch, unassigned):
    from app.api.v1 import wizard_solve
    from app.models.faculty import Faculty
    from app.models.section import Section
    from app.models.subject import Subject
    from app.models.section_subject import SectionSubject
    from app.schemas.wizard import TimetableGenerationRequest

    factory = async_sessionmaker(async_test_engine, expire_on_commit=False)
    async with factory() as session:
        session.add(Section(id=1, institution_id=1, branch_id=1, academic_year_id=1,
                            name='II C0-A', label='A', year_level=2, strength=32))
        session.add(Subject(id=1, institution_id=1, code='C0DS', full_name='Data Structures',
                            lecture_hours=2, tutorial_hours=1, lab_hours=2))
        session.add_all([Faculty(id=i, institution_id=1, name=name) for i, name in
                         [(1, 'Dr Lecture'), (2, 'Dr Tutorial'), (3, 'Dr Practical')]])
        session.add(SectionSubject(institution_id=1, section_id=1, subject_id=1,
                                   lecture_slots_needed=2, tutorial_slots_needed=1, lab_slots_needed=2,
                                   lecture_faculty_id=None if unassigned else 1,
                                   tutorial_faculty_id=None if unassigned else 2,
                                   lab_lead_faculty_id=None if unassigned else 3))
        await session.commit()
    from app.services.wizard_defaults_service import WizardDefaultsService
    async with factory() as session:
        defaults = await WizardDefaultsService.get_wizard_defaults(session)
    components = defaults['section_curricula']['II C0-A']
    assert {r['subject_type']: (r['faculty_name'], r['weekly_hours']) for r in components} == {
        'L': ('' if unassigned else 'Dr Lecture', 2),
        'T': ('' if unassigned else 'Dr Tutorial', 1),
        'P': ('' if unassigned else 'Dr Practical', 2),
    }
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
    if unassigned:
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc:
            await wizard_solve.generate_from_wizard(request)
        assert exc.value.status_code == 422
        assert 'No recorded subject-qualified faculty' in exc.value.detail
    else:
        with pytest.raises(CapturedSolverInput):
            await wizard_solve.generate_from_wizard(request)

        # Legitimately self-directed activities must not require an invented teacher.
        from app.schemas.wizard import CourseAssignmentInput
        request.assignments = [CourseAssignmentInput(
            section_name='II C0-A', subject_code='LIBRARY', subject_name='Library',
            subject_type='LIBRARY', faculty_name='', weekly_hours=1,
        )]

        def capture_library(self, *args, **kwargs):
            library = [r for r in kwargs['section_subjects'] if r['subject_code'] == 'LIBRARY']
            assert library and all(not r['faculty_name'] for r in library)
            raise CapturedSolverInput

        monkeypatch.setattr(wizard_solve.CPSATSolver, 'solve', capture_library)
        with pytest.raises(CapturedSolverInput):
            await wizard_solve.generate_from_wizard(request)
