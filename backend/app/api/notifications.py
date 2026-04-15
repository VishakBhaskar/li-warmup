from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.notification import Notification
from app.models.user import User
from app.schemas.notification import NotificationResponse
from app.services.auth import get_current_user

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationResponse])
async def list_notifications(
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Notification]:
    result = await db.execute(
        select(Notification).order_by(
            Notification.read.asc(), Notification.created_at.desc()
        )
    )
    return list(result.scalars().all())


@router.get("/unread-count")
async def unread_count(_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    count = await db.scalar(
        select(func.count(Notification.id)).where(Notification.read == False)  # noqa: E712
    )
    return {"count": count or 0}


@router.put("/read-all", status_code=200)
async def mark_all_read(_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    await db.execute(
        update(Notification).where(Notification.read == False).values(read=True)  # noqa: E712
    )
    return {"status": "ok"}


@router.put("/{notification_id}/read", response_model=NotificationResponse)
async def mark_read(
    notification_id: UUID,
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Notification:
    notification = await db.get(Notification, notification_id)
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")
    notification.read = True
    await db.flush()
    await db.refresh(notification)
    return notification
