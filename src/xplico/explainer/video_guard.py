"""App-level audio, resolution, margin, transition, and motion drift guard."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

import numpy as np

EXPECTED_WIDTH = 1920
EXPECTED_HEIGHT = 1080
EXPECTED_FPS = 30.0
MIN_AUDIO_BITRATE_BPS = 64_000
MIN_LUFS = -30.0
MAX_LUFS = -12.0
MAX_TRUE_PEAK_DBFS = -1.0
ACTIVE_WINDOW_S = 0.25
ACTIVE_RMS_FLOOR_DB = -45.0
MIN_ACTIVE_WINDOW_RATIO = 0.45
MAX_INTERIOR_SILENCE_S = 3.5
MIN_EDGE_MARGIN_PX = 24
MAX_BLANK_GAP_S = 0.50
BLANK_NON_BG_RATIO = 0.002
# Allow calm reading holds that render.py's STATIC_RUNS_JS reuses (the release-verify
# shop walkthrough with a two-sentence outro measures ~65.4-65.9% static and ~6.0-6.1s hold)
# while still failing frozen slideshows and long dead hangs.
MAX_STATIC_STAGE_RATIO = 0.75
STATIC_DIFF_THRESHOLD = 0.05
MAX_STATIC_RUN_S = 7.5

_EBUR_I_RE = re.compile(r"^\s*I:\s*(-?(?:\d+(?:\.\d+)?|inf))\s*LUFS", re.MULTILINE)
_EBUR_TP_RE = re.compile(r"^\s*Peak:\s*(-?(?:\d+(?:\.\d+)?|inf))\s*dBFS", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class VideoGuardReport:
    path: str
    status: str
    failures: tuple[str, ...]
    metrics: dict[str, Any]
    allow_silent: bool = False

    @property
    def passed(self) -> bool:
        return self.status == "PASS"

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "path": self.path,
            "allow_silent": self.allow_silent,
            "metrics": self.metrics,
            "failures": list(self.failures),
        }


def _parse_rate(raw: str) -> float:
    if "/" in raw:
        num, den = raw.split("/", 1)
        try:
            d = float(den)
            return float(num) / d if d else 0.0
        except ValueError:
            return 0.0
    try:
        return float(raw)
    except ValueError:
        return 0.0


def _ffprobe_streams(video: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        raise RuntimeError("ffprobe is not installed on PATH")
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration,bit_rate:stream=codec_type,codec_name,pix_fmt,width,height,r_frame_rate,sample_rate,channels,bit_rate,duration",
            "-of",
            "json",
            str(video),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit {proc.returncode}"
        raise RuntimeError(f"ffprobe failed on {video}: {detail}")
    data = json.loads(proc.stdout)
    return dict(data.get("format") or {}), list(data.get("streams") or [])


def _measure_audio(video: Path, audio_stream: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("ffmpeg is not installed on PATH")
    failures: list[str] = []
    channels = int(audio_stream.get("channels") or 1)
    sample_rate = int(audio_stream.get("sample_rate") or 0)
    bitrate = int(audio_stream.get("bit_rate") or 0)
    codec = str(audio_stream.get("codec_name") or "")
    metrics: dict[str, Any] = {
        "codec": audio_stream.get("codec_name"),
        "sample_rate": sample_rate,
        "channels": channels,
        "bitrate_bps": bitrate,
    }
    if codec != "aac":
        failures.append(f"audio codec {codec or 'missing'!r} != 'aac'")
    if bitrate and bitrate < MIN_AUDIO_BITRATE_BPS:
        failures.append(
            f"audio bitrate {bitrate / 1000:.1f} kbps < {MIN_AUDIO_BITRATE_BPS / 1000:.0f} kbps"
        )
    elif not bitrate:
        failures.append("audio bitrate missing or zero")

    # Measure integrated loudness and true peak on native channels (never mono-sum stereo).
    ebur = subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-nostats",
            "-i",
            str(video),
            "-vn",
            "-af",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if ebur.returncode != 0:
        detail = ebur.stderr.strip().splitlines()[-1:] or [f"exit {ebur.returncode}"]
        failures.append(f"ffmpeg ebur128 failed: {detail[0]}")
        return metrics, failures
    i_matches = _EBUR_I_RE.findall(ebur.stderr)
    tp_matches = _EBUR_TP_RE.findall(ebur.stderr)
    lufs = float(i_matches[-1]) if i_matches else -math.inf
    tp_raw = float(tp_matches[-1]) if tp_matches else None
    metrics["lufs"] = lufs if math.isfinite(lufs) else "-inf"
    if not math.isfinite(lufs) or lufs < MIN_LUFS or lufs > MAX_LUFS:
        failures.append(
            f"audio integrated loudness {lufs:.1f} LUFS outside [{MIN_LUFS:.1f}, {MAX_LUFS:.1f}]"
        )
    if tp_raw is None or tp_raw == math.inf or math.isnan(tp_raw):
        metrics["true_peak_dbfs"] = None
        failures.append("audio true peak measurement missing or invalid")
    else:
        metrics["true_peak_dbfs"] = tp_raw if math.isfinite(tp_raw) else "-inf"
        if tp_raw > MAX_TRUE_PEAK_DBFS:
            failures.append(f"audio true peak {tp_raw:.2f} dBFS > {MAX_TRUE_PEAK_DBFS:.1f} dBFS")

    # Decode native-channel PCM16 to check clipped samples and 0.25s RMS activity windows.
    pcm_proc = subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(video),
            "-map",
            "0:a:0",
            "-f",
            "s16le",
            "-",
        ],
        capture_output=True,
        check=False,
    )
    if pcm_proc.returncode != 0:
        failures.append("ffmpeg failed decoding native audio PCM16")
        return metrics, failures
    samples = np.frombuffer(pcm_proc.stdout, dtype="<i2")
    if samples.size == 0:
        failures.append("audio track decoded zero PCM samples")
        metrics["nonzero_samples"] = 0
        metrics["clipped_samples"] = 0
        metrics["active_window_ratio"] = 0.0
        metrics["max_interior_silence_s"] = 0.0
        return metrics, failures
    nonzero = int(np.count_nonzero(samples))
    clipped = int(np.count_nonzero(np.abs(samples.astype(np.int32)) >= 32767))
    metrics["nonzero_samples"] = nonzero
    metrics["clipped_samples"] = clipped
    if nonzero == 0:
        failures.append("audio track contains only digital silence (0 non-zero samples)")
    if clipped > 0:
        failures.append(f"audio track has {clipped} clipped sample(s)")

    win_frames = max(1, int(round((sample_rate or 48_000) * ACTIVE_WINDOW_S)))
    frame_count = samples.size // max(1, channels)
    reshaped = samples[: frame_count * max(1, channels)].reshape(frame_count, max(1, channels))
    win_count = frame_count // win_frames
    if win_count >= 1:
        active_flags: list[bool] = []
        for idx in range(win_count):
            chunk = reshaped[idx * win_frames : (idx + 1) * win_frames].astype(np.float32) / 32768.0
            rms = float(np.sqrt(np.mean(np.square(chunk))))
            db = 20.0 * math.log10(max(rms, 1e-12))
            active_flags.append(db > ACTIVE_RMS_FLOOR_DB)
        active_ratio = sum(active_flags) / len(active_flags)
        active_indices = [i for i, flag in enumerate(active_flags) if flag]
        max_silence_win = 0
        if len(active_indices) >= 2:
            cur = 0
            for flag in active_flags[active_indices[0] : active_indices[-1] + 1]:
                if not flag:
                    cur += 1
                    max_silence_win = max(max_silence_win, cur)
                else:
                    cur = 0
        max_interior_silence_s = max_silence_win * ACTIVE_WINDOW_S
        metrics["active_window_ratio"] = round(active_ratio, 4)
        metrics["max_interior_silence_s"] = round(max_interior_silence_s, 3)
        if active_ratio < MIN_ACTIVE_WINDOW_RATIO:
            failures.append(
                f"active 0.25s audio windows {active_ratio:.1%} < {MIN_ACTIVE_WINDOW_RATIO:.0%}"
            )
        if max_interior_silence_s > MAX_INTERIOR_SILENCE_S:
            failures.append(
                f"max interior silence gap {max_interior_silence_s:.2f}s > "
                f"{MAX_INTERIOR_SILENCE_S:.1f}s"
            )
    return metrics, failures


def _read_exact(stream: IO[bytes], size: int) -> bytes:
    buf = bytearray()
    while len(buf) < size:
        chunk = stream.read(size - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def _stream_frames(
    cmd: list[str],
    frame_size: int,
    on_frame: Callable[[int, bytes], None],
) -> tuple[int, int, str, bool]:
    """Stream raw ffmpeg frames without buffering the full video in memory."""
    truncated = False
    count = 0
    with tempfile.TemporaryFile() as err_file:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=err_file,
        )
        try:
            assert proc.stdout is not None
            while True:
                raw = _read_exact(proc.stdout, frame_size)
                if not raw:
                    break
                if len(raw) < frame_size:
                    truncated = True
                    break
                on_frame(count, raw)
                count += 1
        finally:
            if proc.stdout is not None:
                proc.stdout.close()
            rc = proc.wait()
        err_file.seek(0)
        stderr_text = err_file.read().decode("utf-8", errors="replace").strip()
    return rc, count, stderr_text, truncated


def _measure_visuals(
    video: Path, vstream: dict[str, Any], duration: float, *, check_motion: bool
) -> tuple[dict[str, Any], list[str]]:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("ffmpeg is not installed on PATH")
    failures: list[str] = []
    width = int(vstream.get("width") or 0)
    height = int(vstream.get("height") or 0)
    fps = _parse_rate(str(vstream.get("r_frame_rate") or "0"))
    pix_fmt = str(vstream.get("pix_fmt") or "")
    metrics: dict[str, Any] = {
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "pix_fmt": pix_fmt,
        "duration_s": round(duration, 3),
    }
    if (width, height) != (EXPECTED_WIDTH, EXPECTED_HEIGHT):
        failures.append(f"video resolution {width}x{height} != {EXPECTED_WIDTH}x{EXPECTED_HEIGHT}")
    if abs(fps - EXPECTED_FPS) > 0.1:
        failures.append(f"video fps {fps:.2f} != {EXPECTED_FPS:.0f}")
    if pix_fmt and pix_fmt != "yuv420p":
        failures.append(f"video pix_fmt {pix_fmt!r} != 'yuv420p'")
    if not check_motion or width != EXPECTED_WIDTH or height != EXPECTED_HEIGHT:
        return metrics, failures

    # Pass 1: full decoded-frame cadence check (streamed at 160x90) for decode errors,
    # background color inference, and transient corrupt/all-black frames.
    cw, ch = 160, 90
    corner_step = max(1, round((fps or EXPECTED_FPS) / 3.0))
    corner_samples: list[np.ndarray[Any, Any]] = []
    black_indices: list[int] = []

    def _handle_cadence_frame(idx: int, raw: bytes) -> None:
        frame = np.frombuffer(raw, dtype=np.uint8).reshape(ch, cw, 3)
        if idx % corner_step == 0:
            corner_samples.append(frame[1:5, 1:5, :].reshape(-1, 3))
            corner_samples.append(frame[1:5, -5:-1, :].reshape(-1, 3))
        if float(frame.mean()) < 3.0:
            black_indices.append(idx)

    cadence_rc, cadence_count, cadence_err, cadence_truncated = _stream_frames(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-i",
            str(video),
            "-vf",
            f"scale={cw}:{ch}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        cw * ch * 3,
        _handle_cadence_frame,
    )
    if cadence_rc != 0:
        detail = cadence_err.splitlines()[-1] if cadence_err else f"exit {cadence_rc}"
        failures.append(f"ffmpeg failed decoding video stream: {detail}")
        return metrics, failures
    if cadence_truncated:
        failures.append("ffmpeg emitted truncated frame data during full-cadence decode")
        return metrics, failures
    if cadence_count == 0 or not corner_samples:
        failures.append("decoded 0 frames during full-cadence check")
        return metrics, failures

    bg = np.median(np.concatenate(corner_samples, axis=0), axis=0).astype(np.int16)
    bg_luma = float(bg.mean())
    corrupt_ts = [round(idx / max(fps, 1.0), 2) for idx in black_indices] if bg_luma > 10.0 else []
    metrics["corrupt_frames"] = len(corrupt_ts)
    if corrupt_ts:
        failures.append(f"corrupt/all-black frame(s) detected at {corrupt_ts[:6]}s")

    # Pass 2: 1 fps full-resolution RGB check streamed one frame at a time for edge margins.
    edge_clip_ts: list[int] = []
    min_left = width
    min_right = width

    def _handle_margin_frame(idx: int, raw: bytes) -> None:
        nonlocal min_left, min_right
        frame = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)
        stage = frame[100:820, :, :].astype(np.int16)
        non_bg = np.max(np.abs(stage - bg), axis=2) > 24
        xs = np.where(non_bg.any(axis=0))[0]
        if xs.size == 0:
            return
        left = int(xs[0])
        right = int(width - 1 - xs[-1])
        min_left = min(min_left, left)
        min_right = min(min_right, right)
        if left < MIN_EDGE_MARGIN_PX or right < MIN_EDGE_MARGIN_PX:
            edge_clip_ts.append(idx)

    rgb_rc, frame_count, rgb_err, rgb_truncated = _stream_frames(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(video),
            "-vf",
            "fps=1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        width * height * 3,
        _handle_margin_frame,
    )
    if rgb_rc != 0:
        detail = rgb_err.splitlines()[-1] if rgb_err else f"exit {rgb_rc}"
        failures.append(f"ffmpeg failed decoding 1fps full-resolution frames: {detail}")
        return metrics, failures
    if rgb_truncated:
        failures.append("ffmpeg emitted truncated 1fps full-resolution frame data")
        return metrics, failures
    if frame_count == 0:
        failures.append("decoded 0 frames at 1fps")
        return metrics, failures
    metrics["min_left_margin_px"] = min_left
    metrics["min_right_margin_px"] = min_right
    metrics["edge_clip_seconds"] = len(edge_clip_ts)
    if edge_clip_ts:
        sample_ts = ", ".join(f"{t}s" for t in edge_clip_ts[:6])
        failures.append(
            f"horizontal edge clipping on {len(edge_clip_ts)}s "
            f"(min L={min_left}px, R={min_right}px < {MIN_EDGE_MARGIN_PX}px; at {sample_ts})"
        )

    # Pass 3: 10 fps downscaled grayscale stage check streamed frame-by-frame.
    sw, sh = 320, 180
    bg_gray = float(round(bg_luma))
    prev_stage: np.ndarray[Any, Any] | None = None
    diffs_list: list[float] = []
    blank_flags: list[bool] = []

    def _handle_motion_frame(_idx: int, raw: bytes) -> None:
        nonlocal prev_stage
        frame = np.frombuffer(raw, dtype=np.uint8).reshape(sh, sw)
        stage = frame[14:142, :].astype(np.float32)
        if prev_stage is not None:
            diffs_list.append(float(np.mean(np.abs(stage - prev_stage))))
        prev_stage = stage
        blank_flags.append(float(np.mean(np.abs(stage - bg_gray) > 12.0)) < BLANK_NON_BG_RATIO)

    gray_rc, gcount, gray_err, gray_truncated = _stream_frames(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(video),
            "-vf",
            f"fps=10,scale={sw}:{sh}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ],
        sw * sh,
        _handle_motion_frame,
    )
    if gray_rc != 0:
        detail = gray_err.splitlines()[-1] if gray_err else f"exit {gray_rc}"
        failures.append(f"ffmpeg failed decoding 10fps motion frames: {detail}")
        return metrics, failures
    if gray_truncated:
        failures.append("ffmpeg emitted truncated 10fps motion frame data")
        return metrics, failures
    if gcount < 2:
        failures.append("decoded fewer than 2 frames at 10fps")
        return metrics, failures
    diffs = np.asarray(diffs_list, dtype=np.float32)
    static_flags = diffs < STATIC_DIFF_THRESHOLD
    static_ratio = float(np.mean(static_flags))
    diff_median = float(np.median(diffs))
    max_static_run = 0
    static_run_start = 0
    cur_start = 0
    cur_run = 0
    for idx, is_static in enumerate(static_flags):
        if is_static:
            if cur_run == 0:
                cur_start = idx
            cur_run += 1
            if cur_run > max_static_run:
                max_static_run = cur_run
                static_run_start = cur_start
        else:
            cur_run = 0
    max_static_run_s = max_static_run / 10.0

    # Blank-stage runs (ignoring first 0.3s lead-in and final 0.3s outro tail).
    lo_idx = min(3, gcount)
    hi_idx = max(lo_idx, gcount - 3)
    max_blank_run = 0
    blank_start = 0
    cur_b = 0
    cur_bs = 0
    for idx in range(lo_idx, hi_idx):
        if blank_flags[idx]:
            if cur_b == 0:
                cur_bs = idx
            cur_b += 1
            if cur_b > max_blank_run:
                max_blank_run = cur_b
                blank_start = cur_bs
        else:
            cur_b = 0
    max_blank_gap_s = max_blank_run / 10.0

    metrics["static_pct_stage"] = round(static_ratio * 100.0, 2)
    metrics["stage_diff_median"] = round(diff_median, 4)
    metrics["max_static_run_s"] = round(max_static_run_s, 2)
    metrics["max_blank_gap_s"] = round(max_blank_gap_s, 2)
    if static_ratio > MAX_STATIC_STAGE_RATIO:
        failures.append(
            f"static stage ratio {static_ratio:.1%} > {MAX_STATIC_STAGE_RATIO:.0%} "
            f"(median diff {diff_median:.4f})"
        )
    if max_static_run_s > MAX_STATIC_RUN_S:
        failures.append(
            f"max continuous static hold {max_static_run_s:.1f}s > {MAX_STATIC_RUN_S:.1f}s "
            f"(from {static_run_start / 10.0:.1f}s)"
        )
    if max_blank_gap_s > MAX_BLANK_GAP_S:
        failures.append(
            f"blank transition gap {max_blank_gap_s:.2f}s > {MAX_BLANK_GAP_S:.2f}s "
            f"(from {blank_start / 10.0:.1f}s)"
        )
    return metrics, failures


def check_video(
    video: Path,
    *,
    allow_silent: bool = False,
    min_duration_for_motion: float = 2.0,
) -> VideoGuardReport:
    """Validate audio loudness/silence, resolution, margins, blank gaps, and motion."""
    failures: list[str] = []
    metrics: dict[str, Any] = {}
    if not video.is_file():
        return VideoGuardReport(
            str(video), "FAIL", (f"video file not found: {video}",), metrics, allow_silent
        )
    try:
        fmt, streams = _ffprobe_streams(video)
    except (OSError, RuntimeError, ValueError) as exc:
        return VideoGuardReport(str(video), "FAIL", (str(exc),), metrics, allow_silent)

    duration = float(fmt.get("duration") or 0.0)
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if vstream is None:
        failures.append("missing video stream")
    else:
        vmetrics, vfails = _measure_visuals(
            video, vstream, duration, check_motion=duration >= min_duration_for_motion
        )
        metrics["video"] = vmetrics
        failures.extend(vfails)

    if not allow_silent:
        if astream is None:
            failures.append("missing audio stream (re-render with --voice kokoro)")
        else:
            ametrics, afails = _measure_audio(video, astream)
            metrics["audio"] = ametrics
            failures.extend(afails)
    else:
        metrics["audio"] = {"waived": True}

    return VideoGuardReport(
        str(video),
        "PASS" if not failures else "FAIL",
        tuple(failures),
        metrics,
        allow_silent=allow_silent,
    )
