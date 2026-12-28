"""Regression tests for app-level poster/video guards, System View, overflow, and timing."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from xplico.explainer import render as explainer_render
from xplico.explainer.check import verify_board
from xplico.explainer.video_guard import check_video
from xplico.explainer.voice import NoneBackend
from xplico.pipeline import ExplainCheckError, run_explain
from xplico.presentation import poster_guard, review_graphic
from xplico.presentation.infographic import BriefLine, InfographicBrief, Relation
from xplico.scenarios import load_fixture
from xplico.verification import EligibilityPolicy

REPO = Path(__file__).resolve().parent.parent
CHECK_MOTION = REPO / "scripts" / "check_motion.py"
VERIFY_PROVENANCE = REPO / "scripts" / "verify_explainer_provenance.py"
SHOP_BOARD = REPO / "tests" / "data" / "boards" / "shop.json"


def _minimal_map() -> dict[str, Any]:
    return {
        "pr": "acme/demo#9",
        "url": "https://github.com/acme/demo/pull/9",
        "title": "Route requests through parser",
        "author": "alice",
        "base_sha": "1" * 40,
        "head_sha": "2" * 40,
        "brief": {
            "files": [
                {"path": "app.py", "kind": "code", "added": 5, "removed": 0},
                {"path": "test_app.py", "kind": "test", "added": 2, "removed": 0},
            ],
            "checks": [],
            "mismatches": [],
            "look_first": [],
        },
        "files": [
            {
                "path": "app.py",
                "kind": "code",
                "status": "modified",
                "language": "python",
                "added": 5,
                "removed": 0,
                "hunks": [
                    {
                        "old_start": 1,
                        "new_start": 1,
                        "lines": [
                            {"op": "+", "old": None, "new": 1, "text": "def parse_input():"},
                            {"op": "+", "old": None, "new": 2, "text": "def route_call():"},
                            {"op": "+", "old": None, "new": 3, "text": "def save_state():"},
                            {"op": "+", "old": None, "new": 4, "text": "def check_gate():"},
                            {"op": "+", "old": None, "new": 5, "text": "    pass"},
                        ],
                    }
                ],
            },
            {
                "path": "test_app.py",
                "kind": "test",
                "status": "modified",
                "language": "python",
                "added": 2,
                "removed": 0,
                "hunks": [
                    {
                        "old_start": 1,
                        "new_start": 1,
                        "lines": [
                            {"op": "+", "old": None, "new": 1, "text": "def test_parse_input():"},
                            {"op": "+", "old": None, "new": 2, "text": "    assert True"},
                        ],
                    }
                ],
            },
        ],
        "symbols": [],
        "edges": [],
    }


def _valid_brief_dict() -> dict[str, Any]:
    return {
        "mode": "review",
        "lines": [
            {"role": "headline", "text": "Route Request Flow"},
            {"role": "node", "text": "Input Parser"},
            {"role": "node", "text": "State Store"},
        ],
    }


def test_poster_guard_accepts_valid_isometric_and_rejects_drift(tmp_path: Path) -> None:
    info = InfographicBrief(
        "Route Request Flow",
        (
            BriefLine("headline", "Route Request Flow"),
            BriefLine("node", "Input Parser"),
            BriefLine("node", "State Store"),
        ),
        (Relation("Input Parser", "State Store", "flow"),),
        mode="review",
    )
    valid_html = review_graphic.render_html(info)
    png = tmp_path / "poster.png"
    review_graphic.draw(info, png)
    assert poster_guard.validate_review_poster(_valid_brief_dict(), valid_html, png) == []

    # Reject >36 words, banned chrome selector, and banned text.
    drifted_html = (
        '<html><body><div class="stats">3 changed files app.py:12</div>'
        "<footer>" + " word" * 40 + "</footer></body></html>"
    )
    bad = poster_guard.validate_review_html_source(drifted_html)
    text = "\n".join(bad)
    assert "36" in text
    assert ".stats" in text
    assert "footer" in text
    assert "changed-file stats" in text
    assert "path:line badge" in text
    assert "[data-graphic]" in text

    # Reject invalid slab count and empty HTML.
    assert poster_guard.validate_review_html_source("") == ["infographic/review.html is empty"]
    one_node = {
        "mode": "review",
        "lines": [{"role": "headline", "text": "Too Few"}, {"role": "node", "text": "Only One"}],
    }
    assert any("2-6" in f for f in poster_guard.validate_review_brief(one_node))


def test_pipeline_refuses_drifted_local_poster(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, ref = load_fixture("shop", tmp_path / "store")
    monkeypatch.setattr(
        review_graphic,
        "render_html",
        lambda _info: (
            '<html><body><div class="stats">2 changed files</div><footer>bad</footer></body></html>'
        ),
    )
    monkeypatch.setattr(
        review_graphic,
        "draw",
        lambda _info, out: Path(out).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32),
    )
    with pytest.raises(ExplainCheckError, match="style guard"):
        run_explain(
            source,
            ref,
            lambda: 0.0,
            EligibilityPolicy(),
            tmp_path / "out",
            board_path=SHOP_BOARD,
            voice="none",
            local_infographic=True,
            allow_silent_preview=True,
        )


def test_check_enforces_columns_pill_length_and_test_list_checkmarks() -> None:
    m = _minimal_map()
    four_cols: dict[str, Any] = {
        "scenes": [
            {"type": "title", "say": ["Request flow."]},
            {
                "type": "groups",
                "cite": [
                    {"line": "app.py:1", "match": "parse_input"},
                    {"line": "app.py:2", "match": "route_call"},
                    {"line": "app.py:3", "match": "save_state"},
                    {"line": "app.py:4", "match": "check_gate"},
                ],
                "groups": [
                    {
                        "id": "g0",
                        "col": 0,
                        "title": "A",
                        "sub": "a",
                        "items": [{"id": "i0", "text": "parse_input"}],
                    },
                    {
                        "id": "g1",
                        "col": 1,
                        "title": "B",
                        "sub": "b",
                        "items": [{"id": "i1", "text": "route_call"}],
                    },
                    {
                        "id": "g2",
                        "col": 2,
                        "title": "C",
                        "sub": "c",
                        "items": [{"id": "i2", "text": "save_state"}],
                    },
                    {
                        "id": "g3",
                        "col": 3,
                        "title": "D",
                        "sub": "d",
                        "items": [{"id": "i3", "text": "check_gate"}],
                    },
                ],
                "say": ["Four columns overflow."],
                "cues": [],
            },
        ]
    }
    with pytest.raises(SystemExit, match="at most 3 columns"):
        verify_board(four_cols, m)

    long_pill = {
        "scenes": [
            {"type": "title", "say": ["Long pill."]},
            {
                "type": "groups",
                "cite": [{"line": "app.py:1", "match": "def parse_input():"}],
                "groups": [
                    {
                        "id": "g0",
                        "col": 0,
                        "title": "A",
                        "sub": "a",
                        "items": [
                            {
                                "id": "i0",
                                "text": "def parse_input_extremely_long_name",
                                "ground": "def parse_input",
                            }
                        ],
                    }
                ],
                "say": ["Too wide."],
                "cues": [],
            },
        ]
    }
    with pytest.raises(SystemExit, match="24 chars"):
        verify_board(long_pill, m)

    bullet_list = {
        "scenes": [
            {"type": "title", "say": ["Bullets."]},
            {
                "type": "list",
                "heading": "Key verification checks",
                "mark": "\u2022",
                "items": [{"id": "t0", "text": "test_parse_input", "cite": "test_app.py:1"}],
                "cite": [{"line": "app.py:1", "match": "parse_input"}],
                "say": ["Check bullet rejection."],
                "cues": [{"at": [0, 0.05], "do": "items"}],
            },
        ]
    }
    with pytest.raises(SystemExit, match="checkmarks"):
        verify_board(bullet_list, m)


def test_stripe_editorial_enables_system_view_diagrams_without_black_fills(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    m = _minimal_map()
    board: dict[str, Any] = {
        "scenes": [
            {"type": "title", "say": ["Parser routes calls cleanly."]},
            {
                "type": "groups",
                "heading": "Parser pipeline",
                "cite": [
                    {"line": "app.py:1", "match": "parse_input"},
                    {"line": "app.py:2", "match": "route_call"},
                    {"line": "app.py:3", "match": "save_state"},
                    {"line": "app.py:4", "match": "check_gate"},
                ],
                "groups": [
                    {
                        "id": "g0",
                        "col": 0,
                        "title": "Parser",
                        "sub": "Reads input",
                        "items": [{"id": "i0", "text": "parse_input"}],
                    },
                    {
                        "id": "g1",
                        "col": 1,
                        "title": "Router",
                        "sub": "Selects handler",
                        "items": [{"id": "i1", "text": "route_call"}],
                    },
                    {
                        "id": "g2",
                        "col": 2,
                        "title": "Storage",
                        "sub": "Persists state",
                        "items": [{"id": "i2", "text": "save_state"}],
                    },
                ],
                "say": ["The parser filters calls and writes state cleanly."],
                "cues": [
                    {
                        "at": "filters calls",
                        "do": "arrow",
                        "from": "g0",
                        "to": "g1",
                        "label": "parsed",
                    },
                    {
                        "at": "writes state",
                        "do": "arrow",
                        "from": "g1",
                        "to": "g2",
                        "label": "saved",
                    },
                ],
                "diagram": {
                    "heading": "Parser pipeline",
                    "parts": [
                        {"kind": "storage", "x": 300, "y": 445, "color": "blue", "at": 0.0},
                        {"kind": "flow", "path": "M420 500H780", "color": "gold", "at": 0.05},
                        {"kind": "chip", "x": 900, "y": 500, "color": "gold", "at": 0.05},
                        {"kind": "message", "x": 1150, "y": 350, "color": "blue", "at": 0.1},
                        {"kind": "filter", "x": 1150, "y": 640, "color": "gold", "at": 0.1},
                        {
                            "kind": "pack",
                            "x": 1520,
                            "y": 380,
                            "color": "blue",
                            "pack": 0.2,
                            "at": 0.1,
                        },
                        {
                            "kind": "gate",
                            "x": 1350,
                            "y": 520,
                            "color": "green",
                            "open": 0.2,
                            "at": 0.1,
                        },
                        {
                            "kind": "bars",
                            "x": 1460,
                            "y": 600,
                            "color": "green",
                            "widths": [90, 120],
                            "step": 28,
                            "height": 18,
                            "gap": 0.1,
                            "duration": 0.5,
                            "at": 0.1,
                        },
                        {"kind": "check", "x": 1680, "y": 640, "color": "green", "at": 0.1},
                    ],
                },
            },
        ]
    }
    facts = verify_board(board, m)
    explainer_render.render(
        board, m, facts, tmp_path, NoneBackend(), None, keys_only=True, look_name="stripe-editorial"
    )
    scene1 = board["scenes"][1]
    cut = float(scene1["start"])
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto((tmp_path / "player.html").as_uri())
        page.wait_for_function("window.ready === true")
        assert (
            page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(255, 255, 255)"
        )
        page.evaluate(f"seek({cut + 0.8})")
        info = page.evaluate(
            """() => {
                const s = document.querySelectorAll('.scene')[1];
                const fills = [...s.querySelectorAll('[fill]')].map(e => (e.getAttribute('fill') || '').toLowerCase());
                return {
                    text: s.textContent || '',
                    tokens: s.querySelectorAll('[data-sorting-token="1"]').length,
                    hasBlackFill: fills.includes('#000000'),
                    lint: window.lint || [],
                };
            }"""
        )
        assert "Parser pipeline" in info["text"]
        assert info["tokens"] >= 3
        assert info["hasBlackFill"] is False
        assert not any("leaves the frame" in w for w in info["lint"])

        # Scene cut shows no prolonged blank gap (>0.45s).
        blank_run = 0
        max_blank = 0
        for step in range(int(1.6 / 0.1) + 1):
            t = cut - 0.5 + step * 0.1
            vis = page.evaluate(
                f"seek({t}), [...document.querySelectorAll('.scene')].filter(s => (parseFloat(s.style.opacity)||0) > 0.05).length"
            )
            if vis == 0:
                blank_run += 1
                max_blank = max(max_blank, blank_run)
            else:
                blank_run = 0
        browser.close()
    assert max_blank * 0.1 <= 0.45, f"blank transition lasted {max_blank * 0.1:.2f}s"


def test_autolayout_clamps_wide_saleor_style_groups_inside_safe_frame(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    m = _minimal_map()
    board: dict[str, Any] = {
        "scenes": [
            {
                "type": "groups",
                "cite": [
                    {"line": "app.py:1", "match": "parse_input"},
                    {"line": "app.py:2", "match": "route_call"},
                    {"line": "app.py:3", "match": "save_state"},
                    {"line": "app.py:4", "match": "check_gate"},
                ],
                "groups": [
                    {
                        "id": "g0",
                        "col": 0,
                        "title": "Base Shipping",
                        "sub": "Untaxed shipping input",
                        "items": [{"id": "i0", "text": "undiscounted_base_shipping"}],
                    },
                    {
                        "id": "g1",
                        "col": 1,
                        "title": "Taxed Total Saved",
                        "sub": "Checkout completion total",
                        "items": [{"id": "i1", "text": "undiscounted_shipping_price"}],
                    },
                    {
                        "id": "g2",
                        "col": 2,
                        "title": "Plugin Total Fixed",
                        "sub": "Recalculate with plugins",
                        "items": [{"id": "i2", "text": "order.undiscounted_total"}],
                    },
                    {
                        "id": "g3",
                        "col": 3,
                        "title": "Checkout Test Totals",
                        "sub": "Gross and net assertions",
                        "items": [{"id": "i3", "text": "prices_entered_with_tax"}],
                    },
                ],
                "say": ["Wide four column layout must still stay inside safe frame."],
                "cues": [
                    {"at": [0, 0.2], "do": "arrow", "from": "g0", "to": "g1"},
                    {"at": [0, 0.4], "do": "arrow", "from": "g1", "to": "g2"},
                    {"at": [0, 0.6], "do": "arrow", "from": "g2", "to": "g3"},
                ],
            }
        ]
    }
    # Bypass check.py deliberately (replaying legacy saleor-20072 board into engine.js autoLayout).
    explainer_render.render(
        board, m, {"tests_added": 0, "verdicts": {}}, tmp_path, NoneBackend(), None, keys_only=True
    )
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto((tmp_path / "player.html").as_uri())
        page.wait_for_function("window.ready === true")
        bounds = page.evaluate(
            """() => {
                seek(1.5);
                const els = [...document.querySelectorAll('.grp, .pill:not(.fly)')];
                return {
                    minL: Math.min(...els.map(e => e.getBoundingClientRect().left)),
                    maxR: Math.max(...els.map(e => e.getBoundingClientRect().right)),
                    lint: window.lint || [],
                };
            }"""
        )
        browser.close()
    assert bounds["minL"] >= 24, bounds
    assert bounds["maxR"] <= 1896, bounds
    assert not any("leaves the frame" in w for w in bounds["lint"]), bounds["lint"]


def test_render_normalize_narration_targets_loudnorm_bounds(tmp_path: Path) -> None:
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg required")
    raw = tmp_path / "raw.wav"
    out = tmp_path / "norm.wav"
    # Quiet sine mimicking raw Kokoro (-26 LUFS).
    rate = 48_000
    t = np.linspace(0, 3.0, rate * 3, endpoint=False)
    samples = (np.sin(2 * np.pi * 220 * t) * 0.05 * 32767.0).astype("<i2")
    with wave.open(str(raw), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(samples.tobytes())
    explainer_render.normalize_narration(raw, out, 3.0)
    mp4 = tmp_path / "test.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=1920x1080:r=30:d=3",
            "-i",
            str(out),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-shortest",
            str(mp4),
        ],
        check=True,
    )
    report = check_video(mp4, allow_silent=False)
    lufs = float(report.metrics["audio"]["lufs"])
    tp = float(report.metrics["audio"]["true_peak_dbfs"])
    assert -19.0 <= lufs <= -13.0, report.as_dict()
    assert tp <= -1.0, report.as_dict()
    assert report.metrics["audio"]["clipped_samples"] == 0


def test_video_guard_rejects_silent_and_clipped_margin_videos(tmp_path: Path) -> None:
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg required")
    bad = tmp_path / "bad.mp4"
    # Full-bleed edge bar (0px left/right margin) + silent anullsrc audio.
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=white:s=1920x1080:r=30:d=3",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=mono",
            "-vf",
            "drawbox=x=0:y=200:w=1920:h=80:color=blue:t=fill",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-t",
            "3",
            str(bad),
        ],
        check=True,
    )
    res = subprocess.run(
        [sys.executable, str(CHECK_MOTION), "--json", str(bad)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 1
    payload = json.loads(res.stdout)
    failures = "\n".join(payload["videos"][0]["failures"])
    assert "edge clipping" in failures
    assert "digital silence" in failures or "bitrate" in failures
    assert "static stage ratio" in failures


def test_silent_explain_marks_check_passed_false_and_strict_rejects_waiver(tmp_path: Path) -> None:
    source, ref = load_fixture("shop", tmp_path / "store")
    res = run_explain(
        source,
        ref,
        lambda: 0.0,
        EligibilityPolicy(),
        tmp_path / "out",
        board_path=SHOP_BOARD,
        voice="none",
        local_infographic=True,
    )
    run = json.loads(res.run_json.read_text())
    assert run["check"]["passed"] is True
    assert run["check_passed"] is False
    assert run["silent_waived"] is False

    waived_out = tmp_path / "waived"
    waived = run_explain(
        source,
        ref,
        lambda: 0.0,
        EligibilityPolicy(),
        waived_out,
        board_path=SHOP_BOARD,
        voice="none",
        local_infographic=True,
        allow_silent_preview=True,
    )
    wrun = json.loads(waived.run_json.read_text())
    assert wrun["check_passed"] is True
    assert wrun["silent_waived"] is True
    proc = subprocess.run(
        [sys.executable, str(VERIFY_PROVENANCE), "--strict", str(waived.out_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    assert "silent_waived" in proc.stdout
