#!/usr/bin/env python3
"""Check existing Xplico render directories for cross-PR artifact style defects.

The check is offline and read-only. It accepts one or more paths: a single render
output directory, or a parent that holds render directories (for example
``renders/<pr-slug>/<owner-repo-number-head>/``). It reports:

- missing published ``infographic.png`` and ``review.json`` (candidate images and
  ``review-request.json`` do not count);
- visible headings that render the literal text ``undefined`` in settled shared
  player scenes;
- callout/label boxes overlapping other text in settled player scenes;
- bundled-font fallback and horizontal page overflow at desktop and mobile widths.

Every problem names the render and, for scene problems, the scene. Exit 0 only
when every render passes; exit 1 on any finding or when no render is found. Page
inspection needs Playwright Chromium and loads ``page.html`` offline via ``file://``.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

REPO_SRC = Path(__file__).resolve().parent.parent / "src"
if str(REPO_SRC) not in sys.path:
    sys.path.insert(0, str(REPO_SRC))

from xplico.explainer.video_guard import check_video  # noqa: E402
from xplico.presentation import poster_guard as _poster_guard  # noqa: E402

EXPECTED_FONTS = ("Plus Jakarta Sans", "JetBrains Mono")
DESKTOP = ("desktop", 1440, 900, False)
MOBILE = ("mobile", 390, 844, True)
# Stage pixels in the shared 1920x1080 player. Small contact (border stroke or
# glyph side bearing) is tolerated; a visible overlap is not.
COLLISION_TOLERANCE_PX = 3.0
PNG_SIGNATURE = _poster_guard.PNG_SIGNATURE
PAGE_LOAD_TIMEOUT_MS = 30_000

# Deterministic review-poster style contract (1920x1080), shared with runtime guard.
REVIEW_WIDTH = _poster_guard.REVIEW_WIDTH
REVIEW_HEIGHT = _poster_guard.REVIEW_HEIGHT
MAX_REVIEW_WORDS = _poster_guard.MAX_REVIEW_WORDS
MIN_CALLOUT_WORDS = _poster_guard.MIN_CALLOUT_WORDS
MAX_CALLOUT_WORDS = _poster_guard.MAX_CALLOUT_WORDS
MIN_SLABS = _poster_guard.MIN_SLABS
MAX_SLABS = _poster_guard.MAX_SLABS
MAX_TEXT_AREA_RATIO = _poster_guard.MAX_TEXT_AREA_RATIO
MIN_GRAPHIC_AREA_RATIO = _poster_guard.MIN_GRAPHIC_AREA_RATIO
MIN_GRAPHIC_TO_TEXT_AREA = _poster_guard.MIN_GRAPHIC_TO_TEXT_AREA
MIN_GRAPHIC_WIDTH_RATIO = _poster_guard.MIN_GRAPHIC_WIDTH_RATIO
MIN_GRAPHIC_HEIGHT_RATIO = _poster_guard.MIN_GRAPHIC_HEIGHT_RATIO
CALLOUT_OVERLAP_TOLERANCE_PX = _poster_guard.CALLOUT_OVERLAP_TOLERANCE_PX
ATTACH_TOLERANCE_PX = _poster_guard.ATTACH_TOLERANCE_PX
MIN_RASTER_LIGHT_RATIO = _poster_guard.MIN_RASTER_LIGHT_RATIO
MAX_RASTER_DARK_RATIO = _poster_guard.MAX_RASTER_DARK_RATIO
MIN_RASTER_COLORED_RATIO = _poster_guard.MIN_RASTER_COLORED_RATIO
MAX_RASTER_COLORED_RATIO = _poster_guard.MAX_RASTER_COLORED_RATIO
MIN_RASTER_DIMENSION = _poster_guard.MIN_RASTER_DIMENSION
BANNED_REVIEW_SELECTORS = _poster_guard.BANNED_REVIEW_SELECTORS
BANNED_REVIEW_ROLES = _poster_guard.BANNED_REVIEW_ROLES
BANNED_REVIEW_TEXT = _poster_guard.BANNED_REVIEW_TEXT


@dataclass(frozen=True)
class Finding:
    category: str
    message: str
    scene: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"category": self.category, "scene": self.scene, "message": self.message}


@dataclass(frozen=True)
class RenderTarget:
    label: str
    directory: Path
    relative: str


@dataclass
class RenderReport:
    label: str
    pr: str | None
    directory: str
    status: str
    findings: list[Finding] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "pr": self.pr,
            "directory": self.directory,
            "status": self.status,
            "findings": [finding.as_dict() for finding in self.findings],
        }


def discover_renders(paths: list[Path]) -> list[RenderTarget]:
    """Find directories containing ``run.json`` or ``page.html`` under each path."""
    targets: list[RenderTarget] = []
    seen: set[Path] = set()
    for raw in paths:
        root = raw.parent if raw.is_file() and raw.name in {"page.html", "run.json"} else raw
        if not root.is_dir():
            continue
        found: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(
                name
                for name in dirnames
                if not name.startswith(".")
                and name not in {"__pycache__", "node_modules", "infographic", "keys", "audio"}
            )
            if "run.json" in filenames or "page.html" in filenames:
                found.append(Path(dirpath))
                dirnames[:] = []
        bases: list[tuple[Path, str, str]] = []
        counts: dict[str, int] = {}
        for directory in sorted(found):
            resolved = directory.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            relative_path = directory.relative_to(root)
            parts = relative_path.parts
            base = parts[0] if parts else directory.name
            counts[base] = counts.get(base, 0) + 1
            bases.append((directory, relative_path.as_posix() if parts else ".", base))
        for directory, relative, base in bases:
            label = base if counts[base] == 1 else (relative if relative != "." else directory.name)
            targets.append(RenderTarget(label=label, directory=directory, relative=relative))
    return sorted(targets, key=lambda target: (target.label, target.relative))


def _loads_json_object(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        return None, f"cannot read ({error})"
    try:
        data = json.loads(text)
    except ValueError as error:
        return None, f"is not valid JSON ({error})"
    if not isinstance(data, dict):
        return None, "must contain a JSON object"
    return data, None


def _is_png(path: Path) -> bool:
    try:
        data = path.read_bytes()
    except OSError:
        return False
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


def check_artifacts(render_dir: Path) -> list[Finding]:
    """Check required run and published artifacts; candidates never substitute."""
    findings: list[Finding] = []
    run_path = render_dir / "run.json"
    if not run_path.is_file():
        findings.append(Finding("artifacts", "missing run.json"))
    else:
        _, error = _loads_json_object(run_path)
        if error is not None:
            findings.append(Finding("artifacts", f"run.json {error}"))

    infographic = render_dir / "infographic.png"
    if not infographic.is_file():
        detail = ""
        candidate_dir = render_dir / "infographic"
        if candidate_dir.is_dir():
            candidates = sorted(candidate_dir.glob("*.png"))
            if candidates:
                name = candidates[0].relative_to(render_dir).as_posix()
                detail = f"; candidate {name} is not a published infographic"
        findings.append(Finding("artifacts", f"missing infographic.png{detail}"))
    elif infographic.stat().st_size == 0:
        findings.append(Finding("artifacts", "infographic.png is empty"))
    elif not _is_png(infographic):
        findings.append(Finding("artifacts", "infographic.png is not a readable PNG"))

    review = render_dir / "review.json"
    if not review.is_file():
        detail = ""
        if (render_dir / "review-request.json").is_file():
            detail = "; review-request.json is only a request"
        findings.append(Finding("artifacts", f"missing review.json{detail}"))
    else:
        _, error = _loads_json_object(review)
        if error is not None:
            findings.append(Finding("artifacts", f"review.json {error}"))
    return findings


def _read_pr(render_dir: Path) -> str | None:
    data, error = _loads_json_object(render_dir / "run.json")
    if data is None or error is not None:
        return None
    pr = data.get("pr")
    return pr if isinstance(pr, str) and pr else None


PAGE_JS = r"""
() => {
  const nameOf = (el) => {
    const raw = typeof el.className === 'string' ? el.className : (el.getAttribute('class') || '');
    const tokens = raw.trim().split(/\s+/).filter(Boolean).slice(0, 2);
    return tokens.join('.');
  };
  const closedDetails = (el) => {
    for (let node = el.parentElement; node; node = node.parentElement) {
      if (node.tagName === 'DETAILS' && !node.open) {
        const summary = el.closest('summary');
        if (!summary || summary.parentElement !== node) return true;
      }
    }
    return false;
  };
  const visible = (el) => {
    if (closedDetails(el)) return false;
    let node = el;
    while (node && node !== document.documentElement) {
      if (node.nodeType === 1 && node.matches('[hidden], dialog:not([open]), template')) return false;
      const cs = getComputedStyle(node);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.05) return false;
      node = node.parentElement;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0.5 && rect.height > 0.5;
  };

  const doc = document.documentElement;
  const body = document.body;
  const vw = window.innerWidth;
  const clipped = (el) => {
    let parent = el.parentElement;
    while (parent && parent !== body) {
      const cs = getComputedStyle(parent);
      if (['auto', 'scroll', 'hidden', 'clip'].includes(cs.overflowX)) return true;
      parent = parent.parentElement;
    }
    return false;
  };
  const offenders = [];
  for (const el of document.querySelectorAll('body *')) {
    if (closedDetails(el) || el.closest('[hidden], dialog:not([open])')) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    if ((rect.right > vw + 1.5 || rect.left < -1.5) && !clipped(el)) {
      offenders.push({
        tag: el.tagName.toLowerCase(),
        cls: nameOf(el),
        text: (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 50),
        left: Math.round(rect.left),
        right: Math.round(rect.right),
      });
      if (offenders.length >= 5) break;
    }
  }
  const overflow = {
    viewportWidth: vw,
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    bodyScrollWidth: body ? body.scrollWidth : doc.scrollWidth,
    offenders,
  };

  // One representative per computed font tuple is enough to prove each family
  // loaded; grouping avoids thousands of CDP calls on large pages.
  const groups = new Map();
  for (const el of document.querySelectorAll('body *')) {
    if (!visible(el)) continue;
    const direct = [...el.childNodes]
      .filter((node) => node.nodeType === 3)
      .map((node) => node.nodeValue || '')
      .join('')
      .replace(/\s+/g, ' ')
      .trim();
    if (!direct) continue;
    const cs = getComputedStyle(el);
    const key = [cs.fontFamily, cs.fontWeight, cs.fontStyle].join('|');
    const score = (direct.match(/[A-Za-z0-9]/g) || []).length;
    const record = {
      el,
      score,
      tag: el.tagName.toLowerCase(),
      cls: nameOf(el),
      text: direct.slice(0, 60),
      allText: (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 300),
      family: cs.fontFamily,
    };
    const previous = groups.get(key);
    if (!previous || record.score > previous.score) groups.set(key, record);
  }
  const fonts = [];
  for (const record of groups.values()) {
    if (!record.score) continue;
    const probe = String(fonts.length);
    record.el.setAttribute('data-xplico-font-probe', probe);
    fonts.push({
      probe,
      tag: record.tag,
      cls: record.cls,
      text: record.text,
      allText: record.allText,
      family: record.family,
    });
  }
  return { overflow, fonts };
}
"""

SCENES_JS = r"""
() => {
  if (!window.XPLICO || !window.XPLICO.board || !Array.isArray(window.XPLICO.board.scenes)
      || !window.xplicoPage) {
    return { error: 'page is missing window.XPLICO.board.scenes or window.xplicoPage' };
  }
  const HEADING_SELECTOR = [
    '.ptitle', '.kicker', '.calc-h', '.list .head .big', '.list .head .lbl',
    '.pg-list-heading',
    '.bars .head .big', '.bars .head .lbl', '.diff .dlabel', '.rc .q',
    '.grp .gt', '.grp .gs', '.galabel', '.outro .l1', '.outro .l2',
    '.outro .tip .tlabel', '.scap', '.slabel', '.stat .l', '.stat .v', '.gnote', '.dnote',
  ].join(', ');
  const TEXT_SELECTOR = [
    '.gt', '.gs', '.pt', '.plabel', '.galabel', '.gnote', '.gmark', '.dnote', '.drow .tx',
  ].join(', ');
  const OVERLAY_SELECTOR = '.galabel, .gnote, .gmark, .dnote';
  const TOL = __TOLERANCE__;
  const nameOf = (el) => {
    const raw = typeof el.className === 'string' ? el.className : (el.getAttribute('class') || '');
    return raw.trim().split(/\s+/).filter(Boolean).slice(0, 2).join('.');
  };
  const clip = (value, limit = 52) =>
    String(value || '').replace(/\s+/g, ' ').trim().slice(0, limit);
  const closedDetails = (el) => {
    for (let node = el.parentElement; node; node = node.parentElement) {
      if (node.tagName === 'DETAILS' && !node.open) {
        const summary = el.closest('summary');
        if (!summary || summary.parentElement !== node) return true;
      }
    }
    return false;
  };
  const visible = (el, root) => {
    if (el.closest('[hidden], dialog:not([open]), .pg-ghost') || closedDetails(el)) return false;
    let node = el;
    while (node && node !== root.parentElement) {
      const cs = getComputedStyle(node);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.05) {
        return false;
      }
      node = node.parentElement;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0.5 && rect.height > 0.5;
  };
  const kindName = (cls) => {
    const tokens = String(cls || '').split(/\s+/).filter(Boolean);
    if (tokens.includes('gs')) return 'subtitle';
    if (tokens.includes('gt')) return 'group title';
    if (tokens.includes('pt')) return 'box label';
    if (tokens.includes('plabel')) return 'badge label';
    if (tokens.includes('tx')) return 'code text';
    if (tokens.includes('galabel')) return 'arrow label';
    if (tokens.includes('gnote')) return 'note';
    if (tokens.includes('gmark')) return 'mark';
    if (tokens.includes('dnote')) return 'callout';
    return tokens.join('.') || 'text';
  };
  const scenes = window.XPLICO.board.scenes;
  const results = [];
  for (let i = 0; i < scenes.length; i += 1) {
    window.xplicoPage.show(i);
    const scaleEl = document.querySelector('#scale');
    const scene = { i, type: String((scenes[i] || {}).type || 'unknown'), undefined_headings: [], collisions: [] };
    if (!scaleEl) {
      scene.error = '#scale is missing';
      results.push(scene);
      continue;
    }
    const scaleRect = scaleEl.getBoundingClientRect();
    const k = Math.max(0.001, scaleRect.width / 1920);
    const rectOf = (rect) => ({
      x: (rect.left - scaleRect.left) / k,
      y: (rect.top - scaleRect.top) / k,
      w: rect.width / k,
      h: rect.height / k,
    });
    const boxOf = (el) => rectOf(el.getBoundingClientRect());
    const inkOf = (el) => {
      const range = document.createRange();
      range.selectNodeContents(el);
      const rects = [...range.getClientRects()]
        .filter((rect) => rect.width > 0.5 && rect.height > 0.5)
        .map(rectOf);
      if (!rects.length) return null;
      const x1 = Math.min(...rects.map((rect) => rect.x));
      const y1 = Math.min(...rects.map((rect) => rect.y));
      const x2 = Math.max(...rects.map((rect) => rect.x + rect.w));
      const y2 = Math.max(...rects.map((rect) => rect.y + rect.h));
      return { x: x1, y: y1, w: x2 - x1, h: y2 - y1 };
    };
    const overlap = (a, b) => {
      const ix = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
      const iy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
      return ix > 0 && iy > 0 ? [ix, iy] : null;
    };

    const seenUndefined = new Set();
    for (const el of scaleEl.querySelectorAll(HEADING_SELECTOR)) {
      if (!visible(el, scaleEl)) continue;
      const text = (el.textContent || '').replace(/\s+/g, ' ').trim();
      if (text.toLowerCase() !== 'undefined') continue;
      const selector = nameOf(el) || el.tagName.toLowerCase();
      if (seenUndefined.has(selector)) continue;
      seenUndefined.add(selector);
      scene.undefined_headings.push({ selector, text });
    }

    const overlays = [...scaleEl.querySelectorAll(OVERLAY_SELECTOR)]
      .filter((el) => visible(el, scaleEl))
      .map((el, idx) => ({
        el,
        idx,
        kind: kindName(nameOf(el)),
        label: clip(el.innerText || el.textContent),
        box: boxOf(el),
      }));
    const texts = [...scaleEl.querySelectorAll(TEXT_SELECTOR)]
      .filter((el) => visible(el, scaleEl))
      .map((el) => {
        const cls = nameOf(el);
        return { el, kind: cls, text: clip(el.innerText || el.textContent), ink: inkOf(el) };
      });
    for (const overlay of overlays) {
      for (const text of texts) {
        if (text.el === overlay.el || overlay.el.contains(text.el) || text.el.contains(overlay.el)) continue;
        if (!text.ink) continue;
        const hit = overlap(overlay.box, text.ink);
        if (!hit || hit[0] <= TOL || hit[1] <= TOL) continue;
        scene.collisions.push({
          source: overlay.kind,
          label: overlay.label,
          target: kindName(text.kind),
          text: text.text,
          overlap: [Math.round(hit[0] * 10) / 10, Math.round(hit[1] * 10) / 10],
        });
      }
      for (const other of overlays) {
        if (other.idx <= overlay.idx) continue;
        if (overlay.el.contains(other.el) || other.el.contains(overlay.el)) continue;
        const hit = overlap(overlay.box, other.box);
        if (!hit || hit[0] <= TOL || hit[1] <= TOL) continue;
        scene.collisions.push({
          source: overlay.kind,
          label: overlay.label,
          target: 'overlay label',
          text: other.label,
          overlap: [Math.round(hit[0] * 10) / 10, Math.round(hit[1] * 10) / 10],
        });
      }
    }
    results.push(scene);
  }
  return { scenes: results };
}
""".replace("__TOLERANCE__", f"{COLLISION_TOLERANCE_PX:g}")


REVIEW_HTML_JS = (
    r"""
