"""Build the orchestration system prompt from SKILL.md + flow files, and define
Anthropic-format tool definitions for the Skill execution loop.

The base system prompt includes:
- SKILL.md (entry point + golden rules)
- All flow/*.md files (orchestration logic), with file-path references transformed
  to tool-call references
- Phase 1 annotated as "handled by frontend wizard"

Guide files are NOT included in the base prompt — they are loaded on-demand
via the `load_guide` tool to keep the system prompt compact.
"""

import json
from pathlib import Path

from app.config import GUIDES_DIR

# ── Paths ──
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
_SKILL_DIR = _PROJECT_ROOT / "skills" / "auto-novelist"
_FLOWS_DIR = _SKILL_DIR / "references" / "flows"
_SKILL_MD = _SKILL_DIR / "SKILL.md"

# Guide name → filename mapping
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

# Flow files to include (in order)
FLOW_FILES = [
    "_shared-infrastructure.md",
    "00-initialization.md",
    "01-core-identity.md",
    "02-deep-customization.md",
    "03-title-selection.md",
    "04-planning.md",
    "06-writing.md",
    "07-validation.md",
]


def _read_text(path: Path) -> str:
    """Read a text file, returning empty string on failure."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _transform_references(text: str) -> str:
    """Transform file-path / bash references in flow text to tool-call references.

    The Skill was written for Claude Code where a human reads files and runs bash.
    In the web app, these operations must go through tools.
    """
    import re

    # "读取 01-大纲.md" / "读取 00-人物档案.md" -> tool reference
    text = re.sub(
        r'读取\s*`?01-大纲\.md`?',
        '调用 get_outline tool 获取大纲数据',
        text,
    )
    text = re.sub(
        r'读取\s*`?00-人物档案\.md`?',
        '调用 get_characters tool 获取人物档案',
        text,
    )
    # "读取 02-写作计划.json" -> tool reference
    text = re.sub(
        r'读取\s*`?02-写作计划\.json`?',
        '调用 get_chapter_progress tool 获取章节进度',
        text,
    )
    # "读取 user-preferences.json" -> tool reference
    text = re.sub(
        r'读取.*?user-preferences\.json',
        '调用 get_project_config tool 中的 preferences_snapshot 字段',
        text,
    )
    # "更新 02-写作计划.json — 将本章 status 设为 ..." pattern
    text = re.sub(
        r'更新\s*`?02-写作计划\.json`?\s*[—\-—]\s*将本[章节].*?status["\s]*设为\s*["\']?(in_progress|completed|failed|pending)["\']?',
        r'调用 update_chapter_status tool 将本章 status 设为 "\1"',
        text,
    )
    # Generic "更新 02-写作计划.json ... wordCount" -> tool
    text = re.sub(
        r'更新\s*`?02-写作计划\.json`?\s*[—\-—]?\s*填入\s*`?wordCount`?',
        '调用 save_chapter tool 保存章节（word_count 会自动记录）',
        text,
    )
    # "更新 JSON" / "更新 02-写作计划.json" (remaining instances)
    text = re.sub(
        r'更新\s*`?02-写作计划\.json`?\s*[—\-—]?\s*',
        '更新数据库状态（使用对应 tool）：',
        text,
    )
    # "python scripts/check_chapter_wordcount.py ..." -> tool
    text = re.sub(
        r'python\s+scripts/check_chapter_wordcount\.py\s+(--all\s+)?[`\'"]?(\.\/[^ \n]+)[`\'"]?(?:\s+(\d+))?',
        r'调用 check_word_count tool 检查字数（min_words=\3）',
        text,
    )
    text = re.sub(
        r'必须使用脚本检查[：:]?\s*`?python\s+scripts/check_chapter_wordcount\.py[^`]*`?',
        '必须调用 check_word_count tool 检查字数',
        text,
    )
    # "字数检查" patterns that remain
    text = re.sub(
        r'字数检查[—\-—]\s*.*?脚本',
        '字数检查 — 调用 check_word_count tool',
        text,
    )
    # "读取 [guide-name].md" -> use load_guide tool
    text = re.sub(
        r'读取\s*`?\[?([a-zA-Z\-]+)\.md\]?`?\s*[（(].*?[）)]',
        r'调用 load_guide("\1") tool 获取写作指南',
        text,
    )
    # "参考 [guide-name].md" -> use load_guide tool
    text = re.sub(
        r'参考\s*`?\[?([a-zA-Z\-]+)\.md\]?`?',
        r'参考（先调用 load_guide("\1") 获取内容）',
        text,
    )

    # "创建章节文件" / "创建项目文件夹" -> tool references
    text = re.sub(
        r'创建项目文件夹[：:]\s*`\./auto-novelist/.*?`',
        '项目数据已存储在数据库中，无需创建文件夹。',
        text,
    )
    text = re.sub(
        r'创建章节文件[—\-—]\s*文件名格式[：:].*',
        '章节内容通过 save_chapter tool 保存到数据库。',
        text,
    )
    text = re.sub(
        r'创建\s*`\d{2}-.*?\.md`',
        '内容通过对应 tool 保存到数据库',
        text,
    )

    # "AskUserQuestion" references
    text = re.sub(
        r'使用\s*`?AskUserQuestion`?\s*询问',
        '【Web模式：此步骤由前端处理，此处跳过】',
        text,
    )
    text = re.sub(
        r'不要使用\s*`?AskUserQuestion`?',
        '不要向用户询问任何问题',
        text,
    )

    return text


def build_orchestration_system_prompt() -> str:
    """Build the complete system prompt for orchestrated novel writing.

    Includes SKILL.md + all flow files, with references transformed
    to tool-call instructions. Annotates Phase 1 as web-mode skipped.
    """
    parts: list[str] = []

    # ── Part 0: Web Mode Header ──
    parts.append(
        """# Auto Novelist — Web 模式编排系统

