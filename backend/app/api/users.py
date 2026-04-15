"""User management endpoints (admin only)."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import User
from app.services.auth import hash_password, require_admin

router = APIRouter(prefix="/api/users", tags=["users"])


class UserCreate(BaseModel):
    email: str
    password: str
    name: str
    role: str = "viewer"


class UserUpdate(BaseModel):
    email: str | None = None
    name: str | None = None
    role: str | None = None
    is_active: bool | None = None
    password: str | None = None


def _user_response(user: User) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "is_active": user.is_active,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def _is_master_admin(user: User) -> bool:
    return settings.ADMIN_EMAIL and user.email == settings.ADMIN_EMAIL


@router.get("")
async def list_users(
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    result = await db.execute(select(User).order_by(User.created_at.asc()))
    return [_user_response(u) for u in result.scalars().all()]


@router.post("", status_code=201)
async def create_user(
    body: UserCreate,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if body.role not in ("viewer", "manager", "admin"):
        raise HTTPException(status_code=400, detail="Invalid role")
    if len(body.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")

    existing = await db.execute(select(User).where(User.email == body.email))
    if existing.scalars().first():
        raise HTTPException(status_code=400, detail="Email already in use")

    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        name=body.name,
        role=body.role,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return _user_response(user)


@router.put("/{user_id}")
async def update_user(
    user_id: UUID,
    body: UserUpdate,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if _is_master_admin(user):
        # Cannot change master admin's role or active status
        if body.role is not None and body.role != user.role:
            raise HTTPException(status_code=403, detail="Cannot change master admin role")
        if body.is_active is not None and not body.is_active:
            raise HTTPException(status_code=403, detail="Cannot disable master admin")

    if body.name is not None:
        user.name = body.name
    if body.email is not None and body.email != user.email:
        dup = await db.execute(select(User).where(User.email == body.email))
        if dup.scalars().first():
            raise HTTPException(status_code=400, detail="Email already in use")
        user.email = body.email
    if body.role is not None:
        if body.role not in ("viewer", "manager", "admin"):
            raise HTTPException(status_code=400, detail="Invalid role")
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.password:
        if len(body.password) < 8:
            raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
        user.password_hash = hash_password(body.password)

    await db.flush()
    await db.refresh(user)
    return _user_response(user)


@router.delete("/{user_id}", status_code=204)
async def delete_user(
    user_id: UUID,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if _is_master_admin(user):
        raise HTTPException(status_code=403, detail="Cannot delete master admin")
    if user.id == admin.id:
        raise HTTPException(status_code=403, detail="Cannot delete yourself")
    await db.delete(user)
