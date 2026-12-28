#!/usr/bin/env python3
"""Check explainer video.mp4 files for audio, margin, blank-gap, and motion drift.

Accepts one or more video files or render directories (recursively discovering
``video.mp4`` files). Exit 0 prints a JSON PASS report; exit 1 names every
failed metric and timestamp.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

REPO_SRC = Path(__file__).resolve().parent.parent / "src"
if str(REPO_SRC) not in sys.path:
    sys.path.insert(0, str(REPO_SRC))

from xplico.explainer.video_guard import check_video  # noqa: E402


def discover_videos(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        if raw.is_file() and raw.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"}:
            resolved = raw.resolve()
            if resolved not in seen:
                seen.add(resolved)
                found.append(raw)
            continue
        if not raw.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(raw):
            dirnames[:] = sorted(
                name
                for name in dirnames
                if not name.startswith(".")
                and name not in {"__pycache__", "node_modules", "infographic", "keys", "audio"}
            )
            if "video.mp4" in filenames:
                video = Path(dirpath) / "video.mp4"
                resolved = video.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    found.append(video)
    return sorted(found, key=lambda p: p.as_posix())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check rendered Xplico videos for audio, edge-clipping, blank-gap, and motion defects."
    )
    parser.add_argument(
        "paths",
        nargs="+",
        type=Path,
        help="Path(s) to video.mp4 files or render directories containing video.mp4.",
    )
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    parser.add_argument(
        "--allow-silent",
        action="store_true",
        help="Explicit waiver skipping audio loudness/bitrate checks (preview fixtures only).",
    )
    args = parser.parse_args(argv)

    videos = discover_videos(args.paths)
    if not videos:
        message = "no video.mp4 files found under: " + ", ".join(str(p) for p in args.paths)
        if args.json:
            print(
                json.dumps(
                    {
                        "status": "FAIL",
                        "summary": {"total": 0, "passed": 0, "failed": 0},
                        "videos": [],
                        "error": message,
                    },
                    indent=2,
                )
            )
        else:
            print(f"FAIL: {message}", file=sys.stderr)
        return 1

    reports: list[dict[str, Any]] = []
    failed = 0
    for video in videos:
        report = check_video(video, allow_silent=args.allow_silent)
        reports.append(report.as_dict())
        if not report.passed:
            failed += 1

    passed = len(reports) - failed
    if args.json:
        print(
            json.dumps(
                {
                    "status": "PASS" if failed == 0 else "FAIL",
                    "summary": {"total": len(reports), "passed": passed, "failed": failed},
                    "videos": reports,
                },
                indent=2,
            )
        )
    else:
        for item in reports:
            print(f"{item['status']} {item['path']}")
            for failure in item["failures"]:
                print(f"  - {failure}")
        print(f"{passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
