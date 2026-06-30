"""Router for AI-assisted features — outline, character, title generation."""

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.database import get_db
from app.models.project import (
    Character,
    CharacterRole,
    Chapter,
    ChapterStatus,
    OutlineNode,
    Project,
    ProjectStatus,
)
from app.schemas import (
    CharacterCreate,
    CharacterResponse,
    OutlineNodeCreate,
    OutlineNodeResponse,
    OutlineReorderRequest,
    TitleGenerationRequest,
    TitleGenerationResponse,
)
from app.services.llm_client import generate_json, generate_text_stream
from app.services.prompt_builder import (
    build_character_generation_prompt,
    build_chapter_writing_prompt,
    build_outline_generation_prompt,
    build_title_generation_prompt,
)

router = APIRouter(prefix="/api", tags=["ai"])


# ── Characters ──

@router.get(
    "/projects/{project_id}/characters", response_model=list[CharacterResponse]
)
async def list_characters(project_id: int, db: AsyncSession = Depends(get_db)):
    """List all characters for a project."""
    result = await db.execute(
        select(Character).where(Character.project_id == project_id)
    )
    return result.scalars().all()


@router.post("/projects/{project_id}/characters", response_model=CharacterResponse, status_code=201)
async def create_character(
    project_id: int, data: CharacterCreate, db: AsyncSession = Depends(get_db)
):
    """Add a character to a project."""
    char = Character(project_id=project_id, **data.model_dump())
    db.add(char)
    await db.commit()
    await db.refresh(char)
    return char


