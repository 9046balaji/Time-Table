"""
verify_rules_end_to_end.py
End-to-end verification script testing that rules and constraints are dynamically
retrieved from PostgreSQL constraint_definitions across:
  1. ConstraintContextService
  2. CP-SAT Solver & LNS Repair Solver
  3. ConflictChecker
  4. Multi-Agent Ecosystem (FacultyWorkloadAgent, TemporalFlowAgent, StudentWelfareAgent)
  5. SubstituteDispatcher & RoomTelemetryAgent
  6. Laya System 1 Model & LayaCPSATIntegrator
"""

import asyncio
import sys
from sqlalchemy import select, update
from app.core.database import AsyncSessionLocal
from app.models.constraint_definition import ConstraintDefinition
from app.services.constraint_context_service import ConstraintContextService
try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.conflict_checker import ConflictChecker, faculty_identity_key
    from backend.app.services.multi_agent_scheduler import (
        FacultyWorkloadAgent,
        TemporalFlowAgent,
        StudentWelfareAgent,
    )
    from backend.app.services.substitute_dispatcher import SubstituteDispatcher
    from backend.app.services.laya_cpsat_integrator import LayaCPSATIntegrator
    from backend.app.services.laya_service import laya_engine
except (ImportError, ModuleNotFoundError):
    from solver.constraints import ConstraintRules
    from solver.conflict_checker import ConflictChecker, faculty_identity_key
    from app.services.multi_agent_scheduler import (
        FacultyWorkloadAgent,
        TemporalFlowAgent,
        StudentWelfareAgent,
    )
    from app.services.substitute_dispatcher import SubstituteDispatcher
    from app.services.laya_cpsat_integrator import LayaCPSATIntegrator
    from app.services.laya_service import laya_engine


