#!/usr/bin/env python3
"""Check explainer video.mp4 files for audio, margin, blank-gap, and motion drift.

Accepts one or more video files or render directories (recursively discovering
``video.mp4`` files). By default, prints human-readable lines; pass ``--json``
to emit a JSON report. Exit 0 passes; exit 1 names every failed metric,
timestamp, or discovery error.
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


def discover_videos_with_errors(paths: list[Path]) -> tuple[list[Path], list[str]]:
    found: list[Path] = []
    errors: list[str] = []
    seen: set[Path] = set()

    def _on_walk_error(exc: OSError) -> None:
        errors.append(f"cannot read directory {exc.filename or '?'}: {exc.strerror or exc}")

    for raw in paths:
        if raw.is_file() and raw.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"}:
            resolved = raw.resolve()
            if resolved not in seen:
                seen.add(resolved)
                found.append(raw)
            continue
        if not raw.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(raw, onerror=_on_walk_error):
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
    return sorted(found, key=lambda p: p.as_posix()), errors


def discover_videos(paths: list[Path]) -> list[Path]:
    videos, _errors = discover_videos_with_errors(paths)
    return videos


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

    videos, discovery_errors = discover_videos_with_errors(args.paths)
    if not videos:
        message = "no video.mp4 files found under: " + ", ".join(str(p) for p in args.paths)
        if args.json:
            payload: dict[str, Any] = {
                "status": "FAIL",
                "summary": {"total": 0, "passed": 0, "failed": 0},
                "videos": [],
                "error": message,
            }
            if discovery_errors:
                payload["errors"] = discovery_errors
            print(json.dumps(payload, indent=2))
        else:
            print(f"FAIL: {message}", file=sys.stderr)
            for err in discovery_errors:
                print(f"  - {err}", file=sys.stderr)
        return 1

    reports: list[dict[str, Any]] = []
    failed = 0
    for video in videos:
        report = check_video(video, allow_silent=args.allow_silent)
        reports.append(report.as_dict())
        if not report.passed:
            failed += 1

    passed = len(reports) - failed
    ok = failed == 0 and not discovery_errors
    if args.json:
        result: dict[str, Any] = {
            "status": "PASS" if ok else "FAIL",
            "summary": {"total": len(reports), "passed": passed, "failed": failed},
            "videos": reports,
        }
        if discovery_errors:
            result["errors"] = discovery_errors
        print(json.dumps(result, indent=2))
    else:
        for item in reports:
            print(f"{item['status']} {item['path']}")
            for failure in item["failures"]:
                print(f"  - {failure}")
        for err in discovery_errors:
            print(f"FAIL {err}")
        print(f"{passed} passed, {failed} failed")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
