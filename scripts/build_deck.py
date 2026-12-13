"""Build and verify the Minna no Nihongo Anki (.apkg) deck.

Usage:
  python scripts/build_deck.py --lessons 1-33 --output dist/Minna_no_Nihongo_RU.apkg
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import tempfile
import zipfile
import zlib
from pathlib import Path

import genanki

ROOT_DIR = Path(__file__).resolve().parent.parent
LESSONS_DIR = ROOT_DIR / "data" / "lessons"
TEMPLATES_DIR = ROOT_DIR / "templates"
AUDIO_DIR = ROOT_DIR / "audio_cache"
DIST_DIR = ROOT_DIR / "dist"

MODEL_ID = 1739204811
GUID_NAMESPACE = "minna-no-nihongo-ru-v1"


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


def deterministic_deck_id(deck_name: str) -> int:
    crc = zlib.crc32(deck_name.encode("utf-8")) & 0x7FFFFFFF
    return 1000000000 + (crc % 1000000000)


def get_subdeck_name(lesson_num: int) -> str:
    part = "Part 1 (Уроки 1–25)" if lesson_num <= 25 else "Part 2 (Уроки 26–50)"
    return f"Minna no Nihongo::{part}::Урок {lesson_num:02d}"


def build_model() -> genanki.Model:
    front_html = (TEMPLATES_DIR / "front.html").read_text(encoding="utf-8")
    back_html = (TEMPLATES_DIR / "back.html").read_text(encoding="utf-8")
    style_css = (TEMPLATES_DIR / "style.css").read_text(encoding="utf-8")

    return genanki.Model(
        MODEL_ID,
        "Minna no Nihongo (RU + Furigana + Audio)",
        fields=[
            {"name": "WordId"},
            {"name": "Lesson"},
            {"name": "Word"},
            {"name": "WordFurigana"},
            {"name": "Reading"},
            {"name": "MeaningRu"},
            {"name": "Sentence"},
            {"name": "SentenceFurigana"},
            {"name": "SentenceRu"},
            {"name": "Audio"},
            {"name": "Notes"},
        ],
        templates=[
            {
                "name": "Recognition (JP -> RU)",
                "qfmt": front_html,
                "afmt": back_html,
            }
        ],
        css=style_css,
    )


def verify_apkg(apkg_path: Path, expected_notes: int, expected_audio: int, expected_lessons: list[int]) -> None:
    with zipfile.ZipFile(apkg_path, "r") as zf:
        names = set(zf.namelist())
        assert "collection.anki2" in names, "Missing collection.anki2 in .apkg"
        assert "media" in names, "Missing media manifest in .apkg"

        media_map = json.loads(zf.read("media").decode("utf-8"))
        assert len(media_map) == expected_audio, f"Media count {len(media_map)} != {expected_audio}"
        for k in media_map.keys():
            assert k in names, f"Missing media file key '{k}' in .apkg"
            assert zf.getinfo(k).file_size > 0, f"Empty media file '{k}' in .apkg"

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "collection.anki2"
            db_path.write_bytes(zf.read("collection.anki2"))
            conn = sqlite3.connect(db_path)
            cur = conn.cursor()
            note_count = cur.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
            card_count = cur.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
            col_row = cur.execute("SELECT models, decks FROM col").fetchone()
            sample_flds = cur.execute("SELECT flds FROM notes LIMIT 3").fetchall()
            conn.close()

        assert note_count == expected_notes, f"Notes count {note_count} != {expected_notes}"
        assert card_count == expected_notes, f"Cards count {card_count} != {expected_notes}"

        models = json.loads(col_row[0])
        decks = json.loads(col_row[1])

        model = models[str(MODEL_ID)]
        css = model["css"]
        assert ".nightMode" in css and ".night_mode" in css, "Missing nightMode/night_mode CSS"
        assert "#ffffff" in css.lower() and "#000000" in css.lower(), "Missing strict black/white colors in CSS"

        deck_names = {d["name"] for d in decks.values()}
        for n in expected_lessons:
            expected_name = get_subdeck_name(n)
            assert expected_name in deck_names, f"Missing subdeck: {expected_name}"

        for (flds,) in sample_flds:
            assert "[sound:" in flds or expected_audio == 0, "Sample note missing [sound:...]"

    print(
        f"APKG VERIFIED: {apkg_path.name} | notes={note_count} | cards={card_count} | "
        f"media={len(media_map)} | decks={len(expected_lessons)} | size={apkg_path.stat().st_size / (1024*1024):.2f} MB"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Minna no Nihongo .apkg deck.")
    parser.add_argument("--lessons", default="1-33", help="Lesson range/list (e.g. '1-33', 'all').")
    parser.add_argument("--output", default=str(DIST_DIR / "Minna_no_Nihongo_RU.apkg"), help="Output .apkg path.")
    parser.add_argument("--skip-audio", action="store_true", help="Build without bundling MP3 files (for testing).")
    args = parser.parse_args()

    lesson_nums = parse_lessons_arg(args.lessons)
    model = build_model()

    decks: list[genanki.Deck] = []
    media_files: list[str] = []
    lesson_stats: list[dict] = []
    included_lessons: list[int] = []
    total_notes = 0

    for n in lesson_nums:
        lesson_path = LESSONS_DIR / f"lesson_{n:02d}.json"
        if not lesson_path.exists():
            continue
        entries = json.loads(lesson_path.read_text(encoding="utf-8"))
        if not entries:
            continue

        deck_name = get_subdeck_name(n)
        deck = genanki.Deck(deterministic_deck_id(deck_name), deck_name)
        part_tag = "part1" if n <= 25 else "part2"
        lesson_tag = f"lesson_{n:02d}"

        for entry in entries:
            audio_tag = ""
            if not args.skip_audio:
                audio_path = AUDIO_DIR / entry["audio_file"]
                if not audio_path.exists():
                    raise FileNotFoundError(f"Missing audio file: {audio_path}")
                media_files.append(str(audio_path))
                audio_tag = f"[sound:{entry['audio_file']}]"

            note = genanki.Note(
                model=model,
                fields=[
                    entry["word_id"],
                    f"Урок {n:02d}",
                    entry["word"],
                    entry["word_furigana"],
                    entry["reading"],
                    entry["meaning_ru"],
                    entry["sentence"],
                    entry["sentence_furigana"],
                    entry["sentence_ru"],
                    audio_tag,
                    entry.get("notes", ""),
                ],
                guid=genanki.guid_for(GUID_NAMESPACE, entry["word_id"]),
                tags=["minna_no_nihongo", part_tag, lesson_tag],
            )
            deck.add_note(note)

        decks.append(deck)
        included_lessons.append(n)
        total_notes += len(entries)
        lesson_stats.append({"lesson": n, "words": len(entries), "deck_name": deck_name})

    if not decks:
        raise RuntimeError("No lessons found to build deck.")

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pkg = genanki.Package(decks)
    pkg.media_files = media_files
    pkg.write_to_file(str(out_path))

    verify_apkg(out_path, total_notes, len(media_files), included_lessons)

    stats_path = out_path.parent / "deck_stats.json"
    stats_path.write_text(
        json.dumps(
            {
                "total_lessons": len(included_lessons),
                "total_words": total_notes,
                "total_audio": len(media_files),
                "apkg_bytes": out_path.stat().st_size,
                "lessons": lesson_stats,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
