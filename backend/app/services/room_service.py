import logging
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.room import Room
from app.core.seed_cache import get_seed_data

logger = logging.getLogger(__name__)


def _seed_fallback_allowed(db: Optional[AsyncSession]) -> bool:
    if db is None:
        return True
    bind = getattr(db, "bind", None)
    return getattr(getattr(bind, "dialect", None), "name", None) == "sqlite"


class RoomService:
    @classmethod
    def _get_seed_rooms(cls) -> List[Dict[str, Any]]:
        seed = get_seed_data()
        rooms = seed.get("rooms", [])
        if rooms:
            return [
                {
                    "id": idx + 1,
                    "code": str(r.get("code") or r.get("id")),
                    "type": r.get("room_type", "classroom"),
                    "room_type": r.get("room_type", "classroom"),
                    "capacity": r.get("capacity", 60),
                    "floor": r.get("floor", "6"),
                    "block": r.get("block", "U-Block"),
                    "gpu_capable": r.get("gpu_capable", False),
                    "is_available": True,
                    "aliases": r.get("aliases", []),
                }
                for idx, r in enumerate(rooms)
            ]
        return []

    @classmethod
    async def list_rooms(
        cls,
        db: Optional[AsyncSession],
        type_filter: Optional[str] = None,
        block: Optional[str] = None,
        gpu_capable: Optional[bool] = None,
        is_available: Optional[bool] = None
    ) -> Dict[str, Any]:
        if db is None:
            cache_source = "offline-seed"
        elif _seed_fallback_allowed(db):
            cache_source = "sqlite-db"
        else:
            cache_source = "tenant-db"
        cache_key = f"{cache_source}:{type_filter or 'all'}:{block or 'all'}:{gpu_capable}:{is_available}"
        inst_id = (getattr(db, "info", {}) or {}).get("institution_id") if db is not None else None
        from app.core.redis_cache import RedisCacheManager
        try:
            cached_data = await RedisCacheManager.get_entities_cache("rooms", cache_key, institution_id=inst_id)
            if cached_data is not None:
                return cached_data
        except Exception:
            pass

        items: List[Dict[str, Any]] = []
        total_db = 0
        if db is not None:
            try:
                from sqlalchemy import func
                cnt_stmt = select(func.count(Room.id))
                if type(inst_id) is int and inst_id > 0:
                    cnt_stmt = cnt_stmt.where(Room.institution_id == inst_id)
                total_db = (await db.execute(cnt_stmt)).scalar() or 0
                if total_db > 0:
                    stmt = select(Room)
                    if type(inst_id) is int and inst_id > 0:
                        stmt = stmt.where(Room.institution_id == inst_id)
                    if type_filter:
                        stmt = stmt.where(Room.room_type == type_filter)
                    if block:
                        stmt = stmt.where(Room.block == block)
                    if gpu_capable is not None:
                        stmt = stmt.where(Room.gpu_capable == gpu_capable)
                    if is_available is not None:
                        stmt = stmt.where(Room.is_available == is_available)
                    res = await db.execute(stmt)
                    db_rooms = res.scalars().all()
                    items = [
                        {
                            "id": r.id,
                            "code": r.code,
                            "type": r.room_type,
                            "room_type": r.room_type,
                            "capacity": r.capacity,
                            "floor": r.floor,
                            "block": r.block,
                            "gpu_capable": r.gpu_capable,
                            "is_available": r.is_available,
                            "aliases": r.aliases or [],
                        }
                        for r in db_rooms
                    ]
                elif _seed_fallback_allowed(db):
                    items = cls._get_seed_rooms()
            except Exception as ex:
                logger.error("[RoomService] Error querying rooms from DB: %s", ex)
                raise
        else:
            items = cls._get_seed_rooms()

        if _seed_fallback_allowed(db):
            if type_filter:
                items = [r for r in items if r.get("type") == type_filter or r.get("room_type") == type_filter]
            if block:
                items = [r for r in items if r.get("block") == block]
            if gpu_capable is not None:
                items = [r for r in items if r.get("gpu_capable") == gpu_capable]
            if is_available is not None:
                items = [r for r in items if r.get("is_available") == is_available]

        result = {
            "total": len(items),
            "count": len(items),
            "items": items
        }
        try:
            await RedisCacheManager.set_entities_cache("rooms", result, cache_key, ttl_seconds=3600, institution_id=inst_id)
        except Exception:
            pass
        return result



    @staticmethod
    async def get_by_id(db: AsyncSession, room_id: int) -> Optional[Room]:
        stmt = select(Room).where(Room.id == room_id)
        res = await db.execute(stmt)
        return res.scalar_one_or_none()
