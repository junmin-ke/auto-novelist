"""Router for chapter operations."""

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.database import get_db
from app.models.project import Chapter, ChapterStatus, Project
from app.schemas import (
    ChapterGenerateRequest,
    ChapterResponse,
    ChapterUpdate,
)
from app.services.llm_client import generate_text_stream
from app.services.prompt_builder import build_chapter_writing_prompt
from app.services.word_counter import check_chapter_wordcount

router = APIRouter(prefix="/api/projects/{project_id}/chapters", tags=["chapters"])


@router.get("", response_model=list[ChapterResponse])
async def list_chapters(project_id: int, db: AsyncSession = Depends(get_db)):
    """List all chapters for a project, ordered by chapter number."""
    result = await db.execute(
        select(Chapter)
        .where(Chapter.project_id == project_id)
        .order_by(Chapter.number)
    )
    return result.scalars().all()


@router.get("/{chapter_number}", response_model=ChapterResponse)
async def get_chapter(
    project_id: int, chapter_number: int, db: AsyncSession = Depends(get_db)
):
    """Get a specific chapter."""
    result = await db.execute(
        select(Chapter).where(
            Chapter.project_id == project_id,
            Chapter.number == chapter_number,
        )
    )
    chapter = result.scalar_one_or_none()
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")
    return chapter


