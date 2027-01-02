#!/usr/bin/env bash
# Isolated release verification. Default mode is ONLINE: it bootstraps
# dependencies from uv.lock, so an empty uv cache works. Pass --offline for
# an explicit offline run, which requires a real warm uv cache and reuses
# the cached Chromium via PLAYWRIGHT_BROWSERS_PATH (never downloads).
set -euo pipefail

offline=false
mode=all
WITH_WHISPER="${XPLICO_VERIFY_WITH_WHISPER:-0}"
WHISPER_REQUIREMENT="openai-whisper==20250625"
while [ "$#" -gt 0 ]; do
  case "$1" in
    --offline)
      offline=true
      shift
      ;;
    --mode)
      if [ "$#" -lt 2 ]; then
        echo "usage: scripts/verify-release.sh [--offline] [--mode all|tests|listen|wheel]" >&2
        exit 2
      fi
      mode="$2"
      shift 2
      ;;
    *)
      echo "usage: scripts/verify-release.sh [--offline] [--mode all|tests|listen|wheel]" >&2
      exit 2
      ;;
  esac
done
case "$mode" in
  all|tests|listen|wheel) ;;
  *)
    echo "verify-release.sh: unknown --mode '$mode' (expected all, tests, listen, or wheel)" >&2
    exit 2
    ;;
esac

if [ "$offline" = true ]; then
  export UV_OFFLINE=true HF_HUB_OFFLINE=1 XPLICO_WHISPER_OFFLINE=1
  cache_dir="$(uv cache dir 2>/dev/null || true)"
  if [ -z "$cache_dir" ] || [ ! -d "$cache_dir" ] || [ -z "$(ls -A "$cache_dir" 2>/dev/null)" ]; then
    echo "verify-release.sh --offline needs a warm uv cache (empty or missing: ${cache_dir:-unknown}); run without --offline once to populate it from uv.lock." >&2
    exit 2
  fi
fi

root=$(cd "$(dirname "$0")/.." && pwd)
proof_root="$root/artifacts/release/verify"
mkdir -p "$proof_root"
proof=$(mktemp -d "$proof_root/run-XXXXXX")
checkout=$(mktemp -d "${TMPDIR:-/tmp}/xplico-release-XXXXXX")
if [ "$mode" = all ] || [ "$mode" = tests ]; then
  bash "$root/scripts/check-hygiene.sh"
fi
printf '%s\n' "$proof" > "$proof_root/latest-attempt.txt"
python3 - "$root" "$checkout" <<'PY'
import shutil
import subprocess
import sys
from pathlib import Path

root, checkout = map(Path, sys.argv[1:])
sep = chr(0)
paths = subprocess.check_output(['git', '-C', str(root), 'ls-files', '-z']).decode().split(sep)
for name in paths:
    if name and (root / name).is_file():
        target = checkout / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / name, target)
for name in ['eval/runs/2026-10-06-full', 'docs/media']:
    src = root / name
    if src.exists():
        shutil.copytree(src, checkout / name, dirs_exist_ok=True)
PY
printf '%s\n' "$checkout" > "$proof/checkout.txt"
cd "$checkout"
git init --quiet

if [ "$mode" = all ] || [ "$mode" = tests ] || [ "$mode" = listen ]; then
  if [ "$mode" = tests ]; then
    uv sync --frozen --extra video > "$proof/sync.log" 2>&1
    pytest_args=(-v -n auto --dist worksteal -o faulthandler_timeout=300 "--junitxml=$proof/tests.xml" -m "not needs_recognizer" --ignore=tests/test_app_states.py)
  elif [ "$mode" = listen ]; then
    uv sync --frozen --extra voice --group voice-model > "$proof/sync.log" 2>&1
    pytest_args=(-v -o faulthandler_timeout=300 "--junitxml=$proof/tests.xml" -m needs_recognizer)
  else
    uv sync --frozen --extra voice --group voice-model > "$proof/sync.log" 2>&1
    uv run ruff check . > "$proof/lint.log" 2>&1
    uv run ruff format --check . > "$proof/format.log" 2>&1
    uv run mypy > "$proof/typecheck.log" 2>&1
    # The listening E2E transcribes real speech. An offline check must run it; an online check
    # names the gap instead of skipping, because this script fails on a skipped case.
    pytest_args=(-v -n auto --dist worksteal -o faulthandler_timeout=300 "--junitxml=$proof/tests.xml")
  fi

  if [ "$WITH_WHISPER" = 1 ] && [ "$mode" != tests ]; then
    uv pip install --python .venv/bin/python "$WHISPER_REQUIREMENT" > "$proof/whisper-install.log" 2>&1
  fi
  if [ "$mode" != tests ]; then
    if ! .venv/bin/python -c 'from xplico.explainer.listen import find_engine; print(find_engine().name)' > "$proof/recognizer.log" 2>&1; then
      if [ "$offline" = true ] || [ "$WITH_WHISPER" = 1 ] || [ "$mode" = listen ]; then
        echo "verify-release.sh needs a speech recognizer to run the listening E2E: Muesli's muesli-cli or openai-whisper." >&2
        exit 2
      fi
      echo "verify-release.sh found no speech recognizer; deselecting the listening E2E rather than skipping it." >&2
      pytest_args+=(-m "not needs_recognizer")
    fi
  fi
  PYTHONUNBUFFERED=1 .venv/bin/python -u -m pytest "${pytest_args[@]}" > "$proof/tests.log" 2>&1
  python3 - "$proof/tests.xml" "$WITH_WHISPER" "$mode" <<'PY'
