from __future__ import annotations

import asyncio
import atexit
import contextlib
import os
import shutil
import sys
import tempfile
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

# Video renders spawn several browser and ffmpeg threads per worker, so xdist's
# one-worker-per-core default oversubscribes an 8+ core host.
os.environ.setdefault("PYTEST_XDIST_AUTO_NUM_WORKERS", str(min(8, os.cpu_count() or 1)))

# Each pytest run owns a fresh, cleaned-up cache shared by its xdist workers only.
_RUN_UID = os.environ.get("PYTEST_XDIST_TESTRUNUID") or uuid.uuid4().hex
_ocr_cache = Path(tempfile.gettempdir()) / f"xplico-ocr-cache-{_RUN_UID}"
os.environ["XPLICO_OCR_CACHE_DIR"] = str(_ocr_cache)
_ocr_cache.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("XPLICO_X264_PRESET", "ultrafast")
os.environ.setdefault("XPLICO_TORCH_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

from xplico.fixture_source import FIXTURE_EPOCH, FixtureSource  # noqa: E402
from xplico.model import PrRef  # noqa: E402
from xplico.scenarios import SCENARIOS  # noqa: E402


class FakeClock:
    def __init__(self, start: float = FIXTURE_EPOCH) -> None:
        self.now = start

    def __call__(self) -> float:
        self.now += 1.0

        return self.now


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def make_source(tmp_path: Path) -> Callable[[str], tuple[FixtureSource, PrRef]]:
    def make(name: str) -> tuple[FixtureSource, PrRef]:
        return SCENARIOS[name](tmp_path)

    return make


# One Chromium process per xdist worker shared by the sync API page/UI tests.
# Each sync_playwright() block gets fresh contexts and closes them on exit, so
# tests keep full isolation without paying a cold browser launch each time.
_shared_state: dict[str, Any] = {}


@contextlib.contextmanager
def _playwright_running_loop(loop: Any) -> Iterator[None]:
    events = asyncio.events
    previous = events._get_running_loop()
    events._set_running_loop(loop)
    try:
        yield
    finally:
        events._set_running_loop(previous)


def _shared_browser() -> Any:
    if "browser" not in _shared_state:
        pytest.importorskip("playwright.sync_api")
        real_sync_playwright = _shared_state.get("real_sync_playwright")
        if real_sync_playwright is None:
            import importlib

            sync_api = importlib.import_module("playwright.sync_api")
            real_sync_playwright = sync_api.sync_playwright

        events = asyncio.events
        previous = events._get_running_loop()
        try:
            pw = real_sync_playwright().start()
            metal = (
                [
                    "--use-gl=angle",
                    "--use-angle=metal",
                    "--enable-gpu-rasterization",
                    "--ignore-gpu-blocklist",
                ]
                if sys.platform == "darwin"
                else []
            )
            try:
                browser = pw.chromium.launch(args=["--mute-audio", *metal])
            except Exception as error:  # noqa: BLE001
                pw.stop()
                raise RuntimeError(
                    f"Chromium cannot launch here: {str(error).splitlines()[0]}"
                ) from error
            _shared_state["pw"] = pw
            _shared_state["browser"] = browser
        finally:
            events._set_running_loop(previous)
    return _shared_state["browser"]


def _stop_shared_browser() -> None:
    browser = _shared_state.pop("browser", None)
    pw = _shared_state.pop("pw", None)
    loop = getattr(getattr(pw, "_impl_obj", None), "_loop", None)
    guard = _playwright_running_loop(loop) if loop is not None else contextlib.nullcontext()
    with guard:
        if browser is not None:
            with contextlib.suppress(Exception):
                browser.close()
        if pw is not None:
            with contextlib.suppress(Exception):
                pw.stop()


atexit.register(_stop_shared_browser)


class _BrowserProxy:
    def __init__(self, browser: Any) -> None:
        self._browser = browser
        self._opened: list[Any] = []

    def new_page(self, **kwargs: Any) -> Any:
        page = self._browser.new_page(**kwargs)
        self._opened.append(page)
        return page

    def new_context(self, **kwargs: Any) -> Any:
        context = self._browser.new_context(**kwargs)
        self._opened.append(context)
        return context

    def close(self) -> None:
        for item in reversed(self._opened):
            with contextlib.suppress(Exception):
                item.close()
        self._opened.clear()

    def __enter__(self) -> _BrowserProxy:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._browser, name)


