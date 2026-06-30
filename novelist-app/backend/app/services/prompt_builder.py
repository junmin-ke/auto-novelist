"""Build system prompts from the existing guide files."""

import os
from functools import lru_cache
from pathlib import Path

from app.config import GUIDES_DIR


def _read_guide(filename: str) -> str:
    """Read a guide markdown file and return its content."""
    filepath = GUIDES_DIR / filename
    if filepath.exists():
        return filepath.read_text(encoding="utf-8")
    return ""


@lru_cache(maxsize=1)
def load_all_guides() -> dict[str, str]:
    """Load all guide files and return a dict of name -> content."""
    guides = {}
    if GUIDES_DIR.exists():
        for f in GUIDES_DIR.glob("*.md"):
            guides[f.stem] = f.read_text(encoding="utf-8")
    return guides


# ── System prompt builders for different tasks ──

def build_chapter_writing_prompt(
    genre: str,
    tone: str = "",
    perspective: str = "",
    style_references: str = "",
    min_words: int = 3000,
) -> str:
    """Build the system prompt for chapter writing — always loaded guides."""
    guides = [
        "chapter-guide",
        "hook-techniques",
        "dialogue-writing",
        "content-expansion",
    ]

    prompt_parts = [
        "# 你的角色",
        "你是一位经验丰富的中文小说作家，擅长创作引人入胜的章节。",
        "",
        "# 黄金法则",
        "1. 展示而非讲述（Show, don't tell）",
        "2. 冲突驱动情节（Conflict drives plot）",
        "3. 悬念架接章节（Suspense bridges chapters）",
        "",
    ]

    # Add genre context
    if genre:
        prompt_parts.extend([
            f"## 题材：{genre}",
            f"你正在创作一部{genre}题材的小说。请严格遵循该题材的写作惯例和读者期待。",
            "",
        ])

    if tone:
        prompt_parts.append(f"## 基调：{tone}")
    if perspective:
        prompt_parts.append(f"## 视角：{perspective}")
    if style_references:
        prompt_parts.append(f"## 风格参考：{style_references}")

    # Load and append each guide
    all_guides = load_all_guides()
    for guide_name in guides:
        content = all_guides.get(guide_name, "")
        if content:
            # Remove the first heading to avoid nesting issues
            lines = content.split("\n")
            # Skip the first heading line
            start = 0
            for i, line in enumerate(lines):
                if line.startswith("# ") and i > 0:
                    start = i
                    break
            prompt_parts.append("\n".join(lines[start:] if start else lines))
            prompt_parts.append("")

    # Chapter template
    prompt_parts.extend([
        "## 章节格式要求",
        f"1. 章节开头：50-150字的开篇钩子（从hook-techniques中选择一种）",
        f"2. 正文：{min_words}字以上，至少2个张力高峰，对话占比30%以上，至少1个意外转折",
        "3. 章节结尾：悬念钩子（从hook-techniques的13种类型中选择一种）",
        "4. 人物一致性：保持人物性格、语言风格前后统一",
        "",
        "## 去AI味要求",
        "- 减少形容词堆砌",
        "- 打破四字格惯性",
        "- 增加口语化对白",
        "- 变化句式节奏",
        "- 具象化细节",
        "",
        "请直接输出章节内容，不需要额外的开场白或解释。",
    ])

    return "\n".join(prompt_parts)


def build_outline_generation_prompt(genre: str, total_chapters: int) -> str:
    """Build the system prompt for outline generation."""
    guides = ["plot-structures", "outline-template"]

    prompt_parts = [
        "# 你的角色",
        "你是一位资深的小说大纲策划师。",
        f"请为一部{genre}题材的小说创建{total_chapters}章的详细大纲。",
        "",
        "## 要求",
        "- 每章包含：标题、核心事件、与上一章的关联、开篇钩子类型、悬念类型",
        "- 遵循三幕结构（开端25% / 发展50% / 结局25%）",
        "- 每章结尾必须有悬念钩子",
        "- 确保情节有张有弛，节奏变化合理",
        "",
    ]

    all_guides = load_all_guides()
    for guide_name in guides:
        content = all_guides.get(guide_name, "")
        if content:
            prompt_parts.append(content)
            prompt_parts.append("")

    prompt_parts.append("请以JSON数组格式输出，每个元素包含chapter_number, title, core_event, hook_type, suspense_type字段。")

    return "\n".join(prompt_parts)


def build_character_generation_prompt(genre: str, protagonist_info: str) -> str:
    """Build the system prompt for character generation."""
    guides = ["character-building", "character-template"]

    prompt_parts = [
        "# 你的角色",
        "你是一位专业的小说人物设计师。",
        f"请为一部{genre}题材的小说创建人物档案。",
        "",
    ]

    if protagonist_info:
        prompt_parts.append(f"## 主角信息\n{protagonist_info}")

    all_guides = load_all_guides()
    for guide_name in guides:
        content = all_guides.get(guide_name, "")
        if content:
            prompt_parts.append(content)
            prompt_parts.append("")

    prompt_parts.append(
        "请以JSON格式输出角色列表，每个角色包含以下字段：\n"
        '- name（角色姓名）\n'
        '- role（角色类型：主角/反派/配角）\n'
        '- profile（详细档案对象，必须使用中文key，参考模板中的字段名）：\n'
        '  - "年龄/职业"\n'
        '  - "外貌特征"\n'
        '  - "性格核心"\n'
        '  - "核心价值观"（数组）\n'
        '  - "最大恐惧"\n'
        '  - "致命缺陷"\n'
        '  - "内心渴望"\n'
        '  - "背景故事"\n'
        '  - "MBTI"\n'
        '  - 其他你认为重要的字段\n'
        "- notes（补充说明）\n\n"
        "所有key必须使用中文，不要使用英文key。"
    )

    return "\n".join(prompt_parts)


def build_title_generation_prompt(genre: str, summary: str) -> str:
    """Build the system prompt for title generation."""
    all_guides = load_all_guides()
    title_guide = all_guides.get("title-guide", "")

    return f"""# 你的角色
你是一位专业的小说命名策划师。

## 题材
{genre}

## 创意概要
{summary}

{title_guide}

请生成5个候选书名，每个使用不同的创作技巧。以JSON数组格式输出。
每个元素包含 title 和 technique 字段。"""
