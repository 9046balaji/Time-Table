"""Fail-closed legacy calendar subscription routes.

The old handlers selected an ``is_current`` version without proving publication,
then invented dates, timezone and period durations. The canonical session
snapshot does not yet include a public feed-token or published-status contract,
so these URLs return a precise conflict until that contract exists.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db

router = APIRouter()

_LEGACY_FEED_UNAVAILABLE = (
    "This calendar subscription route has no trusted published-feed/token contract. "
    "Use an authenticated version-specific /api/v1/export/ical route with a verified "
    "canonical session snapshot."
)


@router.get("/faculty/{faculty_identifier}.ics")
async def get_faculty_ical_feed(
    faculty_identifier: str,
    _db: AsyncSession = Depends(get_db),
):
    raise HTTPException(status_code=409, detail=_LEGACY_FEED_UNAVAILABLE)


@router.get("/section/{section_name}.ics")
async def get_section_ical_feed(
    section_name: str,
    _db: AsyncSession = Depends(get_db),
):
    raise HTTPException(status_code=409, detail=_LEGACY_FEED_UNAVAILABLE)
