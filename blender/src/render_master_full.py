#!/usr/bin/env python3
"""
Master Chunked Full-Sequence Render Orchestrator & FFmpeg Mastering Pipeline
Project: YOASOBI — "Yoru ni Kakeru" 3D MMG (Acts I–IV, 88.000s @ 24 fps = 2,112 frames)

Guardrails:
- BLENDER_EEVEE_NEXT, 1280x720, 24 fps, 14 TAA samples, use_motion_blur=False, use_persistent_data=False
- Fresh Blender subprocess per <=100 frames (WorkingSet stays < 1.5 GB on 8 GB RAM / Intel Iris Xe)
- 100% resume-safe: validates PNG signature + IEND trailer + size threshold; skips completed frames/chunks
- Zero duplicate/missing frames across Act I -> II -> III -> IV boundaries (exact 2,112 frames = 88.000s)
- FFmpeg mastering:
    1) renders/final/YOASOBI_Yoru_ni_Kakeru_3D_1080p_FLAC.mkv  (Lanczos 1080p libx264 CRF 16 bt709 + lossless 24-bit/48kHz FLAC)
    2) renders/final/YOASOBI_Yoru_ni_Kakeru_3D_1080p_MP4.mp4   (-c:v copy from MKV + AAC 320k + faststart)
"""

import argparse
import ctypes
from ctypes import wintypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import wave


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BLENDER_DIR = os.path.dirname(SCRIPT_DIR)
PROJECT_ROOT = os.path.dirname(BLENDER_DIR)
WORKSPACE_ROOT = os.path.dirname(PROJECT_ROOT)

BLENDER_BIN = os.path.join(WORKSPACE_ROOT, "_tools", "blender", "blender.exe")
AUDIO_MASTER = os.path.join(PROJECT_ROOT, "audio", "audio_v3.wav")
SEQ_ROOT = os.path.join(PROJECT_ROOT, "renders", "seq")
ORDERED_DIR = os.path.join(SEQ_ROOT, "ordered_2112")
FINAL_DIR = os.path.join(PROJECT_ROOT, "renders", "final")
STATS_PATH = os.path.join(SEQ_ROOT, "render_stats.json")
LOG_PATH = os.path.join(SEQ_ROOT, "master_render.log")
REPORT_PATH = os.path.join(FINAL_DIR, "mastering_report.json")

FPS = 24
EXPECTED_W = 1280
EXPECTED_H = 720
EXPECTED_TOTAL_FRAMES = 2112
MIN_FREE_DISK_GB = 8.0
DEFAULT_CHUNK_SIZE = 100

MKV_OUT = os.path.join(FINAL_DIR, "YOASOBI_Yoru_ni_Kakeru_3D_1080p_FLAC.mkv")
MP4_OUT = os.path.join(FINAL_DIR, "YOASOBI_Yoru_ni_Kakeru_3D_1080p_MP4.mp4")

