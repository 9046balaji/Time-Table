from fastapi import APIRouter, Depends, Query, status
from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.auth import require_roles
from app.core.database import get_db
from app.schemas.configure import RoomCreate, RoomResponse, RoomUpdate
from app.services.configure_service import ConfigureService
from app.services.room_service import RoomService

router = APIRouter()

_RESOURCE_WRITE_ROLES = ["ADMIN", "INSTITUTION_ADMIN", "RESOURCE_MANAGER"]


@router.get("", response_model=Dict[str, Any])
async def list_rooms(
    type: Optional[str] = Query(None, description="Filter by room type (classroom, computer_lab, gpu_lab)"),
    block: Optional[str] = Query(None, description="Filter by campus block (e.g. U-Block, Divisional Bhavan)"),
    gpu_capable: Optional[bool] = Query(None, description="Filter by GPU capability"),
    is_available: Optional[bool] = Query(None, description="Filter by availability status"),
    db: AsyncSession = Depends(get_db)
):
    return await RoomService.list_rooms(
        db=db,
        type_filter=type,
        block=block,
        gpu_capable=gpu_capable,
        is_available=is_available
    )


@router.post(
    "",
    response_model=RoomResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a venue (Admin or Resource Manager)",
)
async def create_managed_room(
    payload: RoomCreate,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_RESOURCE_WRITE_ROLES)),
):
    actor_id = str(actor.get("id") or actor.get("sub") or actor.get("username") or "") or None
    return await ConfigureService(db, actor_user_id=actor_id).create_room(payload)


@router.put(
    "/{room_id}",
    response_model=RoomResponse,
    summary="Update a venue (Admin or Resource Manager)",
)
async def update_managed_room(
    room_id: int,
    payload: RoomUpdate,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_RESOURCE_WRITE_ROLES)),
):
    from app.services.self_service_service import SelfServiceService

    inst_id = db.info.get("institution_id")
    if type(inst_id) is int and inst_id >= 1:
        await SelfServiceService.verify_room_access(
            db, inst_id, room_id, actor, require_explicit_assignment_for_rm=True
        )
        await SelfServiceService.ensure_not_locked(db, inst_id, "ROOM", room_id, for_update=True)
    actor_id = str(actor.get("id") or actor.get("sub") or actor.get("username") or "") or None
    return await ConfigureService(db, actor_user_id=actor_id).update_room(room_id, payload)


@router.delete(
    "/{room_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a venue (Admin or Resource Manager)",
)
async def delete_managed_room(
    room_id: int,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(_RESOURCE_WRITE_ROLES)),
):
    from app.services.self_service_service import SelfServiceService

    inst_id = db.info.get("institution_id")
    if type(inst_id) is int and inst_id >= 1:
        await SelfServiceService.verify_room_access(
            db, inst_id, room_id, actor, require_explicit_assignment_for_rm=True
        )
        await SelfServiceService.ensure_not_locked(db, inst_id, "ROOM", room_id, for_update=True)
    actor_id = str(actor.get("id") or actor.get("sub") or actor.get("username") or "") or None
    await ConfigureService(db, actor_user_id=actor_id).delete_room(room_id)
    return None
