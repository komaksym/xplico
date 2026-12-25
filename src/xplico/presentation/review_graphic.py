"""Draw a local 2.5D isometric review poster from the checked board and PR map."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from xplico.explainer.review import Review, Stop
from xplico.fonts import FONT_WAIT_JS, font_face_css, font_license_notice
from xplico.presentation.infographic import BriefLine, InfographicBrief, Relation
from xplico.styles import SLAB_TONES, SlabTone, slab_tone
from xplico.styles import STRIPE_EDITORIAL as _S

DISCLOSURE = "Generated locally by Xplico"

MAX_SLABS = 6
MIN_SLABS = 2
MAX_LABEL_WORDS = 5
MIN_LABEL_WORDS = 2
MAX_HEADLINE_WORDS = 5
MAX_TOTAL_WORDS = 36

CANVAS_W = 1920
CANVAS_H = 1080
CENTER_X = 960
SLAB_HALF_W = 460
SLAB_EXTRUSION = 26
CALLOUT_WIDTH = 364
CALLOUT_LEFT_X = 96
CALLOUT_RIGHT_X = 1460
CALLOUT_MIN_GAP = 64
CALLOUT_MIN_CENTER = 190
CALLOUT_MAX_CENTER = 1000

ICON_ROLES = (
    "parser",
    "router",
    "compute",
    "guard",
    "storage",
    "test",
    "docs",
    "module",
)


@dataclass(frozen=True, slots=True)
class Slab:
    """One architectural layer in the isometric stack."""

    id: str
    label: str
    tone: str
    icon_role: str
    children: tuple[str, ...] = ()
    links: tuple[str, ...] = ()


_MINOR = frozenset(
    {
        "a",
        "an",
        "and",
        "as",
        "at",
        "by",
        "for",
        "from",
        "in",
        "of",
        "on",
        "or",
        "the",
        "to",
        "via",
        "vs",
        "with",
    }
)
_TAIL_TRIM = _MINOR | frozenset(
    {
        "etc",
        "then",
        "now",
        "also",
        "only",
        "its",
        "their",
        "his",
        "her",
        "our",
        "your",
        "this",
        "that",
        "these",
        "those",
        "just",
    }
)
_LEADING_VERBS = frozenset(
    {
        "add",
        "adds",
        "added",
        "fix",
        "fixes",
        "fixed",
        "make",
        "makes",
        "made",
        "update",
        "updates",
        "updated",
        "change",
        "changes",
        "changed",
        "remove",
        "removes",
        "removed",
        "introduce",
        "introduces",
        "introduced",
        "allow",
        "allows",
        "allowed",
        "support",
        "supports",
        "supported",
        "use",
        "uses",
        "used",
        "move",
        "moves",
        "moved",
        "refactor",
        "refactors",
        "refactored",
        "set",
        "sets",
        "enable",
        "enables",
        "disable",
        "disables",
        "wrap",
        "wraps",
        "wrapped",
        "check",
        "checks",
        "checked",
        "improve",
        "improves",
        "improved",
    }
)

_ICON_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "test",
        (
            "test",
            "tests",
            "testing",
            "regression",
            "assert",
            "asserts",
            "assertion",
            "verify",
            "verified",
            "verification",
            "coverage",
            "proof",
            "suite",
            "spec",
            "specs",
            "fixture",
            "fixtures",
        ),
    ),
    (
        "docs",
        (
            "doc",
            "docs",
            "documentation",
            "readme",
            "release",
            "note",
            "notes",
            "summary",
            "report",
            "guide",
            "reference",
            "changelog",
            "comment",
            "comments",
            "docstring",
        ),
    ),
    (
        "guard",
        (
            "guard",
            "gate",
            "permission",
            "permissions",
            "auth",
            "authz",
            "authorize",
            "allow",
            "safety",
            "security",
            "lock",
            "shield",
            "check",
            "checks",
            "validate",
            "validation",
            "validator",
            "policy",
            "protect",
            "reject",
            "deny",
            "denied",
            "wrong",
            "fail",
            "failed",
            "failure",
            "error",
            "bug",
            "risk",
            "shared",
            "core",
            "foundation",
        ),
    ),
    (
        "parser",
        (
            "parse",
            "parser",
            "parsing",
            "token",
            "tokens",
            "tokenize",
            "tokenizer",
            "lex",
            "lexer",
            "syntax",
            "input",
            "entry",
            "request",
            "requests",
            "protocol",
        ),
    ),
    (
        "router",
        (
            "router",
            "routing",
            "route",
            "routes",
            "dispatch",
            "dispatcher",
            "switch",
            "branch",
            "branches",
            "select",
            "selection",
            "index",
            "indexer",
            "moe",
            "expert",
            "experts",
            "schedule",
            "scheduler",
            "matrix",
            "path",
            "flow",
            "fallback",
            "admin",
        ),
    ),
    (
        "storage",
        (
            "storage",
            "store",
            "stored",
            "cache",
            "cached",
            "ledger",
            "database",
            "db",
            "sql",
            "persist",
            "save",
            "saved",
            "buffer",
            "buffers",
            "state",
            "checkpoint",
            "shipping",
            "ship",
            "price",
            "prices",
            "pricing",
            "total",
            "totals",
            "tax",
            "taxes",
            "order",
            "orders",
            "checkout",
            "cart",
            "payment",
            "money",
            "quantity",
            "inventory",
            "file",
            "files",
            "manifest",
            "config",
            "configuration",
            "build",
            "dependency",
            "dependencies",
            "queue",
        ),
    ),
    (
        "compute",
        (
            "compute",
            "computes",
            "computation",
            "calculation",
            "calculations",
            "calculate",
            "calc",
            "kernel",
            "kernels",
            "engine",
            "render",
            "renders",
            "renderer",
            "execute",
            "execution",
            "runtime",
            "run",
            "runs",
            "worker",
            "workers",
            "gpu",
            "gpus",
            "cuda",
            "triton",
            "attention",
            "tensor",
            "tensors",
            "wrapper",
            "wrappers",
            "async",
            "await",
            "thread",
            "threads",
            "process",
            "processor",
            "operation",
            "operations",
            "ops",
            "call",
            "calls",
            "handler",
            "handlers",
            "logic",
            "function",
            "functions",
            "method",
            "methods",
            "service",
            "services",
            "prompt",
            "prompts",
            "decode",
            "decoder",
        ),
    ),
    (
        "module",
        (
            "module",
            "modules",
            "package",
            "packages",
            "library",
            "libraries",
            "component",
            "components",
            "layer",
            "layers",
            "interface",
            "adapter",
            "adapters",
            "bridge",
            "mirror",
            "rust",
            "python",
            "api",
            "client",
            "server",
            "class",
            "classes",
            "struct",
            "structs",
            "type",
            "types",
            "code",
            "source",
            "base",
            "target",
        ),
    ),
)
_ROLE_TONE: dict[str, str] = {
    "parser": "mint",
    "router": "lavender",
    "compute": "sky",
    "storage": "sky",
    "guard": "rose",
    "test": "amber",
    "docs": "amber",
    "module": "lavender",
}
_ROLE_LABEL: dict[str, str] = {
    "parser": "Input Parser",
    "router": "Routing Layer",
    "compute": "Compute Layer",
    "guard": "Guard Gate",
    "storage": "Storage Layer",
    "test": "Test Verification",
    "docs": "Documentation Updates",
    "module": "Module Layer",
}
_EXTENSIONS = (
    "py",
    "pyi",
    "rs",
    "go",
    "js",
    "jsx",
    "ts",
    "tsx",
    "c",
    "cc",
    "cpp",
    "cxx",
    "cu",
    "cuh",
    "h",
    "hpp",
    "java",
    "kt",
    "kts",
    "rb",
    "php",
    "swift",
    "scala",
    "cs",
    "md",
    "rst",
    "txt",
    "adoc",
    "json",
    "yaml",
    "yml",
    "toml",
    "ini",
    "cfg",
    "conf",
    "lock",
    "sh",
    "bash",
    "zsh",
    "sql",
    "html",
    "htm",
    "css",
    "scss",
    "sass",
    "less",
    "xml",
    "svg",
    "tf",
    "proto",
    "gradle",
    "cmake",
    "mk",
)
_PATH_RE = re.compile(
    r"(?:[\w.@-]+/)*[\w.@-]+\.(?:" + "|".join(_EXTENSIONS) + r")(?::\d+(?:-\d+)?)?",
    re.IGNORECASE,
)
_LINE_REF_RE = re.compile(r"\b[\w./-]+:\d+(?:-\d+)?\b")
_DIFF_STAT_RE = re.compile(r"(?<![A-Za-z0-9])[+-]\d+(?![A-Za-z0-9])")
_STAT_PHRASE_RE = re.compile(
    r"\b\d+\s+(?:changed\s+)?(?:files?|lines?|additions?|deletions?|changes?|hunks?)\b",
    re.IGNORECASE,
)
_PAREN_COUNT_RE = re.compile(r"\(\s*\d+\s*(?:files?|lines?)?\s*\)", re.IGNORECASE)
_PR_SUFFIX_RE = re.compile(r"\s+(?:pr|pull request)\s+[\w.-]+/[\w.-]+#\d+\b", re.IGNORECASE)
_PR_SLUG_RE = re.compile(r"\b[\w.-]+/[\w.-]+#\d+\b")


def _words(text: str) -> list[str]:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z][a-z])", " ", text)
    spaced = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", spaced)
    spaced = re.sub(r"[_/\\:;,\[\]\(\)\{\}<>\"'`|=+*#@!?~^%$&]+", " ", spaced)
    spaced = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", spaced)
    spaced = spaced.replace("-", " ")
    return re.findall(r"[A-Za-z][A-Za-z0-9]*|\d+(?:\.\d+)?", spaced)


def _titlecase(words: list[str]) -> str:
    out: list[str] = []
    for index, word in enumerate(words):
        low = word.lower()
        if any(char.isupper() for char in word[1:]) or (word.isupper() and len(word) > 1):
            out.append(word)
        elif low in _MINOR and 0 < index < len(words) - 1:
            out.append(low)
        elif any(char.isdigit() for char in word):
            out.append(word[0].upper() + word[1:])
        else:
            out.append(low[:1].upper() + low[1:])
    return " ".join(out)


def _strip_noise(raw: str) -> str:
    text = raw.replace("`", " ").replace("|", " ")
    text = _PR_SUFFIX_RE.sub(" ", text)
    text = _PR_SLUG_RE.sub(" ", text)
    text = _PATH_RE.sub(" ", text)
    text = _LINE_REF_RE.sub(" ", text)
    text = _DIFF_STAT_RE.sub(" ", text)
    text = _STAT_PHRASE_RE.sub(" ", text)
    text = _PAREN_COUNT_RE.sub(" ", text)
    return text


def _icon_role_for(text: str, hint: str = "", default: str = "module") -> str:
    label_words = {word.lower() for word in _words(text)}
    hint_words = {word.lower() for word in _words(hint)}

    def score_for(role_keywords: tuple[str, ...], words: set[str]) -> int:
        return sum(1 for keyword in role_keywords if keyword in words)

    best_role = default
    best_score = 0
    for role, keywords in _ICON_KEYWORDS:
        score = score_for(keywords, label_words)
        if score > best_score:
            best_score = score
            best_role = role
    if best_score > 0:
        return best_role
    for role, keywords in _ICON_KEYWORDS:
        score = score_for(keywords, hint_words)
        if score > best_score:
            best_score = score
            best_role = role
    return best_role


def _tone_for_role(role: str) -> str:
    return _ROLE_TONE.get(role, "sky")


def _clean_label(raw: str, index: int, role_hint: str | None = None) -> str:
    text = _strip_noise(raw).strip()
    words = _words(text)
    if words and (len(words) > MAX_LABEL_WORDS or text.endswith(".") or " -- " in raw):
        while words and words[0].lower() in _LEADING_VERBS and len(words) > 2:
            words.pop(0)
    while words and words[-1].lower() in _TAIL_TRIM:
        words.pop()
    while words and words[0].lower() in _MINOR:
        words.pop(0)
    if len(words) > MAX_LABEL_WORDS:
        words = words[:MAX_LABEL_WORDS]
        while words and words[-1].lower() in _TAIL_TRIM:
            words.pop()
    role = role_hint or _icon_role_for(text)
    if not words:
        return _ROLE_LABEL.get(role, "Architecture Layer")
    if len(words) == 1:
        word = words[0]
        if word.lower() in {"layer", "stage", "path", "flow", "module", "gate", "check", "store"}:
            words = [word, "System"]
        else:
            words = [word, "Layer"]
    if len(words) > MAX_LABEL_WORDS:
        words = words[:MAX_LABEL_WORDS]
    return _titlecase(words)


def _unique_label(label: str, used: set[str]) -> str:
    if label.casefold() not in used:
        return label
    base_words = label.split()
    suffixes = ("Layer", "Stage", "Path", "Band", "Flow", "Core")
    for suffix in suffixes:
        words = base_words[: MAX_LABEL_WORDS - 1] + [suffix]
        candidate = _titlecase(words)
        if candidate.casefold() not in used:
            return candidate
    first = base_words[0] if base_words else "Architecture"
    for word in ("One", "Two", "Three", "Four", "Five", "Six"):
        candidate = f"{first} {word}"
        if candidate.casefold() not in used:
            return candidate
    return f"{first} Layer"


def _combine_labels(one: str, other: str) -> str:
    wa, wb = one.split(), other.split()
    if wa and wb and wa[-1].lower() == wb[-1].lower() and wa[-1].lower() not in _MINOR:
        common = wa[-1]
        prefix_a = wa[:-1]
        prefix_b = wb[:-1]
        if prefix_a and prefix_b:
            x = prefix_a[-1]
            y = prefix_b[-1]
            plural = common if common.endswith("s") else common + "s"
            words = [x, "and", y, plural] if x.lower() != y.lower() else [x, plural]
            if MIN_LABEL_WORDS <= len(words) <= MAX_LABEL_WORDS:
                return _titlecase(words)
    first_a = next((w for w in wa if w.lower() not in _MINOR), wa[0] if wa else "First")
    first_b = next((w for w in wb if w.lower() not in _MINOR), wb[0] if wb else "Second")
    if first_a.lower() == first_b.lower():
        return _titlecase([first_a, "Variants"])
    words = [first_a, "and", first_b, "Paths"]
    if len(words) > MAX_LABEL_WORDS:
        words = words[:MAX_LABEL_WORDS]
    return _titlecase(words)


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "layer"


def _unique_id(base: str, used: set[str]) -> str:
    candidate = base
    suffix = 2
    while candidate in used:
        candidate = f"{base}-{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def _headline(m: dict[str, Any], board: dict[str, Any]) -> str:
    raw: object = m.get("title")
    if not isinstance(raw, str) or not raw.strip():
        raw = board.get("title")
    text = raw.strip() if isinstance(raw, str) else ""
    text = re.sub(r"^\[[^\]]+\]\s*", "", text)
    text = re.sub(
        r"^(?:feat|fix|chore|docs|refactor|test|perf|build|ci|style|revert)"
        r"(?:\([^)]+\))?!?:\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"^(?:fixed|fixes|closes|resolves)\s+#\d+\s*(?:--|:|-)\s*", "", text, flags=re.I)
    text = _strip_noise(text)
    words = _words(text)
    if len(words) > MAX_HEADLINE_WORDS:
        if words[0].lower() in {"made", "fixed"}:
            words = words[1:]
        while words and words[-1].lower() in _TAIL_TRIM:
            words.pop()
        if len(words) > MAX_HEADLINE_WORDS:
            words = words[:MAX_HEADLINE_WORDS]
            while words and words[-1].lower() in _TAIL_TRIM:
                words.pop()
    while words and words[0].lower() in _MINOR:
        words.pop(0)
    if len(words) == 1:
        words = [words[0], "Change"]
    if not words:
        words = ["Review", "Summary"]
    if len(words) > MAX_HEADLINE_WORDS:
        words = words[:MAX_HEADLINE_WORDS]
    return _titlecase(words)


def _groups_of(scene: dict[str, Any]) -> list[dict[str, Any]]:
    raw = scene.get("groups")
    if not isinstance(raw, list):
        return []
    return [group for group in raw if isinstance(group, dict)]


def _group_id(group: dict[str, Any], index: int) -> str:
    value = group.get("id")
    return str(value) if isinstance(value, str) and value else f"g{index}"


def _comparison(groups: list[dict[str, Any]]) -> bool:
    if len(groups) < 2:
        return False

    def named(group: dict[str, Any], word: str) -> bool:
        text = f"{group.get('id', '')} {group.get('title', '')}"
        return re.search(rf"\b{word}\b", text, re.IGNORECASE) is not None

    if named(groups[0], "before") and named(groups[1], "after"):
        return True
    first_tone = str(groups[0].get("tone", "")).lower()
    second_tone = str(groups[1].get("tone", "")).lower()
    return first_tone == "problem" and second_tone == "change"


def _select_scene(board: dict[str, Any]) -> tuple[dict[str, Any] | None, bool]:
    raw_scenes = board.get("scenes")
    if not isinstance(raw_scenes, list):
        return None, False
    selection = board.get("infographic")
    if (
        isinstance(selection, dict)
        and selection.get("mode") == "storyboard-flow"
        and isinstance(selection.get("scene"), int)
        and not isinstance(selection.get("scene"), bool)
    ):
        index = selection["scene"]
        if 0 <= index < len(raw_scenes):
            candidate = raw_scenes[index]
            if (
                isinstance(candidate, dict)
                and candidate.get("type") == "groups"
                and _groups_of(candidate)
            ):
                groups = _groups_of(candidate)
                return candidate, _comparison(groups)
    scenes = [
        scene
        for scene in raw_scenes
        if isinstance(scene, dict) and scene.get("type") == "groups" and _groups_of(scene)
    ]
    if not scenes:
        return None, False
    comparison_scene = next((scene for scene in scenes if _comparison(_groups_of(scene))), None)
    if comparison_scene is not None:
        return comparison_scene, True
    chosen = max(scenes, key=lambda scene: len(_groups_of(scene)))
    return chosen, False


def _order_groups(
    groups: list[dict[str, Any]], scene: dict[str, Any]
) -> tuple[
    list[str],
    dict[str, dict[str, Any]],
    list[tuple[str, str]],
    dict[str, list[str]],
    dict[str, list[str]],
]:
    by_id: dict[str, dict[str, Any]] = {}
    order_index: dict[str, int] = {}
    for index, group in enumerate(groups):
        gid = _group_id(group, index)
        if gid in by_id:
            continue
        by_id[gid] = group
        order_index[gid] = index
    owner: dict[str, str] = {}
    for gid, group in by_id.items():
        items = group.get("items")
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict) and item.get("id") is not None:
                    owner[str(item["id"])] = gid
    edges: list[tuple[str, str]] = []
    cues = scene.get("cues")
    if isinstance(cues, list):
        for cue in cues:
            if not isinstance(cue, dict) or cue.get("do") not in ("arrow", "fly"):
                continue
            raw_from, raw_to = cue.get("from"), cue.get("to")
            if raw_from is None or raw_to is None:
                continue
            source = owner.get(str(raw_from), str(raw_from))
            target = owner.get(str(raw_to), str(raw_to))
            if (
                source in by_id
                and target in by_id
                and source != target
                and (source, target) not in edges
            ):
                edges.append((source, target))
    adjacency: dict[str, list[str]] = {gid: [] for gid in by_id}
    reverse: dict[str, list[str]] = {gid: [] for gid in by_id}
    indegree: dict[str, int] = {gid: 0 for gid in by_id}
    for source, target in edges:
        adjacency[source].append(target)
        reverse[target].append(source)
        indegree[target] += 1
    ready = sorted((gid for gid in by_id if indegree[gid] == 0), key=order_index.__getitem__)
    ordered: list[str] = []
    visited: set[str] = set()
    while ready:
        gid = ready.pop(0)
        ordered.append(gid)
        visited.add(gid)
        for target in adjacency[gid]:
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
                ready.sort(key=order_index.__getitem__)
    for gid in by_id:
        if gid not in visited:
            ordered.append(gid)
    return ordered, by_id, edges, adjacency, reverse


@dataclass(slots=True)
class _Unit:
    members: list[str]
    split: bool = False
    children_gids: list[str] | None = None
    children_items: list[str] | None = None
    fork_from: str | None = None
    merge_to: str | None = None


def _branch_units(
    ordered: list[str],
    by_id: dict[str, dict[str, Any]],
    adjacency: dict[str, list[str]],
    reverse: dict[str, list[str]],
) -> list[_Unit]:
    order_index = {gid: index for index, gid in enumerate(ordered)}
    units: list[_Unit] = [_Unit([gid]) for gid in ordered]
    unit_of: dict[str, _Unit] = {gid: unit for unit in units for gid in unit.members}

    def insert_unit(unit: _Unit, earliest: int) -> None:
        index = len(units)
        for position, existing in enumerate(units):
            first = min(order_index.get(member, earliest) for member in existing.members)
            if first > earliest:
                index = position
                break
        units.insert(index, unit)

    for gid in ordered:
        targets = sorted(
            (target for target in adjacency.get(gid, []) if target in unit_of),
            key=order_index.__getitem__,
        )
        if len(targets) < 2:
            continue
        source_unit = unit_of[gid]
        if source_unit.split or len(source_unit.members) != 1:
            continue
        chosen: list[tuple[str, _Unit]] = []
        for target in targets:
            unit = unit_of[target]
            if unit is source_unit or unit.split or len(unit.members) != 1:
                continue
            if any(unit is picked for _, picked in chosen):
                continue
            chosen.append((target, unit))
            if len(chosen) == 2:
                break
        if len(chosen) < 2:
            continue
        t1, u1 = chosen[0]
        t2, u2 = chosen[1]
        merged = _Unit([t1, t2], split=True, children_gids=[t1, t2], fork_from=gid)
        earliest = min(order_index[t1], order_index[t2])
        for unit in (u1, u2):
            if unit in units:
                units.remove(unit)
            for member in unit.members:
                unit_of.pop(member, None)
        insert_unit(merged, earliest)
        for member in merged.members:
            unit_of[member] = merged

    for gid in ordered:
        sources = sorted(
            (source for source in reverse.get(gid, []) if source in unit_of),
            key=order_index.__getitem__,
        )
        if len(sources) < 2:
            continue
        target_unit = unit_of[gid]
        if target_unit.split or len(target_unit.members) != 1:
            continue
        chosen_sources: list[tuple[str, _Unit]] = []
        for source in sources:
            unit = unit_of[source]
            if unit is target_unit or unit.split or len(unit.members) != 1:
                continue
            if any(unit is picked for _, picked in chosen_sources):
                continue
            chosen_sources.append((source, unit))
            if len(chosen_sources) == 2:
                break
        if len(chosen_sources) < 2:
            continue
        s1, us1 = chosen_sources[0]
        s2, us2 = chosen_sources[1]
        merged = _Unit([s1, s2], split=True, children_gids=[s1, s2], merge_to=gid)
        earliest = min(order_index[s1], order_index[s2])
        for unit in (us1, us2):
            if unit in units:
                units.remove(unit)
            for member in unit.members:
                unit_of.pop(member, None)
        insert_unit(merged, earliest)
        for member in merged.members:
            unit_of[member] = merged

    # A single group whose title names parallel pieces and lists 2+ sub-components
    # splits into two side-by-side child prisms when the board has no explicit fork.
    if not any(unit.split for unit in units) and len(units) >= MIN_SLABS:
        for unit in list(units):
            if unit.split or len(unit.members) != 1:
                continue
            group = by_id[unit.members[0]]
            title = str(group.get("title", ""))
            lower = title.lower()
            items = group.get("items")
            if not isinstance(items, list) or len(items) < 2:
                continue
            if not (
                re.search(r"\b(?:and|or|parallel|both|two|split)\b", lower)
                or " & " in title
                or " + " in title
                or "/" in title
            ):
                continue
            labels: list[str] = []
            for item in items[:2]:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    child = _clean_label(str(item["text"]), 0)
                    if child and child.casefold() not in {x.casefold() for x in labels}:
                        labels.append(child)
            if len(labels) == 2:
                unit.split = True
                unit.children_items = labels
        # keep units unchanged: a split single group remains one slab layer
    return units


def _fallback_drafts(m: dict[str, Any], board: dict[str, Any]) -> list[dict[str, Any]]:
    files_raw = m.get("files")
    files = (
        [file for file in files_raw if isinstance(file, dict)]
        if isinstance(files_raw, list)
        else []
    )
    symbols_raw = m.get("symbols")
    symbols = (
        [symbol for symbol in symbols_raw if isinstance(symbol, dict)]
        if isinstance(symbols_raw, list)
        else []
    )

    def infer_kind(file: dict[str, Any]) -> str:
        kind = str(file.get("kind", "")).lower()
        path = str(file.get("path", ""))
        lower = path.lower()
        name = lower.rsplit("/", 1)[-1]
        if kind in {"test", "tests"}:
            return "test"
        if kind in {"docs", "doc", "documentation"}:
            return "docs"
        if kind in {"config", "configuration"}:
            return "config"
        if kind in {"generated", "opaque", "lock"}:
            return "opaque"
        if kind == "code":
            return "code"
        if (
            "/test" in lower
            or "tests/" in lower
            or name.startswith("test_")
            or name.endswith("_test.py")
            or name.endswith("_test.go")
            or ".test." in name
            or ".spec." in name
        ):
            return "test"
        if name.endswith((".md", ".rst", ".txt", ".adoc")) or "/docs/" in lower:
            return "docs"
        if name.endswith((".yml", ".yaml", ".toml", ".json", ".ini", ".cfg", ".conf")):
            return "config"
        if name.endswith(".lock") or name in {"cargo.lock", "uv.lock", "package-lock.json"}:
            return "opaque"
        if "/.github/" in lower or name in {"makefile", "dockerfile"}:
            return "config"
        return "code"

    by_kind: dict[str, list[dict[str, Any]]] = {}
    for file in files:
        by_kind.setdefault(infer_kind(file), []).append(file)

    changed_symbols = [
        symbol
        for symbol in symbols
        if symbol.get("status") in ("added", "modified")
        and isinstance(symbol.get("qualname"), str)
        and symbol.get("status") is not None
    ]
    changed_symbols.sort(
        key=lambda s: (
            0 if infer_kind({"path": str(s.get("path", ""))}) == "test" else 1,
            0 if s.get("status") == "added" else 1,
            str(s.get("qualname", "")),
        )
    )

    def symbol_label(symbol: dict[str, Any]) -> str:
        qualname = str(symbol.get("qualname", ""))
        last = qualname.rsplit(".", 1)[-1]
        words = _words(last)
        words = [word for word in words if word.lower() not in {"test", "tests"}]
        if not words:
            return ""
        if len(words) == 1:
            words = [words[0], "Logic"]
        if len(words) > MAX_LABEL_WORDS:
            words = words[:MAX_LABEL_WORDS]
        return _titlecase(words)

    def stem_label(path: str) -> str:
        stem = Path(path).stem
        if stem in {"__init__", "index", "mod", "lib", "main"}:
            return "Core Module"
        words = _words(stem)
        if not words:
            return "Core Module"
        words = words[: MAX_LABEL_WORDS - 1] + ["Module"]
        return _titlecase(words)

    role_order = ("code", "test", "docs", "config", "opaque")
    role_default: dict[str, tuple[str, str, str]] = {
        "code": ("Code Changes", "compute", "sky"),
        "test": ("Test Verification", "test", "amber"),
        "docs": ("Documentation Updates", "docs", "amber"),
        "config": ("Build Configuration", "storage", "sky"),
        "opaque": ("Dependency Updates", "storage", "sky"),
    }
    candidates: list[dict[str, Any]] = []
    used: set[str] = set()
    code_files = by_kind.get("code", [])
    if "code" in by_kind:
        label = ""
        hint = ""
        for symbol in changed_symbols:
            if infer_kind({"path": str(symbol.get("path", ""))}) == "test":
                continue
            label = symbol_label(symbol)
            if label:
                hint = str(symbol.get("qualname", ""))
                break
        if not label and code_files:
            path = str(code_files[0].get("path", ""))
            label = stem_label(path) if path else role_default["code"][0]
            hint = Path(path).stem if path else ""
        if not label:
            label = role_default["code"][0]
        role = _icon_role_for(label, hint, default="compute")
        if role == "module":
            role = "compute"
        label = _unique_label(_clean_label(label, 0), used)
        used.add(label.casefold())
        candidates.append(
            {
                "label": label,
                "role": role,
                "tone": _tone_for_role(role),
                "hint": hint,
                "split_children": (),
            }
        )
    for kind in role_order:
        if kind == "code" or kind not in by_kind:
            continue
        default_label, role, tone = role_default[kind]
        label = _unique_label(_clean_label(default_label, 0, role), used)
        used.add(label.casefold())
        candidates.append(
            {
                "label": label,
                "role": role,
                "tone": tone,
                "hint": kind,
                "split_children": (),
            }
        )

    if len(candidates) < MIN_SLABS:
        top_file = files[0] if files else None
        stem = stem_label(str(top_file.get("path", ""))) if top_file else "Core Module"
        label = _unique_label(_clean_label(stem, 0, "module"), used)
        if label.casefold() in used:
            label = _unique_label("Core Module", used)
        used.add(label.casefold())
        candidates.append(
            {
                "label": label,
                "role": "module",
                "tone": _tone_for_role("module"),
                "hint": "module",
                "split_children": (),
            }
        )

    if len(candidates) < MIN_SLABS:
        fallback = [("Entry Path", "parser"), ("Runtime Behavior", "compute")]
        for label, role in fallback:
            if len(candidates) >= MIN_SLABS:
                break
            unique = _unique_label(_clean_label(label, 0, role), used)
            used.add(unique.casefold())
            candidates.append(
                {
                    "label": unique,
                    "role": role,
                    "tone": _tone_for_role(role),
                    "hint": role,
                    "split_children": (),
                }
            )

    if len(candidates) > 4:
        candidates = candidates[:4]
    return candidates


def _plan(m: dict[str, Any], board: dict[str, Any]) -> tuple[tuple[Slab, ...], bool]:
    scene, comparison = _select_scene(board)
    have_groups = False
    if scene is not None:
        groups = _groups_of(scene)
        have_groups = len(groups) >= MIN_SLABS
    if not have_groups or scene is None:
        drafts = _fallback_drafts(m, board)
        units = None
        by_id: dict[str, dict[str, Any]] = {}
        edges: list[tuple[str, str]] = []
        scene = None
        comparison = False
    else:
        groups = _groups_of(scene)
        ordered, by_id, edges, adjacency, reverse = _order_groups(groups, scene)
        units = _branch_units(ordered, by_id, adjacency, reverse)
        drafts = []

    if units is not None:
        used_labels: set[str] = set()
        used_ids: set[str] = set()
        slab_drafts: list[tuple[Slab, set[str]]] = []
        for unit in units:
            child_labels: list[str] = []
            hint_parts: list[str] = []
            if unit.split and unit.children_gids:
                for index, gid in enumerate(unit.children_gids):
                    group = by_id[gid]
                    role = _icon_role_for(
                        str(group.get("title", "")), str(group.get("sub", "")), default="module"
                    )
                    child_label = _clean_label(str(group.get("title", "")), index, role)
                    child_label = _unique_label(child_label, used_labels)
                    used_labels.add(child_label.casefold())
                    child_labels.append(child_label)
                    hint_parts.append(str(group.get("title", "")))
                    hint_parts.append(str(group.get("sub", "")))
                display_source = _combine_labels(child_labels[0], child_labels[1])
                display_source = _unique_label(display_source, used_labels)
                used_labels.add(display_source.casefold())
                role = _icon_role_for(
                    display_source + " " + " ".join(child_labels),
                    " ".join(hint_parts),
                    default="module",
                )
                tone = _tone_for_role(role)
                label = display_source
                children = tuple(child_labels[:2])
                members = list(unit.members)
                members += [gid for gid in (unit.children_gids or []) if gid not in members]
            else:
                # A split single group with item children.
                group = by_id[unit.members[0]]
                role = _icon_role_for(
                    str(group.get("title", "")), str(group.get("sub", "")), default="module"
                )
                label = _clean_label(str(group.get("title", "")), 0, role)
                label = _unique_label(label, used_labels)
                used_labels.add(label.casefold())
                tone = _tone_for_role(role)
                children = tuple(unit.children_items or ())
                hint_parts = [str(group.get("title", "")), str(group.get("sub", ""))]
                members = list(unit.members)
            sid = _unique_id(_slug(label), used_ids)
            slab = Slab(sid, label, tone, role, children, ())
            slab_drafts.append((slab, set(members)))
        # Cap at six slabs by merging adjacent layers into bands.
        while len(slab_drafts) > MAX_SLABS:
            best_index = 0
            best_words = 99
            best_label = ""
            for index in range(len(slab_drafts) - 1):
                candidate = _combine_labels(
                    slab_drafts[index][0].label, slab_drafts[index + 1][0].label
                )
                count = len(candidate.split())
                if count < best_words:
                    best_words = count
                    best_index = index
                    best_label = candidate
            first, members_a = slab_drafts[best_index]
            second, members_b = slab_drafts[best_index + 1]
            used_labels = {
                slab.label.casefold()
                for slab, _ in slab_drafts
                if slab is not first and slab is not second
            }
            label = _unique_label(best_label, used_labels)
            role = _icon_role_for(label, first.label + " " + second.label, default=first.icon_role)
            tone = _tone_for_role(role)
            sid = _unique_id(_slug(label), used_ids)
            merged_slab = Slab(sid, label, tone, role, (), ())
            slab_drafts[best_index : best_index + 2] = [(merged_slab, members_a | members_b)]
        slabs_list = [slab for slab, _ in slab_drafts]
        final_members = {slab.id: members for slab, members in slab_drafts}
    else:
        used_labels = set()
        used_ids = set()
        slabs_built: list[Slab] = []
        for draft in drafts:
            label = _unique_label(str(draft["label"]), used_labels)
            used_labels.add(label.casefold())
            sid = _unique_id(_slug(label), used_ids)
            role = str(draft.get("role") or _icon_role_for(label))
            tone = str(draft.get("tone") or _tone_for_role(role))
            if tone not in SLAB_TONES:
                tone = _tone_for_role(role)
            slabs_built.append(
                Slab(sid, label, tone, role, tuple(draft.get("split_children") or ()), ())
            )
        slabs_list = slabs_built
        final_members = {slab.id: set() for slab in slabs_list}

    # Compute links.
    n = len(slabs_list)
    if comparison:
        left_count = 1 if n <= 3 else n // 2
        right_count = n - left_count
        if left_count > 0 and right_count > 0:
            # Comparison tones: before is rose, after is mint, proof is amber.
            adjusted: list[Slab] = []
            for index, slab in enumerate(slabs_list):
                if index < left_count:
                    tone = "rose"
                elif index == left_count:
                    tone = "mint"
                else:
                    tone = "amber"
                adjusted.append(
                    Slab(slab.id, slab.label, tone, slab.icon_role, slab.children, slab.links)
                )
            slabs_list = adjusted
    if comparison:
        left_count = 1 if n <= 3 else n // 2
        links: list[list[str]] = [[] for _ in range(n)]
        for index in range(left_count - 1):
            links[index].append(slabs_list[index + 1].id)
        if 0 < left_count < n:
            links[left_count - 1].append(slabs_list[left_count].id)
    elif units is not None:
        id_by_members: dict[str, Slab] = {}
        for slab in slabs_list:
            for member in final_members.get(slab.id, set()):
                id_by_members[member] = slab
        links = [[] for _ in range(n)]
        index_by_id = {slab.id: index for index, slab in enumerate(slabs_list)}
        for source, target in edges:
            source_slab = id_by_members.get(source)
            target_slab = id_by_members.get(target)
            if source_slab is None or target_slab is None or source_slab is target_slab:
                continue
            target_id = target_slab.id
            if target_id not in links[index_by_id[source_slab.id]]:
                links[index_by_id[source_slab.id]].append(target_id)
        if not any(links):
            for index in range(n - 1):
                links[index].append(slabs_list[index + 1].id)
    else:
        links = [[] for _ in range(n)]
        for index in range(n - 1):
            links[index].append(slabs_list[index + 1].id)

    final_slabs: list[Slab] = []
    for index, slab in enumerate(slabs_list):
        final_slabs.append(
            Slab(slab.id, slab.label, slab.tone, slab.icon_role, slab.children, tuple(links[index]))
        )
    return tuple(final_slabs), comparison


def plan_slabs(m: dict[str, Any], board: dict[str, Any]) -> tuple[Slab, ...]:
    """Plan two to six deterministic architectural slabs from the map and board."""

    slabs, _ = _plan(m, board)
    return slabs


# ---------------------------------------------------------------------------
# Review question validation helpers (the poster never renders prose cards,
# but review questions are still validated before a poster is built).


def _changed_refs(m: dict[str, Any]) -> set[tuple[str, int]]:
    changed: set[tuple[str, int]] = set()
    raw_files = m.get("files", [])
    if not isinstance(raw_files, list):
        return changed
    for file in raw_files:
        if not isinstance(file, dict) or not isinstance(file.get("path"), str):
            continue
        hunks = file.get("hunks", [])
        if not isinstance(hunks, list):
            continue
        for hunk in hunks:
            if not isinstance(hunk, dict):
                continue
            rows = hunk.get("lines", [])
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict) or row.get("op") not in ("+", "-"):
                    continue
                if not str(row.get("text", "")).strip():
                    continue
                value = row.get("old") if row["op"] == "-" else row.get("new")
                if isinstance(value, int) and not isinstance(value, bool):
                    changed.add((file["path"], -value if row["op"] == "-" else value))
    return changed


def _ref(value: Any) -> tuple[str, int] | None:
    if not isinstance(value, str) or ":" not in value:
        return None
    path, _, number = value.rpartition(":")
    try:
        line = int(number)
    except ValueError:
        return None
    return (path, line) if path else None


def _scene_refs(scene: dict[str, Any]) -> list[tuple[str, int]]:
    refs: list[tuple[str, int]] = []

    def add(value: Any) -> None:
        found = _ref(value)
        if found is not None and found not in refs:
            refs.append(found)

    cites = scene.get("cite", [])
    if isinstance(cites, list):
        for cite in cites:
            if isinstance(cite, dict):
                add(cite.get("line"))
    items = scene.get("items", [])
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict):
                add(item.get("cite"))
    if scene.get("type") == "diff" and isinstance(scene.get("file"), str):
        rows = scene.get("rows") or []
        if isinstance(rows, list) and rows:
            for row in rows:
                if isinstance(row, dict) and "text" in row and "ref" in row:
                    add(f"{scene['file']}:{row['ref']}")
        else:
            lines = scene.get("lines", [])
            if isinstance(lines, list):
                for row in lines:
                    value = row.get("ref") if isinstance(row, dict) else row
                    if value is not None:
                        add(f"{scene['file']}:{value}")
    return refs


def _scene_evidence(
    scene: dict[str, Any],
    changed: set[tuple[str, int]],
    kinds: dict[str, str],
    stop: Stop | None,
) -> tuple[str, int] | None:
    refs = _scene_refs(scene)
    if stop is not None and stop.path not in {path for path, _ in refs}:
        return (stop.path, stop.line)
    changed_refs = [ref for ref in refs if ref in changed]
    candidates = (
        changed_refs
        if scene.get("type") == "list"
        else [ref for ref in changed_refs if kinds.get(ref[0]) != "test"] or changed_refs
    )
    if candidates:
        return candidates[0]
    if stop is not None:
        return (stop.path, stop.line)
    return None


def _question(scene: dict[str, Any], index: int, path: str) -> str:
    raw = scene.get("review_question")
    question = raw.strip() if isinstance(raw, str) else ""
    if (
        not question.endswith("?")
        or len(question.split()) < 3
        or question.lower().startswith(("verify ", "trace ", "inspect "))
    ):
        raise ValueError(
            f"Scene {index + 1} needs a review_question about observable behavior "
            f"for {path}, such as 'Do failed jobs retry?'"
        )
    return question


def brief(m: dict[str, Any], board: dict[str, Any], review: Review) -> InfographicBrief:
    """Build the minimal review poster brief: 2-5 word headline plus 2-6 slab callouts."""

    # Validation stays intact even though prose questions are no longer drawn.
    raw_files = m.get("files", [])
    files = (
        [file for file in raw_files if isinstance(file, dict)]
        if isinstance(raw_files, list)
        else []
    )
    kinds = {str(file.get("path", "")): str(file.get("kind", "")) for file in files}
    changed = _changed_refs(m)
    scenes = board.get("scenes", [])
    if not isinstance(scenes, list):
        scenes = []
    stops = {stop.scene: stop for stop in review.stops}
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict) or "review_question" not in scene:
            continue
        stop = stops.get(index)
        evidence = _scene_evidence(scene, changed, kinds, stop)
        if evidence is None:
            continue
        path, _line = evidence
        _question(scene, index, path)

    slabs, comparison = _plan(m, board)
    if not (MIN_SLABS <= len(slabs) <= MAX_SLABS):
        raise ValueError(f"review poster needs {MIN_SLABS} to {MAX_SLABS} slabs")
    headline = _headline(m, board)
    if not (2 <= len(headline.split()) <= MAX_HEADLINE_WORDS):
        raise ValueError("review poster headline needs 2 to 5 words")
    lines: list[BriefLine] = [BriefLine("headline", headline)]
    for slab in slabs:
        if not (MIN_LABEL_WORDS <= len(slab.label.split()) <= MAX_LABEL_WORDS):
            raise ValueError(f"review poster slab label {slab.label!r} needs 2 to 5 words")
        lines.append(BriefLine("node", slab.label))
    total_words = sum(len(line.text.split()) for line in lines)
    if total_words > MAX_TOTAL_WORDS:
        raise ValueError(f"review poster text has {total_words} words, over {MAX_TOTAL_WORDS}")

    by_id = {slab.id: slab for slab in slabs}
    relations: list[Relation] = []
    for slab in slabs:
        for target_id in slab.links:
            target = by_id.get(target_id)
            if target is None or target.label == slab.label:
                continue
            relation = Relation(slab.label, target.label, "flow")
            if relation not in relations:
                relations.append(relation)
    if not relations and len(slabs) >= MIN_SLABS:
        if comparison:
            left_count = 1 if len(slabs) <= 3 else len(slabs) // 2
            if left_count < len(slabs):
                relations.append(Relation(slabs[0].label, slabs[left_count].label, "flow"))
        else:
            for one, other in zip(slabs, slabs[1:], strict=False):
                relations.append(Relation(one.label, other.label, "flow"))
    layout = "binary-comparison" if comparison else "structural-breakdown"
    return InfographicBrief(
        headline,
        tuple(lines),
        tuple(relations),
        mode="review",
        tones=tuple(slab.tone for slab in slabs),
        layout=layout,
        graphic=tuple(slabs),
    )


# ---------------------------------------------------------------------------
# Isometric SVG renderer


_ICONS: dict[str, str] = {
    "parser": (
        '<path d="M22 10c-6 0-8 4-8 10v5c0 4-2 5-5 5 3 0 5 1 5 5v5c0 6 2 10 8 10"/>'
        '<path d="M42 10c6 0 8 4 8 10v5c0 4 2 5 5 5-3 0-5 1-5 5v5c0 6-2 10-8 10"/>'
        '<circle cx="32" cy="21" r="3.6"/>'
        '<path d="M32 25v8M32 37l-6 9M32 37l6 9"/>'
        '<circle cx="26" cy="48" r="3"/>'
        '<circle cx="38" cy="48" r="3"/>'
    ),
    "router": (
        '<circle cx="14" cy="32" r="4.6"/>'
        '<path d="M18 32h8M26 32c7 0 5-16 12-16h4M26 32h14M26 32c7 0 5 16 12 16h4"/>'
        '<rect x="42" y="10" width="12" height="12" rx="2"/>'
        '<rect x="42" y="26" width="12" height="12" rx="2"/>'
        '<rect x="42" y="42" width="12" height="12" rx="2"/>'
    ),
    "compute": (
        '<rect x="18" y="18" width="28" height="28" rx="4"/>'
        '<rect x="25" y="25" width="14" height="14" rx="2"/>'
        '<path d="M25 25l14 14M39 25L25 39"/>'
        '<path d="M24 18V10M32 18V10M40 18V10M24 54v-8M32 54v-8M40 54v-8"'
        ' M18 24H10M18 32H10M18 40H10M54 24h-8M54 32h-8M54 40h-8"/>'
    ),
    "guard": (
        '<path d="M32 7l19 7v14c0 12-7 21-19 28-12-7-19-16-19-28V14z"/>'
        '<rect x="24" y="28" width="16" height="13" rx="2"/>'
        '<path d="M27 28v-4a5 5 0 0 1 10 0v4M32 33v3"/>'
    ),
    "storage": (
        '<ellipse cx="32" cy="15" rx="16" ry="6"/>'
        '<path d="M16 15v10c0 3.3 7.2 6 16 6s16-2.7 16-6V15"/>'
        '<path d="M16 29v10c0 3.3 7.2 6 16 6s16-2.7 16-6V29"/>'
        '<path d="M16 43v6c0 3.3 7.2 6 16 6s16-2.7 16-6v-6"/>'
    ),
    "test": (
        '<path d="M32 7l19 7v14c0 12-7 21-19 28-12-7-19-16-19-28V14z"/><path d="M22 31l7 7 13-14"/>'
    ),
    "docs": (
        '<path d="M17 7h21l10 10v40H17z"/>'
        '<path d="M38 7v10h10"/>'
        '<path d="M24 28h17M24 36h17M24 44h11"/>'
    ),
    "module": ('<path d="M32 8l20 11v24L32 54 12 43V19z"/><path d="M12 19l20 11 20-11M32 30v24"/>'),
}

_SHAPE_RE = re.compile(r"<(path|circle|rect|ellipse|line|polyline|polygon)\b")


def _icon_svg(role: str, cx: float, cy: float, scale: float, tone: SlabTone, attr: str) -> str:
    inner = _ICONS.get(role, _ICONS["module"])
    inner = _SHAPE_RE.sub(r'<\1 vector-effect="non-scaling-stroke"', inner)
    sx, sy = 0.96 * scale, 0.40 * scale
    return (
        f'<g {attr} transform="translate({cx:.1f} {cy:.1f}) '
        f'matrix({sx:.4f} {sy:.4f} {-sx:.4f} {sy:.4f} 0 0)">'
        f'<g transform="translate(-32 -32)" fill="none" stroke="{tone.accent}" '
        f'stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">'
        f"{inner}</g></g>"
    )


def _diamond(cx: float, cy: float, half_w: float, half_h: float) -> tuple[tuple[float, float], ...]:
    return (
        (cx, cy - half_h),
        (cx + half_w, cy),
        (cx, cy + half_h),
        (cx - half_w, cy),
    )


def _points(points: tuple[tuple[float, float], ...]) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in points)


def _prism_svg(
    slab: Slab,
    tone: SlabTone,
    cx: float,
    cy: float,
    half_w: float,
    half_h: float,
    extrusion: float,
    icon_scale: float,
    icon_attr: str,
) -> str:
    top, right, bottom, left = _diamond(cx, cy, half_w, half_h)
    left_e = (left[0], left[1] + extrusion)
    bottom_e = (bottom[0], bottom[1] + extrusion)
    right_e = (right[0], right[1] + extrusion)
    shadow_shape = _diamond(cx, cy + 18, half_w * 0.98, half_h * 0.98)
    icon = _icon_svg(slab.icon_role, cx, cy, icon_scale, tone, icon_attr)
    shadow_points = _points(shadow_shape)
    return (
        f'<path d="M {shadow_points.replace(" ", " L ")} Z" fill="#0A2540" '
        f'opacity="0.11" filter="url(#slab-shadow)"/>'
        f'<polygon points="{_points((left, bottom, bottom_e, left_e))}" fill="{tone.left}" '
        f'stroke="{tone.accent}" stroke-opacity="0.45" stroke-width="1.5" '
        f'stroke-linejoin="round"/>'
        f'<polygon points="{_points((bottom, right, right_e, bottom_e))}" fill="{tone.right}" '
        f'stroke="{tone.accent}" stroke-opacity="0.45" stroke-width="1.5" '
        f'stroke-linejoin="round"/>'
        f'<polygon points="{_points((top, right, bottom, left))}" fill="url(#grad-{tone.name})" '
        f'stroke="{tone.accent}" stroke-width="2" stroke-linejoin="round"/>'
        f"{icon}"
    )


@dataclass(slots=True)
class _Placement:
    slab: Slab
    cx: float
    cy: float
    half_w: float
    half_h: float
    extrusion: float
    group: str  # "stack", "left", "right"
    children: tuple[tuple[str, float, float, float, float], ...] = ()


def _geometry(count: int) -> list[tuple[float, float]]:
    heights = {2: 400, 3: 340, 4: 280, 5: 240, 6: 204}
    spacings = {2: 350, 3: 219, 4: 167, 5: 135, 6: 111}
    height = heights.get(count, 204)
    spacing = spacings.get(count, 112)
    half_h = height / 2
    extent = (count - 1) * spacing + height + SLAB_EXTRUSION
    top = 575 - extent / 2
    center_y = top + half_h
    return [(float(CENTER_X), center_y + index * spacing) for index in range(count)]


def _comparison_geometry(
    left_count: int, right_count: int
) -> tuple[list[tuple[float, float]], list[tuple[float, float]], float, float]:
    max_count = max(left_count, right_count)
    if max_count <= 1:
        half_h, spacing = 170.0, 0.0
    elif max_count == 2:
        half_h, spacing = 140.0, 240.0
    else:
        half_h, spacing = 120.0, 180.0
    midpoint = 575 - SLAB_EXTRUSION / 2
    half_w = 210.0

    def places(count: int, cx: float) -> list[tuple[float, float]]:
        if count <= 1:
            return [(cx, midpoint)]
        start = midpoint - (count - 1) * spacing / 2
        return [(cx, start + index * spacing) for index in range(count)]

    return places(left_count, 720.0), places(right_count, 1200.0), half_w, half_h


def _edge_y(placement: _Placement, x: float, *, top: bool) -> float:
    cx, cy, half_w, half_h = placement.cx, placement.cy, placement.half_w, placement.half_h
    if x <= cx:
        ratio = max(0.0, min(1.0, (x - (cx - half_w)) / half_w))
    else:
        ratio = max(0.0, min(1.0, ((cx + half_w) - x) / half_w))
    if top:
        return cy - half_h * ratio
    return cy + half_h * ratio


def _slab_placements(
    slabs: tuple[Slab, ...], comparison: bool
) -> tuple[list[_Placement], list[tuple[int, str]]]:
    placements: list[_Placement] = []
    if comparison:
        left_count = 1 if len(slabs) <= 3 else len(slabs) // 2
        right_count = len(slabs) - left_count
        left_places, right_places, half_w, half_h = _comparison_geometry(left_count, right_count)
        for index in range(left_count):
            slab = slabs[index]
            cx, cy = left_places[index]
            children = _child_geometry(slab, cx, cy, half_w, half_h)
            placements.append(
                _Placement(slab, cx, cy, half_w, half_h, SLAB_EXTRUSION, "left", children)
            )
        for offset in range(right_count):
            slab = slabs[left_count + offset]
            cx, cy = right_places[offset]
            children = _child_geometry(slab, cx, cy, half_w, half_h)
            placements.append(
                _Placement(slab, cx, cy, half_w, half_h, SLAB_EXTRUSION, "right", children)
            )
        sides = [
            (index, "left" if index < left_count else "right") for index in range(len(placements))
        ]
        return placements, sides
    geometry = _geometry(len(slabs))
    half_h_by_count = {2: 200.0, 3: 170.0, 4: 140.0, 5: 120.0, 6: 102.0}
    half_w = float(SLAB_HALF_W)
    half_h = half_h_by_count.get(len(slabs), 102.0)
    for slab, (cx, cy) in zip(slabs, geometry, strict=True):
        children = _child_geometry(slab, cx, cy, half_w, half_h)
        placements.append(
            _Placement(slab, cx, cy, half_w, half_h, SLAB_EXTRUSION, "stack", children)
        )
    sides = [(index, "left" if index % 2 == 0 else "right") for index in range(len(placements))]
    return placements, sides


def _child_geometry(
    slab: Slab, cx: float, cy: float, half_w: float, half_h: float
) -> tuple[tuple[str, float, float, float, float], ...]:
    if len(slab.children) < 2:
        return ()
    gap = 60.0 if half_w > 240 else 40.0
    child_w = (2 * half_w - gap) / 4
    offset = child_w + gap / 2
    child_h = max(46.0, half_h * child_w / half_w)
    return (
        (slab.children[0], cx - offset, cy, child_w, child_h),
        (slab.children[1], cx + offset, cy, child_w, child_h),
    )


def _lanes(placements: list[_Placement], sides: list[tuple[int, str]]) -> dict[int, float]:
    by_side: dict[str, list[tuple[int, float]]] = {"left": [], "right": []}
    for index, side in sides:
        by_side[side].append((index, placements[index].cy))
    result: dict[int, float] = {}
    for entries in by_side.values():
        entries.sort(key=lambda pair: pair[1])
        previous: float | None = None
        placed: list[tuple[int, float]] = []
        for index, desired in entries:
            value = desired if previous is None else max(desired, previous + CALLOUT_MIN_GAP)
            value = max(value, CALLOUT_MIN_CENTER)
            placed.append((index, value))
            previous = value
        if placed and placed[-1][1] > CALLOUT_MAX_CENTER:
            shift = placed[-1][1] - CALLOUT_MAX_CENTER
            placed = [(index, value - shift) for index, value in placed]
            if placed and placed[0][1] < CALLOUT_MIN_CENTER:
                offset = CALLOUT_MIN_CENTER - placed[0][1]
                placed = [(index, value + offset) for index, value in placed]
        for index, value in placed:
            result[index] = value
    return result


def _anchor_for(placement: _Placement, side: str) -> tuple[float, float]:
    if placement.children:
        left_child, right_child = placement.children
        if side == "left":
            _, cx, cy, half_w, half_h = left_child
        else:
            _, cx, cy, half_w, half_h = right_child
        ax = cx - half_w * 0.65 if side == "left" else cx + half_w * 0.65
        ay = cy - half_h * 0.35
        return ax, ay
    if side == "left":
        return placement.cx - placement.half_w * 0.65, placement.cy - placement.half_h * 0.35
    return placement.cx + placement.half_w * 0.65, placement.cy - placement.half_h * 0.35


def _slabs_from_info(info: InfographicBrief) -> tuple[tuple[Slab, ...], bool]:
    if info.graphic:
        slabs = tuple(item for item in info.graphic if isinstance(item, Slab))
        if slabs:
            return slabs, info.layout == "binary-comparison"
    nodes = [line.text.strip() for line in info.lines if line.role == "node" and line.text.strip()]
    tones = list(info.tones)
    built: list[Slab] = []
    used_ids: set[str] = set()
    for index, text in enumerate(nodes):
        role = _icon_role_for(text)
        tone = (
            tones[index]
            if index < len(tones) and tones[index] in SLAB_TONES
            else _tone_for_role(role)
        )
        sid = _unique_id(_slug(text), used_ids)
        built.append(Slab(sid, text, tone, role, (), ()))
    return tuple(built), info.layout == "binary-comparison"


def render_html(info: InfographicBrief) -> str:
    """Render the self-contained 1920x1080 isometric review poster HTML."""

    slabs, comparison = _slabs_from_info(info)
    headline_line = next((line.text for line in info.lines if line.role == "headline"), "")
    headline = html.escape(headline_line or info.title)
    placements, sides = _slab_placements(slabs, comparison)
    lanes = _lanes(placements, sides)

    used_tones = {slab.tone for slab in slabs if slab.tone in SLAB_TONES}
    for placement in placements:
        if not used_tones:
            used_tones.add(placement.slab.tone)
    gradient_defs = []
    for tone_name in sorted(used_tones):
        tone = SLAB_TONES[tone_name]
        gradient_defs.append(
            f'<linearGradient id="grad-{tone.name}" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0%" stop-color="{tone.top}"/>'
            f'<stop offset="100%" stop-color="{tone.right}"/>'
            "</linearGradient>"
        )

    axis = (
        '<line x1="960" y1="170" x2="960" y2="980" stroke="#CBD5E1" '
        'stroke-width="2" stroke-dasharray="7 7"/>'
    )

    guides: list[str] = []
    flow_arrows: list[str] = []
    slabs_svg: list[str] = []
    leaders_svg: list[str] = []
    callouts_html: list[str] = []

    def render_placement(placement: _Placement, is_split_child: bool = False) -> str:
        slab = placement.slab
        tone = slab_tone(slab.tone)
        if not placement.children:
            icon_scale = max(0.46, (2 * placement.half_w) / 920 * 0.98)
            return _prism_svg(
                slab,
                tone,
                placement.cx,
                placement.cy,
                placement.half_w,
                placement.half_h,
                placement.extrusion,
                icon_scale,
                "data-icon",
            )
        children: list[str] = []
        for index, (child_label, cx, cy, half_w, half_h) in enumerate(placement.children):
            child_slab = Slab(slab.id, child_label, slab.tone, slab.icon_role)
            icon_scale = max(0.42, (2 * half_w) / 920 * 0.98)
            attr = "data-icon" if index == 0 else 'class="split-icon"'
            body = _prism_svg(
                child_slab,
                tone,
                cx,
                cy,
                half_w,
                half_h,
                placement.extrusion,
                icon_scale,
                attr,
            )
            children.append(
                f'<g data-split-child data-child="{html.escape(child_label)}">{body}</g>'
            )
        del is_split_child
        return "".join(children)

    # Draw bottom-to-top so upper slabs overlap lower ones with visible bevels.
    for placement in reversed(placements):
        slab = placement.slab
        attrs = (
            f'data-slab data-slab-id="{slab.id}" id="slab-{slab.id}" '
            f'data-tone="{slab.tone}" data-icon-role="{slab.icon_role}"'
        )
        if placement.children:
            attrs += " data-split"
        slabs_svg.append(f"<g {attrs}>{render_placement(placement)}</g>")

    # Structural flow connectors and split fork/merge guides.
    def edge_y(placement: _Placement, x: float, *, top: bool) -> float:
        if placement.children:
            child = placement.children[0] if x <= placement.cx else placement.children[1]
            _, cx, cy, half_w, half_h = child
            if x <= cx:
                ratio = max(0.0, min(1.0, (x - (cx - half_w)) / half_w))
            else:
                ratio = max(0.0, min(1.0, ((cx + half_w) - x) / half_w))
            if top:
                return cy - half_h * ratio
            return cy + half_h * ratio
        return _edge_y(placement, x, top=top)

    def flow_between(upper: _Placement, lower: _Placement) -> list[str]:
        if upper.children or lower.children:
            return []
        spacing = lower.cy - upper.cy
        half_h = (upper.half_h + lower.half_h) / 2
        extrusion = (upper.extrusion + lower.extrusion) / 2
        ratio = (spacing - extrusion - 80) / (2 * half_h)
        ratio = min(0.5, max(0.12, ratio))
        offset = upper.half_w * (1 - ratio)
        arrows: list[str] = []
        for x in (upper.cx - offset, upper.cx + offset):
            if not (
                min(upper.cx - upper.half_w, lower.cx - lower.half_w) + 8
                <= x
                <= max(upper.cx + upper.half_w, lower.cx + lower.half_w) - 8
            ):
                continue
            start_y = edge_y(upper, x, top=False)
            end_y = edge_y(lower, x, top=True)
            if end_y - start_y < 14:
                continue
            arrows.append(
                f'<path d="M {x:.1f} {start_y:.1f} V {end_y:.1f}" fill="none" '
                f'stroke="#0A2540" stroke-width="3" stroke-linecap="round" '
                f'marker-end="url(#flow-arrow)"/>'
            )
        return arrows

    if not comparison:
        for index in range(len(placements) - 1):
            upper = placements[index]
            lower = placements[index + 1]
            flow_arrows.extend(flow_between(upper, lower))
            if lower.children:
                for _child_label, cx, cy, _half_w, half_h in lower.children:
                    prev_y = _edge_y(upper, cx, top=False)
                    child_top = cy - half_h
                    if prev_y < child_top - 4:
                        guides.append(
                            f'<path d="M {cx:.1f} {prev_y:.1f} V {child_top:.1f}" fill="none" '
                            f'stroke="#0A2540" stroke-width="2.4" stroke-dasharray="6 5" '
                            f'stroke-linecap="round"/>'
                        )
            if upper.children:
                for _child_label, cx, cy, _half_w, half_h in upper.children:
                    child_bottom = cy + half_h
                    next_y = _edge_y(lower, cx, top=True)
                    if next_y > child_bottom + 4:
                        guides.append(
                            f'<path d="M {cx:.1f} {child_bottom:.1f} V {next_y:.1f}" fill="none" '
                            f'stroke="#0A2540" stroke-width="2.4" stroke-dasharray="6 5" '
                            f'stroke-linecap="round"/>'
                        )
        if placements and placements[0].children:
            first = placements[0]
            for _child_label, cx, cy, _half_w, half_h in first.children:
                guides.append(
                    f'<path d="M {cx:.1f} 170 V {cy - half_h:.1f}" fill="none" '
                    f'stroke="#0A2540" stroke-width="2.4" stroke-dasharray="6 5" '
                    f'stroke-linecap="round"/>'
                )
        if len(placements) >= 2 and placements[-1].children:
            last = placements[-1]
            for _child_label, cx, cy, _half_w, half_h in last.children:
                guides.append(
                    f'<path d="M {cx:.1f} {cy + half_h:.1f} V 980" fill="none" '
                    f'stroke="#0A2540" stroke-width="2.4" stroke-dasharray="6 5" '
                    f'stroke-linecap="round"/>'
                )
    else:
        left = placements[0]
        right = placements[-1] if placements else left
        lx = left.cx + left.half_w
        ly = left.cy
        rx = right.cx - right.half_w
        ry = right.cy
        flow_arrows.append(
            f'<path d="M {lx:.1f} {ly:.1f} H 960 L {rx:.1f} {ry:.1f}" fill="none" '
            f'stroke="#0A2540" stroke-width="3" stroke-linecap="round" '
            f'stroke-linejoin="round" marker-end="url(#flow-arrow)"/>'
        )
        by_group: dict[str, list[_Placement]] = {"left": [], "right": []}
        for placement in placements:
            by_group[placement.group].append(placement)
        for group_placements in by_group.values():
            for index in range(len(group_placements) - 1):
                upper = group_placements[index]
                lower = group_placements[index + 1]
                flow_arrows.extend(flow_between(upper, lower))

    for index, placement in enumerate(placements):
        slab = placement.slab
        tone = slab_tone(slab.tone)
        side = dict(sides)[index]
        lane_y = lanes.get(index, placement.cy)
        ax, ay = _anchor_for(placement, side)
        if side == "left":
            leader_d = f"M {CALLOUT_LEFT_X + CALLOUT_WIDTH} {lane_y:.1f} H 485 L {ax:.1f} {ay:.1f}"
            callout_class = "callout left"
        else:
            leader_d = f"M {CALLOUT_RIGHT_X} {lane_y:.1f} H 1435 L {ax:.1f} {ay:.1f}"
            callout_class = "callout right"
        leaders_svg.append(
            f'<path data-leader="{slab.id}" data-for="{slab.id}" d="{leader_d}" fill="none" '
            f'stroke="{tone.accent}" stroke-width="2.4" stroke-linecap="round" '
            f'stroke-linejoin="round"/>'
            f'<circle data-anchor="{slab.id}" cx="{ax:.1f}" cy="{ay:.1f}" r="5" '
            f'fill="{tone.accent}"/>'
        )
        callouts_html.append(
            f'<div class="{callout_class}" data-callout data-for="{slab.id}" '
            f'style="top:{lane_y:.1f}px">{html.escape(slab.label)}</div>'
        )

    dot_grid = (
        '<svg class="dot-grid" viewBox="0 0 1920 1080" width="1920" height="1080" '
        'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        '<defs><pattern id="dot-grid-pattern" width="24" height="24" '
        'patternUnits="userSpaceOnUse"><circle cx="12" cy="12" r="1.3" '
        'fill="#E3E8EE"/></pattern></defs>'
        '<rect width="1920" height="1080" fill="url(#dot-grid-pattern)"/></svg>'
    )
    stage = (
        '<svg class="stage" viewBox="0 0 1920 1080" width="1920" height="1080" '
        'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        "<defs>"
        f"{''.join(gradient_defs)}"
        '<filter id="slab-shadow" x="-20%" y="-40%" width="140%" height="180%">'
        '<feGaussianBlur stdDeviation="13"/></filter>'
        '<marker id="flow-arrow" viewBox="0 0 10 10" refX="8" refY="5" '
        'markerWidth="6.5" markerHeight="6.5" orient="auto">'
        '<path d="M 0 0 L 10 5 L 0 10 Z" fill="#0A2540"/></marker>'
        "</defs>"
        f"<g data-graphic>{axis}{''.join(guides)}{''.join(slabs_svg)}{''.join(flow_arrows)}</g>"
        f"<g data-leaders>{''.join(leaders_svg)}</g>"
        "</svg>"
    )
    css = f"""{font_face_css()}{_S.css_root_block()}
