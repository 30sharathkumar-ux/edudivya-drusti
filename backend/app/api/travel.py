from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_workspace_user, rate_limit
from app.models.user import User
from app.schemas.room import MessageOut
from app.schemas.travel import TravelSearchRequest, TravelSearchResponse, TravelShareRequest
from app.services import room_service, travel_service

router = APIRouter(prefix="/travel", tags=["travel"])


@router.post(
    "/search",
    response_model=TravelSearchResponse,
    dependencies=[Depends(rate_limit("travel-search", 30))],
)
async def search_travel_options(
    payload: TravelSearchRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_workspace_user),
) -> TravelSearchResponse:
    if payload.room_id is not None:
        room_service.get_room_for_user(db, payload.room_id, user)
    return await travel_service.search_travel(payload)


@router.post(
    "/share",
    response_model=MessageOut,
    status_code=201,
    dependencies=[Depends(rate_limit("travel-share", 60))],
)
async def share_travel_option(
    payload: TravelShareRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_workspace_user),
) -> MessageOut:
    room = room_service.get_room_for_user(db, payload.room_id, user)
    return await travel_service.share_travel_to_room(db, room, user, payload)
