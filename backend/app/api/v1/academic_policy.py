from datetime import date
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.auth import get_current_user
from app.core.database import get_db
from app.schemas.academic_policy import PolicyProposal, PolicyDecision, PolicyScope
from app.services.academic_policy_service import AcademicPolicyService

router = APIRouter()


@router.get("/topics")
async def topics(user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from app.schemas.academic_policy import PolicyTopic
    from app.services.academic_policy_compiler import POLICY_PARAMETER_REQUIRED_KEYS
    from app.services.academic_policy_solver_bridge import POLICY_TOPIC_ROUTES
    await AcademicPolicyService(db, user).actor()
    return {
        "topics": [t.value for t in PolicyTopic],
        "parameter_schemas": {
            topic.value: {
                "required_keys": list(POLICY_PARAMETER_REQUIRED_KEYS[topic.value]),
                "solver_route": POLICY_TOPIC_ROUTES[topic.value][0],
                "independent_route": POLICY_TOPIC_ROUTES[topic.value][1],
            }
            for topic in PolicyTopic
        },
        "solver_effective": False,
    }


@router.get("")
async def list_policies(academic_year_id: int = Query(gt=0), include_history: bool = Query(default=True),
                        current_only: bool = Query(default=False), user=Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    return await AcademicPolicyService(db, user).listing(
        academic_year_id, include_history=include_history, current_only=current_only,
    )


@router.post("", status_code=201)
async def propose_policy(payload: PolicyProposal, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await AcademicPolicyService(db, user).propose(payload)
    await db.commit()
    return result


@router.post("/readiness")
async def policy_readiness(scope: PolicyScope, academic_year_id: int = Query(gt=0), on_date: date = Query(),
                           user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await AcademicPolicyService(db, user).readiness(academic_year_id, scope, on_date)


@router.get("/{version_id}")
async def get_policy(version_id: int, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    service = AcademicPolicyService(db, user)
    await service.actor()
    return await service.detail(version_id)


@router.post("/{version_id}/decisions")
async def decide_policy(version_id: int, payload: PolicyDecision, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await AcademicPolicyService(db, user).decide(version_id, payload)
    await db.commit()
    return result