# Exact verified Act I–IV boundary mapping at 24 fps:
#   Act1: fr   0..532 -> 533 frames (00.0000s .. 22.1667s)
#   Act2: fr   0..432 -> 433 frames (22.2000s .. 40.2000s) | seam dt = +0.0333s (0.8f)
#   Act3: fr   1..655 -> 655 frames (40.2417s .. 67.4917s) | seam dt = +0.0417s (1.0f)
#   Act4: fr   1..491 -> 491 frames (67.5417s .. 87.9583s) | seam dt = +0.0500s (1.2f)
#   TOTAL = 533 + 433 + 655 + 491 = 2,112 frames exact = 88.000000s (max A/V drift <= 8.33 ms)
ACTS = [
    {
        "act": "Act1",
        "script": os.path.join(PROJECT_ROOT, "blender", "src", "render.py"),
        "out_dir": os.path.join(PROJECT_ROOT, "renders", "seq", "act1"),
        "t_start": 0.00,
        "frame_start": 0,
        "frame_end": 532,
        "prefix_offset": 1,
    },
    {
        "act": "Act2",
        "script": os.path.join(PROJECT_ROOT, "blender", "src", "render_act2.py"),
        "out_dir": os.path.join(PROJECT_ROOT, "renders", "seq", "act2"),
        "t_start": 22.20,
        "frame_start": 0,
        "frame_end": 432,
        "prefix_offset": 1,
    },
    {
        "act": "Act3",
        "script": os.path.join(PROJECT_ROOT, "blender", "src", "render_act3.py"),
        "out_dir": os.path.join(PROJECT_ROOT, "renders", "seq", "act3"),
        "t_start": 40.20,
        "frame_start": 1,
        "frame_end": 655,
        "prefix_offset": 0,
    },
    {
        "act": "Act4",
        "script": os.path.join(PROJECT_ROOT, "blender", "src", "render_act4.py"),
        "out_dir": os.path.join(PROJECT_ROOT, "renders", "seq", "act4"),
        "t_start": 67.50,
        "frame_start": 1,
        "frame_end": 491,
        "prefix_offset": 0,
    },
]

PNG_SIG = b"\x89PNG\r\n\x1a\n"
PNG_IEND = b"IEND\xaeB`\x82"


# ---------------------------------------------------------------------------
# LOGGING & PERSISTENT STATS
# ---------------------------------------------------------------------------
def log(msg):
    ts = time.strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        os.makedirs(SEQ_ROOT, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def load_stats():
    if os.path.isfile(STATS_PATH):
        try:
            with open(STATS_PATH, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            pass
    return {"acts": {}, "runs": []}


def save_stats(stats):
    os.makedirs(SEQ_ROOT, exist_ok=True)
    tmp = STATS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(stats, fh, indent=2)
    os.replace(tmp, STATS_PATH)


# ---------------------------------------------------------------------------
# WINDOWS PEAK WORKING SET MONITOR (ctypes GetProcessMemoryInfo)
# ---------------------------------------------------------------------------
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


_psapi = ctypes.WinDLL("psapi", use_last_error=True) if os.name == "nt" else None
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None
if _kernel32 is not None:
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
if _psapi is not None:
    _psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
        wintypes.DWORD,
    ]
    _psapi.GetProcessMemoryInfo.restype = wintypes.BOOL


def sample_process_peak_ws_mb(pid):
    if _kernel32 is None or _psapi is None:
        return 0.0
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


# ---------------------------------------------------------------------------
# TOOL DISCOVERY (FFMPEG / FFPROBE)
# ---------------------------------------------------------------------------
def _test_exe(path, arg="-version"):
    if not path or not os.path.isfile(path) or os.path.getsize(path) < 1024:
        return False
    try:
        res = subprocess.run(
            [path, arg],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=15,
            check=False,
        )
        return res.returncode == 0
    except Exception:
        return False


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
        os.path.join(WORKSPACE_ROOT, "_tools", "ffmpeg", "bin", "ffmpeg.exe"),
        os.path.join(WORKSPACE_ROOT, "_tools", "ffmpeg.exe"),
        os.path.join(WORKSPACE_ROOT, "02-Sakihokore", "mograph", "engine", "bin", "ffmpeg.exe"),
        os.path.join(WORKSPACE_ROOT, "01-Yoru-ni-Kakeru", "hyperframes", "node_modules", "ffmpeg-static", "ffmpeg.exe"),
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
        os.path.join(WORKSPACE_ROOT, "_tools", "ffmpeg", "bin", "ffprobe.exe"),
        os.path.join(WORKSPACE_ROOT, "_tools", "ffprobe.exe"),
        os.path.join(WORKSPACE_ROOT, "02-Sakihokore", "mograph", "engine", "bin", "ffprobe.exe"),
        os.path.join(WORKSPACE_ROOT, "01-Yoru-ni-Kakeru", "hyperframes", "node_modules", "ffprobe-static", "bin", "win32", "x64", "ffprobe.exe"),
    ])
    for c in candidates:
        if _test_exe(c):
            return c
    return None


