"""Validate enriched lesson JSON files against raw source lessons and furigana/Russian rules.

Usage:
  python scripts/validate_data.py --lessons 1-33
  python scripts/validate_data.py --lesson 1
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_LESSONS_DIR = ROOT_DIR / "data" / "raw_lessons"
LESSONS_DIR = ROOT_DIR / "data" / "lessons"

KANJI_RE = re.compile(r"[\u4e00-\u9fff々〆ヵヶ]")
CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")
KANA_READING_RE = re.compile(r"^[\u3040-\u30ffー・\s]+$")
RUBY_BLOCK_RE = re.compile(r"<ruby>(.*?)<rt>(.*?)</rt></ruby>", re.DOTALL)
RT_REMOVE_RE = re.compile(r"<rt>.*?</rt>", re.DOTALL)
HTML_TAG_RE = re.compile(r"<[^>]+>")


def parse_lessons_arg(spec: str) -> list[int]:
    spec = spec.strip().lower()
    if spec == "all":
        return list(range(1, 51))
    lessons: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            s, e = part.split("-", 1)
            lessons.update(range(int(s), int(e) + 1))
        else:
            lessons.add(int(part))
    return sorted(lessons)


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text)


def validate_ruby_html(field_name: str, html_text: str, plain_expected: str | None = None) -> list[str]:
    """Validate well-formed <ruby>BASE<rt>READING</rt></ruby> with zero unannotated kanji."""
    errors: list[str] = []

    if html_text.count("<ruby>") != html_text.count("</ruby>"):
        errors.append(f"{field_name}: mismatched <ruby>/</ruby> tags")
        return errors
    if html_text.count("<rt>") != html_text.count("</rt>"):
        errors.append(f"{field_name}: mismatched <rt>/</rt> tags")
        return errors

    # Check every ruby block
    pos = 0
    for m in RUBY_BLOCK_RE.finditer(html_text):
        base, rt_text = m.group(1), m.group(2)
        if "<ruby>" in base or "<rt>" in base or "<ruby>" in rt_text or "<rt>" in rt_text:
            errors.append(f"{field_name}: nested <ruby> or <rt> tag in '{m.group(0)}'")
        if not base.strip():
            errors.append(f"{field_name}: empty ruby base")
        if not rt_text.strip():
            errors.append(f"{field_name}: empty <rt> reading for '{base}'")
        elif not KANA_READING_RE.match(rt_text.strip()):
            errors.append(f"{field_name}: non-kana <rt> reading '{rt_text}' for '{base}'")
        pos = m.end()

    # Remove all valid <ruby>...</ruby> blocks and check for leftover tags or bare kanji
    outside_ruby = RUBY_BLOCK_RE.sub("", html_text)
    if "<ruby" in outside_ruby or "</ruby" in outside_ruby or "<rt" in outside_ruby or "</rt" in outside_ruby:
        errors.append(f"{field_name}: malformed ruby/rt tag structure")

    bare_kanji = KANJI_RE.findall(outside_ruby)
    if bare_kanji:
        errors.append(f"{field_name}: unannotated kanji outside <ruby>: {''.join(bare_kanji)}")

    if plain_expected is not None:
        stripped = RT_REMOVE_RE.sub("", html_text)
        stripped = stripped.replace("<ruby>", "").replace("</ruby>", "")
        if normalize_ws(stripped) != normalize_ws(plain_expected):
            errors.append(
                f"{field_name}: stripped text '{stripped}' != plain '{plain_expected}'"
            )

    return errors


def validate_entry(entry: dict[str, Any], expected_lesson: int) -> list[str]:
    errors: list[str] = []
    required_str = [
        "word_id",
        "word",
        "word_furigana",
        "reading",
        "meaning_ru",
        "sentence",
        "sentence_furigana",
        "sentence_ru",
        "audio_file",
    ]
    for k in required_str:
        v = entry.get(k)
        if not isinstance(v, str) or not v.strip():
            errors.append(f"missing/empty '{k}'")

    if entry.get("lesson") != expected_lesson:
        errors.append(f"lesson mismatch: {entry.get('lesson')} != {expected_lesson}")

    if not isinstance(entry.get("index"), int) or entry["index"] < 1:
        errors.append("invalid 'index'")

    if errors:
        return errors

    if HTML_TAG_RE.search(entry["sentence"]):
        errors.append("sentence contains HTML tags")

    if not CYRILLIC_RE.search(entry["meaning_ru"]):
        errors.append("meaning_ru has no Cyrillic characters")

    if not CYRILLIC_RE.search(entry["sentence_ru"]):
        errors.append("sentence_ru has no Cyrillic characters")

    errors.extend(validate_ruby_html("word_furigana", entry["word_furigana"], entry["word"]))
    errors.extend(validate_ruby_html("sentence_furigana", entry["sentence_furigana"], entry["sentence"]))

    return errors


def validate_lesson(lesson_num: int) -> tuple[bool, int, list[str]]:
    raw_path = RAW_LESSONS_DIR / f"lesson_{lesson_num:02d}_raw.json"
    lesson_path = LESSONS_DIR / f"lesson_{lesson_num:02d}.json"
    issues: list[str] = []

    if not raw_path.exists():
        return False, 0, [f"Lesson {lesson_num:02d}: missing raw file {raw_path}"]
    if not lesson_path.exists():
        return False, 0, [f"Lesson {lesson_num:02d}: missing enriched file {lesson_path}"]

    raw_data = json.loads(raw_path.read_text(encoding="utf-8"))
    lesson_data = json.loads(lesson_path.read_text(encoding="utf-8"))

    if not isinstance(lesson_data, list):
        return False, 0, [f"Lesson {lesson_num:02d}: JSON root must be a list"]

    raw_ids = [item["word_id"] for item in raw_data]
    got_ids = [item.get("word_id") for item in lesson_data]

    if len(got_ids) != len(set(got_ids)):
        issues.append(f"Lesson {lesson_num:02d}: duplicate word_id values found")

    missing_ids = [wid for wid in raw_ids if wid not in set(got_ids)]
    extra_ids = [wid for wid in got_ids if wid not in set(raw_ids)]
    if missing_ids:
        issues.append(f"Lesson {lesson_num:02d}: missing {len(missing_ids)} word_id(s): {missing_ids[:10]}")
    if extra_ids:
        issues.append(f"Lesson {lesson_num:02d}: extra {len(extra_ids)} word_id(s): {extra_ids[:10]}")

    for entry in lesson_data:
        wid = entry.get("word_id", "?")
        entry_errors = validate_entry(entry, lesson_num)
        for err in entry_errors:
            issues.append(f"{wid}: {err}")

    return len(issues) == 0, len(lesson_data), issues


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate enriched Minna no Nihongo lessons.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--lessons", default="1-33", help="Lesson range/list (e.g. '1-33', 'all').")
    group.add_argument("--lesson", type=int, help="Single lesson number.")
    args = parser.parse_args()

    lesson_nums = [args.lesson] if args.lesson else parse_lessons_arg(args.lessons)
    total_words = 0
    all_issues: list[str] = []

    for n in lesson_nums:
        ok, count, issues = validate_lesson(n)
        total_words += count
        if not ok:
            all_issues.extend(issues)

    if all_issues:
        print(f"VALIDATION FAILED ({len(all_issues)} issue(s)) across {len(lesson_nums)} lesson(s):")
        for msg in all_issues[:60]:
            print(f"  - {msg}")
        if len(all_issues) > 60:
            print(f"  ... and {len(all_issues) - 60} more.")
        sys.exit(1)

    print(f"VALIDATION PASSED: {len(lesson_nums)} lesson(s), {total_words} words, 0 errors.")


if __name__ == "__main__":
    main()