class _ChromiumProxy:
    def __init__(self, proxies: list[_BrowserProxy]) -> None:
        self._proxies = proxies

    def launch(self, *args: Any, **kwargs: Any) -> _BrowserProxy:
        browser = _BrowserProxy(_shared_browser())
        self._proxies.append(browser)
        return browser


class _DriverProxy:
    def __init__(self, proxies: list[_BrowserProxy]) -> None:
        self.chromium = _ChromiumProxy(proxies)


class _SyncPlaywrightProxy:
    def __init__(self) -> None:
        self._proxies: list[_BrowserProxy] = []
        self._previous_running_loop: Any = None

    def __enter__(self) -> _DriverProxy:
        self._previous_running_loop = asyncio.events._get_running_loop()
        return _DriverProxy(self._proxies)

    def __exit__(self, *exc: object) -> None:
        try:
            for proxy in self._proxies:
                proxy.close()
        finally:
            asyncio.events._set_running_loop(self._previous_running_loop)


def _patch_playwright() -> None:
    if _shared_state.get("patched"):
        return
    try:
        import playwright.sync_api as sync_api
    except Exception:  # noqa: BLE001
        return
    if not hasattr(sync_api, "sync_playwright"):
        return

    def shared_sync_playwright() -> _SyncPlaywrightProxy:
        return _SyncPlaywrightProxy()

    module: Any = sync_api
    _shared_state["real_sync_playwright"] = module.sync_playwright
    module.sync_playwright = shared_sync_playwright
    _isolate_sync_playwright_loop()
    _shared_state["patched"] = True


def _isolate_sync_playwright_loop() -> None:
    # Playwright's sync API runs its own asyncio loop in a greenlet and marks
    # that loop as running after every call. Pin the loop only inside those
    # Playwright call boundaries so asyncio.run keeps its real semantics in
    # test and production code.
    from playwright._impl import _disposable, _sync_base, _waiter

    real_sync = _sync_base.SyncBase._sync

    def sync_with_isolated_loop(self: Any, coro: Any) -> Any:
        with _playwright_running_loop(self._loop):
            return real_sync(self, coro)

    real_disposable_sync = _disposable.DisposableStub._sync

    def disposable_sync_with_isolated_loop(self: Any, coro: Any) -> Any:
        with _playwright_running_loop(self._loop):
            return real_disposable_sync(self, coro)

    real_event_value = _sync_base.EventInfo.value.fget  # type: ignore[attr-defined]

    def event_value_with_isolated_loop(self: Any) -> Any:
        assert real_event_value is not None
        with _playwright_running_loop(self._sync_base._loop):
            return real_event_value(self)

    real_waiter_init = _waiter.Waiter.__init__

    def waiter_init_with_isolated_loop(self: Any, channel_owner: Any, event: str) -> None:
        with _playwright_running_loop(channel_owner._loop):
            real_waiter_init(self, channel_owner, event)

    _sync_base.SyncBase._sync = sync_with_isolated_loop  # type: ignore[method-assign]
    _disposable.DisposableStub._sync = disposable_sync_with_isolated_loop  # type: ignore[method-assign]
    _sync_base.EventInfo.value = property(event_value_with_isolated_loop)  # type: ignore[assignment]
    _waiter.Waiter.__init__ = waiter_init_with_isolated_loop  # type: ignore[method-assign]


def pytest_configure(config: pytest.Config) -> None:
    if hasattr(config.option, "testrunuid") and config.option.testrunuid is None:
        config.option.testrunuid = _RUN_UID
    _patch_playwright()


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    _stop_shared_browser()
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        shutil.rmtree(_ocr_cache, ignore_errors=True)
        shutil.rmtree(
            Path(tempfile.gettempdir()) / f"xplico-render-cache-{_RUN_UID}",
            ignore_errors=True,
        )


