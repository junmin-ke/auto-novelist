"""Tool handler implementations — bridges Claude tool calls to database operations.

Each tool defined in skill_system.py has a corresponding handler here.
Handlers are async and receive a database session + project_id context.
"""

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import GUIDES_DIR
from app.models.project import (
    Chapter,
    ChapterStatus,
    Character,
    CharacterRole,
    OutlineNode,
    Project,
    ProjectStatus,
)
from app.services.word_counter import count_chinese_chars

# ── Guide loading ──

GUIDE_FILES: dict[str, str] = {
    "chapter": "chapter-guide.md",
    "chapter-template": "chapter-template.md",
    "character": "character-guide.md",
    "character-template": "character-template.md",
    "content-expansion": "content-expansion-guide.md",
    "dialogue": "dialogue-guide.md",
    "hook-techniques": "hook-techniques-guide.md",
    "outline-template": "outline-template.md",
    "plot-structures": "plot-structures-guide.md",
    "title": "title-guide.md",
}


def load_guide_content(guide_names: list[str]) -> str:
    """Load guide markdown files by name. Returns concatenated content."""
    parts: list[str] = []
    for name in guide_names:
        filename = GUIDE_FILES.get(name)
        if not filename:
            parts.append(f"<!-- Guide '{name}' not found -->")
            continue
        filepath = GUIDES_DIR / filename
        if filepath.exists():
            content = filepath.read_text(encoding="utf-8")
            parts.append(f"## Guide: {name}\n\n{content}")
        else:
            parts.append(f"<!-- Guide file '{filename}' not found at {filepath} -->")
    return "\n\n---\n\n".join(parts)


# ── Tool dispatcher ──


async def dispatch_tool(
    db: AsyncSession,
    tool_name: str,
    tool_input: dict[str, Any],
) -> dict[str, Any]:
    """Dispatch a tool call to the appropriate handler.

    Returns a dict that will be serialized as the tool_result content.
    """
    handlers = {
        "get_project_config": _handle_get_project_config,
        "get_outline": _handle_get_outline,
        "get_characters": _handle_get_characters,
        "get_chapter_progress": _handle_get_chapter_progress,
        "get_previous_chapter": _handle_get_previous_chapter,
        "save_chapter": _handle_save_chapter,
        "update_chapter_status": _handle_update_chapter_status,
        "update_project_status": _handle_update_project_status,
        "check_word_count": _handle_check_word_count,
        "load_guide": _handle_load_guide,
        "save_outline": _handle_save_outline,
        "save_characters": _handle_save_characters,
    }

    handler = handlers.get(tool_name)
    if not handler:
        return {"error": f"Unknown tool: {tool_name}"}

    try:
        return await handler(db, tool_input)
    except Exception as e:
        return {"error": f"Tool '{tool_name}' failed: {str(e)}"}


# ── Individual handlers ──


