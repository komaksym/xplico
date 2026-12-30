"""Draw a local 2.5D isometric review poster from the checked board and PR map."""

from __future__ import annotations

import html
import math
import re
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from xplico.explainer.review import Review, Stop
from xplico.fonts import FONT_WAIT_JS, font_face_css, font_license_notice
from xplico.presentation.infographic import BriefLine, InfographicBrief, Relation
from xplico.styles import SLAB_TONES, SLAB_TONES_DARK, SlabTone, slab_tone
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
SLAB_HALF_W = 390
SLAB_EXTRUSION = 26
CALLOUT_WIDTH = 376
CALLOUT_LEFT_X = 96
CALLOUT_RIGHT_X = 1448
ANCHOR_GAP = 11.0
ANCHOR_RADIUS = 5.5
GUIDE_COLOR = "#64748B"
LEADER_COLOR = "#64748B"


@dataclass(frozen=True, slots=True)
class _PosterTheme:
    name: str
    color_scheme: str
    canvas: str
    dot_grid: str
    ink: str
    axis: str
    guide: str
    leader: str
    shadow: str
    shadow_bottom_opacity: str
    shadow_upper_opacity: str
    inset_fill: str
    inset_opacity: str
    bridge_top: str
    via_fill: str
    anchor_stroke: str
    reticle_fill: str
    reticle_opacity: float
    tones: dict[str, SlabTone]


_LIGHT_THEME = _PosterTheme(
    name="light",
    color_scheme="light",
    canvas="#FFFFFF",
    dot_grid="#E3E8EE",
    ink="#0A2540",
    axis="#CBD5E1",
    guide=GUIDE_COLOR,
    leader=LEADER_COLOR,
    shadow="#0A2540",
    shadow_bottom_opacity="0.13",
    shadow_upper_opacity="0.055",
    inset_fill="#FFFFFF",
    inset_opacity="0.22",
    bridge_top="#FFFFFF",
    via_fill="#FFFFFF",
    anchor_stroke="#FFFFFF",
    reticle_fill="#FFFFFF",
    reticle_opacity=0.45,
    tones=SLAB_TONES,
)
_DARK_THEME = _PosterTheme(
    name="dark",
    color_scheme="dark",
    canvas="#0E1320",
    dot_grid="#1C2538",
    ink="#ECEFF4",
    axis="#27324A",
    guide="#94A3B8",
    leader="#94A3B8",
    shadow="#02040A",
    shadow_bottom_opacity="0.58",
    shadow_upper_opacity="0.32",
    inset_fill="#FFFFFF",
    inset_opacity="0.06",
    bridge_top="#24324B",
    via_fill="#0E1320",
    anchor_stroke="#0E1320",
    reticle_fill="#FFFFFF",
    reticle_opacity=0.14,
    tones=SLAB_TONES_DARK,
)
_POSTER_THEMES: dict[str, _PosterTheme] = {"light": _LIGHT_THEME, "dark": _DARK_THEME}
_ACTIVE_THEME: ContextVar[_PosterTheme] = ContextVar("xplico_poster_theme", default=_LIGHT_THEME)


def _poster_theme(theme: str) -> _PosterTheme:
    try:
        return _POSTER_THEMES[theme]
    except KeyError as error:
        raise ValueError(f"theme {theme!r} is not one of light, dark") from error


def _white_top(tone: SlabTone, light_t: float) -> str:
    pal = _ACTIVE_THEME.get()
    if pal.name == "dark":
        return _hex_blend(tone.top, tone.accent, 0.22)
    return _hex_blend("#FFFFFF", tone.top, light_t)


def _tint_top(tone: SlabTone, light_t: float) -> str:
    pal = _ACTIVE_THEME.get()
    if pal.name == "dark":
        return _hex_blend(tone.top, tone.accent, 0.34)
    return _hex_blend(tone.left, "#FFFFFF", light_t)


def _art_tone(tone: SlabTone) -> SlabTone:
    pal = _ACTIVE_THEME.get()
    if pal.name != "dark":
        return tone
    # Slightly calmer inner icon accent keeps dark icons crisp inside bright slab rims
    # and prevents Tesseract from reading high-contrast isometric lines as letters.
    return SlabTone(
        name=tone.name,
        top=tone.top,
        left=tone.left,
        right=tone.right,
        accent=_hex_blend(tone.accent, tone.top, 0.42),
        ink=tone.ink,
    )


def _theme_tone(name: str) -> SlabTone:
    return _art_tone(_ACTIVE_THEME.get().tones[name])


CALLOUT_MIN_GAP = 64
CALLOUT_MIN_CENTER = 180
CALLOUT_MAX_CENTER = 960

