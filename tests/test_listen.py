"""Listening gate: a speech recognizer must hear every code name the narration says."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from xplico.explainer import listen
from xplico.explainer.listen import ListenError, find_engine
from xplico.explainer.voice import available

SHOP_BOARD = Path(__file__).resolve().parent / "data" / "boards" / "shop.json"


def test_no_engine_fails_with_install_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XPLICO_MUESLI_CLI", "/nonexistent/muesli-cli")
    monkeypatch.setattr(listen, "MUESLI_APP_CLI", Path("/nonexistent/app-cli"))
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setitem(sys.modules, "whisper", None)
    with pytest.raises(ListenError, match="Muesli") as error:
        find_engine("auto")
    assert "openai-whisper" in str(error.value)


@pytest.mark.needs_recognizer
def test_explain_then_listen_hears_every_code_name(tmp_path: Path) -> None:
    """E2E: a Kokoro video naming code passes the gate, which checks itself on planted controls.

    macOS say reads "S 2 E 3" as "season 2, episode 3", so only Kokoro can stand in here.
    """
    if not available("kokoro"):
        pytest.skip("needs the voice extra: uv sync --extra voice")
    try:
        find_engine("auto")
    except ListenError as error:
        pytest.skip(str(error))
    from xplico.cli import main

    board = json.loads(SHOP_BOARD.read_text())
    board["scenes"][-1]["say"].append(
        "Start review at `apply_discount` in cart.py, with the WELCOME10 code."
    )
    board_path = tmp_path / "board.json"
    board_path.write_text(json.dumps(board))
    from test_e2e_infographic import brief_without_infographic, render_brief_png

    seed = brief_without_infographic(tmp_path, board_path)
    drawn = render_brief_png(
        json.loads((seed / "infographic" / "brief.json").read_text()), tmp_path / "drawn.png"
    )
    out = tmp_path / "out"
    explain = ["explain", "--source", "fixture:shop", "--store", str(tmp_path / "store")]
    explain += ["--board", str(board_path), "--voice", "kokoro", "--out", str(out)]
    explain += ["--infographic", str(drawn)]
    assert main(explain) == 0
    (folder,) = [p for p in out.iterdir() if (p / "narration.wav").is_file()]

    assert main(["listen", str(folder)]) == 0

    report = json.loads((folder / "listening.json").read_text())
    assert report["passed"] is True
    assert report["engine"]["name"] in ("parakeet", "whisper") and report["engine"]["model"]
    assert report["calibration"]["passed"] is True
    assert (folder / "listening" / "control-good.wav").is_file()
    heard = {t["token"]: t for t in report["tokens"]}
    assert {"apply_discount", "cart.py", "WELCOME10"} <= set(heard)
    assert all(t["ok"] for t in heard.values())
