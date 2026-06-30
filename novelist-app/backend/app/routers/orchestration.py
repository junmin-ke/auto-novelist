"""Router for orchestrated novel writing — start / status / stream / cancel."""

import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.database import async_session, get_db
from app.models.project import Project
from app.services.skill_executor import (
    OrchestrationStatus,
    _orchestration_registry,
    get_orchestration_status,
    launch_orchestration,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["orchestration"])


# ── Schemas ──


class OrchestrationStartRequest(BaseModel):
    writing_mode: str = "serial"
    batch_size: int = 6


class OrchestrationStatusResponse(BaseModel):
    project_id: int
    phase: int
    run_status: str
    total_chapters: int
    completed_chapters: int
    current_chapter: int | None = None
    current_chapter_title: str | None = None
    current_action: str | None = None
    notification: str = ""
    errors: list[str] = []
    started_at: str | None = None


# ── Endpoints ──


@router.post("/projects/{project_id}/orchestrate/start")
async def start_orchestration(
    project_id: int,
    data: OrchestrationStartRequest = OrchestrationStartRequest(),
    db: AsyncSession = Depends(get_db),
):
    """Start the orchestrated writing workflow in the background.

    Returns immediately. Use /stream for real-time progress
    or /status for polling.
    """
    # Verify project exists
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Check if already running
    existing = _orchestration_registry.get(project_id)
    if existing and existing.run_status == "running":
        raise HTTPException(
            status_code=409,
            detail=f"Project {project_id} orchestration is already running",
        )

    # Initialize status tracker
    status = OrchestrationStatus(project_id=project_id, run_status="starting")
    _orchestration_registry[project_id] = status

    # Launch in background
    asyncio.create_task(
        _run_orchestration_task(project_id, data.writing_mode, data.batch_size)
    )

    return {
        "status": "started",
        "project_id": project_id,
        "message": f"编排已启动。通过 GET /api/projects/{project_id}/orchestrate/stream 查看实时进度。",
    }


@router.get(
    "/projects/{project_id}/orchestrate/status",
    response_model=OrchestrationStatusResponse,
)
async def get_orchestration_status_endpoint(project_id: int):
    """Get the current orchestration status for a project."""
    status = get_orchestration_status(project_id)
    if not status:
        return OrchestrationStatusResponse(
            project_id=project_id,
            phase=0,
            run_status="idle",
            total_chapters=0,
            completed_chapters=0,
        )

    return OrchestrationStatusResponse(
        project_id=status.project_id,
        phase=status.phase,
        run_status=status.run_status,
        total_chapters=status.total_chapters,
        completed_chapters=status.completed_chapters,
        current_chapter=status.current_chapter,
        current_chapter_title=status.current_chapter_title,
        current_action=status.current_action,
        notification=status.notification,
        errors=status.errors,
        started_at=status.started_at.isoformat() if status.started_at else None,
    )


@router.get("/projects/{project_id}/orchestrate/stream")
async def stream_orchestration(project_id: int):
    """SSE stream of orchestration progress events.

    Events:
        planning_started, planning_complete,
        writing_started, chapter_started, chapter_completed,
        chapter_failed, validation_started, validation_complete,
        done
    """
    status = _orchestration_registry.get(project_id)
    if not status:
        # Create a dummy status for idle project
        status = OrchestrationStatus(project_id=project_id, run_status="idle")
        _orchestration_registry[project_id] = status

    async def event_generator():
        # If already completed, send done immediately
        if status.run_status == "completed":
            yield {
                "event": "done",
                "data": json.dumps(
                    {"message": "编排已结束", "status": "completed"}, ensure_ascii=False
                ),
            }
            return

        if status.run_status == "idle":
            yield {
                "event": "idle",
                "data": json.dumps(
                    {"message": "等待启动...", "status": "idle"}, ensure_ascii=False
                ),
            }
            # Continue waiting for events

        # Stream events as they come
        try:
            while True:
                try:
                    # Wait up to 30s for next event
                    event = await asyncio.wait_for(status.event_queue.get(), timeout=30.0)
                    event_type = event.pop("event", "message")
                    yield {
                        "event": event_type,
                        "data": json.dumps(event, ensure_ascii=False, default=str),
                    }

                    if event_type == "done":
                        break

                except asyncio.TimeoutError:
                    # Send heartbeat
                    yield {
                        "event": "heartbeat",
                        "data": json.dumps({"status": status.run_status}),
                    }

        except asyncio.CancelledError:
            pass

    return EventSourceResponse(event_generator())


@router.post("/projects/{project_id}/orchestrate/cancel")
async def cancel_orchestration(project_id: int):
    """Request cancellation of an in-progress orchestration."""
    status = _orchestration_registry.get(project_id)
    if not status:
        raise HTTPException(status_code=404, detail="No orchestration found")

    if status.run_status not in ("running", "starting"):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot cancel: orchestration status is '{status.run_status}'",
        )

    status.cancel_requested = True
    return {"status": "cancelling", "project_id": project_id}


async def _run_orchestration_task(
    project_id: int, writing_mode: str, batch_size: int
) -> None:
    """Background task wrapper for launch_orchestration."""
    try:
        await launch_orchestration(async_session, project_id, writing_mode)
    except Exception as e:
        logger.error(f"Orchestration task failed for project {project_id}: {e}")
        status = _orchestration_registry.get(project_id)
        if status:
            status.run_status = "error"
            status.errors.append(str(e))