ICON_ROLES = (
    "parser",
    "router",
    "compute",
    "plugin",
    "ledger",
    "wrapper",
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
        "before",
        "after",
        "against",
        "into",
        "onto",
        "without",
        "through",
        "under",
        "over",
        "between",
        "during",
    }
)
_CLAUSE_PREPS = frozenset(
    {
        "for",
        "of",
        "with",
        "from",
        "in",
        "on",
        "at",
        "to",
        "before",
        "after",
        "against",
        "into",
        "onto",
        "without",
        "through",
        "under",
        "over",
        "between",
        "during",
    }
)
_ACRONYMS: dict[str, str] = {
    term.lower(): term
    for term in (
        "MQTT",
        "HTTP",
        "HTTPS",
        "TCP",
        "UDP",
        "TLS",
        "SSL",
        "SSH",
        "DNS",
        "JSON",
        "YAML",
        "HTML",
        "CSS",
        "SQL",
        "API",
        "CLI",
        "URL",
        "URI",
        "PR",
        "PRs",
        "CI",
        "CD",
        "CPU",
        "GPU",
        "IO",
        "OS",
        "UTF",
        "ASCII",
        "IIFE",
        "AST",
        "DOM",
        "SVG",
        "PNG",
        "PDF",
        "OCR",
        "TTS",
        "EOF",
        "RPC",
        "JWT",
    )
}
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
            "policy",
            "protect",
            "reject",
            "deny",
            "denied",
            "access",
            "firewall",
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
            "decorator",
            "inspect",
            "inspects",
            "check",
            "checks",
            "validate",
            "validation",
            "validator",
            "recognize",
            "recognizes",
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
        "compute",
        (
            "nvfp4",
            "hisparse",
            "cuda",
            "gpu",
            "gpus",
            "kernel",
            "kernels",
            "decode",
            "decoder",
            "tensor",
            "tensors",
            "chip",
            "chips",
            "fp4",
            "fp8",
            "fp16",
            "bf16",
            "int8",
            "triton",
            "aiter",
            "moe",
            "inference",
            "quant",
            "qat",
            "sparse",
            "primts",
            "amd",
            "nvidia",
            "qsa",
            "gdn",
            "attention",
        ),
    ),
    (
        "plugin",
        (
            "plugin",
            "plugins",
            "extension",
            "extensions",
            "adapter",
            "adapters",
            "hook",
            "hooks",
        ),
    ),
    (
        "ledger",
        (
            "tax",
            "taxed",
            "taxes",
            "total",
            "totals",
            "price",
            "prices",
            "payment",
            "payments",
            "billing",
            "invoice",
            "invoices",
            "checkout",
            "saved",
            "save",
            "amount",
            "amounts",
            "cart",
            "ledger",
            "money",
            "subtotal",
            "discount",
            "fee",
            "fees",
            "currency",
            "receipt",
            "undiscounted",
        ),
    ),
    (
        "wrapper",
        (
            "async",
            "await",
            "sync",
            "wrapper",
            "wrappers",
            "wrap",
            "wrapped",
            "decorator",
            "decorators",
            "middleware",
            "request",
            "requests",
            "atomic",
            "view",
            "views",
            "coroutine",
            "coroutines",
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
            "database",
            "db",
            "sql",
            "persist",
            "buffer",
            "buffers",
            "state",
            "checkpoint",
            "shipping",
            "ship",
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
            "deletion",
            "summary",
        ),
    ),
)
_ROLE_TONE: dict[str, str] = {
    "parser": "mint",
    "router": "lavender",
    "compute": "sky",
    "plugin": "lavender",
    "ledger": "sky",
    "wrapper": "sky",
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
    "plugin": "Plugin Module",
    "ledger": "Ledger Summary",
    "wrapper": "Wrapper Layer",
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
    r"(?:[\w.@-]+/)*[\w.@-]+\.(?:" + "|".join(_EXTENSIONS) + r")(?![A-Za-z0-9_])(?::\d+(?:-\d+)?)?",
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
    # Split camelCase only when the lowercase prefix has 3+ chars so names like
    # HiSparse, PyTorch, and FastAPI stay intact while ModelAdmin still splits.
    spaced = re.sub(r"(?<=[a-z]{3})(?=[A-Z][a-z])|(?<=[0-9])(?=[A-Z][a-z])", " ", text)
    spaced = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", spaced)
    spaced = re.sub(r"[_/\\:;,\[\]\(\)\{\}<>\"'`|=+*#@!?~^%$&]+", " ", spaced)
    spaced = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", spaced)
    spaced = spaced.replace("-", " ")
    return re.findall(r"[A-Za-z][A-Za-z0-9]*|\d+(?:\.\d+)?", spaced)


_HYPHEN_PREFIX_RE = re.compile(
    r"(?<![A-Za-z0-9])(non|pre|post|sub|multi|auto|cross|self|co|anti|half|mid)"
    r"_([a-z]{3,})(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def _headline_words(text: str) -> list[str]:
    spaced = _HYPHEN_PREFIX_RE.sub(r"\1-\2", text)
    spaced = re.sub(r"(?<=[a-z]{3})(?=[A-Z][a-z])|(?<=[0-9])(?=[A-Z][a-z])", " ", spaced)
    spaced = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", spaced)
    spaced = re.sub(r"[_/\\:;,\[\]\(\)\{\}<>\"'`|=+*#@!?~^%$&]+", " ", spaced)
    spaced = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", spaced)
    return re.findall(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*|\d+(?:\.\d+)?", spaced)


def _titlecase_token(word: str, *, is_edge: bool) -> str:
    low = word.lower()
    if any(char.isupper() for char in word[1:]) or (word.isupper() and len(word) > 1):
        return word
    if low in _ACRONYMS:
        return _ACRONYMS[low]
    if low in _MINOR and not is_edge:
        return low
    if any(char.isdigit() for char in word):
        return word[0].upper() + word[1:]
    return low[:1].upper() + low[1:]


def _titlecase(words: list[str]) -> str:
    out: list[str] = []
    for index, word in enumerate(words):
        is_edge = index == 0 or index == len(words) - 1
        if "-" in word:
            parts = word.split("-")
            titled = [
                _titlecase_token(part, is_edge=(p_idx == 0 or p_idx == len(parts) - 1))
                for p_idx, part in enumerate(parts)
            ]
            out.append("-".join(titled))
        else:
            out.append(_titlecase_token(word, is_edge=is_edge))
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

    # Prefer explicit test identity over generic nouns such as "totals" or "path".
    test_kws = next(kws for r, kws in _ICON_KEYWORDS if r == "test")
    if score_for(test_kws, label_words) > 0:
        return "test"
    generic = frozenset({"path", "paths", "flow"})
    best_role = default
    best_score = 0
    for role, keywords in _ICON_KEYWORDS:
        effective = label_words - generic if role == "router" else label_words
        score = score_for(keywords, effective)
        if score > best_score:
            best_score = score
            best_role = role
    if best_score > 0:
        return best_role
    # Fall back to generic router words ("path"/"flow") only when no specific role matched.
    router_kws = next(kws for r, kws in _ICON_KEYWORDS if r == "router")
    if score_for(router_kws, label_words) > 0:
        return "router"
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


def _combine_labels(one: str, other: str, noun: str = "Paths") -> str:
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
    words = [first_a, "and", first_b, noun]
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


def _title_noise_score(raw: str) -> int:
    score = 0
    score += len(re.findall(r"[A-Za-z0-9_]+\.[A-Za-z0-9_]+|\(\)|::|@[A-Za-z_]|#\d+|--", raw))
    score += len(re.findall(r"\b[a-z]+_[a-z0-9_]+\b", raw))
    score += len(re.findall(r"\b[a-z]+[A-Z][A-Za-z0-9]*\b|\b[A-Z][a-z]+[A-Z][A-Za-z0-9]*\b", raw))
    return score


def _clean_headline_raw(raw: str) -> str:
    text = raw.strip()
    text = re.sub(r"^\[[^\]]+\]\s*", "", text)
    text = re.sub(
        r"^(?:feat|fix|chore|docs|refactor|test|perf|build|ci|style|revert)"
        r"(?:\([^)]+\))?!?:\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"^(?:fixed|fixes|closes|resolves)\s+#\d+\s*(?:--|:|-)\s*",
        "",
        text,
        flags=re.I,
    )
    return _strip_noise(text)


def _headline(m: dict[str, Any], board: dict[str, Any]) -> str:
    raw_map = m.get("title")
    raw_board = board.get("title")
    map_raw = raw_map if isinstance(raw_map, str) else ""
    board_raw = raw_board if isinstance(raw_board, str) else ""
    if map_raw.strip() and board_raw.strip():
        map_score = _title_noise_score(map_raw)
        board_score = _title_noise_score(board_raw)
        raw = board_raw if board_score <= map_score else map_raw
    else:
        raw = map_raw.strip() or board_raw.strip()
    text = _clean_headline_raw(raw)
    words = _headline_words(text)
    if len(words) > MAX_HEADLINE_WORDS:
        if words[0].lower() in {"made", "fixed"}:
            words = words[1:]
        while words and words[-1].lower() in _TAIL_TRIM:
            words.pop()
        # Keep the concise opening clause when a minor preposition introduces a long tail.
        if len(words) > MAX_HEADLINE_WORDS:
            clause = next(
                (
                    words[:idx]
                    for idx, word in enumerate(words)
                    if 2 <= idx < MAX_HEADLINE_WORDS and word.lower() in _CLAUSE_PREPS
                ),
                None,
            )
            if clause is not None:
                words = clause
        # Preserve a trailing noun only when a 6-word identifier phrase would lose its object.
        if len(words) == MAX_HEADLINE_WORDS + 1 and words[-1].lower() not in _MINOR:
            kept = [word for word in words if word.lower() not in _MINOR]
            if len(kept) == MAX_HEADLINE_WORDS + 1 and len(kept) >= 4:
                drop_idx = len(kept) - 3
                words = kept[:drop_idx] + kept[drop_idx + 1 :]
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


_PARALLEL_CUE_RE = re.compile(
    r"\b(?:distinct|both|parallel|split|fallback|variants|backends|paths|flows|versus|vs)\b",
    re.IGNORECASE,
)
_PROBLEM_TONES = frozenset({"bad", "problem", "risk", "error", "del"})
_SOLUTION_TONES = frozenset({"good", "change", "add", "info", "proof"})
_TONE_CYCLE = ("mint", "lavender", "sky", "rose", "amber")


def _scene_is_problem_majority(scene: dict[str, Any]) -> bool:
    groups = _groups_of(scene)
    if not groups:
        return False
    bad_count = sum(1 for g in groups if str(g.get("tone", "")).lower() in _PROBLEM_TONES)
    return bad_count >= len(groups) / 2


def _scene_parallel_pair(scene: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]] | None:
    groups = _groups_of(scene)
    by_id = {_group_id(g, i): g for i, g in enumerate(groups)}
    cues = scene.get("cues")
    if not isinstance(cues, list):
        return None
    for cue in cues:
        if not isinstance(cue, dict) or cue.get("do") != "arrow":
            continue
        label = str(cue.get("label") or "")
        if not _PARALLEL_CUE_RE.search(label):
            continue
        src = by_id.get(str(cue.get("from") or ""))
        dst = by_id.get(str(cue.get("to") or ""))
        if src is None or dst is None or src is dst:
            continue
        if (
            str(src.get("tone", "")).lower() in _PROBLEM_TONES
            or str(dst.get("tone", "")).lower() in _PROBLEM_TONES
        ):
            continue
        return (src, dst)
    return None


def _scene_representative(
    scene: dict[str, Any],
    *,
    prefer_entry: bool = False,
    exclude: set[int] | None = None,
) -> dict[str, Any]:
    groups = _groups_of(scene)
    if exclude:
        remaining = [g for g in groups if id(g) not in exclude]
        if remaining:
            groups = remaining
    good = [g for g in groups if str(g.get("tone", "")).lower() not in _PROBLEM_TONES]
    pool = good or groups
    if prefer_entry:
        return pool[0]
    for target_tone in ("good", "change", "info"):
        match = next(
            (g for g in pool if str(g.get("tone", "")).lower() == target_tone),
            None,
        )
        if match is not None:
            return match
    return pool[0]


def _select_scenes(board: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
    raw_scenes = board.get("scenes")
    if not isinstance(raw_scenes, list):
        return [], False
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
                return [candidate], _comparison(_groups_of(candidate))
    scenes = [
        scene
        for scene in raw_scenes
        if isinstance(scene, dict) and scene.get("type") == "groups" and _groups_of(scene)
    ]
    if not scenes:
        return [], False
    comparison_scene = next((scene for scene in scenes if _comparison(_groups_of(scene))), None)
    if comparison_scene is not None:
        return [comparison_scene], True
    non_problem = [scene for scene in scenes if not _scene_is_problem_majority(scene)]
    return (non_problem if len(non_problem) >= 2 else scenes), False


def _select_scene(board: dict[str, Any]) -> tuple[dict[str, Any] | None, bool]:
    scenes, comparison = _select_scenes(board)
    if not scenes:
        return None, False
    if comparison:
        return scenes[0], True
    return max(scenes, key=lambda scene: len(_groups_of(scene))), False


def _multi_scene_slabs(scenes: list[dict[str, Any]]) -> list[Slab] | None:
    """Synthesize 4 architectural layers across multiple peer group scenes."""
    if len(scenes) < 3:
        return None
    max_len = max(len(_groups_of(scene)) for scene in scenes)
    tied = [scene for scene in scenes if len(_groups_of(scene)) == max_len]
    if len(tied) < 3:
        return None
    chosen = tied[:4]
    used_labels: set[str] = set()
    used_ids: set[str] = set()
    slabs: list[Slab] = []
    chosen_group_ids: set[int] = set()
    # When exactly 3 multi-group fix scenes exist, prepend the first scene's entry group
    # so the stack reflects input -> fix flows -> proof instead of skipping the source layer.
    if len(chosen) == 3:
        entry = _groups_of(chosen[0])[0]
        chosen_group_ids.add(id(entry))
        entry_role = _icon_role_for(
            str(entry.get("title", "")), str(entry.get("sub", "")), default="storage"
        )
        entry_label = _unique_label(
            _clean_label(str(entry.get("title", "")), 0, entry_role), used_labels
        )
        used_labels.add(entry_label.casefold())
        entry_id = _unique_id(_slug(entry_label), used_ids)
        slabs.append(Slab(entry_id, entry_label, _tone_for_role(entry_role), entry_role))
        scene_plan = [(chosen[0], False), (chosen[1], False), (chosen[2], True)]
    else:
        scene_plan = [(chosen[0], True), (chosen[1], True), (chosen[2], False), (chosen[3], False)]
    for scene, prefer_entry in scene_plan:
        pair = _scene_parallel_pair(scene)
        if pair is not None:
            left_g, right_g = pair
            chosen_group_ids.add(id(left_g))
            chosen_group_ids.add(id(right_g))
            l_role = _icon_role_for(
                str(left_g.get("title", "")), str(left_g.get("sub", "")), default="compute"
            )
            r_role = _icon_role_for(
                str(right_g.get("title", "")), str(right_g.get("sub", "")), default="compute"
            )
            left_label = _unique_label(
                _clean_label(str(left_g.get("title", "")), 0, l_role), used_labels
            )
            used_labels.add(left_label.casefold())
            right_label = _unique_label(
                _clean_label(str(right_g.get("title", "")), 1, r_role), used_labels
            )
            used_labels.add(right_label.casefold())
            label = _unique_label(_combine_labels(left_label, right_label), used_labels)
            used_labels.add(label.casefold())
            role = _icon_role_for(
                label + " " + left_label + " " + right_label,
                str(left_g.get("sub", "")) + " " + str(right_g.get("sub", "")),
                default="compute",
            )
            sid = _unique_id(_slug(label), used_ids)
            slabs.append(Slab(sid, label, _tone_for_role(role), role, (left_label, right_label)))
            continue
        group = _scene_representative(scene, prefer_entry=prefer_entry, exclude=chosen_group_ids)
        chosen_group_ids.add(id(group))
        role = _icon_role_for(
            str(group.get("title", "")), str(group.get("sub", "")), default="compute"
        )
        label = _unique_label(
            _clean_label(str(group.get("title", "")), len(slabs), role), used_labels
        )
        if label.casefold() in used_labels:
            continue
        used_labels.add(label.casefold())
        sid = _unique_id(_slug(label), used_ids)
        slabs.append(Slab(sid, label, _tone_for_role(role), role))
    return slabs if len(slabs) >= MIN_SLABS else None


def _supplement_docs_or_test_slab(
    slabs: list[Slab],
    primary: dict[str, Any],
    scenes: list[dict[str, Any]],
    used_labels: set[str],
    used_ids: set[str],
) -> None:
    """Append one compact docs/test summary slab when a sibling scene supplies a missing role."""
    if len(slabs) >= 4:
        return
    present_roles = {slab.icon_role for slab in slabs}
    for wanted_role in ("docs", "test"):
        if wanted_role in present_roles:
            continue
        for scene in scenes:
            if scene is primary:
                continue
            groups = _groups_of(scene)
            if len(groups) < 2:
                continue
            roles = [
                _icon_role_for(str(g.get("title", "")), str(g.get("sub", "")), default="module")
                for g in groups
            ]
            if not all(role == wanted_role for role in roles):
                continue
            left_label = _clean_label(str(groups[0].get("title", "")), 0, wanted_role)
            right_label = _clean_label(str(groups[1].get("title", "")), 1, wanted_role)
            fallback_noun = "Docs" if wanted_role == "docs" else "Tests"
            combined = _unique_label(
                _combine_labels(left_label, right_label, noun=fallback_noun), used_labels
            )
            used_labels.add(combined.casefold())
            children: tuple[str, ...] = ()
            if (
                left_label.casefold() != right_label.casefold()
                and left_label.casefold() not in used_labels
                and right_label.casefold() not in used_labels
            ):
                children = (left_label, right_label)
            sid = _unique_id(_slug(combined), used_ids)
            slabs.append(Slab(sid, combined, _tone_for_role(wanted_role), wanted_role, children))
            return


def _diversify_tones(slabs: list[Slab]) -> list[Slab]:
    """Keep stacked slabs visually distinct by preferring unused pastel hues."""
    out: list[Slab] = []
    used_all: set[str] = set()
    for slab in slabs:
        tone = slab.tone if slab.tone in SLAB_TONES else _tone_for_role(slab.icon_role)
        prev_tone = out[-1].tone if out else None
        if tone in used_all or tone == prev_tone:
            unused = next((name for name in _TONE_CYCLE if name not in used_all), None)
            if unused is not None:
                tone = unused
            elif tone == prev_tone:
                used_recent = {s.tone for s in out[-2:]}
                tone = next(
                    (name for name in _TONE_CYCLE if name not in used_recent and name != prev_tone),
                    tone,
                )
        used_all.add(tone)
        out.append(Slab(slab.id, slab.label, tone, slab.icon_role, slab.children, slab.links))
    return out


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
    scenes, comparison = _select_scenes(board)
    explicit_selection = (
        isinstance(board.get("infographic"), dict)
        and board["infographic"].get("mode") == "storyboard-flow"
    )
    synthesized = (
        _multi_scene_slabs(scenes) if (not comparison and not explicit_selection) else None
    )
    scene: dict[str, Any] | None = None
    have_groups = False
    if synthesized is not None:
        slabs_list = synthesized
        units = None
        by_id: dict[str, dict[str, Any]] = {}
        edges: list[tuple[str, str]] = []
        drafts: list[dict[str, Any]] = []
        final_members: dict[str, set[str]] = {slab.id: set() for slab in slabs_list}
    else:
        scene = (
            scenes[0]
            if comparison and scenes
            else max(scenes, key=lambda item: len(_groups_of(item)))
            if scenes
            else None
        )
        if scene is not None:
            groups = _groups_of(scene)
            have_groups = len(groups) >= MIN_SLABS
        if not have_groups or scene is None:
            drafts = _fallback_drafts(m, board)
            units = None
            by_id = {}
            edges = []
            scene = None
            comparison = False
        else:
            groups = _groups_of(scene)
            ordered, by_id, edges, adjacency, reverse = _order_groups(groups, scene)
            units = _branch_units(ordered, by_id, adjacency, reverse)
            drafts = []
        slabs_list = []
        final_members = {}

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
        if not comparison and not explicit_selection and scene is not None and len(scenes) >= 2:
            _supplement_docs_or_test_slab(slabs_list, scene, scenes, used_labels, used_ids)
            for slab in slabs_list:
                final_members.setdefault(slab.id, set())
    elif synthesized is None:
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
    else:
        slabs_list = _diversify_tones(slabs_list)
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
        for index in range(n - 1):
            if not links[index] and not final_members.get(slabs_list[index + 1].id):
                links[index].append(slabs_list[index + 1].id)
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


# Kept as canonical SVG shape summaries for role inspection and contract tests.
_ICONS: dict[str, str] = {
    "parser": (
        '<path d="M22 10c-6 0-8 4-8 10v5c0 4-2 5-5 5 3 0 5 1 5 5v5c0 6 2 10 8 10"/>'
        '<path d="M42 10c6 0 8 4 8 10v5c0 4 2 5 5 5-3 0-5 1-5 5v5c0 6-2 10-8 10"/>'
        '<circle cx="32" cy="32" r="9"/>'
        '<circle cx="32" cy="32" r="4"/>'
    ),
    "router": (
        '<rect x="22" y="22" width="20" height="20" rx="2"/>'
        '<path d="M12 20h10M12 44h10M42 20h10M42 32h10M42 44h10"/>'
        '<rect x="6" y="16" width="6" height="8" rx="1"/>'
        '<rect x="52" y="28" width="6" height="8" rx="1"/>'
    ),
    "compute": (
        '<rect x="18" y="18" width="28" height="28" rx="4"/>'
        '<rect x="25" y="25" width="14" height="14" rx="2"/>'
        '<path d="M24 18V10M32 18V10M40 18V10M24 54v-8M32 54v-8M40 54v-8"/>'
        '<path d="M18 24H10M18 32H10M18 40H10M54 24h-8M54 32h-8M54 40h-8"/>'
    ),
    "plugin": (
        '<rect x="10" y="20" width="22" height="24" rx="3"/>'
        '<rect x="38" y="12" width="16" height="40" rx="3"/>'
        '<path d="M32 27h6M32 37h6"/>'
        '<circle cx="21" cy="32" r="4"/>'
    ),
    "ledger": (
        '<rect x="14" y="10" width="32" height="44" rx="3"/>'
        '<path d="M22 20h16M22 28h16M22 36h10M22 44h16"/>'
        '<circle cx="44" cy="44" r="9"/>'
    ),
    "wrapper": (
        '<rect x="10" y="12" width="44" height="40" rx="5"/>'
        '<rect x="23" y="23" width="18" height="18" rx="3"/>'
        '<path d="M16 32h7M41 32h7"/>'
    ),
    "guard": (
        '<path d="M32 7l19 7v14c0 12-7 21-19 28-12-7-19-16-19-28V14z"/>'
        '<path d="M32 20v14"/>'
        '<circle cx="32" cy="41" r="2.6"/>'
    ),
    "storage": (
        '<ellipse cx="32" cy="15" rx="16" ry="6"/>'
        '<path d="M16 15v14c0 3.3 7.2 6 16 6s16-2.7 16-6V15"/>'
        '<path d="M16 29v14c0 3.3 7.2 6 16 6s16-2.7 16-6V29"/>'
    ),
    "test": (
        '<rect x="12" y="12" width="40" height="40" rx="4"/>'
        '<path d="M20 24l4 4 8-8M20 38l4 4 8-8"/>'
        '<path d="M36 24h10M36 38h10"/>'
    ),
    "docs": (
        '<path d="M17 7h21l10 10v40H17z"/>'
        '<path d="M38 7v10h10"/>'
        '<path d="M24 28h17M24 36h17M24 44h11"/>'
    ),
    "module": ('<path d="M32 8l20 11v24L32 54 12 43V19z"/><path d="M12 19l20 11 20-11M32 30v24"/>'),
}

_PT = tuple[float, float]


def _dist(a: _PT, b: _PT) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _step_toward(origin: _PT, target: _PT, distance: float) -> _PT:
    length = _dist(origin, target)
    if length <= 1e-6:
        return origin
    ratio = min(distance / length, 0.44)
    return (
        origin[0] + (target[0] - origin[0]) * ratio,
        origin[1] + (target[1] - origin[1]) * ratio,
    )


def _quad_mid(p0: _PT, p1: _PT, p2: _PT) -> _PT:
    return (0.25 * p0[0] + 0.5 * p1[0] + 0.25 * p2[0], 0.25 * p0[1] + 0.5 * p1[1] + 0.25 * p2[1])


def _quad_split(p0: _PT, p1: _PT, p2: _PT) -> tuple[tuple[_PT, _PT, _PT], tuple[_PT, _PT, _PT]]:
    q0 = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
    q1 = ((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5)
    mid = ((q0[0] + q1[0]) * 0.5, (q0[1] + q1[1]) * 0.5)
    return (p0, q0, mid), (mid, q1, p2)


def _fmt_pt(pt: _PT) -> str:
    return f"{pt[0]:.1f} {pt[1]:.1f}"


def _shift(pt: _PT, dy: float) -> _PT:
    return (pt[0], pt[1] + dy)


def _rounded_corners(
    pts: tuple[_PT, _PT, _PT, _PT], radii: tuple[float, float, float, float]
) -> list[tuple[_PT, _PT, _PT]]:
    corners: list[tuple[_PT, _PT, _PT]] = []
    n = len(pts)
    for i in range(n):
        prev_pt = pts[(i - 1) % n]
        cur = pts[i]
        next_pt = pts[(i + 1) % n]
        p_in = _step_toward(cur, prev_pt, radii[i])
        p_out = _step_toward(cur, next_pt, radii[i])
        corners.append((p_in, cur, p_out))
    return corners


def _rounded_loop_d(
    pts: tuple[_PT, _PT, _PT, _PT], radii: tuple[float, float, float, float]
) -> str:
    corners = _rounded_corners(pts, radii)
    parts = [f"M {_fmt_pt(corners[0][0])} Q {_fmt_pt(corners[0][1])} {_fmt_pt(corners[0][2])}"]
    for p_in, ctrl, p_out in corners[1:]:
        parts.append(f"L {_fmt_pt(p_in)} Q {_fmt_pt(ctrl)} {_fmt_pt(p_out)}")
    parts.append("Z")
    return " ".join(parts)


def _wall_strip_d(
    segments: list[tuple[str, tuple[_PT, ...]]],
    extrusion: float,
) -> str:
    """Build a closed extruded wall path from forward quadratic/line top segments."""
    first_pt = segments[0][1][0]
    last_pt = segments[-1][1][-1]
    parts = [f"M {_fmt_pt(first_pt)}"]
    for kind, pts in segments:
        if kind == "Q":
            parts.append(f"Q {_fmt_pt(pts[1])} {_fmt_pt(pts[2])}")
        else:
            parts.append(f"L {_fmt_pt(pts[1])}")
    parts.append(f"L {_fmt_pt(_shift(last_pt, extrusion))}")
    for kind, pts in reversed(segments):
        if kind == "Q":
            parts.append(
                f"Q {_fmt_pt(_shift(pts[1], extrusion))} {_fmt_pt(_shift(pts[0], extrusion))}"
            )
        else:
            parts.append(f"L {_fmt_pt(_shift(pts[0], extrusion))}")
    parts.append("Z")
    return " ".join(parts)


def _rev_seg(seg: tuple[_PT, _PT, _PT]) -> tuple[_PT, _PT, _PT]:
    return (seg[2], seg[1], seg[0])


def _extrude_quad_walls(
    pts: tuple[_PT, _PT, _PT, _PT],
    radii: tuple[float, float, float, float],
    extrusion: float,
    tone: SlabTone,
    *,
    left_idx: int,
    bottom_idx: int,
    right_idx: int,
) -> str:
    """Extrude rounded left-bottom and right-bottom walls for a clockwise quad."""
    corners = _rounded_corners(pts, radii)
    c_left = corners[left_idx]
    c_bot = corners[bottom_idx]
    c_right = corners[right_idx]
    # Clockwise order visits right -> bottom -> left, so reverse each split curve
    # to walk left -> bottom -> right along the visible front silhouette.
    left_in_seg, _ = _quad_split(*c_left)
    bot_in_seg, bot_out_seg = _quad_split(*c_bot)
    _, right_out_seg = _quad_split(*c_right)

    left_segs: list[tuple[str, tuple[_PT, ...]]] = [
        ("Q", _rev_seg(left_in_seg)),
        ("L", (left_in_seg[0], bot_out_seg[2])),
        ("Q", _rev_seg(bot_out_seg)),
    ]
    right_segs: list[tuple[str, tuple[_PT, ...]]] = [
        ("Q", _rev_seg(bot_in_seg)),
        ("L", (bot_in_seg[0], right_out_seg[2])),
        ("Q", _rev_seg(right_out_seg)),
    ]
    left_d = _wall_strip_d(left_segs, extrusion)
    right_d = _wall_strip_d(right_segs, extrusion)
    return (
        f'<path d="{left_d}" fill="{tone.left}" stroke="{tone.accent}" '
        f'stroke-opacity="0.62" stroke-width="1.6" stroke-linejoin="round"/>'
        f'<path d="{right_d}" fill="{tone.right}" stroke="{tone.accent}" '
        f'stroke-opacity="0.62" stroke-width="1.6" stroke-linejoin="round"/>'
    )


def _rounded_tip_x(cx: float, cy: float, half_w: float, half_h: float, *, side: str) -> float:
    """Exact horizontal tangent x of a full or split slab's rounded outer corner."""
    pts = _diamond(cx, cy, half_w, half_h)
    r_tb = min(30.0, half_h * 0.24)
    r_lr = min(24.0, half_w * 0.07)
    corners = _rounded_corners(pts, (r_tb, r_lr, r_tb, r_lr))
    corner = corners[3] if side == "left" else corners[1]
    return _quad_mid(*corner)[0]


def _hex_blend(color_a: str, color_b: str, t: float) -> str:
    def parse(value: str) -> tuple[int, int, int]:
        h = value.lstrip("#")
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

    ra, ga, ba = parse(color_a)
    rb, gb, bb = parse(color_b)
    r = round(ra + (rb - ra) * t)
    g = round(ga + (gb - ga) * t)
    b = round(ba + (bb - ba) * t)
    return f"#{r:02X}{g:02X}{b:02X}"


def _make_iso(cx: float, cy: float, half_w: float, half_h: float, z_scale: float) -> Any:
    def iso(gx: float, gy: float, gz: float = 0.0) -> _PT:
        x = cx + (gx - gy) * 0.5 * half_w
        y = cy + (gx + gy) * 0.5 * half_h - gz * z_scale
        return (x, y)

    return iso


def _poly_d(pts: list[_PT]) -> str:
    return "M " + " L ".join(_fmt_pt(pt) for pt in pts) + " Z"


def _iso_poly(
    pts: list[_PT],
    fill: str,
    stroke: str,
    sw: float = 2.0,
    *,
    fill_opacity: float = 1.0,
    stroke_opacity: float = 1.0,
) -> str:
    fo = f' fill-opacity="{fill_opacity:.2f}"' if fill_opacity < 0.999 else ""
    so = f' stroke-opacity="{stroke_opacity:.2f}"' if stroke_opacity < 0.999 else ""
    return (
        f'<path d="{_poly_d(pts)}" fill="{fill}"{fo} stroke="{stroke}"{so} '
        f'stroke-width="{sw:.2f}" stroke-linejoin="round" stroke-linecap="round"/>'
    )


def _iso_box(
    iso: Any,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    z0: float,
    z1: float,
    top_fill: str,
    left_fill: str,
    right_fill: str,
    stroke: str,
    sw: float = 2.0,
) -> str:
    """Draw a 3D isometric axis-aligned box in back-to-front painter's order."""
    lb = iso(x0, y1, z0)
    bb = iso(x1, y1, z0)
    rb = iso(x1, y0, z0)
    lt = iso(x0, y1, z1)
    bt = iso(x1, y1, z1)
    rt = iso(x1, y0, z1)
    tt = iso(x0, y0, z1)
    parts: list[str] = []
    if z1 > z0 + 0.05:
        parts.append(_iso_poly([lb, bb, bt, lt], left_fill, stroke, sw))
        parts.append(_iso_poly([bb, rb, rt, bt], right_fill, stroke, sw))
    parts.append(_iso_poly([tt, rt, bt, lt], top_fill, stroke, sw))
    return "".join(parts)


def _iso_trace(
    iso: Any,
    pts_2d: list[tuple[float, float]],
    stroke: str,
    sw: float = 2.0,
    *,
    via_end: bool = False,
    via_start: bool = False,
    via_r: float = 4.6,
    via_fill: str | None = None,
    opacity: float = 0.78,
    dash: str = "",
) -> str:
    resolved_via_fill = _ACTIVE_THEME.get().via_fill if via_fill is None else via_fill
    screen = [iso(gx, gy, 0.0) for gx, gy in pts_2d]
    d = "M " + " L ".join(_fmt_pt(pt) for pt in screen)
    da = f' stroke-dasharray="{dash}"' if dash else ""
    op = f' stroke-opacity="{opacity:.2f}"' if opacity < 0.999 else ""
    out = [
        f'<path d="{d}" fill="none" stroke="{stroke}"{op} stroke-width="{sw:.2f}" '
        f'stroke-linecap="round" stroke-linejoin="round"{da}/>'
    ]
    if via_start:
        sx, sy = screen[0]
        out.append(
            f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="{via_r:.1f}" '
            f'fill="{resolved_via_fill}" stroke="{stroke}" stroke-width="{max(1.8, sw):.2f}"/>'
        )
    if via_end:
        ex, ey = screen[-1]
        out.append(
            f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="{via_r:.1f}" '
            f'fill="{resolved_via_fill}" stroke="{stroke}" stroke-width="{max(1.8, sw):.2f}"/>'
        )
    return "".join(out)


def _iso_arrow_head(
    iso: Any, tip: _PT, tail: _PT, color: str, sw: float = 2.0, size: float = 7.0
) -> str:
    p_tip = iso(tip[0], tip[1], 0.0)
    p_tail = iso(tail[0], tail[1], 0.0)
    dx, dy = p_tip[0] - p_tail[0], p_tip[1] - p_tail[1]
    length = (dx * dx + dy * dy) ** 0.5
    if length <= 1e-6:
        return ""
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    w1 = (p_tip[0] - ux * size + px * size * 0.62, p_tip[1] - uy * size + py * size * 0.62)
    w2 = (p_tip[0] - ux * size - px * size * 0.62, p_tip[1] - uy * size - py * size * 0.62)
    return (
        f'<path d="M {_fmt_pt(w1)} L {_fmt_pt(p_tip)} L {_fmt_pt(w2)}" fill="none" '
        f'stroke="{color}" stroke-width="{sw:.2f}" stroke-linecap="round" stroke-linejoin="round"/>'
    )


def _iso_cylinder(
    iso: Any,
    cx_g: float,
    cy_g: float,
    rx_px: float,
    ry_px: float,
    z0: float,
    z1: float,
    top_fill: str,
    side_fill: str,
    stroke: str,
    sw: float = 2.0,
    bands: int = 2,
    shade_fill: str = "",
) -> str:
    bx, by = iso(cx_g, cy_g, z0)
    tx, ty = iso(cx_g, cy_g, z1)
    body_d = (
        f"M {tx - rx_px:.1f} {ty:.1f} "
        f"L {bx - rx_px:.1f} {by:.1f} "
        f"A {rx_px:.1f} {ry_px:.1f} 0 0 0 {bx + rx_px:.1f} {by:.1f} "
        f"L {tx + rx_px:.1f} {ty:.1f} Z"
    )
    parts = [
        f'<path d="{body_d}" fill="{side_fill}" stroke="{stroke}" stroke-width="{sw:.2f}" '
        f'stroke-linejoin="round"/>'
    ]
    if shade_fill:
        half_d = (
            f"M {tx:.1f} {ty:.1f} "
            f"L {bx:.1f} {by + ry_px:.1f} "
            f"A {rx_px:.1f} {ry_px:.1f} 0 0 0 {bx + rx_px:.1f} {by:.1f} "
            f"L {tx + rx_px:.1f} {ty:.1f} Z"
        )
        parts.append(f'<path d="{half_d}" fill="{shade_fill}" opacity="0.55"/>')
    for i in range(1, bands + 1):
        frac = i / (bands + 1)
        ry_band = ty + (by - ty) * frac
        parts.append(
            f'<path d="M {tx - rx_px:.1f} {ry_band:.1f} '
            f'A {rx_px:.1f} {ry_px:.1f} 0 0 0 {tx + rx_px:.1f} {ry_band:.1f}" '
            f'fill="none" stroke="{stroke}" stroke-opacity="0.72" stroke-width="{max(1.6, sw * 0.85):.2f}"/>'
        )
    parts.append(
        f'<ellipse cx="{tx:.1f}" cy="{ty:.1f}" rx="{rx_px:.1f}" ry="{ry_px:.1f}" '
        f'fill="{top_fill}" stroke="{stroke}" stroke-width="{sw:.2f}"/>'
    )
    parts.append(
        f'<ellipse cx="{tx:.1f}" cy="{ty:.1f}" rx="{rx_px * 0.62:.1f}" ry="{ry_px * 0.62:.1f}" '
        f'fill="none" stroke="{stroke}" stroke-opacity="0.35" stroke-width="1.5"/>'
    )
    return "".join(parts)


def _extrude_plane_shape(
    iso: Any,
    shape: list[tuple[float, float]],
    gy_front: float,
    gy_back: float,
    fill_front: str,
    fill_side: str,
    stroke: str,
    sw: float = 2.0,
) -> str:
    """Extrude a closed 2D (gx, gz) profile across gy in [gy_back, gy_front]."""
    back = [iso(gx, gy_back, gz) for gx, gz in shape]
    front = [iso(gx, gy_front, gz) for gx, gz in shape]
    parts = [_iso_poly(back, fill_side, stroke, sw * 0.9)]
    n = len(shape)
    for i in range(n):
        j = (i + 1) % n
        quad = [back[i], back[j], front[j], front[i]]
        parts.append(_iso_poly(quad, fill_side, stroke, sw * 0.72, stroke_opacity=0.65))
    parts.append(_iso_poly(front, fill_front, stroke, sw))
    return "".join(parts)


def _draw_parser_art(iso: Any, tone: SlabTone, half_w: float, half_h: float, s: float) -> str:
    """3D token blocks flowing through upright curly braces flanking an isometric gear."""
    white_top = _white_top(tone, 0.35)
    soft_side = _hex_blend(tone.left, tone.right, 0.35)
    parts: list[str] = []
    # Guide track under token stream running along gy from top-right to bottom-left.
    parts.append(
        _iso_trace(iso, [(0.0, -0.78), (0.0, 0.78)], tone.accent, 2.0, opacity=0.36, dash="5 5")
    )
    # Subtle circuit ticks flanking the braces.
    parts.append(
        _iso_trace(
            iso,
            [(-0.56, -0.34), (-0.42, -0.34), (-0.42, 0.0)],
            tone.accent,
            1.8,
            via_start=True,
            via_r=4.2,
            opacity=0.52,
        )
    )
    parts.append(
        _iso_trace(
            iso,
            [(0.56, 0.34), (0.42, 0.34), (0.42, 0.0)],
            tone.accent,
            1.8,
            via_start=True,
            via_r=4.2,
            opacity=0.52,
        )
    )

    # Back token blocks (smaller gy = further up-right).
    for gy in (-0.70, -0.52, -0.34):
        parts.append(
            _iso_box(
                iso,
                -0.095,
                gy - 0.06,
                0.095,
                gy + 0.06,
                0.0,
                15.0 * s,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                2.0,
            )
        )

    # Left curly brace `{` standing upright on gy = 0 plane.
    brace_l = [
        (-0.24, 62 * s),
        (-0.31, 62 * s),
        (-0.34, 55 * s),
        (-0.34, 37 * s),
        (-0.40, 31 * s),
        (-0.34, 25 * s),
        (-0.34, 7 * s),
        (-0.31, 0),
        (-0.24, 0),
        (-0.24, 7 * s),
        (-0.28, 9 * s),
        (-0.28, 26 * s),
        (-0.33, 31 * s),
        (-0.28, 36 * s),
        (-0.28, 53 * s),
        (-0.24, 55 * s),
    ]
    parts.append(
        _extrude_plane_shape(iso, brace_l, 0.055, -0.055, white_top, tone.left, tone.accent, 2.0)
    )

    # Center 3D gear on gy = 0 plane.
    gear_pts: list[tuple[float, float]] = []
    teeth = 8
    r_out_x, r_in_x = 0.20, 0.145
    r_out_z, r_in_z = 26.0 * s, 19.0 * s
    cz = 31.0 * s
    for i in range(teeth):
        a0 = (i / teeth) * 2 * math.pi
        step = (2 * math.pi) / teeth
        for frac, rx, rz in (
            (0.00, r_in_x, r_in_z),
            (0.18, r_out_x, r_out_z),
            (0.42, r_out_x, r_out_z),
            (0.60, r_in_x, r_in_z),
        ):
            ang = a0 + frac * step
            gear_pts.append((math.cos(ang) * rx, cz + math.sin(ang) * rz))
    parts.append(
        _extrude_plane_shape(iso, gear_pts, 0.055, -0.055, tone.right, soft_side, tone.accent, 2.0)
    )
    # Gear inner hub hole.
    hole_pts = [
        iso(
            math.cos(i / 14 * 2 * math.pi) * 0.072,
            0.055,
            cz + math.sin(i / 14 * 2 * math.pi) * 9.5 * s,
        )
        for i in range(14)
    ]
    parts.append(_iso_poly(hole_pts, tone.top, tone.accent, 2.0))

    # Right curly brace `}` standing upright on gy = 0 plane.
    brace_r = [(-gx, gz) for gx, gz in reversed(brace_l)]
    parts.append(
        _extrude_plane_shape(iso, brace_r, 0.055, -0.055, white_top, tone.left, tone.accent, 2.0)
    )

    # Front token blocks (larger gy = closer bottom-left).
    for gy in (0.34, 0.52, 0.70):
        parts.append(
            _iso_box(
                iso,
                -0.095,
                gy - 0.06,
                0.095,
                gy + 0.06,
                0.0,
                15.0 * s,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                2.0,
            )
        )
    del half_w, half_h
    return "".join(parts)


def _draw_router_art(iso: Any, tone: SlabTone, s: float) -> str:
    """3x3 raised isometric routing matrix with active branch paths and peripheral nodes."""
    white_top = _white_top(tone, 0.30)
    active_top = _tint_top(tone, 0.35)
    parts: list[str] = []
    # Connecting PCB routing traces behind and around matrix.
    traces = [
        ([(-0.62, -0.26), (-0.42, -0.26), (-0.42, -0.18), (-0.28, -0.18)], True, False),
        ([(-0.62, 0.24), (-0.40, 0.24), (-0.40, 0.16), (-0.28, 0.16)], True, False),
        ([(0.28, -0.18), (0.44, -0.18), (0.44, -0.42), (0.62, -0.42)], False, True),
        ([(0.28, 0.00), (0.62, 0.00)], False, True),
        ([(0.28, 0.18), (0.44, 0.18), (0.44, 0.40), (0.62, 0.40)], False, True),
        ([(-0.08, -0.58), (-0.08, -0.28)], True, False),
        ([(0.08, 0.28), (0.08, 0.58)], False, True),
    ]
    for path_pts, start_arrow, end_arrow in traces:
        parts.append(_iso_trace(iso, path_pts, tone.accent, 2.2, opacity=0.72))
        if end_arrow:
            parts.append(_iso_arrow_head(iso, path_pts[-1], path_pts[-2], tone.accent, 2.1, 7.5))
        del start_arrow

    # Back satellite node blocks.
    back_nodes = [
        (-0.70, -0.34, -0.54, -0.16),
        (-0.18, -0.68, 0.00, -0.52),
        (-0.70, 0.16, -0.54, 0.34),
    ]
    for x0, y0, x1, y1 in back_nodes:
        parts.append(
            _iso_box(
                iso,
                x0,
                y0,
                x1,
                y1,
                0.0,
                14.0 * s,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                2.0,
            )
        )

    # 3x3 raised routing matrix tiles with crisp open channels so OCR never merges them.
    active = {(0, 1), (1, 0), (1, 1), (1, 2), (2, 1)}
    coords = (-0.30, -0.07, 0.16)
    for row_i, gx in enumerate(coords):
        for col_i, gy in enumerate(coords):
            top = active_top if (row_i, col_i) in active else white_top
            h = (16.0 if (row_i, col_i) == (1, 1) else 10.0) * s
            parts.append(
                _iso_box(
                    iso,
                    gx,
                    gy,
                    gx + 0.14,
                    gy + 0.14,
                    0.0,
                    h,
                    top,
                    tone.left,
                    tone.right,
                    tone.accent,
                    1.9,
                )
            )

    # Front satellite node blocks.
    front_nodes = [
        (0.56, -0.50, 0.72, -0.34),
        (0.56, -0.08, 0.72, 0.08),
        (0.56, 0.32, 0.72, 0.48),
        (0.00, 0.54, 0.18, 0.70),
    ]
    for x0, y0, x1, y1 in front_nodes:
        parts.append(
            _iso_box(
                iso,
                x0,
                y0,
                x1,
                y1,
                0.0,
                14.0 * s,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                2.0,
            )
        )
    return "".join(parts)


def _draw_chip_assembly(
    iso: Any,
    tone: SlabTone,
    cx_g: float,
    cy_g: float,
    r_outer: float,
    r_die: float,
    pins: int,
    s: float,
    sw: float,
    *,
    traces: bool = True,
) -> str:
    """Shared native 3D isometric microchip die with extruded pins and PCB traces."""
    white_top = _white_top(tone, 0.25)
    die_top = _tint_top(tone, 0.32)
    parts: list[str] = []
    offsets = [-r_outer * 0.58 + (2 * r_outer * 0.58) * (i / max(1, pins - 1)) for i in range(pins)]
    if pins == 1:
        offsets = [0.0]

    pin_len = r_outer * 0.34
    # Radiating PCB traces with round terminal via pads.
    if traces:
        trace_len = r_outer * 1.15
        for i, off in enumerate(offsets):
            spread = (i - (pins - 1) / 2) * r_outer * 0.22
            # Left (-x), top (-y), right (+x), bottom (+y) traces.
            parts.append(
                _iso_trace(
                    iso,
                    [
                        (cx_g - r_outer - pin_len, cy_g + off),
                        (cx_g - r_outer - trace_len * 0.65, cy_g + off),
                        (cx_g - r_outer - trace_len, cy_g + off + spread),
                    ],
                    tone.accent,
                    max(1.8, sw * 0.88),
                    via_end=True,
                    via_r=4.4,
                    opacity=0.72,
                )
            )
            parts.append(
                _iso_trace(
                    iso,
                    [
                        (cx_g + r_outer + pin_len, cy_g + off),
                        (cx_g + r_outer + trace_len * 0.65, cy_g + off),
                        (cx_g + r_outer + trace_len, cy_g + off + spread),
                    ],
                    tone.accent,
                    max(1.8, sw * 0.88),
                    via_end=True,
                    via_r=4.4,
                    opacity=0.72,
                )
            )
            parts.append(
                _iso_trace(
                    iso,
                    [
                        (cx_g + off, cy_g - r_outer - pin_len),
                        (cx_g + off, cy_g - r_outer - trace_len * 0.62),
                        (cx_g + off + spread, cy_g - r_outer - trace_len),
                    ],
                    tone.accent,
                    max(1.8, sw * 0.88),
                    via_end=True,
                    via_r=4.4,
                    opacity=0.72,
                )
            )
            parts.append(
                _iso_trace(
                    iso,
                    [
                        (cx_g + off, cy_g + r_outer + pin_len),
                        (cx_g + off, cy_g + r_outer + trace_len * 0.62),
                        (cx_g + off + spread, cy_g + r_outer + trace_len),
                    ],
                    tone.accent,
                    max(1.8, sw * 0.88),
                    via_end=True,
                    via_r=4.4,
                    opacity=0.72,
                )
            )

    # Back pins (-x and -y sides).
    pw = r_outer * 0.11
    for off in offsets:
        parts.append(
            _iso_box(
                iso,
                cx_g - r_outer - pin_len,
                cy_g + off - pw,
                cx_g - r_outer,
                cy_g + off + pw,
                0.0,
                6.0 * s,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                max(1.6, sw * 0.8),
            )
        )
        parts.append(
            _iso_box(
                iso,
                cx_g + off - pw,
                cy_g - r_outer - pin_len,
                cx_g + off + pw,
                cy_g - r_outer,
                0.0,
                6.0 * s,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                max(1.6, sw * 0.8),
            )
        )

    # Main chip package body + raised inner silicon die.
    parts.append(
        _iso_box(
            iso,
            cx_g - r_outer,
            cy_g - r_outer,
            cx_g + r_outer,
            cy_g + r_outer,
            0.0,
            18.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            sw,
        )
    )
    parts.append(
        _iso_box(
            iso,
            cx_g - r_die,
            cy_g - r_die,
            cx_g + r_die,
            cy_g + r_die,
            18.0 * s,
            25.0 * s,
            die_top,
            tone.left,
            tone.right,
            tone.accent,
            sw,
        )
    )
    # Crisp inner silicon reticle lines on top of die.
    inset = r_die * 0.56
    reticle = [
        iso(cx_g - inset, cy_g - inset, 25.0 * s),
        iso(cx_g + inset, cy_g - inset, 25.0 * s),
        iso(cx_g + inset, cy_g + inset, 25.0 * s),
        iso(cx_g - inset, cy_g + inset, 25.0 * s),
    ]
    pal = _ACTIVE_THEME.get()
    parts.append(
        _iso_poly(
            reticle,
            pal.reticle_fill,
            tone.accent,
            max(1.5, sw * 0.72),
            fill_opacity=pal.reticle_opacity,
            stroke_opacity=0.65,
        )
    )

    # Front pins (+x and +y sides).
    for off in offsets:
        parts.append(
            _iso_box(
                iso,
                cx_g + r_outer,
                cy_g + off - pw,
                cx_g + r_outer + pin_len,
                cy_g + off + pw,
                0.0,
                6.0 * s,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                max(1.6, sw * 0.8),
            )
        )
        parts.append(
            _iso_box(
                iso,
                cx_g + off - pw,
                cy_g + r_outer,
                cx_g + off + pw,
                cy_g + r_outer + pin_len,
                0.0,
                6.0 * s,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                max(1.6, sw * 0.8),
            )
        )
    return "".join(parts)


def _draw_compute_art(iso: Any, tone: SlabTone, s: float) -> str:
    """Full-slab 3D isometric microchip die with extruded pins, traces, and memory blocks."""
    white_top = _white_top(tone, 0.28)
    parts = [
        _iso_box(
            iso,
            -0.68,
            -0.58,
            -0.50,
            -0.42,
            0.0,
            12.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            1.9,
        ),
        _draw_chip_assembly(iso, tone, 0.0, 0.0, 0.30, 0.19, 4, s, 2.0, traces=True),
        _iso_box(
            iso,
            0.50,
            0.42,
            0.68,
            0.58,
            0.0,
            12.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            1.9,
        ),
    ]
    return "".join(parts)


def _draw_guard_art(iso: Any, tone: SlabTone, s: float) -> str:
    """3D framed isometric shield plate resting on a stepped pedestal with gate traces."""
    white_top = _white_top(tone, 0.28)
    parts: list[str] = []
    # Subtle perimeter gate rails and corner anchor posts.
    parts.append(
        _iso_trace(
            iso,
            [(-0.70, -0.70), (0.70, -0.70), (0.70, 0.70), (-0.70, 0.70), (-0.70, -0.70)],
            tone.accent,
            1.6,
            opacity=0.30,
            dash="6 5",
        )
    )
    for gx, gy in ((-0.70, -0.70), (0.70, -0.70), (0.70, 0.70), (-0.70, 0.70)):
        parts.append(
            _iso_box(
                iso,
                gx - 0.055,
                gy - 0.055,
                gx + 0.055,
                gy + 0.055,
                0.0,
                10.0 * s,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                1.8,
            )
        )

    # Stepped diamond pedestal.
    parts.append(
        _iso_box(
            iso,
            -0.34,
            -0.34,
            0.34,
            0.34,
            0.0,
            8.0 * s,
            tone.top,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        )
    )
    parts.append(
        _iso_box(
            iso,
            -0.24,
            -0.24,
            0.24,
            0.24,
            8.0 * s,
            14.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        )
    )

    # Upright bold 3D framed shield plate.
    cx_p, cy_p = iso(0.0, 0.0, 14.0 * s)
    sw_px = 50.0 * s
    sh_px = 68.0 * s
    shield_outer = [
        (cx_p, cy_p - sh_px),
        (cx_p + sw_px, cy_p - sh_px * 0.72),
        (cx_p + sw_px * 0.90, cy_p - sh_px * 0.22),
        (cx_p + sw_px * 0.56, cy_p + sh_px * 0.08),
        (cx_p, cy_p + sh_px * 0.28),
        (cx_p - sw_px * 0.56, cy_p + sh_px * 0.08),
        (cx_p - sw_px * 0.90, cy_p - sh_px * 0.22),
        (cx_p - sw_px, cy_p - sh_px * 0.72),
    ]
    shield_back = [(x + 5.0 * s, y + 3.0 * s) for x, y in shield_outer]
    shield_inner = [
        (cx_p + (x - cx_p) * 0.74, cy_p - sh_px * 0.34 + (y - (cy_p - sh_px * 0.34)) * 0.74)
        for x, y in shield_outer
    ]
    parts.append(_iso_poly(shield_back, tone.left, tone.accent, 2.0))
    parts.append(_iso_poly(shield_outer, white_top, tone.accent, 2.3))
    parts.append(_iso_poly(shield_inner, tone.right, tone.accent, 1.9))
    # Bold exclamation mark centered inside shield.
    ex_top = cy_p - sh_px * 0.62
    ex_bot = cy_p - sh_px * 0.16
    parts.append(
        f'<path d="M {cx_p:.1f} {ex_top:.1f} L {cx_p:.1f} {ex_bot:.1f}" '
        f'stroke="{tone.accent}" stroke-width="{max(4.5, 6.2 * s):.1f}" stroke-linecap="round"/>'
        f'<circle cx="{cx_p:.1f}" cy="{cy_p + sh_px * 0.01:.1f}" r="{max(3.2, 4.0 * s):.1f}" '
        f'fill="{tone.accent}"/>'
    )
    return "".join(parts)


def _draw_storage_art(iso: Any, tone: SlabTone, half_w: float, half_h: float, s: float) -> str:
    """Three 3D isometric stacked cylindrical datastore drums with data bands and traces."""
    white_top = _white_top(tone, 0.28)
    shade = _hex_blend(tone.left, tone.accent, 0.20)
    r_big = max(36.0, half_w * 0.145)
    ry_big = max(14.0, half_h * 0.15)
    parts: list[str] = [
        _iso_trace(
            iso,
            [(-0.74, -0.22), (-0.28, -0.22), (-0.28, 0.42), (-0.70, 0.42)],
            tone.accent,
            2.0,
            via_start=True,
            via_end=True,
            opacity=0.62,
        ),
        _iso_trace(iso, [(0.24, 0.12), (0.72, 0.12)], tone.accent, 2.0, via_end=True, opacity=0.68),
        _iso_trace(
            iso,
            [(-0.18, -0.66), (-0.18, -0.22), (0.24, -0.22), (0.24, 0.12)],
            tone.accent,
            2.0,
            via_start=True,
            opacity=0.62,
        ),
        _iso_cylinder(
            iso,
            -0.26,
            -0.18,
            r_big,
            ry_big,
            0.0,
            56.0 * s,
            white_top,
            tone.left,
            tone.accent,
            2.1,
            bands=3,
            shade_fill=shade,
        ),
        _iso_cylinder(
            iso,
            0.28,
            0.08,
            r_big * 0.86,
            ry_big * 0.86,
            0.0,
            42.0 * s,
            white_top,
            tone.right,
            tone.accent,
            2.0,
            bands=2,
            shade_fill=tone.left,
        ),
        _iso_cylinder(
            iso,
            -0.12,
            0.42,
            r_big * 0.72,
            ry_big * 0.72,
            0.0,
            28.0 * s,
            white_top,
            tone.left,
            tone.accent,
            2.0,
            bands=1,
            shade_fill=shade,
        ),
    ]
    return "".join(parts)


def _draw_test_art(iso: Any, tone: SlabTone, half_w: float, half_h: float, s: float) -> str:
    """3D isometric verification checklist matrix with raised checkmark badge (no shield)."""
    white_top = _white_top(tone, 0.22)
    mint_tone = _theme_tone("mint")
    check_accent = mint_tone.accent
    check_fill = mint_tone.right
    parts: list[str] = [
        _iso_trace(
            iso, [(-0.76, -0.18), (-0.54, -0.18)], tone.accent, 2.0, via_start=True, opacity=0.64
        ),
        _iso_trace(
            iso, [(-0.76, 0.18), (-0.54, 0.18)], tone.accent, 2.0, via_start=True, opacity=0.64
        ),
        _iso_trace(
            iso, [(0.48, -0.20), (0.74, -0.20)], check_accent, 2.1, via_end=True, opacity=0.75
        ),
        _iso_box(
            iso,
            -0.54,
            -0.44,
            0.48,
            0.36,
            0.0,
            12.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.1,
        ),
    ]
    # Three checklist rows on top of the matrix board.
    for row_gy in (-0.25, -0.02, 0.20):
        sq_x0, sq_x1 = -0.40, -0.22
        parts.append(
            _iso_box(
                iso,
                sq_x0,
                row_gy - 0.075,
                sq_x1,
                row_gy + 0.075,
                12.0 * s,
                16.0 * s,
                check_fill,
                mint_tone.left,
                check_fill,
                check_accent,
                1.9,
            )
        )
        c1 = iso(sq_x0 + 0.04, row_gy + 0.01, 16.5 * s)
        c2 = iso(sq_x0 + 0.085, row_gy + 0.045, 16.5 * s)
        c3 = iso(sq_x1 - 0.03, row_gy - 0.04, 16.5 * s)
        parts.append(
            f'<path d="M {_fmt_pt(c1)} L {_fmt_pt(c2)} L {_fmt_pt(c3)}" fill="none" '
            f'stroke="{check_accent}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
        )
        # Ruled line bars representing test assertions.
        parts.append(
            _iso_trace(
                iso, [(-0.12, row_gy - 0.01), (0.32, row_gy - 0.01)], tone.accent, 3.0, opacity=0.58
            )
        )
        p_bar = [iso(-0.12, row_gy - 0.01, 14.0 * s), iso(0.32, row_gy - 0.01, 14.0 * s)]
        parts.append(
            f'<path d="M {_fmt_pt(p_bar[0])} L {_fmt_pt(p_bar[1])}" stroke="{tone.accent}" '
            f'stroke-opacity="0.72" stroke-width="3.2" stroke-linecap="round"/>'
        )

    # Raised 3D circular checkmark badge resting on the front-right corner.
    r_px = max(24.0, half_w * 0.095)
    ry_px = max(12.0, half_h * 0.145)
    parts.append(
        _iso_cylinder(
            iso,
            0.36,
            0.30,
            r_px,
            ry_px,
            0.0,
            26.0 * s,
            check_fill,
            mint_tone.left,
            check_accent,
            2.2,
            bands=0,
        )
    )
    bx, by = iso(0.36, 0.30, 26.0 * s)
    parts.append(
        f'<path d="M {bx - r_px * 0.42:.1f} {by + 1.0:.1f} L {bx - r_px * 0.10:.1f} {by + ry_px * 0.42:.1f} '
        f'L {bx + r_px * 0.44:.1f} {by - ry_px * 0.34:.1f}" fill="none" stroke="{check_accent}" '
        f'stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/>'
    )
    return "".join(parts)


def _draw_docs_art(iso: Any, tone: SlabTone, s: float) -> str:
    """Three layered 3D isometric blueprint sheets with geometric diagram lines."""
    white_top = _white_top(tone, 0.22)
    parts: list[str] = [
        _iso_trace(
            iso, [(-0.74, -0.52), (-0.42, -0.52)], tone.accent, 1.8, via_start=True, opacity=0.48
        ),
        _iso_trace(iso, [(0.44, 0.50), (0.74, 0.50)], tone.accent, 1.8, via_end=True, opacity=0.48),
        _iso_box(
            iso,
            -0.44,
            -0.52,
            0.34,
            0.40,
            0.0,
            6.0 * s,
            tone.top,
            tone.left,
            tone.right,
            tone.accent,
            1.9,
        ),
        _iso_box(
            iso,
            -0.34,
            -0.42,
            0.44,
            0.50,
            6.0 * s,
            12.0 * s,
            tone.right,
            tone.left,
            tone.right,
            tone.accent,
            1.9,
        ),
        _iso_box(
            iso,
            -0.24,
            -0.32,
            0.54,
            0.60,
            12.0 * s,
            19.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.1,
        ),
    ]
    z_top = 19.0 * s
    # Folded corner tab mark on top sheet.
    dog = [iso(0.36, -0.32, z_top), iso(0.54, -0.14, z_top), iso(0.36, -0.14, z_top)]
    parts.append(_iso_poly(dog, tone.right, tone.accent, 1.8))
    # Diagram frame + ruled lines on top sheet.
    box_pts = [
        iso(-0.12, -0.18, z_top),
        iso(0.28, -0.18, z_top),
        iso(0.28, 0.08, z_top),
        iso(-0.12, 0.08, z_top),
    ]
    parts.append(_iso_poly(box_pts, tone.top, tone.accent, 1.7))
    for gy, x1 in ((0.20, 0.40), (0.33, 0.42), (0.46, 0.28)):
        a, b = iso(-0.12, gy, z_top), iso(x1, gy, z_top)
        parts.append(
            f'<path d="M {_fmt_pt(a)} L {_fmt_pt(b)}" stroke="{tone.accent}" stroke-width="2.6" stroke-linecap="round"/>'
        )
    return "".join(parts)


def _draw_module_art(iso: Any, tone: SlabTone, s: float) -> str:
    """Interlocking dual-cube 3D assembly with raised bus bars and PCB traces."""
    white_top = _white_top(tone, 0.28)
    parts: list[str] = [
        _iso_trace(
            iso, [(-0.74, -0.18), (-0.50, -0.18)], tone.accent, 2.0, via_start=True, opacity=0.66
        ),
        _iso_trace(iso, [(0.44, 0.18), (0.74, 0.18)], tone.accent, 2.0, via_end=True, opacity=0.66),
        _iso_trace(
            iso, [(-0.20, 0.56), (-0.20, 0.20)], tone.accent, 1.9, via_start=True, opacity=0.58
        ),
        _iso_box(
            iso,
            -0.52,
            -0.38,
            -0.06,
            0.12,
            0.0,
            34.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.1,
        ),
        _iso_box(
            iso,
            -0.06,
            -0.12,
            0.14,
            0.02,
            10.0 * s,
            18.0 * s,
            tone.right,
            tone.left,
            tone.right,
            tone.accent,
            1.9,
        ),
        _iso_box(
            iso,
            -0.06,
            0.06,
            0.14,
            0.20,
            10.0 * s,
            18.0 * s,
            tone.right,
            tone.left,
            tone.right,
            tone.accent,
            1.9,
        ),
        _iso_box(
            iso,
            0.12,
            -0.08,
            0.54,
            0.40,
            0.0,
            26.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.1,
        ),
    ]
    return "".join(parts)


def _draw_plugin_art(iso: Any, tone: SlabTone, s: float) -> str:
    """Interlocking 3D plugin cartridge snapping into a recessed host socket rail."""
    white_top = _white_top(tone, 0.30)
    slot_fill = _hex_blend(tone.left, tone.right, 0.45)
    parts: list[str] = [
        _iso_trace(
            iso, [(-0.74, 0.0), (-0.58, 0.0)], tone.accent, 2.0, via_start=True, opacity=0.58
        ),
        _iso_trace(
            iso, [(0.56, -0.34), (0.76, -0.34)], tone.accent, 2.0, via_end=True, opacity=0.58
        ),
        _iso_trace(iso, [(0.56, 0.34), (0.76, 0.34)], tone.accent, 2.0, via_end=True, opacity=0.58),
        # Host socket rail back spine and top/bottom clamping jaws forming recessed slots.
        _iso_box(
            iso,
            0.34,
            -0.58,
            0.58,
            0.58,
            0.0,
            26.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.1,
        ),
        _iso_box(
            iso,
            0.14,
            -0.56,
            0.34,
            -0.28,
            0.0,
            22.0 * s,
            tone.right,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        ),
        _iso_box(
            iso,
            0.14,
            -0.08,
            0.34,
            0.08,
            0.0,
            22.0 * s,
            tone.right,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        ),
        _iso_box(
            iso,
            0.14,
            0.28,
            0.34,
            0.56,
            0.0,
            22.0 * s,
            tone.right,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        ),
        # Recessed host rail base tray under the open sockets.
        _iso_box(
            iso,
            0.14,
            -0.28,
            0.34,
            0.28,
            0.0,
            6.0 * s,
            slot_fill,
            tone.left,
            tone.right,
            tone.accent,
            1.7,
        ),
        # Subtle port nodes along the outer host rail top.
        _iso_box(
            iso,
            0.40,
            -0.44,
            0.52,
            -0.30,
            26.0 * s,
            32.0 * s,
            tone.top,
            tone.left,
            tone.right,
            tone.accent,
            1.8,
        ),
        _iso_box(
            iso,
            0.40,
            -0.07,
            0.52,
            0.07,
            26.0 * s,
            32.0 * s,
            tone.top,
            tone.left,
            tone.right,
            tone.accent,
            1.8,
        ),
        _iso_box(
            iso,
            0.40,
            0.30,
            0.52,
            0.44,
            26.0 * s,
            32.0 * s,
            tone.top,
            tone.left,
            tone.right,
            tone.accent,
            1.8,
        ),
        # Dashed alignment snap guides across the narrow gap.
        _iso_trace(iso, [(0.02, -0.18), (0.14, -0.18)], tone.accent, 1.8, dash="3 3", opacity=0.80),
        _iso_trace(iso, [(0.02, 0.18), (0.14, 0.18)], tone.accent, 1.8, dash="3 3", opacity=0.80),
        _iso_arrow_head(iso, (0.15, -0.18), (0.04, -0.18), tone.accent, 2.0, size=6.5),
        _iso_arrow_head(iso, (0.15, 0.18), (0.04, 0.18), tone.accent, 2.0, size=6.5),
        # Interlocking plugin cartridge body + twin protruding snap tabs.
        _iso_box(
            iso,
            -0.60,
            -0.42,
            -0.08,
            0.42,
            0.0,
            30.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.2,
        ),
        _iso_box(
            iso,
            -0.08,
            -0.25,
            0.05,
            -0.11,
            8.0 * s,
            22.0 * s,
            tone.top,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        ),
        _iso_box(
            iso,
            -0.08,
            0.11,
            0.05,
            0.25,
            8.0 * s,
            22.0 * s,
            tone.top,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        ),
        # Raised grip deck on top of plugin cartridge.
        _iso_box(
            iso,
            -0.48,
            -0.28,
            -0.20,
            0.28,
            30.0 * s,
            36.0 * s,
            tone.right,
            tone.left,
            tone.right,
            tone.accent,
            1.9,
        ),
    ]
    # Crisp parallel grip ribs on the cartridge handle deck.
    for gy in (-0.12, 0.0, 0.12):
        a, b = iso(-0.41, gy, 36.6 * s), iso(-0.27, gy, 36.6 * s)
        parts.append(
            f'<path d="M {_fmt_pt(a)} L {_fmt_pt(b)}" stroke="{tone.accent}" '
            f'stroke-width="2.1" stroke-linecap="round"/>'
        )
    return "".join(parts)


def _draw_ledger_art(iso: Any, tone: SlabTone, half_w: float, half_h: float, s: float) -> str:
    """3D isometric receipt/ledger plate with ruled rows, coin stack, and save check."""
    white_top = _white_top(tone, 0.28)
    coin_tone = _theme_tone("amber")
    coin_top = _white_top(coin_tone, 0.32)
    z_top = 16.0 * s
    parts: list[str] = [
        _iso_trace(
            iso, [(-0.78, -0.22), (-0.56, -0.22)], tone.accent, 2.0, via_start=True, opacity=0.58
        ),
        _iso_trace(iso, [(0.52, 0.28), (0.76, 0.28)], tone.accent, 2.0, via_end=True, opacity=0.58),
        # Underlying stacked receipt backing sheet for crisp ledger depth.
        _iso_box(
            iso,
            -0.56,
            -0.56,
            0.34,
            0.46,
            0.0,
            7.0 * s,
            tone.right,
            tone.left,
            tone.right,
            tone.accent,
            1.9,
        ),
        # Main elevated ledger/receipt sheet.
        _iso_box(
            iso,
            -0.48,
            -0.48,
            0.42,
            0.54,
            7.0 * s,
            z_top,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.2,
        ),
        # Raised ledger binding spine along the left edge.
        _iso_box(
            iso,
            -0.52,
            -0.48,
            -0.38,
            0.54,
            7.0 * s,
            20.0 * s,
            tone.top,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        ),
        # Clean top header strip on the receipt.
        _iso_box(
            iso,
            -0.30,
            -0.38,
            0.30,
            -0.25,
            z_top,
            20.0 * s,
            tone.right,
            tone.left,
            tone.right,
            tone.accent,
            1.8,
        ),
    ]
    # Two varied continuous ruled lines (lower opacity avoids Tesseract reading repeating bars).
    for row_gy, end_x in ((-0.10, 0.28), (0.06, 0.14)):
        la, lb = iso(-0.29, row_gy, z_top + 0.5 * s), iso(end_x, row_gy, z_top + 0.5 * s)
        parts.append(
            f'<path d="M {_fmt_pt(la)} L {_fmt_pt(lb)}" stroke="{tone.accent}" '
            f'stroke-opacity="0.58" stroke-width="2.6" stroke-linecap="round"/>'
        )
    # Raised emphasized totals bar placed cleanly clear of the checkmark badge.
    parts.append(
        _iso_box(
            iso,
            -0.29,
            0.22,
            0.18,
            0.36,
            z_top,
            23.0 * s,
            tone.right,
            tone.left,
            tone.right,
            tone.accent,
            2.1,
        )
    )
    # Compact stacked currency discs (single band, zero letters/digits) on back-right corner.
    r_coin = max(21.0, half_w * 0.084)
    ry_coin = max(10.0, half_h * 0.115)
    parts.append(
        _iso_cylinder(
            iso,
            0.54,
            -0.24,
            r_coin,
            ry_coin,
            0.0,
            28.0 * s,
            coin_top,
            coin_tone.left,
            coin_tone.accent,
            2.0,
            bands=1,
            shade_fill=coin_tone.right,
        )
    )
    # Raised persistence checkmark badge resting cleanly at the front-right corner.
    r_chk = max(23.0, half_w * 0.092)
    ry_chk = max(11.0, half_h * 0.13)
    parts.append(
        _iso_cylinder(
            iso,
            0.40,
            0.42,
            r_chk,
            ry_chk,
            0.0,
            28.0 * s,
            white_top,
            tone.left,
            tone.accent,
            2.2,
            bands=0,
        )
    )
    bx, by = iso(0.40, 0.42, 28.0 * s)
    parts.append(
        f'<path d="M {bx - r_chk * 0.40:.1f} {by + 1.0:.1f} '
        f"L {bx - r_chk * 0.08:.1f} {by + ry_chk * 0.40:.1f} "
        f'L {bx + r_chk * 0.44:.1f} {by - ry_chk * 0.34:.1f}" fill="none" '
        f'stroke="{tone.accent}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>'
    )
    return "".join(parts)


def _draw_wrapper_art(iso: Any, tone: SlabTone, s: float) -> str:
    """Full-slab 3D nested enclosing wrapper frame around a core block with flow chevrons."""
    white_top = _white_top(tone, 0.30)
    parts: list[str] = [
        # Entry and exit flow rails entering/leaving through wrapper frame gaps.
        _iso_trace(
            iso, [(-0.78, 0.0), (-0.34, 0.0)], tone.accent, 2.4, via_start=True, opacity=0.78
        ),
        _iso_arrow_head(iso, (-0.28, 0.0), (-0.42, 0.0), tone.accent, 2.4, size=8.0),
        _iso_trace(iso, [(0.26, 0.0), (0.78, 0.0)], tone.accent, 2.4, via_end=True, opacity=0.78),
        _iso_arrow_head(iso, (0.72, 0.0), (0.56, 0.0), tone.accent, 2.4, size=8.0),
        # Back and left raised wrapper walls.
        _iso_box(
            iso,
            -0.54,
            -0.52,
            0.54,
            -0.36,
            0.0,
            22.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.1,
        ),
        _iso_box(
            iso,
            -0.54,
            -0.36,
            -0.38,
            -0.14,
            0.0,
            22.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        ),
        _iso_box(
            iso,
            -0.54,
            0.14,
            -0.38,
            0.36,
            0.0,
            22.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        ),
        # Inner suspended core block.
        _iso_box(
            iso,
            -0.22,
            -0.22,
            0.22,
            0.22,
            6.0 * s,
            34.0 * s,
            tone.top,
            tone.left,
            tone.right,
            tone.accent,
            2.2,
        ),
        # Front and right enclosing wrapper walls.
        _iso_box(
            iso,
            0.38,
            -0.36,
            0.54,
            -0.14,
            0.0,
            22.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        ),
        _iso_box(
            iso,
            0.38,
            0.14,
            0.54,
            0.36,
            0.0,
            22.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.0,
        ),
        _iso_box(
            iso,
            -0.54,
            0.36,
            0.54,
            0.52,
            0.0,
            22.0 * s,
            white_top,
            tone.left,
            tone.right,
            tone.accent,
            2.1,
        ),
    ]
    return "".join(parts)


def _draw_async_split_art(
    iso: Any, tone: SlabTone, cx_g: float, cy_g: float, half_w: float, half_h: float, s: float
) -> str:
    """Split half-slab async coroutine ring with curved parallel non-blocking flow arcs."""
    white_top = _white_top(tone, 0.34)
    rx = max(34.0, half_w * 0.135)
    ry = max(16.0, half_h * 0.175)
    z_ring = 14.0 * s
    cx_p, cy_p = iso(cx_g, cy_g, z_ring)
    bx_p, by_p = iso(cx_g, cy_g, 0.0)
    parts: list[str] = []

    # Parallel curved flow arcs sweeping around the coroutine ring (zero CPU pins or PCB traces).
    for offset_x, side_sign in ((-0.26, -1.0), (0.26, 1.0)):
        p0 = iso(cx_g + offset_x * 0.55, cy_g - 0.72, 2.0 * s)
        p1 = iso(cx_g + offset_x * 1.48, cy_g - 0.34, 2.0 * s)
        p2 = iso(cx_g + offset_x * 1.48, cy_g + 0.34, 2.0 * s)
        p3 = iso(cx_g + offset_x * 0.55, cy_g + 0.72, 2.0 * s)
        arc_d = f"M {_fmt_pt(p0)} C {_fmt_pt(p1)}, {_fmt_pt(p2)}, {_fmt_pt(p3)}"
        parts.append(
            f'<path d="{arc_d}" fill="none" stroke="{tone.left}" stroke-width="6.5" '
            f'stroke-linecap="round" opacity="0.55"/>'
        )
        parts.append(
            f'<path d="{arc_d}" fill="none" stroke="{tone.accent}" stroke-width="2.5" '
            f'stroke-linecap="round"/>'
        )
        # Small directional chevron at each wave exit.
        dx, dy = p3[0] - p2[0], p3[1] - p2[1]
        length = max(1e-6, math.hypot(dx, dy))
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        tip = p3
        w1 = (tip[0] - ux * 8.5 + px * 5.2, tip[1] - uy * 8.5 + py * 5.2)
        w2 = (tip[0] - ux * 8.5 - px * 5.2, tip[1] - uy * 8.5 - py * 5.2)
        parts.append(
            f'<path d="M {_fmt_pt(w1)} L {_fmt_pt(tip)} L {_fmt_pt(w2)}" fill="none" '
            f'stroke="{tone.accent}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>'
        )
        # Floating await pill node riding the curved lane.
        nx, ny = iso(cx_g + offset_x * 1.18, cy_g + side_sign * 0.08, 10.0 * s)
        parts.append(
            f'<ellipse cx="{nx:.1f}" cy="{ny + 5.0 * s:.1f}" rx="8.5" ry="4.5" '
            f'fill="{tone.left}" stroke="{tone.accent}" stroke-width="1.9"/>'
            f'<ellipse cx="{nx:.1f}" cy="{ny:.1f}" rx="8.5" ry="4.5" '
            f'fill="{white_top}" stroke="{tone.accent}" stroke-width="2.0"/>'
        )

    # 3D extruded coroutine ring in the center (outer shell + hollow inner cutout).
    outer_side = (
        f"M {cx_p - rx:.1f} {cy_p:.1f} L {bx_p - rx:.1f} {by_p:.1f} "
        f"A {rx:.1f} {ry:.1f} 0 0 0 {bx_p + rx:.1f} {by_p:.1f} "
        f"L {cx_p + rx:.1f} {cy_p:.1f} Z"
    )
    parts.append(
        f'<path d="{outer_side}" fill="{tone.left}" stroke="{tone.accent}" '
        f'stroke-width="2.2" stroke-linejoin="round"/>'
    )
    ring_d = (
        f"M {cx_p - rx:.1f} {cy_p:.1f} "
        f"A {rx:.1f} {ry:.1f} 0 1 0 {cx_p + rx:.1f} {cy_p:.1f} "
        f"A {rx:.1f} {ry:.1f} 0 1 0 {cx_p - rx:.1f} {cy_p:.1f} Z "
        f"M {cx_p - rx * 0.54:.1f} {cy_p:.1f} "
        f"A {rx * 0.54:.1f} {ry * 0.54:.1f} 0 1 1 {cx_p + rx * 0.54:.1f} {cy_p:.1f} "
        f"A {rx * 0.54:.1f} {ry * 0.54:.1f} 0 1 1 {cx_p - rx * 0.54:.1f} {cy_p:.1f} Z"
    )
    parts.append(
        f'<path d="{ring_d}" fill="{white_top}" fill-rule="evenodd" '
        f'stroke="{tone.accent}" stroke-width="2.2" stroke-linejoin="round"/>'
    )
    # Loop circulation arrowheads sitting on top of the coroutine ring.
    top_pt = (cx_p, cy_p - ry * 0.77)
    bot_pt = (cx_p, cy_p + ry * 0.77)
    parts.append(
        f'<path d="M {top_pt[0] - 6:.1f} {top_pt[1] - 4.5:.1f} L {top_pt[0] + 4:.1f} {top_pt[1]:.1f} '
        f'L {top_pt[0] - 6:.1f} {top_pt[1] + 4.5:.1f}" fill="none" stroke="{tone.accent}" '
        f'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<path d="M {bot_pt[0] + 6:.1f} {bot_pt[1] - 4.5:.1f} L {bot_pt[0] - 4:.1f} {bot_pt[1]:.1f} '
        f'L {bot_pt[0] + 6:.1f} {bot_pt[1] + 4.5:.1f}" fill="none" stroke="{tone.accent}" '
        f'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
    )
    return "".join(parts)


def _draw_sync_split_art(iso: Any, tone: SlabTone, cx_g: float, cy_g: float, s: float) -> str:
    """Split half-slab sync sequential step-block pipeline along a straight flow arrow."""
    white_top = _white_top(tone, 0.30)
    parts: list[str] = [
        # Straight sequential backbone rail + crisp exit arrow (zero CPU pins or PCB traces).
        _iso_trace(
            iso,
            [(cx_g, cy_g - 0.72), (cx_g, cy_g + 0.72)],
            tone.accent,
            2.6,
            via_start=True,
            opacity=0.82,
        ),
        _iso_arrow_head(iso, (cx_g, cy_g + 0.75), (cx_g, cy_g + 0.56), tone.accent, 2.7, size=9.5),
    ]
    # Three ordered ascending stepped blocks running top-to-bottom along the straight line.
    steps = (
        (-0.46, -0.24, 12.0 * s),
        (-0.11, 0.11, 22.0 * s),
        (0.24, 0.46, 32.0 * s),
    )
    for idx, (y0, y1, z1) in enumerate(steps):
        top_fill = white_top if idx % 2 == 0 else _white_top(tone, 0.65)
        parts.append(
            _iso_box(
                iso,
                cx_g - 0.20,
                cy_g + y0,
                cx_g + 0.20,
                cy_g + y1,
                0.0,
                z1,
                top_fill,
                tone.left,
                tone.right,
                tone.accent,
                2.2,
            )
        )
        # Small top-face progress bar notch distinguishing each sequential step.
        b0 = iso(cx_g - 0.11, cy_g + (y0 + y1) * 0.5, z1 + 0.5 * s)
        b1 = iso(cx_g + 0.11, cy_g + (y0 + y1) * 0.5, z1 + 0.5 * s)
        parts.append(
            f'<path d="M {_fmt_pt(b0)} L {_fmt_pt(b1)}" stroke="{tone.accent}" '
            f'stroke-width="2.6" stroke-linecap="round"/>'
        )
    # Crisp inter-step straight flow ticks between consecutive blocks.
    parts.append(
        _iso_arrow_head(iso, (cx_g, cy_g - 0.12), (cx_g, cy_g - 0.23), tone.accent, 2.3, size=6.5)
    )
    parts.append(
        _iso_arrow_head(iso, (cx_g, cy_g + 0.23), (cx_g, cy_g + 0.12), tone.accent, 2.3, size=6.5)
    )
    return "".join(parts)


def _draw_role_art(
    role: str,
    iso: Any,
    tone: SlabTone,
    half_w: float,
    half_h: float,
    z_scale: float,
) -> str:
    if role == "parser":
        return _draw_parser_art(iso, tone, half_w, half_h, z_scale)
    if role == "router":
        return _draw_router_art(iso, tone, z_scale)
    if role == "compute":
        return _draw_compute_art(iso, tone, z_scale)
    if role == "plugin":
        return _draw_plugin_art(iso, tone, z_scale)
    if role == "ledger":
        return _draw_ledger_art(iso, tone, half_w, half_h, z_scale)
    if role == "wrapper":
        return _draw_wrapper_art(iso, tone, z_scale)
    if role == "guard":
        return _draw_guard_art(iso, tone, z_scale)
    if role == "storage":
        return _draw_storage_art(iso, tone, half_w, half_h, z_scale)
    if role == "test":
        return _draw_test_art(iso, tone, half_w, half_h, z_scale)
    if role == "docs":
        return _draw_docs_art(iso, tone, z_scale)
    return _draw_module_art(iso, tone, z_scale)


def _draw_split_child_art(
    role: str,
    iso: Any,
    tone: SlabTone,
    cx_g: float,
    cy_g: float,
    half_w: float,
    half_h: float,
    z_scale: float,
    *,
    child_label: str = "",
    side: str = "left",
) -> str:
    """Simplified bold 3D isometric sub-module scaled natively for one split half-slab."""
    sw = 2.3
    white_top = _white_top(tone, 0.28)
    if role == "wrapper":
        words = {word.lower() for word in _words(child_label)}
        is_async = "async" in words or ("sync" not in words and side == "left")
        if is_async:
            return _draw_async_split_art(iso, tone, cx_g, cy_g, half_w, half_h, z_scale)
        return _draw_sync_split_art(iso, tone, cx_g, cy_g, z_scale)
    if role == "compute":
        return _draw_chip_assembly(
            iso, tone, cx_g, cy_g, 0.19, 0.12, 3, z_scale * 0.9, sw, traces=True
        )
    if role == "plugin":
        return (
            _iso_box(
                iso,
                cx_g - 0.24,
                cy_g - 0.26,
                cx_g - 0.02,
                cy_g + 0.26,
                0.0,
                22.0 * z_scale,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                sw,
            )
            + _iso_box(
                iso,
                cx_g - 0.02,
                cy_g - 0.09,
                cx_g + 0.08,
                cy_g + 0.09,
                6.0 * z_scale,
                16.0 * z_scale,
                tone.top,
                tone.left,
                tone.right,
                tone.accent,
                2.0,
            )
            + _iso_box(
                iso,
                cx_g + 0.08,
                cy_g - 0.34,
                cx_g + 0.24,
                cy_g + 0.34,
                0.0,
                18.0 * z_scale,
                tone.right,
                tone.left,
                tone.right,
                tone.accent,
                sw,
            )
        )
    if role == "ledger":
        return (
            _iso_box(
                iso,
                cx_g - 0.22,
                cy_g - 0.34,
                cx_g + 0.22,
                cy_g + 0.34,
                0.0,
                14.0 * z_scale,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                sw,
            )
            + _iso_box(
                iso,
                cx_g - 0.14,
                cy_g - 0.24,
                cx_g + 0.14,
                cy_g - 0.12,
                14.0 * z_scale,
                18.0 * z_scale,
                tone.right,
                tone.left,
                tone.right,
                tone.accent,
                1.8,
            )
            + _iso_box(
                iso,
                cx_g - 0.14,
                cy_g + 0.12,
                cx_g + 0.14,
                cy_g + 0.24,
                14.0 * z_scale,
                19.0 * z_scale,
                tone.top,
                tone.left,
                tone.right,
                tone.accent,
                1.8,
            )
        )
    if role == "docs":
        return (
            _iso_box(
                iso,
                cx_g - 0.22,
                cy_g - 0.30,
                cx_g + 0.18,
                cy_g + 0.24,
                0.0,
                10.0 * z_scale,
                tone.right,
                tone.left,
                tone.right,
                tone.accent,
                sw,
            )
            + _iso_box(
                iso,
                cx_g - 0.14,
                cy_g - 0.22,
                cx_g + 0.24,
                cy_g + 0.34,
                10.0 * z_scale,
                18.0 * z_scale,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                sw,
            )
            + f'<path d="M {_fmt_pt(iso(cx_g - 0.04, cy_g - 0.06, 18.5 * z_scale))} L {_fmt_pt(iso(cx_g + 0.16, cy_g - 0.06, 18.5 * z_scale))}" stroke="{tone.accent}" stroke-width="2.6" stroke-linecap="round"/>'
            + f'<path d="M {_fmt_pt(iso(cx_g - 0.04, cy_g + 0.10, 18.5 * z_scale))} L {_fmt_pt(iso(cx_g + 0.12, cy_g + 0.10, 18.5 * z_scale))}" stroke="{tone.accent}" stroke-width="2.6" stroke-linecap="round"/>'
        )
    if role == "storage":
        r_px = max(28.0, half_w * 0.115)
        ry_px = max(12.0, half_h * 0.125)
        return _iso_cylinder(
            iso,
            cx_g,
            cy_g,
            r_px,
            ry_px,
            0.0,
            38.0 * z_scale,
            white_top,
            tone.left,
            tone.accent,
            sw,
            bands=2,
        )
    if role == "router":
        parts = [
            _iso_trace(
                iso,
                [(cx_g, cy_g - 0.56), (cx_g, cy_g + 0.56)],
                tone.accent,
                2.2,
                via_start=True,
                via_end=True,
                opacity=0.68,
            ),
            _iso_box(
                iso,
                cx_g - 0.18,
                cy_g - 0.28,
                cx_g - 0.02,
                cy_g - 0.04,
                0.0,
                14.0 * z_scale,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                sw,
            ),
            _iso_box(
                iso,
                cx_g + 0.02,
                cy_g + 0.04,
                cx_g + 0.18,
                cy_g + 0.28,
                0.0,
                14.0 * z_scale,
                white_top,
                tone.left,
                tone.right,
                tone.accent,
                sw,
            ),
        ]
        return "".join(parts)
    if role == "test":
        mint_tone = _theme_tone("mint")
        check_accent = mint_tone.accent
        r_px = max(24.0, half_w * 0.095)
        ry_px = max(11.0, half_h * 0.12)
        bx, by = iso(cx_g, cy_g, 20.0 * z_scale)
        return (
            _iso_cylinder(
                iso,
                cx_g,
                cy_g,
                r_px,
                ry_px,
                0.0,
                20.0 * z_scale,
                mint_tone.right,
                mint_tone.left,
                check_accent,
                sw,
                bands=0,
            )
            + f'<path d="M {bx - r_px * 0.4:.1f} {by + 1:.1f} L {bx - r_px * 0.1:.1f} {by + ry_px * 0.4:.1f} L {bx + r_px * 0.44:.1f} {by - ry_px * 0.32:.1f}" fill="none" stroke="{check_accent}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    # Non-compute fallback: clean paired module blocks (no CPU pins or PCB traces).
    return _iso_box(
        iso,
        cx_g - 0.22,
        cy_g - 0.24,
        cx_g + 0.04,
        cy_g + 0.04,
        0.0,
        24.0 * z_scale,
        white_top,
        tone.left,
        tone.right,
        tone.accent,
        sw,
    ) + _iso_box(
        iso,
        cx_g - 0.04,
        cy_g - 0.04,
        cx_g + 0.22,
        cy_g + 0.26,
        0.0,
        16.0 * z_scale,
        tone.right,
        tone.left,
        tone.right,
        tone.accent,
        sw,
    )


def _diamond(cx: float, cy: float, half_w: float, half_h: float) -> tuple[_PT, _PT, _PT, _PT]:
    return (
        (cx, cy - half_h),
        (cx + half_w, cy),
        (cx, cy + half_h),
        (cx - half_w, cy),
    )


def _prism_svg(
    slab: Slab,
    tone: SlabTone,
    cx: float,
    cy: float,
    half_w: float,
    half_h: float,
    extrusion: float,
    z_scale: float,
    art_scale: float,
    icon_attr: str,
    *,
    is_bottom: bool,
) -> str:
    pts = _diamond(cx, cy, half_w, half_h)
    r_tb = min(30.0, half_h * 0.24)
    r_lr = min(24.0, half_w * 0.07)
    radii = (r_tb, r_lr, r_tb, r_lr)
    top_d = _rounded_loop_d(pts, radii)
    walls = _extrude_quad_walls(pts, radii, extrusion, tone, left_idx=3, bottom_idx=2, right_idx=1)

    in_hw, in_hh = half_w * 0.895, half_h * 0.845
    in_pts = _diamond(cx, cy, in_hw, in_hh)
    in_radii = (r_tb * 0.72, r_lr * 0.72, r_tb * 0.72, r_lr * 0.72)
    in_d = _rounded_loop_d(in_pts, in_radii)

    pal = _ACTIVE_THEME.get()
    if is_bottom:
        shadow_opacity = pal.shadow_bottom_opacity
        shadow_dy = 34.0
        shadow_pts = _diamond(cx, cy + shadow_dy, half_w * 1.0, half_h * 1.0)
        shadow_filter = "slab-shadow"
    else:
        shadow_opacity = pal.shadow_upper_opacity
        shadow_dy = 16.0
        shadow_pts = _diamond(cx, cy + shadow_dy, half_w * 0.96, half_h * 0.94)
        shadow_filter = "upper-shadow"
    shadow_d = _rounded_loop_d(shadow_pts, radii)

    iso = _make_iso(cx, cy, half_w * art_scale, half_h * art_scale, z_scale)
    art = _draw_role_art(
        slab.icon_role, iso, _art_tone(tone), half_w * art_scale, half_h * art_scale, z_scale
    )
    return (
        f'<path d="{shadow_d}" fill="{pal.shadow}" opacity="{shadow_opacity}" filter="url(#{shadow_filter})"/>'
        f"{walls}"
        f'<path d="{top_d}" fill="url(#grad-{tone.name})" stroke="{tone.accent}" '
        f'stroke-width="2.2" stroke-linejoin="round"/>'
        f'<path d="{in_d}" fill="{pal.inset_fill}" fill-opacity="{pal.inset_opacity}" stroke="{tone.accent}" '
        f'stroke-opacity="0.28" stroke-width="1.5" stroke-linejoin="round"/>'
        f'<g {icon_attr} class="slab-icon">{art}</g>'
    )


def _split_slab_svg(
    slab: Slab,
    tone: SlabTone,
    cx: float,
    cy: float,
    half_w: float,
    half_h: float,
    extrusion: float,
    z_scale: float,
    child_labels: tuple[str, str],
    *,
    is_bottom: bool,
) -> str:
    """Render two tightly paired notched isometric halves matching the full outer diamond."""
    iso_frame = _make_iso(cx, cy, half_w, half_h, 1.0)
    gap_g = 0.058  # ~22px channel between halves at SLAB_HALF_W = 390.
    r_outer_tb = min(28.0, half_h * 0.22)
    r_outer_lr = min(24.0, half_w * 0.07)
    r_cut = 9.0

    # NW half: gx in [-1, -gap_g], gy in [-1, 1] -> clockwise: top, cut_top, cut_bot, left.
    nw_pts = (
        iso_frame(-1.0, -1.0, 0.0),
        iso_frame(-gap_g, -1.0, 0.0),
        iso_frame(-gap_g, 1.0, 0.0),
        iso_frame(-1.0, 1.0, 0.0),
    )
    nw_radii = (r_outer_tb, r_cut, r_cut, r_outer_lr)
    nw_in_pts = (
        iso_frame(-0.90, -0.84, 0.0),
        iso_frame(-gap_g - 0.085, -0.84, 0.0),
        iso_frame(-gap_g - 0.085, 0.84, 0.0),
        iso_frame(-0.90, 0.84, 0.0),
    )
    nw_in_radii = (r_outer_tb * 0.65, r_cut * 0.65, r_cut * 0.65, r_outer_lr * 0.65)

    # SE half: gx in [gap_g, 1], gy in [-1, 1] -> clockwise: cut_top, right, bottom, cut_bot.
    se_pts = (
        iso_frame(gap_g, -1.0, 0.0),
        iso_frame(1.0, -1.0, 0.0),
        iso_frame(1.0, 1.0, 0.0),
        iso_frame(gap_g, 1.0, 0.0),
    )
    se_radii = (r_cut, r_outer_lr, r_outer_tb, r_cut)
    se_in_pts = (
        iso_frame(gap_g + 0.085, -0.84, 0.0),
        iso_frame(0.90, -0.84, 0.0),
        iso_frame(0.90, 0.84, 0.0),
        iso_frame(gap_g + 0.085, 0.84, 0.0),
    )
    se_in_radii = (r_cut * 0.65, r_outer_lr * 0.65, r_outer_tb * 0.65, r_cut * 0.65)

    pal = _ACTIVE_THEME.get()
    # Unified soft ground shadow beneath the paired silhouette.
    if is_bottom:
        shadow_opacity = pal.shadow_bottom_opacity
        shadow_dy = 34.0
        shadow_pts = _diamond(cx, cy + shadow_dy, half_w * 1.0, half_h * 1.0)
        shadow_filter = "slab-shadow"
    else:
        shadow_opacity = pal.shadow_upper_opacity
        shadow_dy = 16.0
        shadow_pts = _diamond(cx, cy + shadow_dy, half_w * 0.96, half_h * 0.94)
        shadow_filter = "upper-shadow"
    shadow_d = _rounded_loop_d(shadow_pts, (r_outer_tb, r_outer_lr, r_outer_tb, r_outer_lr))

    nw_walls = _extrude_quad_walls(
        nw_pts, nw_radii, extrusion, tone, left_idx=3, bottom_idx=2, right_idx=1
    )
    se_walls = _extrude_quad_walls(
        se_pts, se_radii, extrusion, tone, left_idx=3, bottom_idx=2, right_idx=1
    )

    art_scale = 0.90
    iso_art = _make_iso(cx, cy, half_w * art_scale, half_h * art_scale, z_scale)
    role_left = _icon_role_for(child_labels[0], default=slab.icon_role)
    role_right = _icon_role_for(child_labels[1], default=slab.icon_role)
    # Keep paired compute dies symmetrical when a hardware sibling falls back to module/parser.
    if (
        slab.icon_role == "compute"
        and "compute" in (role_left, role_right)
        and ({"module", "parser"} & {role_left, role_right})
    ):
        role_left = role_right = "compute"
    art_tone = _art_tone(tone)
    art_nw = _draw_split_child_art(
        role_left,
        iso_art,
        art_tone,
        -0.54,
        0.0,
        half_w * art_scale,
        half_h * art_scale,
        z_scale,
        child_label=child_labels[0],
        side="left",
    )
    art_se = _draw_split_child_art(
        role_right,
        iso_art,
        art_tone,
        0.54,
        0.0,
        half_w * art_scale,
        half_h * art_scale,
        z_scale,
        child_label=child_labels[1],
        side="right",
    )

    # Subtle twin bus bridges joining the paired halves cleanly across the channel.
    bridges = _iso_box(
        iso_frame,
        -gap_g - 0.03,
        -0.22,
        gap_g + 0.03,
        -0.10,
        -2.0,
        5.0 * z_scale,
        pal.bridge_top,
        tone.left,
        tone.right,
        tone.accent,
        1.8,
    ) + _iso_box(
        iso_frame,
        -gap_g - 0.03,
        0.10,
        gap_g + 0.03,
        0.22,
        -2.0,
        5.0 * z_scale,
        pal.bridge_top,
        tone.left,
        tone.right,
        tone.accent,
        1.8,
    )

    nw_html = (
        f'<g data-split-child data-child="{html.escape(child_labels[0])}">'
        f"{nw_walls}"
        f'<path d="{_rounded_loop_d(nw_pts, nw_radii)}" fill="url(#grad-{tone.name})" '
        f'stroke="{tone.accent}" stroke-width="2.2" stroke-linejoin="round"/>'
        f'<path d="{_rounded_loop_d(nw_in_pts, nw_in_radii)}" fill="{pal.inset_fill}" fill-opacity="{pal.inset_opacity}" '
        f'stroke="{tone.accent}" stroke-opacity="0.28" stroke-width="1.5" stroke-linejoin="round"/>'
        f'<g data-icon class="slab-icon">{art_nw}</g>'
        "</g>"
    )
    se_html = (
        f'<g data-split-child data-child="{html.escape(child_labels[1])}">'
        f"{se_walls}"
        f'<path d="{_rounded_loop_d(se_pts, se_radii)}" fill="url(#grad-{tone.name})" '
        f'stroke="{tone.accent}" stroke-width="2.2" stroke-linejoin="round"/>'
        f'<path d="{_rounded_loop_d(se_in_pts, se_in_radii)}" fill="{pal.inset_fill}" fill-opacity="{pal.inset_opacity}" '
        f'stroke="{tone.accent}" stroke-opacity="0.28" stroke-width="1.5" stroke-linejoin="round"/>'
        f'<g class="split-icon">{art_se}</g>'
        "</g>"
    )
    return (
        f'<path d="{shadow_d}" fill="{pal.shadow}" opacity="{shadow_opacity}" filter="url(#{shadow_filter})"/>'
        f"{nw_html}{bridges}{se_html}"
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
    is_split: bool = False


def _geometry(count: int) -> tuple[list[tuple[float, float]], float]:
    heights = {2: 336.0, 3: 296.0, 4: 240.0, 5: 208.0, 6: 184.0}
    spacings = {2: 400.0, 3: 286.0, 4: 228.0, 5: 186.0, 6: 158.0}
    midpoints = {2: 542.0, 3: 540.0, 4: 538.0, 5: 534.0, 6: 536.0}
    height = heights.get(count, 184.0)
    spacing = spacings.get(count, 158.0)
    midpoint = midpoints.get(count, 536.0)
    half_h = height / 2
    extent = (count - 1) * spacing + height + SLAB_EXTRUSION
    top = midpoint - extent / 2
    center_y = top + half_h
    return [(float(CENTER_X), center_y + index * spacing) for index in range(count)], half_h


def _comparison_geometry(
    left_count: int, right_count: int
) -> tuple[list[tuple[float, float]], list[tuple[float, float]], float, float]:
    max_count = max(left_count, right_count)
    if max_count <= 1:
        half_h, spacing = 160.0, 0.0
    elif max_count == 2:
        half_h, spacing = 132.0, 290.0
    else:
        half_h, spacing = 112.0, 210.0
    midpoint = 550.0 - SLAB_EXTRUSION / 2
    half_w = 180.0

    def places(count: int, cx: float) -> list[tuple[float, float]]:
        if count <= 1:
            return [(cx, midpoint)]
        start = midpoint - (count - 1) * spacing / 2
        return [(cx, start + index * spacing) for index in range(count)]

    return places(left_count, 760.0), places(right_count, 1160.0), half_w, half_h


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
            placements.append(
                _Placement(
                    slab, cx, cy, half_w, half_h, SLAB_EXTRUSION, "left", len(slab.children) >= 2
                )
            )
        for offset in range(right_count):
            slab = slabs[left_count + offset]
            cx, cy = right_places[offset]
            placements.append(
                _Placement(
                    slab, cx, cy, half_w, half_h, SLAB_EXTRUSION, "right", len(slab.children) >= 2
                )
            )
        sides = [
            (index, "left" if index < left_count else "right") for index in range(len(placements))
        ]
        return placements, sides
    geometry, half_h = _geometry(len(slabs))
    half_w = float(SLAB_HALF_W)
    for slab, (cx, cy) in zip(slabs, geometry, strict=True):
        placements.append(
            _Placement(
                slab, cx, cy, half_w, half_h, SLAB_EXTRUSION, "stack", len(slab.children) >= 2
            )
        )
    sides = [(index, "right" if index % 2 == 0 else "left") for index in range(len(placements))]
    return placements, sides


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


def render_html(info: InfographicBrief, *, theme: str = "light") -> str:
    """Render the self-contained 1920x1080 isometric review poster HTML."""

    pal = _poster_theme(theme)
    token = _ACTIVE_THEME.set(pal)
    try:
        return _render_html_with_theme(info, pal)
    finally:
        _ACTIVE_THEME.reset(token)


def _render_html_with_theme(info: InfographicBrief, pal: _PosterTheme) -> str:
    slabs, comparison = _slabs_from_info(info)
    headline_line = next((line.text for line in info.lines if line.role == "headline"), "")
    headline = html.escape(headline_line or info.title)
    placements, sides = _slab_placements(slabs, comparison)
    lanes = _lanes(placements, sides)

    used_tones = {slab.tone for slab in slabs if slab.tone in pal.tones} or {"sky"}
    gradient_defs = []
    for tone_name in sorted(used_tones):
        tone = pal.tones[tone_name]
        hi = (
            _hex_blend(tone.top, tone.accent, 0.16)
            if pal.name == "dark"
            else _hex_blend("#FFFFFF", tone.top, 0.78)
        )
        lo = _hex_blend(tone.top, tone.right, 0.78)
        gradient_defs.append(
            f'<linearGradient id="grad-{tone.name}" x1="0" y1="0" x2="0.85" y2="1">'
            f'<stop offset="0%" stop-color="{hi}"/>'
            f'<stop offset="55%" stop-color="{tone.top}"/>'
            f'<stop offset="100%" stop-color="{lo}"/>'
            "</linearGradient>"
        )

    axis = (
        f'<line x1="960" y1="120" x2="960" y2="990" stroke="{pal.axis}" '
        'stroke-width="2" stroke-dasharray="7 7"/>'
    )

    guides: list[str] = []
    chevrons: list[str] = []
    slabs_svg: list[str] = []
    leaders_svg: list[str] = []
    callouts_html: list[str] = []

    count = len(placements)
    art_scale = 0.88 if count <= 3 else (0.80 if count == 4 else 0.72)

    # Draw bottom-to-top so upper slabs overlap lower back corners cleanly.
    for rev_idx, placement in enumerate(reversed(placements)):
        is_bottom = rev_idx == 0
        slab = placement.slab
        tone = slab_tone(slab.tone, theme=pal.name)
        z_scale = min(1.0, placement.half_h / 145.0)
        if comparison:
            z_scale = min(0.86, placement.half_h / 160.0)
        attrs = (
            f'data-slab data-slab-id="{slab.id}" id="slab-{slab.id}" '
            f'data-tone="{slab.tone}" data-icon-role="{slab.icon_role}"'
        )
        if placement.is_split and len(slab.children) >= 2:
            attrs += " data-split"
            body = _split_slab_svg(
                slab,
                tone,
                placement.cx,
                placement.cy,
                placement.half_w,
                placement.half_h,
                placement.extrusion,
                z_scale,
                (slab.children[0], slab.children[1]),
                is_bottom=is_bottom,
            )
        else:
            body = _prism_svg(
                slab,
                tone,
                placement.cx,
                placement.cy,
                placement.half_w,
                placement.half_h,
                placement.extrusion,
                z_scale,
                art_scale if not comparison else 0.84,
                "data-icon",
                is_bottom=is_bottom,
            )
        slabs_svg.append(f"<g {attrs}>{body}</g>")

    # Subtle vertical dashed alignment guides along outer rounded left/right tangents.
    if not comparison:
        for index in range(len(placements) - 1):
            upper = placements[index]
            lower = placements[index + 1]
            left_x = _rounded_tip_x(upper.cx, upper.cy, upper.half_w, upper.half_h, side="left")
            right_x = _rounded_tip_x(upper.cx, upper.cy, upper.half_w, upper.half_h, side="right")
            for x in (left_x, right_x):
                start_y = upper.cy + upper.extrusion + 4.0
                end_y = lower.cy - 4.0
                if end_y - start_y > 16.0:
                    guides.append(
                        f'<path d="M {x:.1f} {start_y:.1f} V {end_y:.1f}" fill="none" '
                        f'stroke="{pal.guide}" stroke-width="2.2" stroke-dasharray="6 6" '
                        f'stroke-linecap="round"/>'
                    )
            # Subtle center chevron strictly in open vertical gaps between slabs.
            gap_top = upper.cy + upper.half_h + upper.extrusion
            gap_bot = lower.cy - lower.half_h
            if gap_bot - gap_top >= 24.0:
                mid_y = (gap_top + gap_bot) * 0.5
                chevrons.append(
                    f'<path d="M {upper.cx - 8:.1f} {mid_y - 4:.1f} '
                    f'L {upper.cx:.1f} {mid_y + 4:.1f} L {upper.cx + 8:.1f} {mid_y - 4:.1f}" '
                    f'fill="none" stroke="{pal.guide}" stroke-width="2" '
                    f'stroke-linecap="round" stroke-linejoin="round"/>'
                )
    else:
        left_group = [p for p in placements if p.group == "left"]
        right_group = [p for p in placements if p.group == "right"]
        left_anchor = left_group[0]
        right_anchor = right_group[0]
        lx = _rounded_tip_x(
            left_anchor.cx, left_anchor.cy, left_anchor.half_w, left_anchor.half_h, side="right"
        )
        rx = _rounded_tip_x(
            right_anchor.cx,
            right_anchor.cy,
            right_anchor.half_w,
            right_anchor.half_h,
            side="left",
        )
        ly = left_anchor.cy
        ry = right_anchor.cy
        mid_x = (lx + rx) * 0.5
        guides.append(
            f'<path d="M {lx:.1f} {ly:.1f} H {mid_x:.1f} V {ry:.1f} H {rx:.1f}" fill="none" '
            f'stroke="{pal.guide}" stroke-width="2.4" stroke-linecap="round" '
            f'stroke-linejoin="round"/>'
        )
        chevrons.append(
            f'<path d="M {rx - 10:.1f} {ry - 6:.1f} L {rx - 3:.1f} {ry:.1f} '
            f'L {rx - 10:.1f} {ry + 6:.1f}" fill="none" stroke="{pal.guide}" '
            f'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
        )
        for group_placements in (left_group, right_group):
            for index in range(len(group_placements) - 1):
                upper = group_placements[index]
                lower = group_placements[index + 1]
                left_x = _rounded_tip_x(upper.cx, upper.cy, upper.half_w, upper.half_h, side="left")
                right_x = _rounded_tip_x(
                    upper.cx, upper.cy, upper.half_w, upper.half_h, side="right"
                )
                for x in (left_x, right_x):
                    start_y = upper.cy + upper.extrusion + 4.0
                    end_y = lower.cy - 4.0
                    if end_y - start_y > 16.0:
                        guides.append(
                            f'<path d="M {x:.1f} {start_y:.1f} V {end_y:.1f}" fill="none" '
                            f'stroke="{pal.guide}" stroke-width="2.2" stroke-dasharray="6 6" '
                            f'stroke-linecap="round"/>'
                        )

    # Straight horizontal leader lines ending in haloed anchor dots outside rounded slab tips.
    # A 0.8px vertical delta keeps the path strictly horizontal to the eye while keeping its
    # SVG bounding box height > 0.5px so DOM style checks treat it as visible.
    side_map = dict(sides)
    for index, placement in enumerate(placements):
        slab = placement.slab
        tone = slab_tone(slab.tone, theme=pal.name)
        side = side_map[index]
        lane_y = lanes.get(index, placement.cy)
        tip_x = _rounded_tip_x(
            placement.cx, placement.cy, placement.half_w, placement.half_h, side=side
        )
        if side == "left":
            start_x = float(CALLOUT_LEFT_X + CALLOUT_WIDTH)
            ax = tip_x - ANCHOR_GAP
            callout_class = "callout left"
        else:
            start_x = float(CALLOUT_RIGHT_X)
            ax = tip_x + ANCHOR_GAP
            callout_class = "callout right"
        ay = placement.cy
        if abs(lane_y - ay) <= 1.0:
            leader_d = f"M {start_x:.1f} {ay - 0.4:.1f} L {ax:.1f} {ay + 0.4:.1f}"
        else:
            elbow_x = (start_x + ax) * 0.5
            leader_d = f"M {start_x:.1f} {lane_y:.1f} H {elbow_x:.1f} V {ay:.1f} H {ax:.1f}"
        leaders_svg.append(
            f'<path data-leader="{slab.id}" data-for="{slab.id}" d="{leader_d}" fill="none" '
            f'stroke="{pal.leader}" stroke-width="2.4" stroke-linecap="round" '
            f'stroke-linejoin="round"/>'
            f'<circle data-anchor="{slab.id}" cx="{ax:.1f}" cy="{ay:.1f}" r="{ANCHOR_RADIUS:.1f}" '
            f'fill="{tone.accent}" stroke="{pal.anchor_stroke}" stroke-width="2.5"/>'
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
        f'fill="{pal.dot_grid}"/></pattern></defs>'
        '<rect width="1920" height="1080" fill="url(#dot-grid-pattern)"/></svg>'
    )
    stage = (
        '<svg class="stage" viewBox="0 0 1920 1080" width="1920" height="1080" '
        'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        "<defs>"
        f"{''.join(gradient_defs)}"
        '<filter id="slab-shadow" x="-25%" y="-40%" width="150%" height="190%">'
        '<feGaussianBlur stdDeviation="16"/></filter>'
        '<filter id="upper-shadow" x="-20%" y="-40%" width="140%" height="180%">'
        '<feGaussianBlur stdDeviation="14"/></filter>'
        "</defs>"
        f"<g data-graphic>{axis}{''.join(guides)}{''.join(slabs_svg)}{''.join(chevrons)}"
        f"<g data-leaders>{''.join(leaders_svg)}</g></g>"
        "</svg>"
    )
    css = f"""{font_face_css()}{_S.css_root_block()}
* {{ box-sizing:border-box; margin:0; padding:0 }}
html, body {{ width:1920px; height:1080px; overflow:hidden; background:{pal.canvas};
  color-scheme:{pal.color_scheme} }}
body {{ color:{pal.ink}; font-family:var(--sans); font-feature-settings:"ss01";
  font-variant-ligatures:none }}
.poster {{ position:relative; width:1920px; height:1080px; overflow:hidden;
  background:{pal.canvas} }}
.dot-grid {{ position:absolute; left:0; top:0; width:1920px; height:1080px;
  display:block }}
.stage {{ position:absolute; left:0; top:0; width:1920px; height:1080px;
  display:block }}
h1 {{ position:absolute; left:72px; top:64px; max-width:540px;
  font:700 48px/1.10 var(--sans); letter-spacing:-0.02em; color:{pal.ink};
  white-space:normal; text-wrap:balance; font-variant-ligatures:none }}
.callout {{ position:absolute; width:{CALLOUT_WIDTH}px;
  font:700 26px/1.22 var(--sans); letter-spacing:0; color:{pal.ink};
  white-space:normal; overflow-wrap:normal; transform:translateY(-50%);
  font-variant-ligatures:none }}
.callout.left {{ left:{CALLOUT_LEFT_X}px; padding-right:16px; text-align:right }}
.callout.right {{ left:{CALLOUT_RIGHT_X}px; padding-left:16px; text-align:left }}
"""
    callouts_joined = "".join(callouts_html)
    return (
        f'<!doctype html><html lang="en" data-theme="{pal.name}"><head><meta charset="utf-8">'
        f'<style>{css}</style></head><body><div class="poster" data-theme="{pal.name}">'
        f"{dot_grid}{stage}<h1>{headline}</h1>{callouts_joined}</div>"
        f"{font_license_notice()}</body></html>"
    )


def draw(info: InfographicBrief, path: Path, *, theme: str = "light") -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": CANVAS_W, "height": CANVAS_H})
        page.set_content(render_html(info, theme=theme))
        page.evaluate(FONT_WAIT_JS)
        page.evaluate(
            """() => {
          const title = document.querySelector('h1');
          if (!title) return;
          let size = parseFloat(getComputedStyle(title).fontSize);
          while (title.getClientRects().length > 2 && size > 40) {
            size -= 1;
            title.style.fontSize = size + 'px';
          }
        }"""
        )
        page.screenshot(path=str(path))
        browser.close()
