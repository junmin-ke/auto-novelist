"""Skill execution engine — manages an LLM conversation with tool use
to orchestrate novel writing phases 2-4.

Architecture:
  SkillExecutor
    ├── _run_llm_with_tools()      — LLM API call with tool-use loop
    ├── execute_phase_2()           — generate outline + characters
    ├── execute_phase_3_serial()    — write all chapters one by one
    ├── execute_phase_4()           — validate + retry failed chapters
    └── execute_full_workflow()     — phases 2→3→4 in sequence
"""

import asyncio
import json
import traceback
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import (
    Chapter,
    ChapterStatus,
    OrchestrationRun,
    Project,
    ProjectStatus,
)
from app.services.llm_client import (
    generate_with_tools,
    build_tool_result_message,
)
from app.services.skill_system import (
    build_orchestration_system_prompt,
    get_orchestration_tools,
)
from app.services.skill_tools import dispatch_tool

# ── Orchestration status tracker (in-memory) ──


@dataclass
class OrchestrationStatus:
    """Tracks the progress of an orchestration run for one project."""

    project_id: int
    phase: int = 2
    run_status: str = "idle"  # idle | running | completed | cancelled | error
    total_chapters: int = 0
    completed_chapters: int = 0
    current_chapter: int | None = None
    current_chapter_title: str | None = None
    current_action: str | None = None
    notification: str = ""
    errors: list[str] = field(default_factory=list)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancel_requested: bool = False

    # SSE event queue per project
    event_queue: asyncio.Queue = field(default_factory=asyncio.Queue)

    def emit(self, event: str, **kwargs):
        """Push an SSE event onto the queue."""
        payload = {"event": event, "timestamp": datetime.now().isoformat()}
        payload.update(kwargs)
        try:
            self.event_queue.put_nowait(payload)
        except asyncio.QueueFull:
            pass  # drop if frontend isn't listening

    def reset_for_start(self) -> None:
        """Prepare an existing live status object for a new run."""
        self.phase = 2
        self.run_status = "starting"
        self.total_chapters = 0
        self.completed_chapters = 0
        self.current_chapter = None
        self.current_chapter_title = None
        self.current_action = "Starting orchestration..."
        self.notification = ""
        self.errors = []
        self.started_at = datetime.now()
        self.completed_at = None
        self.cancel_requested = False

    def to_dict(self) -> dict:
        return {
            "project_id": self.project_id,
            "phase": self.phase,
            "run_status": self.run_status,
            "total_chapters": self.total_chapters,
            "completed_chapters": self.completed_chapters,
            "current_chapter": self.current_chapter,
            "current_chapter_title": self.current_chapter_title,
            "current_action": self.current_action,
            "notification": self.notification,
            "errors": self.errors,
            "started_at": self.started_at.isoformat() if self.started_at else None,
        }


# Global registry (OK for single-user app)
_orchestration_registry: dict[int, OrchestrationStatus] = {}
_orchestration_tasks: dict[int, asyncio.Task] = {}


def get_or_create_orchestration_status(project_id: int) -> OrchestrationStatus:
    status = _orchestration_registry.get(project_id)
    if status is None:
        status = OrchestrationStatus(project_id=project_id)
        _orchestration_registry[project_id] = status
    return status


def get_orchestration_status(project_id: int) -> OrchestrationStatus | None:
    return _orchestration_registry.get(project_id)


def get_orchestration_task(project_id: int) -> asyncio.Task | None:
    return _orchestration_tasks.get(project_id)


def set_orchestration_task(project_id: int, task: asyncio.Task) -> None:
    _orchestration_tasks[project_id] = task


def clear_orchestration_task(project_id: int, task: asyncio.Task | None = None) -> None:
    current = _orchestration_tasks.get(project_id)
    if task is None or current is task:
        _orchestration_tasks.pop(project_id, None)


def status_from_record(record: OrchestrationRun) -> OrchestrationStatus:
    """Convert a durable status record into its live SSE-aware counterpart."""
    return OrchestrationStatus(
        project_id=record.project_id,
        phase=record.phase,
        run_status=record.run_status,
        total_chapters=record.total_chapters,
        completed_chapters=record.completed_chapters,
        current_chapter=record.current_chapter,
        current_chapter_title=record.current_chapter_title,
        current_action=record.current_action,
        notification=record.notification or "",
        errors=list(record.errors or []),
        started_at=record.started_at,
        completed_at=record.completed_at,
    )


