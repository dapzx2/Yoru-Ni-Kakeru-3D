#!/usr/bin/env python3
"""
Cross-OS Master Chunked Full-Sequence Render Orchestrator & FFmpeg Mastering Pipeline
Project: YOASOBI - "Yoru ni Kakeru" 3D MMG (Acts I-IV, 88.000s)

Targets:
- Primary (Google Colab Linux NVIDIA T4 16 GB VRAM - Cycles GPU OPTIX/CUDA):
    * --quality colab_preview : 854x480  @ 30 fps (2,640 frames), 20 Cycles samples, OPTIX/OIDN denoise, MB=ON
    * --quality colab_final   : 1920x1080 @ 60 fps (5,280 frames), 64 Cycles samples, OIDN ACCURATE, MB=ON
- Parallel multi-worker support via --workers N (e.g. --workers 2 on Tesla T4 Cycles).
- Legacy / 24 fps fallback supported via --quality final --fps 24 (2,112 frames).
- 100% Cross-OS relative paths via Path(__file__).resolve() (Linux Colab & Windows).
- 100% resume-safe chunked execution with PNG header/IEND integrity audit and FFmpeg mastering.
"""

import argparse
import concurrent.futures
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
BLENDER_DIR = SCRIPT_DIR.parent
PROJECT_ROOT = BLENDER_DIR.parent
WORKSPACE_ROOT = PROJECT_ROOT.parent

AUDIO_MASTER = PROJECT_ROOT / "audio" / "audio_v3.wav"
DEFAULT_SEQ_ROOT = PROJECT_ROOT / "renders" / "seq"
DEFAULT_FINAL_DIR = PROJECT_ROOT / "renders" / "final"

QUALITY_SPECS = {
    "motion_preview": {"fps": 30, "w": 854,  "h": 480,  "chunk": 200, "out_tag": "480p30_MotionPreview", "ext": ".jpg"},
    "colab_preview":  {"fps": 30, "w": 854,  "h": 480,  "chunk": 120, "out_tag": "480p30_Preview",       "ext": ".png"},
    "colab_final":    {"fps": 60, "w": 1920, "h": 1080, "chunk": 150, "out_tag": "1080p60_Master",       "ext": ".png"},
    "draft":          {"fps": 24, "w": 960,  "h": 540,  "chunk": 100, "out_tag": "540p24_Draft",         "ext": ".png"},
    "preview":        {"fps": 24, "w": 1280, "h": 720,  "chunk": 100, "out_tag": "720p24_Preview",       "ext": ".png"},
    "final":          {"fps": 24, "w": 1280, "h": 720,  "chunk": 100, "out_tag": "1080p24_Final",        "ext": ".png"},
}

MIN_FREE_DISK_GB = 8.0
PNG_SIG = b"\x89PNG\r\n\x1a\n"
PNG_IEND = b"IEND\xaeB`\x82"

LOG_PATH = DEFAULT_SEQ_ROOT / "master_render.log"
STATS_PATH = DEFAULT_SEQ_ROOT / "render_stats.json"
_LOG_LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# LOGGING & PERSISTENT STATS
# ---------------------------------------------------------------------------
def log(msg):
    ts = time.strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    with _LOG_LOCK:
        print(line, flush=True)
        try:
            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with LOG_PATH.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass


def load_stats():
    if STATS_PATH.is_file():
        try:
            with STATS_PATH.open("r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            pass
    return {"acts": {}, "runs": []}


def save_stats(stats):
    with _LOG_LOCK:
        STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATS_PATH.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(stats, fh, indent=2)
        os.replace(str(tmp), str(STATS_PATH))


# ---------------------------------------------------------------------------
# CROSS-OS PEAK WORKING SET / VmHWM MEMORY SAMPLER (LINUX /proc + WINDOWS Win32)
# ---------------------------------------------------------------------------
if os.name == "nt":
    from ctypes import wintypes

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    _psapi = ctypes.WinDLL("psapi", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
        wintypes.DWORD,
    ]
    _psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
else:
    _psapi = None
    _kernel32 = None


def sample_process_peak_ws_mb(pid):
    if os.name == "nt" and _kernel32 is not None and _psapi is not None:
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        PROCESS_VM_READ = 0x0010
        h = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, int(pid))
        if not h:
            h = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return 0.0
        try:
            pmc = PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(pmc)
            if _psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
                return max(pmc.PeakWorkingSetSize, pmc.WorkingSetSize) / (1024.0 * 1024.0)
            return 0.0
        finally:
            _kernel32.CloseHandle(h)
    # Linux / Google Colab: read VmHWM (peak resident set size) from /proc/<pid>/status
    status_p = Path(f"/proc/{int(pid)}/status")
    if status_p.is_file():
        try:
            for line in status_p.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith(("VmHWM:", "VmRSS:")):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        return float(parts[1]) / 1024.0
        except OSError:
            pass
    return 0.0


