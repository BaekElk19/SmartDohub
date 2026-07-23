from __future__ import annotations

import argparse
import os
import site
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


DEFAULT_MODEL = "medium"
DEFAULT_LANG = "zh"
DEFAULT_DEVICE = "cuda"
DEFAULT_COMPUTE_TYPE = "float16"
FALLBACK_DEVICE = "cpu"
FALLBACK_COMPUTE_TYPE = "int8"


@dataclass
class SegmentLine:
    start: float
    end: float
    text: str


def add_windows_cuda_dll_dirs() -> list[Path]:
    if os.name != "nt" or not hasattr(os, "add_dll_directory"):
        return []

    roots: list[Path] = []
    for entry in sys.path:
        if not entry:
            continue
        path = Path(entry)
        if path.exists() and path.is_dir():
            roots.append(path)

    with suppress_exceptions():
        for entry in site.getsitepackages():
            path = Path(entry)
            if path.exists() and path.is_dir():
                roots.append(path)

    added: list[Path] = []
    seen: set[str] = set()
    relative_candidates = [
        Path("nvidia") / "cublas" / "bin",
        Path("nvidia") / "cudnn" / "bin",
        Path("nvidia") / "cuda_runtime" / "bin",
        Path("nvidia") / "cuda_nvrtc" / "bin",
    ]
    for root in roots:
        for relative in relative_candidates:
            candidate = (root / relative).resolve()
            key = str(candidate).lower()
            if key in seen or not candidate.exists():
                continue
            os.environ["PATH"] = str(candidate) + os.pathsep + os.environ.get("PATH", "")
            os.add_dll_directory(str(candidate))
            added.append(candidate)
            seen.add(key)
    return added


class suppress_exceptions:
    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type, exc, tb) -> bool:
        return True


def load_whisper_model_class():
    add_windows_cuda_dll_dirs()
    from faster_whisper import WhisperModel

    return WhisperModel


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Transcribe media files into transcript.md using faster-whisper."
    )
    parser.add_argument("video_path", help="Path to source media file.")
    parser.add_argument("output_dir", help="Directory to write transcript.md into.")
    parser.add_argument("--lang", default=DEFAULT_LANG, help="Language code. Default: zh")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Whisper model. Default: medium")
    parser.add_argument(
        "--device",
        default=DEFAULT_DEVICE,
        help="Device: cuda, cpu, or auto. Default: cuda",
    )
    parser.add_argument(
        "--compute-type",
        default=DEFAULT_COMPUTE_TYPE,
        help="CTranslate2 compute type. Default: float16",
    )
    parser.add_argument(
        "--beam-size",
        type=int,
        default=5,
        help="Beam size. Default: 5",
    )
    parser.add_argument(
        "--no-vad",
        action="store_true",
        help="Disable VAD filtering.",
    )
    parser.add_argument(
        "--hotwords",
        default="",
        help="Comma-separated hotwords to bias decoding.",
    )
    return parser.parse_args(argv)


def ensure_ffmpeg() -> None:
    if shutil_which("ffmpeg") is None:
        raise RuntimeError("ffmpeg not installed or not in PATH")
    if shutil_which("ffprobe") is None:
        raise RuntimeError("ffprobe not installed or not in PATH")


def shutil_which(name: str) -> str | None:
    for path_dir in os.environ.get("PATH", "").split(os.pathsep):
        candidate = Path(path_dir) / (f"{name}.exe" if os.name == "nt" else name)
        if candidate.exists():
            return str(candidate)
    return None


def probe_duration(video_path: Path) -> str:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True)
        seconds = float(result.stdout.strip())
    except Exception:
        return "unknown"

    total_seconds = int(round(seconds))
    minutes, seconds = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def format_timestamp(seconds: float) -> str:
    total_ms = int(seconds * 1000)
    total_seconds, ms = divmod(total_ms, 1000)
    minutes, seconds = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{ms:03d}"


def normalize_text(text: str) -> str:
    collapsed = " ".join(text.strip().split())
    return collapsed


