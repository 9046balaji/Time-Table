import asyncio
import time
from app.api.v1.wizard_solve import execute_wizard_generation
from app.schemas.wizard import TimetableGenerationRequest
from app.core.tenant_context import set_current_institution_id

async def main():
    set_current_institution_id(1)
    aiml_12 = [
        "II AIML-A", "II AIML-B", "II AIML-C", "II AIML-D",
        "II AIML-E", "II AIML-F", "II AIML-G", "II AIML-H",
        "II AIML-I", "II AIML-J", "II AIML-K", "II AIML-L"
    ]
    req = TimetableGenerationRequest(
        sections=aiml_12,
        generation_mode="fresh",
        is_incremental=False,
        publish_if_complete=False,
        defer_room_assignment=False,
        provisional_class_coverage=False,
        use_hierarchical=True,
        solver_timeout_seconds=180,
        institution_id=1,
    )
    t0 = time.time()
    res = await execute_wizard_generation(req)
    print(f"12 AIML Solve res: complete={res.is_complete}, entries={res.entries_count}, hard_violations={res.hard_violations}, unscheduled={res.unscheduled_demand}, time={time.time()-t0:.2f}s")

if __name__ == "__main__":
    asyncio.run(main())