# ---------------------------------------------------------------------------
# CROSS-OS TOOL DISCOVERY (BLENDER / FFMPEG / FFPROBE)
# ---------------------------------------------------------------------------
def _test_exe(path, arg="-version"):
    if not path:
        return False
    p = Path(path)
    if not p.is_file() or p.stat().st_size < 1024:
        return False
    try:
        res = subprocess.run(
            [str(p), arg],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=15,
            check=False,
        )
        return res.returncode == 0
    except Exception:
        return False


def find_blender(override=None):
    candidates = []
    if override:
        candidates.append(override)
    env_b = os.environ.get("BLENDER_BIN")
    if env_b:
        candidates.append(env_b)
    w = shutil.which("blender")
    if w:
        candidates.append(w)
    candidates.extend([
        str(WORKSPACE_ROOT / "_tools" / "blender" / "blender.exe"),
        str(WORKSPACE_ROOT / "_tools" / "blender" / "blender"),
        "/usr/local/blender/blender",
        "/opt/blender/blender",
        "/usr/bin/blender",
    ])
    for c in candidates:
        if _test_exe(c, arg="--version"):
            return str(Path(c).resolve())
    return None


def find_ffmpeg():
    candidates = []
    w = shutil.which("ffmpeg")
    if w:
        candidates.append(w)
    try:
        import imageio_ffmpeg
        candidates.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass
    candidates.extend([
        str(WORKSPACE_ROOT / "_tools" / "ffmpeg" / "bin" / "ffmpeg.exe"),
        str(WORKSPACE_ROOT / "_tools" / "ffmpeg.exe"),
        str(WORKSPACE_ROOT / "02-Sakihokore" / "mograph" / "engine" / "bin" / "ffmpeg.exe"),
        str(WORKSPACE_ROOT / "01-Yoru-ni-Kakeru" / "hyperframes" / "node_modules" / "ffmpeg-static" / "ffmpeg.exe"),
        "/usr/bin/ffmpeg",
    ])
    for c in candidates:
        if _test_exe(c):
            return c
    return None


def find_ffprobe():
    candidates = []
    w = shutil.which("ffprobe")
    if w:
        candidates.append(w)
    candidates.extend([
        str(WORKSPACE_ROOT / "_tools" / "ffmpeg" / "bin" / "ffprobe.exe"),
        str(WORKSPACE_ROOT / "_tools" / "ffprobe.exe"),
        str(WORKSPACE_ROOT / "02-Sakihokore" / "mograph" / "engine" / "bin" / "ffprobe.exe"),
        str(WORKSPACE_ROOT / "01-Yoru-ni-Kakeru" / "hyperframes" / "node_modules" / "ffprobe-static" / "bin" / "win32" / "x64" / "ffprobe.exe"),
        "/usr/bin/ffprobe",
    ])
    for c in candidates:
        if _test_exe(c):
            return c
    return None


# ---------------------------------------------------------------------------
# DYNAMIC EXACT BOUNDARY TIMELINE BUILDER (60 FPS = 5,280f | 24 FPS = 2,112f)
# ---------------------------------------------------------------------------
def build_act_specs(fps, seq_root):
    f1_end = int(round(22.20 * fps)) - 1            # Act1: 0..1331 @60fps (0..532 @24fps)
    f2_end = int(round((40.20 - 22.20) * fps))      # Act2: 0..1080 @60fps (0..432 @24fps)
    f3_end = int(round((67.50 - 40.20) * fps))      # Act3: 1..1638 @60fps (1..655 @24fps)
    f4_end = int(round((88.00 - 67.50) * fps)) - 1  # Act4: 1..1229 @60fps (1..491 @24fps)
    return [
        {
            "act": "Act1",
            "script": str(SCRIPT_DIR / "render.py"),
            "out_dir": str(Path(seq_root) / "act1"),
            "t_start": 0.00,
            "frame_start": 0,
            "frame_end": f1_end,
            "prefix_offset": 1,
        },
        {
            "act": "Act2",
            "script": str(SCRIPT_DIR / "render_act2.py"),
            "out_dir": str(Path(seq_root) / "act2"),
            "t_start": 22.20,
            "frame_start": 0,
            "frame_end": f2_end,
            "prefix_offset": 1,
        },
        {
            "act": "Act3",
            "script": str(SCRIPT_DIR / "render_act3.py"),
            "out_dir": str(Path(seq_root) / "act3"),
            "t_start": 40.20,
            "frame_start": 1,
            "frame_end": f3_end,
            "prefix_offset": 0,
        },
        {
            "act": "Act4",
            "script": str(SCRIPT_DIR / "render_act4.py"),
            "out_dir": str(Path(seq_root) / "act4"),
            "t_start": 67.50,
            "frame_start": 1,
            "frame_end": f4_end,
            "prefix_offset": 0,
        },
    ]


def expected_frame_info(act_cfg, fr, fps, ext=".png"):
    prefix = fr + act_cfg["prefix_offset"]
    ts_s = act_cfg["t_start"] + fr / float(fps)
    fname = f"{prefix:03d}_{ts_s:05.2f}s_f{fr:03d}{ext}"
    fpath = str(Path(act_cfg["out_dir"]) / fname)
    min_bytes = 512 if (ext == ".jpg" or ts_s >= 87.50) else 2048
    return fname, fpath, ts_s, min_bytes


