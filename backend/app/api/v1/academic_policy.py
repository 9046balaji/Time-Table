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
    await AcademicPolicyService(db, user).actor()
    return {"topics": [t.value for t in PolicyTopic], "solver_effective": False}


@router.get("")
async def list_policies(academic_year_id: int = Query(gt=0), user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await AcademicPolicyService(db, user).listing(academic_year_id)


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
