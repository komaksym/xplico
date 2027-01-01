"""App-level poster and video/audio truth guards."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from xplico.pipeline import ExplainCheckError, run_explain
from xplico.presentation import poster_guard, review_graphic
from xplico.presentation.infographic import BriefLine, InfographicBrief, Relation
from xplico.scenarios import load_fixture
from xplico.verification import EligibilityPolicy

REPO = Path(__file__).resolve().parent.parent
CHECK_MOTION = REPO / "scripts" / "check_motion.py"
VERIFY_PROVENANCE = REPO / "scripts" / "verify_explainer_provenance.py"
SHOP_BOARD = REPO / "tests" / "data" / "boards" / "shop.json"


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

    assert poster_guard.validate_review_html_source("") == ["infographic/review.html is empty"]
    one_node = {
        "mode": "review",
        "lines": [{"role": "headline", "text": "Too Few"}, {"role": "node", "text": "Only One"}],
    }
    assert any("2-6" in failure for failure in poster_guard.validate_review_brief(one_node))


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


def test_video_guard_rejects_silent_and_clipped_margin_videos(tmp_path: Path) -> None:
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg required")
    bad = tmp_path / "bad.mp4"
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