async def _handle_get_project_config(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    project = await db.get(Project, inp["project_id"])
    if not project:
        return {"error": f"Project {inp['project_id']} not found"}

    return {
        "id": project.id,
        "title": project.title,
        "genre": project.genre,
        "genre_summary": project.genre_summary,
        "protagonist_type": project.protagonist_type,
        "protagonist_info": project.protagonist_info,
        "core_conflict": project.core_conflict,
        "protagonist_drive": project.protagonist_drive,
        "worldview": project.worldview,
        "perspective": project.perspective,
        "tone": project.tone,
        "core_theme": project.core_theme,
        "target_audience": project.target_audience,
        "style_references": project.style_references,
        "total_chapters": project.total_chapters,
        "min_words_per_chapter": project.min_words_per_chapter,
        "writing_mode": project.writing_mode.value if project.writing_mode else "serial",
        "status": project.status.value if project.status else "setup",
        "preferences_snapshot": project.preferences_snapshot,
    }


async def _handle_get_outline(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    project_id = inp["project_id"]
    chapter_number = inp.get("chapter_number")

    if chapter_number is not None:
        result = await db.execute(
            select(OutlineNode).where(
                OutlineNode.project_id == project_id,
                OutlineNode.chapter_number == chapter_number,
            )
        )
        node = result.scalar_one_or_none()
        if not node:
            return {"error": f"Outline node for chapter {chapter_number} not found"}
        return {
            "nodes": [
                {
                    "chapter_number": node.chapter_number,
                    "title": node.title,
                    "core_event": node.core_event,
                    "hook_type": node.hook_type,
                    "suspense_type": node.suspense_type,
                    "characters_involved": node.characters_involved or [],
                    "notes": node.notes,
                }
            ]
        }

    result = await db.execute(
        select(OutlineNode)
        .where(OutlineNode.project_id == project_id)
        .order_by(OutlineNode.chapter_number)
    )
    nodes = result.scalars().all()
    return {
        "nodes": [
            {
                "chapter_number": n.chapter_number,
                "title": n.title,
                "core_event": n.core_event,
                "hook_type": n.hook_type,
                "suspense_type": n.suspense_type,
                "characters_involved": n.characters_involved or [],
                "notes": n.notes,
            }
            for n in nodes
        ]
    }


async def _handle_get_characters(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    result = await db.execute(
        select(Character).where(Character.project_id == inp["project_id"])
    )
    characters = result.scalars().all()
    return {
        "characters": [
            {
                "name": c.name,
                "role": c.role.value if c.role else "supporting",
                "profile": c.profile or {},
                "notes": c.notes or "",
            }
            for c in characters
        ],
        "count": len(characters),
    }


async def _handle_get_chapter_progress(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    result = await db.execute(
        select(Chapter)
        .where(Chapter.project_id == inp["project_id"])
        .order_by(Chapter.number)
    )
    chapters = result.scalars().all()

    if not chapters:
        return {"chapters": [], "summary": {"total": 0, "completed": 0, "pending": 0}}

    status_counts = {"completed": 0, "in_progress": 0, "pending": 0, "failed": 0}
    chapter_list = []
    for ch in chapters:
        st = ch.status.value if ch.status else "pending"
        status_counts[st] = status_counts.get(st, 0) + 1
        chapter_list.append({
            "number": ch.number,
            "title": ch.title,
            "status": st,
            "word_count": ch.word_count or 0,
            "retry_count": ch.retry_count or 0,
            "has_content": bool(ch.content),
        })

    # Find next chapter to write
    next_chapter = None
    for ch in chapter_list:
        if ch["status"] in ("in_progress", "failed"):
            next_chapter = ch["number"]
            break
    if next_chapter is None:
        for ch in chapter_list:
            if ch["status"] == "pending":
                next_chapter = ch["number"]
                break

    return {
        "chapters": chapter_list,
        "summary": {
            "total": len(chapters),
            "completed": status_counts["completed"],
            "in_progress": status_counts["in_progress"],
            "pending": status_counts["pending"],
            "failed": status_counts["failed"],
        },
        "next_chapter": next_chapter,
    }


async def _handle_get_previous_chapter(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    project_id = inp["project_id"]
    chapter_number = inp["chapter_number"]
    prev_number = chapter_number - 1

    if prev_number < 1:
        return {"info": "这是第一章，没有上一章", "has_previous": False}

    result = await db.execute(
        select(Chapter).where(
            Chapter.project_id == project_id,
            Chapter.number == prev_number,
        )
    )
    prev = result.scalar_one_or_none()

    if not prev:
        return {"info": f"第{prev_number}章不存在", "has_previous": False}

    return {
        "has_previous": True,
        "number": prev.number,
        "title": prev.title,
        "word_count": prev.word_count or 0,
        "chapter_summary": prev.chapter_summary or "",
        "hook_preview": prev.hook_preview or "",
        # First 500 chars for quick context
        "content_preview": prev.content[:500] if prev.content else "",
    }


async def _handle_save_chapter(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    project_id = inp["project_id"]
    chapter_number = inp["chapter_number"]

    # Look up existing chapter
    result = await db.execute(
        select(Chapter).where(
            Chapter.project_id == project_id,
            Chapter.number == chapter_number,
        )
    )
    chapter = result.scalar_one_or_none()

    # Calculate word count
    content = inp.get("content", "")
    word_count = count_chinese_chars(content)

    if chapter:
        chapter.title = inp.get("title", chapter.title)
        chapter.content = content
        chapter.word_count = word_count
        chapter.status = ChapterStatus.completed
        chapter.chapter_summary = inp.get("chapter_summary", chapter.chapter_summary)
        chapter.hook_type = inp.get("hook_type", chapter.hook_type)
        chapter.hook_preview = inp.get("hook_preview", chapter.hook_preview)
    else:
        chapter = Chapter(
            project_id=project_id,
            number=chapter_number,
            title=inp.get("title", f"第{chapter_number}章"),
            content=content,
            status=ChapterStatus.completed,
            word_count=word_count,
            chapter_summary=inp.get("chapter_summary", ""),
            hook_type=inp.get("hook_type", ""),
            hook_preview=inp.get("hook_preview", ""),
        )
        db.add(chapter)

    await db.commit()
    await db.refresh(chapter)

    return {
        "saved": True,
        "chapter_number": chapter_number,
        "title": chapter.title,
        "word_count": word_count,
        "status": "completed",
    }


async def _handle_update_chapter_status(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    project_id = inp["project_id"]
    chapter_number = inp["chapter_number"]
    new_status = inp["status"]

    try:
        status_enum = ChapterStatus(new_status)
    except ValueError:
        return {"error": f"Invalid status: {new_status}"}

    result = await db.execute(
        select(Chapter).where(
            Chapter.project_id == project_id,
            Chapter.number == chapter_number,
        )
    )
    chapter = result.scalar_one_or_none()

    if not chapter:
        return {"error": f"Chapter {chapter_number} not found"}

    chapter.status = status_enum
    if new_status == "failed":
        chapter.retry_count = (chapter.retry_count or 0) + 1
    await db.commit()

    return {
        "updated": True,
        "chapter_number": chapter_number,
        "status": new_status,
        "retry_count": chapter.retry_count,
    }


async def _handle_update_project_status(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    project = await db.get(Project, inp["project_id"])
    if not project:
        return {"error": f"Project {inp['project_id']} not found"}

    new_status = inp["status"]
    try:
        status_enum = ProjectStatus(new_status)
    except ValueError:
        return {"error": f"Invalid project status: {new_status}"}

    project.status = status_enum
    await db.commit()

    return {"updated": True, "project_id": project.id, "status": new_status}


async def _handle_check_word_count(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    content = inp.get("content", "")
    min_words = inp.get("min_words", 3000)

    count = count_chinese_chars(content)
    passed = count >= min_words

    return {
        "count": count,
        "min_required": min_words,
        "passed": passed,
        "status": "pass" if passed else "fail",
        "delta": count - min_words,
    }


async def _handle_load_guide(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    guide_names = inp.get("guide_names", [])
    content = load_guide_content(guide_names)
    char_count = len(content)
    return {
        "guides_loaded": guide_names,
        "content": content,
        "total_chars": char_count,
        "note": "以上是写作指南的完整内容。请严格遵循指南中的规则进行创作。",
    }


async def _handle_save_outline(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    project_id = inp["project_id"]
    nodes_data = inp.get("nodes", [])

    # Delete existing outline nodes for this project
    existing = await db.execute(
        select(OutlineNode).where(OutlineNode.project_id == project_id)
    )
    for node in existing.scalars().all():
        await db.delete(node)

    created = []
    for i, nd in enumerate(nodes_data):
        node = OutlineNode(
            project_id=project_id,
            chapter_number=nd["chapter_number"],
            sort_order=i,
            title=nd.get("title", f"第{nd['chapter_number']}章"),
            core_event=nd.get("core_event", ""),
            hook_type=nd.get("hook_type", ""),
            suspense_type=nd.get("suspense_type", ""),
            characters_involved=nd.get("characters_involved", []),
            notes=nd.get("notes", ""),
        )
        db.add(node)
        created.append(node)

    # Also create/update placeholder Chapter rows
    for nd in nodes_data:
        result = await db.execute(
            select(Chapter).where(
                Chapter.project_id == project_id,
                Chapter.number == nd["chapter_number"],
            )
        )
        chapter = result.scalar_one_or_none()
        if not chapter:
            chapter = Chapter(
                project_id=project_id,
                number=nd["chapter_number"],
                title=nd.get("title", f"第{nd['chapter_number']}章"),
                status=ChapterStatus.pending,
            )
            db.add(chapter)
        else:
            chapter.title = nd.get("title", chapter.title)

    await db.commit()
    return {
        "saved": True,
        "outline_nodes": len(created),
        "chapters_created": len(nodes_data),
    }


async def _handle_save_characters(
    db: AsyncSession, inp: dict[str, Any]
) -> dict[str, Any]:
    project_id = inp["project_id"]
    chars_data = inp.get("characters", [])

    # Delete existing characters
    existing = await db.execute(
        select(Character).where(Character.project_id == project_id)
    )
    for c in existing.scalars().all():
        await db.delete(c)

    created = []
    for cd in chars_data:
        role_str = cd.get("role", "supporting")
        try:
            role = CharacterRole(role_str)
        except ValueError:
            role = CharacterRole.supporting

        char = Character(
            project_id=project_id,
            name=cd["name"],
            role=role,
            profile=cd.get("profile", {}),
            notes=cd.get("notes", ""),
        )
        db.add(char)
        created.append(char)

    await db.commit()
    return {
        "saved": True,
        "characters_created": len(created),
    }