async def persist_orchestration_status(
    db: AsyncSession, status: OrchestrationStatus
) -> None:
    """Upsert the latest orchestration snapshot in the current transaction."""
    record = await db.get(OrchestrationRun, status.project_id)
    if record is None:
        record = OrchestrationRun(project_id=status.project_id)
        db.add(record)

    for name in (
        "phase", "run_status", "total_chapters", "completed_chapters",
        "current_chapter", "current_chapter_title", "current_action",
        "notification", "started_at", "completed_at",
    ):
        setattr(record, name, getattr(status, name))
    record.errors = list(status.errors)
    await db.commit()


async def restore_orchestration_registry(db: AsyncSession) -> None:
    """Restore status snapshots and make interrupted work safe to resume."""
    records = (await db.execute(select(OrchestrationRun))).scalars().all()
    interrupted_projects: list[int] = []
    for record in records:
        if record.run_status in {"starting", "running", "cancelling"}:
            record.run_status = "interrupted"
            record.current_action = "服务曾中断，可从未完成章节继续写作"
            record.errors = [*(record.errors or []), "服务重启导致编排中断"]
            interrupted_projects.append(record.project_id)
        live_status = _orchestration_registry.get(record.project_id)
        restored_status = status_from_record(record)
        if live_status is None:
            _orchestration_registry[record.project_id] = restored_status
        else:
            live_status.__dict__.update(
                {
                    key: value
                    for key, value in restored_status.__dict__.items()
                    if key != "event_queue"
                }
            )

    if interrupted_projects:
        chapters = (
            await db.execute(
                select(Chapter).where(
                    Chapter.project_id.in_(interrupted_projects),
                    Chapter.status == ChapterStatus.in_progress,
                )
            )
        ).scalars().all()
        for chapter in chapters:
            chapter.status = ChapterStatus.failed
        await db.commit()


# ── System prompt (lazy, cached) ──

_system_prompt_cache: str | None = None


def _get_system_prompt() -> str:
    global _system_prompt_cache
    if _system_prompt_cache is None:
        _system_prompt_cache = build_orchestration_system_prompt()
    return _system_prompt_cache


# ── SkillExecutor ──


