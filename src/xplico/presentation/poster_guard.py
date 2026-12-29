"""Runtime and offline style validation for 2.5D isometric review posters."""

from __future__ import annotations

import html
import math
import re
import struct
import zlib
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

REVIEW_WIDTH = 1920
REVIEW_HEIGHT = 1080
MAX_REVIEW_WORDS = 36
MIN_CALLOUT_WORDS = 2
MAX_CALLOUT_WORDS = 6
MIN_SLABS = 2
MAX_SLABS = 6
MAX_TEXT_AREA_RATIO = 0.10
MIN_GRAPHIC_AREA_RATIO = 0.20
MIN_GRAPHIC_TO_TEXT_AREA = 4.0
MIN_GRAPHIC_WIDTH_RATIO = 0.45
MIN_GRAPHIC_HEIGHT_RATIO = 0.50
CALLOUT_OVERLAP_TOLERANCE_PX = 3.0
ATTACH_TOLERANCE_PX = 16.0
MIN_RASTER_LIGHT_RATIO = 0.60
MAX_RASTER_DARK_RATIO = 0.04
MIN_RASTER_COLORED_RATIO = 0.04
MAX_RASTER_COLORED_RATIO = 0.28
MIN_RASTER_DIMENSION = 32
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

BANNED_REVIEW_SELECTORS = (
    ".stats",
    ".ratio",
    ".review",
    ".evidence",
    ".evidence-list",
    ".chip",
    "footer",
    ".coverage-bar",
    ".layer-copy",
    ".compare-card",
    ".compare-strip",
)
BANNED_REVIEW_ROLES = (
    "subtitle",
    "label",
    "panel",
    "row",
    "chip",
    "footer",
    "item",
    "legend",
    "note",
    "verdict",
)
BANNED_REVIEW_TEXT = (
    (re.compile(r"\d+\s+changed\s+files?", re.IGNORECASE), "changed-file stats"),
    (re.compile(r"\d+\s+lines?\s+(?:added|removed)", re.IGNORECASE), "line stats"),
    (re.compile(r"where\s+to\s+review", re.IGNORECASE), "review checklist chrome"),
    (re.compile(r"no\s+changed\s+source\s+lines\s+cited", re.IGNORECASE), "empty evidence chip"),
    (re.compile(r"(?:partial|scene)\s+coverage", re.IGNORECASE), "coverage chrome"),
    (re.compile(r"scenes\s+cite\s+\d+\s+of\s+\d+", re.IGNORECASE), "coverage chrome"),
    (re.compile(r"\b[\w./-]+\.[A-Za-z0-9]+:\d+\b"), "path:line badge"),
)


class PosterStyleError(ValueError):
    """A review poster failed deterministic isometric style validation."""


def _rect_overlap(one: dict[str, float], other: dict[str, float]) -> tuple[float, float]:
    width = min(one["x"] + one["w"], other["x"] + other["w"]) - max(one["x"], other["x"])
    height = min(one["y"] + one["h"], other["y"] + other["h"]) - max(one["y"], other["y"])
    return (max(0.0, width), max(0.0, height))


def union_area(rects: list[dict[str, float]]) -> float:
    """Compute exact union area of axis-aligned rectangles."""
    if not rects:
        return 0.0
    xs = sorted(
        {round(rect["x"], 2) for rect in rects}
        | {round(rect["x"] + rect["w"], 2) for rect in rects}
    )
    total = 0.0
    for x0, x1 in zip(xs, xs[1:], strict=False):
        if x1 <= x0:
            continue
        intervals = sorted(
            (rect["y"], rect["y"] + rect["h"])
            for rect in rects
            if rect["x"] < x1 and rect["x"] + rect["w"] > x0
        )
        if not intervals:
            continue
        merged: list[tuple[float, float]] = []
        for y0, y1 in intervals:
            if merged and y0 <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], y1))
            else:
                merged.append((y0, y1))
        total += (x1 - x0) * sum(y1 - y0 for y0, y1 in merged)
    return total


