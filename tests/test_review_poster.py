"""Every reached source scene must carry an observable-behavior review question."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from xplico.explainer.review import review
from xplico.presentation import review_graphic


def _groups(groups: list[tuple[str, str]], arrows: list[tuple[str, str]]) -> dict[str, Any]:
    ids = {title: f"g{index}" for index, (title, _) in enumerate(groups)}
    return {
        "type": "groups",
        "groups": [
            {
                "id": ids[title],
                "title": title,
                "sub": sub,
                "items": [{"id": ids[title] + "_item", "text": sub}],
            }
            for title, sub in groups
        ],
        "cues": [
            {"do": "arrow", "from": ids[first], "to": ids[second]} for first, second in arrows
        ],
    }


def test_review_question_validation_remains_intact_without_render_cards() -> None:
    source: dict[str, Any] = {
        "title": "Retry jobs",
        "files": [
            {
                "path": "queue.py",
                "kind": "code",
                "hunks": [{"lines": [{"op": "+", "new": 11, "text": "retry()"}]}],
            },
            {
                "path": "test_queue.py",
                "kind": "test",
                "hunks": [{"lines": [{"op": "+", "new": 7, "text": "assert retry()"}]}],
            },
        ],
    }
    scene: dict[str, Any] = {
        "type": "groups",
        "groups": [
            {"id": "q", "title": "Queue", "sub": "Retries", "items": []},
            {"id": "w", "title": "Worker", "sub": "Runs", "items": []},
        ],
        "cues": [{"do": "arrow", "from": "q", "to": "w"}],
        "cite": [
            {"line": "queue.py:11", "match": "retry"},
            {"line": "test_queue.py:7", "match": "retry"},
        ],
    }
    board = {"scenes": [scene]}
    stops = review(board, source)
    for invalid in (None, "Verify queue.py", "Verify queue.py?", "retry?"):
        scene["review_question"] = invalid
        with pytest.raises(ValueError, match="review_question"):
            review_graphic.brief(source, board, stops)
    scene["review_question"] = "Do failed jobs retry?"
    info = review_graphic.brief(source, board, stops)
    assert [line.role for line in info.lines] == ["headline", "node", "node"]
    assert [line.text for line in info.lines] == ["Retry Jobs", "Queue Layer", "Worker Layer"]
    assert "queue.py" not in "\n".join(line.text for line in info.lines)


def test_missing_review_question_on_reached_source_scene_fails_with_scene_and_file() -> None:
    source: dict[str, Any] = {
        "title": "Retry jobs",
        "files": [
            {
                "path": "queue.py",
                "kind": "code",
                "hunks": [{"lines": [{"op": "+", "new": 11, "text": "retry()"}]}],
            }
        ],
    }
    scene = _groups([("Queue", "Retries"), ("Worker", "Runs")], [("Queue", "Worker")])
    scene["cite"] = [{"line": "queue.py:11", "match": "retry"}]
    board = {
        "scenes": [
            {"type": "title", "say": ["Workers retry queued jobs."]},
            scene,
            {"type": "outro", "l1": "Retries now recover."},
        ]
    }
    stops = review(board, source)
    assert [stop.scene for stop in stops.stops] == [1]
    with pytest.raises(
        ValueError,
        match=r"Scene 2 needs a review_question about observable behavior for queue\.py",
    ):
        review_graphic.brief(source, board, stops)
    scene["review_question"] = "Do failed jobs retry?"
    info = review_graphic.brief(source, board, stops)
    assert [line.role for line in info.lines] == ["headline", "node", "node"]


def test_unreached_scene_without_review_question_still_builds_brief() -> None:
    source: dict[str, Any] = {
        "title": "Retry jobs",
        "files": [
            {
                "path": "queue.py",
                "kind": "code",
                "hunks": [{"lines": [{"op": "+", "new": 11, "text": "retry()"}]}],
            }
        ],
    }
    scene = _groups([("Queue", "Holds jobs"), ("Worker", "Runs jobs")], [("Queue", "Worker")])
    scene["cite"] = [{"line": "queue.py:99", "match": "describe"}]
    board = {"scenes": [scene]}
    stops = review(board, source)
    assert stops.stops == ()
    info = review_graphic.brief(source, board, stops)
    assert [line.role for line in info.lines] == ["headline", "node", "node"]


def test_test_only_scene_without_review_question_still_builds_brief() -> None:
    source: dict[str, Any] = {
        "title": "Retry jobs",
        "files": [
            {
                "path": "test_queue.py",
                "kind": "test",
                "hunks": [{"lines": [{"op": "+", "new": 7, "text": "assert retry()"}]}],
            }
        ],
    }
    scene = _groups([("Queue", "Retries"), ("Worker", "Runs")], [("Queue", "Worker")])
    scene["cite"] = [{"line": "test_queue.py:7", "match": "retry"}]
    board = {"scenes": [scene]}
    stops = review(board, source)
    assert stops.stops == ()
    info = review_graphic.brief(source, board, stops)
    assert [line.role for line in info.lines] == ["headline", "node", "node"]


def test_flight_board_without_scene_review_questions_fails_brief() -> None:
    root = Path(__file__).resolve().parents[1]
    board = json.loads(
        (root / "docs" / "flight-tests" / "system-view-swarm-deploy-116" / "board.json").read_text()
    )
    source = json.loads(
        (root / "tests" / "data" / "trustworthiness" / "swarm-116" / "map.json").read_text()
    )
    stops = review(board, source)
    with pytest.raises(
        ValueError,
        match=(
            r"Scene 2 needs a review_question about observable behavior for "
            r"internal/modules/gitops/git/repository\.go"
        ),
    ):
        review_graphic.brief(source, board, stops)