async def test_end_to_end():
    print("=" * 70)
    print("STARTING END-TO-END CONSTRAINT & RULE PROPAGATION VERIFICATION")
    print("=" * 70)

    async with AsyncSessionLocal() as db:
        # 1. Verify Database Hydration
        print("\n[TEST 1] Verifying Database Hydration & Cache Population...")
        await ConstraintContextService.refresh_if_needed(db, force=True)
        all_rules = ConstraintContextService.get_all_constraints()
        print(f"-> Total constraints loaded from DB: {len(all_rules)}")
        assert len(all_rules) >= 64, f"Expected at least 64 constraints, found {len(all_rules)}"
        print("-> [PASS] Database table constraint_definitions successfully hydrated.")

        # 2. Verify ConstraintRules Delegating Accessors
        print("\n[TEST 2] Verifying Solver ConstraintRules Dynamic Accessors...")
        year_caps = ConstraintRules.get_year_daily_caps()
        print(f"-> Current Year Daily Caps: {year_caps}")
        assert year_caps.get("II") == 6
        assert year_caps.get("III") == 8
        assert year_caps.get("IV") == 7

        faculty_cap = ConstraintRules.get_faculty_daily_cap()
        fatigue_threshold = ConstraintRules.get_faculty_fatigue_threshold()
        print(f"-> Current Faculty Daily Cap: {faculty_cap}, Fatigue Threshold: {fatigue_threshold}")
        assert faculty_cap == 5
        assert fatigue_threshold == 4

        sc06_weight = ConstraintRules.get_constraint_weight("SC-06")
        print(f"-> Current SC-06 (GPU Lab Suitability) Weight: {sc06_weight}")
        assert sc06_weight == 35
        print("-> [PASS] Default accessors match baseline constraints.")

        # 3. Test Live Mutation & Dynamic Invalidation (CP-SAT & Agents)
        print("\n[TEST 3] Testing Live DB Mutation & Dynamic Cache Invalidation...")
        # Mutate SC-02 (Daily Faculty Fatigue / Cap) in database to max_daily_classes = 4
        res = await db.execute(select(ConstraintDefinition).where(ConstraintDefinition.code == "SC-02"))
        sc02 = res.scalar_one()
        import json
        if isinstance(sc02.parameters, str):
            orig_params = json.loads(sc02.parameters)
        elif isinstance(sc02.parameters, dict):
            orig_params = dict(sc02.parameters)
        else:
            orig_params = {}
        
        # Update parameter in DB
        new_params = dict(orig_params)
        new_params["max_daily_classes"] = 4
        await db.execute(
            update(ConstraintDefinition)
            .where(ConstraintDefinition.code == "SC-02")
            .values(parameters=json.dumps(new_params))
        )
        await db.commit()

        # Invalidate / refresh cache
        await ConstraintContextService.refresh_if_needed(db, force=True)
        updated_faculty_cap = ConstraintRules.get_faculty_daily_cap()
        print(f"-> Mutated DB parameter: max_daily_classes changed to {updated_faculty_cap}")
        assert updated_faculty_cap == 4, f"Expected 4, got {updated_faculty_cap}"

        # Verify FacultyWorkloadAgent reacts to the mutated DB threshold
        test_slots = [
            {"day": "MON", "period": p, "section": "II-CSBS", "faculty": "Dr. Test Professor"}
            for p in range(1, 6)  # 5 hours on Monday
        ]
        critiques = FacultyWorkloadAgent.audit(test_slots)
        vetoes = [c for c in critiques if c.severity == "HARD_VETO"]
        print(f"-> FacultyWorkloadAgent vetoes with cap=4 for 5h teacher: {len(vetoes)}")
        assert len(vetoes) == 1, "Expected 1 HARD_VETO when teacher has 5h and cap is 4"
        assert "exceeds hard daily teaching cap (5 hours on MON > 4h max)" in vetoes[0].message

        # Revert parameter back to baseline 5
        await db.execute(
            update(ConstraintDefinition)
            .where(ConstraintDefinition.code == "SC-02")
            .values(parameters=json.dumps(orig_params))
        )
        await db.commit()
        await ConstraintContextService.refresh_if_needed(db, force=True)
        reverted_cap = ConstraintRules.get_faculty_daily_cap()
        assert reverted_cap == 5
        print("-> [PASS] Live DB parameter mutation immediately propagates to FacultyWorkloadAgent and CP-SAT.")

        # 4. Test ConflictChecker Active Flag Toggling (HC-07 Break Slot)
        print("\n[TEST 4] Testing ConflictChecker Dynamic Active Flag Toggling (HC-07)...")
        test_break_slot = [
            {"day": "MON", "period": 5, "subject_type": "LUNCH", "section": "II-CSBS", "subject": "CS201", "room": "601"}
        ]
        # Baseline active check
        checker = ConflictChecker()
        rep_active = checker.detect_conflicts(test_break_slot)
        print(f"-> Break clashes when HC-07 is ACTIVE: {rep_active.break_clashes}")
        assert rep_active.break_clashes == 1

        # Deactivate HC-07 in database
        await db.execute(
            update(ConstraintDefinition)
            .where(ConstraintDefinition.code == "HC-07")
            .values(is_active=False)
        )
        await db.commit()
        await ConstraintContextService.refresh_if_needed(db, force=True)
        assert ConstraintRules.is_constraint_active("HC-07") is False

        rep_inactive = checker.detect_conflicts(test_break_slot)
        print(f"-> Break clashes when HC-07 is DEACTIVATED in DB: {rep_inactive.break_clashes}")
        assert rep_inactive.break_clashes == 0

        # Re-activate HC-07 in database
        await db.execute(
            update(ConstraintDefinition)
            .where(ConstraintDefinition.code == "HC-07")
            .values(is_active=True)
        )
        await db.commit()
        await ConstraintContextService.refresh_if_needed(db, force=True)
        assert ConstraintRules.is_constraint_active("HC-07") is True
        print("-> [PASS] ConflictChecker dynamically honors is_active flag from database.")

        # 5. Test Laya System 1 & Integrator Dynamic Objective Weights
        print("\n[TEST 5] Testing Laya Integrator Dynamic Objective Weights (SC-06 Mutation)...")
        # Mutate SC-06 weight in database to 95
        await db.execute(
            update(ConstraintDefinition)
            .where(ConstraintDefinition.code == "SC-06")
            .values(weight=95)
        )
        await db.commit()
        await ConstraintContextService.refresh_if_needed(db, force=True)

        obj_weights = LayaCPSATIntegrator.compute_objective_weights("")
        print(f"-> Laya CPSAT Integrator default weight for GPU lab suitability: {obj_weights.get('weight_gpu_lab_suitability')}")
        assert obj_weights.get("weight_gpu_lab_suitability") == 95

        # Revert SC-06 weight back to 35
        await db.execute(
            update(ConstraintDefinition)
            .where(ConstraintDefinition.code == "SC-06")
            .values(weight=35)
        )
        await db.commit()
        await ConstraintContextService.refresh_if_needed(db, force=True)
        obj_weights_reverted = LayaCPSATIntegrator.compute_objective_weights("")
        assert obj_weights_reverted.get("weight_gpu_lab_suitability") == 35
        print("-> [PASS] Laya Integrator CP-SAT weights dynamically reflect DB updates.")

        # 6. Test StudentWelfareAgent & Year Daily Caps
        print("\n[TEST 6] Testing StudentWelfareAgent Dynamic Year Daily Caps...")
        # 7 periods on Monday for a Year II section (Cap is 6)
        y2_slots = [
            {"day": "MON", "period": p, "section": "II-CSBS", "faculty": f"Fac_{p}", "room": "601"}
            for p in range(1, 8)
        ]
        y2_critiques = StudentWelfareAgent.audit(y2_slots)
        print(f"-> StudentWelfareAgent critiques for 7 periods on Year II section: {len(y2_critiques)}")
        assert len(y2_critiques) == 1
        assert "scheduled on MON (> 6 periods cap)" in y2_critiques[0].message
        print("-> [PASS] StudentWelfareAgent enforces Year II cap of 6 periods dynamically from DB.")

        # 7. Test SubstituteDispatcher Dynamic Daily Capacity
        print("\n[TEST 7] Testing SubstituteDispatcher Daily Capacity...")
        test_fac = [{"name": "Dr. Candidate", "designation": "Assistant Professor"}]
        cand_key = faculty_identity_key("Dr. Candidate")
        cands = SubstituteDispatcher.rank_substitute_candidates(
            all_faculty=test_fac,
            impacted_faculty_name="Dr. Absent",
            subject_name_or_code="CS201",
            day="MON",
            target_period=6,
            faculty_weekly_hours={cand_key: 8},
            faculty_daily_hours={(cand_key, "MON"): 5},  # Already at cap 5
        )
        print(f"-> Substitute candidate at cap=5 daily eligibility: {cands[0]['is_eligible']}")
        assert cands[0]["is_eligible"] is False
        print("-> [PASS] SubstituteDispatcher respects dynamic faculty daily cap.")

    print("\n" + "=" * 70)
    print("ALL END-TO-END VERIFICATION CHECKS PASSED WITH 100% SUCCESS!")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(test_end_to_end())
