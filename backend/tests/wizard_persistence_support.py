"""Synthetic institutional-policy boundary for wizard persistence tests only.

This is NOT an implementation of academic approval. The production matrix keeps
unknown policies blocked. These integration fixtures isolate persistence after
a policy decision, while retaining real demand, clash, capacity and span checks.
"""
import pytest_asyncio


@pytest_asyncio.fixture
async def wizard_persistence_prerequisites(monkeypatch):
    from app.core.database import async_session_factory
    from app.models.academic_year import AcademicYear
    from app.models.branch import Branch
    from app.models.department import Department
    from app.models.faculty import Faculty
    from app.models.room import Room
    from app.models.section import Section
    from app.models.subject import Subject
    from app.models.time_slot import TimeSlot
    from datetime import time
    from backend.solver.conflict_checker import ConflictChecker

    async with async_session_factory() as session:
        department = Department(code="ACSE", name="Synthetic persistence test department")
        year = AcademicYear(year=2026, semester=1, label="Synthetic test semester", is_current=True)
        session.add_all([department, year])
        await session.flush()
        branch = Branch(code="AIML", name="Synthetic AIML", dept_id=department.id)
        session.add(branch)
        await session.flush()
        session.add_all([
            Section(name=f"{roman} AIML-{label}", label=label, year_level=level,
                    branch_id=branch.id, academic_year_id=year.id, strength=60)
            for roman, level in [("II", 2), ("III", 3)] for label in ["A", "B"]
        ])
        session.add_all([
            Room(code=code, room_type=kind, capacity=70, block="Block-VI", gpu_capable=kind == "gpu_lab")
            for code, kind in [("601", "classroom"), ("602", "classroom"),
                               ("AFTF-12", "gpu_lab"), ("AFTF-13", "gpu_lab")]
        ])
        session.add_all([
            Faculty(name=name, designation="Assistant Professor", dept_id=department.id)
            for name in ["Dr. S. Srikantha Reddy", "Dr. B. Sudha Rani", "P. Girija",
                         "K. Nikhitha", "Mr. Mahendra Varma", "Dr. Eva Patel",
                         "V. Amarnath", "A. Hruday Raj", "Dr. Faculty A", "Dr. Faculty B"]
        ])
        session.add_all([
            Subject(code=code, full_name=name, slot_type=kind, is_lab=kind == "P", dept_id=department.id)
            for code, name, kind in [
                ("DS", "Data Structures", "L"), ("AI", "Artificial Intelligence", "P"),
                ("DBMS", "Database Management Systems", "L"), ("DL", "Deep Learning", "P"),
                ("MINORHONOR", "Synthetic Minors Honors", "P"), ("SFCDS", "Statistical Foundations", "L"),
            ]
        ])
        periods = [((8, 15), (9, 5)), ((9, 5), (9, 55)), ((10, 10), (11, 0)),
                   ((11, 0), (11, 50)), ((11, 50), (12, 40)), ((13, 40), (14, 30)),
                   ((14, 30), (15, 20)), ((15, 20), (16, 5))]
        session.add_all([
            TimeSlot(day=day, period=number, slot_label=f"P{number}",
                     start_time=time(*start), end_time=time(*end), is_blocked=False)
            for day in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
            for number, (start, end) in enumerate(periods, 1)
        ])
        await session.commit()

    original_matrix = ConflictChecker.generate_constraint_satisfaction_matrix
    observed = []

    def matrix_with_synthetic_policy_decision(checker, slots, demand_ledger=None, context=None):
        matrix = original_matrix(checker, slots, demand_ledger=demand_ledger, context=context)
        # Mock ONLY the external academic-policy decision boundary. Do not turn
        # physical/demand failures or missing recorded capacity into acceptance.
        for code in ("HC-09", "HC-12", "HC-13", "HC-14", "HC-15"):
            rule = matrix["rules"][code]
            if rule["status"] in {"NOT_EVALUATED", "PARTIAL"} and rule["violations_count"] == 0:
                rule["status"] = "PASS"
                rule["evidence"] = "MOCK POLICY DECISION: synthetic persistence fixture only"
        hard = [rule for rule in matrix["rules"].values() if rule["category"] == "HARD"]
        matrix["is_valid"] = all(rule["status"] in {"PASS", "NOT_APPLICABLE"} for rule in hard)
        matrix["hard_rules_summary"].update(
            passed=sum(rule["status"] == "PASS" for rule in hard),
            not_evaluated=sum(rule["status"] == "NOT_EVALUATED" for rule in hard),
            partial=sum(rule["status"] == "PARTIAL" for rule in hard),
        )
        observed.append(matrix)
        return matrix

    monkeypatch.setattr(ConflictChecker, "generate_constraint_satisfaction_matrix", matrix_with_synthetic_policy_decision)
    yield observed