def build_timeline_manifest(acts, fps, ext=".png"):
    manifest = []
    global_idx = 0
    for act_cfg in acts:
        for fr in range(act_cfg["frame_start"], act_cfg["frame_end"] + 1):
            fname, fpath, ts_s, min_bytes = expected_frame_info(act_cfg, fr, fps, ext=ext)
            manifest.append({
                "global_idx": global_idx,
                "act": act_cfg["act"],
                "fr": fr,
                "ts_s": ts_s,
                "global_ts_s": global_idx / float(fps),
                "fname": fname,
                "path": fpath,
                "min_bytes": min_bytes,
            })
            global_idx += 1
    return manifest


def is_valid_png_fast(fpath, min_bytes=8192):
    p = Path(fpath)
    if not p.is_file():
        return False
    try:
        sz = p.stat().st_size
        if sz <= min_bytes:
            return False
        with p.open("rb") as fh:
            hdr = fh.read(8)
            if hdr == PNG_SIG:
                fh.seek(max(0, sz - 16))
                return PNG_IEND in fh.read(16)
            if hdr[:2] == b"\xff\xd8":
                fh.seek(max(0, sz - 16))
                return b"\xff\xd9" in fh.read(16)
        return False
    except OSError:
        return False


def run_preflight(acts, fps, blender_override=None, final_dir=DEFAULT_FINAL_DIR, ext=".png"):
    log("=== PREFLIGHT & BOUNDARY INTEGRITY CHECK ===")
    blender_bin = find_blender(blender_override)
    if not blender_bin:
        raise RuntimeError("Blender executable not found in PATH, BLENDER_BIN, or _tools/blender!")
    if not AUDIO_MASTER.is_file():
        raise RuntimeError(f"Master audio not found: {AUDIO_MASTER}")

    ffmpeg_exe = find_ffmpeg()
    ffprobe_exe = find_ffprobe()
    if not ffmpeg_exe:
        raise RuntimeError("ffmpeg executable not found in PATH, imageio_ffmpeg, or _tools!")
    if not ffprobe_exe:
        raise RuntimeError("ffprobe executable not found in PATH or workspace tools!")
    log(f"Blender : {blender_bin}")
    log(f"FFmpeg  : {ffmpeg_exe}")
    log(f"FFprobe : {ffprobe_exe}")

    usage = shutil.disk_usage(str(PROJECT_ROOT))
    free_gb = usage.free / (1024.0 ** 3)
    log(f"Free disk on drive: {free_gb:.2f} GB (required >= {MIN_FREE_DISK_GB:.1f} GB)")
    if free_gb < MIN_FREE_DISK_GB:
        raise RuntimeError(f"Insufficient disk space: {free_gb:.2f} GB < {MIN_FREE_DISK_GB:.1f} GB")

    with wave.open(str(AUDIO_MASTER), "rb") as w:
        ch, bits, sr, n_samp = w.getnchannels(), w.getsampwidth() * 8, w.getframerate(), w.getnframes()
    dur_s = n_samp / float(sr)
    expected_total = int(round(dur_s * fps))
    log(f"Master Audio: {ch}ch {bits}-bit {sr}Hz | duration={dur_s:.6f}s | exact frames@{fps}fps={expected_total}")

    for ac in acts:
        sp = Path(ac["script"])
        if not sp.is_file():
            raise RuntimeError(f"Missing render script: {sp}")
        txt = sp.read_text(encoding="utf-8")
        for tok in ("--start-frame", "--end-frame", "--frame-start", "--frame-end", "--out-dir", "--skip-existing", "--quality"):
            if tok not in txt:
                raise RuntimeError(f"Script {sp} missing required CLI flag {tok}")
        # Guard against off-by-one TOTAL_FRAMES-1 clamp on Acts whose timeline includes fr == TOTAL_FRAMES (Act2, Act3)!
        if ac["act"] in ("Act2", "Act3") and "min(TOTAL_FRAMES - 1, FRAME_END)" in txt:
            raise RuntimeError(
                f"Off-by-one frame clamp detected in {sp}: {ac['act']} requires fr={ac['frame_end']} (TOTAL_FRAMES) "
                f"at {fps}fps, but script clamps at TOTAL_FRAMES - 1!"
            )
        Path(ac["out_dir"]).mkdir(parents=True, exist_ok=True)
    Path(final_dir).mkdir(parents=True, exist_ok=True)

    manifest = build_timeline_manifest(acts, fps, ext=ext)
    if len(manifest) != expected_total:
        raise RuntimeError(f"Timeline length mismatch: {len(manifest)} != {expected_total}")

    seen_paths = set()
    max_drift_ms = 0.0
    max_dt_allowed = (1.35 / float(fps)) + 0.002
    prev = None
    for item in manifest:
        if item["path"] in seen_paths:
            raise RuntimeError(f"Duplicate frame path in timeline: {item['path']}")
        seen_paths.add(item["path"])
        drift_ms = abs(item["ts_s"] - item["global_ts_s"]) * 1000.0
        if drift_ms > max_drift_ms:
            max_drift_ms = drift_ms
        if prev is not None:
            dt = item["ts_s"] - prev["ts_s"]
            if dt <= 0.002:
                raise RuntimeError(
                    f"Non-monotonic / overlap boundary: {prev['act']} f{prev['fr']} ({prev['ts_s']:.4f}s) "
                    f"-> {item['act']} f{item['fr']} ({item['ts_s']:.4f}s), dt={dt:.4f}s"
                )
            if dt > max_dt_allowed:
                raise RuntimeError(
                    f"Gap > {max_dt_allowed:.4f}s detected: {prev['act']} f{prev['fr']} ({prev['ts_s']:.4f}s) "
                    f"-> {item['act']} f{item['fr']} ({item['ts_s']:.4f}s), dt={dt:.4f}s"
                )
            if prev["act"] != item["act"]:
                log(
                    f"  Seam {prev['act']} -> {item['act']}: "
                    f"f{prev['fr']} ({prev['ts_s']:.4f}s) -> f{item['fr']} ({item['ts_s']:.4f}s) "
                    f"| dt=+{dt:.4f}s ({dt*fps:.2f}f) | OK"
                )
        prev = item

    counts = {ac["act"]: (ac["frame_end"] - ac["frame_start"] + 1) for ac in acts}
    log(
        f"Timeline verified: {counts} -> TOTAL={len(manifest)} frames "
        f"({len(manifest)/float(fps):.6f}s) | max A/V drift={max_drift_ms:.2f} ms | ZERO overlaps/gaps"
    )
    return blender_bin, ffmpeg_exe, ffprobe_exe, manifest


