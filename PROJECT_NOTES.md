# Yoru ni Kakeru 3D MMG - Project Notes & Master Spec (Restored Cycles Baseline)

## 1. Active Baseline & Git Branches
- **Branch `main` (Active Production):** Restored **Request 49-50 Cycles Path-Traced Baseline (9.79/10 visual look)** for Act I-III (`world.py`, `render.py`, `act2_world.py`, `render_act2.py`, `act3_world.py`, `render_act3.py`, `act3_am_sing.py`) + surgical bugfixes ONLY (0% overhaul of room layout, lighting, shaders, or palette) + Google Colab NVIDIA T4 Cycles GPU acceleration & Act IV compatibility.
- **Branch `backup/eevee-overhaul` (Archived Backup):** Preserves the previous EEVEE Next + 1K room + procedural iMac + Act IV overhaul (`bcbdeae`) safely for reference.

## 2. Target Render Architecture (Google Colab Linux NVIDIA T4 - Cycles GPU)
- **Primary Render Target:** Google Colab Linux with NVIDIA Tesla T4 GPU (16 GB VRAM), Blender 4.5.9 LTS, **`CYCLES` GPU** (auto-detect priority `OPTIX -> CUDA -> HIP -> ONEAPI`, disabling host CPU when GPU is present so 2-vCPU Colab never stalls T4).
- **Local Laptop Policy:** Laptop lokal (`_tools/blender/blender.exe`) HANYA digunakan untuk `--mode probe` dan `py_compile`. JANGAN render video atau frame di laptop lokal.
- **Cross-OS Path Rule:** Seluruh script memakai `Path(__file__).resolve()` (ZERO hardcode path Windows).
- **Colab Render Presets (`--quality`):**
  - `colab_preview`: `854x480`, `30 fps` (`2,640` frames total), `20` Cycles samples (`adaptive_threshold = 0.055`), `OPENIMAGEDENOISE` (`denoising_use_gpu = True`, `FAST`), `compositor_device = 'GPU'`, `use_persistent_data = True` (GPU), `use_auto_tile = False`, `use_motion_blur = True`.
  - `colab_final`: `1920x1080` native, `60 fps` (`5,280` frames total), `64` Cycles samples (`adaptive_threshold = 0.025`), `OPENIMAGEDENOISE` (`denoising_use_gpu = True`, `ACCURATE`, `RGB_ALBEDO_NORMAL`), `compositor_device = 'GPU'`, `use_persistent_data = True` (GPU), `use_auto_tile = False`, `use_motion_blur = True`.
  - Note on Colab T4 Denoiser: `OPTIX` denoiser fails on Colab's NVIDIA driver; `configure_cycles_colab()` in `world.py` permanently enforces `OPENIMAGEDENOISE` with `denoising_use_gpu = True` + `compositor_device = 'GPU'` whenever GPU is active (zero manual hotfix needed).
  - Parallel chunking & resume-safe: semua Act (`render.py`, `render_act2.py`, `render_act3.py`, `render_act4.py`) mendukung `--start-frame`, `--end-frame`, `--out-dir`, `--skip-existing` (default aktif, validasi header PNG + `IEND`), dan orchestrator `render_master_full.py --engine cycles --workers 2`.

