"""Pydantic schemas for API request/response models."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


# ── Project ──

class ProjectCreate(BaseModel):
    title: str = "未命名小说"
    genre: str = ""
    genre_summary: Optional[str] = None
    protagonist_type: Optional[str] = None
    protagonist_info: Optional[str] = None
    core_conflict: Optional[str] = None
    protagonist_drive: Optional[str] = None
    worldview: Optional[str] = None
    perspective: Optional[str] = None
    tone: Optional[str] = None
    core_theme: Optional[str] = None
    target_audience: Optional[str] = None
    style_references: Optional[str] = None
    total_chapters: int = Field(default=15, ge=3, le=200)
    min_words_per_chapter: int = Field(default=3000, ge=1000, le=10000)


class ProjectUpdate(BaseModel):
    title: Optional[str] = None
    genre: Optional[str] = None
    genre_summary: Optional[str] = None
    protagonist_type: Optional[str] = None
    protagonist_info: Optional[str] = None
    core_conflict: Optional[str] = None
    protagonist_drive: Optional[str] = None
    worldview: Optional[str] = None
    perspective: Optional[str] = None
    tone: Optional[str] = None
    core_theme: Optional[str] = None
    target_audience: Optional[str] = None
    style_references: Optional[str] = None
    total_chapters: Optional[int] = Field(default=None, ge=3, le=200)
    min_words_per_chapter: Optional[int] = Field(default=None, ge=1000, le=10000)
    writing_mode: Optional[str] = None
    status: Optional[str] = None


class ProjectResponse(BaseModel):
    id: int
    title: str
    genre: str
    genre_summary: Optional[str] = None
    protagonist_type: Optional[str] = None
    protagonist_info: Optional[str] = None
    core_conflict: Optional[str] = None
    protagonist_drive: Optional[str] = None
    worldview: Optional[str] = None
    perspective: Optional[str] = None
    tone: Optional[str] = None
    core_theme: Optional[str] = None
    target_audience: Optional[str] = None
    style_references: Optional[str] = None
    total_chapters: int
    min_words_per_chapter: int
    writing_mode: str
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProjectListItem(BaseModel):
    id: int
    title: str
    genre: str
    status: str
    total_chapters: int
    completed_chapters: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Chapter ──

class ChapterResponse(BaseModel):
    id: int
    project_id: int
    number: int
    title: str
    content: Optional[str] = None
    status: str
    word_count: int
    min_words: Optional[int] = None
    retry_count: int
    hook_type: Optional[str] = None
    suspense_type: Optional[str] = None
    hook_preview: Optional[str] = None
    chapter_summary: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ChapterUpdate(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    min_words: Optional[int] = Field(default=None, ge=500, le=50000)


class ChapterGenerateRequest(BaseModel):
    """Request to generate/regenerate a chapter."""
    model: Optional[str] = None


# ── Character ──

class CharacterCreate(BaseModel):
    name: str
    role: str = "supporting"
    profile: dict = Field(default_factory=dict)
    notes: Optional[str] = None


class CharacterResponse(BaseModel):
    id: int
    project_id: int
    name: str
    role: str
    profile: dict
    notes: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Outline ──

class OutlineNodeCreate(BaseModel):
    chapter_number: int
    title: str = ""
    core_event: Optional[str] = None
    hook_type: Optional[str] = None
    suspense_type: Optional[str] = None
    characters_involved: Optional[list] = None
    notes: Optional[str] = None


class OutlineNodeResponse(BaseModel):
    id: int
    project_id: int
    chapter_number: int
    sort_order: int
    title: str
    core_event: Optional[str] = None
    hook_type: Optional[str] = None
    suspense_type: Optional[str] = None
    characters_involved: Optional[list] = None
    notes: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class OutlineReorderRequest(BaseModel):
    """List of chapter numbers in the new order."""
    order: list[int]


# ── AI Generation ──

class TitleGenerationRequest(BaseModel):
    genre: str
    genre_summary: str = ""
    protagonist_info: str = ""
    core_conflict: str = ""


class TitleGenerationResponse(BaseModel):
    titles: list[str]


# ── Preferences ──

class UserPreferences(BaseModel):
    favorite_genres: list[str] = Field(default_factory=list)
    preferred_protagonist: Optional[str] = None
    preferred_perspective: Optional[str] = None
    preferred_tone: Optional[str] = None
    typical_chapter_count: int = 15
    style_references: list[str] = Field(default_factory=list)
    dislikes: list[str] = Field(default_factory=list)


# ── Orchestration ──


class OrchestrationStartRequest(BaseModel):
    writing_mode: str = "serial"
    batch_size: int = 6


class OrchestrationStatusResponse(BaseModel):
    project_id: int
    phase: int
    run_status: str
    total_chapters: int
    completed_chapters: int
    current_chapter: Optional[int] = None
    current_chapter_title: Optional[str] = None
    current_action: Optional[str] = None
    notification: str = ""
    errors: list[str] = Field(default_factory=list)
    started_at: Optional[str] = None