import sys
import xml.etree.ElementTree as ET

cases = ET.parse(sys.argv[1]).findall('.//testcase')
assert cases, 'no tests collected'
skipped = [case.attrib for case in cases if case.find('skipped') is not None]
assert not skipped, f'release checks skipped: {skipped}'
mode = sys.argv[3]
if mode == 'all':
    assert any(
        case.get('name') == 'test_app_state_evidence' for case in cases
    ), 'required app-states test did not run'
if mode == 'listen' or (mode == 'all' and sys.argv[2] == '1'):
    assert any(
        case.get('name') == 'test_explain_then_listen_hears_every_code_name' for case in cases
    ), 'required listening E2E did not run'
PY
  if [ "$mode" = tests ] || [ "$mode" = all ]; then
    cp -R artifacts/e2e "$proof/e2e"
  fi
  printf 'Verified isolated release copy (%s) at %s\n' "$mode" "$checkout"
fi

if [ "$mode" = tests ] || [ "$mode" = listen ]; then
  printf '%s\n' "$proof" > "$proof_root/latest-success.txt"
  exit 0
fi

uv build --out-dir "$proof/dist" > "$proof/build.log" 2>&1
if [ -z "${PLAYWRIGHT_BROWSERS_PATH:-}" ]; then
  echo "verify-release.sh needs PLAYWRIGHT_BROWSERS_PATH pointing at a cached Chromium; refusing to download browsers." >&2
  echo "Example: PLAYWRIGHT_BROWSERS_PATH=/path/to/browser-cache bash scripts/verify-release.sh" >&2
  exit 2
fi
if ! ls "$PLAYWRIGHT_BROWSERS_PATH"/chromium-* >/dev/null 2>&1; then
  echo "verify-release.sh found no chromium-* under PLAYWRIGHT_BROWSERS_PATH=$PLAYWRIGHT_BROWSERS_PATH; reuse the release browser cache instead of downloading." >&2
  exit 2
fi
export PLAYWRIGHT_BROWSERS_PATH

# Keep the wheel virtualenv out of the proof directory so CI artifact uploads stay small.
wheel_env=$(mktemp -d "${TMPDIR:-/tmp}/xplico-wheel-env-XXXXXX")
trap 'rm -rf "$wheel_env"' EXIT
if [ -x "$checkout/.venv/bin/python" ]; then
  wheel_python="$checkout/.venv/bin/python"
else
  wheel_python="$(command -v python3)"
fi
uv venv --python "$wheel_python" "$wheel_env" > "$proof/wheel-env.log" 2>&1
uv export --frozen --no-dev --extra video --extra voice --group voice-model --no-hashes --no-emit-project --output-file "$proof/dist/wheel-requirements.txt" > "$proof/wheel-export.log" 2>&1
wheels=("$proof/dist"/xplico-*-py3-none-any.whl)
if [ "${#wheels[@]}" -ne 1 ] || [ ! -f "${wheels[0]}" ]; then
  echo "verify-release.sh expected exactly one built xplico wheel under $proof/dist" >&2
  exit 2
fi
uv pip install --python "$wheel_env/bin/python" --requirement "$proof/dist/wheel-requirements.txt" "${wheels[0]}[video,voice]" > "$proof/wheel-install.log" 2>&1
if [ "$WITH_WHISPER" = 1 ]; then
  uv pip install --python "$wheel_env/bin/python" "$WHISPER_REQUIREMENT" > "$proof/wheel-whisper-install.log" 2>&1
fi
mkdir -p "$proof/smoke"
cd "$proof/smoke"
if [ -n "${HF_HUB_CACHE:-}" ]; then
  hf_hub="$HF_HUB_CACHE"
elif [ -n "${HF_HOME:-}" ]; then
  hf_hub="$HF_HOME/hub"
else
  hf_hub="$HOME/.cache/huggingface/hub"
fi
if [ -d "$hf_hub/models--hexgrad--Kokoro-82M" ]; then
  export HF_HUB_OFFLINE=1
elif [ "$offline" = true ]; then
  echo "verify-release.sh --offline found no cached hexgrad/Kokoro-82M weights under $hf_hub; warm the cache once with network access instead of downloading during an offline check." >&2
  exit 2
fi
"$wheel_env/bin/xplico" doctor > "$proof/doctor.log"
python3 - "$checkout/tests/data/boards/shop.json" "$proof/board-code-names.json" <<'PY'
import json
import sys

