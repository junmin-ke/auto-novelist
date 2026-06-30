#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
导出小说脚本
从 SQLite 数据库中导出指定项目的所有章节为 Markdown 文件。

用法:
  python scripts/export_novel.py <project_id>                        # 导出为单一文件
  python scripts/export_novel.py <project_id> --split                # 每章一个文件
  python scripts/export_novel.py <project_id> -o ./output            # 指定输出目录
  python scripts/export_novel.py --list                              # 列出所有项目

示例:
  python scripts/export_novel.py 1
  python scripts/export_novel.py 2 --split -o ./我的小说
"""

import os
import sys
from datetime import datetime
from pathlib import Path

# Add backend to path so we can import app modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "novelist-app" / "backend"))

# Fix Windows console encoding
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


import asyncio
from sqlalchemy import select
from app.database import async_session
from app.models.project import Project, Chapter, ChapterStatus, OutlineNode


async def list_projects():
    """List all projects in the database."""
    async with async_session() as db:
        result = await db.execute(select(Project).order_by(Project.id))
        projects = result.scalars().all()

        if not projects:
            print("数据库中没有项目。")
            return

        print("\n" + "=" * 70)
        print(f"{'ID':<5} {'标题':<30} {'状态':<12} {'进度':<10} {'创建时间'}")
        print("=" * 70)

        for p in projects:
            # Count completed chapters
            ch_result = await db.execute(
                select(Chapter).where(Chapter.project_id == p.id)
            )
            chapters = ch_result.scalars().all()
            completed = sum(1 for c in chapters if c.status == ChapterStatus.completed)
            total = len(chapters) or p.total_chapters

            print(
                f"{p.id:<5} {p.title[:28]:<30} {p.status.value:<12} "
                f"{completed}/{total:<7} {str(p.created_at)[:19]}"
            )

        print("=" * 70)


async def export_novel(
    project_id: int,
    output_dir: str = ".",
    split: bool = False,
) -> dict:
    """Export a project's chapters as markdown files.

    Args:
        project_id: The project ID to export.
        output_dir: Output directory path.
        split: If True, export each chapter as a separate file.
               If False, combine all chapters into one file.

    Returns:
        dict with export statistics.
    """
    async with async_session() as db:
        project = await db.get(Project, project_id)
        if not project:
            print(f"❌ 项目 ID {project_id} 不存在。")
            print("   使用 --list 查看所有项目。")
            return {"error": "project_not_found"}

        # Get chapters
        ch_result = await db.execute(
            select(Chapter)
            .where(Chapter.project_id == project_id)
            .order_by(Chapter.number)
        )
        chapters = ch_result.scalars().all()

        if not chapters:
            print(f"❌ 项目「{project.title}」没有章节。请先生成大纲。")
            return {"error": "no_chapters"}

        # Get outline for chapter titles
        ol_result = await db.execute(
            select(OutlineNode)
            .where(OutlineNode.project_id == project_id)
            .order_by(OutlineNode.chapter_number)
        )
        outline_nodes = {n.chapter_number: n for n in ol_result.scalars().all()}

        # Create output directory
        safe_title = _safe_filename(project.title)
        out_path = Path(output_dir) / safe_title
        out_path.mkdir(parents=True, exist_ok=True)

        stats = {
            "title": project.title,
            "total": len(chapters),
            "completed": 0,
            "total_words": 0,
            "files": [],
        }

        # ── Split mode: one file per chapter ──
        if split:
            for ch in chapters:
                if not ch.content:
                    continue

                filename = f"第{ch.number:02d}章-{_safe_filename(ch.title)}.md"
                filepath = out_path / filename

                content = _build_chapter_markdown(ch, project, outline_nodes.get(ch.number))
                filepath.write_text(content, encoding="utf-8")

                stats["completed"] += 1
                stats["total_words"] += ch.word_count or 0
                stats["files"].append(str(filepath))
                print(f"  ✅ {filename} ({ch.word_count or 0} 字)")

            # Also write a metadata file
            meta = _build_metadata(project, stats)
            (out_path / "00-书籍信息.md").write_text(meta, encoding="utf-8")
            stats["files"].append(str(out_path / "00-书籍信息.md"))

        # ── Combined mode: single file ──
        else:
            filename = f"{safe_title}.md"
            filepath = out_path / filename

            parts = [_build_metadata(project, stats)]

            for ch in chapters:
                if not ch.content:
                    parts.append(
                        f"\n\n---\n\n## 第{ch.number}章 {ch.title}\n\n"
                        f"> ⚠️ 本章尚未创作\n\n"
                    )
                    continue

                parts.append(_build_chapter_markdown(ch, project, outline_nodes.get(ch.number)))
                stats["completed"] += 1
                stats["total_words"] += ch.word_count or 0

            filepath.write_text("\n".join(parts), encoding="utf-8")
            stats["files"].append(str(filepath))
            print(f"  ✅ {filename}")

        return stats


def _build_metadata(project: Project, stats: dict) -> str:
    """Build metadata header for the export."""
    lines = [
        f"# 《{project.title}》",
        "",
        f"- **题材**：{project.genre}",
    ]
    if project.genre_summary:
        lines.append(f"- **创意概要**：{project.genre_summary}")
    if project.core_conflict:
        lines.append(f"- **核心冲突**：{project.core_conflict}")
    if project.perspective:
        lines.append(f"- **视角**：{project.perspective}")
    if project.tone:
        lines.append(f"- **基调**：{project.tone}")
    if project.core_theme:
        lines.append(f"- **核心主题**：{project.core_theme}")

    lines.extend([
        f"- **总章节**：{project.total_chapters}",
        f"- **已完成**：{stats['completed']}/{stats['total']}",
        f"- **总字数**：{stats['total_words']:,}",
        f"- **导出时间**：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "---",
        "",
    ])
    return "\n".join(lines)


def _build_chapter_markdown(
    chapter: Chapter,
    project: Project,
    outline_node=None,
) -> str:
    """Build markdown for a single chapter."""
    parts = []

    # Chapter header
    parts.append(f"\n\n# 第{chapter.number}章 {chapter.title}\n")

    # Outline info (if available)
    if outline_node:
        if outline_node.core_event:
            parts.append(f"> **核心事件**：{outline_node.core_event}\n")
        if outline_node.hook_type and outline_node.suspense_type:
            parts.append(f"> 钩子：{outline_node.hook_type} | 悬念：{outline_node.suspense_type}\n")
        parts.append("")

    # Chapter content
    parts.append(chapter.content or "")

    # Stats footer
    parts.append(f"\n\n---\n")
    parts.append(f"*第{chapter.number}章 · {chapter.word_count or 0} 字 · "
                 f"{'✅ 已完成' if chapter.status == ChapterStatus.completed else '⚠️ 未完成'}*\n")

    return "\n".join(parts)


def _safe_filename(name: str) -> str:
    """Convert a string to a safe filename."""
    safe = name.strip()
    # Remove or replace unsafe characters
    for ch in r'<>:"/\|?*':
        safe = safe.replace(ch, "-")
    # Collapse whitespace
    safe = " ".join(safe.split())
    return safe or "未命名"


def print_summary(stats: dict):
    """Print export summary."""
    print()
    print("=" * 60)
    print(f"📖 《{stats['title']}》导出完成")
    print(f"   已完成章节：{stats['completed']}/{stats['total']}")
    print(f"   总字数：{stats['total_words']:,}")
    print(f"   输出文件：{len(stats['files'])} 个")
    for f in stats["files"]:
        print(f"   → {f}")
    print("=" * 60)


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return

    if sys.argv[1] == "--list":
        asyncio.run(list_projects())
        return

    try:
        project_id = int(sys.argv[1])
    except ValueError:
        print(f"❌ 无效的项目 ID: {sys.argv[1]}")
        print("   使用 --list 查看所有项目，或 --help 查看帮助。")
        return

    # Parse options
    split = "--split" in sys.argv
    output_dir = "."
    if "-o" in sys.argv:
        idx = sys.argv.index("-o")
        if idx + 1 < len(sys.argv):
            output_dir = sys.argv[idx + 1]

    print(f"\n📝 正在导出项目 {project_id}...\n")

    stats = asyncio.run(export_novel(project_id, output_dir, split))

    if "error" not in stats:
        print_summary(stats)


if __name__ == "__main__":
    main()
