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
    assert "digital silence" in failures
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


def test_allow_silent_preview_does_not_waive_audio_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xplico.explainer.video_guard import VideoGuardReport

    source, ref = load_fixture("shop", tmp_path / "store")
    seen: list[bool] = []

    class FakeAudioBackend:
        name = "kokoro"
        has_audio = True

        def say(self, text: str, out: Path) -> float:
            del text, out
            return 0.1

    def fake_render(
        board: dict[str, Any],
        m: dict[str, Any],
        facts: dict[str, Any],
        out: Path,
        backend: Any,
        git_dir: str | None = None,
        keys_only: bool = False,
        evidence_dir: Path | str | None = None,
        look_name: str = "stripe-editorial",
        allow_silent: bool = False,
    ) -> explainer_render.Rendered:
        del board, m, facts, backend, git_dir, keys_only, evidence_dir, look_name
        seen.append(allow_silent)
        (out / "video.mp4").write_bytes(b"mp4")
        report = VideoGuardReport(
            str(out / "video.mp4"),
            "FAIL",
            ("digital silence",),
            {"audio": {"waived": allow_silent}},
            allow_silent=allow_silent,
        )
        return explainer_render.Rendered(3.0, 91, [], [], report)

    monkeypatch.setattr("xplico.pipeline.select_voice", lambda _name: FakeAudioBackend())
    monkeypatch.setattr(explainer_render, "render", fake_render)
    res = run_explain(
        source,
        ref,
        lambda: 0.0,
        EligibilityPolicy(),
        tmp_path / "out",
        board_path=SHOP_BOARD,
        voice="kokoro",
        local_infographic=True,
        allow_silent_preview=True,
    )
    run = json.loads(res.run_json.read_text())
    assert seen == [False]
    assert run["silent_waived"] is False
    assert run["check_passed"] is False


def test_render_does_not_auto_waive_silent_backend_in_video_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xplico.explainer.video_guard import VideoGuardReport

    seen: list[bool] = []
    m = _minimal_map()
    board: dict[str, Any] = {
        "scenes": [
            {
                "type": "title",
                "say": ["Hello."],
                "cite": [{"line": "app.py:1", "match": "parse_input"}],
            }
        ]
    }
    facts = verify_board(board, m)
    monkeypatch.setattr(explainer_render, "check_tools", lambda need_video=True: None)
    monkeypatch.setattr(explainer_render, "silence", lambda cursor, out: out.write_bytes(b"wav"))
    monkeypatch.setattr(
        explainer_render,
        "record",
        lambda board, out, narration, cursor, theme, keys_only=False: (
            (out / "video.mp4").write_bytes(b"mp4") and [] or []
        ),
    )
    monkeypatch.setattr(explainer_render, "verify_media", lambda video, narration, cursor: None)

    def fake_check_video(video: Path, *, allow_silent: bool = False) -> VideoGuardReport:
        seen.append(allow_silent)
        return VideoGuardReport(str(video), "FAIL", ("silent",), {}, allow_silent=allow_silent)

    monkeypatch.setattr(explainer_render, "check_video", fake_check_video)
    rendered = explainer_render.render(board, m, facts, tmp_path, NoneBackend(), keys_only=False)
    assert seen == [False]
    assert rendered.video_guard is not None
    assert rendered.video_guard.allow_silent is False


def test_normalize_narration_timeout_raises_render_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def raise_timeout(*_args: Any, **_kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=1.0)

    monkeypatch.setattr(subprocess, "run", raise_timeout)
    with pytest.raises(explainer_render.RenderError, match="loudnorm measurement stalled"):
        explainer_render.normalize_narration(tmp_path / "in.wav", tmp_path / "out.wav", 2.0)


@pytest.mark.parametrize("bad_col", [3.5, "1", True])
def test_check_rejects_non_integer_group_col(bad_col: Any) -> None:
    m = _minimal_map()
    board: dict[str, Any] = {
        "scenes": [
            {"type": "title", "say": ["Bad col."]},
            {
                "type": "groups",
                "cite": [{"line": "app.py:1", "match": "parse_input"}],
                "groups": [
                    {
                        "id": "g0",
                        "col": bad_col,
                        "title": "A",
                        "sub": "a",
                        "items": [{"id": "i0", "text": "parse_input"}],
                    }
                ],
                "say": ["Invalid column."],
                "cues": [],
            },
        ]
    }
    with pytest.raises(SystemExit, match="invalid col"):
        verify_board(board, m)


