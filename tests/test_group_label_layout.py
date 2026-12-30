"""System View groups keep arrow labels clear of cards and text in every look."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from xplico.explainer.check import verify_board
from xplico.explainer.render import render
from xplico.explainer.voice import NoneBackend

LINES = [
    "values = [1,,3]",
    "empty_value = 0",
    "return [1, 0, 3]",
    "return (1, 0, 3)",
    "qsa_paged_mqa_logits = score()",
    "cudaGridDependency()",
    "dtype: torch.dtype = dtype",
    "tests_pin = empty_value",
    "Custom host = spread update",
    "should_isolate = true",
    "Clear active state",
    "Restore effect = finally",
    "changed_line = 1",
]


def _sample() -> tuple[dict[str, Any], dict[str, Any]]:
    path = "src/shop.py"
    m: dict[str, Any] = {
        "pr": "acme/shop#12",
        "title": "Empty values become zero",
        "author": "ann",
        "base_sha": "1" * 40,
        "head_sha": "2" * 40,
        "files": [
            {
                "path": path,
                "kind": "code",
                "status": "modified",
                "added": len(LINES),
                "removed": 0,
                "hunks": [
                    {
                        "old_start": 1,
                        "new_start": 1,
                        "lines": [
                            {"op": "+", "new": i + 1, "old": None, "text": text}
                            for i, text in enumerate(LINES)
                        ],
                    }
                ],
            },
            {
                "path": "tests/test_shop.py",
                "kind": "test",
                "status": "modified",
                "added": 1,
                "removed": 0,
                "hunks": [
                    {
                        "old_start": 1,
                        "new_start": 1,
                        "lines": [
                            {"op": "+", "new": 1, "old": None, "text": "def test_empty_value():"}
                        ],
                    }
                ],
            },
        ],
        "symbols": [],
        "edges": [],
        "tour": [],
        "brief": {
            "files": [
                {"path": path, "kind": "code", "added": len(LINES), "removed": 0},
                {"path": "tests/test_shop.py", "kind": "test", "added": 1, "removed": 0},
            ],
            "checks": [],
            "look_first": [],
            "mismatches": [],
        },
    }
    sparse = {
        "type": "groups",
        "groups": [
            {
                "id": "input",
                "col": 0,
                "row": True,
                "title": "Request",
                "sub": "Ids with an empty slot",
                "tone": "context",
                "items": [{"id": "req", "text": "1,,3", "line": f"{path}:1"}],
            },
            {
                "id": "field",
                "col": 1,
                "row": True,
                "title": "Field",
                "sub": "Maps empty to empty_value",
                "tone": "change",
                "items": [{"id": "ev", "text": "empty_value", "line": f"{path}:2"}],
            },
            {
                "id": "out",
                "col": 2,
                "row": True,
                "title": "Result",
                "sub": "ZeroList returns zero",
                "tone": "proof",
                "items": [
                    {"id": "list", "text": "[1, 0, 3]", "line": f"{path}:3"},
                    {"id": "tuple", "text": "(1, 0, 3)", "line": f"{path}:4"},
                ],
            },
        ],
        "cite": [
            {"line": f"{path}:1", "match": "values = [1,,3]"},
            {"line": f"{path}:2", "match": "empty_value = 0"},
            {"line": f"{path}:3", "match": "return [1, 0, 3]"},
            {"line": f"{path}:4", "match": "return (1, 0, 3)"},
        ],
        "say": ["An empty item becomes zero."],
        "cues": [
            {"at": [0, 0.15], "do": "show", "ids": ["req", "ev", "list", "tuple"]},
            {
                "at": [0, 0.45],
                "do": "arrow",
                "from": "input",
                "to": "field",
                "label": "1,,3",
                "tone": "change",
            },
            {
                "at": [0, 0.55],
                "do": "arrow",
                "from": "field",
                "to": "out",
                "label": "empty_value",
                "tone": "proof",
            },
        ],
    }
    dense = {
        "type": "groups",
        "groups": [
            {
                "id": "g_amd",
                "col": 0,
                "title": "AMD QSA",
                "sub": "FlyDSL prefill scoring",
                "tone": "part",
                "items": [
                    {
                        "id": "d1",
                        "text": "qsa_paged_mqa_logits",
                        "tone": "change",
                        "line": f"{path}:5",
                    },
                    {"id": "d2", "text": "cudaGridDependency", "tone": "part", "line": f"{path}:6"},
                ],
            },
            {
                "id": "g_gdn",
                "col": 1,
                "title": "GDN decode",
                "sub": "PDL, prefetch, and split-V",
                "tone": "change",
                "items": [
                    {
                        "id": "k1",
                        "text": "cudaGridDependency",
                        "tone": "change",
                        "line": f"{path}:6",
                    }
                ],
            },
            {
                "id": "g_mamba",
                "col": 2,
                "title": "Mamba plumbing",
                "sub": "Conv, checkpoint, and gather",
                "tone": "part",
                "items": [
                    {"id": "p1", "text": "dtype: torch.dtype", "tone": "part", "line": f"{path}:7"}
                ],
            },
        ],
        "cite": [
            {"line": f"{path}:5", "match": "qsa_paged_mqa_logits = score()"},
            {"line": f"{path}:6", "match": "cudaGridDependency()"},
            {"line": f"{path}:7", "match": "dtype: torch.dtype = dtype"},
        ],
        "say": ["Kernels cover decode and Mamba state."],
        "cues": [
            {
                "at": [0, 0.45],
                "do": "arrow",
                "from": "g_amd",
                "to": "g_gdn",
                "label": "kernel coverage",
            },
            {
                "at": [0, 0.55],
                "do": "arrow",
                "from": "g_gdn",
                "to": "g_mamba",
                "label": "state plumbing",
            },
        ],
    }
    svelte = {
        "type": "groups",
        "groups": [
            {
                "id": "after-spread",
                "title": "Spread update",
                "sub": "Custom hosts set attributes",
                "tone": "context",
                "col": 0,
                "items": [{"id": "host", "text": "Custom host", "line": f"{path}:9"}],
            },
            {
                "id": "after-clear",
                "title": "Isolate setters",
                "sub": "Clear active reaction and effect",
                "tone": "change",
                "col": 1,
                "items": [
                    {"id": "isolate", "text": "should_isolate", "line": f"{path}:10"},
                    {"id": "clear", "text": "Clear active state", "line": f"{path}:11"},
                ],
            },
            {
                "id": "after-restore",
                "title": "Restore context",
                "sub": "Finally block returns old state",
                "tone": "proof",
                "col": 2,
                "items": [{"id": "restore", "text": "Restore effect", "line": f"{path}:12"}],
            },
        ],
        "cite": [
            {"line": f"{path}:9", "match": "Custom host = spread update"},
            {"line": f"{path}:10", "match": "should_isolate = true"},
            {"line": f"{path}:11", "match": "Clear active state"},
            {"line": f"{path}:12", "match": "Restore effect = finally"},
        ],
        "say": ["Spread updates isolate setters and restore the old context."],
        "cues": [
            {
                "at": [0, 0.35],
                "do": "arrow",
                "from": "after-spread",
                "to": "after-clear",
                "label": "Custom host",
                "tone": "change",
            },
            {
                "at": [0, 0.55],
                "do": "arrow",
                "from": "after-clear",
                "to": "after-restore",
                "label": "Restore in finally",
                "tone": "proof",
            },
        ],
    }
    listing = {
        "type": "list",
        "heading": "What the new tests pin",
        "items": [{"id": "t1", "text": "empty_value", "cite": f"{path}:8"}],
        "cite": [{"line": f"{path}:8", "match": "tests_pin = empty_value"}],
        "say": ["The tests pin empty values."],
        "cues": [{"at": [0, 0.2], "do": "items", "step": 0.2}],
    }
    listing_big = {
        "type": "list",
        "heading": "Ignored heading",
        "big": "{tests_added}",
        "label": "changed lines",
        "items": [{"id": "t2", "text": "changed_line", "cite": f"{path}:13"}],
        "cite": [{"line": f"{path}:13", "match": "changed_line = 1"}],
        "say": ["The change adds lines."],
        "cues": [{"at": [0, 0.2], "do": "items", "step": 0.2}],
    }
    board = {
        "title": "Empty values become zero",
        "review_question": "Does an empty item become zero?",
        "scenes": [
            {
                "type": "title",
                "kicker": "acme/shop #12",
                "title": "Empty values become zero",
                "say": ["Empty values become zero."],
                "cues": [],
            },
            sparse,
            dense,
            svelte,
            listing,
            listing_big,
        ],
    }
    return m, board


OVERLAP_JS = """() => {
  const opacity = el => {
    let value = 1;
    for (let a = el; a && a !== document.body; a = a.parentElement) {
      const cs = getComputedStyle(a);
      if (cs.display === 'none' || cs.visibility === 'hidden') return 0;
      value *= parseFloat(cs.opacity) || 0;
    }
    return value;
  };
  const rect = el => {
    const r = el.getBoundingClientRect();
    return {left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height};
  };
  const hit = (a, b) => {
    const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left);
    const oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
    return ox > 1 && oy > 1;
  };
  const labels = [...document.querySelectorAll('.galabel')].filter(e => opacity(e) > 0.05).map(e => ({el: e, r: rect(e), text: e.textContent}));
  const cards = [...document.querySelectorAll('.grp, .pill:not(.fly)')].filter(e => opacity(e) > 0.05).map(e => ({r: rect(e), cls: e.className, text: e.textContent.trim().slice(0, 40)}));
  const texts = [...document.querySelectorAll('.grp .gt, .grp .gs, .pill .pt')].filter(e => opacity(e) > 0.05).map(e => ({r: rect(e), text: e.textContent.trim().slice(0, 40)}));
  const hits = [];
  const out = [];
  for (let i = 0; i < labels.length; i++) {
    const a = labels[i];
    if (a.r.left < 29 || a.r.right > 1920 - 29 || a.r.top < 95 || a.r.bottom > 863) {
      out.push({label: a.text, box: a.r});
    }
    for (const c of cards) if (hit(a.r, c.r)) hits.push({label: a.text, card: c.text});
    for (const c of texts) if (hit(a.r, c.r)) hits.push({label: a.text, text: c.text});
    for (let j = i + 1; j < labels.length; j++) if (hit(a.r, labels[j].r)) hits.push({label: a.text, otherLabel: labels[j].text});
  }
  const groups = [...document.querySelectorAll('.grp')].filter(e => opacity(e) > 0.05).map(e => ({...rect(e), left: parseFloat(e.style.left), right: parseFloat(e.style.left) + parseFloat(e.style.width)}));
  const pills = [...document.querySelectorAll('.pill:not(.fly)')].filter(e => opacity(e) > 0.05).map(e => rect(e));
  return {
    labels: labels.map(l => ({text: l.text, ...l.r})),
    hits, outside: out, groups, pills,
    key: Object.fromEntries(window.XPLICO_KEY.map(([k, v]) => [k.toLowerCase(), v])),
  };
}"""


def _scene_times(page: Any, index: int) -> list[float]:
    scene = page.evaluate("i => window.BOARD.scenes[i]", index)
    start, end = float(scene["start"]), float(scene["end"])
    times = {start + 0.05, start + 0.2, start + 0.35}
    for cue in scene.get("cues", []):
        if isinstance(cue.get("t"), (int, float)):
            t = float(cue["t"])
            times.update({t, t + 0.15, t + 0.32, t + 0.55, t + 0.8})
    times.add((start + end) / 2)
    times.add(end - 0.45)
    return sorted(t for t in times if start <= t <= end)


@pytest.mark.parametrize("look", ["stripe-editorial", "dark", "sorting"])
def test_arrow_labels_clear_cards_text_and_each_other_in_every_look(
    tmp_path: Path, look: str
) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    m, board = _sample()
    facts = verify_board(board, m)
    out = tmp_path / look
    render(board, m, facts, out, NoneBackend(), None, keys_only=True, look_name=look)

    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((out / "player.html").as_uri())
        page.wait_for_function("window.ready === true", timeout=20000)
        page.evaluate("() => document.fonts.ready")
        assert errors == []

        key = None
        for index in (1, 2, 3):
            times = _scene_times(page, index)
            for t in times:
                page.evaluate("t => seek(t)", t)
                state = page.evaluate(OVERLAP_JS)
                key = state["key"]
                assert state["hits"] == [], (look, index, t, state["hits"])
                assert state["outside"] == [], (look, index, t, state["outside"])
        assert key is not None

        # Sparse webargs-like scene: centered, with real room on both sides of each label.
        page.evaluate("t => seek(t)", page.evaluate("() => window.BOARD.scenes[1].end - 0.45"))
        sparse = page.evaluate(OVERLAP_JS)
        assert sparse["groups"], look
        center = (
            min(g["left"] for g in sparse["groups"]) + max(g["right"] for g in sparse["groups"])
        ) / 2
        assert center == pytest.approx(960, abs=3), (look, center)
        assert len(sparse["labels"]) == 2
        groups = sorted(sparse["groups"], key=lambda g: g["left"])
        first_label, second_label = sorted(sparse["labels"], key=lambda item: item["left"])
        assert first_label["left"] - groups[0]["right"] >= 8, (look, first_label, groups[0])
        assert groups[1]["left"] - first_label["right"] >= 8, (look, first_label, groups[1])
        assert second_label["left"] - groups[1]["right"] >= 8, (look, second_label, groups[1])
        assert groups[2]["left"] - second_label["right"] >= 8, (look, second_label, groups[2])

        # Semantic tones color groups/pills and arrow labels from the shared key.
        colors = page.evaluate("""() => {
          const style = id => getComputedStyle(document.querySelector(`#scale .pill[data-id="${id}"]`));
          const lab = text => [...document.querySelectorAll('.galabel')]
            .find(e => e.textContent === text);
          return {
            req: style('req').borderColor,
            ev: style('ev').borderColor,
            list: style('list').borderColor,
            tuple: style('tuple').borderColor,
            l1: getComputedStyle(lab('1,,3')).color,
            l2: getComputedStyle(lab('empty_value')).color,
            fieldGroup: getComputedStyle(document.querySelector('.grp[data-id="field"]')).borderColor,
            sortStrokes: [...document.querySelectorAll('.sort-layer .sort-node [stroke]')]
              .map(el => (el.getAttribute('stroke') || '').toLowerCase()),
          };
        }""")

        def rgb(hex_: str) -> str:
            return "rgb({}, {}, {})".format(*(int(hex_[i : i + 2], 16) for i in (1, 3, 5)))

        assert colors["req"] == rgb(key["context"])
        assert colors["ev"] == rgb(key["change"])
        assert colors["list"] == colors["tuple"] == rgb(key["proof"])
        assert colors["l1"] == rgb(key["change"])
        assert colors["l2"] == rgb(key["proof"])
        assert len({colors["req"], colors["ev"], colors["list"]}) == 3, (look, colors)
        if look == "dark":
            assert colors["fieldGroup"] == "rgba(0, 0, 0, 0)", (look, colors)
            assert key["change"].lower() in colors["sortStrokes"], (look, key["change"], colors)

        # A documented heading-only list scene shows its heading, never "undefined";
        # legacy big/label still takes precedence when both are present.
        page.evaluate("t => seek(t)", page.evaluate("() => window.BOARD.scenes[4].end - 0.45"))
        list_text = page.locator(".scene").nth(4).inner_text()
        assert "What the new tests pin" in list_text
        assert "undefined" not in list_text
        page.evaluate("t => seek(t)", page.evaluate("() => window.BOARD.scenes[5].end - 0.45"))
        big_text = page.locator(".scene").nth(5).inner_text()
        assert "changed lines" in big_text
        assert "Ignored heading" not in big_text
        assert "undefined" not in big_text
        assert page.locator(".scene").nth(5).locator(".list .big").inner_text() == "1"
        browser.close()


def test_svelte_custom_host_and_restore_labels_clear_long_subtitles(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    m, board = _sample()
    facts = verify_board(board, m)
    out = tmp_path / "svelte-real"
    render(board, m, facts, out, NoneBackend(), None, keys_only=True, look_name="stripe-editorial")
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto((out / "player.html").as_uri())
        page.wait_for_function("window.ready === true", timeout=20000)
        page.evaluate("() => document.fonts.ready")
        page.evaluate("t => seek(t)", page.evaluate("() => window.BOARD.scenes[3].end - 0.45"))
        arrow_labels = page.evaluate(
            "() => [...document.querySelectorAll('.scene')[3].querySelectorAll('.oalabel')]"
            ".filter(e => parseFloat(e.getAttribute('opacity') || getComputedStyle(e).opacity) > 0.05)"
            ".map(e => e.textContent.trim())"
        )
        assert arrow_labels == ["Custom host", "Restore in finally"]
        has_svg_ops = page.evaluate(
            "() => document.querySelectorAll('.scene')[3].querySelectorAll('[data-sorting-token]').length > 0"
        )
        assert has_svg_ops, "stripe-editorial System View scene must render animated SVG operations"
        state = page.evaluate(OVERLAP_JS)
        assert state["hits"] == []
        assert state["outside"] == []
        browser.close()


def test_operations_arrow_labels_clear_node_headings_and_moving_orbs(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    m, base = _sample()
    path = "src/shop.py"
    zod_scene = {
        "type": "groups",
        "heading": "Tuple catch lowers cleanly",
        "groups": [
            {
                "id": "g_tuple",
                "col": 0,
                "title": "Tuple and catch",
                "sub": "entry",
                "tone": "context",
                "items": [{"id": "i1", "text": "empty_value", "line": f"{path}:2"}],
            },
            {
                "id": "g_inner",
                "col": 1,
                "title": "Inner IIFEs",
                "sub": "upper",
                "tone": "change",
                "items": [{"id": "i2", "text": "return [1, 0, 3]", "line": f"{path}:3"}],
            },
            {
                "id": "g_fall",
                "col": 1,
                "title": "Fallback path",
                "sub": "lower",
                "tone": "part",
                "items": [{"id": "i3", "text": "return (1, 0, 3)", "line": f"{path}:4"}],
            },
            {
                "id": "g_out",
                "col": 2,
                "title": "Direct return",
                "sub": "exit",
                "tone": "proof",
                "items": [{"id": "i4", "text": "tests_pin", "line": f"{path}:8"}],
            },
        ],
        "cite": [
            {"line": f"{path}:2", "match": "empty_value = 0"},
            {"line": f"{path}:3", "match": "return [1, 0, 3]"},
            {"line": f"{path}:4", "match": "return (1, 0, 3)"},
            {"line": f"{path}:8", "match": "tests_pin = empty_value"},
        ],
        "say": ["Tuple and catch replaces inner IIFEs and routes other outcomes."],
        "cues": [
            {
                "at": [0, 0.25],
                "do": "arrow",
                "from": "g_tuple",
                "to": "g_inner",
                "label": "replaces inner IIFEs",
                "tone": "change",
            },
            {
                "at": [0, 0.35],
                "do": "arrow",
                "from": "g_tuple",
                "to": "g_fall",
                "label": "fallback branch",
                "tone": "part",
            },
            {
                "at": [0, 0.55],
                "do": "arrow",
                "from": "g_inner",
                "to": "g_out",
                "label": "other outcomes",
                "tone": "proof",
            },
            {
                "at": [0, 0.65],
                "do": "arrow",
                "from": "g_fall",
                "to": "g_out",
                "label": "other outcomes",
                "tone": "proof",
            },
        ],
    }
    straight_scene = {
        "type": "groups",
        "groups": [
            {
                "id": "s_a",
                "col": 0,
                "title": "Outcome switch",
                "sub": "entry",
                "tone": "context",
                "items": [{"id": "si1", "text": "empty_value", "line": f"{path}:2"}],
            },
            {
                "id": "s_b",
                "col": 1,
                "title": "Other handler",
                "sub": "middle",
                "tone": "change",
                "items": [{"id": "si2", "text": "return [1, 0, 3]", "line": f"{path}:3"}],
            },
            {
                "id": "s_c",
                "col": 2,
                "title": "Final state",
                "sub": "exit",
                "tone": "proof",
                "items": [{"id": "si3", "text": "tests_pin", "line": f"{path}:8"}],
            },
        ],
        "cite": [
            {"line": f"{path}:2", "match": "empty_value = 0"},
            {"line": f"{path}:3", "match": "return [1, 0, 3]"},
            {"line": f"{path}:8", "match": "tests_pin = empty_value"},
        ],
        "say": ["Other outcomes pass across the middle handler."],
        "cues": [
            {
                "at": [0, 0.25],
                "do": "arrow",
                "from": "s_a",
                "to": "s_b",
                "label": "other outcomes",
                "tone": "change",
            },
            {
                "at": [0, 0.5],
                "do": "arrow",
                "from": "s_b",
                "to": "s_c",
                "label": "replaces inner IIFEs",
                "tone": "proof",
            },
        ],
    }
    board = {
        "title": base["title"],
        "scenes": [base["scenes"][0], zod_scene, straight_scene],
    }
    facts = verify_board(board, m)
    out = tmp_path / "ops-labels"
    render(board, m, facts, out, NoneBackend(), None, keys_only=True, look_name="stripe-editorial")

    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto((out / "player.html").as_uri())
        page.wait_for_function("window.ready === true", timeout=20000)
        page.evaluate("() => document.fonts.ready")
        for idx in (1, 2):
            scene = page.evaluate("i => window.BOARD.scenes[i]", idx)
            start, end = float(scene["start"]), float(scene["end"])
            samples = [start + (end - start) * f for f in (0.45, 0.55, 0.65, 0.75, 0.85, 0.92)]
            for t in samples:
                page.evaluate("t => seek(t)", t)
                hits = page.evaluate(
                    """i => {
                      const sc = document.querySelectorAll('.scene')[i];
                      const rect = el => {
                        const r = el.getBoundingClientRect();
                        return {left:r.left, top:r.top, right:r.right, bottom:r.bottom};
                      };
                      const hit = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1
                        && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
                      const arrowLabels = [...sc.querySelectorAll('.oalabel')]
                        .filter(e => parseFloat(e.getAttribute('opacity') || 0) > 0.05)
                        .map(e => ({text: e.textContent, r: rect(e)}));
                      const nodeLabels = [...sc.querySelectorAll('.oplabel')]
                        .map(e => ({text: e.textContent, r: rect(e)}));
                      const orbs = [...sc.querySelectorAll('[data-sorting-token]')]
                        .filter(e => parseFloat(e.getAttribute('opacity') || 0) > 0.05)
                        .map(e => ({r: rect(e)}));
                      const bad = [];
                      for (const a of arrowLabels) {
                        for (const n of nodeLabels) {
                          if (hit(a.r, n.r)) bad.push({type:'heading', a:a.text, n:n.text, ar:a.r, nr:n.r});
                        }
                        for (const o of orbs) {
                          if (hit(a.r, o.r)) bad.push({type:'orb', a:a.text, ar:a.r, or:o.r});
                        }
                      }
                      return bad;
                    }""",
                    idx,
                )
                assert hits == [], (idx, t, hits)
        browser.close()


def test_groups_horizontal_arrow_arcs_around_middle_column(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    m, base = _sample()
    path = "src/shop.py"
    skip_scene = {
        "type": "groups",
        "groups": [
            {
                "id": "g_post",
                "col": 0,
                "title": "Post handler",
                "sub": "Receives retry path",
                "tone": "context",
                "items": [{"id": "gp1", "text": "empty_value", "line": f"{path}:2"}],
            },
            {
                "id": "g_disc",
                "col": 1,
                "title": "Disconnect state",
                "sub": "Middle column blocker",
                "tone": "problem",
                "items": [
                    {"id": "gd1", "text": "return [1, 0, 3]", "line": f"{path}:3"},
                    {"id": "gd2", "text": "return (1, 0, 3)", "line": f"{path}:4"},
                ],
            },
            {
                "id": "g_guard",
                "col": 2,
                "title": "Guard check",
                "sub": "Routes back to post",
                "tone": "change",
                "items": [{"id": "gg1", "text": "should_isolate", "line": f"{path}:10"}],
            },
        ],
        "cite": [
            {"line": f"{path}:2", "match": "empty_value = 0"},
            {"line": f"{path}:3", "match": "return [1, 0, 3]"},
            {"line": f"{path}:4", "match": "return (1, 0, 3)"},
            {"line": f"{path}:10", "match": "should_isolate = true"},
        ],
        "say": ["Guard bypasses disconnect to post."],
        "cues": [
            {
                "at": [0, 0.3],
                "do": "arrow",
                "from": "g_guard",
                "to": "g_post",
                "label": "bypass disconnect",
                "tone": "change",
            }
        ],
    }
    board = {"title": base["title"], "scenes": [base["scenes"][0], skip_scene]}
    facts = verify_board(board, m)
    out = tmp_path / "groups-detour"
    render(board, m, facts, out, NoneBackend(), None, keys_only=True, look_name="stripe-editorial")

    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto((out / "player.html").as_uri())
        page.wait_for_function("window.ready === true", timeout=20000)
        page.evaluate("() => document.fonts.ready")
        page.evaluate("t => seek(t)", page.evaluate("() => window.BOARD.scenes[1].end - 0.45"))
        result = page.evaluate(
            """() => {
              const disc = document.querySelector('.grp[data-id="g_disc"]').getBoundingClientRect();
              const shaft = document.querySelector('.garrow[data-from="g_guard"][data-to="g_post"] path.shaft');
              const len = shaft.getTotalLength();
              const inside = [];
              for (let i = 0; i <= 40; i++) {
                const p = shaft.getPointAtLength(len * i / 40);
                if (p.x > disc.left - 2 && p.x < disc.right + 2 && p.y > disc.top - 2 && p.y < disc.bottom + 2) {
                  inside.push({x: p.x, y: p.y});
                }
              }
              return {disc: {l:disc.left, r:disc.right, t:disc.top, b:disc.bottom}, inside};
            }"""
        )
        assert result["inside"] == [], result
        state = page.evaluate(OVERLAP_JS)
        assert state["hits"] == [], state["hits"]
        assert state["outside"] == [], state["outside"]
        browser.close()


def test_groups_horizontal_arrow_arcs_above_when_below_is_full(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    m, base = _sample()
    path = "src/shop.py"
    tall_items = [
        {"id": f"td{i}", "text": "return [1, 0, 3]", "line": f"{path}:3"} for i in range(7)
    ]
    skip_scene = {
        "type": "groups",
        "groups": [
            {
                "id": "g_post",
                "col": 0,
                "title": "Post handler",
                "sub": "Receives retry path",
                "tone": "context",
                "items": [{"id": "gp1", "text": "empty_value", "line": f"{path}:2"}],
            },
            {
                "id": "g_disc",
                "col": 1,
                "title": "Disconnect state",
                "sub": "Tall middle blocker",
                "tone": "problem",
                "items": tall_items,
            },
            {
                "id": "g_guard",
                "col": 2,
                "title": "Guard check",
                "sub": "Routes back to post",
                "tone": "change",
                "items": [{"id": "gg1", "text": "should_isolate", "line": f"{path}:10"}],
            },
        ],
        "cite": [
            {"line": f"{path}:2", "match": "empty_value = 0"},
            {"line": f"{path}:3", "match": "return [1, 0, 3]"},
            {"line": f"{path}:10", "match": "should_isolate = true"},
        ],
        "say": ["Guard bypasses tall disconnect above."],
        "cues": [
            {
                "at": [0, 0.3],
                "do": "arrow",
                "from": "g_guard",
                "to": "g_post",
                "label": "bypass above",
                "tone": "change",
            }
        ],
    }
    board = {"title": base["title"], "scenes": [base["scenes"][0], skip_scene]}
    facts = verify_board(board, m)
    out = tmp_path / "groups-detour-above"
    render(board, m, facts, out, NoneBackend(), None, keys_only=True, look_name="stripe-editorial")

    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto((out / "player.html").as_uri())
        page.wait_for_function("window.ready === true", timeout=20000)
        page.evaluate("() => document.fonts.ready")
        page.evaluate("t => seek(t)", page.evaluate("() => window.BOARD.scenes[1].end - 0.45"))
        result = page.evaluate(
            """() => {
              const disc = document.querySelector('.grp[data-id="g_disc"]').getBoundingClientRect();
              const arrow = document.querySelector('.garrow[data-from="g_guard"][data-to="g_post"]');
              const shaft = arrow.querySelector('path.shaft');
              const len = shaft.getTotalLength();
              const inside = [];
              for (let i = 0; i <= 40; i++) {
                const p = shaft.getPointAtLength(len * i / 40);
                if (p.x > disc.left - 2 && p.x < disc.right + 2 && p.y > disc.top - 2 && p.y < disc.bottom + 2) {
                  inside.push({x: p.x, y: p.y});
                }
              }
              return {detour: arrow.dataset.detour, inside};
            }"""
        )
        assert result["detour"] == "above", result
        assert result["inside"] == [], result
        state = page.evaluate(OVERLAP_JS)
        assert state["hits"] == [], state["hits"]
        assert state["outside"] == [], state["outside"]
        browser.close()


def test_short_labels_preserves_code_identifiers_in_list_scenes(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    m, base = _sample()
    path = "src/shop.py"
    code_items = [
        "test_unit1693",
        "escape_path",
        "std::fs::read",
        "fn parse_it(x)",
        "def run_job",
        "func do_it",
        "struct Raw_Item",
        "class My_Node",
        "obj.foo_bar",
        "a -> b",
        "x => y",
        "run()",
    ]
    extra_items = [*code_items, "test_handles empty case"]
    hunk_lines = m["files"][0]["hunks"][0]["lines"]
    start_line = len(hunk_lines) + 1
    for offset, text in enumerate(extra_items):
        hunk_lines.append({"op": "+", "new": start_line + offset, "old": None, "text": text})
    m["files"][0]["added"] = len(hunk_lines)
    m["brief"]["files"][0]["added"] = len(hunk_lines)
    list_scene = {
        "type": "list",
        "heading": "Symbols and prose",
        "items": [
            {"id": f"c{i}", "text": text, "cite": f"{path}:{start_line + i}"}
            for i, text in enumerate(extra_items)
        ],
        "cite": [{"line": f"{path}:2", "match": "empty_value = 0"}],
        "say": ["Code names stay intact."],
        "cues": [{"at": [0, 0.1], "do": "items", "step": 0.05}],
    }
    board = {"title": base["title"], "scenes": [base["scenes"][0], base["scenes"][3], list_scene]}
    facts = verify_board(board, m)
    out = tmp_path / "short-labels"
    render(board, m, facts, out, NoneBackend(), None, keys_only=True, look_name="stripe-editorial")

    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto((out / "player.html").as_uri())
        page.wait_for_function("window.ready === true", timeout=20000)
        page.evaluate("() => document.fonts.ready")
        page.evaluate("t => seek(t)", page.evaluate("() => window.BOARD.scenes[2].end - 0.45"))
        rendered = page.evaluate(
            "() => [...document.querySelectorAll('.scene')[2].querySelectorAll('.item > span:nth-child(2)')]"
            ".map(el => el.textContent.trim())"
        )
        for ident in code_items:
            assert ident in rendered, (ident, rendered)
        assert "handles empty case" in rendered, rendered
        assert "test_handles empty case" not in rendered, rendered
        browser.close()


def _append_map_lines(m: dict[str, Any], texts: list[str]) -> dict[str, str]:
    path = "src/shop.py"
    hunk_lines = m["files"][0]["hunks"][0]["lines"]
    start = len(hunk_lines) + 1
    for offset, text in enumerate(texts):
        hunk_lines.append({"op": "+", "new": start + offset, "old": None, "text": text})
    m["files"][0]["added"] = len(hunk_lines)
    m["brief"]["files"][0]["added"] = len(hunk_lines)
    return {text: f"{path}:{start + offset}" for offset, text in enumerate(texts)}


def _detour_label_scene(refs: dict[str, str]) -> dict[str, Any]:
    return {
        "type": "groups",
        "groups": [
            {
                "id": "g_post",
                "col": 0,
                "title": "Post drain state",
                "sub": "waits for sendbuf to empty before DISCONNECT",
                "tone": "change",
                "items": [
                    {
                        "id": "s_post",
                        "text": "MQTT_POST_DRAIN",
                        "line": refs["MQTT_POST_DRAIN"],
                    },
                    {"id": "s_wait", "text": "curlx_dyn_len", "line": refs["curlx_dyn_len"]},
                ],
            },
            {
                "id": "g_disc",
                "col": 1,
                "title": "Disconnect drain",
                "sub": "marks done only when queue empties",
                "tone": "proof",
                "items": [
                    {
                        "id": "s_disc",
                        "text": "MQTT_DISCONNECT_DRAIN",
                        "line": refs["MQTT_DISCONNECT_DRAIN"],
                    },
                    {"id": "s_done", "text": "*done = TRUE;", "line": refs["*done = TRUE;"]},
                ],
            },
            {
                "id": "g_guard",
                "col": 2,
                "title": "Before any work",
                "sub": "flush and ping finish queued output first",
                "tone": "part",
                "items": [
                    {"id": "s_flush", "text": "mqtt_flush", "line": refs["mqtt_flush"]},
                    {"id": "s_ping", "text": "mqtt_ping", "line": refs["mqtt_ping"]},
                ],
            },
        ],
        "cite": [{"line": line, "match": text} for text, line in refs.items()],
        "say": ["Guard flushes queued output before the post drain."],
        "cues": [
            {
                "at": [0, 0.25],
                "do": "arrow",
                "from": "g_guard",
                "to": "g_post",
                "label": "flushes first",
                "tone": "part",
            }
        ],
    }


def _wrapped_subtitle_scene(refs: dict[str, str]) -> dict[str, Any]:
    path = "src/shop.py"
    return {
        "type": "groups",
        "groups": [
            {
                "id": "g_post",
                "col": 0,
                "w": 380,
                "title": "Post drain state",
                "sub": "waits before disconnect",
                "tone": "change",
                "items": [{"id": "s_post", "text": "empty_value", "line": f"{path}:2"}],
            },
            {
                "id": "g_disc",
                "col": 1,
                "w": 380,
                "title": "Disconnect drain",
                "sub": "marks done only when empty",
                "tone": "proof",
                "items": [{"id": "s_disc", "text": "return [1, 0, 3]", "line": f"{path}:3"}],
            },
            {
                "id": "g_guard",
                "col": 2,
                "w": 380,
                "title": "Before any work",
                "sub": "flush and ping finish queued output first",
                "tone": "part",
                "items": [{"id": "s_flush", "text": "mqtt_flush", "line": refs["mqtt_flush"]}],
            },
        ],
        "cite": [
            {"line": f"{path}:2", "match": "empty_value = 0"},
            {"line": f"{path}:3", "match": "return [1, 0, 3]"},
            {"line": refs["mqtt_flush"], "match": "mqtt_flush"},
        ],
        "say": ["The guard flushes and pings before work starts."],
        "cues": [
            {"at": [0, 0.2], "do": "tone", "id": "g_guard", "tone": "part"},
        ],
    }


def test_detoured_lower_arc_label_anchors_to_apex_and_clears_nodes(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    m, base = _sample()
    refs = _append_map_lines(
        m,
        [
            "MQTT_POST_DRAIN",
            "curlx_dyn_len",
            "MQTT_DISCONNECT_DRAIN",
            "*done = TRUE;",
            "mqtt_flush",
            "mqtt_ping",
        ],
    )
    board = {
        "title": base["title"],
        "scenes": [base["scenes"][0], _detour_label_scene(refs)],
    }
    facts = verify_board(board, m)
    out = tmp_path / "detour-apex"
    render(board, m, facts, out, NoneBackend(), None, keys_only=True, look_name="stripe-editorial")

    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto((out / "player.html").as_uri())
        page.wait_for_function("window.ready === true", timeout=20000)
        page.evaluate("() => document.fonts.ready")
        page.evaluate("t => seek(t)", page.evaluate("() => window.BOARD.scenes[1].end - 0.45"))
        state = page.evaluate(
            """() => {
              const sc = document.querySelectorAll('.scene')[1];
              const arrow = sc.querySelector('.garrow[data-from="g_guard"][data-to="g_post"]');
              const shaft = arrow.querySelector('path.shaft');
              const len = shaft.getTotalLength();
              const ctm = shaft.getScreenCTM();
              let maxY = -Infinity;
              for (let i = 0; i <= 120; i++) {
                const p = shaft.getPointAtLength(len * i / 120).matrixTransform(ctm);
                if (p.y > maxY) maxY = p.y;
              }
              const label = [...sc.querySelectorAll('.galabel')]
                .find(el => el.textContent === 'flushes first');
              const lr = label.getBoundingClientRect();
              const box = el => {
                const r = el.getBoundingClientRect();
                return {left:r.left, top:r.top, right:r.right, bottom:r.bottom};
              };
              const hits = node => {
                const a = box(label);
                return Math.min(a.right, node.right) - Math.max(a.left, node.left) > 0.5
                  && Math.min(a.bottom, node.bottom) - Math.max(a.top, node.top) > 0.5;
              };
              const nodes = [...sc.querySelectorAll('.grp, .pill:not(.fly)')].map(box);
              return {
                detour: arrow.dataset.detour,
                maxY,
                labelCenterY: (lr.top + lr.bottom) / 2,
                labelRect: box(label),
                labelHits: nodes.filter(hits),
              };
            }"""
        )
        assert state["detour"] == "below", state
        assert abs(state["labelCenterY"] - state["maxY"]) <= 45, state
        assert state["labelHits"] == [], state
        browser.close()


def test_wrapped_subtitle_card_header_clears_divider_and_first_pill(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    m, base = _sample()
    refs = _append_map_lines(m, ["mqtt_flush"])
    board = {
        "title": base["title"],
        "scenes": [base["scenes"][0], _wrapped_subtitle_scene(refs)],
    }
    facts = verify_board(board, m)
    out = tmp_path / "wrapped-header"
    render(board, m, facts, out, NoneBackend(), None, keys_only=True, look_name="stripe-editorial")

    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto((out / "player.html").as_uri())
        page.wait_for_function("window.ready === true", timeout=20000)
        page.evaluate("() => document.fonts.ready")
        page.evaluate("t => seek(t)", page.evaluate("() => window.BOARD.scenes[1].end - 0.45"))
        state = page.evaluate(
            """() => {
              const sc = document.querySelectorAll('.scene')[1];
              const card = sc.querySelector('.grp[data-id="g_guard"]');
              const cr = card.getBoundingClientRect();
              const subtitle = card.querySelector('.gs');
              const sr = subtitle.getBoundingClientRect();
              const range = document.createRange();
              range.selectNodeContents(subtitle);
              const lineTops = new Set([...range.getClientRects()]
                .filter(r => r.width > 0 && r.height > 0)
                .map(r => Math.round(r.top)));
              const pill = sc.querySelector('.pill[data-id="s_flush"]');
              const pr = pill.getBoundingClientRect();
              const dividers = [...sc.querySelectorAll('.sort-layer line')]
                .map(line => line.getBoundingClientRect())
                .filter(r => r.right > cr.left && r.left < cr.right
                  && r.top >= cr.top && r.top <= cr.bottom);
              return {
                lineCount: lineTops.size,
                subtitleBottom: sr.bottom,
                dividerY: dividers.length ? dividers[0].top : null,
                dividerCount: dividers.length,
                firstPillTop: pr.top,
                subtitleRect: {left:sr.left, top:sr.top, right:sr.right, bottom:sr.bottom},
                cardRect: {left:cr.left, top:cr.top, right:cr.right, bottom:cr.bottom},
              };
            }"""
        )
        assert state["lineCount"] >= 2, state
        assert state["dividerCount"] == 1, state
        assert state["dividerY"] is not None, state
        assert state["subtitleBottom"] + 8 <= state["dividerY"], state
        assert state["dividerY"] + 8 <= state["firstPillTop"], state
        browser.close()
