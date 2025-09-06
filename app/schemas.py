from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from .models import FileStatus, ItemStatus

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"

class UserOut(BaseModel):
    id: int
    username: str
    created_at: datetime
    class Config:
        from_attributes = True

class FileCreateResponse(BaseModel):
    file_id: int
    status: FileStatus
    task_id: Optional[str] = None

class FileStatusOut(BaseModel):
    file_id: int
    status: FileStatus
    processed_rows: int
    total_rows: int
    progress: int
    download_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime

class FileListItem(BaseModel):
    file_id: int
    platform: str
    filename: str
    status: FileStatus
    progress: int
    created_at: datetime
    updated_at: datetime

class UploadResponse(BaseModel):
    file: FileCreateResponse