def _union_bbox(rects: list[dict[str, float]]) -> dict[str, float] | None:
    if not rects:
        return None
    left = min(rect["x"] for rect in rects)
    top = min(rect["y"] for rect in rects)
    right = max(rect["x"] + rect["w"] for rect in rects)
    bottom = max(rect["y"] + rect["h"] for rect in rects)
    return {"x": left, "y": top, "w": right - left, "h": bottom - top}


def _point_rect_distance(x: float, y: float, rect: dict[str, float]) -> float:
    dx = max(rect["x"] - x, 0.0, x - (rect["x"] + rect["w"]))
    dy = max(rect["y"] - y, 0.0, y - (rect["y"] + rect["h"]))
    return math.hypot(dx, dy)


def _parse_css_color(value: str) -> tuple[int, int, int, float] | None:
    match = re.search(r"rgba?\(([^)]+)\)", value or "")
    if not match:
        return None
    parts = [part.strip() for part in match.group(1).split(",")]
    try:
        red, green, blue = (int(float(parts[i])) for i in range(3))
    except (ValueError, IndexError):
        return None
    alpha = 1.0
    if len(parts) > 3:
        try:
            alpha = float(parts[3])
        except ValueError:
            alpha = 1.0
    return red, green, blue, alpha


def _color_luminance(value: str) -> float | None:
    parsed = _parse_css_color(value)
    if parsed is None:
        return None
    red, green, blue, alpha = parsed
    if alpha <= 0.05:
        return None
    return (red + green + blue) / (3 * 255)


def validate_review_brief(data: dict[str, Any]) -> list[str]:
    """Validate review-mode InfographicBrief JSON payload against poster style limits."""
    findings: list[str] = []
    if data.get("mode") != "review":
        return findings
    lines = data.get("lines")
    if not isinstance(lines, list):
        return ["review brief is missing its lines list"]
    for item in lines:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role", ""))
        text = str(item.get("text", ""))
        if role not in ("headline", "node"):
            findings.append(f"review brief contains forbidden {role!r} line: {text!r}")
        for pattern, label in BANNED_REVIEW_TEXT:
            if pattern.search(text):
                findings.append(f"review brief contains banned {label}: {text!r}")
    roles = [str(item.get("role", "")) for item in lines if isinstance(item, dict)]
    headline_count = sum(1 for role in roles if role == "headline")
    node_count = sum(1 for role in roles if role == "node")
    if headline_count != 1:
        findings.append(f"review brief needs exactly one headline line (found {headline_count})")
    if not (MIN_SLABS <= node_count <= MAX_SLABS):
        findings.append(
            f"review brief needs {MIN_SLABS}-{MAX_SLABS} node lines (found {node_count})"
        )
    words = sum(len(str(item.get("text", "")).split()) for item in lines if isinstance(item, dict))
    if words > MAX_REVIEW_WORDS:
        findings.append(f"review brief has {words} words (> {MAX_REVIEW_WORDS})")
    return findings