@router.post("/projects/{project_id}/characters/generate")
async def generate_characters(
    project_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Auto-generate characters using Claude API."""
    proj_result = await db.execute(select(Project).where(Project.id == project_id))
    project = proj_result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    system_prompt = build_character_generation_prompt(
        project.genre,
        project.protagonist_info or "",
    )

    user_msg = f"为《{project.title}》（{project.genre}）生成主要人物。主角冲突：{project.core_conflict or '未指定'}。"

    result = await generate_json(system_prompt, user_msg, max_tokens=4096)

    # result should be a list of character objects
    characters = result if isinstance(result, list) else result.get("characters", [])

    # Map Chinese role names to enum values
    ROLE_MAP = {
        "主角": "protagonist",
        "主人公": "protagonist",
        "protagonist": "protagonist",
        "反派": "antagonist",
        "antagonist": "antagonist",
        "配角": "supporting",
        "supporting": "supporting",
        "主要人物": "protagonist",
        "主要角色": "protagonist",
    }

    created = []
    for c_data in characters:
        role_raw = c_data.get("role", "supporting")
        role_str = ROLE_MAP.get(role_raw, "supporting")
        try:
            role = CharacterRole(role_str)
        except ValueError:
            role = CharacterRole.supporting

        char = Character(
            project_id=project_id,
            name=c_data.get("name", "未命名"),
            role=role,
            profile=c_data.get("profile", {}),
            notes=c_data.get("notes", ""),
        )
        db.add(char)
        created.append(char)

    await db.commit()
    for c in created:
        await db.refresh(c)

    return created


# ── Outline ──

@router.get(
    "/projects/{project_id}/outline", response_model=list[OutlineNodeResponse]
)
async def list_outline(project_id: int, db: AsyncSession = Depends(get_db)):
    """List outline nodes for a project."""
    result = await db.execute(
        select(OutlineNode)
        .where(OutlineNode.project_id == project_id)
        .order_by(OutlineNode.sort_order)
    )
    return result.scalars().all()


@router.post("/projects/{project_id}/outline/generate")
async def generate_outline(project_id: int, db: AsyncSession = Depends(get_db)):
    """Generate an outline using LLM API."""
    proj_result = await db.execute(select(Project).where(Project.id == project_id))
    project = proj_result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Delete existing outline nodes to avoid duplicates
    existing = await db.execute(
        select(OutlineNode).where(OutlineNode.project_id == project_id)
    )
    for node in existing.scalars().all():
        await db.delete(node)
    await db.flush()

    system_prompt = build_outline_generation_prompt(
        project.genre, project.total_chapters
    )

    context = f"小说：《{project.title}》\n题材：{project.genre}\n"
    if project.genre_summary:
        context += f"创意概要：{project.genre_summary}\n"
    if project.core_conflict:
        context += f"核心冲突：{project.core_conflict}\n"

    result = await generate_json(system_prompt, context, max_tokens=8192)

    nodes = result if isinstance(result, list) else result.get("outline", result.get("chapters", []))

    created = []
    for i, node_data in enumerate(nodes):
        node = OutlineNode(
            project_id=project_id,
            chapter_number=node_data.get("chapter_number", i + 1),
            sort_order=i,
            title=node_data.get("title", f"第{i+1}章"),
            core_event=node_data.get("core_event", ""),
            hook_type=node_data.get("hook_type", ""),
            suspense_type=node_data.get("suspense_type", ""),
            characters_involved=node_data.get("characters_involved", []),
            notes=node_data.get("notes", ""),
        )
        db.add(node)
        created.append(node)

    await db.commit()
    for n in created:
        await db.refresh(n)

    # Also create placeholder chapters
    for node in created:
        existing = await db.execute(
            select(Chapter).where(
                Chapter.project_id == project_id,
                Chapter.number == node.chapter_number,
            )
        )
        if not existing.scalar_one_or_none():
            chapter = Chapter(
                project_id=project_id,
                number=node.chapter_number,
                title=node.title,
                status=ChapterStatus.pending,
            )
            db.add(chapter)

    project.status = ProjectStatus.planning
    await db.commit()

    return created


@router.put("/projects/{project_id}/outline/reorder")
async def reorder_outline(
    project_id: int,
    data: OutlineReorderRequest,
    db: AsyncSession = Depends(get_db),
):
    """Reorder outline nodes (drag-and-drop)."""
    result = await db.execute(
        select(OutlineNode).where(OutlineNode.project_id == project_id)
    )
    nodes = {n.chapter_number: n for n in result.scalars().all()}

    for new_index, chapter_number in enumerate(data.order):
        if chapter_number in nodes:
            nodes[chapter_number].sort_order = new_index

    await db.commit()
    return {"ok": True}


# ── Title Generation ──

@router.post("/ai/generate-title", response_model=TitleGenerationResponse)
async def generate_titles(data: TitleGenerationRequest):
    """Generate candidate titles."""
    system_prompt = build_title_generation_prompt(data.genre, data.genre_summary)

    user_msg = f"为一部{data.genre}题材的小说生成书名。"
    if data.protagonist_info:
        user_msg += f"\n主角信息：{data.protagonist_info}"
    if data.core_conflict:
        user_msg += f"\n核心冲突：{data.core_conflict}"

    result = await generate_json(system_prompt, user_msg, max_tokens=2048)

    titles = []
    if isinstance(result, list):
        titles = [t.get("title", str(t)) if isinstance(t, dict) else str(t) for t in result]
    elif isinstance(result, dict):
        titles = result.get("titles", [])

    return TitleGenerationResponse(titles=titles)


# ── Content Polish / Expand ──

@router.post("/projects/{project_id}/chapters/{chapter_number}/polish")
async def polish_chapter(
    project_id: int,
    chapter_number: int,
    db: AsyncSession = Depends(get_db),
):
    """Polish a chapter to remove AI traces (streaming)."""
    chap_result = await db.execute(
        select(Chapter).where(
            Chapter.project_id == project_id,
            Chapter.number == chapter_number,
        )
    )
    chapter = chap_result.scalar_one_or_none()
    if not chapter or not chapter.content:
        raise HTTPException(status_code=404, detail="Chapter not found or empty")

    system_prompt = """你是一位资深中文小说编辑。请对以下章节进行深度润色，去除AI痕迹：

1. 减少"的"字密度（目标：低于4%）
2. 打破四字格惯性
3. 增加口语化对白
4. 变化句式节奏（长短句交错）
5. 具象化细节（用具体描写替代抽象概括）
6. 保持原意不变，只润色语言

直接输出润色后的完整章节内容。"""

    async def event_generator():
        full_content = ""
        async for chunk in generate_text_stream(
            system_prompt=system_prompt,
            user_message=f"请润色以下章节：\n\n{chapter.content}",
            max_tokens=8192,
        ):
            full_content += chunk
            yield {"event": "chunk", "data": chunk}

        chapter.content = full_content
        from app.services.word_counter import check_chapter_wordcount
        proj_result = await db.execute(
            select(Project).where(Project.id == project_id)
        )
        project = proj_result.scalar_one_or_none()
        if project:
            target = chapter.min_words or project.min_words_per_chapter
            result = check_chapter_wordcount(full_content, target)
            chapter.word_count = result["count"]

        await db.commit()

        yield {
            "event": "done",
            "data": json.dumps({"status": "polished"}, ensure_ascii=False),
        }

    return EventSourceResponse(event_generator())


@router.post("/projects/{project_id}/chapters/{chapter_number}/expand")
async def expand_chapter(
    project_id: int,
    chapter_number: int,
    db: AsyncSession = Depends(get_db),
):
    """Expand a chapter that's below the minimum word count."""
    chap_result = await db.execute(
        select(Chapter).where(
            Chapter.project_id == project_id,
            Chapter.number == chapter_number,
        )
    )
    chapter = chap_result.scalar_one_or_none()
    if not chapter or not chapter.content:
        raise HTTPException(status_code=404, detail="Chapter not found or empty")

    proj_result = await db.execute(select(Project).where(Project.id == project_id))
    project = proj_result.scalar_one_or_none()

    from app.services.prompt_builder import load_all_guides
    all_guides = load_all_guides()
    expansion_guide = all_guides.get("content-expansion", "")

    target_words = chapter.min_words or (project.min_words_per_chapter if project else 3000)

    system_prompt = f"""{expansion_guide}

你是一位中文小说编辑。请对以下章节进行内容扩展，目标字数为{target_words}字。

扩展原则：
1. 不添加新情节，只在现有场景中丰富细节
2. 使用六种扩展技巧：场景质感丰富、关键时刻慢放、内心世界扩展、对话层次化、支线穿插、感官维度叠加
3. 保持原有风格和节奏

直接输出扩展后的完整章节内容。"""

    async def event_generator():
        full_content = ""
        async for chunk in generate_text_stream(
            system_prompt=system_prompt,
            user_message=f"请扩展以下章节（当前字数不足）：\n\n{chapter.content}",
            max_tokens=8192,
        ):
            full_content += chunk
            yield {"event": "chunk", "data": chunk}

        chapter.content = full_content
        if project:
            from app.services.word_counter import check_chapter_wordcount
            result = check_chapter_wordcount(full_content, target_words)
            chapter.word_count = result["count"]

        await db.commit()

        yield {
            "event": "done",
            "data": json.dumps(
                {"status": "expanded", "word_count": chapter.word_count},
                ensure_ascii=False,
            ),
        }

    return EventSourceResponse(event_generator())
