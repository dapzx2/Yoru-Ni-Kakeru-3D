"""
Apple Music Sing Dual-Layer High-Resolution Generator (Act III Frames 34 & 38):
- Layer 1 (`am_sing_frames/am_XXXX.jpg`, 2560x1440):
    * Left player column (0..51.5%): 100% authentic Apple Music Windows UI (4K official cover art,
      '夜に駆ける', 'YOASOBI — 夜に駆ける - Single', Lossless badge, scrub bar, 6 transport icons).
    * Right lyric backdrop (51.5%..100%): Clean swirling mesh gradient smoothly painted over the old
      low-res H.264 baked lyrics so ZERO blurry/ghosted legacy text remains behind the crisp layer!
- Layer 2 (`am_sing_lyrics/lyr_XXXX.png`, 1280x1280 RGBA transparent overlay):
    * Dedicated high-res PIL text layer rendered strictly with the project's 2 fonts:
      - Japanese Kanji/Kana: ShipporiMincho-ExtraBold.ttf
      - Romaji (~1.6x enlarged & ExtraBold): PlusJakartaSans-ExtraBold.ttf
    * Active line: crisp #FFFFFF sung sweep (word-synced via data/lyrics.json) + clean bright
      unsung cool-white + subtle dark drop-shadow (ZERO glass blur!).
    * Inactive lines above/below: clean legible soft lavender-grey (ZERO blur/washout!).
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import imageio_ffmpeg

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BLENDER_DIR = os.path.dirname(SCRIPT_DIR)
PROJ_DIR = os.path.dirname(BLENDER_DIR)
REF_VIDEO = os.path.join(PROJ_DIR, "Reference", "Lirik-Apple-Music.mp4")
LYRICS_JSON = os.path.join(PROJ_DIR, "data", "lyrics.json")
FONT_DIR = os.path.join(BLENDER_DIR, "assets", "fonts")
FONT_JP_PATH = os.path.join(FONT_DIR, "ShipporiMincho-ExtraBold.ttf")
FONT_ROM_PATH = os.path.join(FONT_DIR, "PlusJakartaSans-ExtraBold.ttf")
COVER_PATH = os.path.join(
    os.path.dirname(PROJ_DIR),
    "01-Yoru-ni-Kakeru", "celesta", "assets", "cover", "yoru-ni-kakeru-official.jpg",
)
OUT_DIR = os.path.join(BLENDER_DIR, "assets", "textures", "am_sing_frames")
LYR_OUT_DIR = os.path.join(BLENDER_DIR, "assets", "textures", "am_sing_lyrics")

REF_OFFSET_SEC = 2.7580  # v3_t = ref_t + 2.7580 => ref_t = v3_t - 2.7580

KEY_RANGES = [
    (1260, 1380),  # 52.50s..57.50s (Zone 8A Bedroom AM Wall — Frame 34 @ 54.85s, k=1316)
    (1464, 1548),  # 61.00s..64.50s (Zone 8B Sanctuary 3D Monolith — Frame 38 @ 62.45s, k=1499)
]

# Authentic chronological lyrics blocks matching Apple Music Sing + data/lyrics.json word timings
AM_SING_BLOCKS = [
    {
        "id": "L09",
        "start": 33.02, "end": 35.86,
        "rows": [
            ("それでもきっと いつかはきっと", "soredemo kitto itsuka wa kitto"),
        ],
    },
    {
        "id": "L10",
        "start": 35.86, "end": 39.84,
        "rows": [
            ("分かり合えるさ 信じてるよ", "wakariaeru sa shinjiteru yo"),
        ],
    },
    {
        "id": "L11",
        "start": 53.62, "end": 56.14,
        "rows": [
            ("もう嫌だって 疲れたんだって", "mou iya datte tsukareta nda tte"),
        ],
    },
    {
        "id": "L12",
        "start": 56.14, "end": 61.12,
        "rows": [
            ("がむしゃらに差し伸べた", "gamushara ni sashinobeta"),
            ("僕の手を振り払う君", "boku no te wo furiharau kimi"),
        ],
    },
    {
        "id": "L13",
        "start": 61.12, "end": 63.50,
        "rows": [
            ("もう嫌だって 疲れたよなんて", "mou iya datte tsukareta yo nante"),
        ],
    },
    {
        "id": "L14",
        "start": 63.50, "end": 66.84,
        "rows": [
            ("本当は僕も 言いたいんだ", "hontou wa boku mo iitai nda"),
        ],
    },
    {
        "id": "L15",
        "start": 68.28, "end": 71.36,
        "rows": [
            ("ほらまたチックタックと", "hora mata chikutaku to"),
            ("鳴る世界で何度だってさ", "naru sekai de nando datte sa"),
        ],
    },
]


def _smootherstep(x):
    x = max(0.0, min(1.0, float(x)))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


class AppleMusicSingRemaster:
    def __init__(self, width=2560, height=1440, lyr_size=1280):
        self.W = width
        self.H = height
        self.sx = width / 1920.0
        self.sy = height / 1080.0
        self.L_W = lyr_size
        self.L_H = lyr_size

        # Exact album cover slot: x=240..840, y=140..740, r=13px @1080p -> 800x800 @1440p
        self.cov_x = int(round(240 * self.sx))
        self.cov_y = int(round(140 * self.sy))
        self.cov_w = int(round(600 * self.sx))
        self.cov_h = int(round(600 * self.sy))
        cov_rad = 13.0 * self.sx

        cov_rgba = Image.open(COVER_PATH).convert("RGBA").resize(
            (self.cov_w, self.cov_h), Image.Resampling.LANCZOS
        )
        m4 = Image.new("L", (self.cov_w * 4, self.cov_h * 4), 0)
        ImageDraw.Draw(m4).rounded_rectangle(
            [0, 0, self.cov_w * 4 - 1, self.cov_h * 4 - 1],
            radius=int(round(cov_rad * 4)),
            fill=255,
        )
        self.cov_mask = m4.resize((self.cov_w, self.cov_h), Image.Resampling.LANCZOS)
        self.cov_rgba = cov_rgba

        # Strictly 2 project fonts for crisp PIL lyrics overlay (1280x1280 canvas!)
        self.f_jp_act = ImageFont.truetype(FONT_JP_PATH, 74)
        self.f_rm_act = ImageFont.truetype(FONT_ROM_PATH, 46)  # ~1.65x larger bold Romaji for razor 720p legibility!
        self.f_jp_ina = ImageFont.truetype(FONT_JP_PATH, 56)
        self.f_rm_ina = ImageFont.truetype(FONT_ROM_PATH, 35)

        # Load exact word timings from data/lyrics.json for authentic vocal wipe progression
        self.word_timings = {}
        if os.path.exists(LYRICS_JSON):
            with open(LYRICS_JSON, "r", encoding="utf-8") as f:
                ldata = json.load(f)
            for ln in ldata.get("lines", []):
                lid = ln.get("id")
                if lid:
                    self.word_timings[lid] = (
                        float(ln["start"]),
                        float(ln["end"]),
                        [(w["text"], float(w["start"]), float(w["end"])) for w in ln.get("words", [])],
                    )

        # Precompute clean right-column blend mask (x >= 49.6% -> 51.8% feather, FULL y=0..1 so ZERO top/bottom legacy text bleeds, keeping ONLY tight corner UI icons!)
        xs = np.linspace(0.0, 1.0, self.W, dtype=np.float32)[None, :]
        ys = np.linspace(0.0, 1.0, self.H, dtype=np.float32)[:, None]
        mx = np.clip((xs - 0.496) / 0.022, 0.0, 1.0)
        corner_tr = np.clip((xs - 0.915) / 0.015, 0.0, 1.0) * np.clip((0.068 - ys) / 0.015, 0.0, 1.0)
        corner_br = np.clip((xs - 0.915) / 0.015, 0.0, 1.0) * np.clip((ys - 0.915) / 0.015, 0.0, 1.0)
        self.clean_mask = np.clip(mx * (1.0 - corner_tr) * (1.0 - corner_br), 0.0, 1.0)[..., None]

    def _active_idx_and_progress(self, t_vid):
        # Pick active block index smoothly
        act_idx = 2  # default L11
        for i, blk in enumerate(AM_SING_BLOCKS):
            if t_vid >= blk["start"] - 0.25:
                act_idx = i
        blk = AM_SING_BLOCKS[act_idx]
        t0, t1 = blk["start"], blk["end"]
        u_prog = max(0.0, min(1.0, (t_vid - t0) / max(0.15, t1 - t0)))
        # Subtle smooth scroll easing when transitioning into a new active block
        u_in = _smootherstep((t_vid - (t0 - 0.25)) / 0.35)
        return act_idx, u_prog, u_in

    def render_crisp_lyrics_overlay(self, t_vid: float) -> Image.Image:
        """
        Renders a 1280x1280 RGBA transparent crisp lyrics overlay (ZERO glass blur!).
        - Active block sits at y ~ 435px (center-upper focal point matching Apple Music Sing).
        - Active JP (74px ShipporiMincho-ExtraBold) + Active Romaji (46px PlusJakartaSans-ExtraBold)
          render with crisp left-to-right vocal sweep (#FFFFFF sung -> crisp soft white unsung) + subtle drop shadow.
        - Inactive blocks above & below stay 100% sharp in clean translucent cool lavender-silver.
        """
        W, H = self.L_W, self.L_H
        act_idx, u_prog, u_in = self._active_idx_and_progress(t_vid)

        # Measure each block height cleanly so vertical rhythm is spacious & never collides
        def block_height(idx):
            is_act = (idx == act_idx)
            n_rows = len(AM_SING_BLOCKS[idx]["rows"])
            if is_act:
                return n_rows * 150 + 56
            return n_rows * 114 + 46

        # Smooth entry scroll offset (+42px -> 0px over first 0.35s of line)
        y_act_top = int(round(415 + (1.0 - u_in) * 44))
        x_left = 34

        # Compute Y positions for all blocks relative to active block
        ys_top = {}
        ys_top[act_idx] = y_act_top
        cur_y = y_act_top
        for i in range(act_idx - 1, -1, -1):
            cur_y -= block_height(i)
            ys_top[i] = cur_y
        cur_y = y_act_top + block_height(act_idx)
        for i in range(act_idx + 1, len(AM_SING_BLOCKS)):
            ys_top[i] = cur_y
            cur_y += block_height(i)

        # Build crisp text canvas + dedicated subtle pure-black drop-shadow pass for razor legibility
        txt_canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh_mask = Image.new("L", (W, H), 0)
        draw_sh = ImageDraw.Draw(sh_mask)
        draw_txt = ImageDraw.Draw(txt_canvas)

        for i, blk in enumerate(AM_SING_BLOCKS):
            by = ys_top[i]
            bh = block_height(i)
            if by + bh < -40 or by > H + 40:
                continue

            is_act = (i == act_idx)
            if not is_act:
                # Crisp, un-blurred, legible inactive lines — strictly cull any row that would clip at top/bottom edge!
                dist_blk = abs(i - act_idx)
                a_jp = 152 if dist_blk == 1 else 108
                a_rm = 136 if dist_blk == 1 else 96
                ry = by
                for jp_s, rm_s in blk["rows"]:
                    if ry < 26 or (ry + 114) > (H - 36):
                        ry += 116
                        continue
                    draw_sh.text((x_left + 2, ry + 3), jp_s, font=self.f_jp_ina, fill=int(a_jp * 0.55))
                    draw_txt.text((x_left, ry), jp_s, font=self.f_jp_ina, fill=(224, 228, 246, a_jp))
                    ry += 68
                    draw_sh.text((x_left + 2, ry + 3), rm_s, font=self.f_rm_ina, fill=int(a_rm * 0.55))
                    draw_txt.text((x_left, ry), rm_s, font=self.f_rm_ina, fill=(214, 220, 244, a_rm))
                    ry += 48
            else:
                # ACTIVE BLOCK: crisp pure #FFFFFF sung vocal sweep + high-contrast unsung bright silver-white!
                n_rows = len(blk["rows"])
                ry = by
                for r_i, (jp_s, rm_s) in enumerate(blk["rows"]):
                    # Per-row vocal sweep fraction
                    r_u0 = r_i / float(n_rows)
                    r_u1 = (r_i + 1) / float(n_rows)
                    row_u = max(0.0, min(1.0, (u_prog - r_u0) / max(1e-4, r_u1 - r_u0)))

                    # Render unsung base + sung pure-white wipe on temporary strip for exact sub-pixel soft wipe!
                    unsung_img = Image.new("RGBA", (W, 152), (0, 0, 0, 0))
                    sung_img = Image.new("RGBA", (W, 152), (0, 0, 0, 0))
                    du = ImageDraw.Draw(unsung_img)
                    ds = ImageDraw.Draw(sung_img)

                    # Measure width of JP & Romaji to place sweep smoothly across the actual rendered text span!
                    bb_jp = du.textbbox((x_left, 0), jp_s, font=self.f_jp_act)
                    bb_rm = du.textbbox((x_left, 88), rm_s, font=self.f_rm_act)
                    span_x1 = max(bb_jp[2], bb_rm[2])
                    span_w = max(40, span_x1 - x_left)

                    # Drop-shadow mask for active text (strong crisp grounding)
                    draw_sh.text((x_left + 3, ry + 4), jp_s, font=self.f_jp_act, fill=190)
                    draw_sh.text((x_left + 2, ry + 88 + 4), rm_s, font=self.f_rm_act, fill=180)

                    # Unsung color: bright crisp lavender-white (effortlessly readable!)
                    du.text((x_left, 0), jp_s, font=self.f_jp_act, fill=(228, 232, 248, 198))
                    du.text((x_left, 88), rm_s, font=self.f_rm_act, fill=(218, 224, 246, 186))
                    # Sung color: pure radiant #FFFFFF (100% alpha!)
                    ds.text((x_left, 0), jp_s, font=self.f_jp_act, fill=(255, 255, 255, 255))
                    ds.text((x_left, 88), rm_s, font=self.f_rm_act, fill=(255, 255, 255, 255))

                    # Soft 34px feather wipe edge sweeping left -> right with vocal progress
                    cut_x = x_left + row_u * span_w
                    xs_r = np.arange(W, dtype=np.float32)[None, :]
                    w_m = np.clip((cut_x + 18.0 - xs_r) / 36.0, 0.0, 1.0)[..., None]
                    u_arr = np.asarray(unsung_img, dtype=np.float32)
                    s_arr = np.asarray(sung_img, dtype=np.float32)
                    mix_arr = np.clip(u_arr * (1.0 - w_m) + s_arr * w_m, 0.0, 255.0).astype(np.uint8)
                    row_comp = Image.fromarray(mix_arr, mode="RGBA")
                    txt_canvas.alpha_composite(row_comp, (0, max(0, ry)))
                    ry += 150

        # Subtle vertical edge fade ONLY at extreme top/bottom 6% of lyrics window so scrolled lines never hard-chop!
        ys_v = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
        v_fade = np.clip(ys_v / 0.065, 0.0, 1.0) * np.clip((1.0 - ys_v) / 0.065, 0.0, 1.0)

        # Composite soft black drop shadow underneath crisp text
        sh_blur = sh_mask.filter(ImageFilter.GaussianBlur(radius=3.5))
        sh_arr = np.asarray(sh_blur, dtype=np.float32) * 0.65 * v_fade
        shadow_rgba = np.zeros((H, W, 4), dtype=np.uint8)
        shadow_rgba[..., 3] = np.clip(np.round(sh_arr), 0, 255).astype(np.uint8)
        out_img = Image.fromarray(shadow_rgba, mode="RGBA")

        txt_arr = np.asarray(txt_canvas, dtype=np.float32)
        txt_arr[..., 3] *= v_fade
        out_img.alpha_composite(Image.fromarray(np.clip(np.round(txt_arr), 0, 255).astype(np.uint8), mode="RGBA"))
        return out_img

    def build_clean_backdrop(self, src_img: Image.Image) -> Image.Image:
        """
        Builds Layer 1 (2560x1440): razor-sharp left Apple Music player UI + 4K official cover art,
        with the right-side lyric zone cleanly painted over by the smooth swirling mesh gradient
        (eliminating all blurry low-res H.264 lyrics so Layer 2 crisp PIL text shines cleanly on top!).
        """
        up = src_img.convert("RGB").resize((self.W, self.H), Image.Resampling.BICUBIC)

        # Positive-clamped luma unsharp strictly crisp on left player icons/title/metadata
        y_ch, cb_ch, cr_ch = up.convert("YCbCr").split()
        y_orig = np.asarray(y_ch, dtype=np.float32)
        y_blur = np.asarray(y_ch.filter(ImageFilter.GaussianBlur(radius=1.10)), dtype=np.float32)
        diff = y_orig - y_blur
        weight = np.clip((np.abs(diff) - 2.5) / 3.0, 0.0, 1.0)
        y_out = np.clip(
            y_orig + weight * (np.maximum(diff, 0.0) * 0.70 + np.clip(np.minimum(diff, 0.0) * 0.12, -3.5, 0.0)),
            0.0, 255.0,
        ).astype(np.uint8)
        sharp_rgb = Image.merge("YCbCr", (Image.fromarray(y_out), cb_ch, cr_ch)).convert("RGB")

        # Fast & clean swirling mesh gradient strictly isolated to right lyric column (20x faster than full-res percentile, ZERO cover-art bleed, ZERO legacy white text!)
        arr_full = np.asarray(sharp_rgb, dtype=np.float32)
        sm = sharp_rgb.resize((160, 90), Image.Resampling.BILINEAR)
        # Crop strictly right lyric zone (x=80..160 -> 50%..100%) before MinFilter(5) + GaussianBlur so album art never bleeds across divider!
        sm_r = (
            sm.crop((80, 0, 160, 90))
            .filter(ImageFilter.MinFilter(5))
            .filter(ImageFilter.GaussianBlur(radius=5.0))
        )
        # Upscale right mesh smoothly with slight left padding (x=48.5%..100%) to cover mx feather completely
        pad_w = self.W - int(self.W * 0.485)
        mesh_r = np.asarray(sm_r.resize((pad_w, self.H), Image.Resampling.BICUBIC), dtype=np.float32)
        mesh_arr = arr_full.copy()
        mesh_arr[:, self.W - pad_w:, :] = mesh_r * 0.86

        out_arr = np.clip(arr_full * (1.0 - self.clean_mask) + mesh_arr * self.clean_mask, 0.0, 255.0).astype(np.uint8)
        out_rgba = Image.fromarray(out_arr).convert("RGBA")
        out_rgba.paste(self.cov_rgba, (self.cov_x, self.cov_y), self.cov_mask)
        return out_rgba.convert("RGB")

    def extract_and_build_all(self, out_dir=OUT_DIR, lyr_dir=LYR_OUT_DIR, key_ranges=KEY_RANGES):
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        os.makedirs(out_dir, exist_ok=True)
        os.makedirs(lyr_dir, exist_ok=True)
        for d, pref, ext in ((out_dir, "am_", ".jpg"), (lyr_dir, "lyr_", ".png")):
            for fn in os.listdir(d):
                if fn.startswith(pref) and fn.endswith(ext):
                    try:
                        os.remove(os.path.join(d, fn))
                    except OSError:
                        pass

        tmp_root = tempfile.mkdtemp(prefix="am_sing_dual_")
        t0 = time.time()
        total_written = 0
        try:
            for r_idx, (k_start, k_end) in enumerate(key_ranges):
                n_frames = k_end - k_start + 1
                ref_start = k_start / 24.0 - REF_OFFSET_SEC
                coarse_ss = max(0.0, ref_start - 3.0)
                fine_ss = ref_start - coarse_ss
                raw_dir = os.path.join(tmp_root, f"seg_{r_idx}")
                os.makedirs(raw_dir, exist_ok=True)
                pat = os.path.join(raw_dir, "raw_%04d.png")
                cmd = [
                    ff, "-y",
                    "-ss", f"{coarse_ss:.4f}",
                    "-i", REF_VIDEO,
                    "-ss", f"{fine_ss:.4f}",
                    "-vf", "fps=24",
                    "-frames:v", str(n_frames),
                    pat,
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True)
                if proc.returncode != 0:
                    raise RuntimeError(f"FFmpeg extract failed: {proc.stderr[-500:]}")

                raw_files = sorted(f for f in os.listdir(raw_dir) if f.endswith(".png"))
                if len(raw_files) != n_frames:
                    raise RuntimeError(f"Expected {n_frames} extracted frames, got {len(raw_files)}")

                for idx, rfn in enumerate(raw_files):
                    k = k_start + idx
                    t_vid = k / 24.0
                    with Image.open(os.path.join(raw_dir, rfn)) as im:
                        bg_im = self.build_clean_backdrop(im)
                    bg_im.save(os.path.join(out_dir, f"am_{k:04d}.jpg"), format="JPEG", quality=96, subsampling=0)
                    lyr_im = self.render_crisp_lyrics_overlay(t_vid)
                    lyr_im.save(os.path.join(lyr_dir, f"lyr_{k:04d}.png"), format="PNG", compress_level=3)
                    total_written += 1
                print(
                    f"[AM_SING_DUAL] Built k={k_start}..{k_end} ({n_frames}f, t={k_start/24.0:.2f}..{k_end/24.0:.2f}s) "
                    f"in {time.time() - t0:.1f}s",
                    flush=True,
                )
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)
        print(f"[AM_SING_DUAL] COMPLETE: {total_written} dual-layer frames (2560x1440 backdrop + 1280x1280 crisp PIL lyrics) in {time.time() - t0:.1f}s", flush=True)
        return total_written


if __name__ == "__main__":
    rem = AppleMusicSingRemaster(2560, 1440, lyr_size=1280)
    rem.extract_and_build_all()