def test_check_rejects_four_explicit_x_columns_and_pytest_bullet_headings() -> None:
    m = _minimal_map()
    explicit_four: dict[str, Any] = {
        "scenes": [
            {"type": "title", "say": ["Explicit x."]},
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
                        "id": f"g{idx}",
                        "x": 100 + idx * 420,
                        "title": f"G{idx}",
                        "sub": "s",
                        "items": [{"id": f"i{idx}", "text": name}],
                    }
                    for idx, name in enumerate(
                        ("parse_input", "route_call", "save_state", "check_gate")
                    )
                ],
                "say": ["Too many columns."],
                "cues": [],
            },
        ]
    }
    with pytest.raises(SystemExit, match="explicit x positions"):
        verify_board(explicit_four, m)

    for heading in ("pytest results", "testing status"):
        board: dict[str, Any] = {
            "scenes": [
                {"type": "title", "say": ["Bullets."]},
                {
                    "type": "list",
                    "heading": heading,
                    "mark": "\u2022",
                    "items": [{"id": "t0", "text": "test_parse_input", "cite": "test_app.py:1"}],
                    "cite": [{"line": "app.py:1", "match": "parse_input"}],
                    "say": ["Check heading."],
                    "cues": [{"at": [0, 0.05], "do": "items"}],
                },
            ]
        }
        with pytest.raises(SystemExit, match="checkmarks"):
            verify_board(board, m)


def test_provenance_strict_runs_video_guard_without_probe_and_validates_warnings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib.util

    from xplico.explainer import video_guard

    spec = importlib.util.spec_from_file_location("verify_explainer_provenance", VERIFY_PROVENANCE)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    out = tmp_path / "run"
    out.mkdir()
    (out / "video.mp4").write_bytes(b"video")
    (out / "board.json").write_text(json.dumps({"scenes": []}), encoding="utf-8")
    (out / "page.html").write_text('<html data-look="stripe-editorial"></html>', encoding="utf-8")
    (out / "run.json").write_text(
        json.dumps(
            {
                "check_passed": True,
                "look": "stripe-editorial",
                "voice": "kokoro",
                "layout_warnings": "leaves the frame",
                "artifacts": {},
            }
        ),
        encoding="utf-8",
    )
    called: list[bool] = []

    def fake_guard(video: Path, *, allow_silent: bool = False) -> Any:
        called.append(allow_silent)
        return video_guard.VideoGuardReport(str(video), "FAIL", ("bad stream",), {}, allow_silent)

    monkeypatch.setattr(video_guard, "check_video", fake_guard)
    result = mod.verify_provenance(out, strict=True, duration_probe=lambda _p: None)
    assert called == [False]
    assert any("layout_warnings must be a list" in f for f in result.failures)
    assert any("video_guard: bad stream" in f for f in result.failures)


def test_poster_guard_checks_png_crc_per_slab_icons_dot_grid_and_anchors(tmp_path: Path) -> None:
    # Truncated PNG with valid signature must fail.
    bad_png = tmp_path / "truncated.png"
    bad_png.write_bytes(poster_guard.PNG_SIGNATURE + b"\x00" * 24)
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
    failures = poster_guard.validate_review_poster(_valid_brief_dict(), valid_html, bad_png)
    assert any("not a valid PNG" in f for f in failures), failures

    # Per-slab icon validation rejects [2, 0] even when total icon count equals slab count.
    uneven_html = (
        "<html><body><div data-graphic><svg>"
        '<defs><pattern id="dot-grid-pattern" width="24" height="24">'
        '<circle cx="12" cy="12" r="1.3"/></pattern></defs>'
        "<g data-slab><g data-icon></g><g data-icon></g></g>"
        "<g data-slab></g>"
        "</svg></div></body></html>"
    )
    uneven_failures = poster_guard.validate_review_html_source(uneven_html)
    assert any("per-slab counts: [2, 0]" in f for f in uneven_failures), uneven_failures

    # Unused dot-grid pattern and missing anchor dots fail DOM validation.
    dom_metrics: dict[str, Any] = {
        "wordCount": 6,
        "visibleText": "Route Request Flow Input Parser State Store",
        "textRects": [],
        "slabs": [
            {
                "id": "s1",
                "domId": "slab-s1",
                "icons": 1,
                "rect": {"x": 500, "y": 200, "w": 900, "h": 300},
            },
            {
                "id": "s2",
                "domId": "slab-s2",
                "icons": 1,
                "rect": {"x": 500, "y": 500, "w": 900, "h": 300},
            },
        ],
        "iconsTotal": 2,
        "graphicRect": {"x": 500, "y": 200, "w": 900, "h": 600},
        "dotGrid": {"hasPattern": True, "width": 24, "height": 24, "dotR": 1.3, "used": False},
        "bodyBg": "rgb(255, 255, 255)",
        "callouts": [
            {
                "index": 0,
                "text": "Input Parser",
                "words": 2,
                "target": "s1",
                "rect": {"x": 200, "y": 320, "w": 180, "h": 40},
            }
        ],
        "leaders": [
            {
                "dataFor": "s1",
                "dataLeader": "s1",
                "start": {"x": 380, "y": 340},
                "end": {"x": 500, "y": 340},
            }
        ],
        "anchors": [],
    }
    dom_failures = poster_guard.validate_review_dom_metrics(dom_metrics)
    assert any("dot-grid" in f for f in dom_failures), dom_failures
    assert any("circular anchor dot" in f for f in dom_failures), dom_failures


