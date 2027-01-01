"""Checker port: plant.py's 10 mistakes each fail with its message; clean boards pass."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from xplico.cli import main
from xplico.explainer.check import verify_board

DATA = Path(__file__).resolve().parent / "data" / "explainer"


def load(board: str, map_name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    return (
        json.loads((DATA / "boards" / f"{board}.json").read_text()),
        json.loads((DATA / "maps" / f"{map_name}.json").read_text()),
    )


def scene(board: dict[str, Any], kind: str) -> dict[str, Any]:
    return next(s for s in board["scenes"] if s["type"] == kind)


def phrase_cue(board: dict[str, Any]) -> dict[str, Any]:
    return next(c for s in board["scenes"] for c in s.get("cues", []) if isinstance(c["at"], str))


def say_twice(board: dict[str, Any]) -> None:
    s = next(s for s in board["scenes"] if any(isinstance(c["at"], str) for c in s.get("cues", [])))
    s["say"].append(f"Again, {next(c['at'] for c in s['cues'] if isinstance(c['at'], str))}.")


def too_many_rows(board: dict[str, Any], m: dict[str, Any]) -> None:
    s = scene(board, "diff")
    f = next(f for f in m["files"] if f["path"] == s["file"])
    refs = [
        f"-{x['old']}" if x["op"] == "-" else str(x["new"]) for h in f["hunks"] for x in h["lines"]
    ]
    s["lines"] = refs[:15]


PLANTS: dict[str, Callable[[dict[str, Any], dict[str, Any]], None]] = {
    "is not in the narration": lambda b, m: phrase_cue(b).update(at="a phrase nobody says"),
    "times in the narration": lambda b, m: say_twice(b),
    "is not a line of the diff": lambda b, m: scene(b, "diff")["lines"].append("99999"),
    "out of diff order": lambda b, m: scene(b, "diff")["lines"].reverse(),
    "but the screen fits": too_many_rows,
    "no cue says when": lambda b, m: scene(b, "diff").update(
        cues=[c for c in scene(b, "diff")["cues"] if c["do"] != "step"]
    ),
    "unknown cue 'shwo'": lambda b, m: scene(b, "groups")["cues"].append(
        {"at": 0, "do": "shwo", "ids": []}
    ),
    "types a number": lambda b, m: scene(b, "list").update(big="12"),
    "counts only the items this board picked": lambda b, m: scene(b, "list").update(big="{items}"),
    "no such id 'nobody'": lambda b, m: scene(b, "groups")["cues"].append(
        {"at": 0, "do": "fly", "from": "a", "to": "nobody"}
    ),
}


def test_clean_mdp17b_passes() -> None:
    b, m = load("mdp17b", "pr17")
    verify_board(b, m)


@pytest.mark.parametrize("want", sorted(PLANTS))
def test_planted_mistake_fails_with_its_message(want: str) -> None:
    b, m = load("mdp17b", "pr17")
    PLANTS[want](b, m)

    with pytest.raises(SystemExit) as error:
        verify_board(b, m)

    assert want in str(error.value)


@pytest.mark.parametrize("missing", ["card:0", "card:1", "l1", "l2", "cmd"])
def test_final_scene_elements_require_reveal_cues(missing: str) -> None:
    b, m = load("mdp12", "pr12")
    stats: dict[str, Any] = {
        "type": "stats",
        "say": ["Tests guard the change."],
        "cards": [
            {"value": "{tests_added}", "label": "new tests"},
            {"value": "{changed}", "label": "changed functions"},
        ],
        "cues": [
            {"at": [0, 0.0], "do": "card", "i": 0},
            {"at": [0, 0.5], "do": "card", "i": 1},
        ],
    }
    b["scenes"].insert(-1, stats)
    if missing.startswith("card:"):
        index = int(missing.split(":")[1])
        stats["cues"] = [c for c in stats["cues"] if c["i"] != index]
        message = f"card {index} needs a reveal cue"
    else:
        outro = scene(b, "outro")
        outro["cues"] = [c for c in outro["cues"] if c["do"] != missing]
        message = f"outro needs a {missing!r} cue"
    with pytest.raises(SystemExit, match=message):
        verify_board(b, m)


def tiny() -> tuple[dict[str, Any], dict[str, Any]]:
    """A one-file pull request and a groups board that cites both of its added lines."""
    path = "src/oracle.py"
    lines = ["if status == 404:", '    return "not_found"', '    log("404")']
    m: dict[str, Any] = {
        "pr": "o/r#1",
        "title": "Handle a missing reference",
        "author": "ann",
        "files": [
            {
                "path": path,
                "status": "modified",
                "added": len(lines),
                "removed": 0,
                "hunks": [
                    {
                        "lines": [
                            {"op": "+", "new": n + 1, "old": None, "text": text}
                            for n, text in enumerate(lines)
                        ]
                    }
                ],
            }
        ],
        "symbols": [],
        "edges": [],
        "tour": [],
        "brief": {
            "files": [{"path": path, "kind": "code", "added": len(lines), "removed": 0}],
            "checks": [],
            "look_first": [],
            "mismatches": [],
        },
    }
    board: dict[str, Any] = {
        "name": "tiny",
        "scenes": [
            {
                "type": "groups",
                "groups": [
                    {
                        "id": "req",
                        "title": "Request",
                        "sub": "before the call",
                        "col": 0,
                        "items": [{"id": "code", "text": "404"}],
                    },
                    {
                        "id": "res",
                        "title": "Result",
                        "sub": "after the call",
                        "col": 1,
                        "items": [
                            {"id": "name", "text": "not_found"},
                            {"id": "logged", "text": "404"},
                        ],
                    },
                ],
                "cite": [
                    {"line": path + ":1", "match": "404"},
                    {"line": path + ":2", "match": "not_found"},
                    {"line": path + ":3", "match": "404"},
                ],
                "say": ["A missing reference now returns an explicit result."],
                "cues": [],
            }
        ],
    }
    return m, board


def test_board_check_validates_group_box_source_lines(tmp_path: Path, capsys: Any) -> None:
    from xplico.cli import main

    m, board = tiny()
    path = m["files"][0]["path"]
    box = scene(board, "groups")["groups"][0]["items"][0]
    map_file = tmp_path / "map.json"
    board_file = tmp_path / "board.json"
    map_file.write_text(json.dumps(m))
    args = ["board", "check", str(board_file), "--map", str(map_file)]

    box["line"] = f"{path}:1"
    board_file.write_text(json.dumps(board))
    assert main(args) == 0

    for ref in (f"{path}:999999", f"./{path}:1", f"{path}:-1", f"{path}:no-line"):
        box["line"] = ref
        board_file.write_text(json.dumps(board))
        assert main(args) == 2, ref
        assert ref in capsys.readouterr().err


def cue(board: dict[str, Any], **fields: Any) -> dict[str, Any]:
    board["scenes"][0]["cues"].append({"at": [0, 0.2], **fields})
    return board


def test_fly_between_different_texts_fails_and_names_the_arrow_cue() -> None:
    m, board = tiny()
    cue(board, do="fly", **{"from": "code", "to": "name"})

    with pytest.raises(SystemExit) as error:
        verify_board(board, m)

    message = str(error.value)
    assert "scene 0: fly from 'code' to 'name'" in message
    assert "'404'" in message and "'not_found'" in message
    assert 'use an "arrow" cue' in message


def test_fly_between_equal_texts_is_a_copy_and_passes() -> None:
    m, board = tiny()
    cue(board, do="fly", **{"from": "code", "to": "logged"})

    verify_board(board, m)


@pytest.mark.parametrize("end", ["from", "to"])
@pytest.mark.parametrize("missing", [True, False], ids=["missing", "group-id"])
def test_board_check_rejects_fly_without_item_endpoints(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], end: str, missing: bool
) -> None:
    board = json.loads((DATA.parent / "boards" / "shop.json").read_text())
    groups = scene(board, "groups")
    fields = {"from": "total", "to": "disc"}
    if missing:
        del fields[end]
        want = "fly cue needs 'from' and 'to'"
    else:
        fields[end] = groups["groups"][0]["id"]
        want = "fly endpoints must name items"
    groups["cues"].append({"at": [0, 0.1], "do": "fly", **fields})
    path = tmp_path / "board.json"
    path.write_text(json.dumps(board))

    assert main(["board", "check", str(path), "--source", "fixture:shop"]) == 2
    assert want in capsys.readouterr().err


@pytest.mark.parametrize(
    ("fields", "want"),
    [
        ({"from": "code"}, "arrow cue needs 'from' and 'to'"),
        ({"from": "code", "to": "nobody"}, "no such id 'nobody'"),
        ({"from": "code", "to": "code"}, "arrow cue joins 'code' to itself"),
        ({"from": "code", "to": "name", "label": "x" * 30}, "arrow label"),
        ({"from": "code", "to": "name", "label": 7}, "arrow label"),
    ],
)
def test_bad_arrow_cue_fails_with_its_message(fields: dict[str, Any], want: str) -> None:
    m, board = tiny()
    cue(board, do="arrow", **fields)

    with pytest.raises(SystemExit) as error:
        verify_board(board, m)

    assert want in str(error.value)


EXTRA = {
    ".github/workflows/ci.yml": ("run: uv run pytest -q", "modified"),
    "pyproject.toml": ('requires-python = ">=3.12"', "modified"),
    "uv.lock": ('version = "1.2.3"', "modified"),
    "tests/test_oracle.py": ("def test_missing():", "added"),
    "docs/oracle.md": ("Missing references return not_found.", "added"),
    "artifacts/run.json": ('{"ok": true}', "added"),
    "src/old.py": ("def gone():", "deleted"),
}


def wide() -> tuple[dict[str, Any], dict[str, Any]]:
    """The tiny pull request plus CI, config, lock, test, doc, evidence and deleted files."""
    m, board = tiny()
    for path, (text, status) in EXTRA.items():
        op, new, old = ("-", None, 1) if status == "deleted" else ("+", 1, None)
        m["files"].append(
            {
                "path": path,
                "status": status,
                "added": 0 if status == "deleted" else 1,
                "removed": 1 if status == "deleted" else 0,
                "hunks": [{"lines": [{"op": op, "new": new, "old": old, "text": text}]}],
            }
        )
        kind = "test" if path.startswith("tests/") else "code"
        m["brief"]["files"].append({"path": path, "kind": kind, "added": 1, "removed": 0})
    return m, board


def test_behavior_files_on_no_scene_fail_and_are_listed() -> None:
    m, board = wide()

    with pytest.raises(SystemExit) as error:
        verify_board(board, m)

    message = str(error.value)
    assert "behavior files on no scene: .github/workflows/ci.yml, pyproject.toml" in message
    for skipped in ("uv.lock", "tests/test_oracle.py", "docs/oracle.md", "artifacts/run.json"):
        assert skipped not in message
    assert "src/old.py" not in message


@pytest.mark.parametrize(
    ("bad_cite", "want"),
    [
        ([{"line": "src/oracle.py:1", "why": "missing match"}], "match"),
        ([{"line": "src/oracle.py:1", "match": None}], "match"),
        ([{"line": "src/oracle.py:1", "match": 404}], "match"),
        ([{"line": "src/oracle.py:1", "match": "   "}], "match"),
        ([{"match": "404"}], "line"),
        (["src/oracle.py:1"], "cite[0]"),
        ("src/oracle.py:1", "cite must be a list"),
    ],
    ids=[
        "missing-match-with-why",
        "none-match",
        "int-match",
        "blank-match",
        "missing-line",
        "non-dict-entry",
        "non-list-cite",
    ],
)
def test_cite_invalid_shape_or_missing_match_fails_cleanly(bad_cite: Any, want: str) -> None:
    m, board = tiny()
    board["scenes"][0]["cite"] = bad_cite

    with pytest.raises(SystemExit) as error:
        verify_board(board, m)

    message = str(error.value)
    assert "receipts failed:" in message
    assert "scene 0:" in message
    assert want in message


@pytest.mark.parametrize("match_text", ["…", "...", "  …  ", " . . . "])
def test_cite_match_with_only_ellipses_fails_cleanly(match_text: str) -> None:
    m, board = tiny()
    board["scenes"][0]["cite"] = [{"line": "src/oracle.py:1", "match": match_text}]

    with pytest.raises(SystemExit) as error:
        verify_board(board, m)

    message = str(error.value)
    assert "receipts failed:" in message
    assert "scene 0:" in message
    assert "match" in message
    assert "ellips" in message.lower()