board = json.load(open(sys.argv[1]))
board['scenes'][-1]['say'].append('Start review at `apply_discount` in cart.py, with the WELCOME10 code.')
json.dump(board, open(sys.argv[2], 'w'))
PY
"$wheel_env/bin/xplico" explain --source fixture:shop --board "$proof/board-code-names.json" --voice kokoro --infographic "$checkout/tests/data/infographic/shop-brief.png" --out "$proof/wheel-output" > "$proof/wheel-cli.json" 2> "$proof/wheel-cli.log"
export XPLICO_RELEASE_LISTEN=0
if "$wheel_env/bin/python" -c 'from xplico.explainer.listen import find_engine; print(find_engine().name)' > "$proof/wheel-recognizer.log" 2>&1; then
  export XPLICO_RELEASE_LISTEN=1
elif [ "$offline" = true ] || [ "$WITH_WHISPER" = 1 ]; then
  echo "verify-release.sh needs a speech recognizer to run the listening gate on the installed wheel." >&2
  exit 2
else
  echo "verify-release.sh found no speech recognizer; the listening gate on the installed wheel is not run here." >&2
fi
"$wheel_env/bin/python" - "$proof" "$wheel_env" <<'PY'
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

proof = Path(sys.argv[1])
wheel_env = Path(sys.argv[2])
package = importlib.util.find_spec('xplico')
assert package and package.origin and str(wheel_env) in package.origin
result = json.loads((proof / 'wheel-cli.json').read_text())
folder = Path(result['out'])
assert result['check_passed'] is True
for name in ['video.mp4', 'page.html', 'infographic.png', 'comment.md', 'run.json']:
    assert (folder / name).is_file(), name
for name in ['map.html', 'doc.html', 'card.html', 'card.png']:
    assert not (folder / name).exists(), name
probe = json.loads(subprocess.check_output([
    'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
    'stream=width,height,r_frame_rate:format=duration', '-of', 'json', str(folder / 'video.mp4')
]))
stream = probe['streams'][0]
assert (stream['width'], stream['height'], stream['r_frame_rate']) == (1920, 1080, '30/1')
screenshots = proof / 'screenshots'
doctor = (proof / 'doctor.log').read_text()
assert 'kokoro ok' in doctor, doctor
run = json.loads((folder / 'run.json').read_text())
assert run['voice'] == 'kokoro', run['voice']
media = json.loads(subprocess.check_output([
    'ffprobe', '-v', 'error', '-show_entries',
    'stream=index,codec_type,duration:format=duration', '-of', 'json', str(folder / 'video.mp4')
]))
video_dur = float(media['format']['duration'])
audio = [s for s in media['streams'] if s.get('codec_type') == 'audio']
assert audio, 'video.mp4 has no audio stream'
assert audio[0].get('duration'), 'audio stream reports no duration'
assert abs(float(audio[0]['duration']) - video_dur) <= 0.5, (audio[0]['duration'], video_dur)
if os.environ.get('XPLICO_RELEASE_LISTEN') == '1':
    heard = subprocess.run(
        [str(wheel_env / 'bin' / 'xplico'), 'listen', str(folder)],
        capture_output=True, text=True,
    )
    assert heard.returncode == 0, heard.stdout + heard.stderr
    listening = json.loads((folder / 'listening.json').read_text())
    assert listening['passed'] and listening['calibration']['passed'], listening['lost']
    assert {'apply_discount', 'cart.py', 'WELCOME10'} <= {t['token'] for t in listening['tokens']}
screenshots.mkdir(exist_ok=True)
errors = []
board = json.loads((folder / 'board.json').read_text())
diff = next(i for i, scene in enumerate(board['scenes']) if scene['type'] == 'diff')
with sync_playwright() as driver:
    browser = driver.chromium.launch()
    page = browser.new_page(viewport={'width': 1280, 'height': 800})
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto((folder / 'page.html').as_uri())
    page.wait_for_function('window.xplicoPage !== undefined')
    page.screenshot(path=str(screenshots / 'page.png'))
    page.click(f'#strip button:nth-child({diff + 1})')
    page.locator('#scale .pg-hit').first.click()
    page.wait_for_selector('#panel:not([hidden])')
    captured = json.loads((folder / 'map.json').read_text())
    href = page.get_attribute('#panel-gh', 'href') or ''
    pinned = [f"/blob/{captured[key]}/" for key in ('head_sha', 'base_sha')]
    assert any(part in href for part in pinned), f'hunk panel link {href!r} is not pinned to a captured commit'
    page.screenshot(path=str(screenshots / 'page-hunk.png'))
    page.click('#info-open')
    page.wait_for_function("document.querySelector('#info img').naturalWidth > 100")
    page.screenshot(path=str(screenshots / 'page-infographic.png'))
    assert not errors, errors
    browser.close()
settled = next(scene['end'] - 0.5 for scene in board['scenes'] if scene['type'] == 'diff')
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(settled), '-i', str(folder / 'video.mp4'),
                '-frames:v', '1', str(screenshots / 'video.png')], check=True)
(proof / 'wheel-check.json').write_text(json.dumps({'installed_package': package.origin, 'output': str(folder), 'probe': probe, 'screenshots': str(screenshots), 'browser_errors': errors}, indent=2))
print('Installed wheel produced the video, page and infographic outside the source checkout.')
PY
printf '%s\n' "$proof" > "$proof_root/latest-success.txt"
