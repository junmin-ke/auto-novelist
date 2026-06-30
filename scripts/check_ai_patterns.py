#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI 写作痕迹检测脚本
基于确定性规则（非 ML）检测中文文本中的 AI 写作指纹。

用法:
  python scripts/check_ai_patterns.py <文件路径>
  python scripts/check_ai_patterns.py <文件路径> --threshold strict
  python scripts/check_ai_patterns.py --stdin          # 从标准输入读取

输出:
  - 逐项检测结果
  - 通过(exit 0) / 警示(exit 1) / 阻断(exit 2) 三级判定

参考: references/guides/anti-ai-writing.md
"""

import re
import sys
from collections import Counter
from pathlib import Path

# Fix Windows console encoding
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


# ── 检测规则 ──

def count_chinese_chars(text: str) -> int:
    """统计中文字符数（仅汉字，不含标点）"""
    return len(re.findall(r"[一-鿿]", text))


def check_not_a_but_b(text: str) -> dict:
    """检测 '不是A，而是B' / '不是A，而是B' 句式"""
    patterns = [
        r"不是.{1,20}而是.{1,30}",
        r"并非.{1,20}而是.{1,30}",
        r"不是.{1,20}而是.{1,30}",
    ]
    count = 0
    examples = []
    for p in patterns:
        matches = re.findall(p, text)
        count += len(matches)
        examples.extend(matches[:3])
    return {
        "name": "「不是A而是B」句式",
        "count": count,
        "threshold": 0,
        "level": "blocking",
        "passed": count == 0,
        "examples": examples[:3],
    }


def check_em_dash(text: str) -> dict:
    """检测破折号密度"""
    chinese_chars = max(count_chinese_chars(text), 1)
    count = text.count("——") + text.count("—")
    density = round(count / (chinese_chars / 1000), 1)
    strict = count <= 2
    moderate = count <= 5
    return {
        "name": "破折号密度",
        "count": count,
        "threshold": "≤ 2个/章(strict) / ≤ 5个/章(moderate)",
        "level": "blocking" if not strict else "advisory",
        "passed": strict,
        "density_per_1k": density,
        "examples": [],
    }


def check_short_sentence_run(text: str) -> dict:
    """检测连续短叙述句（≥6句连续，每句≤15字且无对话标记）"""
    # Split into sentences by Chinese punctuation
    sentences = re.split(r"[。！？；\n]+", text)
    runs = []
    current_run = []
    for s in sentences:
        s = s.strip()
        if not s:
            if len(current_run) >= 6:
                runs.append(current_run[:])
            current_run = []
            continue
        # Short = ≤15 Chinese chars, no dialogue markers
        cn_count = count_chinese_chars(s)
        has_dialogue = any(m in s for m in ["「", "」", """, """, "：", "说", "道", "问", "喊"])
        if cn_count <= 15 and not has_dialogue and cn_count > 0:
            current_run.append(s[:30])
        else:
            if len(current_run) >= 6:
                runs.append(current_run[:])
            current_run = []
    if len(current_run) >= 6:
        runs.append(current_run)

    return {
        "name": "连续短叙述句（≥6句）",
        "count": len(runs),
        "threshold": 0,
        "level": "advisory",
        "passed": len(runs) == 0,
        "examples": [" → ".join(run[:6]) for run in runs[:2]],
    }


def check_long_paragraph(text: str) -> dict:
    """检测单段过长（>200字）"""
    paragraphs = text.split("\n\n")
    long_ones = []
    for i, p in enumerate(paragraphs):
        p = p.strip()
        if not p:
            continue
        # Strip markdown formatting
        clean = re.sub(r"[#*>`\-\[\]()]", "", p)
        cn = count_chinese_chars(clean)
        if cn > 200:
            long_ones.append({"para_index": i, "chars": cn, "preview": clean[:50] + "..."})

    return {
        "name": "单段过长（>200字）",
        "count": len(long_ones),
        "threshold": 0,
        "level": "advisory",
        "passed": len(long_ones) == 0,
        "examples": [f"段落{i+1}: {p['chars']}字" for i, p in enumerate(long_ones[:3])],
    }


def check_chapter_end_sentiment(text: str) -> dict:
    """检测章末总结升华句"""
    # Get last 300 chars
    tail = text[-300:] if len(text) > 300 else text
    # Get last few sentences
    last_sentences = re.split(r"[。！？\n]+", tail)
    last_sentences = [s.strip() for s in last_sentences if s.strip()][-5:]

    patterns = [
        r"^(这|那)(就是|便是|才是|正是)",
        r"^(或许|也许|大概|可能).{1,20}(吧|呢|罢)",
        r"^(原来|终究|到底|毕竟).{3,30}",
        r"^(从此|此后|自此).{5,30}",
        r"这一刻.{1,30}(明白|懂得|知道|意识到)",
        r"(人生|命运|世界|爱情|生命).{1,20}(就是|便是|不过|从来)",
    ]

    found = []
    for s in last_sentences:
        for p in patterns:
            if re.search(p, s):
                found.append(s[:60])

    return {
        "name": "章尾总结升华句",
        "count": len(found),
        "threshold": 0,
        "level": "blocking",
        "passed": len(found) == 0,
        "examples": found[:3],
    }


def check_triple_parallel(text: str) -> dict:
    """检测三连排比（句末连续三个结构相同的短语）"""
    # Pattern: X的Y，X的Y，X的Y or A是B，A是C，A是D
    patterns = [
        r"(.{2,8})的(.{2,8})[，,]\1的(.{2,8})[，,]\1的(.{2,8})",
        r"(.{2,6})是(.{2,10})[，,].{2,6}是.{2,10}[，,].{2,6}是.{2,10}",
        r"(.{2,6})了(.{2,8})[，,]\1了(.{2,8})[，,]\1了(.{2,8})",
    ]
    count = 0
    examples = []
    for p in patterns:
        matches = re.findall(p, text)
        count += len(matches)
        for m in matches[:2]:
            examples.append("…".join(m[:3]) if isinstance(m, tuple) else str(m)[:60])

    return {
        "name": "三连排比堆叠",
        "count": count,
        "threshold": 0,
        "level": "advisory",
        "passed": count == 0,
        "examples": examples[:3],
    }


def check_adverb_density(text: str) -> dict:
    """检测弱化副词密度"""
    adverbs = ["很", "非常", "十分", "极其", "格外", "特别", "相当", "尤为"]
    chinese_chars = max(count_chinese_chars(text), 1)
    total = 0
    found = Counter()
    for adv in adverbs:
        c = text.count(adv)
        total += c
        if c > 0:
            found[adv] = c
    density = round(total / (chinese_chars / 1000), 1)
    strict = density <= 3
    return {
        "name": "弱化副词密度",
        "count": total,
        "threshold": "≤ 3个/千字",
        "level": "blocking" if not strict else "advisory",
        "passed": strict,
        "density_per_1k": density,
        "examples": [f"{k}×{v}" for k, v in found.most_common(5)],
    }


def check_idiom_density(text: str) -> dict:
    """检测四字成语/套话密度"""
    # Match common 4-char idiom patterns
    idiom_patterns = [
        r"心[潮沸澎激][澎湃腾涌]",  # 心潮澎湃 等
        r"[热沸][血沸腾]",
        r"[坚坚][定不移]",
        r"[悠闲][然自得]",
        r"[不假][思索]",
        r"[异口][同声]",
        r"[情不][自禁]",
        r"[迫不][及待]",
        r"[理所][当然]",
        r"[显而][易见]",
        r"[不约][而同]",
        r"[目不][转睛]",
        r"[感同][身受]",
        r"[深不][可测]",
        r"[无以][复加]",
        r"[浑然][天成]",
        r"[无以][伦比]",
    ]
    total = 0
    for p in idiom_patterns:
        matches = re.findall(p, text)
        total += len(matches)

    chinese_chars = max(count_chinese_chars(text), 1)
    density = round(total / (chinese_chars / 1000), 1)
    strict = density <= 2

    return {
        "name": "四字套话密度",
        "count": total,
        "threshold": "≤ 2个/千字",
        "level": "advisory",
        "passed": strict,
        "density_per_1k": density,
        "examples": [],
    }


def check_consecutive_psych(text: str) -> dict:
    """检测连续心理描写（≥3句连续内心活动）"""
    # Split into paragraphs and sentences
    paragraphs = text.split("\n\n")
    psych_markers = ["想", "觉得", "感觉", "知道", "明白", "意识到", "心里", "内心", "或许", "也许"]
    runs = []
    for pi, para in enumerate(paragraphs):
        sentences = re.split(r"[。！？]+", para)
        current = []
        for s in sentences:
            s = s.strip()
            if not s:
                continue
            if any(m in s for m in psych_markers) and count_chinese_chars(s) > 5:
                current.append(s[:40])
            else:
                if len(current) >= 3:
                    runs.append(current[:])
                current = []
        if len(current) >= 3:
            runs.append(current[:])

    return {
        "name": "连续心理描写（≥3句）",
        "count": len(runs),
        "threshold": 0,
        "level": "advisory",
        "passed": len(runs) == 0,
        "examples": [" → ".join(run[:3]) for run in runs[:2]],
    }


def check_body_reaction_coverage(text: str) -> dict:
    """检测身体反应描写覆盖率（每千字至少1处）"""
    body_parts = [
        "手", "眼", "嘴唇", "喉咙", "肩膀", "背", "腿", "脚", "胸口", "肚子",
        "指尖", "眉头", "牙", "脖子", "耳朵", "鼻", "舌", "指节", "太阳穴",
    ]
    reaction_verbs = ["抖", "颤", "僵", "紧", "松", "疼", "麻", "酸", "凉", "热", "跳", "缩", "掐", "攥", "扣"]

    chinese_chars = max(count_chinese_chars(text), 1)
    count = 0
    for bp in body_parts:
        for rv in reaction_verbs:
            count += len(re.findall(bp + rv, text))

    density = round(count / (chinese_chars / 1000), 1)
    passed = density >= 1

    return {
        "name": "身体反应描写覆盖率",
        "count": count,
        "threshold": "≥ 1处/千字",
        "level": "advisory",
        "passed": passed,
        "density_per_1k": density,
        "examples": [],
    }


def check_dialogue_ratio(text: str) -> dict:
    """估算对话占比"""
    lines = text.split("\n")
    # Dialogue markers: Chinese quotes, colon+newline patterns
    dialogue_markers = ["“", "”", "「", "」", "："]
    dialogue_lines = sum(
        1 for line in lines
        if line.strip() and any(m in line for m in dialogue_markers)
    )

    total_lines = max(len([l for l in lines if l.strip()]), 1)
    ratio = round(dialogue_lines / total_lines * 100)

    # 30-50% is ideal range
    passed = 25 <= ratio <= 55

    return {
        "name": "对话占比（行数估算）",
        "count": dialogue_lines,
        "threshold": "30-50%",
        "level": "advisory",
        "passed": passed,
        "ratio": f"{ratio}%",
        "examples": [],
    }


# ── 主检测流程 ──

ALL_CHECKS = [
    check_not_a_but_b,         # blocking
    check_chapter_end_sentiment,  # blocking
    check_adverb_density,      # blocking if >3/k
    check_em_dash,             # blocking if >2/ch
    check_triple_parallel,     # advisory
    check_short_sentence_run,  # advisory
    check_long_paragraph,      # advisory
    check_consecutive_psych,   # advisory
    check_idiom_density,       # advisory
    check_body_reaction_coverage,  # advisory
    check_dialogue_ratio,      # advisory
]


def analyze_text(text: str) -> dict:
    """Run all checks on text and return results."""
    results = []
    blocking_fails = 0
    advisory_fails = 0

    for check_fn in ALL_CHECKS:
        result = check_fn(text)
        results.append(result)
        if not result["passed"]:
            if result["level"] == "blocking":
                blocking_fails += 1
            else:
                advisory_fails += 1

    # Determine overall verdict
    if blocking_fails > 0:
        verdict = "blocking"
        emoji = "🔴"
        exit_code = 2
    elif advisory_fails >= 4:
        verdict = "warning"
        emoji = "🟠"
        exit_code = 1
    elif advisory_fails >= 2:
        verdict = "mild"
        emoji = "🟡"
        exit_code = 1
    else:
        verdict = "clean"
        emoji = "🟢"
        exit_code = 0

    return {
        "results": results,
        "verdict": verdict,
        "emoji": emoji,
        "exit_code": exit_code,
        "blocking_fails": blocking_fails,
        "advisory_fails": advisory_fails,
        "total_chars": count_chinese_chars(text),
    }


def print_report(analysis: dict):
    """Print a human-readable report."""
    total = len(analysis["results"])
    blocking = analysis["blocking_fails"]
    advisory = analysis["advisory_fails"]
    passed = total - blocking - advisory

    print()
    print("=" * 65)
    print(f"  AI 写作痕迹检测报告 — {analysis['emoji']} {analysis['verdict'].upper()}")
    print(f"  总字数: {analysis['total_chars']:,} | "
          f"阻断: {blocking} | 警示: {advisory} | 通过: {passed}")
    print("=" * 65)

    # Print blocking issues first
    blocking_results = [r for r in analysis["results"] if r["level"] == "blocking"]
    if blocking_results:
        print(f"\n{'─' * 50}")
        print("  🔴 阻断项（必须修复）")
        print(f"{'─' * 50}")
        for r in blocking_results:
            icon = "✅" if r["passed"] else "❌"
            extra = ""
            if "density_per_1k" in r:
                extra = f" ({r['density_per_1k']}/千字)"
            print(f"\n  {icon} {r['name']}: {r['count']}{extra}")
            print(f"     阈值: {r['threshold']}")
            if r["examples"]:
                for ex in r["examples"]:
                    print(f"     → {ex}")

    # Then advisory
    advisory_results = [r for r in analysis["results"] if r["level"] == "advisory"]
    if advisory_results:
        print(f"\n{'─' * 50}")
        print("  🟡 警示项（建议修改）")
        print(f"{'─' * 50}")
        for r in advisory_results:
            icon = "✅" if r["passed"] else "⚠️"
            extra = ""
            if "density_per_1k" in r:
                extra = f" ({r['density_per_1k']}/千字)"
            if "ratio" in r:
                extra = f" ({r['ratio']})"
            print(f"\n  {icon} {r['name']}: {r['count']}{extra}")
            print(f"     阈值: {r['threshold']}")
            if r["examples"]:
                for ex in r["examples"][:2]:
                    print(f"     → {ex}")

    # Summary
    print(f"\n{'─' * 50}")
    if analysis["verdict"] == "clean":
        print("  ✅ 未检测到明显 AI 写作痕迹")
    elif analysis["verdict"] == "mild":
        print("  ⚠️ 存在轻微 AI 痕迹，建议针对性修改警示项")
    elif analysis["verdict"] == "warning":
        print("  ⚠️ AI 痕迹较明显，建议执行三遍去 AI 味法")
    else:
        print("  🚫 检测到严重 AI 写作痕迹，必须重写")
        print("     参考: references/guides/anti-ai-writing.md")
    print(f"{'─' * 50}\n")


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return

    if sys.argv[1] == "--stdin":
        text = sys.stdin.read()
    else:
        filepath = Path(sys.argv[1])
        if not filepath.exists():
            print(f"❌ 文件不存在: {filepath}")
            sys.exit(1)
        text = filepath.read_text(encoding="utf-8")

    if not text.strip():
        print("⚠️ 输入为空")
        sys.exit(0)

    analysis = analyze_text(text)
    print_report(analysis)
    sys.exit(analysis["exit_code"])


if __name__ == "__main__":
    main()
