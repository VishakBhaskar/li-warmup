from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class NotificationResponse(BaseModel):
    id: UUID
    account_id: UUID | None = None
    type: str
    message: str
    read: bool
    created_at: datetime

    model_config = {"from_attributes": True}
