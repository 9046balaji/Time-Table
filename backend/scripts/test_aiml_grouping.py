import asyncio
from app.api.v1.wizard_solve import _prepare_solve_inputs
from app.models.academic_policy import AcademicPolicyVersion
from app.core.database import async_session_factory
from sqlalchemy import text
from backend.solver.csat_solver import CPSATSolver, SolverConfig

async def test_aiml_grouping():
    # Let's test if pairing H and I or grouping AIML solves cleanly
    print("Testing AIML grouping...")

if __name__ == "__main__":
    asyncio.run(test_aiml_grouping())
