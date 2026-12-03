import sys
if "/app" not in sys.path:
    sys.path.insert(0, "/app")

import asyncio
from app.core.database import async_session_factory
from sqlalchemy import text
from solver.csat_solver import CPSATSolver, SolverConfig
from app.schemas.wizard import TimetableGenerationRequest
from app.api.v1.wizard_solve import execute_wizard_generation

from app.core.tenant_context import set_current_institution_id

# Let's test solving III AIML-E, III AIML-F, III AIML-G individually
async def test_stage_isolated():
    token = set_current_institution_id(1)
    for sec_name in ['III AIML-E', 'III AIML-F', 'III AIML-G']:
        req = TimetableGenerationRequest(
            sections=[sec_name],
            generation_mode="fresh",
            is_incremental=False,
            publish_if_complete=False,
            defer_room_assignment=False,
            provisional_class_coverage=False,
            use_hierarchical=False,  # Single CP-SAT model
            solver_timeout_seconds=30,
            institution_id=1,
        )
        print(f"Solving isolated {sec_name}...")
        res = await execute_wizard_generation(req)
        print("Status:", getattr(res, "message", "N/A"), "status:", getattr(res, "status", "N/A"))
        print("Entries:", getattr(res, "entries_count", 0))
        print("Hard Violations:", getattr(res, "hard_violations", 0))
        print("Unscheduled:", getattr(res, "unscheduled_demand", 0))
        print("Completion rate:", getattr(res, "completion_rate", 0))

if __name__ == "__main__":
    asyncio.run(test_stage_isolated())