## 3. Restored Original Cycles Visual Look (100% Preserved)
- **Act I (`00:00 - 22.20s`):** Real 92k-vertex MacBook Pro YouTube Content Warning intro (cozy matte desk + glowing architect lamp) -> Official MV Stylized Bedroom (`build_hyperreal_apartment`: 45-deg pastel diagonal shader, arched-slat bed, 65" grounded OLED TV, pedestal table + white cosmos flower) -> Clean Tokyo Night Canyon + 3 permanent Shibuya MV billboards + mint butterflies -> Sakura Dawn Rooftop with dark-velvet-ink 3D lyrics.
- **Act II (`22.20 - 40.20s`):** Seamless Dawn Rooftop -> Eclipse dive -> Calendar Rotunda -> Kanji Cathedral -> Deep Sanctuary + real Beer-Lambert refractive ruby liquid drop, splash crown, 16 droplets, and Worthington jet (`max_bounces=8, transmission=8, volume=2`).
- **Act III (`40.20 - 67.50s`):** Apple Pro Display XDR Studio (`▶ Play` pill) -> Blazing Coral-Pink Sunset Rooftop + 2.5D Anime Plates -> Freefall Together inside 22 satin wind-ribbons (`transparent_max_bounces=12`) -> Dark-Teal Neon-Pink Arch Bedroom + 1:1 4K Apple Music Sing Wall -> Deep Violet Sanctuary + Grounded Titanium Apple Music Sing Monolith.
- **Act IV (`67.50 - 88.00s`):** Clockwork Sanctuary -> Live Concert Arena Finale (compatible with Cycles GPU via unified `configure_render_engine`).

## 4. Surgical Bugfixes Applied (Zero Style Change)
1. **Act I `03.62s -> 03.88s` Exposure Jump:** Added smooth `0.28s` interior light ramp on `apt_root` lights + softer black veil fade-out (`0.78` peak).
2. **Act I `0042-0074` Stray White "T" Object:** Removed `MVPedestalStool` in `build_hyperreal_apartment` (keeping `MVPedestalTable` + `MVBudVase` + `MVCosmosPetals` intact).
3. **Act I `11.88s - 15.80s` Dizzying 360-deg Roll:** Replaced `-90/-180/-270/-360` upside-down camera roll with expressive anti-dizzy canted roll strictly within `[-9.5 deg, +9.0 deg]`, ending cleanly at `0.0 deg` (`orient_phrase_to_cam_lock` keeps every 3D lyric upright and razor-sharp).
4. **Act I `17.38s - 17.72s` Blank Opaque Cream Gap:** Eliminated double-hidden zone void (`city_root` hands directly to `sky_root` at `17.46s`, early rooftop crane reveal at `17.48s`, sunrise light ramp `0.85 -> 3.80`) and toned `veil_quad` from blinding `3.80 / 0.95` to translucent rose-gold mist (`1.35 / 0.34`).
5. **Act II Roll Seam & `31.20s - 31.45s` Dark Swoop:** Aligned Act II roll start to `0.0 deg`, clamped `L06a` cant `-15 deg -> -11 deg`, softened `25.12s` plunge veil (`0.62`), and added `31.28s` upward look midpoint onto illuminated Rotunda arches + MV Bay 14.
6. **Act III `61.20s` Stray White Glitch Frame & Opaque Pink/Cyan Walls:** Calibrated `veil_quad` peaks across `44.80s` (`0.36` rose), `47.40s` (`0.34` rose), `52.60s` (`0.42` dark teal), and `61.20s` (`0.35` deep midnight indigo, strength `0.55`) -> ZERO blinding white flash and ZERO solid pink/cyan wall! Also refined `44.56s` Play click ripple to subtle translucent glass pulse (`0.28`) + tactile scale-down press (`0.945`).
7. **Blender 4.5.9 LTS Compositor Glare & Em-Dash Hygiene:** Added `apply_glare_safe()` for Blender 4.5 socket API and removed all em-dashes (`U+2014`) across `blender/src/`.
8. **Restored 1:1 Apple Music Sing Frames:** Regenerated `blender/assets/textures/am_sing_frames/` (206 frames, 2560x1440 4:4:4 JPEG) directly from `Reference/Lirik-Apple-Music.mp4` + 2000x2000 official cover art via restored `act3_am_sing.py`.
9. **Act I V14 Comprehensive Upgrade (Post-Colab Preview Audit):**
   - **00:03 Floor-Clip Fix:** Locked integer cut frames (`CUT_ROOM_FR` at `3.60s`, `CUT_ROOF_FR` at `17.46s`), split camera splines into 3 independent zones (`Z0`, `Z12`, `Z3`), and forced `CONSTANT` F-Curve interpolation on cut frames -> `floor_clip_bad = 0` & `seam_overlap_bad = 0` at both 30fps and 60fps.
   - **Enriched Nina Ai MV Bedroom (`04s - 11s`):** Added 15 vertical striped rose/teal headboard battens, right-wall console (`mantel_clock_01`, `standing_picture_frame_01`, `book_encyclopedia_set_01`), framed MV Calendar/Fence/Kanji Crest wall art, balcony mid-century reading chair, central woven lounge rug + `modern_coffee_table_01` + `cassette_player` + glowing `"さよなら"` smartphone (`phone_sayonara.png`), scattered Nina Ai magenta petals, overhead `modern_ceiling_lamp_01`, billowing sheer inner voile curtains, and 2 indoor mint butterflies (`cam_prop_hits = 0`, `prop_bounds_bad = []`).
   - **Smooth Asymmetric Speed-Graph Camera & 7 Canyon Archetypes:** Replaced dead-stop `smootherstep` braking with cinema-calibrated `cam_whip_in`/`cam_whip_out`/`cam_silk`/`cam_arrive` + C1 `'flow'` splines & Steadicam breath (`max_cam_speed = 22.8-22.9 m/s`, `max_roll = 8.5 deg`, `Act1->Act2_seam_err = 0.0000m`), plus varied banking arcs, low cranes, 42mm telephoto slider, 55-deg crimson orbit, and Nina Ai canyon Kanji banner & coral/mint satin ribbons.
   - **High-Readability Ray-Calibrated 3D Kinetic Lyrics:** Synced all 12 Act I beats to `data/lyrics.json`, fixed `animate_sculpted_phrase` to honor `emit_cap` for Spotify-style per-syllable highlight sweeps + physical pop + boosted night ID subtitles (`0.92`), ray-calibrated all 12 phrases to `13.1%-20.2%` hero screen height with clean billboard splits and active-lyric DoF focus tracking (`f/3.2` night bokeh).
10. **Act I V15 Calm 2-Arc City & Strict Zero-Overlap Polish (Post-V2 Preview Audit):**
    - **Calm 2-Arc Cinema Camera (`11.10s - 22.20s`):** Replaced 13 lateral X zig-zag reversals & 7 roll flips (peak `296.9 deg/s`) with 2 long sweeping canyon arcs (`max_roll = 3.8 deg`, city read angular speed `3.1 - 13.3 deg/s`, rooftop `<= 45.6 deg/s`), adaptive active-lyric `motion_blur_shutter = 0.15` (`smear <= 5.2 px` @30fps / `<= 2.6 px` @60fps), preserved Opening (`00:00-03.60s`), Bedroom (`03.60-11.10s`), and exact `22.20s` Act I -> Act II seam (`0.0000m` error).
    - **Zero Mid-Road Box (Option A):** Deleted plain windowless `BBCrownPodium` & `BBCrownCoping` from roadway and mounted `BBCanyonCrown` (`5.12x2.88m`, exact `16:9`) flush onto the 23.2m left canyon skyscraper (`Y = 81.20m`) via `facade_bracket` (shifted last utility pole to `85.6m`). Raised `BBRoofNeighborTowerR` (`Z = 4.55m`) & camera (`20.38s` `Z = 2.88m`) to clear `RoofBulkhead` cleanly.
    - **Sky-Elevated Ribbons, Calm Windows & Exact Screen Ratios:** Elevated `TkyMVRibbon_0/1` to `Z = 7.10..10.18m` (`Fac = 0.16`, `Strength = 1.15`), expanded `row == 0` canyon window dimming to `Z = -0.5..5.2m`, lifted canyon billboards/banners cleanly above the eye-line lyric band (`0%` ribbon cut & `0%` billboard overlap across all 12 beats), and fixed `AptSayonaraPhone` (`0.1294x0.230m`) & `AptMVCalendarArtR` (`0.8533x1.280m`) to `0.00%` aspect error.
    - **Full-Window Per-Frame Probe:** Upgraded `render.py --mode probe` to verify every frame across each lyric's entire reading window (`u in [0.08, 0.92]`, `v in [0.18, 0.88]`, `smear <= 6px`, `ang <= 55 deg/s`, `rib == 0`, `bb_ov == 0%`, `no_midroad_podium == True`, `screen_ar_bad == []`) -> `ALL PASS` at both 30fps and 60fps + Act II-III regression `ALL PASS`.

## 5. Tracked Editorial Fonts (5 Fonts in Git for Linux Colab)
- `blender/assets/fonts/ShipporiMincho-ExtraBold.ttf`
- `blender/assets/fonts/ZenKakuGothicNew-Black.ttf`
- `blender/assets/fonts/PlusJakartaSans-ExtraBold.ttf`
- `blender/assets/fonts/CormorantGaramond-Bold.ttf`
- `blender/assets/fonts/SF-Pro-Display-Heavy.otf`

## 6. Heavy Assets Layout for Google Colab
Upload folder aset berat berikut ke Google Drive (atau ekstrak `assets_colab.zip` di root repo Colab):
- `audio/audio_v3.wav` (24.17 MB)
- `blender/assets/cc0/` (100.85 MB - HDRI + CC0 models including `macbook-source.glb`)
- `blender/assets/textures/mv_clips/` (86.65 MB)
- `blender/assets/textures/am_sing_frames/` (206 restored 1:1 4K Apple Music Sing frames!)