# ---------------------------------------------------------------------------
# TIMELINE & PNG VALIDATION
# ---------------------------------------------------------------------------
def expected_frame_info(act_cfg, fr):
    prefix = fr + act_cfg["prefix_offset"]
    ts_s = act_cfg["t_start"] + fr / float(FPS)
    fname = f"{prefix:03d}_{ts_s:05.2f}s_f{fr:03d}.png"
    fpath = os.path.join(act_cfg["out_dir"], fname)
    # Final intentional fade-to-black frames (t >= 87.50s) compress heavily in PNG (<10 KB legitimately)
    min_bytes = 2048 if ts_s >= 87.50 else 10240
    return fname, fpath, ts_s, min_bytes


def build_timeline_manifest():
    manifest = []
    global_idx = 0
    for act_cfg in ACTS:
        for fr in range(act_cfg["frame_start"], act_cfg["frame_end"] + 1):
            fname, fpath, ts_s, min_bytes = expected_frame_info(act_cfg, fr)
            manifest.append({
                "global_idx": global_idx,
                "act": act_cfg["act"],
                "fr": fr,
                "ts_s": ts_s,
                "global_ts_s": global_idx / float(FPS),
                "fname": fname,
                "path": fpath,
                "min_bytes": min_bytes,
            })
            global_idx += 1
    return manifest


def is_valid_png_fast(fpath, min_bytes=10240):
    if not os.path.isfile(fpath):
        return False
    try:
        sz = os.path.getsize(fpath)
        if sz <= min_bytes:
            return False
        with open(fpath, "rb") as fh:
            head = fh.read(8)
            if head != PNG_SIG:
                return False
            fh.seek(max(0, sz - 16))
            tail = fh.read(16)
            if PNG_IEND not in tail:
                return False
        return True
    except OSError:
        return False


