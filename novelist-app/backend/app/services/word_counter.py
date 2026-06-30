"""Chinese character counting — adapted from the original check_chapter_wordcount.py."""

import re
from pathlib import Path

# Unicode ranges for Chinese characters
CJK_RANGES = [
    (0x4E00, 0x9FFF),    # CJK Unified Ideographs
    (0x3400, 0x4DBF),    # CJK Unified Ideographs Extension A
    (0x20000, 0x2A6DF),  # CJK Unified Ideographs Extension B
    (0x2A700, 0x2B73F),  # CJK Unified Ideographs Extension C
    (0x2B740, 0x2B81F),  # CJK Unified Ideographs Extension D
    (0x2B820, 0x2CEAF),  # CJK Unified Ideographs Extension E
    (0xF900, 0xFAFF),    # CJK Compatibility Ideographs
]


def is_chinese_char(char: str) -> bool:
    """Check if a character is a Chinese character."""
    code = ord(char)
    return any(low <= code <= high for low, high in CJK_RANGES)


def strip_markdown(text: str) -> str:
    """Remove Markdown syntax to get clean text."""
    # Remove headers
    text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)
    # Remove bold/italic
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
    text = re.sub(r'\*(.+?)\*', r'\1', text)
    text = re.sub(r'~~(.+?)~~', r'\1', text)
    # Remove inline code
    text = re.sub(r'`([^`]+)`', r'\1', text)
    # Remove links
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
    # Remove images
    text = re.sub(r'!\[([^\]]*)\]\([^)]+\)', '', text)
    # Remove blockquotes
    text = re.sub(r'^>\s+', '', text, flags=re.MULTILINE)
    # Remove horizontal rules
    text = re.sub(r'^[-*_]{3,}\s*$', '', text, flags=re.MULTILINE)
    # Remove list markers
    text = re.sub(r'^[\s]*[-\*\+]\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'^[\s]*\d+\.\s+', '', text, flags=re.MULTILINE)
    return text


def count_chinese_chars(text: str) -> int:
    """Count Chinese characters in text after stripping Markdown."""
    clean = strip_markdown(text)
    return sum(1 for char in clean if is_chinese_char(char))


def check_chapter_wordcount(content: str, min_words: int = 3000) -> dict:
    """Check chapter word count and return a result dict.

    Returns:
        dict with keys: count, min_required, passed, status
    """
    count = count_chinese_chars(content)
    return {
        "count": count,
        "min_required": min_words,
        "passed": count >= min_words,
        "status": "pass" if count >= min_words else "fail",
    }
