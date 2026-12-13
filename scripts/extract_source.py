"""Extract Minna no Nihongo vocabulary from MinnaNoDS YAML into per-lesson JSON files.

Usage:
  python scripts/extract_source.py --lessons 1-33 --edition 2
  python scripts/extract_source.py --scaffold-template 34
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import requests
import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
SOURCE_URL = "https://raw.githubusercontent.com/vitto4/MinnaNoDS/main/minna-no-ds.yaml"
SOURCE_YAML = ROOT_DIR / "data" / "source" / "minna-no-ds.yaml"
RAW_LESSONS_DIR = ROOT_DIR / "data" / "raw_lessons"
LESSONS_DIR = ROOT_DIR / "data" / "lessons"


def parse_lessons_arg(spec: str) -> list[int]:
    """Parse lesson specifier like '1-33', '34', '1,3,5-7', or 'all'."""
    spec = spec.strip().lower()
    if spec == "all":
        return list(range(1, 51))
    lessons: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_s, end_s = part.split("-", 1)
            start, end = int(start_s), int(end_s)
            if start > end:
                raise ValueError(f"Invalid lesson range: {part}")
            lessons.update(range(start, end + 1))
        else:
            lessons.add(int(part))
    result = sorted(lessons)
    for n in result:
        if not 1 <= n <= 50:
            raise ValueError(f"Lesson number out of range (1..50): {n}")
    return result


def ensure_source_yaml(force_download: bool = False) -> Path:
    """Download minna-no-ds.yaml if missing or when force_download is True."""
    SOURCE_YAML.parent.mkdir(parents=True, exist_ok=True)
    if SOURCE_YAML.exists() and not force_download:
        return SOURCE_YAML
    print(f"Downloading {SOURCE_URL} ...")
    resp = requests.get(SOURCE_URL, timeout=60)
    resp.raise_for_status()
    SOURCE_YAML.write_bytes(resp.content)
    print(f"Saved {SOURCE_YAML} ({SOURCE_YAML.stat().st_size:,} bytes)")
    return SOURCE_YAML


def load_yaml_dataset(yaml_path: Path) -> dict[str, Any]:
    """Load YAML dataset safely."""
    with yaml_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError("Unexpected YAML structure: root is not a mapping")
    return data


def extract_lesson_entries(
    data: dict[str, Any], lesson_num: int, edition: int | None
) -> list[dict[str, Any]]:
    """Extract raw word entries for one lesson, optionally filtered by edition."""
    key = f"lesson-{lesson_num:02d}"
    raw_items = data.get(key, [])
    if not isinstance(raw_items, list):
        raise ValueError(f"Unexpected entries for {key}")

    extracted: list[dict[str, Any]] = []
    idx = 0
    for item in raw_items:
        editions = item.get("edition") or []
        if edition is not None and edition not in editions:
            continue
        idx += 1
        kanji = item.get("kanji")
        kana = (item.get("kana") or "").strip()
        romaji = (item.get("romaji") or "").strip()
        meaning = item.get("meaning") or {}
        meaning_en = (meaning.get("en") or "").strip() if isinstance(meaning, dict) else ""

        extracted.append(
            {
                "word_id": f"L{lesson_num:02d}-{idx:03d}",
                "lesson": lesson_num,
                "index": idx,
                "source_id": item.get("id"),
                "edition": editions,
                "kanji": kanji.strip() if isinstance(kanji, str) else None,
                "kana": kana,
                "romaji": romaji,
                "meaning_en": meaning_en,
            }
        )
    return extracted


def scaffold_lesson_template(
    data: dict[str, Any], lesson_num: int, edition: int | None
) -> Path:
    """Create an editable lesson_XX.json stub for future lessons (e.g., 34-50)."""
    LESSONS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = LESSONS_DIR / f"lesson_{lesson_num:02d}.json"
    if out_path.exists():
        print(f"Skipping scaffold: {out_path} already exists.")
        return out_path

    raw_entries = extract_lesson_entries(data, lesson_num, edition)
    stub_entries = []
    for entry in raw_entries:
        display_word = entry["kanji"] if entry["kanji"] else entry["kana"]
        stub_entries.append(
            {
                "word_id": entry["word_id"],
                "lesson": lesson_num,
                "index": entry["index"],
                "word": display_word,
                "word_furigana": display_word,
                "reading": entry["kana"],
                "meaning_ru": f"TODO: {entry['meaning_en']}",
                "sentence": "",
                "sentence_furigana": "",
                "sentence_ru": "",
                "audio_file": f"mnh_l{lesson_num:02d}_{entry['index']:03d}_sent.mp3",
                "notes": "",
            }
        )

    out_path.write_text(
        json.dumps(stub_entries, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Scaffolded {out_path} ({len(stub_entries)} words)")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract Minna no Nihongo raw lessons.")
    parser.add_argument(
        "--lessons",
        default="1-33",
        help="Lesson range/list (e.g. '1-33', '34', '34-50', 'all').",
    )
    parser.add_argument(
        "--edition",
        type=int,
        default=2,
        help="Textbook edition filter (1 or 2, default: 2). Use 0 for all editions.",
    )
    parser.add_argument(
        "--force-download",
        action="store_true",
        help="Re-download minna-no-ds.yaml even if cached.",
    )
    parser.add_argument(
        "--scaffold-template",
        type=str,
        default="",
        help="Optional lesson(s) to scaffold editable data/lessons/lesson_XX.json stubs (e.g. '34' or '34-50').",
    )
    args = parser.parse_args()

    yaml_path = ensure_source_yaml(force_download=args.force_download)
    data = load_yaml_dataset(yaml_path)
    edition_filter = None if args.edition == 0 else args.edition

    if args.scaffold_template:
        for lesson_num in parse_lessons_arg(args.scaffold_template):
            scaffold_lesson_template(data, lesson_num, edition_filter)
        return

    RAW_LESSONS_DIR.mkdir(parents=True, exist_ok=True)
    lesson_nums = parse_lessons_arg(args.lessons)
    total_words = 0
    for lesson_num in lesson_nums:
        entries = extract_lesson_entries(data, lesson_num, edition_filter)
        out_path = RAW_LESSONS_DIR / f"lesson_{lesson_num:02d}_raw.json"
        out_path.write_text(
            json.dumps(entries, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        total_words += len(entries)
        print(f"lesson_{lesson_num:02d}_raw.json: {len(entries)} words")

    print(f"Total extracted across {len(lesson_nums)} lesson(s): {total_words} words")


if __name__ == "__main__":
    main()