def run_preflight():
    log("=== PREFLIGHT & BOUNDARY INTEGRITY CHECK ===")
    if not os.path.isfile(BLENDER_BIN):
        raise RuntimeError(f"Blender executable not found: {BLENDER_BIN}")
    if not os.path.isfile(AUDIO_MASTER):
        raise RuntimeError(f"Master audio not found: {AUDIO_MASTER}")

    ffmpeg_exe = find_ffmpeg()
    ffprobe_exe = find_ffprobe()
    if not ffmpeg_exe:
        raise RuntimeError("ffmpeg executable not found in PATH, imageio_ffmpeg, or _tools!")
    if not ffprobe_exe:
        raise RuntimeError("ffprobe executable not found in PATH or workspace tools!")
    log(f"Blender : {BLENDER_BIN}")
    log(f"FFmpeg  : {ffmpeg_exe}")
    log(f"FFprobe : {ffprobe_exe}")

    # Disk space check
    usage = shutil.disk_usage(PROJECT_ROOT)
    free_gb = usage.free / (1024.0 ** 3)
    log(f"Free disk on drive: {free_gb:.2f} GB (required >= {MIN_FREE_DISK_GB:.1f} GB)")
    if free_gb < MIN_FREE_DISK_GB:
        raise RuntimeError(f"Insufficient disk space: {free_gb:.2f} GB < {MIN_FREE_DISK_GB:.1f} GB")

    # Audio master duration check
    with wave.open(AUDIO_MASTER, "rb") as w:
        ch = w.getnchannels()
        bits = w.getsampwidth() * 8
        sr = w.getframerate()
        n_samp = w.getnframes()
    dur_s = n_samp / float(sr)
    audio_frames_24 = int(round(dur_s * FPS))
    log(f"Master Audio: {ch}ch {bits}-bit {sr}Hz | duration={dur_s:.6f}s | exact frames@{FPS}fps={audio_frames_24}")
    if audio_frames_24 != EXPECTED_TOTAL_FRAMES:
        raise RuntimeError(f"Audio frame count mismatch: {audio_frames_24} != {EXPECTED_TOTAL_FRAMES}")

    # Script presence & CLI check
    for ac in ACTS:
        if not os.path.isfile(ac["script"]):
            raise RuntimeError(f"Missing render script: {ac['script']}")
        with open(ac["script"], "r", encoding="utf-8") as fh:
            txt = fh.read()
        for tok in ("--frame-start", "--frame-end", "--out-dir", "--skip-existing"):
            if tok not in txt:
                raise RuntimeError(f"Script {ac['script']} missing required CLI flag {tok}")
        os.makedirs(ac["out_dir"], exist_ok=True)
    os.makedirs(FINAL_DIR, exist_ok=True)

    # Timeline & boundary monotonicity audit
    manifest = build_timeline_manifest()
    if len(manifest) != EXPECTED_TOTAL_FRAMES:
        raise RuntimeError(f"Timeline length mismatch: {len(manifest)} != {EXPECTED_TOTAL_FRAMES}")

    seen_paths = set()
    max_drift_ms = 0.0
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
            if dt <= 0.005:
                raise RuntimeError(
                    f"Non-monotonic / overlap boundary: {prev['act']} f{prev['fr']} ({prev['ts_s']:.4f}s) "
                    f"-> {item['act']} f{item['fr']} ({item['ts_s']:.4f}s), dt={dt:.4f}s"
                )
            if dt > 0.055:
                raise RuntimeError(
                    f"Gap > 0.055s detected: {prev['act']} f{prev['fr']} ({prev['ts_s']:.4f}s) "
                    f"-> {item['act']} f{item['fr']} ({item['ts_s']:.4f}s), dt={dt:.4f}s"
                )
            if prev["act"] != item["act"]:
                log(
                    f"  Seam {prev['act']} -> {item['act']}: "
                    f"f{prev['fr']} ({prev['ts_s']:.4f}s) -> f{item['fr']} ({item['ts_s']:.4f}s) "
                    f"| dt=+{dt:.4f}s ({dt*FPS:.2f}f) | OK"
                )
        prev = item

    counts = {ac["act"]: (ac["frame_end"] - ac["frame_start"] + 1) for ac in ACTS}
    log(
        f"Timeline verified: {counts} -> TOTAL={len(manifest)} frames "
        f"({len(manifest)/FPS:.6f}s) | max A/V drift={max_drift_ms:.2f} ms | ZERO overlaps/gaps"
    )
    return ffmpeg_exe, ffprobe_exe, manifest