class SkillExecutor:
    """Drives orchestrated novel writing via LLM API with tool use."""

    def __init__(self, db: AsyncSession, project_id: int):
        self.db = db
        self.project_id = project_id
        self.status: OrchestrationStatus = _orchestration_registry.get(project_id)  # type: ignore

    async def _persist_status(self) -> None:
        await persist_orchestration_status(self.db, self.status)

    # ── Public API ──

    async def execute_full_workflow(self) -> dict:
        """Run phases 2→3→4 in sequence. The main entry point.

        Phase 2 is skipped if the project already has outline nodes and characters.
        """
        try:
            self.status.run_status = "running"
            await self._persist_status()

            # Check if outline and characters already exist
            from sqlalchemy import select, func
            from app.models.project import OutlineNode, Character

            outline_count = await self.db.scalar(
                select(func.count()).select_from(OutlineNode).where(
                    OutlineNode.project_id == self.project_id
                )
            )
            char_count = await self.db.scalar(
                select(func.count()).select_from(Character).where(
                    Character.project_id == self.project_id
                )
            )

            if outline_count > 0 and char_count > 0:
                # Skip Phase 2 — already have outline + characters
                project = await self.db.get(Project, self.project_id)
                phase2_result = {
                    "outline_nodes": outline_count,
                    "characters_created": char_count,
                    "total_chapters": project.total_chapters if project else 0,
                    "skipped": True,
                }
                self.status.emit(
                    "planning_complete",
                    outline_count=outline_count,
                    character_count=char_count,
                    message="大纲和人物已存在，跳过规划阶段",
                )
            else:
                # Phase 2: Planning
                self.status.phase = 2
                self.status.current_action = "生成大纲和人物档案..."
                self.status.emit("planning_started", message="开始规划：生成大纲和人物")

                phase2_result = await self.execute_phase_2()
                self.status.emit(
                    "planning_complete",
                    outline_count=phase2_result.get("outline_nodes", 0),
                    character_count=phase2_result.get("characters_created", 0),
                )

            # Phase 3: Writing
            self.status.phase = 3
            self.status.current_action = "开始写作..."
            self.status.total_chapters = phase2_result.get("total_chapters", 0)
            self.status.emit(
                "writing_started",
                total_chapters=self.status.total_chapters,
            )
            await self._persist_status()

            phase3_result = await self.execute_phase_3_serial()
            if self.status.cancel_requested:
                raise asyncio.CancelledError

            # Phase 4: Validation
            self.status.phase = 4
            self.status.current_action = "校验章节字数..."
            self.status.emit("validation_started")
            await self._persist_status()

            phase4_result = await self.execute_phase_4()
            if self.status.cancel_requested:
                raise asyncio.CancelledError

            # Done
            self.status.run_status = "completed"
            self.status.completed_at = datetime.now()
            self.status.emit(
                "done",
                total_chapters=phase4_result.get("total", 0),
                total_words=phase4_result.get("total_words", 0),
                passed=phase4_result.get("passed", 0),
                failed=phase4_result.get("failed", 0),
            )
            await self._persist_status()

            return {
                "status": "completed",
                "phase2": phase2_result,
                "phase3": phase3_result,
                "phase4": phase4_result,
            }
        except asyncio.CancelledError:
            self.status.run_status = "cancelled"
            self.status.emit("done", message="写作已被取消")
            await self._persist_status()
            return {"status": "cancelled"}
        except Exception as e:
            self.status.run_status = "error"
            self.status.errors.append(str(e))
            self.status.emit("done", message=f"错误: {str(e)}")
            await self._persist_status()
            traceback.print_exc()
            return {"status": "error", "error": str(e)}

    async def execute_phase_2(self) -> dict:
        """Generate outline and character profiles via Claude.

        Claude analyzes the project config, generates an outline
        using plot-structures guide, and creates character profiles
        using character-guide. Results are saved to the database.
        """
        # Build context for Phase 2
        context = await self._build_phase2_context()
        if not context:
            return {"error": "Project not found"}

        user_message = f"""## Phase 2: 规划阶段

项目 ID: {self.project_id}

请执行以下步骤：

1. 调用 get_project_config 获取项目完整配置
2. 调用 load_guide 加载以下指南：plot-structures, outline-template, character, character-template
3. 基于项目配置和指南，生成：
   a) 完整大纲（{context['total_chapters']} 章），每章包含核心事件、钩子类型、悬念类型、出场人物
   b) 详细人物档案（主角、反派、配角），档案必须具体到性格核心、致命缺陷、说话风格、恐惧、背景故事
4. 调用 save_outline 和 save_characters 保存结果
5. 调用 update_project_status 将项目状态设为 "in_progress"
6. 调用 notify_progress 通知前端

重要：
- 大纲必须以人物驱动情节，确保情节服务于人物成长弧线
- 遵循三幕结构
- 每章结尾必须有悬念钩子
- 人物档案必须详细到可以直接指导写作
"""
        result = await self._run_llm_with_tools(user_message, max_tokens=8192)

        # Count created resources
        from sqlalchemy import select, func
        from app.models.project import OutlineNode, Character

        outline_count = await self.db.scalar(
            select(func.count()).select_from(OutlineNode).where(
                OutlineNode.project_id == self.project_id
            )
        )
        char_count = await self.db.scalar(
            select(func.count()).select_from(Character).where(
                Character.project_id == self.project_id
            )
        )

        # Get total chapters from project
        project = await self.db.get(Project, self.project_id)
        total_chapters = project.total_chapters if project else 0

        return {
            "outline_nodes": outline_count or 0,
            "characters_created": char_count or 0,
            "total_chapters": total_chapters,
            "claude_response": result[:500],
        }

    async def execute_phase_3_serial(self) -> dict:
        """Write all chapters one at a time in serial mode.

        Loop: find next pending/failed chapter → Claude writes → save → repeat.
        """
        chapters_written = 0
        total_words = 0

        while not self.status.cancel_requested:
            # Find next chapter to write
            next_ch = await self._get_next_pending_chapter()
            if not next_ch:
                break  # all done

            ch_num = next_ch.number
            self.status.current_chapter = ch_num
            self.status.current_chapter_title = next_ch.title
            self.status.current_action = f"正在创作第{ch_num}章..."

            # Mark in_progress
            next_ch.status = ChapterStatus.in_progress
            await self.db.commit()

            self.status.emit(
                "chapter_started",
                chapter_number=ch_num,
                chapter_title=next_ch.title,
            )

            try:
                # Build writing context
                user_message = await self._build_chapter_writing_message(ch_num)

                # Call Claude to write this chapter
                max_tok = 16384  # generous for long chapters
                result = await self._run_llm_with_tools(
                    user_message, max_tokens=max_tok
                )

                # Refresh chapter to see if save_chapter was called
                await self.db.refresh(next_ch)
                if next_ch.status == ChapterStatus.completed:
                    chapters_written += 1
                    total_words += next_ch.word_count or 0
                    self.status.completed_chapters = chapters_written
                    self.status.emit(
                        "chapter_completed",
                        chapter_number=ch_num,
                        chapter_title=next_ch.title,
                        word_count=next_ch.word_count or 0,
                    )
                else:
                    # Claude may not have called save_chapter — try to extract
                    # content from the response and save it ourselves
                    if result and len(result) > 200:
                        from app.services.word_counter import count_chinese_chars

                        next_ch.content = result
                        next_ch.word_count = count_chinese_chars(result)
                        next_ch.status = ChapterStatus.completed
                        await self.db.commit()
                        chapters_written += 1
                        total_words += next_ch.word_count
                        self.status.completed_chapters = chapters_written
                        self.status.emit(
                            "chapter_completed",
                            chapter_number=ch_num,
                            chapter_title=next_ch.title,
                            word_count=next_ch.word_count,
                        )
                    else:
                        self.status.emit(
                            "chapter_failed",
                            chapter_number=ch_num,
                            message="章节内容为空",
                        )
                        next_ch.status = ChapterStatus.failed
                        await self.db.commit()

            except Exception as e:
                self.status.errors.append(f"第{ch_num}章错误: {str(e)}")
                self.status.emit(
                    "chapter_failed",
                    chapter_number=ch_num,
                    message=str(e),
                )
                next_ch.status = ChapterStatus.failed
                await self.db.commit()

            await self._persist_status()

        return {
            "chapters_written": chapters_written,
            "total_words": total_words,
        }

    async def execute_phase_4(self) -> dict:
        """Validate all chapters and retry failed ones (max 3 attempts).

        For each chapter: check word count against min_words_per_chapter.
        Failed chapters go through rewrite.
        """
        project = await self.db.get(Project, self.project_id)
        if not project:
            return {"error": "Project not found"}

        min_words = project.min_words_per_chapter or 3000  # fallback; per-chapter handled in loop

        # Update project status
        project.status = ProjectStatus.validating
        await self.db.commit()

        # Run up to 3 validation rounds
        max_rounds = 3
        passed = 0
        failed = 0
        total_words = 0

        for round_num in range(1, max_rounds + 1):
            if self.status.cancel_requested:
                break

            # Get all chapters
            result = await self.db.execute(
                select(Chapter)
                .where(Chapter.project_id == self.project_id)
                .order_by(Chapter.number)
            )
            chapters = result.scalars().all()

            round_failures = []
            for ch in chapters:
                word_count = ch.word_count or 0
                ch_min = ch.min_words or min_words
                if word_count >= ch_min and ch.content:
                    passed += 1
                    total_words += word_count
                    ch.status = ChapterStatus.completed
                else:
                    if ch.retry_count < max_rounds:
                        round_failures.append(ch)
                    else:
                        failed += 1

            if not round_failures:
                break  # all passed or max retries exhausted

            self.status.current_action = f"校验第{round_num}轮：{len(round_failures)}章需要重写"

            # Retry each failing chapter
            for ch in round_failures:
                if self.status.cancel_requested:
                    break

                ch.retry_count = (ch.retry_count or 0) + 1
                ch.status = ChapterStatus.failed
                await self.db.commit()

                self.status.emit(
                    "chapter_started",
                    chapter_number=ch.number,
                    chapter_title=f"{ch.title}（重写第{ch.retry_count}次）",
                )

                try:
                    ch_min = ch.min_words or min_words
                    user_message = await self._build_chapter_writing_message(
                        ch.number,
                        retry_reason=f"上一版字数不足（{ch.word_count or 0}/{ch_min}字），请扩展内容达到{ch_min}字以上。",
                    )
                    await self._run_llm_with_tools(user_message, max_tokens=16384)

                    # Refresh and check
                    await self.db.refresh(ch)
                    ch_min = ch.min_words or min_words
                    if ch.content and (ch.word_count or 0) >= ch_min:
                        ch.status = ChapterStatus.completed
                        passed += 1
                        total_words += ch.word_count or 0
                        self.status.emit(
                            "chapter_completed",
                            chapter_number=ch.number,
                            chapter_title=ch.title,
                            word_count=ch.word_count or 0,
                        )
                    else:
                        self.status.emit(
                            "chapter_failed",
                            chapter_number=ch.number,
                            message=f"重试后字数仍不足（{ch.word_count or 0}/{min_words}）",
                        )
                except Exception as e:
                    self.status.errors.append(f"重写第{ch.number}章错误: {str(e)}")

                await self.db.commit()

        # Mark project completed
        project.status = ProjectStatus.completed
        await self.db.commit()

        self.status.emit("validation_complete", passed=passed, failed=failed)

        return {
            "total": passed + failed,
            "passed": passed,
            "failed": failed,
            "total_words": total_words,
        }

    # ── Internal helpers ──

    async def _run_llm_with_tools(
        self, user_message: str, max_tokens: int = 16384
    ) -> str:
        """Send a message to the LLM and handle tool-use loop.

        Uses the unified llm_client which supports both DashScope (Qwen)
        and Anthropic (Claude) backends.

        Returns the final text response from the model.
        """
        system_prompt = _get_system_prompt()
        tools = get_orchestration_tools()

        # Messages in OpenAI-compatible format (works for DashScope natively;
        # llm_client converts for Anthropic when needed)
        messages: list[dict] = [
            {"role": "user", "content": user_message},
        ]

        final_text = ""
        max_rounds = 15

        for _round in range(max_rounds):
            if self.status.cancel_requested:
                return final_text

            response = await generate_with_tools(
                system_prompt=system_prompt,
                tools=tools,
                messages=messages,
                max_tokens=max_tokens,
            )

            if response.text:
                final_text = response.text

            if not response.tool_calls:
                break

            # Build assistant message (OpenAI format)
            assistant_msg: dict = {
                "role": "assistant",
                "content": response.text or "",
            }
            if response.tool_calls:
                assistant_msg["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                        },
                    }
                    for tc in response.tool_calls
                ]
            messages.append(assistant_msg)

            # Execute each tool call
            for tc in response.tool_calls:
                tool_input = dict(tc.arguments)
                if "project_id" not in tool_input:
                    tool_input["project_id"] = self.project_id

                result = await dispatch_tool(self.db, tc.name, tool_input)

                # Handle notify_progress — emit SSE event
                if tc.name == "notify_progress":
                    event = tool_input.get("event", "unknown")
                    self.status.emit(
                        event,
                        chapter_number=tool_input.get("chapter_number"),
                        chapter_title=tool_input.get("chapter_title"),
                        word_count=tool_input.get("word_count"),
                        message=tool_input.get("message"),
                        data=tool_input.get("data"),
                    )

                # Truncate load_guide results to avoid context bloat
                if tc.name == "load_guide":
                    content = result.get("content", "")
                    if len(content) > 30000:
                        result["content"] = (
                            content[:15000]
                            + "\n\n[... 内容过长，已截断中间部分 ...]\n\n"
                            + content[-15000:]
                        )
                        result["note"] = (
                            "内容已截断。如需完整内容，请分别加载单个指南。"
                        )

                messages.append(build_tool_result_message(tc, result))

        return final_text

    async def _get_next_pending_chapter(self) -> Chapter | None:
        """Find the next chapter that needs writing.

        Priority: in_progress > failed > pending
        """
        # Check for in_progress first (interrupted)
        result = await self.db.execute(
            select(Chapter)
            .where(
                Chapter.project_id == self.project_id,
                Chapter.status == ChapterStatus.in_progress,
            )
            .order_by(Chapter.number)
        )
        ch = result.scalars().first()
        if ch:
            return ch

        # Then failed
        result = await self.db.execute(
            select(Chapter)
            .where(
                Chapter.project_id == self.project_id,
                Chapter.status == ChapterStatus.failed,
            )
            .order_by(Chapter.number)
        )
        ch = result.scalars().first()
        if ch:
            return ch

        # Then pending
        result = await self.db.execute(
            select(Chapter)
            .where(
                Chapter.project_id == self.project_id,
                Chapter.status == ChapterStatus.pending,
            )
            .order_by(Chapter.number)
        )
        return result.scalars().first()

    async def _build_phase2_context(self) -> dict | None:
        """Build the context dict for Phase 2 planning."""
        project = await self.db.get(Project, self.project_id)
        if not project:
            return None

        return {
            "title": project.title,
            "genre": project.genre,
            "genre_summary": project.genre_summary or "",
            "core_conflict": project.core_conflict or "",
            "protagonist_info": project.protagonist_info or "",
            "protagonist_drive": project.protagonist_drive or "",
            "worldview": project.worldview or "",
            "perspective": project.perspective or "",
            "tone": project.tone or "",
            "core_theme": project.core_theme or "",
            "total_chapters": project.total_chapters,
            "min_words_per_chapter": project.min_words_per_chapter,
        }

    async def _build_chapter_writing_message(
        self, chapter_number: int, retry_reason: str = ""
    ) -> str:
        """Build the user message for writing a specific chapter.

        Instructs Claude to gather context via tools, then write.
        """
        project = await self.db.get(Project, self.project_id)
        min_words = project.min_words_per_chapter if project else 3000

        msg = f"""## 请创作第 {chapter_number} 章

项目 ID: {self.project_id}

### 创作步骤（必须严格执行）

1. **获取上下文**：
   - 调用 get_outline(project_id={self.project_id}, chapter_number={chapter_number}) 获取本章大纲
   - 调用 get_characters(project_id={self.project_id}) 获取人物档案
   - 调用 get_previous_chapter(project_id={self.project_id}, chapter_number={chapter_number}) 获取上一章信息

2. **加载写作指南**：
   - 调用 load_guide(guide_names=["chapter", "hook-techniques", "dialogue", "content-expansion"])
   - 仔细阅读指南中的规则

3. **标记开始**：
   - 调用 update_chapter_status(project_id={self.project_id}, chapter_number={chapter_number}, status="in_progress")

4. **创作章节正文**（在文本回复中直接输出）：
   - 章首引子 50-150 字（使用 hook-techniques 中的「章首引子七式」之一）
   - 正文开头第一段必须使用 chapter-guide 十种开头技巧之一，建立即时冲突
   - 全文 {min_words} 字以上，至少 2 个张力波峰
   - 对话占比 30% 以上，每段对话有潜台词
   - 至少 1 个意外转折
   - 人物行为严格符合角色设定
   - 结尾设置悬念钩子（使用 hook-techniques「悬念钩子十三式」之一）

5. **自检**：
   - 调用 check_word_count(content="你的章节正文", min_words={min_words}) 检查字数

6. **润色**：如果字数达标，对内容进行深度润色去除 AI 痕迹：
   - 减少形容词堆砌
   - 打破四字格惯性
   - 增加口语化对白
   - 变化句式节奏
   - 具象化细节

7. **保存**：
   - 调用 save_chapter 保存章节（包含 chapter_summary 和 hook_preview）
   - 调用 notify_progress 通知前端

"""
        if retry_reason:
            msg += f"\n### ⚠️ 重写说明\n{retry_reason}\n"

        msg += """
### 重要约束
- **不要向用户询问任何问题**，自主完成全部步骤
- 严格按大纲的核心事件创作
- 章节正文直接输出，不要包裹在代码块中
- 必须先获取上下文再开始写作
"""
        return msg