def merge_segments(segments: Iterable[SegmentLine]) -> tuple[str, str]:
    paragraphs: list[str] = []
    segment_lines: list[str] = []
    paragraph_parts: list[str] = []
    paragraph_start: float | None = None
    paragraph_end: float | None = None
    last_end: float | None = None

    for segment in segments:
        text = normalize_text(segment.text)
        if not text:
            continue

        segment_lines.append(
            f"- [{format_timestamp(segment.start)} - {format_timestamp(segment.end)}] {text}"
        )

        gap = segment.start - last_end if last_end is not None else 0.0
        current_length = sum(len(part) for part in paragraph_parts)
        should_break = bool(paragraph_parts) and (gap >= 1.6 or current_length >= 180)

        if should_break:
            paragraphs.append(" ".join(paragraph_parts).strip())
            paragraph_parts = []
            paragraph_start = None

        if paragraph_start is None:
            paragraph_start = segment.start
        paragraph_end = segment.end
        paragraph_parts.append(text)
        last_end = segment.end

    if paragraph_parts:
        paragraphs.append(" ".join(paragraph_parts).strip())

    return "\n\n".join(paragraphs).strip(), "\n".join(segment_lines).strip()


def build_transcript(
    *,
    source_path: Path,
    output_path: Path,
    model_name: str,
    language: str,
    device: str,
    compute_type: str,
    segments: list[SegmentLine],
) -> None:
    transcript_text, segment_dump = merge_segments(segments)
    lines = [
        f"# Transcript: {source_path.name}",
        "",
        f"**Source**: {source_path}",
        f"**Transcribed at**: {datetime.now(timezone.utc).isoformat()}",
        f"**Engine**: faster-whisper / {model_name}",
        f"**Language**: {language}",
        f"**Device**: {device}",
        f"**Compute Type**: {compute_type}",
        f"**Duration**: {probe_duration(source_path)}",
        "",
        "---",
        "",
        transcript_text or "(empty transcript)",
        "",
    ]

    if segment_dump:
        lines.extend(
            [
                "---",
                "",
                "## Segments",
                "",
                segment_dump,
                "",
            ]
        )

    output_path.write_text("\n".join(lines), encoding="utf-8")


def transcribe(args: argparse.Namespace) -> int:
    source_path = Path(args.video_path).expanduser().resolve()
    if not source_path.exists():
        print(f"❌ Video file not found: {source_path}", file=sys.stderr)
        return 3

    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "transcript.md"

    ensure_ffmpeg()
    WhisperModel = load_whisper_model_class()

    print(
        f"[whisper] engine: faster-whisper | model: {args.model} | lang: {args.lang} | "
        f"device: {args.device} | compute: {args.compute_type}"
    )
    print(f"[whisper] transcribing: {source_path}")

    active_device = args.device
    active_compute_type = args.compute_type

    try:
        model = WhisperModel(
            args.model,
            device=active_device,
            compute_type=active_compute_type,
        )
        hotwords = args.hotwords.strip() or None
        raw_segments, _info = model.transcribe(
            str(source_path),
            language=args.lang,
            task="transcribe",
            beam_size=args.beam_size,
            vad_filter=not args.no_vad,
            condition_on_previous_text=False,
            word_timestamps=False,
            hotwords=hotwords,
        )
        segments = [
            SegmentLine(start=segment.start, end=segment.end, text=segment.text)
            for segment in raw_segments
        ]
    except Exception as exc:
        error_text = str(exc)
        cuda_runtime_missing = (
            active_device == "cuda"
            and (
                "cublas64_12.dll" in error_text
                or "cudnn" in error_text.lower()
                or "cuda" in error_text.lower()
            )
        )
        if not cuda_runtime_missing:
            print(f"❌ faster-whisper failed: {exc}", file=sys.stderr)
            return 4

        print(
            "[whisper] CUDA runtime not ready, falling back to CPU int8. "
            f"detail: {error_text}"
        )
        active_device = FALLBACK_DEVICE
        active_compute_type = FALLBACK_COMPUTE_TYPE

        try:
            model = WhisperModel(
                args.model,
                device=active_device,
                compute_type=active_compute_type,
            )
            hotwords = args.hotwords.strip() or None
            raw_segments, _info = model.transcribe(
                str(source_path),
                language=args.lang,
                task="transcribe",
                beam_size=args.beam_size,
                vad_filter=not args.no_vad,
                condition_on_previous_text=False,
                word_timestamps=False,
                hotwords=hotwords,
            )
            segments = [
                SegmentLine(start=segment.start, end=segment.end, text=segment.text)
                for segment in raw_segments
            ]
        except Exception as fallback_exc:
            print(f"❌ faster-whisper failed: {fallback_exc}", file=sys.stderr)
            return 4

    build_transcript(
        source_path=source_path,
        output_path=output_path,
        model_name=args.model,
        language=args.lang,
        device=active_device,
        compute_type=active_compute_type,
        segments=segments,
    )

    print(f"✅ transcript.md written → {output_path}")
    return 0


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    return transcribe(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