() => {
  const W = __W__, H = __H__, AREA = W * H;
  const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  const visible = (el) => {
    if (!el) return false;
    if (el.closest('[hidden], dialog:not([open]), template, script, style, noscript')) return false;
    let node = el;
    while (node && node !== document.documentElement) {
      if (node.nodeType === 1) {
        const cs = getComputedStyle(node);
        if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.05) return false;
      }
      node = node.parentElement;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0.5 && rect.height > 0.5;
  };
  const rectOf = (el) => {
    const r = el.getBoundingClientRect();
    return { x: r.left, y: r.top, w: r.width, h: r.height };
  };
  const nameOf = (el) => {
    const raw = typeof el.className === 'string' ? el.className : (el.getAttribute('class') || '');
    return raw.trim().split(/\s+/).filter(Boolean).slice(0, 2).join('.') ||
      el.tagName.toLowerCase();
  };
  const textRects = [];
  const visibleTexts = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const raw = norm(node.nodeValue);
    if (!raw) continue;
    const el = node.parentElement;
    if (!el || !visible(el)) continue;
    if (el.closest('script, style, template, noscript')) continue;
    const calloutEl = el.closest('[data-callout]');
    const calloutIndex = calloutEl
      ? [...document.querySelectorAll('[data-callout]')].indexOf(calloutEl)
      : -1;
    visibleTexts.push(raw);
    const range = document.createRange();
    range.selectNodeContents(node);
    for (const r of range.getClientRects()) {
      if (r.width > 0.5 && r.height > 0.5) {
        textRects.push({
          x: r.left, y: r.top, w: r.width, h: r.height,
          text: raw.slice(0, 80), callout: calloutIndex,
        });
      }
    }
  }
  const slabEls = [...document.querySelectorAll('[data-slab]')];
  const slabs = slabEls.map((el) => {
    const rect = rectOf(el);
    return {
      id: el.getAttribute('data-slab-id') || el.id || '',
      domId: el.id || '',
      rect,
      icons: el.querySelectorAll('[data-icon]').length,
      split: el.hasAttribute('data-split'),
      splitChildren: el.querySelectorAll('[data-split-child]').length,
      aria: el.getAttribute('aria-label') || '',
    };
  });
  const graphicEl = document.querySelector('[data-graphic]');
  const graphicRect = graphicEl ? rectOf(graphicEl) : null;
  const calloutEls = [...document.querySelectorAll('[data-callout]')];
  const callouts = calloutEls.filter(visible).map((el, idx) => {
    const text = norm(el.innerText || el.textContent);
    const range = document.createRange();
    range.selectNodeContents(el);
    const rects = [...range.getClientRects()]
      .filter((r) => r.width > 0.5 && r.height > 0.5)
      .map((r) => ({ x: r.left, y: r.top, w: r.width, h: r.height }));
    return {
      index: idx,
      text,
      words: text.split(/\s+/).filter(Boolean).length,
      target: el.getAttribute('data-for') || '',
      rect: rectOf(el),
      textRects: rects,
    };
  });
  const leaders = [...document.querySelectorAll('[data-leader]')].filter(visible).map((p) => {
    const total = p.getTotalLength ? p.getTotalLength() : 0;
    const ctm = p.getScreenCTM ? p.getScreenCTM() : null;
    let start = null, end = null;
    if (total > 0 && ctm) {
      const a = p.getPointAtLength(0);
      const b = p.getPointAtLength(total);
      const map = (q) => ({
        x: ctm.a * q.x + ctm.c * q.y + ctm.e,
        y: ctm.b * q.x + ctm.d * q.y + ctm.f,
      });
      start = map(a);
      end = map(b);
    }
    return {
      dataFor: p.getAttribute('data-for') || '',
      dataLeader: p.getAttribute('data-leader') || '',
      start, end,
    };
  });
  const anchors = [...document.querySelectorAll('[data-anchor]')].map((c) => {
    const r = c.getBoundingClientRect();
    return {
      x: r.left + r.width / 2,
      y: r.top + r.height / 2,
      r: parseFloat(c.getAttribute('r') || '0'),
    };
  });
  const bannedSelectors = {};
  for (const sel of __BANNED_SELECTORS__) {
    const matches = [...document.querySelectorAll(sel)];
    if (matches.length) {
      const first = matches[0];
      bannedSelectors[sel] = {
        count: matches.length,
        sample: nameOf(first),
        text: norm(first.innerText || first.textContent).slice(0, 60),
      };
    }
  }
  const cards = [];
  for (const el of document.querySelectorAll('body *')) {
    if (!(el instanceof HTMLElement)) continue;
    if (el.matches('html, body, head, script, style, template')) continue;
    if (!visible(el)) continue;
    if (el.closest('[data-graphic]') || el.querySelector('[data-graphic]')) continue;
    const r = rectOf(el);
    const area = r.w * r.h;
    if (area <= 0.01 * AREA) continue;
    const cs = getComputedStyle(el);
    const radii = [cs.borderTopLeftRadius, cs.borderTopRightRadius, cs.borderBottomLeftRadius, cs.borderBottomRightRadius]
      .map((v) => parseFloat(v) || 0);
    if (Math.max(...radii) <= 0.5) continue;
    const bg = cs.backgroundColor || '';
    const m = bg.match(/rgba?\(([^)]+)\)/);
    let alpha = 0;
    if (m) {
      const parts = m[1].split(',').map((s) => parseFloat(s));
      alpha = parts.length > 3 ? parts[3] : 1;
    }
    if (alpha <= 0.05) continue;
    const text = norm(el.innerText || el.textContent);
    if (!text) continue;
    cards.push({
      tag: el.tagName.toLowerCase(), cls: nameOf(el),
      areaRatio: area / AREA, radius: Math.max(...radii),
      background: bg, text: text.slice(0, 70),
    });
  }
  const footerBars = [];
  for (const el of document.querySelectorAll('body *')) {
    if (!(el instanceof HTMLElement)) continue;
    if (el.matches('html, body')) continue;
    if (!visible(el)) continue;
    const r = rectOf(el);
    if (Math.abs((r.y + r.h) - H) > 4) continue;
    if (r.w < 0.8 * W) continue;
    if (r.h <= 0.04 * H || r.h >= 0.5 * H) continue;
    footerBars.push({
      tag: el.tagName.toLowerCase(), cls: nameOf(el),
      widthRatio: r.w / W, heightRatio: r.h / H,
      text: norm(el.innerText || el.textContent).slice(0, 60),
    });
  }
  const pattern = document.querySelector('svg pattern');
  const circle = pattern ? pattern.querySelector('circle') : null;
  let patternUsed = false;
  if (pattern && pattern.id) {
    patternUsed = !!document.querySelector(`[fill="url(#${pattern.id})"]`);
  }
  const bodyBg = getComputedStyle(document.body).backgroundColor || '';
  const htmlBg = getComputedStyle(document.documentElement).backgroundColor || '';
  const h1 = document.querySelector('h1');
  return {
    wordCount: visibleTexts.join(' ').split(/\s+/).filter(Boolean).length,
    visibleText: visibleTexts.join('\n').slice(0, 20000),
    textRects,
    slabs,
    graphicRect,
    callouts,
    leaders,
    anchors,
    iconsTotal: document.querySelectorAll('[data-icon]').length,
    splitCount: document.querySelectorAll('[data-split]').length,
    splitChildrenCount: document.querySelectorAll('[data-split-child]').length,
    bannedSelectors,
    cards,
    footerBars,
    dotGrid: {
      hasPattern: !!pattern,
      width: pattern ? parseFloat(pattern.getAttribute('width') || '0') : 0,
      height: pattern ? parseFloat(pattern.getAttribute('height') || '0') : 0,
      dotR: circle ? parseFloat(circle.getAttribute('r') || '0') : 0,
      used: patternUsed,
    },
    theme: (
      document.documentElement.getAttribute('data-theme') ||
      (document.querySelector('[data-theme]') && document.querySelector('[data-theme]').getAttribute('data-theme')) ||
      'light'
    ),
    bodyBg,
    htmlBg,
    h1: h1 ? rectOf(h1) : null,
  };
}
""".replace("__W__", str(REVIEW_WIDTH))
    .replace("__H__", str(REVIEW_HEIGHT))
    .replace("__BANNED_SELECTORS__", json.dumps(list(BANNED_REVIEW_SELECTORS)))
)


def _union_area(rects: list[dict[str, float]]) -> float:
    return _poster_guard.union_area(rects)


def _review_html_findings(data: dict[str, Any]) -> list[Finding]:
    return [Finding("style", msg) for msg in _poster_guard.validate_review_dom_metrics(data)]


def inspect_review_html(browser: Any, html_path: Path) -> list[Finding]:
    """Inspect one review.html poster DOM at 1920x1080 with deterministic style checks."""

    context = browser.new_context(
        viewport={"width": REVIEW_WIDTH, "height": REVIEW_HEIGHT},
        offline=True,
        reduced_motion="reduce",
    )
    context.route("http://**", lambda route: route.abort())
    context.route("https://**", lambda route: route.abort())
    page = context.new_page()
    try:
        page.goto(html_path.as_uri(), wait_until="load", timeout=PAGE_LOAD_TIMEOUT_MS)
        page.evaluate("() => document.fonts.ready")
        data = page.evaluate(REVIEW_HTML_JS)
        if not isinstance(data, dict):
            return [Finding("style", "review.html inspection returned no data")]
        return _review_html_findings(data)
    finally:
        context.close()


def _brief_style_findings(render_dir: Path) -> tuple[list[Finding], bool]:
    findings: list[Finding] = []
    brief_path = render_dir / "infographic" / "brief.json"
    review_mode = False
    if not brief_path.is_file():
        return findings, review_mode
    data, error = _loads_json_object(brief_path)
    if data is None:
        findings.append(Finding("style", f"infographic/brief.json {error}"))
        return findings, review_mode
    review_mode = data.get("mode") == "review"
    if not review_mode:
        return findings, review_mode
    for msg in _poster_guard.validate_review_brief(data):
        findings.append(Finding("style", msg))
    review_html = render_dir / "infographic" / "review.html"
    if not review_html.is_file():
        findings.append(
            Finding(
                "style",
                "missing infographic/review.html for review-mode poster; local renders must "
                "persist infographic/review.html next to brief.json",
            )
        )
    return findings, review_mode


def _decode_png_rgb(path: Path) -> tuple[int, int, np.ndarray[Any, Any]] | None:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        return None
    try:
        size = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v",
                "-show_entries",
                "stream=width,height",
                "-of",
                "csv=p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        ).stdout.strip()
        width, height = (int(part) for part in size.split(",")[:2])
        raw = subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                str(path),
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ],
            capture_output=True,
            timeout=60,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if width <= 0 or height <= 0 or len(raw) != width * height * 3:
        return None
    pixels = np.frombuffer(raw, np.uint8).reshape(height, width, 3)
    return width, height, pixels


def _write_gray_png(path: Path, gray: np.ndarray[Any, Any]) -> None:
    height, width = gray.shape
    raw = b"".join(b"\x00" + gray[row].tobytes() for row in range(height))

    def chunk(kind: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    path.write_bytes(
        PNG_SIGNATURE
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 1))
        + chunk(b"IEND", b"")
    )


def _ocr_fallback_words(
    width: int, height: int, rgb: np.ndarray[Any, Any], *, dark: bool = False
) -> list[tuple[int, dict[str, float] | None]] | None:
    tesseract = shutil.which("tesseract")
    if not tesseract:
        return None
    import tempfile

    # Keep only text ink, like the infographic gate's ink read: colored slab
    # fills and bevels drop out so Tesseract segments the real words cleanly.
    luma = rgb.mean(axis=2)
    ink = np.where(luma > 160 if dark else luma < 90, 0, 255).astype(np.uint8)
    fd, name = tempfile.mkstemp(prefix="xplico-style-ink-", suffix=".png")
    os.close(fd)
    ink_path = Path(name)
    try:
        _write_gray_png(ink_path, ink)
        try:
            done = subprocess.run(
                [tesseract, str(ink_path), "stdout", "--psm", "11", "tsv"],
                capture_output=True,
                text=True,
                timeout=120,
                env={
                    **os.environ,
                    "OMP_THREAD_LIMIT": os.environ.get("OMP_THREAD_LIMIT") or "1",
                },
            )
        except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
            return None
    finally:
        ink_path.unlink(missing_ok=True)
    if done.returncode != 0:
        return None
    found: list[tuple[int, dict[str, float] | None]] = []
    for line in done.stdout.splitlines():
        cols = line.split("\t")
        if len(cols) != 12 or cols[0] != "5":
            continue
        text = cols[11].strip()
        tokens = re.findall(r"[A-Za-z0-9]+", text)
        if not tokens:
            continue
        try:
            conf = float(cols[10])
        except ValueError:
            continue
        if conf < 40:
            continue
        box: dict[str, float] | None = None
        try:
            left, top, box_width, box_height = (int(cols[index]) for index in (6, 7, 8, 9))
            plausible = (
                box_width > 0
                and box_height > 0
                and box_height <= 0.09 * height
                and box_width <= 0.35 * width
                and box_width * box_height <= 0.02 * width * height
            )
            if plausible:
                box = {
                    "x": float(left),
                    "y": float(top),
                    "w": float(box_width),
                    "h": float(box_height),
                }
        except ValueError:
            box = None
        found.append((len(tokens), box))
    return found


def _raster_style_findings(png: Path, *, theme: str = "light") -> list[Finding]:
    findings: list[Finding] = []
    decoded = _decode_png_rgb(png)
    if decoded is None:
        return findings
    width, height, rgb = decoded
    if width < MIN_RASTER_DIMENSION or height < MIN_RASTER_DIMENSION:
        return findings
    arr = rgb.astype(np.float32) / np.float32(255.0)
    lum = arr.mean(axis=2)
    high = arr.max(axis=2)
    low = arr.min(axis=2)
    sat = (high - low) / np.maximum(high, np.float32(1e-6))
    is_dark = theme == "dark"
    if is_dark:
        canvas_dark = float(np.mean(lum <= 0.25))
        bright = float(np.mean(lum >= 0.85))
        colored = float(np.mean((sat >= 0.12) & (lum > 0.10) & (lum < 0.90)))
        if canvas_dark < MIN_RASTER_LIGHT_RATIO:
            findings.append(
                Finding(
                    "style",
                    f"infographic.png canvas is not dark: {canvas_dark:.1%} dark "
                    f"(< {MIN_RASTER_LIGHT_RATIO:.0%})",
                )
            )
        if bright > MAX_RASTER_DARK_RATIO:
            findings.append(
                Finding(
                    "style",
                    f"infographic.png has too much bright coverage: {bright:.1%} "
                    f"(> {MAX_RASTER_DARK_RATIO:.0%})",
                )
            )
        if not (MIN_RASTER_COLORED_RATIO <= colored <= 0.45):
            findings.append(
                Finding(
                    "style",
                    f"infographic.png colored area is {colored:.1%}, outside "
                    f"{MIN_RASTER_COLORED_RATIO:.0%}-45%",
                )
            )
    else:
        light = float(np.mean(lum >= 0.90))
        dark = float(np.mean(lum <= 0.35))
        colored = float(np.mean((sat >= 0.10) & (lum > 0.30) & (lum < 0.97)))
        if light < MIN_RASTER_LIGHT_RATIO:
            findings.append(
                Finding(
                    "style",
                    f"infographic.png canvas is not light: {light:.1%} near-white "
                    f"(< {MIN_RASTER_LIGHT_RATIO:.0%})",
                )
            )
        if dark > MAX_RASTER_DARK_RATIO:
            findings.append(
                Finding(
                    "style",
                    f"infographic.png has too much dark coverage: {dark:.1%} "
                    f"(> {MAX_RASTER_DARK_RATIO:.0%})",
                )
            )
        if not (MIN_RASTER_COLORED_RATIO <= colored <= MAX_RASTER_COLORED_RATIO):
            findings.append(
                Finding(
                    "style",
                    f"infographic.png colored area is {colored:.1%}, outside "
                    f"{MIN_RASTER_COLORED_RATIO:.0%}-{MAX_RASTER_COLORED_RATIO:.0%}",
                )
            )
    words = _ocr_fallback_words(width, height, rgb, dark=is_dark)
    if words is not None:
        total = sum(count for count, _box in words)
        boxes = [box for _count, box in words if box is not None]
        area = _union_area(boxes)
        ratio = area / float(width * height)
        if total > MAX_REVIEW_WORDS:
            findings.append(
                Finding(
                    "style",
                    f"infographic.png OCR reads {total} words (> {MAX_REVIEW_WORDS})",
                )
            )
        if ratio > MAX_TEXT_AREA_RATIO:
            findings.append(
                Finding(
                    "style",
                    f"infographic.png OCR text area covers {ratio:.1%} (> {MAX_TEXT_AREA_RATIO:.0%})",
                )
            )
    return findings


def _style_findings(browser: Any, render_dir: Path) -> list[Finding]:
    findings: list[Finding] = []
    brief_findings, review_mode = _brief_style_findings(render_dir)
    findings.extend(brief_findings)
    review_html = render_dir / "infographic" / "review.html"
    if review_html.is_file() and review_html.stat().st_size > 0:
        if browser is not None:
            try:
                findings.extend(inspect_review_html(browser, review_html))
            except Exception as error:  # noqa: BLE001 - browser failures must fail the check
                detail = str(error).splitlines()[0][:200] if str(error) else ""
                findings.append(
                    Finding(
                        "style",
                        f"review.html inspection failed: {type(error).__name__}: {detail}".rstrip(
                            ": "
                        ),
                    )
                )
    elif review_mode and not any("review.html" in f.message for f in findings):
        findings.append(
            Finding(
                "style",
                "missing infographic/review.html for review-mode poster",
            )
        )
    png = render_dir / "infographic.png"
    if review_mode and png.is_file() and png.stat().st_size > 0:
        theme = "light"
        if review_html.is_file():
            with contextlib.suppress(OSError, UnicodeError):
                if 'data-theme="dark"' in review_html.read_text(encoding="utf-8"):
                    theme = "dark"
        findings.extend(_raster_style_findings(png, theme=theme))
    return findings


def _primary_family(family: str) -> str:
    for part in family.split(","):
        name = part.strip().strip("\"'")
        if name:
            return name
    return ""


def _overflow_findings(data: dict[str, Any], mode: str) -> list[Finding]:
    scroll = max(int(data.get("scrollWidth", 0)), int(data.get("bodyScrollWidth", 0)))
    client = int(data.get("clientWidth", 0))
    offenders = data.get("offenders") or []
    findings: list[Finding] = []
    if scroll > client + 1:
        detail = f"page scrolls horizontally (scrollWidth {scroll} > clientWidth {client})"
        if offenders:
            first = offenders[0]
            name = first.get("cls") or first.get("tag") or "element"
            text = first.get("text") or ""
            detail += f"; e.g. {name} {text!r} at x={first.get('left')}..{first.get('right')}"
        findings.append(Finding("overflow", f"{mode}: {detail}"))
    elif offenders:
        first = offenders[0]
        name = first.get("cls") or first.get("tag") or "element"
        text = first.get("text") or ""
        findings.append(
            Finding(
                "overflow",
                f"{mode}: element {name} {text!r} extends past the viewport "
                f"(x={first.get('left')}..{first.get('right')})",
            )
        )
    return findings


def _font_findings(
    context: Any, page: Any, tuples: list[dict[str, Any]], mode: str
) -> list[Finding]:
    findings: list[Finding] = []
    if not tuples:
        return findings
    look_name = str(
        page.evaluate(
            "() => getComputedStyle(document.documentElement)"
            ".getPropertyValue('--xplico-look').trim()"
        )
    )
    if look_name == "sorting":
        # The sorting look intentionally draws with its CMU Serif / system stack.
        return findings
    cdp = context.new_cdp_session(page)
    cdp.send("DOM.enable")
    cdp.send("CSS.enable")
    root = cdp.send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
    for item in tuples:
        primary = _primary_family(str(item.get("family") or ""))
        sample = ".".join(
            part for part in (str(item.get("tag") or ""), str(item.get("cls") or "")) if part
        )
        text = str(item.get("text") or "")
        if primary not in EXPECTED_FONTS:
            findings.append(
                Finding(
                    "font",
                    f"{mode}: font fallback: {sample} {text!r} uses {primary or 'an unknown family'!r} "
                    f"instead of bundled {' / '.join(EXPECTED_FONTS)}",
                )
            )
            continue
        node_id = cdp.send(
            "DOM.querySelector",
            {"nodeId": root, "selector": f'[data-xplico-font-probe="{item.get("probe")}"]'},
        )["nodeId"]
        if not node_id:
            findings.append(
                Finding("font", f"{mode}: font fallback: could not inspect {sample} {text!r}")
            )
            continue
        fonts = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": node_id}).get("fonts", [])
        custom = any(
            font.get("isCustomFont")
            and font.get("familyName") == primary
            and int(font.get("glyphCount", 0)) > 0
            for font in fonts
        )
        if not custom:
            rendered = (
                ", ".join(sorted({str(font.get("familyName")) for font in fonts})) or "no font"
            )
            findings.append(
                Finding(
                    "font",
                    f"{mode}: font fallback: bundled {primary!r} was not used for {sample} {text!r}; "
                    f"rendered with {rendered}",
                )
            )
            continue
        others = [font for font in fonts if not font.get("isCustomFont")]
        other_glyphs = sum(int(font.get("glyphCount", 0)) for font in others)
        if other_glyphs:
            non_ascii = sum(1 for char in str(item.get("allText") or "") if ord(char) > 127)
            if other_glyphs > non_ascii:
                families = ", ".join(sorted({str(font.get("familyName")) for font in others}))
                findings.append(
                    Finding(
                        "font",
                        f"{mode}: font fallback: {other_glyphs} glyph(s) in {sample} {text!r} "
                        f"used system {families}",
                    )
                )
    return findings


def _scene_findings(scenes: list[dict[str, Any]]) -> list[Finding]:
    findings: list[Finding] = []
    for scene in scenes:
        index = int(scene.get("i", 0)) + 1
        kind = str(scene.get("type") or "unknown")
        scene_label = f"scene {index} ({kind})"
        if scene.get("error"):
            findings.append(Finding("page", str(scene["error"]), scene_label))
            continue
        for heading in scene.get("undefined_headings", []):
            selector = heading.get("selector") or "heading"
            findings.append(
                Finding(
                    "undefined",
                    f'visible heading renders literal "undefined" ({selector})',
                    scene_label,
                )
            )
        for collision in scene.get("collisions", []):
            source = collision.get("source") or "label"
            label = collision.get("label") or ""
            target = collision.get("target") or "text"
            text = collision.get("text") or ""
            overlap = collision.get("overlap") or [0, 0]
            findings.append(
                Finding(
                    "collision",
                    f"{source} {label!r} overlaps {target} {text!r} "
                    f"({overlap[0]:g}x{overlap[1]:g} px at 1920x1080)",
                    scene_label,
                )
            )
    return findings


def _inspect_viewport(
    browser: Any,
    page_path: Path,
    mode: str,
    width: int,
    height: int,
    mobile: bool,
    with_scenes: bool,
) -> list[Finding]:
    context = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2 if mobile else 1,
        is_mobile=mobile,
        offline=True,
        reduced_motion="reduce",
    )
    # Keep inspection offline even if a page tries to fetch an external resource.
    context.route("http://**", lambda route: route.abort())
    context.route("https://**", lambda route: route.abort())
    page = context.new_page()
    try:
        page.goto(page_path.as_uri(), wait_until="load", timeout=PAGE_LOAD_TIMEOUT_MS)
        page.wait_for_function(
            "() => window.xplicoPage !== undefined", timeout=PAGE_LOAD_TIMEOUT_MS
        )
        page.evaluate("() => document.fonts.ready")
        data = page.evaluate(PAGE_JS)
        findings = _overflow_findings(data.get("overflow") or {}, mode)
        findings.extend(_font_findings(context, page, data.get("fonts") or [], mode))
        if with_scenes:
            scene_data = page.evaluate(SCENES_JS)
            if scene_data.get("error"):
                findings.append(
                    Finding("page", f"{mode}: page checks failed: {scene_data['error']}")
                )
            else:
                findings.extend(_scene_findings(scene_data.get("scenes") or []))
        return findings
    finally:
        context.close()


def _inspect_page(browser: Any, page_path: Path) -> list[Finding]:
    findings = _inspect_viewport(browser, page_path, *DESKTOP, with_scenes=True)
    findings.extend(_inspect_viewport(browser, page_path, *MOBILE, with_scenes=False))
    return findings


def _video_findings(render_dir: Path, *, allow_silent: bool = False) -> list[Finding]:
    findings: list[Finding] = []
    run_data, _ = _loads_json_object(render_dir / "run.json")
    if isinstance(run_data, dict):
        for warning in run_data.get("layout_warnings") or []:
            text = str(warning)
            if "leaves the frame" in text or "overlaps code" in text:
                findings.append(Finding("video", f"run.json layout_warnings: {text}"))
    video = render_dir / "video.mp4"
    if not video.is_file():
        return findings
    report = check_video(video, allow_silent=allow_silent)
    for msg in report.failures:
        findings.append(Finding("video", msg))
    return findings


def inspect_render(browser: Any, render_dir: Path, *, allow_silent: bool = False) -> list[Finding]:
    """Run artifact, poster-style, video/motion, and page checks for one render directory."""
    findings = check_artifacts(render_dir)
    findings.extend(_style_findings(browser, render_dir))
    findings.extend(_video_findings(render_dir, allow_silent=allow_silent))
    page_path = render_dir / "page.html"
    if not page_path.is_file() or page_path.stat().st_size == 0:
        findings.append(Finding("page", "missing page.html; cannot inspect scenes or fonts"))
        return findings
    findings.extend(_inspect_page(browser, page_path))
    return findings


def _render_report(
    browser: Any,
    browser_error: str | None,
    target: RenderTarget,
    *,
    allow_silent: bool = False,
) -> RenderReport:
    pr = _read_pr(target.directory)
    if browser is None:
        findings = check_artifacts(target.directory)
        findings.extend(_style_findings(None, target.directory))
        findings.extend(_video_findings(target.directory, allow_silent=allow_silent))
        findings.append(Finding("page", browser_error or "page checks unavailable"))
    else:
        try:
            findings = inspect_render(browser, target.directory, allow_silent=allow_silent)
        except Exception as error:  # noqa: BLE001 - any browser failure must fail the render
            detail = str(error).splitlines()[0][:240] if str(error) else ""
            findings = check_artifacts(target.directory)
            findings.extend(_style_findings(None, target.directory))
            findings.extend(_video_findings(target.directory, allow_silent=allow_silent))
            findings.append(
                Finding(
                    "page", f"page checks failed: {type(error).__name__}: {detail}".rstrip(": ")
                )
            )
    return RenderReport(
        label=target.label,
        pr=pr,
        directory=target.relative,
        status="PASS" if not findings else "FAIL",
        findings=findings,
    )


def _print_human(reports: list[RenderReport]) -> None:
    for report in reports:
        title = report.label + (
            f" ({report.pr})" if report.pr and report.pr != report.label else ""
        )
        print(f"{report.status} {title}")
        for finding in report.findings:
            scene = f" {finding.scene}:" if finding.scene else ""
            print(f"  [{finding.category}]{scene} {finding.message}")
    passed = sum(1 for report in reports if report.status == "PASS")
    print(f"{passed} passed, {len(reports) - passed} failed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check existing Xplico renders for artifact style defects, offline."
    )
    parser.add_argument(
        "paths",
        nargs="+",
        type=Path,
        help="Render output directory or parent directory containing renders",
    )
    parser.add_argument("--json", action="store_true", help="Print a machine-readable report")
    parser.add_argument(
        "--allow-silent",
        action="store_true",
        help="Explicit waiver skipping audio loudness checks on preview-only videos.",
    )
    args = parser.parse_args(argv)

    targets = discover_renders(args.paths)
    if not targets:
        message = "no render directories with run.json or page.html found under: " + ", ".join(
            str(path) for path in args.paths
        )
        if args.json:
            print(
                json.dumps(
                    {
                        "status": "FAIL",
                        "summary": {"total": 0, "passed": 0, "failed": 0},
                        "renders": [],
                        "error": message,
                    },
                    indent=2,
                )
            )
        else:
            print(f"FAIL: {message}")
        return 1

    browser: Any = None
    playwright: Any = None
    browser_error: str | None = None
    try:
        from playwright.sync_api import sync_playwright

        playwright = sync_playwright().start()
        browser = playwright.chromium.launch(headless=True)
    except Exception as error:  # noqa: BLE001 - report missing browser as a failed check
        detail = str(error).splitlines()[0][:200] if str(error) else ""
        browser_error = f"page checks unavailable: {type(error).__name__}: {detail}".rstrip(": ")
        with contextlib.suppress(Exception):
            if playwright is not None:
                playwright.stop()
        playwright = None
        browser = None

    reports: list[RenderReport] = []
    try:
        for target in targets:
            reports.append(
                _render_report(browser, browser_error, target, allow_silent=args.allow_silent)
            )
    finally:
        with contextlib.suppress(Exception):
            if browser is not None:
                browser.close()
        with contextlib.suppress(Exception):
            if playwright is not None:
                playwright.stop()

    passed = sum(1 for report in reports if report.status == "PASS")
    failed = len(reports) - passed
    if args.json:
        print(
            json.dumps(
                {
                    "status": "PASS" if failed == 0 else "FAIL",
                    "summary": {"total": len(reports), "passed": passed, "failed": failed},
                    "renders": [report.as_dict() for report in reports],
                },
                indent=2,
            )
        )
    else:
        _print_human(reports)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