# ---------------------------------------------------------------------------
# CHUNKED SUBPROCESS RENDERING WITH RAM MONITORING
# ---------------------------------------------------------------------------
def run_blender_chunk(act_cfg, fr_s, fr_e, skip_existing=True):
    cmd = [
        BLENDER_BIN,
        "-b",
        "-P",
        act_cfg["script"],
        "--",
        "--mode", "seq",
        "--engine", "eevee",
        "--preset", "final",
        "--fps", str(FPS),
        "--seq-fps", str(FPS),
        "--frame-start", str(fr_s),
        "--frame-end", str(fr_e),
        "--out-dir", act_cfg["out_dir"],
    ]
    if skip_existing:
        cmd.append("--skip-existing")

    t0 = time.time()
    proc = subprocess.Popen(
        cmd,
        cwd=PROJECT_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    tail_lines = []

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
                    log(f"    [{act_cfg['act']}] {s}")

    reader = threading.Thread(target=_drain, daemon=True)
    reader.start()

    peak_ws_mb = 0.0
    while proc.poll() is None:
        ws = sample_process_peak_ws_mb(proc.pid)
        if ws > peak_ws_mb:
            peak_ws_mb = ws
        time.sleep(0.25)

    # Final sample before handle closes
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
    done = 0
    for item in manifest:
        if is_valid_png_fast(item["path"], item["min_bytes"]):
            done += 1
    return done


def render_all_acts(manifest, chunk_size=DEFAULT_CHUNK_SIZE, only_acts=None):
    chunk_size = max(1, min(int(chunk_size), DEFAULT_CHUNK_SIZE))
    stats = load_stats()
    overall_t0 = time.time()
    session_rendered = 0
    session_render_sec = 0.0

    for act_cfg in ACTS:
        act_name = act_cfg["act"]
        if only_acts and act_name not in only_acts:
            log(f"Skipping {act_name} (excluded by --only-acts)")
            continue

        os.makedirs(act_cfg["out_dir"], exist_ok=True)
        act_stat = stats["acts"].setdefault(
            act_name,
            {
                "expected_frames": act_cfg["frame_end"] - act_cfg["frame_start"] + 1,
                "rendered_this_pipeline": 0,
                "elapsed_sec": 0.0,
                "peak_ws_mb": 0.0,
                "chunks": [],
            },
        )

        # Clean any truncated/corrupt partial PNGs before planning chunks
        removed_bad = 0
        for fr in range(act_cfg["frame_start"], act_cfg["frame_end"] + 1):
            _, fpath, _, min_bytes = expected_frame_info(act_cfg, fr)
            if os.path.isfile(fpath) and not is_valid_png_fast(fpath, min_bytes):
                try:
                    os.remove(fpath)
                    removed_bad += 1
                except OSError:
                    pass
        if removed_bad:
            log(f"[{act_name}] Removed {removed_bad} corrupt/partial PNG(s) for clean re-render")

        # Build fixed <=chunk_size slots
        all_frs = list(range(act_cfg["frame_start"], act_cfg["frame_end"] + 1))
        slots = [all_frs[i : i + chunk_size] for i in range(0, len(all_frs), chunk_size)]
        log(f"=== {act_name}: {len(all_frs)} frames across {len(slots)} chunk(s) (max {chunk_size}f/proc) ===")

        for ci, slot in enumerate(slots, start=1):
            missing = []
            for fr in slot:
                _, fpath, _, min_bytes = expected_frame_info(act_cfg, fr)
                if not is_valid_png_fast(fpath, min_bytes):
                    missing.append(fr)

            if not missing:
                log(f"[{act_name}] Chunk {ci}/{len(slots)} [f{slot[0]:03d}..f{slot[-1]:03d}]: 100% present -> SKIP")
                continue

            sub_s, sub_e = missing[0], missing[-1]
            log(
                f"[{act_name}] Chunk {ci}/{len(slots)} [f{sub_s:03d}..f{sub_e:03d}] "
                f"({len(missing)} missing of {len(slot)}) -> spawning fresh Blender..."
            )
            elapsed, peak_ws = run_blender_chunk(act_cfg, sub_s, sub_e, skip_existing=True)

            # Verify every frame in slot is now valid
            still_missing = []
            for fr in slot:
                _, fpath, _, min_bytes = expected_frame_info(act_cfg, fr)
                if not is_valid_png_fast(fpath, min_bytes):
                    still_missing.append(fr)
            if still_missing:
                raise RuntimeError(
                    f"[{act_name}] Chunk {ci} completed but {len(still_missing)} frame(s) still missing/invalid: "
                    f"{still_missing[:10]}"
                )

            session_rendered += len(missing)
            session_render_sec += elapsed
            act_stat["rendered_this_pipeline"] += len(missing)
            act_stat["elapsed_sec"] = round(act_stat["elapsed_sec"] + elapsed, 2)
            act_stat["peak_ws_mb"] = round(max(act_stat["peak_ws_mb"], peak_ws), 1)
            act_stat["chunks"].append({
                "slot": f"{slot[0]:03d}-{slot[-1]:03d}",
                "rendered": len(missing),
                "elapsed_sec": round(elapsed, 2),
                "peak_ws_mb": round(peak_ws, 1),
            })
            save_stats(stats)

            done_total = count_completed_frames(manifest)
            rem_total = EXPECTED_TOTAL_FRAMES - done_total
            avg_spf = session_render_sec / max(1, session_rendered)
            eta_min = (rem_total * avg_spf) / 60.0
            log(
                f"[{act_name}] Chunk {ci}/{len(slots)} DONE in {elapsed:.1f}s "
                f"({elapsed/max(1,len(missing)):.2f}s/f) | PeakWS={peak_ws:.1f} MB | "
                f"Progress={done_total}/{EXPECTED_TOTAL_FRAMES} ({done_total*100.0/EXPECTED_TOTAL_FRAMES:.1f}%) | "
                f"ETA={eta_min:.1f}m"
            )

    total_wall = time.time() - overall_t0
    log(f"=== ALL REQUESTED ACTS COMPLETE in {total_wall/60.0:.2f}m ===")
    return stats


# ---------------------------------------------------------------------------
# FULL 2,112-FRAME PIXEL/CORRUPTION INTEGRITY AUDIT
# ---------------------------------------------------------------------------
def verify_all_frames_pixel_integrity(manifest):
    from PIL import Image, ImageStat

    log("=== FULL 2,112-FRAME CORRUPT / BLANK FRAME VERIFICATION ===")
    act_map = {ac["act"]: ac for ac in ACTS}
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
                if im.size != (EXPECTED_W, EXPECTED_H):
                    return f"bad_res({im.size})"
                rgb = im.convert("RGB")
                st = ImageStat.Stat(rgb)
                mean_luma = sum(st.mean) / 3.0
                std_luma = sum(st.stddev) / 3.0
                extrema = st.extrema
                max_px = max(e[1] for e in extrema)
                # Intentional dark beats:
                # 1) YouTube post-spinner black buffer beat (3.44s..3.61s) before 1K apartment enters at 3.62s
                # 2) Finale fade-to-black tail (t >= 87.40s)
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
        if (idx + 1) % 400 == 0 or idx == len(manifest) - 1:
            log(f"  Verified {idx+1}/{len(manifest)} frames (bad so far: {len(bad_frames)})")

    # Auto-heal single bad frames once before failing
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
            run_blender_chunk(act_map[item["act"]], item["fr"], item["fr"], skip_existing=False)
            err2 = _check_one(item)
            if err2 is not None:
                still_bad.append((item, err2))
        if still_bad:
            sample_str = "; ".join(f"{it['act']}/f{it['fr']}({e})" for it, e in still_bad[:10])
            raise RuntimeError(f"Frame integrity FAILED ({len(still_bad)} unrecoverable): {sample_str}")

    log("Frame integrity PASSED: 2112/2112 frames valid (1280x720, 0 corrupt, 0 blank)!")


# ---------------------------------------------------------------------------
# ORDERED HARDLINK STAGING + FFMPEG MASTERING + FFPROBE VERIFICATION
# ---------------------------------------------------------------------------
def stage_ordered_frames(manifest):
    if os.path.isdir(ORDERED_DIR):
        shutil.rmtree(ORDERED_DIR)
    os.makedirs(ORDERED_DIR, exist_ok=True)
    for idx, item in enumerate(manifest, start=1):
        dst = os.path.join(ORDERED_DIR, f"frame_{idx:04d}.png")
        try:
            os.link(item["path"], dst)
        except OSError:
            shutil.copy2(item["path"], dst)
    staged = len(os.listdir(ORDERED_DIR))
    if staged != EXPECTED_TOTAL_FRAMES:
        raise RuntimeError(f"Staged frame count mismatch: {staged} != {EXPECTED_TOTAL_FRAMES}")
    log(f"Staged {staged} ordered hardlinked frames in {ORDERED_DIR}")


def run_ffmpeg_mastering(ffmpeg_exe):
    os.makedirs(FINAL_DIR, exist_ok=True)
    seq_pattern = os.path.join(ORDERED_DIR, "frame_%04d.png")

    # 1. Master MKV: 1080p Lanczos BT.709 H.264 CRF 16 + Lossless 24-bit/48kHz FLAC
    log("=== FFMPEG MASTER 1/2: 1080p libx264 CRF 16 + Lossless FLAC (MKV) ===")
    cmd_mkv = [
        ffmpeg_exe,
        "-y",
        "-framerate", str(FPS),
        "-i", seq_pattern,
        "-i", AUDIO_MASTER,
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-vf", "scale=1920:1080:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
        "-c:v", "libx264",
        "-crf", "16",
        "-preset", "medium",
        "-r", str(FPS),
        "-color_range", "tv",
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
        "-colorspace", "bt709",
        "-c:a", "flac",
        "-compression_level", "8",
        MKV_OUT,
    ]
    t0 = time.time()
    res1 = subprocess.run(cmd_mkv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    if res1.returncode != 0:
        raise RuntimeError(f"FFmpeg MKV encode failed (rc={res1.returncode}):\n{res1.stdout[-2500:]}")
    log(f"MKV encode DONE in {time.time()-t0:.1f}s -> {MKV_OUT} ({os.path.getsize(MKV_OUT)/(1024*1024):.2f} MB)")

    # 2. Deliverable MP4: Stream-copy video (-c:v copy) from MKV + AAC 320k + faststart
    log("=== FFMPEG MASTER 2/2: Stream-Copy Video + AAC 320k + faststart (MP4) ===")
    cmd_mp4 = [
        ffmpeg_exe,
        "-y",
        "-i", MKV_OUT,
        "-map", "0:v:0",
        "-map", "0:a:0",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "320k",
        "-movflags", "+faststart",
        MP4_OUT,
    ]
    t1 = time.time()
    res2 = subprocess.run(cmd_mp4, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    if res2.returncode != 0:
        raise RuntimeError(f"FFmpeg MP4 mux failed (rc={res2.returncode}):\n{res2.stdout[-2500:]}")
    log(f"MP4 mux DONE in {time.time()-t1:.1f}s -> {MP4_OUT} ({os.path.getsize(MP4_OUT)/(1024*1024):.2f} MB)")


def probe_video_file(ffprobe_exe, path):
    cmd = [
        ffprobe_exe,
        "-v", "error",
        "-show_format",
        "-show_streams",
        "-of", "json",
        path,
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {res.stderr}")
    return json.loads(res.stdout)


def verify_deliverables(ffprobe_exe):
    log("=== POST-RENDER FFPROBE VERIFICATION ===")
    results = {}

    for label, path, expect_acodec in [
        ("MKV_FLAC", MKV_OUT, "flac"),
        ("MP4_AAC", MP4_OUT, "aac"),
    ]:
        if not os.path.isfile(path) or os.path.getsize(path) < 1024 * 1024:
            raise RuntimeError(f"{label} missing or unexpectedly tiny: {path}")
        info = probe_video_file(ffprobe_exe, path)
        v_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
        a_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
        if not v_streams or not a_streams:
            raise RuntimeError(f"{label} missing video or audio stream!")
        vs = v_streams[0]
        as_ = a_streams[0]
        fmt = info.get("format", {})
        dur = float(fmt.get("duration", 0.0))
        w = int(vs.get("width", 0))
        h = int(vs.get("height", 0))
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
        sz_mb = os.path.getsize(path) / (1024.0 * 1024.0)

        assert w == 1920 and h == 1080, f"{label} resolution {w}x{h} != 1920x1080"
        assert abs(fps_val - 24.0) < 0.05, f"{label} fps {avg_fps_str} / {r_fps} ({fps_val:.3f}) != 24.0"
        assert 87.90 <= dur <= 88.10, f"{label} duration {dur:.3f}s not ~88.00s"
        assert vcodec == "h264", f"{label} video codec {vcodec} != h264"
        assert acodec == expect_acodec, f"{label} audio codec {acodec} != {expect_acodec}"
        assert sr == 48000 and ch == 2, f"{label} audio {sr}Hz/{ch}ch invalid"

        summary = {
            "path": path,
            "size_mb": round(sz_mb, 2),
            "duration_sec": round(dur, 4),
            "video": {
                "codec": vcodec,
                "width": w,
                "height": h,
                "r_frame_rate": r_fps,
                "pix_fmt": vs.get("pix_fmt"),
                "color_space": vs.get("color_space"),
                "color_primaries": vs.get("color_primaries"),
                "color_transfer": vs.get("color_transfer"),
                "nb_frames": vs.get("nb_frames"),
            },
            "audio": {
                "codec": acodec,
                "sample_rate": sr,
                "channels": ch,
                "bits_per_raw_sample": as_.get("bits_per_raw_sample"),
                "bit_rate": as_.get("bit_rate"),
            },
        }
        results[label] = summary
        log(
            f"  [PASS] {label}: {w}x{h} @ {r_fps} | {dur:.3f}s | {vcodec} ({vs.get('color_space')}) | "
            f"audio={acodec} {sr}Hz {ch}ch (bits={as_.get('bits_per_raw_sample')}, br={as_.get('bit_rate')}) | "
            f"{sz_mb:.2f} MB"
        )

    # Cleanup temporary hardlink folder (actual PNGs remain intact in renders/seq/act1..act4)
    if os.path.isdir(ORDERED_DIR):
        shutil.rmtree(ORDERED_DIR, ignore_errors=True)
        log(f"Cleaned temporary hardlink staging folder: {ORDERED_DIR}")

    return results


def main():
    parser = argparse.ArgumentParser(description="Master Chunked Full-Sequence Renderer & FFmpeg Masterer (Acts I-IV)")
    parser.add_argument("--preflight-only", action="store_true", help="Run preflight & boundary integrity checks only")
    parser.add_argument("--skip-render", action="store_true", help="Skip Blender rendering; verify frames & run FFmpeg mastering")
    parser.add_argument("--only-acts", type=str, default="", help="Comma-separated acts to render, e.g. Act1,Act2")
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE, help="Max frames per Blender subprocess (<=100)")
    args = parser.parse_args()

    t_start_all = time.time()
    ffmpeg_exe, ffprobe_exe, manifest = run_preflight()

    if args.preflight_only:
        done = count_completed_frames(manifest)
        log(f"PREFLIGHT COMPLETE. Existing valid frames: {done}/{EXPECTED_TOTAL_FRAMES}")
        return 0

    only_acts = set(x.strip() for x in args.only_acts.split(",") if x.strip()) if args.only_acts else None

    stats = load_stats()
    if not args.skip_render:
        stats = render_all_acts(manifest, chunk_size=args.chunk_size, only_acts=only_acts)

    # If rendering only a subset of acts, stop before full-movie mastering
    if only_acts is not None and not args.skip_render:
        log(f"Subset render complete for {sorted(only_acts)}. Run without --only-acts to assemble & master.")
        return 0

    verify_all_frames_pixel_integrity(manifest)
    stage_ordered_frames(manifest)
    run_ffmpeg_mastering(ffmpeg_exe)
    probe_results = verify_deliverables(ffprobe_exe)

    total_elapsed = time.time() - t_start_all
    report = {
        "completed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_pipeline_elapsed_sec": round(total_elapsed, 2),
        "total_frames_verified": EXPECTED_TOTAL_FRAMES,
        "acts_stats": stats.get("acts", {}),
        "deliverables": probe_results,
    }
    with open(REPORT_PATH, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)

    log("=== MASTER PIPELINE COMPLETE (ALL CHECKS PASS) ===")
    log(f"Report saved: {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