# ---------------------------------------------------------------------------
# CHUNKED SUBPROCESS RENDERING WITH CROSS-OS RAM MONITORING
# ---------------------------------------------------------------------------
def run_blender_chunk(blender_bin, act_cfg, fr_s, fr_e, quality, fps, engine="cycles", skip_existing=True, worker_tag="", res_str=None):
    cmd = [
        blender_bin,
        "-b",
        "-P",
        act_cfg["script"],
        "--",
        "--mode", "seq",
        "--engine", str(engine),
        "--quality", quality,
        "--fps", str(fps),
        "--seq-fps", str(fps),
        "--start-frame", str(fr_s),
        "--end-frame", str(fr_e),
        "--out-dir", act_cfg["out_dir"],
    ]
    if res_str:
        cmd.extend(["--res", str(res_str)])
    if skip_existing:
        cmd.append("--skip-existing")
    else:
        cmd.append("--overwrite")

    t0 = time.time()
    proc = subprocess.Popen(
        cmd,
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    tail_lines = []
    w_pfx = f"[{worker_tag}]" if worker_tag else ""

    def _drain():
        assert proc.stdout is not None
        for line in proc.stdout:
            s = line.rstrip()
            if s:
                tail_lines.append(s)
                if len(tail_lines) > 40:
                    tail_lines.pop(0)
                if (
                    "[RENDER_CFG]" in s
                    or "_SEQ]" in s
                    or "_SEQ_DONE" in s
                    or "Error" in s
                    or "Traceback" in s
                ):
                    log(f"    {w_pfx}[{act_cfg['act']}] {s}")

    reader = threading.Thread(target=_drain, daemon=True)
    reader.start()

    peak_ws_mb = 0.0
    while proc.poll() is None:
        ws = sample_process_peak_ws_mb(proc.pid)
        if ws > peak_ws_mb:
            peak_ws_mb = ws
        time.sleep(0.25)

    ws = sample_process_peak_ws_mb(proc.pid)
    if ws > peak_ws_mb:
        peak_ws_mb = ws

    reader.join(timeout=10.0)
    elapsed = time.time() - t0
    rc = proc.returncode
    if rc != 0:
        err_tail = "\n".join(tail_lines[-20:])
        raise RuntimeError(
            f"Blender chunk failed for {act_cfg['act']} [{fr_s}..{fr_e}] (rc={rc}):\n{err_tail}"
        )
    return elapsed, peak_ws_mb


def count_completed_frames(manifest):
    return sum(1 for item in manifest if is_valid_png_fast(item["path"], item["min_bytes"]))


def render_all_acts(blender_bin, acts, manifest, quality, fps, engine="cycles", chunk_size=150, only_acts=None, workers=1, res_str=None, ext=".png"):
    chunk_size = max(1, int(chunk_size))
    workers = max(1, int(workers))
    expected_total = len(manifest)
    stats = load_stats()
    overall_t0 = time.time()
    session_state = {"rendered": 0, "render_sec": 0.0}

    pending_jobs = []
    for act_cfg in acts:
        act_name = act_cfg["act"]
        if only_acts and act_name not in only_acts:
            log(f"Skipping {act_name} (excluded by --only-acts)")
            continue

        Path(act_cfg["out_dir"]).mkdir(parents=True, exist_ok=True)
        stats["acts"].setdefault(
            act_name,
            {
                "expected_frames": act_cfg["frame_end"] - act_cfg["frame_start"] + 1,
                "rendered_this_pipeline": 0,
                "elapsed_sec": 0.0,
                "peak_ws_mb": 0.0,
                "chunks": [],
            },
        )

        removed_bad = 0
        for fr in range(act_cfg["frame_start"], act_cfg["frame_end"] + 1):
            _, fpath, _, min_bytes = expected_frame_info(act_cfg, fr, fps, ext=ext)
            if os.path.isfile(fpath) and not is_valid_png_fast(fpath, min_bytes):
                try:
                    os.remove(fpath)
                    removed_bad += 1
                except OSError:
                    pass
        if removed_bad:
            log(f"[{act_name}] Removed {removed_bad} corrupt/partial frame(s) for clean re-render")

        all_frs = list(range(act_cfg["frame_start"], act_cfg["frame_end"] + 1))
        slots = [all_frs[i : i + chunk_size] for i in range(0, len(all_frs), chunk_size)]
        log(f"=== {act_name}: {len(all_frs)} frames across {len(slots)} chunk(s) (max {chunk_size}f/proc, workers={workers}) ===")

        for ci, slot in enumerate(slots, start=1):
            missing = [
                fr for fr in slot
                if not is_valid_png_fast(expected_frame_info(act_cfg, fr, fps, ext=ext)[1], expected_frame_info(act_cfg, fr, fps, ext=ext)[3])
            ]
            if not missing:
                log(f"[{act_name}] Chunk {ci}/{len(slots)} [f{slot[0]:04d}..f{slot[-1]:04d}]: 100% present -> SKIP")
                continue
            pending_jobs.append((act_cfg, ci, len(slots), slot, missing))

    def _exec_job(job_idx, job):
        act_cfg, ci, n_slots, slot, missing = job
        act_name = act_cfg["act"]
        sub_s, sub_e = missing[0], missing[-1]
        w_tag = f"W{(job_idx % workers) + 1}" if workers > 1 else ""
        log(
            f"[{act_name}] Chunk {ci}/{n_slots} [f{sub_s:04d}..f{sub_e:04d}] "
            f"({len(missing)} missing of {len(slot)}) -> spawning fresh Blender{' ' + w_tag if w_tag else ''}..."
        )
        elapsed, peak_ws = run_blender_chunk(
            blender_bin, act_cfg, sub_s, sub_e, quality, fps, engine=engine, skip_existing=True, worker_tag=w_tag, res_str=res_str
        )

        still_missing = [
            fr for fr in slot
            if not is_valid_png_fast(expected_frame_info(act_cfg, fr, fps, ext=ext)[1], expected_frame_info(act_cfg, fr, fps, ext=ext)[3])
        ]
        if still_missing:
            raise RuntimeError(
                f"[{act_name}] Chunk {ci} completed but {len(still_missing)} frame(s) still missing/invalid: "
                f"{still_missing[:10]}"
            )

        with _STATE_LOCK:
            session_state["rendered"] += len(missing)
            session_state["render_sec"] += elapsed
            act_stat = stats["acts"][act_name]
            act_stat["rendered_this_pipeline"] += len(missing)
            act_stat["elapsed_sec"] = round(act_stat["elapsed_sec"] + elapsed, 2)
            act_stat["peak_ws_mb"] = round(max(act_stat["peak_ws_mb"], peak_ws), 1)
            act_stat["chunks"].append({
                "slot": f"{slot[0]:04d}-{slot[-1]:04d}",
                "rendered": len(missing),
                "elapsed_sec": round(elapsed, 2),
                "peak_ws_mb": round(peak_ws, 1),
            })
            save_stats(stats)

            done_total = count_completed_frames(manifest)
            rem_total = expected_total - done_total
            wall_s = max(0.5, time.time() - overall_t0)
            eff_fps = session_state["rendered"] / wall_s
            eta_min = (rem_total / max(0.01, eff_fps)) / 60.0
            log(
                f"[{act_name}] Chunk {ci}/{n_slots} DONE in {elapsed:.1f}s "
                f"({elapsed/max(1,len(missing)):.2f}s/f) | PeakRAM={peak_ws:.1f} MB | "
                f"Progress={done_total}/{expected_total} ({done_total*100.0/expected_total:.1f}%) | "
                f"Throughput={eff_fps:.2f} f/s | ETA={eta_min:.1f}m"
            )

    if pending_jobs:
        if workers == 1:
            for ji, job in enumerate(pending_jobs):
                _exec_job(ji, job)
        else:
            log(f"=== PARALLEL DISPATCH: {len(pending_jobs)} pending chunk(s) across {workers} concurrent Blender workers ===")
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(_exec_job, ji, job) for ji, job in enumerate(pending_jobs)]
                for fut in concurrent.futures.as_completed(futs):
                    fut.result()

    total_wall = time.time() - overall_t0
    log(f"=== ALL REQUESTED ACTS COMPLETE in {total_wall/60.0:.2f}m ===")
    return stats


