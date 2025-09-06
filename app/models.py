
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Enum, Boolean, Text, UniqueConstraint, Index
from sqlalchemy.orm import relationship, Mapped, mapped_column
from datetime import datetime
import enum
from .database import Base
from .utils import now_tehran
from sqlalchemy import Column, Integer, Boolean, DateTime
from sqlalchemy import Unicode, UnicodeText
from sqlalchemy import Boolean
from sqlalchemy import Column, Integer, String, Boolean, UnicodeText, UniqueConstraint, Index
from sqlalchemy.sql import expression as sa_expr
from sqlalchemy import Column, Integer, Boolean, DateTime
from sqlalchemy import Unicode, UnicodeText



class RoleEnum(str, enum.Enum):
    admin = "admin"
    analyst = "analyst"


class FileStatus(str, enum.Enum):
    queued = "QUEUED"
    importing = "IMPORTING"
    waiting = "WAITING"   
    processing = "PROCESSING"
    paused = "PAUSED"
    failed = "FAILED"
    done = "DONE"
    cancelled = "CANCELLED"


class ItemStatus(str, enum.Enum):
    pending = "PENDING"
    processing = "PROCESSING"
    tagged = "TAGGED"
    failed = "FAILED"
    skipped = "SKIPPED"


class ServiceName(str, enum.Enum):
    platform = "PLATFORM"
    amniati = "AMNIATI"
    hakemiati = "HAKEMIATI"



class User(Base):
    __tablename__ = "users"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_tehran)
    last_login: Mapped[datetime | None] = mapped_column(DateTime, default=now_tehran, nullable=True)
    create_date: Mapped[datetime] = mapped_column(DateTime, default=now_tehran, nullable=False)
    roles = relationship("UserRole", back_populates="user")
    sessions: Mapped[list["UserSession"]] = relationship(
        "UserSession",
        back_populates="user",
        cascade="all, delete-orphan"
    )




class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[RoleEnum] = mapped_column(Enum(RoleEnum), unique=True)
    create_date: Mapped[datetime] = mapped_column(DateTime, default=now_tehran, nullable=False)

class UserRole(Base):
    __tablename__ = "user_roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"))

    user = relationship("User", back_populates="roles")
    role = relationship("Role")




class File(Base):
    __tablename__ = "files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    platform: Mapped[str] = mapped_column(String(32))  # twitter / instagram
    original_filename: Mapped[str] = mapped_column(String(256))
    upload_path: Mapped[str] = mapped_column(String(512))
    output_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    processed_rows: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[FileStatus] = mapped_column(
        Enum(FileStatus), default=FileStatus.queued, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_tehran)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_tehran, onupdate=now_tehran
    )
    task_id: Mapped[str | None] = mapped_column(String(128), nullable=True)  # Celery task id
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    items = relationship(
        "FileItem",
        back_populates="file",
        cascade="all, delete-orphan"
    )



class Post(Base):
    __tablename__ = "posts"
    __table_args__ = (
        UniqueConstraint("platform", "text_hash", name="uq_posts_platform_texthash"),
        Index("idx_posts_platform_hash", "platform", "text_hash"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    platform = Column(String(20), index=True, nullable=False)
    text_hash = Column(String(64), index=True, nullable=False)
    text = Column(UnicodeText, nullable=False)

    # تگ‌ها
    mortabet = Column(Boolean, nullable=True)        # None/True/False
    roikard = Column(String(16), nullable=True)      # "مثبت/منفی/خنثی/نامشخص"
    amniati = Column(Boolean, nullable=True)         # None/True/False
    hakemiati = Column(Boolean, nullable=True)       # None/True/False
    create_date = Column(DateTime, nullable=False, default=now_tehran)
    # بیت (bit) با پیش‌فرض False
    fully_tagged = Column(Boolean, nullable=False, default=False, server_default=sa_expr.false())





class FileItem(Base):
    __tablename__ = "file_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    file_id: Mapped[int] = mapped_column(ForeignKey("files.id"), index=True)
    row_index: Mapped[int] = mapped_column(Integer)  # original row number
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id"))
    status: Mapped[ItemStatus] = mapped_column(Enum(ItemStatus), default=ItemStatus.pending)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)

    file = relationship("File", back_populates="items")
    post = relationship("Post")
    create_date: Mapped[datetime] = mapped_column(DateTime, default=now_tehran, nullable=False)
    __table_args__ = (
        UniqueConstraint("file_id", "row_index", name="uq_file_rowindex"),
    )


class ErrorLog(Base):
    __tablename__ = "error_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    when: Mapped[datetime] = mapped_column(DateTime, default=now_tehran)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("files.id"), nullable=True)
    file_item_id: Mapped[int | None] = mapped_column(ForeignKey("file_items.id"), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    service: Mapped[str | None] = mapped_column(String(32), nullable=True)
    message: Mapped[str] = mapped_column(Text)



class ServiceStatus(Base):
    __tablename__ = "service_status"

    id = Column(Integer, primary_key=True)
    service = Column(Unicode(50), unique=True, nullable=False, index=True)
    in_use = Column(Boolean, default=False, nullable=False)
    last_ok_at = Column(DateTime, nullable=True)
    last_error_at = Column(DateTime, nullable=True)
    last_error = Column(UnicodeText, nullable=True)


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    token: Mapped[str] = mapped_column(String(512), unique=True, index=True, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime, default=now_tehran, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, default=now_tehran, nullable=False)
    logged_out_at: Mapped[datetime | None] = mapped_column(DateTime, default=now_tehran, nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(256), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user: Mapped["User"] = relationship("User", back_populates="sessions")