* {{ box-sizing:border-box; margin:0; padding:0 }}
html, body {{ width:1920px; height:1080px; overflow:hidden; background:#FFFFFF }}
body {{ color:#0A2540; font-family:var(--sans); font-feature-settings:"ss01";
  font-variant-ligatures:none }}
.poster {{ position:relative; width:1920px; height:1080px; overflow:hidden;
  background:#FFFFFF }}
.dot-grid {{ position:absolute; left:0; top:0; width:1920px; height:1080px;
  display:block }}
.stage {{ position:absolute; left:0; top:0; width:1920px; height:1080px;
  display:block }}
h1 {{ position:absolute; left:72px; top:64px; max-width:1500px;
  font:700 52px/1.04 var(--sans); letter-spacing:-0.02em; color:#0A2540;
  white-space:nowrap; font-variant-ligatures:none }}
.callout {{ position:absolute; width:{CALLOUT_WIDTH}px;
  font:700 24px/1.18 var(--sans); letter-spacing:-0.01em; color:#0A2540;
  white-space:normal; overflow-wrap:normal; transform:translateY(-50%);
  font-variant-ligatures:none }}
.callout.left {{ left:{CALLOUT_LEFT_X}px; padding-right:10px; text-align:right }}
.callout.right {{ left:{CALLOUT_RIGHT_X}px; padding-left:10px; text-align:left }}
"""
    callouts_joined = "".join(callouts_html)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<style>{css}</style></head><body><div class="poster">{dot_grid}{stage}'
        f"<h1>{headline}</h1>{callouts_joined}</div>"
        f"{font_license_notice()}</body></html>"
    )


def draw(info: InfographicBrief, path: Path) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": CANVAS_W, "height": CANVAS_H})
        page.set_content(render_html(info))
        page.evaluate(FONT_WAIT_JS)
        page.evaluate(
            """() => {
          const title = document.querySelector('h1');
          if (!title) return;
          let size = parseFloat(getComputedStyle(title).fontSize);
          while (title.scrollWidth > title.clientWidth + 1 && size > 48) {
            size -= 1;
            title.style.fontSize = size + 'px';
          }
        }"""
        )
        page.screenshot(path=str(path))
        browser.close()