# ---------------------------------------------------------------------------
# FULL FRAME PIXEL/CORRUPTION INTEGRITY AUDIT
# ---------------------------------------------------------------------------
def verify_all_frames_pixel_integrity(blender_bin, acts, manifest, quality, fps, expected_w, expected_h, engine="cycles", res_str=None):
    from PIL import Image, ImageStat

    log(f"=== FULL {len(manifest)}-FRAME CORRUPT / BLANK FRAME VERIFICATION ===")
    act_map = {ac["act"]: ac for ac in acts}
    bad_frames = []

    def _check_one(item):
        fp = item["path"]
        if not os.path.isfile(fp):
            return "missing"
        sz = os.path.getsize(fp)
        if sz <= item["min_bytes"]:
            return f"too_small({sz}B<={item['min_bytes']}B)"
        try:
            with Image.open(fp) as im:
                if im.size != (expected_w, expected_h):
                    return f"bad_res({im.size})"
                rgb = im.convert("RGB")
                st = ImageStat.Stat(rgb)
                mean_luma = sum(st.mean) / 3.0
                std_luma = sum(st.stddev) / 3.0
                max_px = max(e[1] for e in st.extrema)
                is_intentional_dark = (3.44 <= item["ts_s"] <= 3.61) or (item["ts_s"] >= 87.40)
                if not is_intentional_dark:
                    if max_px < 4 or mean_luma < 0.8:
                        return f"blank_black(mean={mean_luma:.2f},max={max_px})"
                    if mean_luma > 252.0 and std_luma < 1.5:
                        return f"blank_white(mean={mean_luma:.2f},std={std_luma:.2f})"
                    if std_luma < 0.7:
                        return f"flat_solid(std={std_luma:.2f})"
        except Exception as exc:
            return f"decode_error({exc})"
        return None

    for idx, item in enumerate(manifest):
        err = _check_one(item)
        if err is not None:
            bad_frames.append((item, err))
        if (idx + 1) % 500 == 0 or idx == len(manifest) - 1:
            log(f"  Verified {idx+1}/{len(manifest)} frames (bad so far: {len(bad_frames)})")

    if bad_frames:
        log(f"WARNING: Found {len(bad_frames)} suspect frame(s); attempting targeted single-frame re-render...")
        still_bad = []
        for item, err in bad_frames:
            log(f"  Re-rendering {item['act']} f{item['fr']} ({item['ts_s']:.2f}s) due to {err}")
            try:
                if os.path.isfile(item["path"]):
                    os.remove(item["path"])
            except OSError:
                pass
            run_blender_chunk(blender_bin, act_map[item["act"]], item["fr"], item["fr"], quality, fps, engine=engine, skip_existing=False, res_str=res_str)
            err2 = _check_one(item)
            if err2 is not None:
                still_bad.append((item, err2))
        if still_bad:
            sample_str = "; ".join(f"{it['act']}/f{it['fr']}({e})" for it, e in still_bad[:10])
            raise RuntimeError(f"Frame integrity FAILED ({len(still_bad)} unrecoverable): {sample_str}")

    log(f"Frame integrity PASSED: {len(manifest)}/{len(manifest)} frames valid ({expected_w}x{expected_h}, 0 corrupt, 0 blank)!")


