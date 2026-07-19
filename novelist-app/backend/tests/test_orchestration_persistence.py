import asyncio
from datetime import datetime

import pytest

from app.models.project import Chapter, ChapterStatus, Project
from app.services.skill_executor import (
    OrchestrationStatus,
    _orchestration_registry,
    persist_orchestration_status,
    restore_orchestration_registry,
)


def test_orchestration_status_survives_registry_loss(session_factory):
  async def scenario():
    async with session_factory() as db:
        project = Project(title="恢复测试", genre="悬疑")
        db.add(project)
        await db.flush()
        db.add(
            Chapter(
                project_id=project.id,
                number=1,
                title="中断章",
                status=ChapterStatus.in_progress,
            )
        )
        await db.commit()

        status = OrchestrationStatus(
            project_id=project.id,
            phase=3,
            run_status="running",
            total_chapters=10,
            completed_chapters=2,
            current_chapter=3,
            current_action="正在创作第3章...",
            started_at=datetime.now(),
        )
        await persist_orchestration_status(db, status)

        _orchestration_registry.clear()
        await restore_orchestration_registry(db)

        restored = _orchestration_registry[project.id]
        assert restored.run_status == "interrupted"
        assert restored.phase == 3
        assert restored.completed_chapters == 2
        assert "服务重启" in restored.errors[-1]

        chapter = await db.get(Chapter, 1)
        assert chapter is not None
        assert chapter.status == ChapterStatus.failed

  asyncio.run(scenario())


@pytest.fixture(autouse=True)
def clear_registry():
    _orchestration_registry.clear()
    yield
    _orchestration_registry.clear()
