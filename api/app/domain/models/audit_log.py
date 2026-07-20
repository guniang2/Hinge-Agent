import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class AuditLog(BaseModel):
    """Security and operation audit record."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    owner_id: str = "local-user"
    session_id: Optional[str] = None
    trace_id: Optional[str] = None
    action: str = ""
    resource_type: str = ""
    resource_id: Optional[str] = None
    status: str = "success"
    detail: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.now)
