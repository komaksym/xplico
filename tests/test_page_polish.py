"""Browser checks for the page polish pass: background pause, touch/scroll guards,
accessible names and keyboard access, reduced motion, and transform-only playback."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from test_explainer_page import _change, _groups_change

ROOT = Path(__file__).resolve().parents[1]


def _page_with_audio(tmp_path: Path) -> Path:
    from xplico.explainer.check import verify_board
    from xplico.explainer.page import render_page
    from xplico.explainer.render import render, silence
    from xplico.explainer.voice import NoneBackend

    m, board, _ = _change()
    facts = verify_board(board, m)
    render(board, m, facts, tmp_path, NoneBackend(), None, keys_only=True)
    silence(int(board["duration"]), tmp_path / "narration.wav")
    render_page(board, m, tmp_path, board["duration"], has_video=True)
    return tmp_path / "page.html"


def test_playback_pauses_offscreen_and_in_a_hidden_tab_then_resumes(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    url = _page_with_audio(tmp_path)
    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True, args=["--mute-audio"])
        page = browser.new_page(viewport={"width": 1100, "height": 700})
        page.goto(url.as_uri())
        page.evaluate("document.body.style.paddingBottom = '2400px'")
        page.locator("#stage").scroll_into_view_if_needed()
        page.locator("#play").click()
        page.wait_for_function(
            "(() => { const a = document.querySelector('#narr');"
            " return !a.paused && a.currentTime > 0.15; })()"
        )

        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        page.wait_for_function("document.querySelector('#narr').paused")
        assert page.locator("#play").inner_text() == "Play"

        page.locator("#stage").scroll_into_view_if_needed()
        page.wait_for_function(
            "(() => { const a = document.querySelector('#narr');"
            " return !a.paused && a.currentTime > 0.2; })()"
        )

        page.evaluate(
            """() => {
                Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
                document.dispatchEvent(new Event('visibilitychange'));
            }"""
        )
        page.wait_for_function("document.querySelector('#narr').paused")
        page.evaluate(
            """() => {
                Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
                document.dispatchEvent(new Event('visibilitychange'));
            }"""
        )
        page.wait_for_function(
            "(() => { const a = document.querySelector('#narr'); return !a.paused; })()"
        )
        browser.close()


def test_touch_controls_avoid_zoom_delay_and_hidden_panel_scroll_is_idle(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    from xplico.explainer.check import verify_board
    from xplico.explainer.page import render_page
    from xplico.explainer.render import render
    from xplico.explainer.voice import NoneBackend

    m, board, _ = _change()
    facts = verify_board(board, m)
    render(board, m, facts, tmp_path, NoneBackend(), None, keys_only=True)
    render_page(board, m, tmp_path, float(board["scenes"][-1]["end"]), has_video=False)
    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1100, "height": 700})
        page.goto((tmp_path / "page.html").as_uri())
        page.locator("#strip button").nth(1).click()
        page.wait_for_selector("#scale .pg-hit")
        page.evaluate("document.body.style.paddingBottom = '1600px'")
        touch = page.evaluate(
            """() => {
                const out = {};
                for (const sel of ['#play', '#next', '#strip button', '#scale .pg-hit']) {
                    out[sel] = getComputedStyle(document.querySelector(sel)).touchAction;
                }
                return out;
            }"""
        )
        assert set(touch.values()) == {"manipulation"}, touch

        idle = page.evaluate(
            """() => new Promise(done => {
                const head = document.querySelector('.pg-head');
                let calls = 0;
                const orig = head.getBoundingClientRect.bind(head);
                head.getBoundingClientRect = () => { calls++; return orig(); };
                window.scrollBy(0, 120);
                requestAnimationFrame(() => requestAnimationFrame(() => done(calls)));
            })"""
        )
        assert idle == 0

        page.locator("#scale .pg-hit").first.press("Enter")
        assert page.locator("#panel").evaluate("el => !el.hidden")
        working = page.evaluate(
            """() => new Promise(done => {
                const head = document.querySelector('.pg-head');
                let calls = 0;
                const orig = head.getBoundingClientRect.bind(head);
                head.getBoundingClientRect = () => { calls++; return orig(); };
                window.scrollBy(0, 120);
                requestAnimationFrame(() => requestAnimationFrame(() => done(calls)));
            })"""
        )
        assert working > 0
        browser.close()


def test_strip_names_scene_space_opens_hunk_and_reduced_motion_turns_off_chrome(
    tmp_path: Path,
) -> None:
    from playwright.sync_api import sync_playwright

    from xplico.explainer.check import verify_board
    from xplico.explainer.page import render_page
    from xplico.explainer.render import render
    from xplico.explainer.voice import NoneBackend

    m, board, _ = _groups_change()
    facts = verify_board(board, m)
    render(board, m, facts, tmp_path, NoneBackend(), None, keys_only=True)
    render_page(board, m, tmp_path, board["scenes"][-1]["end"], has_video=False)
    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto((tmp_path / "page.html").as_uri())
        tabs = page.locator("#strip button")
        name = tabs.nth(1).get_attribute("title")
        assert tabs.nth(1).get_attribute("aria-label") == f"Go to scene 2: {name}"
        tabs.nth(1).click()
        page.wait_for_selector("#scale .pg-hit")
        arrows = page.locator("#scale svg.garrow")
        assert arrows.count() >= 1
        for i in range(arrows.count()):
            assert arrows.nth(i).get_attribute("aria-hidden") == "true"
        hit = page.locator("#scale .pg-hit").first
        hit.focus()
        page.keyboard.press(" ")
        assert page.locator("#panel").evaluate("el => !el.hidden")
        assert "line" in page.locator("#panel-title").inner_text().lower()
        page.keyboard.press("Escape")
        assert page.locator("#panel").evaluate("el => el.hidden")

        reduced = browser.new_page(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
        reduced.goto((tmp_path / "page.html").as_uri())
        durations = reduced.evaluate(
            """() => ['#play', '#next', '#priorities article', '#strip button'].map(s => {
                const c = getComputedStyle(document.querySelector(s));
                return parseFloat(c.transitionDuration) || 0;
            })"""
        )
        assert max(durations) <= 0.001, durations
        reduced.locator("#strip button").nth(1).click()
        assert reduced.locator(".pg-ghost").count() == 0
        browser.close()


def test_system_svg_is_a_named_image(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    from xplico.explainer.page import render_page

    m = json.loads((ROOT / "tests/data/explainer/maps/pr12.json").read_text())
    talk = "Input feeds check and check feeds store."
    board: dict[str, Any] = {
        "duration": 4.0,
        "scenes": [
            {
                "type": "title",
                "title": "Flow",
                "say": [talk],
                "cues": [],
                "nocap": True,
                "start": 0.0,
                "end": 1.0,
                "fade": [0.7, 0.3],
                "i": 0,
            },
            {
                "type": "groups",
                "say": [talk],
                "nocap": True,
                "start": 1.0,
                "end": 4.0,
                "fade": [3.7, 0.3],
                "i": 1,
                "groups": [
                    {"id": "g0", "title": "Input", "col": 0, "items": []},
                    {"id": "g1", "title": "Check", "col": 1, "items": []},
                    {"id": "g2", "title": "Store", "col": 2, "items": []},
                ],
                "cues": [
                    {"do": "arrow", "from": "g0", "to": "g1", "label": "reads", "t": 1.4},
                    {"do": "arrow", "from": "g1", "to": "g2", "label": "writes", "t": 2.0},
                ],
            },
        ],
    }
    render_page(board, m, tmp_path, 4.0, has_video=False, look_name="sorting")
    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto((tmp_path / "page.html").as_uri())
        page.locator("#strip button").nth(1).click()
        svgs = page.locator("#scale svg[role='img']")
        assert svgs.count() >= 1
        assert all(
            svgs.nth(i).get_attribute("aria-label") == talk.rstrip(".") for i in range(svgs.count())
        )
        title = svgs.first.locator("title").text_content()
        assert title == talk.rstrip(".")
        browser.close()


def test_playback_moves_with_transforms_and_promotes_layers(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    url = _page_with_audio(tmp_path)
    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True, args=["--mute-audio"])
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto(url.as_uri())
        page.locator("#strip button").nth(1).click()
        page.wait_for_selector("#scale .drow")
        row = page.locator("#scale .drow").first
        assert row.evaluate("el => el.style.transform").startswith("translate3d(")
        bar = page.locator("#scale .ebar")
        assert bar.evaluate("el => el.style.width") == ""
        assert bar.evaluate("el => el.style.transform").startswith("scaleX(")
        page.locator("#play").click()
        page.wait_for_function("document.querySelector('#stage').classList.contains('pg-playing')")
        assert "pg-playing" in (page.locator("#stage").get_attribute("class") or "")
        promoted = page.evaluate(
            """() => ['#scale', '#scale .drow', '#scale .ebar'].map(s =>
                getComputedStyle(document.querySelector(s)).willChange)"""
        )
        assert all("transform" in value for value in promoted), promoted
        browser.close()