# ── Background task launcher ──


async def launch_orchestration(
    db_factory,  # async session factory
    project_id: int,
    writing_mode: str = "serial",
) -> None:
    """Launch orchestration as a background task.

    Creates a fresh DB session, initializes status tracking,
    and executes the full workflow.
    """
    from app.database import async_session

    status = get_or_create_orchestration_status(project_id)
    status.run_status = "running"
    status.started_at = status.started_at or datetime.now()
    status.cancel_requested = False

    try:
        async with async_session() as db:
            # Set project to planning if in setup
            project = await db.get(Project, project_id)
            if project:
                status.total_chapters = project.total_chapters
                status.completed_chapters = (
                    await db.scalar(
                        select(func.count(Chapter.id)).where(
                            Chapter.project_id == project_id,
                            Chapter.status == ChapterStatus.completed,
                        )
                    )
                    or 0
                )
                if project.status == ProjectStatus.setup:
                    project.status = ProjectStatus.planning
            await persist_orchestration_status(db, status)

            executor = SkillExecutor(db, project_id)
            executor.status = status
            result = await executor.execute_full_workflow()
            return result
    except Exception as e:
        status.run_status = "error"
        status.errors.append(str(e))
        status.emit("done", message=f"编排错误: {str(e)}")
        async with async_session() as db:
            await persist_orchestration_status(db, status)
        traceback.print_exc()
    finally:
        # Clean up registry after a delay (allow frontend to poll final status)
        pass