class _ReviewHtmlScanner(HTMLParser):
    """Lightweight offline HTML parser validating review.html structure without Chromium."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_ignored = 0
        self.visible_chunks: list[str] = []
        self.graphic_count = 0
        self.slab_count = 0
        self.icon_count = 0
        self.slab_icons: list[int] = []
        self.g_depth = 0
        self.slab_stack: list[int] = []
        self.callout_count = 0
        self.leader_count = 0
        self.dot_pattern = False
        self.banned_tags: dict[str, int] = {}
        self.banned_classes: dict[str, str] = {}
        self._banned_cls_names = {
            sel[1:]: sel for sel in BANNED_REVIEW_SELECTORS if sel.startswith(".")
        }
        self._banned_tag_names = {
            sel: sel for sel in BANNED_REVIEW_SELECTORS if not sel.startswith(".")
        }

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        attr_map = {k.lower(): (v if v is not None else "") for k, v in attrs}
        if low in {"script", "style", "template", "noscript", "head"}:
            self.in_ignored += 1
        if low in self._banned_tag_names:
            sel = self._banned_tag_names[low]
            self.banned_tags[sel] = self.banned_tags.get(sel, 0) + 1
        classes = attr_map.get("class", "").split()
        for cls in classes:
            if cls in self._banned_cls_names:
                self.banned_classes.setdefault(self._banned_cls_names[cls], cls)
        if low == "g":
            self.g_depth += 1
        if "data-graphic" in attr_map:
            self.graphic_count += 1
        if "data-slab" in attr_map:
            self.slab_count += 1
            self.slab_icons.append(0)
            self.slab_stack.append(self.g_depth if low == "g" else -1)
        if "data-icon" in attr_map:
            self.icon_count += 1
            if self.slab_stack:
                self.slab_icons[-1] += 1
        if "data-callout" in attr_map:
            self.callout_count += 1
        if "data-leader" in attr_map:
            self.leader_count += 1
        if low == "pattern" and attr_map.get("width") == "24" and attr_map.get("height") == "24":
            self.dot_pattern = True

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if low in {"script", "style", "template", "noscript", "head"} and self.in_ignored > 0:
            self.in_ignored -= 1
        if low == "g":
            if self.slab_stack and self.slab_stack[-1] == self.g_depth:
                self.slab_stack.pop()
            if self.g_depth > 0:
                self.g_depth -= 1

    def handle_data(self, data: str) -> None:
        if self.in_ignored > 0:
            return
        text = " ".join(html.unescape(data).split())
        if text:
            self.visible_chunks.append(text)


def validate_review_html_source(html_text: str) -> list[str]:
    """Validate review.html markup synchronously before publishing a poster."""
    if not html_text or not html_text.strip():
        return ["infographic/review.html is empty"]
    scanner = _ReviewHtmlScanner()
    scanner.feed(html_text)
    findings: list[str] = []
    visible_text = " ".join(scanner.visible_chunks)
    words = len(visible_text.split())
    if words > MAX_REVIEW_WORDS:
        findings.append(f"review poster has {words} visible words (> {MAX_REVIEW_WORDS})")
    if scanner.graphic_count < 1:
        findings.append("review poster is missing [data-graphic] geometry")
    if not (MIN_SLABS <= scanner.slab_count <= MAX_SLABS):
        findings.append(
            f"review poster needs {MIN_SLABS} to {MAX_SLABS} [data-slab] prisms "
            f"(found {scanner.slab_count})"
        )
    if scanner.icon_count != scanner.slab_count or any(count != 1 for count in scanner.slab_icons):
        findings.append(
            f"review poster needs one [data-icon] per slab ({scanner.icon_count} icons for "
            f"{scanner.slab_count} slabs; per-slab counts: {scanner.slab_icons})"
        )
    if scanner.leader_count < scanner.callout_count:
        findings.append(
            f"review poster has {scanner.callout_count} callouts but only "
            f"{scanner.leader_count} [data-leader] lines"
        )
    if not scanner.dot_pattern:
        findings.append("review poster is missing the inline 24px dot-grid SVG pattern")
    for sel in sorted(scanner.banned_tags):
        findings.append(f"old chrome selector {sel} is banned in a review poster")
    for sel in sorted(scanner.banned_classes):
        findings.append(f"old chrome selector {sel} is banned in a review poster")
    for pattern, label in BANNED_REVIEW_TEXT:
        match = pattern.search(visible_text)
        if match is not None:
            findings.append(f"banned old poster text ({label}): {match.group(0)!r}")
    return findings


def validate_review_dom_metrics(data: dict[str, Any]) -> list[str]:
    """Validate computed DOM geometry and contrast metrics extracted from review.html."""
    findings: list[str] = []
    canvas_area = float(REVIEW_WIDTH * REVIEW_HEIGHT)
    words = int(data.get("wordCount", 0))
    if words > MAX_REVIEW_WORDS:
        findings.append(f"review poster has {words} visible words (> {MAX_REVIEW_WORDS})")

    text_rects = [
        {"x": float(r["x"]), "y": float(r["y"]), "w": float(r["w"]), "h": float(r["h"])}
        for r in data.get("textRects", [])
        if isinstance(r, dict)
    ]
    text_area = union_area(text_rects)
    text_ratio = text_area / canvas_area
    if text_ratio > MAX_TEXT_AREA_RATIO:
        findings.append(
            f"review poster text area covers {text_ratio:.1%} of the canvas "
            f"(> {MAX_TEXT_AREA_RATIO:.0%})"
        )

    slabs = [slab for slab in data.get("slabs", []) if isinstance(slab, dict)]
    slab_rects = [slab["rect"] for slab in slabs if isinstance(slab.get("rect"), dict)]
    if not (MIN_SLABS <= len(slabs) <= MAX_SLABS):
        findings.append(
            f"review poster needs {MIN_SLABS} to {MAX_SLABS} [data-slab] prisms (found {len(slabs)})"
        )
    icons_total = int(data.get("iconsTotal", 0))
    if icons_total != len(slabs):
        findings.append(
            f"review poster needs one [data-icon] per slab ({icons_total} icons for "
            f"{len(slabs)} slabs)"
        )
    for slab in slabs:
        if int(slab.get("icons", 0)) != 1:
            findings.append(
                f"slab {slab.get('id') or '?'} has {slab.get('icons', 0)} [data-icon] "
                "elements (expected exactly one)"
            )
    split_count = int(data.get("splitCount", 0))
    split_children = int(data.get("splitChildrenCount", 0))
    if split_count > 0:
        if split_children < 2:
            findings.append(
                f"split slab needs at least 2 [data-split-child] elements (found {split_children})"
            )
        for slab in slabs:
            if slab.get("split") and int(slab.get("splitChildren", 0)) < 2:
                findings.append(
                    f"split slab {slab.get('id') or '?'} has "
                    f"{slab.get('splitChildren', 0)} [data-split-child] elements "
                    "(expected at least 2)"
                )

    graphic = data.get("graphicRect") if isinstance(data.get("graphicRect"), dict) else None
    if graphic is None:
        findings.append("review poster is missing [data-graphic] geometry")
        graphic = _union_bbox(slab_rects)
    if graphic is not None:
        width_ratio = float(graphic["w"]) / REVIEW_WIDTH
        height_ratio = float(graphic["h"]) / REVIEW_HEIGHT
        graphic_area = float(graphic["w"]) * float(graphic["h"])
        area_ratio = graphic_area / canvas_area
        if width_ratio < MIN_GRAPHIC_WIDTH_RATIO:
            findings.append(
                f"central isometric graphic width covers {width_ratio:.1%} of canvas "
                f"(< {MIN_GRAPHIC_WIDTH_RATIO:.0%})"
            )
        if height_ratio < MIN_GRAPHIC_HEIGHT_RATIO:
            findings.append(
                f"central isometric graphic height covers {height_ratio:.1%} of canvas "
                f"(< {MIN_GRAPHIC_HEIGHT_RATIO:.0%})"
            )
        if area_ratio < MIN_GRAPHIC_AREA_RATIO:
            findings.append(
                f"central isometric graphic area covers {area_ratio:.1%} of canvas "
                f"(< {MIN_GRAPHIC_AREA_RATIO:.0%})"
            )
        ratio = graphic_area / max(text_area, 1.0)
        if ratio < MIN_GRAPHIC_TO_TEXT_AREA:
            findings.append(
                f"graphic-to-text area ratio is {ratio:.2f} "
                f"(< {MIN_GRAPHIC_TO_TEXT_AREA:.1f}); the poster reads as a text card"
            )

    dot_grid_raw = data.get("dotGrid")
    dot_grid: dict[str, Any] = dot_grid_raw if isinstance(dot_grid_raw, dict) else {}
    if not (
        dot_grid.get("hasPattern")
        and dot_grid.get("used")
        and abs(float(dot_grid.get("width", 0)) - 24) <= 0.5
        and abs(float(dot_grid.get("height", 0)) - 24) <= 0.5
        and abs(float(dot_grid.get("dotR", 0)) - 1.3) <= 0.2
    ):
        findings.append("review poster is missing the inline 24px dot-grid SVG pattern (r=1.3)")
    theme = str(data.get("theme") or "light").strip().lower()
    background_lum = _color_luminance(str(data.get("bodyBg") or ""))
    if background_lum is None:
        background_lum = _color_luminance(str(data.get("htmlBg") or ""))
    if background_lum is not None:
        if theme == "dark":
            if background_lum > 0.25:
                findings.append(
                    f"review poster canvas background is not dark (luminance {background_lum:.2f})"
                )
        elif background_lum < 0.85:
            findings.append(
                f"review poster canvas background is not light (luminance {background_lum:.2f})"
            )

    banned_selectors = data.get("bannedSelectors") or {}
    for selector in BANNED_REVIEW_SELECTORS:
        info = banned_selectors.get(selector)
        if info:
            findings.append(
                f"old chrome selector {selector} is banned in a review poster "
                f"(matched {info.get('count')}: {info.get('sample')} {info.get('text')!r})"
            )

    visible_text = str(data.get("visibleText") or "")
    for pattern, label in BANNED_REVIEW_TEXT:
        match = pattern.search(visible_text)
        if match is not None:
            findings.append(f"banned old poster text ({label}): {match.group(0)!r}")

    for card in data.get("cards", []):
        if not isinstance(card, dict):
            continue
        findings.append(
            f"text card {card.get('tag')}.{card.get('cls')} covers "
            f"{float(card.get('areaRatio', 0)):.1%} of canvas with text "
            f"{card.get('text')!r} outside [data-graphic]"
        )
    for bar in data.get("footerBars", []):
        if not isinstance(bar, dict):
            continue
        findings.append(
            f"footer bar {bar.get('tag')}.{bar.get('cls')} spans "
            f"{float(bar.get('widthRatio', 0)):.0%} width and "
            f"{float(bar.get('heightRatio', 0)):.0%} height with text "
            f"{bar.get('text')!r}"
        )

    callouts = [c for c in data.get("callouts", []) if isinstance(c, dict)]
    leaders = [item for item in data.get("leaders", []) if isinstance(item, dict)]
    anchors = [a for a in data.get("anchors", []) if isinstance(a, dict)]
    slab_by_id: dict[str, dict[str, Any]] = {}
    for slab in slabs:
        slab_by_id[str(slab.get("id") or "")] = slab
        if slab.get("domId"):
            slab_by_id[str(slab["domId"])] = slab
    for callout in callouts:
        text = str(callout.get("text") or "")
        callout_words = int(callout.get("words", 0))
        if not (MIN_CALLOUT_WORDS <= callout_words <= MAX_CALLOUT_WORDS):
            findings.append(
                f"callout {text!r} has {callout_words} words "
                f"(expected {MIN_CALLOUT_WORDS}-{MAX_CALLOUT_WORDS})"
            )
        target = str(callout.get("target") or "")
        matched_slab: dict[str, Any] | None = slab_by_id.get(target) or slab_by_id.get(
            f"slab-{target}"
        )
        if matched_slab is None:
            findings.append(
                f"callout {text!r} data-for={target!r} does not resolve to a [data-slab]"
            )
        callout_rect = callout.get("rect") if isinstance(callout.get("rect"), dict) else None
        if callout_rect is None:
            continue
        for slab_item in slabs:
            slab_rect = slab_item.get("rect")
            if not isinstance(slab_rect, dict):
                continue
            overlap_x, overlap_y = _rect_overlap(callout_rect, slab_rect)
            if (
                overlap_x > CALLOUT_OVERLAP_TOLERANCE_PX
                and overlap_y > CALLOUT_OVERLAP_TOLERANCE_PX
            ):
                findings.append(
                    f"callout {text!r} overlaps slab {slab_item.get('id')!r} by "
                    f"{overlap_x * overlap_y:.0f} px"
                )
        callout_index = int(callout.get("index", -1))
        for rect in data.get("textRects", []):
            if not isinstance(rect, dict):
                continue
            if int(rect.get("callout", -1)) == callout_index and callout_index >= 0:
                continue
            other_rect = {
                "x": float(rect["x"]),
                "y": float(rect["y"]),
                "w": float(rect["w"]),
                "h": float(rect["h"]),
            }
            overlap_x, overlap_y = _rect_overlap(callout_rect, other_rect)
            if (
                overlap_x > CALLOUT_OVERLAP_TOLERANCE_PX
                and overlap_y > CALLOUT_OVERLAP_TOLERANCE_PX
            ):
                findings.append(
                    f"callout {text!r} overlaps other text {rect.get('text')!r} by "
                    f"{overlap_x * overlap_y:.0f} px"
                )
                break
        matches = [
            leader
            for leader in leaders
            if leader.get("dataFor") == target
            or leader.get("dataLeader") == target
            or (matched_slab is not None and leader.get("dataFor") == matched_slab.get("id"))
            or (matched_slab is not None and leader.get("dataLeader") == matched_slab.get("id"))
        ]
        if not matches:
            findings.append(f"callout {text!r} has no matching [data-leader]")
            continue
        attached = False
        anchor_ok = False
        for leader in matches:
            start, end = leader.get("start"), leader.get("end")
            if not isinstance(start, dict) or not isinstance(end, dict):
                continue
            start_ok = (
                _point_rect_distance(float(start["x"]), float(start["y"]), callout_rect)
                <= ATTACH_TOLERANCE_PX
            )
            end_ok = True
            if matched_slab is not None and isinstance(matched_slab.get("rect"), dict):
                end_ok = (
                    _point_rect_distance(float(end["x"]), float(end["y"]), matched_slab["rect"])
                    <= ATTACH_TOLERANCE_PX
                )
            anchor_match = any(
                math.hypot(
                    float(anchor.get("x", 0)) - float(end["x"]),
                    float(anchor.get("y", 0)) - float(end["y"]),
                )
                <= ATTACH_TOLERANCE_PX
                and 4.0 <= float(anchor.get("r", 0)) <= 6.0
                for anchor in anchors
                if isinstance(anchor, dict)
            )
            if start_ok and end_ok:
                attached = True
            if anchor_match:
                anchor_ok = True
        if not attached:
            findings.append(
                f"leader for callout {text!r} does not attach within "
                f"{ATTACH_TOLERANCE_PX:g}px of the callout and slab"
            )
        if not anchor_ok:
            findings.append(
                f"leader for callout {text!r} does not end on a circular anchor dot (r=5)"
            )
    return findings


def _is_valid_png(data: bytes) -> bool:
    if len(data) < 8 or data[:8] != PNG_SIGNATURE:
        return False
    offset = 8
    seen_ihdr = False
    seen_idat = False
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        kind = data[offset + 4 : offset + 8]
        end = offset + 12 + length
        if end > len(data):
            return False
        payload = data[offset + 8 : offset + 8 + length]
        crc = struct.unpack(">I", data[end - 4 : end])[0]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != crc:
            return False
        if not seen_ihdr:
            if kind != b"IHDR" or length != 13:
                return False
            width, height = struct.unpack(">II", payload[:8])
            if width <= 0 or height <= 0:
                return False
            seen_ihdr = True
        elif kind == b"IDAT":
            seen_idat = True
        elif kind == b"IEND":
            return length == 0 and seen_idat and end == len(data)
        offset = end
    return False


def validate_review_poster(
    brief_data: dict[str, Any],
    html_text: str,
    png_path: Path | None = None,
) -> list[str]:
    """Validate a review poster's brief, rendered HTML source, and optional PNG file."""
    findings = validate_review_brief(brief_data)
    findings.extend(validate_review_html_source(html_text))
    if png_path is not None:
        if not png_path.is_file() or png_path.stat().st_size == 0:
            findings.append(f"review poster PNG is missing or empty: {png_path}")
        else:
            try:
                raw = png_path.read_bytes()
            except OSError:
                findings.append(f"review poster file is unreadable: {png_path}")
            else:
                if not _is_valid_png(raw):
                    findings.append(f"review poster file is not a valid PNG: {png_path}")
    return findings
