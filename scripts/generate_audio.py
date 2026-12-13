"""Generate Japanese sentence MP3 audio files using edge-tts (with gTTS fallback).

Usage:
  python scripts/generate_audio.py --lessons 1-33
  python scripts/generate_audio.py --lessons 1 --limit 3
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
from pathlib import Path

import edge_tts
from gtts import gTTS

ROOT_DIR = Path(__file__).resolve().parent.parent
LESSONS_DIR = ROOT_DIR / "data" / "lessons"
AUDIO_DIR = ROOT_DIR / "audio_cache"

VOICES = ("ja-JP-NanamiNeural", "ja-JP-KeitaNeural")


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


def is_valid_mp3(path: Path) -> bool:
    if not path.exists():
        return False
    size = path.stat().st_size
    if size < 1024:
        return False
    with path.open("rb") as f:
        hdr = f.read(4)
    if len(hdr) < 2:
        return False
    if hdr[:3] == b"ID3":
        return True
    if hdr[0] == 0xFF and (hdr[1] & 0xE0) == 0xE0:
        return True
    return False


async def synth_edge_tts(text: str, out_path: Path, voice: str) -> None:
    tmp_path = out_path.with_suffix(".mp3.tmp")
    communicate = edge_tts.Communicate(text=text, voice=voice)
    await communicate.save(str(tmp_path))
    if not is_valid_mp3(tmp_path):
        tmp_path.unlink(missing_ok=True)
        raise RuntimeError(f"Generated invalid MP3 for {out_path.name}")
    tmp_path.replace(out_path)


def synth_gtts(text: str, out_path: Path) -> None:
    tmp_path = out_path.with_suffix(".mp3.tmp")
    tts = gTTS(text=text, lang="ja")
    tts.save(str(tmp_path))
    if not is_valid_mp3(tmp_path):
        tmp_path.unlink(missing_ok=True)
        raise RuntimeError(f"gTTS generated invalid MP3 for {out_path.name}")
    tmp_path.replace(out_path)


async def generate_one(
    sem: asyncio.Semaphore,
    item: dict,
    voice_override: str | None,
    use_gtts_only: bool,
) -> tuple[str, str]:
    out_path = AUDIO_DIR / item["audio_file"]
    if is_valid_mp3(out_path):
        return item["audio_file"], "cached"

    text = item["sentence"].strip()
    if not text:
        return item["audio_file"], "failed:empty"

    if use_gtts_only:
        async with sem:
            try:
                await asyncio.to_thread(synth_gtts, text, out_path)
                return item["audio_file"], "generated"
            except Exception as exc:
                return item["audio_file"], f"failed:{exc}"

    voice = voice_override or VOICES[(item["index"] - 1) % len(VOICES)]
    async with sem:
        for attempt in range(4):
            try:
                await synth_edge_tts(text, out_path, voice)
                return item["audio_file"], "generated"
            except Exception:
                await asyncio.sleep((2 ** attempt) * 0.6 + random.uniform(0.05, 0.35))

        # Fallback to gTTS if edge-tts fails after retries
        try:
            await asyncio.to_thread(synth_gtts, text, out_path)
            return item["audio_file"], "generated_gtts"
        except Exception as exc:
            return item["audio_file"], f"failed:{exc}"


async def main_async(args: argparse.Namespace) -> int:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    lesson_nums = parse_lessons_arg(args.lessons)

    items: list[dict] = []
    for n in lesson_nums:
        p = LESSONS_DIR / f"lesson_{n:02d}.json"
        if not p.exists():
            continue
        items.extend(json.loads(p.read_text(encoding="utf-8")))

    if args.limit > 0:
        items = items[: args.limit]

    total = len(items)
    if total == 0:
        print("No items found to synthesize.")
        return 1

    sem = asyncio.Semaphore(args.concurrency)
    tasks = [
        asyncio.create_task(generate_one(sem, item, args.voice or None, args.tts == "gtts"))
        for item in items
    ]

    generated = 0
    cached = 0
    failed: list[tuple[str, str]] = []

    for i, coro in enumerate(asyncio.as_completed(tasks), 1):
        fname, status = await coro
        if status == "cached":
            cached += 1
        elif status.startswith("generated"):
            generated += 1
        else:
            failed.append((fname, status))
        if i % 50 == 0 or i == total:
            print(f"Progress: {i}/{total} (generated={generated}, cached={cached}, failed={len(failed)})")

    total_bytes = sum((AUDIO_DIR / it["audio_file"]).stat().st_size for it in items if (AUDIO_DIR / it["audio_file"]).exists())
    print(f"Audio summary: total={total}, generated={generated}, cached={cached}, failed={len(failed)}, size={total_bytes / (1024*1024):.2f} MB")

    if failed:
        print("Failed files (first 20):")
        for fname, err in failed[:20]:
            print(f"  - {fname}: {err}")
        return 1
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate TTS MP3 audio for Minna no Nihongo sentences.")
    parser.add_argument("--lessons", default="1-33", help="Lesson range/list (e.g. '1-33', 'all').")
    parser.add_argument("--voice", default="", help="Optional single edge-tts voice (e.g. ja-JP-NanamiNeural).")
    parser.add_argument("--tts", choices=["edge", "gtts"], default="edge", help="Primary TTS backend.")
    parser.add_argument("--concurrency", type=int, default=6, help="Max concurrent TTS requests.")
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of files to process.")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main_async(args)))


if __name__ == "__main__":
    main()