def test_video_guard_audio_codec_true_peak_and_transient_black_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xplico.explainer import video_guard

    # Non-AAC codec and missing/positive-inf true peak must fail closed; -inf stays allowed.
    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[Any]:
        if "ebur128=peak=true" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "", "  I: -16.0 LUFS\n")
        return subprocess.CompletedProcess(cmd, 0, b"\x01\x00" * 48000, b"")

    with monkeypatch.context() as mp:
        mp.setattr(subprocess, "run", fake_run)
        _metrics, afails = video_guard._measure_audio(
            tmp_path / "dummy.mp4",
            {"codec_name": "mp3", "sample_rate": "48000", "channels": 1, "bit_rate": "128000"},
        )
    assert any("audio codec 'mp3' != 'aac'" in f for f in afails), afails
    assert any("true peak measurement missing or invalid" in f for f in afails), afails

    def fake_run_neg_inf(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[Any]:
        if "ebur128=peak=true" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "", "  I: -16.0 LUFS\n  Peak: -inf dBFS\n")
        return subprocess.CompletedProcess(cmd, 0, b"\x01\x00" * 48000, b"")

    with monkeypatch.context() as mp:
        mp.setattr(subprocess, "run", fake_run_neg_inf)
        nmetrics, nfails = video_guard._measure_audio(
            tmp_path / "dummy.mp4",
            {"codec_name": "aac", "sample_rate": "48000", "channels": 1, "bit_rate": "128000"},
        )
    assert nmetrics["true_peak_dbfs"] == "-inf"
    assert not any("true peak" in f for f in nfails), nfails

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg required")
    transient = tmp_path / "transient-black.mp4"
    # Single solid-black frame at index 15 (t=0.5s), strictly between 1s ticks.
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
            "-vf",
            "drawbox=x=0:y=0:w=1920:h=1080:color=black:t=fill:enable='eq(n,15)'",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(transient),
        ],
        check=True,
    )
    report = check_video(transient, allow_silent=True)
    assert report.passed is False
    assert any("corrupt/all-black frame(s) detected" in f for f in report.failures), report.failures
    assert any("0.5" in f for f in report.failures), report.failures


def test_check_motion_fails_on_unreadable_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("check_motion", CHECK_MOTION)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    good = tmp_path / "render" / "video.mp4"
    good.parent.mkdir()
    good.write_bytes(b"mp4")

    def fake_walk(top: Path, onerror: Any = None, **_kwargs: Any) -> Any:
        if onerror is not None:
            onerror(PermissionError(13, "Permission denied", str(top / "locked")))
        yield str(good.parent), [], ["video.mp4"]

    monkeypatch.setattr(mod.os, "walk", fake_walk)
    videos, errors = mod.discover_videos_with_errors([tmp_path])
    assert videos == [good]
    assert len(errors) == 1
    assert "locked" in errors[0]

    monkeypatch.setattr(
        mod,
        "check_video",
        lambda path, allow_silent=False: type(
            "R",
            (),
            {
                "passed": True,
                "as_dict": lambda self: {"status": "PASS", "path": str(path), "failures": []},
            },
        )(),
    )
    assert mod.main(["--json", str(tmp_path)]) == 1


def test_check_artifact_style_skips_raster_guard_for_non_review_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib.util

    style_path = REPO / "scripts" / "check_artifact_style.py"
    spec = importlib.util.spec_from_file_location("check_artifact_style_guard_test", style_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    info_dir = tmp_path / "infographic"
    info_dir.mkdir()
    (info_dir / "brief.json").write_text(json.dumps({"mode": "panel"}), encoding="utf-8")
    (tmp_path / "infographic.png").write_bytes(b"png")
    called = False

    def fail_if_called(_png: Path) -> list[Any]:
        nonlocal called
        called = True
        return []

    monkeypatch.setattr(mod, "_raster_style_findings", fail_if_called)
    assert mod._style_findings(None, tmp_path) == []
    assert called is False


def test_video_guard_allows_calm_reading_hold_but_rejects_frozen_slideshow(
    tmp_path: Path,
) -> None:
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg required")
    calm = tmp_path / "calm-outro.mp4"
    # Animate a stage box for 3.3s, then hold calm for 6.7s (mirrors CI shop outro: ~66% / 6.1s).
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=white:s=1920x1080:r=30:d=10",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x240:r=30:d=10",
            "-filter_complex",
            "[0:v][1:v]overlay=x='if(lt(t,3.3),160+t*360,1348)':y=300",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(calm),
        ],
        check=True,
    )
    calm_report = check_video(calm, allow_silent=True)
    assert calm_report.passed is True, calm_report.as_dict()

    frozen = tmp_path / "frozen-slideshow.mp4"
    # Animate briefly for 1.5s, then freeze for 8.5s (~85% static, 8.5s continuous hold).
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=white:s=1920x1080:r=30:d=10",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x240:r=30:d=10",
            "-filter_complex",
            "[0:v][1:v]overlay=x='if(lt(t,1.5),160+t*700,1210)':y=300",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(frozen),
        ],
        check=True,
    )
    frozen_report = check_video(frozen, allow_silent=True)
    assert frozen_report.passed is False, frozen_report.as_dict()
    text = "\n".join(frozen_report.failures)
    assert "static stage ratio" in text
    assert "max continuous static hold" in text