## 环境说明

你运行在一个 Web 应用后端中。用户通过 Web UI 与你交互。
你的所有文件操作（读大纲、写章节、检查字数）都需要通过调用 Tool 来完成。
所有数据存储在 SQLite 数据库中，不要尝试读写文件系统。

## 关键区别

| Skill 原始行为 | Web 模式行为 |
|---|---|
| 读取 01-大纲.md 文件 | 调用 get_outline tool |
| 读取 00-人物档案.md 文件 | 调用 get_characters tool |
| 读取 02-写作计划.json | 调用 get_chapter_progress tool |
| 创建 .md 文件 | 调用 save_chapter tool |
| 运行 python 脚本 | 调用 check_word_count tool |
| 读取 guide .md 文件 | 调用 load_guide tool |
| AskUserQuestion | 【已由前端处理，此处跳过】 |

## Phase 1 状态

**Phase 1（三层递进式问答）已由前端 Setup Wizard 完成。**
用户已通过 Web 表单输入：题材、主角、冲突、世界观、视角、基调、主题、读者定位、章节数、字数要求。
所有配置已存入数据库，可通过 get_project_config tool 获取。

**请直接从 Phase 2 开始执行。**

---
"""
    )

    # ── Part 1: SKILL.md ──
    skill_content = _read_text(_SKILL_MD)
    if skill_content:
        # Remove YAML frontmatter
        if skill_content.startswith("---"):
            end = skill_content.find("---", 3)
            if end != -1:
                skill_content = skill_content[end + 3 :].strip()
        parts.append(skill_content)
        parts.append("\n---\n")

    # ── Part 2: Flow files ──
    for filename in FLOW_FILES:
        flow_path = _FLOWS_DIR / filename
        content = _read_text(flow_path)
        if content:
            content = _transform_references(content)
            # Add a header with the phase info
            parts.append(f"<!-- begin: {filename} -->\n")
            parts.append(content)
            parts.append(f"\n<!-- end: {filename} -->\n")

    system_prompt = "\n".join(parts)

    # ── Part 3: Tool usage summary ──
    system_prompt += """

---
## 可用工具摘要

执行编排时，使用以下工具与数据库交互：