# Typical serial durations from the frozen benchmark, in seconds. xdist initializes
# each worker with a contiguous chunk and steals the tail of slow workers, so the
# longest E2E tests go first in each chunk while the rest keep collection order.
_SLOW_TESTS: dict[str, float] = {
    "tests/test_listen.py::test_explain_then_listen_hears_every_code_name": 73.38,
    "tests/test_e2e_infographic.py::test_explain_publishes_the_system_view_flight_test": 44.43,
    "tests/test_e2e_explain.py::test_explain_shop_none[default-output]": 25.77,
    "tests/test_e2e_infographic.py::test_explain_publishes_first_passing_candidate": 24.33,
    "tests/test_e2e_explain.py::test_explain_shop_none[stored-no-git]": 9.78,
    "tests/test_e2e_explain.py::test_stored_map_check_and_outputs_share_reclassified_facts": 7.92,
    "tests/test_e2e_infographic.py::test_gate_passes_a_panels_image_with_its_lines_and_fails_an_invented_word": 7.71,
    "tests/test_e2e_infographic.py::test_explain_cli_keeps_published_board_on_failed_rerun": 7.31,
    "tests/test_e2e_infographic.py::test_explain_records_binary_tesseract_failure[ocr]": 6.51,
    "tests/test_explainer_page.py::test_play_works_after_moving_only_the_page": 6.43,
    "tests/test_e2e_infographic.py::test_explain_cli_publishes_grounded_board_without_relations": 6.0,
    "tests/test_app_states.py::test_app_state_evidence": 5.87,
    "tests/test_e2e_infographic.py::test_gate_real_tesseract_images": 5.57,
    "tests/test_e2e_infographic.py::test_explain_records_binary_tesseract_failure[version]": 5.09,
    "tests/test_explainer_page.py::test_hunk_context_numbers_link_to_their_own_snapshots": 5.05,
    "tests/test_e2e_infographic.py::test_explain_rejects_bad_infographic_flag": 3.95,
    "tests/test_verify_explainer_provenance.py::test_decoded_media_with_fresh_receipts[shifted-narration]": 3.31,
    "tests/test_verify_explainer_provenance.py::test_decoded_media_with_fresh_receipts[intact-]": 3.29,
    "tests/test_e2e_infographic.py::test_gate_needs_a_drawn_line_between_related_boxes[bare text]": 2.95,
    "tests/test_e2e_infographic.py::test_gate_needs_a_drawn_line_between_related_boxes[one panel]": 2.85,
    "tests/test_transitions.py::test_page_step_fades_the_old_scene_out_before_the_new_scene_in[dark]": 2.81,
    "tests/test_verify_explainer_provenance.py::test_decoded_media_with_fresh_receipts[clipped-frames]": 2.73,
}


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    raw = os.environ.get("PYTEST_XDIST_WORKER_COUNT")
    if raw:
        try:
            workers = int(raw)
        except ValueError:
            workers = 0
    else:
        option = getattr(config.option, "numprocesses", None)
        workers = option if isinstance(option, int) else 0
    if workers <= 1 or len(items) <= workers:
        return
    total = len(items)
    sizes: list[int] = []
    remaining = workers
    left = total
    while remaining:
        count = left // remaining
        sizes.append(count)
        left -= count
        remaining -= 1
    bins: list[list[pytest.Item]] = [[] for _ in range(workers)]
    loads = [0.0] * workers
    heavy = [item for item in items if item.nodeid in _SLOW_TESTS]
    heavy.sort(key=lambda item: (-_SLOW_TESTS[item.nodeid], item.nodeid))
    for item in heavy:
        choices = [j for j in range(workers) if len(bins[j]) < sizes[j]]
        if not choices:
            break
        target = min(choices, key=lambda j: (loads[j], j))
        bins[target].append(item)
        loads[target] += _SLOW_TESTS[item.nodeid]
    heavy_ids = {item.nodeid for item in heavy}
    rest = [item for item in items if item.nodeid not in heavy_ids]
    cursor = 0
    for j in range(workers):
        take = sizes[j] - len(bins[j])
        bins[j].extend(rest[cursor : cursor + take])
        cursor += take
    items[:] = [item for group in bins for item in group]