@router.put("/{chapter_number}", response_model=ChapterResponse)
async def update_chapter(
    project_id: int,
    chapter_number: int,
    data: ChapterUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Manually update chapter content or title."""
    result = await db.execute(
        select(Chapter).where(
            Chapter.project_id == project_id,
            Chapter.number == chapter_number,
        )
    )
    chapter = result.scalar_one_or_none()
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")

    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(chapter, key, value)

    await db.commit()
    await db.refresh(chapter)
    return chapter


@router.post("/{chapter_number}/generate")
async def generate_chapter(
    project_id: int,
    chapter_number: int,
    req: ChapterGenerateRequest = ChapterGenerateRequest(),
    db: AsyncSession = Depends(get_db),
):
    """Generate a chapter via Claude API with SSE streaming."""
    # Load project and chapter
    proj_result = await db.execute(select(Project).where(Project.id == project_id))
    project = proj_result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    chap_result = await db.execute(
        select(Chapter).where(
            Chapter.project_id == project_id,
            Chapter.number == chapter_number,
        )
    )
    chapter = chap_result.scalar_one_or_none()
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")

    # Load previous chapter for context
    prev_chapter = None
    if chapter_number > 1:
        prev_result = await db.execute(
            select(Chapter).where(
                Chapter.project_id == project_id,
                Chapter.number == chapter_number - 1,
            )
        )
        prev_chapter = prev_result.scalar_one_or_none()

    # Load outline for this chapter
    from app.models.project import OutlineNode
    outline_result = await db.execute(
        select(OutlineNode).where(
            OutlineNode.project_id == project_id,
            OutlineNode.chapter_number == chapter_number,
        )
    )
    outline_node = outline_result.scalar_one_or_none()

    # Load characters for this chapter
    from app.models.project import Character
    char_result = await db.execute(
        select(Character).where(Character.project_id == project_id)
    )
    characters = char_result.scalars().all()

    # Mark chapter as in_progress
    chapter.status = ChapterStatus.in_progress
    await db.commit()

    # Per-chapter word count override
    target_words = chapter.min_words or project.min_words_per_chapter

    # Build system prompt
    system_prompt = build_chapter_writing_prompt(
        genre=project.genre,
        tone=project.tone or "",
        perspective=project.perspective or "",
        style_references=project.style_references or "",
        min_words=target_words,
    )

    # Build user message with all context
    context_parts = [
        f"请创作小说《{project.title}》的第{chapter_number}章。",
        "",
    ]

    if chapter.title:
        context_parts.append(f"## 本章标题\n{chapter.title}")
        context_parts.append("")

    # Novel metadata
    context_parts.append(f"## 小说信息")
    context_parts.append(f"- 题材：{project.genre}")
    if project.genre_summary:
        context_parts.append(f"- 创意概要：{project.genre_summary}")
    if project.core_conflict:
        context_parts.append(f"- 核心冲突：{project.core_conflict}")
    if project.protagonist_drive:
        context_parts.append(f"- 主角驱动力：{project.protagonist_drive}")
    if project.core_theme:
        context_parts.append(f"- 核心主题：{project.core_theme}")
    context_parts.append("")

    # Characters
    if characters:
        context_parts.append("## 人物档案")
        for c in characters:
            profile_str = json.dumps(c.profile, ensure_ascii=False, indent=2)
            context_parts.append(f"### {c.name}（{c.role.value}）")
            context_parts.append(profile_str)
            if c.notes:
                context_parts.append(f"备注：{c.notes}")
            context_parts.append("")

    # Outline
    if outline_node:
        context_parts.append("## 本章大纲")
        if outline_node.core_event:
            context_parts.append(f"- 核心事件：{outline_node.core_event}")
        if outline_node.hook_type:
            context_parts.append(f"- 开篇钩子类型：{outline_node.hook_type}")
        if outline_node.suspense_type:
            context_parts.append(f"- 结尾悬念类型：{outline_node.suspense_type}")
        if outline_node.notes:
            context_parts.append(f"- 备注：{outline_node.notes}")
        context_parts.append("")

    # Previous chapter summary
    if prev_chapter and prev_chapter.content:
        context_parts.append("## 上一章摘要")
        preview = prev_chapter.content[:500] + "..." if len(prev_chapter.content) > 500 else prev_chapter.content
        context_parts.append(preview)
        if prev_chapter.hook_preview:
            context_parts.append(f"\n上一章结尾悬念：{prev_chapter.hook_preview}")
        context_parts.append("")

    user_message = "\n".join(context_parts)

    async def event_generator():
        full_content = ""

        try:
            async for chunk in generate_text_stream(
                system_prompt=system_prompt,
                user_message=user_message,
                model=req.model,
                max_tokens=8192,
            ):
                full_content += chunk
                yield {"event": "chunk", "data": chunk}

            # Finalize: save content, update word count
            chapter.content = full_content

            # Check word count
            result = check_chapter_wordcount(full_content, target_words)
            chapter.word_count = result["count"]
            chapter.status = ChapterStatus.completed

            # Extract hook preview (last 100 chars)
            if len(full_content) > 100:
                chapter.hook_preview = full_content[-100:]

            await db.commit()

            # Send completion event with stats
            yield {
                "event": "done",
                "data": json.dumps(
                    {
                        "word_count": result["count"],
                        "passed": result["passed"],
                        "status": "completed",
                    },
                    ensure_ascii=False,
                ),
            }

        except Exception as e:
            chapter.status = ChapterStatus.failed
            await db.commit()
            yield {
                "event": "error",
                "data": json.dumps({"error": str(e)}, ensure_ascii=False),
            }

    return EventSourceResponse(event_generator())


@router.post("/{chapter_number}/regenerate")
async def regenerate_chapter(
    project_id: int,
    chapter_number: int,
    req: ChapterGenerateRequest = ChapterGenerateRequest(),
    db: AsyncSession = Depends(get_db),
):
    """Regenerate a chapter — same as generate but increments retry_count."""
    chap_result = await db.execute(
        select(Chapter).where(
            Chapter.project_id == project_id,
            Chapter.number == chapter_number,
        )
    )
    chapter = chap_result.scalar_one_or_none()
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")

    chapter.retry_count += 1
    await db.commit()

    # Reuse the generate endpoint logic
    return await generate_chapter(project_id, chapter_number, req, db)


@router.post("/{chapter_number}/validate")
async def validate_chapter(
    project_id: int,
    chapter_number: int,
    db: AsyncSession = Depends(get_db),
):
    """Validate a chapter's word count."""
    chap_result = await db.execute(
        select(Chapter).where(
            Chapter.project_id == project_id,
            Chapter.number == chapter_number,
        )
    )
    chapter = chap_result.scalar_one_or_none()
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")

    proj_result = await db.execute(select(Project).where(Project.id == project_id))
    project = proj_result.scalar_one_or_none()

    target_words = chapter.min_words or project.min_words_per_chapter
    if not chapter.content:
        return {"count": 0, "min_required": target_words, "passed": False, "status": "fail"}

    result = check_chapter_wordcount(chapter.content, target_words)
    chapter.word_count = result["count"]
    await db.commit()

    return result