| 工具 | 用途 |
|------|------|
| `get_project_config` | 获取项目全部配置（题材、主角、冲突、章节数等） |
| `get_outline` | 获取大纲节点（核心事件、钩子类型、出场人物） |
| `get_characters` | 获取所有人物档案 |
| `get_chapter_progress` | 获取所有章节的完成状态和字数 |
| `get_previous_chapter` | 获取上一章内容、摘要和钩子预览 |
| `save_chapter` | 保存/更新章节内容（自动计字数） |
| `update_chapter_status` | 更新章节状态（in_progress/completed/failed） |
| `update_project_status` | 更新项目整体状态 |
| `check_word_count` | 检查文本中文字数是否达标 |
| `load_guide` | 按需加载写作指南（chapter, dialogue, hook-techniques 等） |
| `notify_progress` | 向前端发送进度通知（非阻塞） |

## 核心原则

1. **不要询问用户**：Phase 2-4 全程自主执行，不要停顿等待确认
2. **先查后写**：每章写作前必须先获取大纲和人物数据
3. **写后检查**：每章完成后必须调用 check_word_count 确认字数达标
4. **保存所有内容**：通过 save_chapter tool 保存到数据库
5. **输出章节正文时**：直接输出纯文本内容，不要包裹在 markdown code block 中
"""
    return system_prompt


# ── Anthropic Tool Definitions ──

def get_orchestration_tools() -> list[dict]:
    """Return the complete list of Anthropic-format tool definitions.

    These tools bridge Claude's Skill execution to the database and
    services in the web app backend.
    """
    return [
        {
            "name": "get_project_config",
            "description": "获取项目的完整配置信息：题材、主角设定、核心冲突、世界观、视角、基调、主题、章节数、目标字数等。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "integer",
                        "description": "项目 ID",
                    }
                },
                "required": ["project_id"],
            },
        },
        {
            "name": "get_outline",
            "description": "获取项目的大纲数据。可指定章节号获取单个节点，或不指定获取全部大纲。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "integer",
                        "description": "项目 ID",
                    },
                    "chapter_number": {
                        "type": "integer",
                        "description": "可选：指定章节号，不指定则返回全部大纲",
                    },
                },
                "required": ["project_id"],
            },
        },
        {
            "name": "get_characters",
            "description": "获取项目的所有人物档案。包含每个角色的名称、角色类型、详细档案（性格核心、致命缺陷、说话风格、恐惧、背景故事等）。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "integer",
                        "description": "项目 ID",
                    }
                },
                "required": ["project_id"],
            },
        },
        {
            "name": "get_chapter_progress",
            "description": "获取项目所有章节的完成状态。返回每章的状态（pending/in_progress/completed/failed）、字数、重试次数。用于判断下一个待写章节。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "integer",
                        "description": "项目 ID",
                    }
                },
                "required": ["project_id"],
            },
        },
        {
            "name": "get_previous_chapter",
            "description": "获取指定章节的上一章内容。返回上一章的标题、内容摘要、结尾钩子预览和字数，用于保持跨章连贯性。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "integer",
                        "description": "项目 ID",
                    },
                    "chapter_number": {
                        "type": "integer",
                        "description": "当前章节号（将返回上一章，即 chapter_number - 1）",
                    },
                },
                "required": ["project_id", "chapter_number"],
            },
        },
        {
            "name": "save_chapter",
            "description": "保存章节内容到数据库。同时自动计算字数并记录。如果章节已存在则更新，否则创建新记录。章节状态会自动设为 completed。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "integer",
                        "description": "项目 ID",
                    },
                    "chapter_number": {
                        "type": "integer",
                        "description": "章节号",
                    },
                    "title": {
                        "type": "string",
                        "description": "章节标题",
                    },
                    "content": {
                        "type": "string",
                        "description": "章节完整正文内容（Markdown 格式）",
                    },
                    "chapter_summary": {
                        "type": "string",
                        "description": "可选：300-500字的章节摘要，用于后续章节的连贯性参考",
                    },
                    "hook_type": {
                        "type": "string",
                        "description": "可选：使用的章尾钩子类型（来自 hook-techniques 13种类型）",
                    },
                    "hook_preview": {
                        "type": "string",
                        "description": "可选：章尾钩子文字（最后50-100字），方便下一章接续",
                    },
                },
                "required": ["project_id", "chapter_number", "title", "content"],
            },
        },
        {
            "name": "update_chapter_status",
            "description": "更新单个章节的状态。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "integer",
                        "description": "项目 ID",
                    },
                    "chapter_number": {
                        "type": "integer",
                        "description": "章节号",
                    },
                    "status": {
                        "type": "string",
                        "enum": ["pending", "in_progress", "completed", "failed"],
                        "description": "新状态",
                    },
                },
                "required": ["project_id", "chapter_number", "status"],
            },
        },
        {
            "name": "update_project_status",
            "description": "更新项目整体状态。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "integer",
                        "description": "项目 ID",
                    },
                    "status": {
                        "type": "string",
                        "enum": ["planning", "in_progress", "validating", "completed"],
                        "description": "新状态：planning（规划中）/ in_progress（写作中）/ validating（校验中）/ completed（已完成）",
                    },
                },
                "required": ["project_id", "status"],
            },
        },
        {
            "name": "check_word_count",
            "description": "检查文本的中文字数是否达到最低要求。返回字数统计和是否达标。用于每章写完后自检。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "要检查的文本内容",
                    },
                    "min_words": {
                        "type": "integer",
                        "description": "最低字数要求，默认3000",
                    },
                },
                "required": ["content"],
            },
        },
        {
            "name": "load_guide",
            "description": "按需加载写作指南文件。可用指南：chapter（章节写作）、chapter-template（章节模板）、character（人物塑造）、character-template（人物模板）、content-expansion（内容扩展）、dialogue（对话写作）、hook-techniques（钩子技法）、outline-template（大纲模板）、plot-structures（情节结构）、title（标题技法）。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "guide_names": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "要加载的指南名称列表，如 ['chapter', 'hook-techniques', 'dialogue']",
                    },
                },
                "required": ["guide_names"],
            },
        },
        {
            "name": "save_outline",
            "description": "保存生成的大纲节点到数据库。在大纲已存在时会更新。每个节点包含章节号、标题、核心事件、钩子类型等信息。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "integer",
                        "description": "项目 ID",
                    },
                    "nodes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "chapter_number": {"type": "integer"},
                                "title": {"type": "string"},
                                "core_event": {"type": "string"},
                                "hook_type": {"type": "string"},
                                "suspense_type": {"type": "string"},
                                "characters_involved": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                                "notes": {"type": "string"},
                            },
                            "required": ["chapter_number", "title", "core_event"],
                        },
                        "description": "大纲节点数组",
                    },
                },
                "required": ["project_id", "nodes"],
            },
        },
        {
            "name": "save_characters",
            "description": "保存生成的人物档案到数据库。每个人物包含名称、角色类型和详细档案。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "integer",
                        "description": "项目 ID",
                    },
                    "characters": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "role": {
                                    "type": "string",
                                    "enum": ["protagonist", "antagonist", "supporting"],
                                },
                                "profile": {"type": "object"},
                                "notes": {"type": "string"},
                            },
                            "required": ["name", "role", "profile"],
                        },
                        "description": "人物数据数组",
                    },
                },
                "required": ["project_id", "characters"],
            },
        },
        {
            "name": "notify_progress",
            "description": "向前端发送进度通知。用于实时更新 UI 的进度显示。非阻塞调用。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "event": {
                        "type": "string",
                        "enum": [
                            "planning_started",
                            "planning_complete",
                            "writing_started",
                            "chapter_started",
                            "chapter_completed",
                            "chapter_failed",
                            "validation_started",
                            "validation_complete",
                            "done",
                        ],
                        "description": "事件类型",
                    },
                    "chapter_number": {
                        "type": "integer",
                        "description": "相关章节号（如适用）",
                    },
                    "chapter_title": {
                        "type": "string",
                        "description": "章节标题（如适用）",
                    },
                    "word_count": {
                        "type": "integer",
                        "description": "字数（如适用）",
                    },
                    "message": {
                        "type": "string",
                        "description": "附加消息",
                    },
                    "data": {
                        "type": "object",
                        "description": "附加数据（如完成报告）",
                    },
                },
                "required": ["event"],
            },
        },
    ]