# ---------------------------------------------------------------------------
# ORDERED STAGING + FFMPEG MASTERING + FFPROBE VERIFICATION
# ---------------------------------------------------------------------------
def stage_ordered_frames(manifest, ordered_dir, ext=".png"):
    ordered_p = Path(ordered_dir)
    if ordered_p.is_dir():
        shutil.rmtree(str(ordered_p))
    ordered_p.mkdir(parents=True, exist_ok=True)
    for idx, item in enumerate(manifest, start=1):
        dst = ordered_p / f"frame_{idx:05d}{ext}"
        try:
            os.link(item["path"], str(dst))
        except OSError:
            shutil.copy2(item["path"], str(dst))
    staged = len(list(ordered_p.iterdir()))
    if staged != len(manifest):
        raise RuntimeError(f"Staged frame count mismatch: {staged} != {len(manifest)}")
    log(f"Staged {staged} ordered frames in {ordered_p}")


def run_ffmpeg_mastering(ffmpeg_exe, ordered_dir, final_dir, fps, out_w, out_h, out_tag, ext=".png"):
    final_p = Path(final_dir)
    final_p.mkdir(parents=True, exist_ok=True)
    mkv_out = final_p / f"YOASOBI_Yoru_ni_Kakeru_3D_{out_tag}_FLAC.mkv"
    mp4_out = final_p / f"YOASOBI_Yoru_ni_Kakeru_3D_{out_tag}_MP4.mp4"
    seq_pattern = str(Path(ordered_dir) / f"frame_%05d{ext}")

    vf_chain = (
        f"scale={out_w}:{out_h}:flags=lanczos:out_color_matrix=bt709:out_range=tv,"
        "format=yuv420p,"
        "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
    )

    log(f"=== FFMPEG MASTER 1/2: {out_w}x{out_h}@{fps}fps libx264 CRF 16 + Lossless FLAC (MKV) ===")
    cmd_mkv = [
        ffmpeg_exe, "-y",
        "-framerate", str(fps),
        "-i", seq_pattern,
        "-i", str(AUDIO_MASTER),
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", vf_chain,
        "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-r", str(fps),
        "-color_range", "tv", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-c:a", "flac", "-compression_level", "8",
        str(mkv_out),
    ]
    t0 = time.time()
    res1 = subprocess.run(cmd_mkv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    if res1.returncode != 0:
        raise RuntimeError(f"FFmpeg MKV encode failed (rc={res1.returncode}):\n{res1.stdout[-2500:]}")
    log(f"MKV encode DONE in {time.time()-t0:.1f}s -> {mkv_out} ({mkv_out.stat().st_size/(1024*1024):.2f} MB)")

    log("=== FFMPEG MASTER 2/2: Stream-Copy Video + AAC 320k + faststart (MP4) ===")
    cmd_mp4 = [
        ffmpeg_exe, "-y",
        "-i", str(mkv_out),
        "-map", "0:v:0", "-map", "0:a:0",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "320k",
        "-movflags", "+faststart",
        str(mp4_out),
    ]
    t1 = time.time()
    res2 = subprocess.run(cmd_mp4, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    if res2.returncode != 0:
        raise RuntimeError(f"FFmpeg MP4 mux failed (rc={res2.returncode}):\n{res2.stdout[-2500:]}")
    log(f"MP4 mux DONE in {time.time()-t1:.1f}s -> {mp4_out} ({mp4_out.stat().st_size/(1024*1024):.2f} MB)")
    return str(mkv_out), str(mp4_out)


def probe_video_file(ffprobe_exe, path):
    cmd = [ffprobe_exe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {res.stderr}")
    return json.loads(res.stdout)


def verify_deliverables(ffprobe_exe, mkv_out, mp4_out, ordered_dir, expect_w, expect_h, expect_fps):
    log("=== POST-RENDER FFPROBE VERIFICATION ===")
    results = {}

    for label, path, expect_acodec in [
        ("MKV_FLAC", mkv_out, "flac"),
        ("MP4_AAC", mp4_out, "aac"),
    ]:
        p = Path(path)
        if not p.is_file() or p.stat().st_size < 1024 * 1024:
            raise RuntimeError(f"{label} missing or unexpectedly tiny: {path}")
        info = probe_video_file(ffprobe_exe, path)
        v_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
        a_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
        if not v_streams or not a_streams:
            raise RuntimeError(f"{label} missing video or audio stream!")
        vs, as_ = v_streams[0], a_streams[0]
        fmt = info.get("format", {})
        dur = float(fmt.get("duration", 0.0))
        w, h = int(vs.get("width", 0)), int(vs.get("height", 0))
        r_fps = vs.get("r_frame_rate", "")
        avg_fps_str = vs.get("avg_frame_rate", "")

        def _parse_fps(s):
            if "/" in s:
                n, d = s.split("/", 1)
                return float(n) / max(1.0, float(d))
            return float(s) if s else 0.0

        fps_val = _parse_fps(avg_fps_str) or _parse_fps(r_fps)
        vcodec = vs.get("codec_name", "")
        acodec = as_.get("codec_name", "")
        sr = int(as_.get("sample_rate", 0))
        ch = int(as_.get("channels", 0))
        sz_mb = p.stat().st_size / (1024.0 * 1024.0)

        assert w == expect_w and h == expect_h, f"{label} resolution {w}x{h} != {expect_w}x{expect_h}"
        assert abs(fps_val - float(expect_fps)) < 0.1, f"{label} fps {avg_fps_str}/{r_fps} ({fps_val:.3f}) != {expect_fps}"
        assert 87.90 <= dur <= 88.10, f"{label} duration {dur:.3f}s not ~88.00s"
        assert vcodec == "h264", f"{label} video codec {vcodec} != h264"
        assert acodec == expect_acodec, f"{label} audio codec {acodec} != {expect_acodec}"
        assert sr == 48000 and ch == 2, f"{label} audio {sr}Hz/{ch}ch invalid"

        results[label] = {
            "path": str(p),
            "size_mb": round(sz_mb, 2),
            "duration_sec": round(dur, 4),
            "video": {
                "codec": vcodec, "width": w, "height": h, "r_frame_rate": r_fps,
                "pix_fmt": vs.get("pix_fmt"), "color_space": vs.get("color_space"),
                "color_primaries": vs.get("color_primaries"), "color_transfer": vs.get("color_transfer"),
                "nb_frames": vs.get("nb_frames"),
            },
            "audio": {
                "codec": acodec, "sample_rate": sr, "channels": ch,
                "bits_per_raw_sample": as_.get("bits_per_raw_sample"), "bit_rate": as_.get("bit_rate"),
            },
        }
        log(
            f"  [PASS] {label}: {w}x{h} @ {r_fps} | {dur:.3f}s | {vcodec} ({vs.get('color_space')}) | "
            f"audio={acodec} {sr}Hz {ch}ch | {sz_mb:.2f} MB"
        )

    if Path(ordered_dir).is_dir():
        shutil.rmtree(str(ordered_dir), ignore_errors=True)
        log(f"Cleaned temporary staging folder: {ordered_dir}")

    return results


def main():
    global LOG_PATH, STATS_PATH
    parser = argparse.ArgumentParser(description="Cross-OS Chunked Full-Sequence Renderer & FFmpeg Masterer (Acts I-IV)")
    parser.add_argument("--quality", type=str, default="colab_final", choices=sorted(QUALITY_SPECS.keys()), help="Quality preset")
    parser.add_argument("--engine", type=str, default="cycles", choices=("cycles", "eevee"), help="Render engine (default cycles for restored Cycles Act I-III + Colab T4 GPU)")
    parser.add_argument("--fps", type=int, default=None, help="Override FPS (default 30 for motion_preview/colab_preview, 60 for colab_final, 24 for legacy)")
    parser.add_argument("--res", type=str, default="", help="Optional resolution override WxH (e.g. 640x360 or 854x480 for fast motion_preview)")
    parser.add_argument("--out-dir", type=str, default="", help="Override base sequence output directory")
    parser.add_argument("--final-dir", type=str, default="", help="Override final video directory")
    parser.add_argument("--blender-bin", type=str, default="", help="Explicit path to Blender executable")
    parser.add_argument("--preflight-only", action="store_true", help="Run preflight & boundary checks only")
    parser.add_argument("--skip-render", action="store_true", help="Skip Blender rendering; verify & master directly")
    parser.add_argument("--only-acts", type=str, default="", help="Comma-separated acts to render, e.g. Act1,Act2")
    parser.add_argument("--chunk-size", type=int, default=None, help="Max frames per Blender subprocess")
    parser.add_argument("--workers", type=int, default=1, help="Parallel Blender workers (e.g. 2-3 for motion_preview on Colab Tesla T4)")
    args = parser.parse_args()

    qspec = QUALITY_SPECS[args.quality]
    fps = args.fps if args.fps is not None else qspec["fps"]
    ext = qspec.get("ext", ".png")
    res_override_str = args.res.strip() if args.res else None
    if res_override_str:
        _rw, _rh = map(int, res_override_str.lower().split("x"))
    else:
        _rw, _rh = qspec["w"], qspec["h"]
    chunk_size = args.chunk_size if args.chunk_size is not None else qspec["chunk"]
    seq_root = Path(args.out_dir).resolve() if args.out_dir else (DEFAULT_SEQ_ROOT / args.quality)
    final_dir = Path(args.final_dir).resolve() if args.final_dir else DEFAULT_FINAL_DIR
    ordered_dir = seq_root / f"ordered_{fps}fps"
    LOG_PATH = seq_root / "master_render.log"
    STATS_PATH = seq_root / "render_stats.json"
    report_path = final_dir / f"mastering_report_{args.quality}.json"

    acts = build_act_specs(fps, seq_root)
    t_start_all = time.time()
    blender_bin, ffmpeg_exe, ffprobe_exe, manifest = run_preflight(
        acts, fps, blender_override=args.blender_bin or None, final_dir=final_dir, ext=ext
    )

    if args.preflight_only:
        done = count_completed_frames(manifest)
        log(f"PREFLIGHT COMPLETE ({args.quality} @ {_rw}x{_rh} {fps}fps, ext={ext}, workers={args.workers}). Existing valid frames: {done}/{len(manifest)}")
        return 0

    only_acts = set(x.strip() for x in args.only_acts.split(",") if x.strip()) if args.only_acts else None

    stats = load_stats()
    if not args.skip_render:
        stats = render_all_acts(
            blender_bin, acts, manifest, args.quality, fps,
            engine=args.engine, chunk_size=chunk_size, only_acts=only_acts, workers=args.workers,
            res_str=res_override_str, ext=ext,
        )

    if only_acts is not None and not args.skip_render:
        log(f"Subset render complete for {sorted(only_acts)}. Run without --only-acts to assemble & master.")
        return 0

    render_w, render_h = _rw, _rh
    out_w = 1920 if (args.quality in ("colab_final", "final") and not res_override_str) else render_w
    out_h = 1080 if (args.quality in ("colab_final", "final") and not res_override_str) else render_h

    verify_all_frames_pixel_integrity(blender_bin, acts, manifest, args.quality, fps, render_w, render_h, engine=args.engine, res_str=res_override_str)
    stage_ordered_frames(manifest, ordered_dir, ext=ext)
    mkv_out, mp4_out = run_ffmpeg_mastering(ffmpeg_exe, ordered_dir, final_dir, fps, out_w, out_h, qspec["out_tag"], ext=ext)
    probe_results = verify_deliverables(ffprobe_exe, mkv_out, mp4_out, ordered_dir, out_w, out_h, fps)

    total_elapsed = time.time() - t_start_all
    report = {
        "completed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "quality": args.quality,
        "fps": fps,
        "total_pipeline_elapsed_sec": round(total_elapsed, 2),
        "total_frames_verified": len(manifest),
        "acts_stats": stats.get("acts", {}),
        "deliverables": probe_results,
    }
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    log("=== MASTER PIPELINE COMPLETE (ALL CHECKS PASS) ===")
    log(f"Report saved: {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
