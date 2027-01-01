"""Page: one storyboard drives the video and the clickable page."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

ROOT = Path(__file__).resolve().parents[1]

MAP = ROOT / "tests/data/explainer/maps/pr12.json"


def _change() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    m = json.loads(MAP.read_text())
    f = next(f for f in m["files"] if f["hunks"] and f["path"].startswith("src/"))
    line = next(ln for ln in f["hunks"][0]["lines"] if ln["op"] == "+")
    board = {
        "scenes": [
            {"type": "title", "say": ["A small change lands."], "cues": []},
            {
                "type": "diff",
                "file": f["path"],
                "lines": [str(line["new"])],
                "rows": [
                    {"ref": str(line["new"]), "op": "+", "num": line["new"], "text": line["text"]}
                ],
                "say": ["The diff adds one line."],
                "cues": [{"at": [0, 0.0], "do": "step", "n": 1}],
            },
        ]
    }
    return m, board, line


def _data(page: str) -> dict[str, Any]:
    found = re.search(r"<script>window\.XPLICO=(.*?);</script>", page)
    assert found
    return json.loads(found.group(1).replace("<\\/", "</"))  # type: ignore[no-any-return]


def _blob(m: dict[str, Any], path: str, line: int, removed: bool = False) -> str:
    sha = m["base_sha" if removed else "head_sha"]
    return f"https://github.com/{m['pr'].split('#')[0]}/blob/{sha}/{quote(path)}#L{line}"


def test_hunk_context_numbers_link_to_their_own_snapshots(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    from xplico.explainer.check import verify_board
    from xplico.explainer.page import files_url, render_page
    from xplico.explainer.render import render
    from xplico.explainer.voice import NoneBackend

    m, board, line = _change()
    path = board["scenes"][1]["file"]
    file = next(f for f in m["files"] if f["path"] == path)
    file["hunks"][0]["lines"] = [
        line,
        {"op": " ", "old": 98, "new": 99, "text": "context"},
    ]
    render(board, m, verify_board(board, m), tmp_path, NoneBackend(), None, keys_only=True)
    repo, number = m["pr"].split("#")
    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(reduced_motion="reduce")
        for missing in (None, "base_sha", "head_sha"):
            captured = {key: value for key, value in m.items() if key != missing}
            out = tmp_path / (missing or "both")
            render_page(board, captured, out, 1, has_video=False)
            page.goto((out / "page.html").as_uri())
            page.get_by_role("button", name="Go to scene 2").click()
            page.locator("#scale .pg-hit").first.press("Enter")

            n = line["new"]
            assert page.locator("#panel-gh").get_attribute("href") == (
                files_url(repo, number, path, n) if missing == "head_sha" else _blob(m, path, n)
            )
            links = page.locator("#panel-diff .hk-ctx a")
            assert links.nth(0).get_attribute("href") == (
                _blob(m, path, 98, removed=True)
                if missing != "base_sha"
                else files_url(repo, number, path, 98, True)
            )
            assert links.nth(1).get_attribute("href") == (
                files_url(repo, number, path, 99) if missing == "head_sha" else _blob(m, path, 99)
            )
            page.screenshot(path=str(out / "context-citations.png"))
        browser.close()


def test_page_carries_the_board_and_one_hunk_target_per_code_row(tmp_path: Path) -> None:
    from xplico.explainer.page import render_page

    m, board, line = _change()
    path = board["scenes"][1]["file"]
    page = render_page(board, m, tmp_path, 12.5, has_video=True, infographic=b"png")
    data = _data(page)

    assert data["board"] == board
    assert data["targets"][0] == []
    [target] = data["targets"][1]
    assert target == {
        "label": f"{path} line {line['new']}",
        "url": _blob(m, path, line["new"]),
        "hunk": target["hunk"],
        "key": f"+{line['new']}",
    }
    hunk = data["hunks"][target["hunk"]]
    assert f"data-k='+{line['new']}'" in hunk
    assert (tmp_path / "page.html").read_text() == page
    assert "<audio id='narr' preload='auto' src=video.mp4>" in page
    assert "<img src='data:image/png;base64,cG5n'" in page
    for gone in ("card.png", "card.html", "no CI", " files · "):
        assert gone not in page


def test_play_works_after_moving_only_the_page(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    from xplico.explainer.page import render_page
    from xplico.explainer.render import silence

    m, board, _ = _change()
    for i, scene in enumerate(board["scenes"]):
        scene.update(start=i * 4, end=(i + 1) * 4)
    silence(8, tmp_path / "narration.wav")
    render_page(board, m, tmp_path, 8, has_video=True)
    standalone = tmp_path / "standalone"
    standalone.mkdir()
    moved = (tmp_path / "page.html").rename(standalone / "page.html")
    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True, args=["--mute-audio"])
        page = browser.new_page()
        page.goto(moved.as_uri())
        page.locator("#play").click()
        page.wait_for_function("document.querySelector('#narr').currentTime > 0.2")
        page.locator("#next").click()
        page.wait_for_function("document.querySelector('#narr').currentTime > 4.1")
        page.screenshot(path=tmp_path / "standalone-playing.png")
        page.locator("#play").click()
        assert page.locator("#narr").evaluate("audio => audio.paused")
        browser.close()


def test_page_without_video_or_infographic_has_no_audio_source_or_dialog(tmp_path: Path) -> None:
    from xplico.explainer.page import render_page

    m, board, _ = _change()
    page = render_page(board, m, tmp_path, 0.0, has_video=False, infographic=None)
    assert "<audio id='narr' preload='auto'></audio>" in page
    assert "id='info'" not in page and "id='info-open'" not in page


def test_scene_summary_fallback_is_escaped_once_and_skip_link_needs_review(tmp_path: Path) -> None:
    from xplico.explainer.page import render_page

    m, board, _ = _change()
    board["scenes"][1]["say"] = ["Use `run` on <tag>."]
    page = render_page(board, m, tmp_path, 0.0, has_video=False)
    assert "<code>run</code> on &lt;tag&gt;." in page
    assert "&lt;code&gt;run&lt;/code&gt;" not in page
    assert "<a class='pg-skip' href='#priorities'>" in page

    bare = {"scenes": [{"type": "title", "say": ["Only a title."]}]}
    bare_page = render_page(bare, m, tmp_path, 0.0, has_video=False)
    assert "<a class='pg-skip'" not in bare_page
    assert "id='priorities'" not in bare_page


def _groups_change() -> tuple[dict[str, Any], dict[str, Any], list[tuple[str, int, str]]]:
    """A groups scene whose two items are different names, each cited from its own added line.

    The names come from the pull request's code file, so the board shows its behavior file.
    """
    m = json.loads(MAP.read_text())
    picks: list[tuple[str, int, str]] = []
    for f in (f for f in m["files"] if f["path"].startswith("src/")):
        for h in f["hunks"]:
            for ln in h["lines"]:
                words = re.findall(r"[A-Za-z_][A-Za-z_0-9]{5,}", ln["text"])
                if ln["op"] == "+" and words and all(words[0] != p[2] for p in picks):
                    picks.append((f["path"], ln["new"], words[0]))
                if len(picks) == 2:
                    break
            if len(picks) == 2:
                break
        if len(picks) == 2:
            break
    (pa, na, wa), (pb, nb, wb) = picks
    board = {
        "scenes": [
            {"type": "title", "say": ["A small change lands."], "cues": []},
            {
                "type": "groups",
                "groups": [
                    {
                        "id": "g0",
                        "title": "Source",
                        "sub": "before the run",
                        "col": 0,
                        "row": True,
                        "items": [{"id": "a0", "text": wa}],
                    },
                    {
                        "id": "g1",
                        "title": "Target",
                        "sub": "before the run",
                        "col": 1,
                        "row": True,
                        "items": [{"id": "a1", "text": wb}],
                    },
                ],
                "cite": [{"line": f"{pa}:{na}", "match": wa}, {"line": f"{pb}:{nb}", "match": wb}],
                "say": ["The first name now feeds the second name in this change."],
                "cues": [
                    {"at": [0, 0.0], "do": "show", "ids": ["g0", "g1"], "step": 0.3},
                    {"at": [0, 0.2], "do": "arrow", "from": "a0", "to": "a1", "label": "feeds"},
                ],
                "hold": 1,
            },
        ]
    }
    return m, board, picks


def test_page_footer_receipts_open_their_lines_on_github(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    from xplico.explainer.check import verify_board
    from xplico.explainer.page import render_page
    from xplico.explainer.render import render
    from xplico.explainer.voice import NoneBackend

    m, board, picks = _groups_change()
    facts = verify_board(board, m)
    render(board, m, facts, tmp_path, NoneBackend(), None, keys_only=True)
    render_page(board, m, tmp_path, board["scenes"][-1]["end"], has_video=False)
    owner_repo, number = str(m["pr"]).split("#")
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        context.route("https://github.com/**", lambda route: route.fulfill(body="github"))
        page = context.new_page()
        page.goto((tmp_path / "page.html").as_uri())
        page.locator("#strip button").nth(1).click()
        links = page.locator("#scale .efoot a")
        page.wait_for_function("document.querySelectorAll('#scale .efoot a').length > 0")
        hrefs = [links.nth(i).get_attribute("href") for i in range(links.count())]
        assert hrefs == [_blob(m, p, n) for p, n, _ in picks]
        with context.expect_page() as opened:
            links.first.click()
        assert opened.value.url == hrefs[0]
        page.locator("#strip button").first.click()
        heads = page.locator("#scale .efoot a")
        page.wait_for_function("document.querySelectorAll('#scale .efoot a').length === 2")
        assert (
            heads.nth(1).get_attribute("href")
            == f"https://github.com/{owner_repo}/commit/{m['head_sha']}"
        )
        assert (
            page.locator(".meta a").get_attribute("href")
            == f"https://github.com/{owner_repo}/pull/{number}"
        )
        page.screenshot(path=str(tmp_path / "page-receipts.png"))
        browser.close()


def test_scene_tabs_name_each_scene_and_the_key_reads_the_same_on_page_and_stage(
    tmp_path: Path,
) -> None:
    """The 2026-10-16 v5 vision pass: the tabs read "2 groups" and "3 groups", and the page
    key said "Problem or removed" while the title scene said "Problem"."""
    import copy

    from playwright.sync_api import sync_playwright

    from xplico.explainer.check import verify_board
    from xplico.explainer.page import render_page
    from xplico.explainer.render import render
    from xplico.explainer.voice import NoneBackend
    from xplico.tones import TONES

    m, board, _ = _groups_change()
    again = copy.deepcopy(board["scenes"][1])
    again["say"] = ["Then the second name takes over from the first name."]
    board["scenes"].insert(2, again)
    facts = verify_board(board, m)
    render(board, m, facts, tmp_path, NoneBackend(), None, keys_only=True)
    render_page(board, m, tmp_path, board["scenes"][-1]["end"], has_video=False)
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto((tmp_path / "page.html").as_uri())
        tabs = page.locator("#strip button")
        names = [tabs.nth(i).get_attribute("title") for i in range(tabs.count())]
        assert names == [
            "Title",
            "The first name now feeds the second name in this change",
            "Then the second name takes over from the first name",
        ]
        header = page.locator(".pg-key-i").all_inner_texts()
        tabs.first.click()
        page.wait_for_selector("#scale .ckey span")
        stage = page.locator("#scale .ckey span").all_inner_texts()
        assert header == stage == [t[0] for t in TONES.values()]
        browser.close()


def test_reading_fold_reads_like_a_github_hunk() -> None:
    """The v5-b `main` fold ran −126, +156, +157, −132: changed lines only, one number column.

    The fold now keeps diff order with the unchanged lines between, an old and a new number
    column, and each unit line once."""
    from xplico.explainer.page import reading_html
    from xplico.explainer.units import key, units

    m = json.loads((ROOT / "tests/data/explainer/maps/pr14.json").read_text())
    u = next(u for u in units(m) if u["id"].endswith("collect_private_source.py::collect_sources"))
    f = next(f for f in m["files"] if f["path"] == u["path"])
    board = {"scenes": [], "reading": [{"units": [u["id"]], "say": "It collects the sources."}]}
    fold = reading_html(board, m)
    rows = re.findall(
        r"<tr class='(hk-add|hk-del|hk-ctx)[^']*' data-k='([^']*)'>"
        r"<td class='hk-n'>(.*?)</td><td class='hk-n'>(.*?)</td>",
        fold,
    )
    shown = [k for _, k, _, _ in rows]
    order = [key(ln) for h in f["hunks"] for ln in h["lines"]]
    assert shown == sorted(shown, key=order.index), "fold rows leave diff order"
    assert {key(ln) for ln in u["lines"]} <= set(shown)
    assert any(cls == "hk-ctx" for cls, _, _, _ in rows), "no unchanged line between changes"
    for cls, _, old, new in rows:
        assert bool(old) == (cls != "hk-add") and bool(new) == (cls != "hk-del"), cls


def test_oversized_image_is_never_read_into_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xplico.explainer import page

    work = tmp_path / "work"
    work.mkdir()
    (work / "big.png").write_bytes(b"\x89PNG" + b"0" * (page.IMAGE_LIMIT + 1))
    git = ["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "big.png"], check=True)
    subprocess.run([*git, "commit", "-qm", "big"], check=True)
    head = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()

    def refuse(*_: object) -> object:
        raise AssertionError("an oversized image must not be read")

    monkeypatch.setattr(page, "_git_reader", refuse)
    out = page._image_html("big.png", "added", "https://github.com/o/r/blob/s/big.png",
                           str(work / ".git"), head, head)  # fmt: skip

    assert out is not None and "Image file;" in out


def test_seek_mounts_the_scene_that_holds_the_time(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    from xplico.explainer.check import verify_board
    from xplico.explainer.page import render_page
    from xplico.explainer.render import render
    from xplico.explainer.voice import NoneBackend

    m, board, _ = _change()
    facts = verify_board(board, m)
    render(board, m, facts, tmp_path, NoneBackend(), None, keys_only=True)
    render_page(board, m, tmp_path, 4.0, has_video=False)
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto((tmp_path / "page.html").as_uri())
        page.wait_for_function("window.xplicoPage !== undefined")
        second = page.evaluate("window.XPLICO.board.scenes[1].start")
        page.evaluate(f"window.xplicoPage.seek({second} + 0.01)")
        assert page.evaluate("window.xplicoPage.scene()") == 1
        assert page.locator("#strip button").nth(1).get_attribute("aria-current") == "step"
        browser.close()


def _split_review_change() -> tuple[dict[str, Any], dict[str, Any]]:
    """Two source stops, a list heading, and a list question from real-shaped inputs."""
    head = "b" * 40
    base = "a" * 40
    m: dict[str, Any] = {
        "pr": "org/repo#31",
        "title": "Split source review",
        "author": "alice",
        "base_sha": base,
        "head_sha": head,
        "files": [
            {
                "path": "src/loader.py",
                "kind": "code",
                "added": 2,
                "removed": 0,
                "hunks": [
                    {
                        "old_start": 8,
                        "new_start": 8,
                        "lines": [
                            {"op": " ", "old": 9, "new": 9, "text": "def keep():"},
                            {"op": "+", "new": 10, "text": "def load_rows(path: str) -> int:"},
                            {"op": "+", "new": 11, "text": "    return len(path.splitlines())"},
                        ],
                    }
                ],
            },
            {
                "path": "src/validator.py",
                "kind": "code",
                "added": 2,
                "removed": 0,
                "hunks": [
                    {
                        "old_start": 23,
                        "new_start": 23,
                        "lines": [
                            {"op": "+", "new": 24, "text": "def validate_rows(rows: int) -> bool:"},
                            {"op": "+", "new": 25, "text": "    return rows > 0"},
                        ],
                    }
                ],
            },
        ],
    }
    board: dict[str, Any] = {
        "scenes": [
            {"type": "title", "say": ["A small change lands."], "cues": []},
            {
                "type": "groups",
                "start": 0.0,
                "end": 4.0,
                "fade": [3.5, 4.0],
                "say": ["Load rows, then validate them."],
                "sentences": [{"t": 0.0, "end": 3.5, "show": "Load rows, then validate them."}],
                "review_question": "Does loading split rows before validation preserve the count?",
                "groups": [
                    {
                        "id": "g1",
                        "col": 0,
                        "title": "Loader",
                        "items": [{"id": "a1", "text": "load_rows", "line": "src/loader.py:10"}],
                    }
                ],
                "cues": [{"at": [0, 0.0], "do": "show", "ids": ["g1"], "step": 0.3}],
                "cite": [{"line": "src/loader.py:10", "match": "load_rows"}],
            },
            {
                "type": "groups",
                "start": 4.0,
                "end": 8.0,
                "fade": [7.5, 8.0],
                "say": ["Validate the loaded rows."],
                "sentences": [{"t": 0.0, "end": 7.5, "show": "Validate the loaded rows."}],
                "review_question": "Does validation reject an empty row count?",
                "groups": [
                    {
                        "id": "g2",
                        "col": 0,
                        "title": "Validator",
                        "items": [
                            {"id": "a2", "text": "validate_rows", "line": "src/validator.py:24"}
                        ],
                    }
                ],
                "cues": [{"at": [0, 0.0], "do": "show", "ids": ["g2"], "step": 0.3}],
                "cite": [{"line": "src/validator.py:24", "match": "validate_rows"}],
            },
            {
                "type": "list",
                "start": 8.0,
                "end": 12.0,
                "fade": [11.5, 12.0],
                "heading": "What the new tests pin",
                "review_question": "Do the tests cover both zero and non-zero rows?",
                "items": [
                    {
                        "id": "t1",
                        "text": "validate_rows(0)",
                        "tone": "proof",
                        "cite": "src/validator.py:24",
                        "url": f"https://github.com/org/repo/blob/{head}/src/validator.py#L24",
                    }
                ],
                "say": ["Tests pin both paths."],
                "cues": [{"at": [0, 0.0], "do": "items", "step": 0.2}],
            },
        ]
    }
    return m, board


def test_split_source_review_shows_real_questions_diff_and_selection(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    from xplico.explainer.page import render_page

    m, board = _split_review_change()
    render_page(board, m, tmp_path, 12.0, has_video=False)

    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto((tmp_path / "page.html").as_uri())
        page.wait_for_selector("#priorities .pg-question")
        # The split review is above the walkthrough, though DOM order keeps #stage first.
        review_box = page.locator("#priorities").bounding_box()
        stage_box = page.locator("#stage").bounding_box()
        assert review_box is not None and stage_box is not None
        assert review_box["y"] < stage_box["y"]
        assert page.locator("#priorities article").count() == 2
        assert (
            page.locator(".pg-question")
            .inner_text()
            .find("Does loading split rows before validation preserve the count?")
            >= 0
        )
        assert page.locator("#pg-diff-path").inner_text().endswith("src/loader.py")
        assert page.locator("#pg-diff-range").inner_text() == "L9–L11"
        diff = page.locator("#pg-diff-body .pg-diff-panel:not([hidden])")
        assert diff.locator("table.hk .hk-add").count() == 2
        assert diff.locator("table.hk .hk-add .hk-t span[class^='t-']").count() >= 1
        first_url = page.locator("#pg-diff-gh").get_attribute("href") or ""
        assert first_url == (f"https://github.com/org/repo/blob/{m['head_sha']}/src/loader.py#L10")
        assert page.locator("#pg-diff-receipt").get_attribute("href") == first_url

        second = page.locator("#priorities article").nth(1)
        second.locator(".pg-inspect").click()
        assert (
            "Does validation reject an empty row count?"
            in page.locator(".pg-question").inner_text()
        )
        assert page.locator("#pg-diff-path").inner_text().endswith("src/validator.py")
        assert page.locator("#pg-diff-body .pg-diff-panel:not([hidden]) .hk-add").count() == 2
        assert page.locator("#pg-diff-gh").get_attribute("href") == (
            f"https://github.com/org/repo/blob/{m['head_sha']}/src/validator.py#L24"
        )
        assert second.get_attribute("aria-current") == "true"
        assert page.locator("#priorities details.pr-code").count() == 2
        browser.close()


def test_reading_path_uses_progressive_disclosure_without_inner_scroll(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    from xplico.explainer.page import render_page
    from xplico.explainer.units import units

    m = json.loads((ROOT / "tests/data/explainer/maps/pr4.json").read_text())
    all_units = units(m)
    board = {
        "scenes": [],
        "reading": [{"units": [u["id"]], "say": f"Explains {u['name']}."} for u in all_units],
    }
    render_page(board, m, tmp_path, 0.0, has_video=False)

    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto((tmp_path / "page.html").as_uri())
        page.wait_for_selector("#reading")
        assert page.locator("#reading .rd-name").count() == len(all_units)
        assert page.locator("#reading .rd-p").count() == len(all_units)
        names = page.locator("#reading .rd-name")
        visible_before = sum(names.nth(i).is_visible() for i in range(names.count()))
        assert 0 < visible_before < len(all_units), visible_before
        more = page.locator("#reading details.rd-more").first
        assert more.count() == 1
        summary = more.locator(":scope > summary").inner_text()
        assert "more" in summary and "entries" in summary
        overflow = page.locator("#reading").evaluate(
            """e => ({overflow: getComputedStyle(e).overflowY,
                      scroll: e.scrollHeight, client: e.clientHeight})"""
        )
        assert overflow["overflow"] not in ("auto", "scroll")
        assert overflow["scroll"] <= overflow["client"] + 2
        more.locator(":scope > summary").click()
        assert more.get_attribute("open") is not None
        visible_after = sum(names.nth(i).is_visible() for i in range(names.count()))
        assert visible_after > visible_before
        browser.close()
