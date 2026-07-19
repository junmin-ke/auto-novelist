"""SQLAlchemy models for projects, chapters, characters, and outlines."""

import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class ProjectStatus(str, enum.Enum):
    setup = "setup"
    planning = "planning"
    in_progress = "in_progress"
    validating = "validating"
    completed = "completed"


class WritingMode(str, enum.Enum):
    serial = "serial"
    parallel = "parallel"
    agent_teams = "agent_teams"


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False, default="未命名小说")
    genre: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    genre_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    protagonist_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    protagonist_info: Mapped[str | None] = mapped_column(Text, nullable=True)
    core_conflict: Mapped[str | None] = mapped_column(String(256), nullable=True)
    protagonist_drive: Mapped[str | None] = mapped_column(String(256), nullable=True)
    worldview: Mapped[str | None] = mapped_column(Text, nullable=True)
    perspective: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tone: Mapped[str | None] = mapped_column(String(128), nullable=True)
    core_theme: Mapped[str | None] = mapped_column(String(256), nullable=True)
    target_audience: Mapped[str | None] = mapped_column(String(64), nullable=True)
    style_references: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_chapters: Mapped[int] = mapped_column(Integer, default=15)
    min_words_per_chapter: Mapped[int] = mapped_column(Integer, default=3000)
    writing_mode: Mapped[WritingMode] = mapped_column(
        Enum(WritingMode), default=WritingMode.serial
    )
    status: Mapped[ProjectStatus] = mapped_column(
        Enum(ProjectStatus), default=ProjectStatus.setup
    )
    preferences_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    chapters: Mapped[list["Chapter"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="Chapter.number"
    )
    characters: Mapped[list["Character"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    outline_nodes: Mapped[list["OutlineNode"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="OutlineNode.chapter_number"
    )


class ChapterStatus(str, enum.Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    failed = "failed"


class Chapter(Base):
    __tablename__ = "chapters"
    __table_args__ = (
        UniqueConstraint("project_id", "number", name="uq_chapters_project_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ChapterStatus] = mapped_column(
        Enum(ChapterStatus), default=ChapterStatus.pending
    )
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    min_words: Mapped[int | None] = mapped_column(Integer, nullable=True)  # per-chapter override
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    hook_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    suspense_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    hook_preview: Mapped[str | None] = mapped_column(Text, nullable=True)  # ending cliffhanger
    chapter_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="chapters")


class CharacterRole(str, enum.Enum):
    protagonist = "protagonist"
    antagonist = "antagonist"
    supporting = "supporting"


class Character(Base):
    __tablename__ = "characters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[CharacterRole] = mapped_column(Enum(CharacterRole), default=CharacterRole.supporting)
    profile: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="characters")


class OutlineNode(Base):
    __tablename__ = "outline_nodes"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "chapter_number",
            name="uq_outline_nodes_project_chapter_number",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    chapter_number: Mapped[int] = mapped_column(Integer, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    title: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    core_event: Mapped[str | None] = mapped_column(Text, nullable=True)
    hook_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    suspense_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    characters_involved: Mapped[list | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="outline_nodes")


class OrchestrationRun(Base):
    """Durable snapshot of the latest orchestration run for a project."""

    __tablename__ = "orchestration_runs"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    phase: Mapped[int] = mapped_column(Integer, default=2)
    run_status: Mapped[str] = mapped_column(String(32), default="idle", index=True)
    total_chapters: Mapped[int] = mapped_column(Integer, default=0)
    completed_chapters: Mapped[int] = mapped_column(Integer, default=0)
    current_chapter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_chapter_title: Mapped[str | None] = mapped_column(String(256), nullable=True)
    current_action: Mapped[str | None] = mapped_column(String(256), nullable=True)
    notification: Mapped[str] = mapped_column(Text, default="")
    errors: Mapped[list] = mapped_column(JSON, default=list)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
