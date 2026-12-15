import bpy
import bmesh
import json
import math
import os
import sys
import time
from pathlib import Path
from mathutils import Vector, Matrix
from bpy_extras.object_utils import world_to_camera_view

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from world import (
    PALETTE_MV, load_lyrics_words, verify_uv_aspect_1to1, is_valid_png_file,
    clamp01, lerp, vlerp, smootherstep, ease_out_expo, ease_in_out_expo, ease_in_out_quint,
    whip_in, whip_out, arrive_silk, cam_glide, whip_s,
    clamp_roll_rad, eval_keyed_spline, orient_phrase_to_cam_lock, link_obj, set_tree_vis, make_pbr_mat, build_oled_frame,
    build_small_macos_cursor, build_youtube_spinner, build_click_ripple,
    build_architectural_billboard, build_youtube_intro_studio,
    build_japanese_1k_apartment, animate_wind_curtains, animate_balcony_doors,
    build_hyperreal_tokyo_canyon, build_hyperreal_dawn_rooftop,
    build_sculpted_3d_phrase, animate_sculpted_phrase,
    build_mv_butterflies, animate_mv_butterflies,
    CANYON_DYNAMIC_META, animate_powerlines_wind, bake_audio_bass_driver,
    get_object_world_bbox_center, get_phrase_world_bbox, compute_dynamic_fstop,
    setup_cinema_camera_fcurves, attach_focus_anchor, build_subtitle_2d_compositor,
    configure_render_engine, swap_image_node_file, purge_unused_images, enforce_eevee_no_dither,
)

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODE = "stills"   # stills | seq | probe | qa
ENGINE = "eevee"  # eevee (BLENDER_EEVEE_NEXT) | cycles
PRESET = "final"  # draft | preview | final (legacy fallback)
QUALITY = "colab_final"  # colab_preview | colab_final | draft | preview | final
FPS = None
RES_OVERRIDE = None
SAMPLES_OVERRIDE = None
SEQ_FPS = None
FRAME_START = None
FRAME_END   = None
OUT_DIR_OVERRIDE = None
SKIP_EXISTING = True  # Auto resume-safe by default for parallel Colab T4 workers!
ONLY_SET = None
QA_TIMES = []
QA_OUT   = ""

for i, a in enumerate(argv):
    if a == "--mode" and i + 1 < len(argv): MODE = argv[i + 1]
    elif a == "--engine" and i + 1 < len(argv): ENGINE = argv[i + 1]
    elif a == "--preset" and i + 1 < len(argv):
        PRESET = argv[i + 1]
        if PRESET in ("colab_preview", "colab_final", "draft", "preview", "final"):
            QUALITY = PRESET
    elif a == "--quality" and i + 1 < len(argv): QUALITY = argv[i + 1]
    elif a == "--fps" and i + 1 < len(argv): FPS = int(argv[i + 1])
    elif a == "--seq-fps" and i + 1 < len(argv): SEQ_FPS = int(argv[i + 1])
    elif a == "--res" and i + 1 < len(argv):
        RES_OVERRIDE = tuple(map(int, argv[i + 1].split("x")))
    elif a == "--samples" and i + 1 < len(argv): SAMPLES_OVERRIDE = int(argv[i + 1])
    elif a in ("--frame-start", "--start-frame") and i + 1 < len(argv): FRAME_START = int(argv[i + 1])
    elif a in ("--frame-end", "--end-frame") and i + 1 < len(argv): FRAME_END = int(argv[i + 1])
    elif a == "--out-dir" and i + 1 < len(argv): OUT_DIR_OVERRIDE = argv[i + 1]
    elif a == "--skip-existing": SKIP_EXISTING = True
    elif a in ("--overwrite", "--no-skip-existing"): SKIP_EXISTING = False
    elif a == "--only" and i + 1 < len(argv):
        ONLY_SET = set(x.strip() for x in argv[i + 1].split(",") if x.strip())
    elif a == "--qa-times" and i + 1 < len(argv):
        QA_TIMES = [float(x.strip()) for x in argv[i + 1].split(",") if x.strip()]
    elif a == "--qa-out" and i + 1 < len(argv):
        QA_OUT = argv[i + 1]

if FPS is None:
    if QUALITY == "colab_final":
        FPS = 60
    elif QUALITY == "colab_preview":
        FPS = 30
    else:
        FPS = 24
if SEQ_FPS is None:
    SEQ_FPS = FPS if (FRAME_START is not None or FRAME_END is not None or QUALITY in ("colab_preview", "colab_final")) else 6

BLENDER_DIR = SCRIPT_DIR.parent
PROJ        = BLENDER_DIR.parent
ASSETS_D    = str(BLENDER_DIR / "assets")
TEX_DIR     = str(BLENDER_DIR / "assets" / "textures")
SUB_DIR     = str(BLENDER_DIR / "assets" / "textures" / "subtitles_2d")
CC0_DIR     = str(BLENDER_DIR / "assets" / "cc0")
FONT_DIR    = str(BLENDER_DIR / "assets" / "fonts")
MV_CLIPS_DIR = str(BLENDER_DIR / "assets" / "textures" / "mv_clips")
LYRICS_JSON = str(PROJ / "data" / "lyrics.json")
WAV_PATH    = str(PROJ / "audio" / "audio_v3.wav")
RENDERS_DIR = str(PROJ / "renders")
STILL_V5    = str(PROJ / "renders" / "act1" / "hero")
SEQ_V5      = str(PROJ / "renders" / "act1" / "sequence")
COMBINED_DIR = str(PROJ / "renders" / "combined")
FINAL_DIR   = str(PROJ / "renders" / "final")
for _d in (STILL_V5, SEQ_V5, COMBINED_DIR, FINAL_DIR):
    os.makedirs(_d, exist_ok=True)

with open(os.path.join(TEX_DIR, "ui_rects.json"), "r", encoding="utf-8") as f:
    UI_RECTS = json.load(f)

CLIP_COUNTS = {
    nm: len([x for x in os.listdir(os.path.join(MV_CLIPS_DIR, nm)) if x.endswith(".jpg")])
    for nm in os.listdir(MV_CLIPS_DIR)
    if os.path.isdir(os.path.join(MV_CLIPS_DIR, nm))
} if os.path.isdir(MV_CLIPS_DIR) else {}
TOTAL_SEC = 22.20
TOTAL_FRAMES = int(round(TOTAL_SEC * FPS))

# ---------------------------------------------------------------------------
# GLOBAL COLAB T4 60FPS RENDER ENGINE SETUP
# ---------------------------------------------------------------------------
scene = bpy.context.scene
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

RCFG = configure_render_engine(
    scene, engine=ENGINE, preset=PRESET, quality=QUALITY,
    res_override=RES_OVERRIDE, samples_override=SAMPLES_OVERRIDE, fps=FPS
)
RES_X, RES_Y = RCFG["res_x"], RCFG["res_y"]
SAMPLES = RCFG["samples"]
ALLOW_MOTION_BLUR = RCFG["allow_motion_blur"]
SHUTTER_VAL = RCFG.get("shutter", 0.45)
scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Punchy'
scene.view_settings.exposure = 0.15

# Cinema Halation / Fog Glow + 2D Static Lower-Third Indonesian Subtitle Compositor (Title-Safe 10%, 22% Scrim!)
ACT1_SUB_KEYS = ["L01a", "L01b", "L01c", "L02a", "L02b", "L02c1", "L02c2", "L03a1", "L03a2", "L03a3", "L03b1", "L03b2"]
comp = build_subtitle_2d_compositor(
    scene, SUB_DIR, ACT1_SUB_KEYS,
    glare_threshold=1.50, glare_size=7, glare_mix=-0.54, enable_light_wrap=False
)

col = scene.collection

# ---------------------------------------------------------------------------
# DUAL-RAY WORLD SHADER:
# - Non-Camera Rays (Lighting & Chrome Reflections): REAL 2K EXR HDRIs (shanghai_bund / bell_park_dawn)!
# - Camera Rays (Visible Background Sky): PURE ATMOSPHERIC TOKYO NIGHT SKY / SUNLIT SAKURA DAWN SKY!
#   -> ZERO Shanghai tourists outside balcony! ZERO green rural cow-pasture lake behind Tokyo rooftop!
# ---------------------------------------------------------------------------
world = bpy.data.worlds.new("V5DualRayHDRIWorld")
scene.world = world
world.use_nodes = True
wnt = world.node_tree
wnt.nodes.clear()
w_out = wnt.nodes.new("ShaderNodeOutputWorld")
w_lp  = wnt.nodes.new("ShaderNodeLightPath")
w_tc  = wnt.nodes.new("ShaderNodeTexCoord")
w_sep = wnt.nodes.new("ShaderNodeSeparateXYZ")
wnt.links.new(w_tc.outputs["Generated"], w_sep.inputs["Vector"])

# Branch 1 (Reflections & GI): REAL 2K EXR HDRIs!
w_mp = wnt.nodes.new("ShaderNodeMapping")
w_mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(-115.0))
wnt.links.new(w_tc.outputs["Generated"], w_mp.inputs["Vector"])
img_night = bpy.data.images.load(os.path.join(CC0_DIR, "hdris", "shanghai_bund_2k.exr"), check_existing=True)
img_dawn  = bpy.data.images.load(os.path.join(CC0_DIR, "hdris", "bell_park_dawn_2k.exr"), check_existing=True)
env_night = wnt.nodes.new("ShaderNodeTexEnvironment"); env_night.image = img_night
env_dawn  = wnt.nodes.new("ShaderNodeTexEnvironment"); env_dawn.image  = img_dawn
wnt.links.new(w_mp.outputs["Vector"], env_night.inputs["Vector"])
wnt.links.new(w_mp.outputs["Vector"], env_dawn.inputs["Vector"])
bg_ref_n = wnt.nodes.new("ShaderNodeBackground"); bg_ref_n.inputs["Strength"].default_value = 1.25
bg_ref_d = wnt.nodes.new("ShaderNodeBackground"); bg_ref_d.inputs["Strength"].default_value = 1.85
wnt.links.new(env_night.outputs["Color"], bg_ref_n.inputs["Color"])
wnt.links.new(env_dawn.outputs["Color"],  bg_ref_d.inputs["Color"])
mix_ref = wnt.nodes.new("ShaderNodeMixShader")
wnt.links.new(bg_ref_n.outputs["Background"], mix_ref.inputs[1])
wnt.links.new(bg_ref_d.outputs["Background"], mix_ref.inputs[2])

# Real Textured Night-Studio Reflection HDRI for Zone 0 MacBook (crisp metallic CNC speculars, ZERO candle wax, ZERO golden glare!)
img_studio = bpy.data.images.load(os.path.join(CC0_DIR, "hdris", "rooftop_night_2k.exr"), check_existing=True)
env_studio = wnt.nodes.new("ShaderNodeTexEnvironment"); env_studio.image = img_studio
wnt.links.new(w_mp.outputs["Vector"], env_studio.inputs["Vector"])
bg_ref_studio = wnt.nodes.new("ShaderNodeBackground")
bg_ref_studio.inputs["Strength"].default_value = 0.36
wnt.links.new(env_studio.outputs["Color"], bg_ref_studio.inputs["Color"])
mix_studio = wnt.nodes.new("ShaderNodeMixShader")
mix_studio.inputs["Fac"].default_value = 0.0
wnt.links.new(mix_ref.outputs["Shader"],          mix_studio.inputs[1])
wnt.links.new(bg_ref_studio.outputs["Background"], mix_studio.inputs[2])

# Branch 2 (Camera Visible Sky): EXACT HORIZON-TO-ZENITH MAPPED GRADIENT (MapRange 0.47..0.68 -> 0..1!)
# Plus procedural atmospheric wispy clouds & crisp midnight stars (ZERO flat solid grey or flat solid navy!)
sky_map = wnt.nodes.new("ShaderNodeMapRange")
sky_map.clamp = True
sky_map.inputs["From Min"].default_value = 0.46
sky_map.inputs["From Max"].default_value = 0.68
sky_map.inputs["To Min"].default_value = 0.0
sky_map.inputs["To Max"].default_value = 1.0
wnt.links.new(w_sep.outputs["Z"], sky_map.inputs["Value"])

rmp_sky = wnt.nodes.new("ShaderNodeValToRGB")
rmp_sky.color_ramp.interpolation = 'EASE'
rmp_sky.color_ramp.elements[0].position = 0.00
rmp_sky.color_ramp.elements[0].color = (0.045, 0.032, 0.095, 1.0)
e_mid = rmp_sky.color_ramp.elements.new(0.42)
e_mid.color = (0.012, 0.020, 0.052, 1.0)
rmp_sky.color_ramp.elements[-1].position = 0.98
rmp_sky.color_ramp.elements[-1].color = (0.002, 0.005, 0.016, 1.0)
wnt.links.new(sky_map.outputs["Result"], rmp_sky.inputs["Fac"])

# Subtle atmospheric wispy horizontal sky clouds (gives both night & sunrise real cinematic depth!)
cld_mp = wnt.nodes.new("ShaderNodeMapping")
cld_mp.inputs["Scale"].default_value = (2.8, 2.8, 12.0)
wnt.links.new(w_tc.outputs["Generated"], cld_mp.inputs["Vector"])
cld_ns = wnt.nodes.new("ShaderNodeTexNoise")
cld_ns.inputs["Scale"].default_value = 3.2
cld_ns.inputs["Detail"].default_value = 6.0
cld_ns.inputs["Roughness"].default_value = 0.62
wnt.links.new(cld_mp.outputs["Vector"], cld_ns.inputs["Vector"])
cld_rmp = wnt.nodes.new("ShaderNodeValToRGB")
cld_rmp.color_ramp.elements[0].position = 0.52
cld_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
cld_rmp.color_ramp.elements[1].position = 0.82
cld_rmp.color_ramp.elements[1].color = (0.28, 0.28, 0.28, 1.0)
wnt.links.new(cld_ns.outputs["Fac"], cld_rmp.inputs["Fac"])

cld_mix = wnt.nodes.new("ShaderNodeMix")
cld_mix.data_type = 'RGBA'
cld_mix.inputs[7].default_value = (1.0, 0.84, 0.90, 1.0)  # Cloud highlight tint (switched dynamically night vs dawn!)
wnt.links.new(cld_rmp.outputs["Color"], cld_mix.inputs[0])
wnt.links.new(rmp_sky.outputs["Color"], cld_mix.inputs[6])

bg_cam = wnt.nodes.new("ShaderNodeBackground")
bg_cam.inputs["Strength"].default_value = 1.0
wnt.links.new(cld_mix.outputs[2], bg_cam.inputs["Color"])

mix_final = wnt.nodes.new("ShaderNodeMixShader")
wnt.links.new(w_lp.outputs["Is Camera Ray"], mix_final.inputs["Fac"])
wnt.links.new(mix_studio.outputs["Shader"],  mix_final.inputs[1])
wnt.links.new(bg_cam.outputs["Background"],  mix_final.inputs[2])
wnt.links.new(mix_final.outputs["Shader"],   w_out.inputs["Surface"])

# ---------------------------------------------------------------------------
# CINEMA CAMERA WITH BALANCED f/3.6 BOKEH (HERO TEXT + SUBTITLE TACK-SHARP!)
# ---------------------------------------------------------------------------
cam_data = bpy.data.cameras.new("V5CinemaCam")
cam_data.lens = 38.0
cam_data.sensor_width = 36.0
cam_data.clip_start = 0.05
cam_data.clip_end = 300.0
cam_data.dof.use_dof = True
cam_data.dof.aperture_fstop = 3.6
cam_data.dof.aperture_blades = 7
cam_data.dof.focus_distance = 7.85
cam_obj = bpy.data.objects.new("V5CinemaCam", cam_data)
link_obj(cam_obj, col)
scene.camera = cam_obj

# Sculptural Typography 3-Point Studio Rim/Key Area Rig (carves 3D metallic sidewalls!)
def add_area_rig(name, loc, rot, sx, sy, energy, color):
    ld = bpy.data.lights.new(name, type='AREA')
    ld.shape = 'RECTANGLE'; ld.size = sx; ld.size_y = sy
    ld.energy = energy; ld.color = color
    lo = bpy.data.objects.new(name, ld)
    lo.location = loc; lo.rotation_euler = rot
    link_obj(lo, col); lo.parent = cam_obj
    return lo

# Dedicated Cycles Light-Linking Collection so Typography Lights ONLY illuminate 3D lyrics (ZERO sudden room/wall flash!)
typo_col = bpy.data.collections.new("TypoOnlyCol")
scene.collection.children.link(typo_col)

# Asymmetric 5:1 Crisp Directional Sculpt Rig (ZERO flat symmetric blowout; keeps apartment walls clean!)
L_TYPO_KEY  = add_area_rig("TypoKey",  (-3.8,  3.2, -2.2), (math.radians(-26), math.radians(-50), 0), 0.90, 0.90, 420.0, (0.92, 0.96, 1.0))
L_TYPO_RIM  = add_area_rig("TypoRim",  ( 4.6,  0.4, -4.4), (math.radians( -8), math.radians(108), 0), 1.60, 1.20,  75.0, (1.00, 0.36, 0.68))
L_TYPO_WARM = add_area_rig("TypoWarm", ( 0.0, -3.2, -3.6), (math.radians( 36), 0, 0),                 1.00, 1.00,   0.0, (1.0, 0.78, 0.84))
for _tl in (L_TYPO_KEY, L_TYPO_RIM, L_TYPO_WARM):
    _tl.light_linking.receiver_collection = typo_col

# Real World-Space Directional SUN Lights (illuminate BOTH buildings/deck AND 3D lyrics together -> real cast shadows!)
ld_moon = bpy.data.lights.new("WorldMoonSun", type='SUN')
ld_moon.energy = 2.4; ld_moon.color = (0.64, 0.76, 1.0); ld_moon.angle = math.radians(3.2)
L_WORLD_MOON = bpy.data.objects.new("WorldMoonSun", ld_moon)
L_WORLD_MOON.rotation_euler = Vector((0.52, 0.42, -0.74)).normalized().to_track_quat('-Z', 'Y').to_euler()
link_obj(L_WORLD_MOON, col)

ld_dsun = bpy.data.lights.new("WorldDawnSun", type='SUN')
ld_dsun.energy = 3.8; ld_dsun.color = (1.0, 0.78, 0.58); ld_dsun.angle = math.radians(2.2)
L_WORLD_DAWN_SUN = bpy.data.objects.new("WorldDawnSun", ld_dsun)
L_WORLD_DAWN_SUN.rotation_euler = Vector((0.55, 0.35, -0.76)).normalized().to_track_quat('-Z', 'Y').to_euler()
link_obj(L_WORLD_DAWN_SUN, col)

# ---------------------------------------------------------------------------
# STANDARDIZED 2-FONT EDITORIAL SYSTEM (1 Bold Editorial Serif + 1 Bold Geometric Sans-Serif!)
# Emotional/poetic lines -> ShipporiMincho-ExtraBold (upright / 0.18 italic)
# Rhythmic/fast lines    -> PlusJakartaSans-ExtraBold
# ---------------------------------------------------------------------------
FONT_SERIF = bpy.data.fonts.load(os.path.join(FONT_DIR, "ShipporiMincho-ExtraBold.ttf"))
FONT_SANS  = bpy.data.fonts.load(os.path.join(FONT_DIR, "PlusJakartaSans-ExtraBold.ttf"))
FONT_MINCHO_EB   = FONT_SERIF
FONT_CORMORANT_B = FONT_SERIF
FONT_GOTHIC_BK   = FONT_SANS
FONT_JAKARTA_EB  = FONT_SANS
FONT_SF_HEAVY    = FONT_SANS

# ---------------------------------------------------------------------------
# BUILD ALL 4 HYPER-REALISTIC ZONES
# ---------------------------------------------------------------------------
# ZONE 0 (Y = 0): REAL 92K-VERTEX MACBOOK PRO (CC0 GLB, OPSI A BOOKEND PORTAL, ZERO PROCEDURAL iMAC!)
yt_stage = bpy.data.objects.new("Zone0_YTStage_Root", None)
link_obj(yt_stage, col)
studio_info = build_youtube_intro_studio(col, CC0_DIR, yt_stage, yt_w=5.38, tex_assets_dir=TEX_DIR)
laptop_root = studio_info["laptop_root"]
monitor_root = laptop_root
screen_anchor = studio_info["screen_anchor"]
YT_W = studio_info["screen_w"]
YT_H = studio_info["screen_h"]

yt_img_path = os.path.join(TEX_DIR, "yt_base_hd.png")
verify_uv_aspect_1to1(YT_W, YT_H, yt_img_path, label="MacBookPro_YTIntro_Display")

yt_win = build_oled_frame(
    "YTIntro", col, w=YT_W, h=YT_H, depth=0.012, radius=0.025, bezel_pad=0.0,
    image_path=yt_img_path,
    emission_strength=1.14, physical_glass=True, skip_bezel=True, macbook_retina=True
)
yt_win["root"].parent = screen_anchor
yt_win["root"].location = (0.0, -0.008, 0.0)

yn = UI_RECTS["yt_btn_norm"]
yt_bx = ((yn[0] + yn[2]) * 0.5 - 0.5) * YT_W
yt_bz = (0.5 - (yn[1] + yn[3]) * 0.5) * YT_H
yt_bw = (yn[2] - yn[0]) * YT_W * 1.036
yt_bh = (yn[3] - yn[1]) * YT_H * 1.028

# Exact world position of YouTube button inside tilted MacBook Pro lid for dead-center macro camera aim!
bpy.context.view_layer.update()
_btn_world = yt_win["root"].matrix_world @ Vector((yt_bx, 0.0, yt_bz))
_scr_world = yt_win["root"].matrix_world @ Vector((0.0, 0.0, 0.10))

yt_btn = build_oled_frame(
    "YTContinueBtn", col, w=yt_bw, h=yt_bh, depth=0.014, radius=yt_bh * 0.48, bezel_pad=0.002,
    image_path=os.path.join(TEX_DIR, "yt_btn_pill_hd.png"),
    bezel_color=(0.86, 0.88, 0.92, 1.0), bezel_rough=0.45, bezel_metal=0.05
)
yt_btn["root"].parent = yt_win["root"]
yt_btn["root"].location = (yt_bx, -0.020, yt_bz)

# Delicate Thin Translucent Material Click Ripple Ring (3x thinner & softly translucent -> ZERO solid grey hoop!)
click_ripple_obj, click_ripple_alpha = build_click_ripple("YTClickRipple", col, radius=1.0, ring_width=0.048)
click_ripple_obj.parent = yt_win["root"]
click_ripple_obj.location = (yt_bx + 0.06, -0.030, yt_bz - 0.01)

# Smooth Alpha-Animated Modal Dimmer Cover strictly INSIDE YouTube video viewport (keeps YT top bar & title bar visible!)
bm_vp = bmesh.new(); bmesh.ops.create_grid(bm_vp, x_segments=1, y_segments=1, size=0.5)
m_vp = bpy.data.meshes.new("YTLoaderCoverM"); bm_vp.to_mesh(m_vp); bm_vp.free()
yt_loader_cover = bpy.data.objects.new("YTLoaderCover", m_vp)
yt_loader_cover.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
yt_loader_cover.scale = (YT_W * 0.935, YT_H * 0.715, 1.0)
yt_loader_cover.location = (0.0, -0.036, YT_H * 0.042)
link_obj(yt_loader_cover, col); yt_loader_cover.parent = yt_win["root"]
mat_vp = bpy.data.materials.new("YTLoaderCoverMat")
mat_vp.use_nodes = True
vp_nt = mat_vp.node_tree; vp_nt.nodes.clear()
vp_o = vp_nt.nodes.new("ShaderNodeOutputMaterial")
vp_e = vp_nt.nodes.new("ShaderNodeEmission")
vp_e.inputs["Color"].default_value = (0.002, 0.002, 0.003, 1.0)
vp_e.inputs["Strength"].default_value = 1.0
vp_t = vp_nt.nodes.new("ShaderNodeBsdfTransparent")
vp_m = vp_nt.nodes.new("ShaderNodeMixShader")
yt_cover_alpha = vp_nt.nodes.new("ShaderNodeValue"); yt_cover_alpha.outputs[0].default_value = 0.0
vp_nt.links.new(yt_cover_alpha.outputs[0], vp_m.inputs["Fac"])
vp_nt.links.new(vp_t.outputs["BSDF"], vp_m.inputs[1])
vp_nt.links.new(vp_e.outputs["Emission"], vp_m.inputs[2])
vp_nt.links.new(vp_m.outputs["Shader"], vp_o.inputs["Surface"])
yt_loader_cover.data.materials.append(mat_vp)

spinner_root, spinner_arc, spinner_alpha = build_youtube_spinner("YTLoader", col, radius=0.195, thickness=0.013)
spinner_root.parent = yt_win["root"]
spinner_root.location = (0.0, -0.048, YT_H * 0.036)
# Disable per-object motion blur on spinner so the thin white arc stays 100% razor-crisp (ZERO smeared crescent!)
spinner_root.cycles.use_motion_blur = False
spinner_arc.cycles.use_motion_blur = False

cursor_obj = build_small_macos_cursor("MacCursor", col, scale=0.105)
cursor_obj.parent = yt_win["root"]

# ZONE 1 (Y = 16.8..26.0, 6.4m x 9.2m x 3.15m): HIGH-CRAFT CINEMA-WIDE JAPANESE APARTMENT (ZERO LAPTOP REDUNDANCY!)
# Balcony sits at exact Y = 26.0 seamlessly opening onto Tokyo Night Canyon (Y = 29.0)!
apt_info = build_japanese_1k_apartment(
    col, CC0_DIR, tex_assets_dir=TEX_DIR,
    origin=(0.0, 16.8, -1.65), length=9.2, width=6.4, height=3.15,
    mode='night_lonely', include_ext_skyline=False, prefix="Apt1K_A1",
    include_laptop=False, cinema_wide=True
)
apt_root = apt_info["root"]

# ZONE 2 (Y = 29..84): VOLUMETRIC TOKYO NIGHT CANYON + 6 GLOWING 16:9 FACADE VISUALIZATION LED SCREENS!
# Ends cleanly at Y=84 before Twilight Rooftop crest at Y=89..91 for a continuous unbroken crane climb (ZERO hard-cut!)
city_root = build_hyperreal_tokyo_canyon(col, CC0_DIR, tex_assets_dir=TEX_DIR, y_start=29.0, y_end=84.0)

canyon_vis_specs = [
    ("BBCanyonVis_L1", (-7.48, 36.5, 3.90),  70.0, "city_1", 0.0, PALETTE_MV["coral_pink"][:3],    165.0),
    ("BBCanyonVis_R1", ( 7.48, 42.8, 3.20), -70.0, "city_2", 1.2, PALETTE_MV["cyan_mint"][:3],     165.0),
    ("BBCanyonVis_L2", (-7.48, 50.8, 4.95),  76.0, "city_3", 2.4, PALETTE_MV["coral_pink"][:3],    175.0),
    ("BBCanyonVis_R2", ( 7.48, 57.6, 3.70), -76.0, "city_4", 0.6, PALETTE_MV["cyan_mint"][:3],     175.0),
    ("BBCanyonVis_L3", (-7.48, 66.2, 5.60),  80.0, "city_1", 3.1, PALETTE_MV["twilight_rose"][:3], 180.0),
    ("BBCanyonVis_R3", ( 7.48, 74.0, 4.45), -80.0, "city_3", 1.8, PALETTE_MV["cyan_mint"][:3],     180.0),
]
canyon_vis_screens = []
for _bnm, _bloc, _byaw, _bclip, _boff, _bspill, _ben in canyon_vis_specs:
    _bimg = os.path.join(MV_CLIPS_DIR, _bclip, "f_0001.jpg")
    _bb = build_architectural_billboard(
        _bnm, col, w=5.60, h=3.15,
        image_path=_bimg,
        truss_style='facade_bracket', emission_strength=1.18,
        spill_color=_bspill, spill_energy=_ben, parent=city_root
    )
    _bb["root"].location = _bloc
    _bb["root"].rotation_euler = (0.0, 0.0, math.radians(_byaw))
    canyon_vis_screens.append((_bb, _bclip, _boff, _bimg))

bb_canyon_L = canyon_vis_screens[2][0]
bb_canyon_R = canyon_vis_screens[3][0]

# ZONE 3 (Y = 91..135): OFFICIAL NINA AI ROSE-PINK / MAGENTA / TWILIGHT VIOLET ROOFTOP + 2 DISTANT 16:9 LED SCREENS!
sky_root = build_hyperreal_dawn_rooftop(col, CC0_DIR, tex_assets_dir=TEX_DIR, y_center=100.0)
# Silhouetted front rooftop parapet crest at Y=90.8 so the continuous city->rooftop crane climb crests over real architecture!
mat_roof_crest = make_pbr_mat("DawnFrontRidgeMat", (0.14, 0.08, 0.22, 1.0), metallic=0.18, roughness=0.72, coat=0.04)
bm_rc = bmesh.new(); bmesh.ops.create_cube(bm_rc, size=1.0)
for v in bm_rc.verts:
    v.co.x *= 32.0; v.co.y *= 0.55; v.co.z *= 1.15
m_rc = bpy.data.meshes.new("DawnFrontRidgeM"); bm_rc.to_mesh(m_rc); bm_rc.free()
o_rc = bpy.data.objects.new("DawnFrontRidge", m_rc)
o_rc.location = (0.0, 90.8, -0.30)
o_rc.data.materials.append(mat_roof_crest)
link_obj(o_rc, col); o_rc.parent = sky_root
mat_dawn_nb = make_pbr_mat("BBRoofNeighborMat", (0.34, 0.20, 0.44, 1.0), metallic=0.10, roughness=0.78, coat=0.0,
                           emission=(0.82, 0.24, 0.48, 1.0), emission_str=0.26)

bb_roof_left_grp = bpy.data.objects.new("BBRoofLeftGroup", None)
link_obj(bb_roof_left_grp, col); bb_roof_left_grp.parent = sky_root
bb_roof_left = build_architectural_billboard(
    "BBRoofNeighborTowerL", col, w=6.40, h=3.60,
    image_path=os.path.join(MV_CLIPS_DIR, "roof_2", "f_0001.jpg"),
    truss_style='rooftop_tower', leg_height=3.6, emission_strength=0.98,
    spill_color=PALETTE_MV["coral_pink"][:3], spill_energy=72.0, parent=bb_roof_left_grp, palette='dawn'
)
bb_roof_left["root"].location = (-16.50, 138.0, 3.60)
bb_roof_left["root"].rotation_euler = (0.0, 0.0, math.radians(20.0))
bm_nb = bmesh.new(); bmesh.ops.create_cube(bm_nb, size=1.0)
for v in bm_nb.verts: v.co.x *= 7.6; v.co.y *= 5.8; v.co.z *= 13.0
m_nb = bpy.data.meshes.new("BBRoofNeighborM"); bm_nb.to_mesh(m_nb); bm_nb.free()
o_nb = bpy.data.objects.new("BBRoofNeighborBldg", m_nb)
o_nb.location = (-17.00, 139.6, -7.80)
o_nb.rotation_euler = (0.0, 0.0, math.radians(20.0))
o_nb.data.materials.append(mat_dawn_nb)
link_obj(o_nb, col); o_nb.parent = bb_roof_left_grp

# Second Permanent Sunset Rooftop Opposite-Building LED Screen on FAR RIGHT (exact 16:9 6.40 x 3.60!)
bb_roof_right_grp = bpy.data.objects.new("BBRoofRightGroup", None)
link_obj(bb_roof_right_grp, col); bb_roof_right_grp.parent = sky_root
bb_roof_right = build_architectural_billboard(
    "BBRoofNeighborTowerR", col, w=6.40, h=3.60,
    image_path=os.path.join(MV_CLIPS_DIR, "roof_4", "f_0001.jpg"),
    truss_style='rooftop_tower', leg_height=3.8, emission_strength=0.98,
    spill_color=PALETTE_MV["twilight_rose"][:3], spill_energy=72.0, parent=bb_roof_right_grp, palette='dawn'
)
bb_roof_right["root"].location = (26.50, 136.5, 4.60)
bb_roof_right["root"].rotation_euler = (0.0, 0.0, math.radians(-28.0))
bm_nbr = bmesh.new(); bmesh.ops.create_cube(bm_nbr, size=1.0)
for v in bm_nbr.verts: v.co.x *= 7.6; v.co.y *= 5.8; v.co.z *= 13.5
m_nbr = bpy.data.meshes.new("BBRoofNeighborRM"); bm_nbr.to_mesh(m_nbr); bm_nbr.free()
o_nbr = bpy.data.objects.new("BBRoofNeighborBldgR", m_nbr)
o_nbr.location = (27.30, 138.0, -7.40)
o_nbr.rotation_euler = (0.0, 0.0, math.radians(-28.0))
o_nbr.data.materials.append(mat_dawn_nb)
link_obj(o_nbr, col); o_nbr.parent = bb_roof_right_grp

# V13 OFFICIAL MV LUMINOUS PASTEL-MINT 3D BUTTERFLIES (#B8FFD4) in Tokyo Night Canyon & Dawn Rooftop!
canyon_butterflies = build_mv_butterflies(col, city_root, [
    {"pos": (-3.6, 33.5, 2.3), "scale": 0.56, "yaw":  28, "pitch": 26, "phase": 0.2, "freq": 3.5, "drift": ( 0.08, 0.14, 0.12)},
    {"pos": ( 3.4, 39.8, 2.9), "scale": 0.52, "yaw": -22, "pitch": 24, "phase": 1.3, "freq": 4.0, "drift": (-0.06, 0.16, 0.15)},
    {"pos": (-4.4, 50.8, 2.2), "scale": 0.58, "yaw":  35, "pitch": 28, "phase": 2.4, "freq": 3.3, "drift": ( 0.10, 0.12, 0.14)},
    {"pos": ( 4.4, 57.2, 3.6), "scale": 0.54, "yaw": -30, "pitch": 24, "phase": 3.5, "freq": 3.8, "drift": (-0.08, 0.15, 0.16)},
    {"pos": (-4.8, 66.2, 4.6), "scale": 0.62, "yaw":  28, "pitch": 34, "phase": 4.2, "freq": 3.6, "drift": ( 0.07, 0.14, 0.16)},
    {"pos": ( 5.6, 71.5, 4.2), "scale": 0.58, "yaw": -34, "pitch": 34, "phase": 5.1, "freq": 4.2, "drift": (-0.06, 0.12, 0.15)},
    {"pos": (-1.9, 75.5, 5.2), "scale": 0.64, "yaw":  18, "pitch": 30, "phase": 0.8, "freq": 3.4, "drift": ( 0.06, 0.18, 0.22)},
], prefix="MVBflyCity")

roof_butterflies = build_mv_butterflies(col, sky_root, [
    {"pos": (-5.2, 101.8, 2.9), "scale": 0.24, "yaw":  36, "pitch": 34, "phase": 0.4, "freq": 3.4, "drift": ( 0.14, 0.18, 0.22)},
    {"pos": ( 4.8, 101.2, 2.4), "scale": 0.28, "yaw": -32, "pitch": 28, "phase": 1.7, "freq": 3.9, "drift": (-0.10, 0.16, 0.20)},
    {"pos": (-6.4, 107.6, 5.4), "scale": 0.28, "yaw":  34, "pitch": 34, "phase": 2.9, "freq": 3.6, "drift": ( 0.12, 0.20, 0.24)},
    {"pos": ( 7.2, 107.6, 4.5), "scale": 0.34, "yaw": -28, "pitch": 30, "phase": 4.0, "freq": 4.1, "drift": (-0.08, 0.15, 0.24)},
    {"pos": ( 0.4, 111.5, 6.2), "scale": 0.38, "yaw":  28, "pitch": 32, "phase": 5.2, "freq": 3.5, "drift": ( 0.10, 0.22, 0.28)},
    {"pos": ( 6.4, 112.8, 7.6), "scale": 0.36, "yaw": -24, "pitch": 30, "phase": 0.9, "freq": 3.8, "drift": (-0.08, 0.20, 0.26)},
], prefix="MVBflyRoof")

# AUTOMATED 3D COLLISION & CLEARANCE AUDIT (GUARANTEES ZERO WALL / BUILDING / FENCE PENETRATION!)
bpy.context.view_layer.update()
def _world_bb(root_obj):
    pts = []
    def _rec(o):
        if o.type == 'MESH':
            pts.extend([o.matrix_world @ Vector(c) for c in o.bound_box])
        for ch in o.children: _rec(ch)
    _rec(root_obj)
    return (min(p.x for p in pts), max(p.x for p in pts),
            min(p.y for p in pts), max(p.y for p in pts),
            min(p.z for p in pts), max(p.z for p in pts))

_apt_bb = _world_bb(apt_root)
_rf_bb  = _world_bb(bb_roof_left_grp)
_rfr_bb = _world_bb(bb_roof_right_grp)
print(f"[AUDIT] Apt1K_A1 X[{_apt_bb[0]:.2f},{_apt_bb[1]:.2f}] Y[{_apt_bb[2]:.2f},{_apt_bb[3]:.2f}] Z[{_apt_bb[4]:.2f},{_apt_bb[5]:.2f}]", flush=True)
print(f"[AUDIT] RoofMV_L Y[{_rf_bb[2]:.2f},{_rf_bb[3]:.2f}] (FenceY=111.8 -> clear={_rf_bb[2]-111.8:.2f}m)", flush=True)
print(f"[AUDIT] RoofMV_R Y[{_rfr_bb[2]:.2f},{_rfr_bb[3]:.2f}] (FenceY=111.8 -> clear={_rfr_bb[2]-111.8:.2f}m)", flush=True)
assert _rf_bb[2] > 125.0, f"FAIL: RoofMVTowerL too close to Rooftop Fence ({_rf_bb[2]:.2f} <= 125.0)!"
assert _rfr_bb[2] > 125.0, f"FAIL: RoofMVTowerR too close to Rooftop Fence ({_rfr_bb[2]:.2f} <= 125.0)!"

# Camera Veil with RADIAL ROSE-GOLD SUNRISE FLARE (ZERO flat grey rectangle at 17.56s!)
bm_fl = bmesh.new(); bmesh.ops.create_grid(bm_fl, x_segments=1, y_segments=1, size=2.0)
uv_fl = bm_fl.loops.layers.uv.new("UVMap")
for f in bm_fl.faces:
    for lp in f.loops:
        lp[uv_fl].uv = ((lp.vert.co.x + 1.0) * 0.5, (lp.vert.co.y + 1.0) * 0.5)
m_fl = bpy.data.meshes.new("CamVeilM"); bm_fl.to_mesh(m_fl); bm_fl.free()
veil_quad = bpy.data.objects.new("CamVeil", m_fl)
veil_quad.location = (0.0, 0.0, -0.35)
link_obj(veil_quad, col); veil_quad.parent = cam_obj
mat_veil = bpy.data.materials.new("CamVeilMat")
mat_veil.use_nodes = True
if hasattr(mat_veil, "surface_render_method"):
    mat_veil.surface_render_method = 'BLENDED'
vnt = mat_veil.node_tree; vnt.nodes.clear()
v_out = vnt.nodes.new("ShaderNodeOutputMaterial")
v_em  = vnt.nodes.new("ShaderNodeEmission")
v_tr  = vnt.nodes.new("ShaderNodeBsdfTransparent")
v_mx  = vnt.nodes.new("ShaderNodeMixShader")
v_al  = vnt.nodes.new("ShaderNodeValue"); v_al.outputs[0].default_value = 0.0
v_rad_on = vnt.nodes.new("ShaderNodeValue"); v_rad_on.outputs[0].default_value = 0.0

v_tc = vnt.nodes.new("ShaderNodeTexCoord")
# Exact centered UV radial flare: (UV - (0.50, 0.42)) * (1.45, 2.05) -> blazing rose-gold sun core DEAD CENTER-LOWER THIRD!
v_sub = vnt.nodes.new("ShaderNodeVectorMath"); v_sub.operation = 'SUBTRACT'; v_sub.inputs[1].default_value = (0.50, 0.42, 0.0)
v_scl = vnt.nodes.new("ShaderNodeVectorMath"); v_scl.operation = 'MULTIPLY'; v_scl.inputs[1].default_value = (1.45, 2.05, 1.0)
w_len = vnt.nodes.new("ShaderNodeVectorMath"); w_len.operation = 'LENGTH'
v_rmp = vnt.nodes.new("ShaderNodeValToRGB")
v_rmp.color_ramp.interpolation = 'EASE'
v_rmp.color_ramp.elements[0].position = 0.00; v_rmp.color_ramp.elements[0].color = (1.00, 0.78, 0.88, 1.0)  # Luminous blush-rose sun core (ZERO dull orange!)
vr1 = v_rmp.color_ramp.elements.new(0.24);    vr1.color = PALETTE_MV["coral_pink"]                           # Official Nina Ai coral-pink (#F06277)!
vr2 = v_rmp.color_ramp.elements.new(0.55);    vr2.color = PALETTE_MV["twilight_rose"]                        # Radiant rose-magenta twilight halo!
v_rmp.color_ramp.elements[-1].position = 1.00; v_rmp.color_ramp.elements[-1].color = PALETTE_MV["midnight_indigo"]

v_cmix = vnt.nodes.new("ShaderNodeMix"); v_cmix.data_type = 'RGBA'
v_cmix.inputs[6].default_value = (0.002, 0.002, 0.004, 1.0)
vnt.links.new(v_tc.outputs["UV"], v_sub.inputs[0])
vnt.links.new(v_sub.outputs["Vector"], v_scl.inputs[0])
vnt.links.new(v_scl.outputs["Vector"], w_len.inputs[0])
vnt.links.new(w_len.outputs["Value"], v_rmp.inputs["Fac"])
vnt.links.new(v_rad_on.outputs[0], v_cmix.inputs[0])
vnt.links.new(v_rmp.outputs["Color"], v_cmix.inputs[7])
vnt.links.new(v_cmix.outputs[2], v_em.inputs["Color"])

vnt.links.new(v_al.outputs[0], v_mx.inputs["Fac"])
vnt.links.new(v_tr.outputs["BSDF"], v_mx.inputs[1])
vnt.links.new(v_em.outputs["Emission"], v_mx.inputs[2])
vnt.links.new(v_mx.outputs["Shader"], v_out.inputs["Surface"])
veil_quad.data.materials.append(mat_veil)

# ---------------------------------------------------------------------------
# 3D SCULPTED TYPOGRAPHY BEATS SYNCED TO EXACT data/lyrics.json WORD TIMESTAMPS!
# Spotify-style per-letter/per-word traveling light sweep + 12 non-redundant choreographies!
# ---------------------------------------------------------------------------
p_L01a = build_sculpted_3d_phrase(
    "L01a", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L01", [0, 1]),
    font_obj=FONT_SERIF, id_text="Untukmu", font_id=FONT_SANS,
    size=0.80, id_size=0.340, extrude=0.138, bevel=0.0,
    front_lit=(1.0, 0.98, 0.995, 1.0), front_dim=(0.76, 0.82, 0.96, 1.0),
    side_metal_col=(0.045, 0.088, 0.240, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.08, lit_emit_cap=1.85, add_soft_scrim=True, scrim_alpha=0.40
)

p_L01b = build_sculpted_3d_phrase(
    "L01b", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L01", [2]),
    font_obj=FONT_SANS, id_text="yang hanya", font_id=FONT_SANS,
    size=0.76, id_size=0.340, extrude=0.136, bevel=0.0,
    front_lit=(1.0, 0.96, 0.98, 1.0), front_dim=(0.78, 0.76, 0.92, 1.0),
    side_metal_col=PALETTE_MV["twilight_rose"], side_rough=0.14, side_metallic=0.90,
    tracking=1.05, lit_emit_cap=1.70, add_soft_scrim=True, scrim_alpha=0.30
)

p_L01c = build_sculpted_3d_phrase(
    "L01c", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L01", [3]),
    font_obj=FONT_SERIF, id_text="bisa kau lihat", font_id=FONT_SANS,
    size=0.84, id_size=0.370, extrude=0.145, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.76, 0.84, 0.96, 1.0),
    side_metal_col=(0.065, 0.240, 0.300, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.08, lit_emit_cap=1.85, add_soft_scrim=True, scrim_alpha=0.42
)

# L02a..b: Geometric Bold Sans-Serif (Rhythmic/fast verse progression in open night canyon!)
p_L02a = build_sculpted_3d_phrase(
    "L02a", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L02", [0, 1]),
    font_obj=FONT_SANS, id_text="Menatap sesuatu", font_id=FONT_SANS,
    size=0.84, id_size=0.460, extrude=0.146, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.74, 0.84, 0.96, 1.0),
    side_metal_col=PALETTE_MV["cyan_mint"], side_rough=0.14, side_metallic=0.92,
    tracking=1.05, word_space=0.78, lit_emit_cap=1.70
)

p_L02b = build_sculpted_3d_phrase(
    "L02b", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L02", [2]),
    font_obj=FONT_SANS, id_text="kau pandangi lekat", font_id=FONT_SANS,
    size=0.72, id_size=0.500, extrude=0.145, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.76, 0.84, 0.96, 1.0),
    side_metal_col=(0.085, 0.220, 0.360, 1.0), side_rough=0.12, side_metallic=0.94,
    chrome_front=True, tracking=1.04
)

# L02c1 & L02c2: Emotional Italic Serif in official Nina Ai Coral-Pink #F06277 family!
p_L02c_1 = build_sculpted_3d_phrase(
    "L02c1", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L02", [3, 4]),
    font_obj=FONT_SERIF, id_text="dirimu itu", font_id=FONT_SANS,
    size=0.92, id_size=0.440, extrude=0.135, bevel=0.0,
    front_lit=(0.98, 0.16, 0.28, 1.0), front_dim=(0.62, 0.10, 0.22, 1.0),
    side_metal_col=(0.24, 0.03, 0.10, 1.0), side_rough=0.15, side_metallic=0.90,
    tracking=1.08, lit_emit_cap=0.82, italic_shear=0.18
)

p_L02c_2 = build_sculpted_3d_phrase(
    "L02c2", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L02", [5, 6]),
    font_obj=FONT_SERIF, id_text="aku benci", font_id=FONT_SANS,
    size=0.92, id_size=0.560, extrude=0.135, bevel=0.0,
    front_lit=(1.00, 0.22, 0.36, 1.0), front_dim=(0.68, 0.14, 0.26, 1.0),
    side_metal_col=(0.26, 0.04, 0.12, 1.0), side_rough=0.16, side_metallic=0.88,
    tracking=1.08, lit_emit_cap=1.18, italic_shear=0.18
)

# L03a..b Twilight Rose-Pink / Violet Rooftop Beats:
# Luminous Pearl-Ivory front faces + Deep Metallic Twilight-Plum/Indigo extruded sidewalls -> razor-sharp bright contrast over Rose-Violet sky!
p_L03a_1 = build_sculpted_3d_phrase(
    "L03a1", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L03", [0]),
    font_obj=FONT_SERIF, id_text="Seolah terpesona", font_id=FONT_SANS,
    size=0.84, id_size=0.500, extrude=0.132, bevel=0.0,
    front_lit=(1.00, 0.98, 0.99, 1.0), front_dim=(0.86, 0.80, 0.92, 1.0),
    side_metal_col=(0.065, 0.025, 0.165, 1.0), side_rough=0.12, side_metallic=0.92,
    tracking=1.07, id_dark=False, lit_emit_cap=1.85
)

p_L03a_2 = build_sculpted_3d_phrase(
    "L03a2", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L03", [1, 2]),
    font_obj=FONT_SERIF, id_text="bagaikan sedang", font_id=FONT_SANS,
    size=0.82, id_size=0.390, extrude=0.130, bevel=0.0,
    front_lit=(1.00, 0.97, 0.99, 1.0), front_dim=(0.84, 0.80, 0.92, 1.0),
    side_metal_col=(0.095, 0.025, 0.175, 1.0), side_rough=0.12, side_metallic=0.92,
    tracking=1.07, id_dark=False, lit_emit_cap=1.85
)

p_L03a_3 = build_sculpted_3d_phrase(
    "L03a3", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L03", [3]),
    font_obj=FONT_SERIF, id_text="terpaku indah,", font_id=FONT_SANS,
    size=0.96, id_size=0.500, extrude=0.134, bevel=0.0,
    front_lit=(1.00, 0.95, 0.98, 1.0), front_dim=(0.86, 0.78, 0.90, 1.0),
    side_metal_col=(0.145, 0.024, 0.145, 1.0), side_rough=0.12, side_metallic=0.92,
    tracking=1.06, id_dark=False, lit_emit_cap=1.90, italic_shear=0.18
)

p_L03b_1 = build_sculpted_3d_phrase(
    "L03b1", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L03", [4, 5]),
    font_obj=FONT_SERIF, id_text="seolah sedang", font_id=FONT_SANS,
    size=0.88, id_size=0.480, extrude=0.138, bevel=0.0,
    front_lit=(1.00, 0.98, 1.00, 1.0), front_dim=(0.82, 0.86, 0.96, 1.0),
    side_metal_col=(0.045, 0.065, 0.220, 1.0), side_rough=0.11, side_metallic=0.94,
    tracking=1.06, id_dark=False, lit_emit_cap=1.90, italic_shear=0.18
)

p_L03b_2 = build_sculpted_3d_phrase(
    "L03b2", typo_col,
    words_data=load_lyrics_words(LYRICS_JSON, "L03", [6]),
    font_obj=FONT_SERIF, id_text="jatuh cinta", font_id=FONT_SANS,
    size=1.08, id_size=0.700, extrude=0.145, bevel=0.0,
    front_lit=(1.00, 0.99, 1.00, 1.0), front_dim=(0.85, 0.88, 0.98, 1.0),
    side_metal_col=(0.035, 0.055, 0.210, 1.0), side_rough=0.10, side_metallic=0.95,
    tracking=1.06, id_dark=False, lit_emit_cap=1.95, italic_shear=0.18
)

# ---------------------------------------------------------------------------
# ASYMMETRIC SPEED-GRAPH CAMERA CHOREOGRAPHY (FluidMotionEngine / AE Speed Graph!)
# - Zero dead-stop v=0 braking, continuous C1 floating drift across every phrase.
# - Beat-rhythmic wide room sweep (130 BPM accents) -> physical sliding balcony doors -> smooth canyon -> continuous crane climb onto rooftop (ZERO 17.28s hard-cut!).
# ---------------------------------------------------------------------------
CAM_POS_KEYS = [
    # 0. Real 92k MacBook Pro Opening Asymmetric Speed-Graph Push-In (00:00 - 00:03.60, aligned to -19.98 deg lid!)
    ( 0.00, ( 2.35, -12.80,  3.38), 'glide'),
    ( 0.92, ( 1.35, -11.05,  2.88), 'whip_in'),
    ( 1.90, ( _btn_world.x - 0.16, -5.18, _btn_world.z + 1.72), 'flow'),
    ( 2.22, ( _btn_world.x - 0.14, -5.04, _btn_world.z + 1.68), 'arrive'),
    ( 2.72, ( _scr_world.x - 0.36, -7.25, _scr_world.z + 2.40), 'flow'),
    ( 3.22, ( _scr_world.x - 0.30, -6.95, _scr_world.z + 2.30), 'whip_out'),
    ( 3.60, ( _scr_world.x - 0.12, -2.10, _scr_world.z + 0.70), 'cut'),
    # 1. BEAT-RHYTHMIC WIDE FLOWING ROOM SWEEP (03.64s - 10.98s, C1 continuous momentum, sliding balcony doors glide open 8.40..10.35s!)
    ( 3.64, (-2.25,  18.25,  0.38), 'whip_in'),
    ( 4.56, (-1.65,  19.35,  0.16), 'flow'),
    ( 5.48, (-1.10,  20.25,  0.04), 'glide'),
    ( 6.85, (-0.52,  21.45,  0.02), 'arrive'),
    ( 8.25, (-0.28,  22.85,  0.08), 'flow'),
    ( 9.65, (-0.12,  24.15,  0.15), 'glide'),
    (10.60, (-0.04,  24.85,  0.18), 'flow'),
    # 2. SMOOTH WELL-PACED VOLUMETRIC NIGHT CANYON (11.02..17.20s, ZERO 51 m/s spikes, ZERO v=0 stops!)
    (11.02, (-0.02,  25.25,  0.20), 'flow'),
    (11.95, (-0.06,  26.35,  0.22), 'whip_s'),
    (12.30, (-0.04,  28.40,  0.28), 'flow'),
    (12.80, ( 0.08,  29.65,  0.38), 'whip_s'),
    (13.20, ( 0.35,  32.80,  0.75), 'flow'),
    (13.85, ( 0.65,  35.10,  1.45), 'whip_s'),
    (14.30, ( 0.72,  41.20,  2.85), 'flow'),
    (14.84, ( 0.55,  43.40,  2.70), 'whip_s'),
    (15.28, (-0.55,  50.20,  1.85), 'flow'),
    (15.78, (-0.75,  52.30,  1.75), 'whip_s'),
    (16.12, (-1.15,  58.20,  1.70), 'flow'),
    (16.56, ( 0.65,  60.40,  1.65), 'whip_s'),
    (16.86, ( 0.85,  64.80,  1.40), 'flow'),
    # 3. CONTINUOUS CRANE WHIP-CLIMB CREST OVER CANYON RIDGE ONTO TWILIGHT ROOFTOP (17.20..17.95s, ZERO 'cut'!)
    (17.20, ( 0.45,  68.40,  2.35), 'whip_s'),
    (17.62, (-0.55,  83.20,  6.85), 'arrive'),
    # 4. DYNAMIC FLOWING TWILIGHT ROOFTOP (18.04..22.20s -> EXACT Act II seam at 22.20s!)
    (18.04, (-0.85,  91.20,  3.35), 'flow'),
    (18.48, (-0.35,  93.40,  3.25), 'glide'),
    (18.88, ( 0.85,  95.20,  3.05), 'flow'),
    (19.48, ( 2.15,  96.40,  2.85), 'glide'),
    (19.86, ( 1.55,  97.60,  1.65), 'flow'),
    (20.36, ( 2.35,  99.10,  2.35), 'glide'),
    (20.80, ( 3.45, 101.10,  3.22), 'flow'),
    (21.24, ( 3.72, 101.85,  3.26), 'glide'),
    (21.62, ( 3.10, 101.40,  2.74), 'flow'),
    (22.20, ( 2.35,  99.40,  2.86), 'flow'),
]

CAM_LOOK_KEYS = [
    ( 0.00, ( 0.00, -1.35, -0.58), 'glide'),
    ( 0.92, ( 0.00, -1.10, -0.44), 'whip_in'),
    ( 1.90, ( _btn_world.x, _btn_world.y, _btn_world.z), 'flow'),
    ( 2.22, ( _btn_world.x, _btn_world.y, _btn_world.z), 'arrive'),
    ( 2.72, ( _scr_world.x, _scr_world.y, _scr_world.z - 0.06), 'flow'),
    ( 3.22, ( _scr_world.x, _scr_world.y, _scr_world.z - 0.04), 'whip_out'),
    ( 3.60, ( _scr_world.x, _scr_world.y, _scr_world.z), 'cut'),
    # Wide beat-rhythmic room sightline (sofa/bed/phone -> study desk/bookshelves -> open sliding balcony -> glowing city!)
    ( 3.64, ( 0.85, 22.80, -0.42), 'whip_in'),
    ( 4.56, ( 1.15, 22.40, -0.50), 'flow'),
    ( 5.48, ( 1.20, 22.90, -0.44), 'glide'),
    ( 6.85, ( 0.95, 23.85, -0.22), 'arrive'),
    ( 8.25, ( 0.28, 26.20, -0.02), 'flow'),
    ( 9.65, ( 0.02, 29.20,  0.14), 'glide'),
    (10.60, (-0.04, 31.20,  0.20), 'flow'),
    # Smooth unified canyon sightline (single-source orientation -> ZERO DAMPED_TRACK tug-of-war!)
    (11.02, (-0.06, 32.20,  0.24), 'flow'),
    (11.95, (-0.04, 34.00,  0.28), 'whip_s'),
    (12.30, ( 0.05, 36.20,  0.34), 'flow'),
    (12.80, ( 0.14, 38.40,  0.46), 'whip_s'),
    (13.20, ( 0.22, 41.20,  0.88), 'flow'),
    (13.85, ( 0.18, 44.50,  1.65), 'whip_s'),
    (14.30, (-1.10, 52.00,  3.85), 'flow'),
    (14.84, (-1.05, 54.50,  3.75), 'whip_s'),
    (15.28, ( 0.65, 62.00,  2.35), 'flow'),
    (15.78, ( 0.55, 64.50,  2.25), 'whip_s'),
    (16.12, ( 0.25, 68.50,  2.05), 'flow'),
    (16.56, ( 0.35, 71.50,  2.15), 'whip_s'),
    (16.86, ( 0.20, 76.50,  2.55), 'flow'),
    # Continuous soaring sightline cresting over rooftop ridge into twilight sky!
    (17.20, (-0.15, 84.50,  4.20), 'whip_s'),
    (17.62, (-1.05, 98.50,  3.90), 'arrive'),
    # Dynamic flowing rooftop sightlines -> EXACT Act II handoff at 22.20s!
    (18.04, (-1.45, 100.50, 3.30), 'flow'),
    (18.48, (-1.10, 102.00, 3.25), 'glide'),
    (18.88, ( 1.45, 103.50, 3.18), 'flow'),
    (19.48, ( 2.40, 104.80, 3.15), 'glide'),
    (19.86, ( 2.25, 105.80, 3.32), 'flow'),
    (20.36, ( 3.10, 107.20, 3.40), 'glide'),
    (20.80, ( 6.50, 108.50, 3.38), 'flow'),
    (21.24, ( 6.20, 109.20, 3.65), 'glide'),
    (21.62, ( 4.20, 109.20, 6.65), 'flow'),
    (22.20, ( 3.60, 109.20, 7.55), 'flow'),
]

# UNIDIRECTIONAL CINEMA BANKING ROLL (ZERO back-and-forth wobble, clamped strictly within [-12.0, +12.0] deg!)
CAM_ROLL_KEYS = [
    ( 0.00,  -1.5, 'arrive'),
    ( 0.90,   0.0, 'flow'),
    ( 3.60,   0.0, 'cut'),
    ( 3.64,   0.0, 'flow'),
    (11.02,   0.0, 'flow'),
    (12.30,   3.5, 'glide'),
    (13.85,   7.5, 'glide'),
    (15.28,  10.0, 'flow'),
    (16.86,   6.5, 'whip_s'),
    (17.62,   0.0, 'arrive'),
    (18.88,  -3.5, 'glide'),
    (20.80,  -2.5, 'glide'),
    (21.62,   0.0, 'flow'),
    (22.20,   0.0, 'flow'),
]

CAM_LENS_KEYS = [
    ( 0.00, 32.5, 'glide'),
    ( 0.92, 35.0, 'whip_in'),
    ( 1.90, 52.0, 'flow'),
    ( 2.22, 53.0, 'arrive'),
    ( 2.72, 38.0, 'flow'),
    ( 3.22, 38.8, 'whip_out'),
    ( 3.60, 52.0, 'cut'),
    # Wide architectural room sweep lens (20.5mm -> 27.5mm gliding out balcony!)
    ( 3.64, 20.5, 'whip_in'),
    ( 5.48, 21.5, 'glide'),
    ( 6.85, 22.5, 'arrive'),
    ( 8.25, 24.0, 'flow'),
    ( 9.65, 26.5, 'glide'),
    (11.02, 29.0, 'flow'),
    (13.85, 27.5, 'whip_s'),
    (14.30, 24.0, 'flow'),
    (15.28, 25.5, 'flow'),
    (16.12, 27.5, 'flow'),
    (16.86, 26.5, 'whip_s'),
    (17.20, 24.5, 'whip_s'),
    (17.62, 22.0, 'arrive'),
    (18.04, 26.0, 'flow'),
    (18.88, 29.0, 'flow'),
    (19.86, 27.5, 'flow'),
    (20.80, 26.0, 'flow'),
    (21.62, 29.0, 'flow'),
    (22.20, 28.0, 'flow'),
]

# Place ALL 12 Act I World-Anchored 3D Phrases cleanly inside camera safe margins at their hold frames!
def _place_act1_phrase(p_ent, t_hold, dist, off_right=0.0, off_up=0.0, eyaw=0.0, epitch=-2.0):
    cp = eval_keyed_spline(CAM_POS_KEYS,  t_hold, vec=True)
    cl = eval_keyed_spline(CAM_LOOK_KEYS, t_hold, vec=True)
    cr = math.degrees(clamp_roll_rad(t_hold, math.radians(eval_keyed_spline(CAM_ROLL_KEYS, t_hold, vec=False))))
    fwd = (cl - cp).normalized()
    cam_rot = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(cr), 4, 'Z')
    cam_right = (cam_rot @ Vector((1.0, 0.0, 0.0))).normalized()
    cam_up    = (cam_rot @ Vector((0.0, 1.0, 0.0))).normalized()
    p_ent["root"].location = cp + fwd * dist + cam_right * off_right + cam_up * off_up
    orient_phrase_to_cam_lock(p_ent["root"], cp, cl, cr, extra_yaw_deg=eyaw, extra_pitch_deg=epitch)

_phrase_hold_specs = [
    (p_L01a,   11.45, 4.40,  0.00,  0.14,   6.0, -2.0),  # Crisp ivory in wide-open balcony air (doors smoothly slid open!)
    (p_L01b,   12.50, 4.55,  0.05,  0.12,  -5.0, -2.0),  # Crisp tack-sharp "shika"
    (p_L01c,   13.45, 4.85, -0.04,  0.22,   5.0, -2.0),  # Clean open night canyon
    (p_L02a,   14.55, 6.10,  0.48,  0.24,  -4.0, -2.0),  # Shifted clear of left facade LED!
    (p_L02b,   15.52, 6.30, -0.45,  0.14,   7.0, -2.0),  # Split-Left vs Right facade LED
    (p_L02c_1, 16.28, 5.40,  0.00,  0.16,   0.0, -2.0),  # Vibrant Coral-Rose italic "kimi ga"
    (p_L02c_2, 16.95, 4.45,  0.02,  0.10,  -4.0, -2.0),  # Hero Coral-Crimson "kirai da" entering canyon crest!
    (p_L03a_1, 18.22, 6.20,  0.75,  0.34,  -6.0, -2.0),  # Luminous Pearl-Ivory serif clear of left rooftop LED!
    (p_L03a_2, 19.08, 6.00,  0.00,  0.18,   0.0, -2.0),  # Dynamic lateral tracking parallax "iru ka no"
    (p_L03a_3, 20.00, 5.90,  0.00,  0.20,   6.0, -2.0),  # Serif Italic "you na,"
    (p_L03b_1, 20.92, 6.20, -1.05,  0.44,   6.0, -2.0),  # Luminous serif clear of right rooftop LED!
    (p_L03b_2, 21.75, 7.40,  0.00,  0.22,  -5.0, -2.0),  # Sweeping Serif Italic Finale "you na"!
]
for _pe, _th, _d, _or, _ou, _ey, _ep in _phrase_hold_specs:
    _place_act1_phrase(_pe, _th, _d, _or, _ou, _ey, _ep)
bpy.context.view_layer.update()

# 12 DISTINCT NON-REDUNDANT 3D CHOREOGRAPHIES (ZERO consecutive duplicates!)
ACT1_BEAT_SPECS = [
    ("L01a",  p_L01a,   10.98, 12.10, 'hinge_flip',      0.42, 0.18),
    ("L01b",  p_L01b,   12.10, 12.78, 'parallax_split',  0.34, 0.16),
    ("L01c",  p_L01c,   12.78, 13.94, 'editorial_wipe',  0.40, 0.20),
    ("L02a",  p_L02a,   13.94, 14.94, 'gravity_settle',  0.40, 0.18),
    ("L02b",  p_L02b,   14.94, 15.84, 'depth_converge',  0.40, 0.18),
    ("L02c1", p_L02c_1, 15.84, 16.60, 'spiral_unfurl',   0.34, 0.16),
    ("L02c2", p_L02c_2, 16.60, 17.28, 'orbital_arc',     0.36, 0.18),
    ("L03a1", p_L03a_1, 17.70, 18.48, 'horizon_ascend',  0.40, 0.16),
    ("L03a2", p_L03a_2, 18.48, 19.56, 'fan_spread',      0.42, 0.18),
    ("L03a3", p_L03a_3, 19.56, 20.36, 'ribbon_arc',      0.36, 0.16),
    ("L03b1", p_L03b_1, 20.36, 21.24, 'kinetic_cascade', 0.38, 0.16),
    ("L03b2", p_L03b_2, 21.24, 22.35, 'monolith_rise',   0.44, 0.22),
]

# Precompute World Bounding-Box Centers for Cam_Focus_Anchor & Figure-8 Eye-Leading Butterflies!
_act1_phrase_centers = {}
_act1_phrase_widths  = {}
for _sk, _pe, _, _, _, _, _ in ACT1_BEAT_SPECS:
    _c_v, _w_v = get_phrase_world_bbox(_pe)
    _act1_phrase_centers[_sk] = _c_v
    _act1_phrase_widths[_sk]  = _w_v

_phone_center = get_object_world_bbox_center(apt_info["phone_root"])
_desk_anchor_obj = apt_info["macbook"].get("laptop_root")
_mbp_center   = get_object_world_bbox_center(_desk_anchor_obj) if _desk_anchor_obj else (apt_info["origin"] + apt_info["desk_local"])
_room_wide_pt = apt_info["origin"] + Vector((0.35, 5.20, 1.15))
_bfly_canyon_pt = Vector((0.0, 29.0, 0.35))

# Figure-8 eye-leading butterfly paths bridging exit of phrase i -> entrance of phrase i+1!
ACT1_CANYON_EYE_LEAD = [
    (11.80, 12.25, _act1_phrase_centers["L01a"], _act1_phrase_centers["L01b"]),
    (12.60, 13.05, _act1_phrase_centers["L01b"], _act1_phrase_centers["L01c"]),
    (13.70, 14.20, _act1_phrase_centers["L01c"], _act1_phrase_centers["L02a"]),
    (14.75, 15.20, _act1_phrase_centers["L02a"], _act1_phrase_centers["L02b"]),
    (15.65, 16.05, _act1_phrase_centers["L02b"], _act1_phrase_centers["L02c1"]),
    (16.45, 16.85, _act1_phrase_centers["L02c1"], _act1_phrase_centers["L02c2"]),
]
ACT1_ROOF_EYE_LEAD = [
    (18.30, 18.75, _act1_phrase_centers["L03a1"], _act1_phrase_centers["L03a2"]),
    (19.35, 19.80, _act1_phrase_centers["L03a2"], _act1_phrase_centers["L03a3"]),
    (20.15, 20.60, _act1_phrase_centers["L03a3"], _act1_phrase_centers["L03b1"]),
    (21.05, 21.55, _act1_phrase_centers["L03b1"], _act1_phrase_centers["L03b2"]),
]

def _act1_focus_dist(t, pos, look):
    if 3.62 <= t < 5.20:
        return max(0.8, (_phone_center - pos).length)
    for _sk, ent, t0_b, t1_b, _, _, _ in ACT1_BEAT_SPECS:
        if t0_b <= t < t1_b:
            return max(1.2, (_act1_phrase_centers[_sk] - pos).length)
    return max(1.2, (look - pos).length)

scene.frame_start = 0
scene.frame_end = TOTAL_FRAMES

# Asymmetric Speed-Graph BEZIER F-Curves (C1 continuous floating drift, ZERO v=0 dead stops, ZERO 17.28s hard-cut!)
setup_cinema_camera_fcurves(
    cam_obj, cam_data, CAM_POS_KEYS, CAM_LOOK_KEYS, CAM_ROLL_KEYS, CAM_LENS_KEYS,
    fps=FPS, t_start=0.0, total_frames=TOTAL_FRAMES,
    focus_dist_fn=_act1_focus_dist,
    hold_windows=[],
    noise_ranges=[(3.68, 10.95), (17.75, 22.15)],
    cut_times=[3.60],
    floor_z_min=-1.25,
    motion_style='speed_graph',
)

# Unified Single-Source Camera Orientation: Cam_Focus_Anchor tracks the exact unified look spline cleanly
# without DAMPED_TRACK fighting rotation_euler or causing LINEAR influence snaps!
ACT1_ANCHOR_KEYS = [(tk, pt, mode) for tk, pt, mode in CAM_LOOK_KEYS]
cam_focus_anchor, cam_damped_track = attach_focus_anchor(
    cam_obj, col, ACT1_ANCHOR_KEYS, [], fps=FPS, t_start=0.0, total_frames=TOTAL_FRAMES, enable_track=False
)

# Audio-Reactive 30Hz-140Hz Bass Driver via sound_to_samples / sound_bake on audio_v3.wav!
bass_drv = bake_audio_bass_driver(scene, col, WAV_PATH, FPS, t_offset_sec=0.0, low=30.0, high=140.0)
enforce_eevee_no_dither(scene)

def set_clip_tex(slab, clip_name, local_t_sec):
    n_max = CLIP_COUNTS.get(clip_name, 1)
    idx = (int(round(max(0.0, local_t_sec) * 24.0)) % max(1, n_max)) + 1
    fp = os.path.join(MV_CLIPS_DIR, clip_name, f"f_{idx:04d}.jpg")
    swap_image_node_file(slab["tex"], fp, colorspace='sRGB')

def eval_dynamic_props(fr):
    t = fr / FPS
    scene.frame_set(fr)

    # Motion blur stays 100% ON through the continuous city->rooftop whip-climb (17.15..17.75s, shutter=0.56)!
    # Disabled ONLY on the single screen-portal cut at 3.60s and crisp YouTube spinner hold.
    in_cut_seam = (3.58 <= t <= 3.66)
    in_spinner_hold = (2.60 <= t <= 3.32)
    scene.render.use_motion_blur = ALLOW_MOTION_BLUR and (not in_cut_seam) and (not in_spinner_hold)
    u_crest_mb = math.sin(math.pi * clamp01((t - 17.12) / 0.66)) if (17.12 <= t <= 17.78) else 0.0
    scene.render.motion_blur_shutter = lerp(SHUTTER_VAL, min(0.58, SHUTTER_VAL + 0.13), u_crest_mb)

    # Dynamic Shallow DoF locked LIVE to active 3D text center with fstop >= 2.2 (100% tack-sharp "shika" & all lyrics!)
    cam_data.dof.use_dof = True
    active_w = 0.0
    active_sk = None
    for _sk, _ent, t0_b, t1_b, _, _, _ in ACT1_BEAT_SPECS:
        if t0_b <= t < t1_b:
            active_w = _act1_phrase_widths.get(_sk, 2.4)
            active_sk = _sk
            break
    if active_sk is not None:
        cam_data.dof.focus_distance = max(1.2, (_act1_phrase_centers[active_sk] - cam_obj.matrix_world.translation).length)
    if t < 3.62:
        cam_data.dof.aperture_fstop = 2.8
    elif t < 5.20:
        cam_data.dof.aperture_fstop = 2.8
    elif t < 10.98:
        cam_data.dof.aperture_fstop = 2.2
    else:
        cam_data.dof.aperture_fstop = compute_dynamic_fstop(cam_data.dof.focus_distance, active_w, cam_data.lens, min_fstop=2.2, max_fstop=3.2)

    # Smooth Lamp & "さよなら" Smartphone Ramp-In across 03.58s -> 03.85s (eliminates 03.62->03.75 hard exposure jump!)
    bass_m = bass_drv["mult"](fr, 0.12, 0.18)
    u_room_in = lerp(0.42, 1.0, smootherstep((t - 3.60) / 0.25)) if t >= 3.58 else 0.0
    if apt_info.get("bed_lamp_light"):
        apt_info["bed_lamp_light"].energy = apt_info["bed_lamp_light"]["base_energy"] * u_room_in
    if apt_info.get("phone_emit"):
        apt_info["phone_emit"].outputs[0].default_value = 2.45 * u_room_in
    if apt_info.get("phone_light"):
        apt_info["phone_light"].energy = apt_info["phone_light"]["base_energy"] * u_room_in
    for _al in apt_info.get("ambient_lights", []):
        _al.energy = _al["base_energy"] * u_room_in
    if apt_info.get("macbook_bounce_light"):
        _bl = apt_info["macbook_bounce_light"]
        _bl.energy = _bl["base_energy"] * u_room_in * bass_m

    # Audio-Reactive Bass Pulse (+12%..+18%) on Tokyo Canyon Neon Signs & Bokeh Motes!
    c_meta = CANYON_DYNAMIC_META.get(city_root.name)
    if c_meta:
        for em_n, base_e in c_meta.get("neon_emit_nodes", []):
            em_n.outputs[0].default_value = base_e * bass_m
        for mt_m, base_m in c_meta.get("mote_mats", []):
            bsdf_m = mt_m.node_tree.nodes.get("Principled BSDF")
            if bsdf_m:
                bsdf_m.inputs["Emission Strength"].default_value = base_m * bass_m

    # Reduced red bloom radius on "kimi ga / kirai da" (15.88s..17.25s) so crimson text stays razor-sharp!
    if 15.80 <= t <= 17.30:
        comp["set_glare"](size=4, threshold=1.95, mix=-0.76)
    else:
        comp["set_glare"](size=7, threshold=1.50, mix=-0.54)

    # Typography lights + Smooth Cross-Blend Moon -> Twilight Rose-Pink Sun across 16.75s..17.90s (ZERO 1-frame jump!)
    u_tl = smootherstep((t - 10.96) / 0.25)
    for lo in (L_TYPO_KEY, L_TYPO_RIM, L_TYPO_WARM):
        lo.hide_render = (u_tl < 0.01)
    u_dawn_blend = smootherstep((t - 16.75) / 1.15) if t >= 16.75 else 0.0
    u_ms = smootherstep((t - 10.60) / 0.45) * (1.0 - smootherstep((t - 16.85) / 0.75))
    L_WORLD_MOON.hide_render = (t < 10.60) or (u_ms < 0.005)
    L_WORLD_MOON.data.energy = 2.4 * u_ms
    L_WORLD_MOON.data.color = (0.58, 0.64, 1.0)

    # Twilight Rose-Pink / Magenta Sun cross-fades seamlessly across 16.85s..17.90s (ZERO dull orange!)
    u_sun_in = smootherstep((t - 16.85) / 1.05) if t >= 16.85 else 0.0
    L_WORLD_DAWN_SUN.hide_render = (u_sun_in < 0.005)
    L_WORLD_DAWN_SUN.data.energy = lerp(0.0, 4.3, u_sun_in)
    L_WORLD_DAWN_SUN.data.color = (1.00, 0.56, 0.72)

    u_bal = 1.0 - smootherstep((t - 12.75) / 0.50)
    L_TYPO_KEY.location = vlerp((-3.8, 3.2, -2.2), (-1.10, 0.95, -2.95), u_bal)
    L_TYPO_KEY.rotation_euler = (math.radians(lerp(-26.0, -30.0, u_bal)), math.radians(lerp(-50.0, -38.0, u_bal)), 0.0)
    L_TYPO_KEY.data.size = lerp(0.90, 0.65, u_bal)
    L_TYPO_KEY.data.size_y = lerp(0.90, 0.65, u_bal)
    L_TYPO_RIM.location = vlerp((4.6, 0.4, -4.4), (1.35, -0.35, -3.85), u_bal)
    # Bright crisp front key + vivid rim lighting smoothly cross-blended into Twilight Rooftop (17.3..22.2s)!
    L_TYPO_KEY.data.energy = lerp(lerp(420.0, 185.0, u_bal) * u_tl, 275.0, u_dawn_blend)
    L_TYPO_KEY.data.color  = (lerp(0.90, 1.00, u_dawn_blend), lerp(0.96, 0.94, u_dawn_blend), lerp(1.00, 0.97, u_dawn_blend))
    L_TYPO_RIM.data.energy = lerp(lerp(90.0, 48.0, u_bal) * u_tl, 135.0, u_dawn_blend)
    L_TYPO_RIM.data.color  = (
        lerp(PALETTE_MV["coral_pink"][0], PALETTE_MV["cyan_mint"][0], u_dawn_blend * 0.45),
        lerp(PALETTE_MV["coral_pink"][1], PALETTE_MV["cyan_mint"][1], u_dawn_blend * 0.45),
        lerp(PALETTE_MV["coral_pink"][2], PALETTE_MV["cyan_mint"][2], u_dawn_blend * 0.45),
    )
    L_TYPO_WARM.data.energy = 0.0

    # 100% CONTINUOUS PHYSICAL ENVIRONMENTS:
    # - Balcony sliding glass doors physically glide wide open 8.40s..10.35s (ZERO 1-frame pop-hide!)
    # - sky_root enters early at 16.20s behind mist crest & city_root stays behind camera until 18.30s (ZERO binary swap!)
    set_tree_vis(yt_stage,  t < 3.62)
    set_tree_vis(apt_root,  3.62 <= t < 14.20)
    if 3.62 <= t < 14.20:
        door_open_u = clamp01((t - 8.40) / 1.95)
        animate_balcony_doors(apt_info, door_open_u)
    set_tree_vis(city_root, 3.62 <= t < 18.30)
    set_tree_vis(sky_root,  t >= 16.20)

    # CONTINUOUS CHRONOLOGICAL SKY & HDRI CROSS-BLEND (16.75s -> 17.90s: ZERO 1-frame color jump!)
    if t < 3.62:
        mix_studio.inputs["Fac"].default_value = 1.0
        mix_ref.inputs["Fac"].default_value = 0.0
        rmp_sky.color_ramp.elements[0].color = (0.004, 0.004, 0.014, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.005, 0.005, 0.018, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.002, 0.003, 0.010, 1.0)
        cld_mix.inputs[7].default_value = (0.006, 0.006, 0.016, 1.0)
        bg_cam.inputs["Strength"].default_value = 0.85
    else:
        mix_studio.inputs["Fac"].default_value = 0.0
        bg_ref_n.inputs["Strength"].default_value = 1.25
        u_sw = u_dawn_blend
        mix_ref.inputs["Fac"].default_value = u_sw
        rmp_sky.color_ramp.elements[0].color = (lerp(0.068, 0.94, u_sw), lerp(0.036, 0.22, u_sw), lerp(0.195, 0.42, u_sw), 1.0)
        rmp_sky.color_ramp.elements[1].color = (lerp(0.024, 0.68, u_sw), lerp(0.028, 0.16, u_sw), lerp(0.135, 0.56, u_sw), 1.0)
        rmp_sky.color_ramp.elements[2].color = (lerp(0.008, 0.16, u_sw), lerp(0.010, 0.09, u_sw), lerp(0.052, 0.44, u_sw), 1.0)
        cld_mix.inputs[7].default_value = (lerp(0.42, 1.00, u_sw), lerp(0.22, 0.62, u_sw), lerp(0.48, 0.80, u_sw), 1.0)
        base_night_bg = 1.24 if (10.95 <= t <= 14.00) else 1.32
        bg_cam.inputs["Strength"].default_value = lerp(base_night_bg, 1.66, u_sw)

    # Camera Veil (subtle aperture breath on screen portal at 3.55s & delicate rose-magenta sunrise mist crest 17.18..17.74s!)
    if 3.52 <= t <= 3.74:
        va = smootherstep((t - 3.52) / 0.08) * (1.0 - smootherstep((t - 3.60) / 0.14)) * 0.48
        v_rad_on.outputs[0].default_value = 0.0
        v_em.inputs["Strength"].default_value = 0.60
        v_al.outputs[0].default_value = va
        veil_quad.hide_render = (va < 0.005)
    elif 17.16 <= t <= 17.78:
        va = math.sin(math.pi * clamp01((t - 17.16) / 0.62)) * 0.20
        v_rad_on.outputs[0].default_value = 1.0
        v_em.inputs["Strength"].default_value = 1.15
        v_al.outputs[0].default_value = va
        veil_quad.hide_render = (va < 0.005)
    else:
        veil_quad.hide_render = True
        v_al.outputs[0].default_value = 0.0

    # ZONE 0: SMOOTH 3-STAGE YOUTUBE CLICK (HOVER -> PRESS + DELICATE THIN RIPPLE -> SMOOTH MODAL FADE -> RAZOR-CRISP CENTERED SPINNER!)
    if t < 3.62:
        cu = ease_in_out_quint(clamp01((t - 0.25) / 1.50))
        cx = lerp(1.38, yt_bx + 0.06, cu) + 0.12 * math.sin(math.pi * cu)
        cz = lerp(-0.88, yt_bz - 0.01, cu) - 0.08 * math.sin(math.pi * cu)

        # Stage 1: Hover Anticipation (1.68s..2.00s) -> Button lifts smoothly (ALWAYS >= 1.005 so ZERO slivers peek behind!)
        hov = smootherstep((t - 1.68) / 0.24)
        # Stage 2: Tactile Press & Rebound (2.00s..2.22s) -> Depresses inward & dims cleanly + delicate translucent ripple!
        press_down = smootherstep((t - 2.00) / 0.10)
        press_up   = smootherstep((t - 2.14) / 0.08)
        clk = press_down * (1.0 - press_up)

        btn_sc = 1.005 + 0.050 * hov - 0.050 * clk
        btn_em = 1.00 + 0.18 * hov - 0.42 * clk
        btn_y  = -0.020 + 0.009 * clk

        # Stage 3: Silky 0.36s Modal Fade-Out (2.22s..2.58s) -> Camera 100% settled by 2.72s -> Crisp Thin Spinner (2.68s..3.32s)!
        cover_a = smootherstep((t - 2.22) / 0.36)
        yt_cover_alpha.outputs[0].default_value = cover_a
        yt_loader_cover.hide_render = (cover_a < 0.005)

        btn_vis = (cover_a < 0.995)
        set_tree_vis(yt_btn["root"], btn_vis)
        if btn_vis:
            yt_btn["root"].location = (yt_bx, btn_y, yt_bz)
            yt_btn["root"].scale = (btn_sc, btn_sc, btn_sc)
            yt_btn["emit"].outputs[0].default_value = btn_em * (1.0 - cover_a)

        set_tree_vis(cursor_obj, cover_a < 0.88)
        cursor_obj.location = (cx, -0.052 + 0.012 * clk, cz)
        c_sc = max(0.05, (1.0 - 0.16 * clk) * (1.0 - cover_a * 0.7))
        cursor_obj.scale = (c_sc, c_sc, c_sc)

        # Delicate Thin Translucent Material Click Ripple (2.02s..2.32s)
        u_rip = clamp01((t - 2.02) / 0.30)
        rip_a = math.sin(math.pi * u_rip) * (1.0 - u_rip * 0.55) * 0.30 if (0.0 < u_rip < 1.0) else 0.0
        rip_r = lerp(0.04, 0.28, ease_out_expo(u_rip))
        click_ripple_obj.location = (yt_bx + 0.06, -0.032, yt_bz - 0.01)
        click_ripple_obj.scale = (rip_r, 1.0, rip_r)
        click_ripple_alpha.outputs[0].default_value = rip_a
        click_ripple_obj.hide_render = (rip_a < 0.01)

        # Razor-Crisp Thin Centered YouTube Spinner (fades in AFTER camera settles -> ZERO smeared banana!)
        sp_in  = smootherstep((t - 2.66) / 0.18)
        sp_out = 1.0 - smootherstep((t - 3.24) / 0.18)
        sp_a = sp_in * sp_out
        sp_sc = lerp(0.80, 1.0, sp_in) * lerp(1.14, 1.0, sp_out)
        spinner_alpha.outputs[0].default_value = sp_a
        spinner_root.hide_render = (sp_a < 0.01)
        spinner_arc.hide_render  = (sp_a < 0.01)
        spinner_root.scale = (sp_sc, sp_sc, sp_sc)
        spinner_root.rotation_euler = (0.0, -t * 3.0, 0.0)

    # LIVE WIND-BLOWN SHEER CURTAINS + POWERLINE WIND SWAY + ALL 6 GLOWING CITY FACADE VISUALIZATION SCREENS!
    if 3.62 <= t < 14.20:
        animate_wind_curtains(apt_info, t, wind_amp=0.22, wind_speed=2.4)
    if 3.62 <= t < 18.30:
        for _bb_vis, _bclip_nm, _boff_s, _ in canyon_vis_screens:
            set_clip_tex(_bb_vis, _bclip_nm, max(0.0, t - 3.60 + _boff_s))
        if 12.80 <= t <= 18.30:
            animate_powerlines_wind(city_root, t)
    if t >= 16.20:
        rc_l = "roof_2" if t < 19.20 else "roof_1"
        rc_r = "roof_4" if t < 21.10 else "roof_3"
        set_clip_tex(bb_roof_left,  rc_l, max(0.0, t - 16.20))
        set_clip_tex(bb_roof_right, rc_r, max(0.0, t - 16.20))

    # Animate Official MV Luminous Pastel-Mint 3D Butterflies with Figure-8 Eye-Leading Paths!
    if 3.62 <= t < 18.30:
        animate_mv_butterflies(canyon_butterflies, t, t_ref=11.0, eye_lead_paths=ACT1_CANYON_EYE_LEAD)
    if t >= 16.20:
        animate_mv_butterflies(roof_butterflies, t, t_ref=17.62, eye_lead_paths=ACT1_ROOF_EYE_LEAD)

    # LAYERED PER-CHARACTER 3D KINETIC LYRICS + SYNCHRONIZED 2D STATIC LOWER-THIRD SUBTITLE OVERLAY!
    active_sub_key, active_sub_alpha = None, 0.0
    for sub_k, ent, t_min, t_max, style, ent_dur, exit_dur in ACT1_BEAT_SPECS:
        if t_min <= t < t_max:
            u_vis = animate_sculpted_phrase(ent, t, style=style, t_min=t_min, t_max=t_max, ent_dur=ent_dur, exit_dur=exit_dur)
            if u_vis > active_sub_alpha:
                active_sub_key, active_sub_alpha = sub_k, u_vis
        else:
            set_tree_vis(ent["root"], False)
    comp["set_subtitle"](active_sub_key, active_sub_alpha)

def normalize_monotonic_mtimes(folder):
    """Guarantee strictly ascending file modification timestamps so Photos shows exact 001..N order in ANY sort mode!"""
    pngs = sorted(fn for fn in os.listdir(folder) if fn.endswith(".png"))
    base_t = time.time() - len(pngs) - 5.0
    for idx_m, fn in enumerate(pngs):
        fp = os.path.join(folder, fn)
        ts_m = base_t + idx_m
        try:
            os.utime(fp, (ts_m, ts_m))
        except OSError:
            pass

if MODE in ("stills", "hero"):
    gallery = [
        ( 0.45, "01_00.45s_macbook_soft_lamp_on.png"),
        ( 2.85, "02_02.85s_youtube_settled_spinner.png"),
        ( 4.10, "03_04.10s_mv_room_oled_diag.png"),
        ( 6.60, "04_06.60s_mv_room_bed_cosmos.png"),
        (11.30, "05_11.30s_L01a_kimini_world3d.png"),
        (12.35, "06_12.35s_L01b_shika_noscramb.png"),
        (13.45, "07_13.45s_L01c_mienai_world3d.png"),
        (14.55, "08_14.55s_L02a_nanika_centered.png"),
        (16.95, "09_16.95s_L02c2_kiraida_cal_bfly.png"),
        (18.22, "10_18.22s_L03a1_roof_mint_bfly.png"),
        (20.92, "11_20.92s_L03b1_koisuru_right_led.png"),
        (21.75, "12_21.75s_L03b2_youna_sky_bfly.png"),
    ]
    if ONLY_SET is None:
        for fn in os.listdir(STILL_V5):
            if fn.endswith(".png"):
                try: os.remove(os.path.join(STILL_V5, fn))
                except OSError: pass
    t0 = time.time()
    rendered_n = 0
    for ts_s, fname in gallery:
        prefix = fname.split("_")[0]
        if ONLY_SET is not None and prefix not in ONLY_SET:
            continue
        fr = int(round(ts_s * FPS))
        eval_dynamic_props(fr)
        out_p = os.path.join(STILL_V5, fname)
        scene.render.filepath = out_p
        bpy.ops.render.render(write_still=True)
        purge_unused_images()
        rendered_n += 1
        print(f"V9_HERO t={ts_s:5.2f}s -> {fname} ({time.time()-t0:.1f}s elapsed)", flush=True)
    normalize_monotonic_mtimes(STILL_V5)
    print(f"V9_HERO_DONE ({rendered_n}) in {time.time()-t0:.1f}s", flush=True)

elif MODE == "seq":
    seq_out_dir = OUT_DIR_OVERRIDE if OUT_DIR_OVERRIDE else SEQ_V5
    os.makedirs(seq_out_dir, exist_ok=True)
    is_chunk = (FRAME_START is not None or FRAME_END is not None)
    if ONLY_SET is None and not is_chunk and not SKIP_EXISTING:
        for fn in os.listdir(seq_out_dir):
            if fn.endswith(".png"):
                try: os.remove(os.path.join(seq_out_dir, fn))
                except OSError: pass
    # 100% UNIFORM CONSTANT-FPS SEQUENCE + INCLUSIVE --frame-start/--frame-end CHUNKING FOR 8 GB RAM!
    step_uniform = max(1, int(round(FPS / SEQ_FPS)))
    frames = list(range(0, TOTAL_FRAMES + 1, step_uniform))
    t0 = time.time()
    rendered_n = 0
    skipped_n = 0
    chunk_lbl = f" chunk=[{FRAME_START if FRAME_START is not None else 0}..{FRAME_END if FRAME_END is not None else TOTAL_FRAMES}]" if is_chunk else ""
    print(f"[V8_SEQ] Uniform {SEQ_FPS} FPS (step={step_uniform}/{FPS}f, dt={step_uniform/FPS:.4f}s), total={len(frames)} frames{chunk_lbl} -> {seq_out_dir}", flush=True)
    for idx_s, fr in enumerate(frames):
        if FRAME_START is not None and fr < FRAME_START:
            continue
        if FRAME_END is not None and fr > FRAME_END:
            continue
        prefix = f"{idx_s+1:03d}"
        if ONLY_SET is not None and prefix not in ONLY_SET:
            continue
        ts_s = fr / FPS
        fname = f"{prefix}_{ts_s:05.2f}s_f{fr:03d}.png"
        out_p = os.path.join(seq_out_dir, fname)
        if SKIP_EXISTING and is_valid_png_file(out_p, min_bytes=2048):
            skipped_n += 1
            continue
        eval_dynamic_props(fr)
        scene.render.filepath = out_p
        bpy.ops.render.render(write_still=True)
        purge_unused_images()
        rendered_n += 1
        if rendered_n % 5 == 0 or idx_s == len(frames) - 1:
            el = time.time() - t0
            print(f"[V8_SEQ] rendered={rendered_n} skipped={skipped_n} ({prefix} {ts_s:.2f}s) | {el:.1f}s elapsed", flush=True)
    if not is_chunk:
        normalize_monotonic_mtimes(seq_out_dir)
    print(f"V8_SEQ_DONE (rendered={rendered_n}, skipped={skipped_n}) in {(time.time()-t0)/60:.2f}m", flush=True)

elif MODE == "probe":
    print("=== ACT I COLAB T4 MATHEMATICAL FRAMING, COLLISION, MESH, UV & ANTI-DITHER PROBE ===", flush=True)
    def _wverts(root_obj):
        pts = []
        def _rec(o):
            if o.type == 'MESH' and len(o.data.vertices) > 0:
                mw = o.matrix_world
                pts.extend([mw @ v.co for v in o.data.vertices])
            for ch in o.children: _rec(ch)
        _rec(root_obj)
        return pts

    def _bbox_overlaps(a, b, tol=0.01):
        return (a[0] + tol < b[1] and a[1] - tol > b[0] and
                a[2] + tol < b[3] and a[3] - tol > b[2] and
                a[4] + tol < b[5] and a[5] - tol > b[4])

    # 1. Audit ZERO DITHERED translucent materials
    dither_bad = [
        m.name for m in bpy.data.materials
        if getattr(m, "surface_render_method", "") == 'DITHERED'
        and not m.name.startswith(("CharF_", "FrontMat_", "SideMetal_", "ID_"))
        and m.use_nodes and any(
            n.type == 'BSDF_TRANSPARENT' or (n.type == 'BSDF_PRINCIPLED' and n.inputs["Alpha"].default_value < 0.995)
            for n in m.node_tree.nodes
        )
    ]
    print(f"[DITHER_AUDIT] translucent DITHERED count={len(dither_bad)} ({dither_bad})", flush=True)

    # 2. Audit 3D glyph mesh integrity (especially "Kimi ni" L01a!) -> zero cracked/zero-front/zero-side glyphs!
    mesh_ok = True
    for _sk, _pe, _, _, _, _, _ in ACT1_BEAT_SPECS:
        for _ce in _pe["chars"]:
            _m = _ce["obj"].data
            _n_front = sum(1 for p in _m.polygons if p.material_index == 0)
            _n_side  = sum(1 for p in _m.polygons if p.material_index == 1)
            if _n_front == 0 or _n_side == 0 or len(_m.vertices) < 12:
                print(f"[GLYPH_AUDIT] WARN {_sk}/{_ce['obj'].name}: verts={len(_m.vertices)} front={_n_front} side={_n_side}", flush=True)
                mesh_ok = False
    print(f"[GLYPH_AUDIT] 12 Act I sculpted phrases mesh integrity: {'PASS' if mesh_ok else 'WARN'}", flush=True)

    # 3. Audit 1:1 UV proportion on 92k MacBook Pro opening display + all 6 glowing city facade screens + 2 rooftop screens!
    uv_ok = True
    _ok_mbp, _dst_ar, _src_ar = verify_uv_aspect_1to1(YT_W, YT_H, yt_img_path, label="MacBookPro_Display", tol=0.01)
    uv_ok = uv_ok and _ok_mbp
    for _idx_v, (_bb_v, _, _, _bimg_v) in enumerate(canyon_vis_screens):
        _ok_v, _, _ = verify_uv_aspect_1to1(5.60, 3.15, _bimg_v, label=f"CityVis_{_idx_v}")
        uv_ok = uv_ok and _ok_v
    _ok_rl, _, _ = verify_uv_aspect_1to1(6.40, 3.60, os.path.join(MV_CLIPS_DIR, "roof_2", "f_0001.jpg"), label="RoofBB_L")
    _ok_rr, _, _ = verify_uv_aspect_1to1(6.40, 3.60, os.path.join(MV_CLIPS_DIR, "roof_4", "f_0001.jpg"), label="RoofBB_R")
    uv_ok = uv_ok and _ok_rl and _ok_rr
    print(f"[UV_AUDIT] All Act I screens 1:1 UV aspect (MBP={_dst_ar:.4f}/{_src_ar:.4f}): {'PASS' if uv_ok else 'WARN'}", flush=True)

    # 4. HARD BOUNDING-BOX COLLISION & OPENING MACBOOK DESK-GROUNDING AUDIT!
    collision_errors = []
    eval_dynamic_props(int(round(0.45 * FPS)))
    bpy.context.view_layer.update()
    _z_desk = studio_info["z_desk"]
    _z_mat_top = studio_info["z_mat_top"]
    _mbp_bb = _world_bb(studio_info["mbp_holder"])
    _mbp_gap = (_mbp_bb[4] - _z_mat_top) if _mbp_bb else 99.0
    if abs(_mbp_gap) > 0.015:
        collision_errors.append(f"MBP_GROUND_ERR:z_min={_mbp_bb[4]:.4f} vs mat_top={_z_mat_top:.4f} (gap={_mbp_gap:+.4f}m)")
    _desk_ground_errs = []
    for _dp in studio_info.get("desk_props", []):
        _dp_bb = _world_bb(_dp)
        if _dp_bb is None:
            continue
        _dg = _dp_bb[4] - _z_desk
        if abs(_dg) > 0.015:
            _desk_ground_errs.append(f"{_dp.name}(gap={_dg:+.4f}m)")
        if _mbp_bb and _bbox_overlaps(_mbp_bb, _dp_bb, tol=0.01):
            collision_errors.append(f"OPENING_COLLISION:MacBookPro<->{_dp.name}")
    if _desk_ground_errs:
        collision_errors.append(f"DESK_PROP_GROUND_ERR:{_desk_ground_errs}")
    # Verify NO duplicate laptop exists inside Act I bedroom (include_laptop=False)
    _apt_mbps = [o.name for o in apt_root.children_recursive if "MBP" in o.name or "MacBook" in o.name]
    if _apt_mbps:
        collision_errors.append(f"DUP_BEDROOM_LAPTOP:{_apt_mbps[:4]}")
    print(
        f"[OPENING_MBP_AUDIT] MacBook92k z_gap={_mbp_gap:+.4f}m vs mat_top={_z_mat_top:.3f}m | "
        f"desk_props={len(studio_info.get('desk_props', []))} grounded | bedroom_dup_laptop={len(_apt_mbps)} -> "
        f"{'PASS' if (abs(_mbp_gap) <= 0.015 and not _desk_ground_errs and not _apt_mbps) else 'FAIL'}",
        flush=True
    )

    eval_dynamic_props(int(round(4.10 * FPS)))
    bpy.context.view_layer.update()

    def _named_bb(nm):
        o = bpy.data.objects.get(nm)
        return _world_bb(o) if o is not None else None

    room_checks = [
        ("Apt1K_A1_CornerPlant", "Apt1K_A1_WallL"),
        ("Apt1K_A1_CornerPlant", "Apt1K_A1_WinWallL"),
        ("Apt1K_A1_CornerPlant", "Apt1K_A1_CurtainL"),
        ("Apt1K_A1_CornerPlant", "Apt1K_A1_CurtainR"),
        ("Apt1K_A1_CornerPlant", "Apt1K_A1_SlidePaneGrp_0"),
        ("Apt1K_A1_CornerPlant", "Apt1K_A1_SlidePaneGrp_1"),
        ("Apt1K_A1_LoungeSofa",  "Apt1K_A1_DoorFrame"),
        ("Apt1K_A1_LoungeSofa",  "Apt1K_A1_DoorLeaf"),
        ("Apt1K_A1_LoungeSofa",  "Apt1K_A1_WallL"),
    ]
    for _na, _nb in room_checks:
        _ba, _bb = _named_bb(_na), _named_bb(_nb)
        if _ba and _bb and _bbox_overlaps(_ba, _bb, tol=0.01):
            collision_errors.append(f"ROOM_COLLISION:{_na}<->{_nb}")
    _cl_bb = _named_bb("Apt1K_A1_CeilLamp")
    _ceil_z = apt_info["origin"].z + apt_info["dims"][2]
    if _cl_bb and _cl_bb[5] > _ceil_z + 0.01:
        collision_errors.append(f"CEIL_PENETRATION:CeilLamp Z_max={_cl_bb[5]:.2f} > {_ceil_z:.2f}")

    # Verify balcony sliding glass doors physically glide WIDE OPEN before camera exits (10.50s)!
    eval_dynamic_props(int(round(10.50 * FPS)))
    bpy.context.view_layer.update()
    _sp0_bb = _named_bb("Apt1K_A1_SlidePaneGrp_0")
    _sp1_bb = _named_bb("Apt1K_A1_SlidePaneGrp_1")
    _door_gap = (_sp1_bb[0] - _sp0_bb[1]) if (_sp0_bb and _sp1_bb) else 0.0
    if _door_gap < 2.80:
        collision_errors.append(f"DOOR_NOT_OPEN:gap={_door_gap:.2f}m < 2.80m at t=10.50s")
    print(f"[DOOR_AUDIT] t=10.50s sliding balcony clear opening={_door_gap:.2f}m ({'PASS' if _door_gap >= 2.80 else 'FAIL'})", flush=True)

    # Verify ZERO Neon Sign / Utility Pole / Powerline / Street Lamp / AC Unit collides with ANY of the 6 LED screens!
    eval_dynamic_props(int(round(14.55 * FPS)))
    bpy.context.view_layer.update()
    _led_bbs = []
    for _bb_v, _, _, _ in canyon_vis_screens:
        _led_bbs.append((_bb_v["root"].name, _world_bb(_bb_v["root"])))

    _city_prop_objs = [
        o for o in city_root.children
        if o.name.startswith(("TkyNeonSign_", "MasterStreetLamp", "StLamp_", "MasterCanyonAC", "CanyonAC_"))
    ]
    for _po in _city_prop_objs:
        _pbb = _world_bb(_po)
        for _lnm, _lbb in _led_bbs:
            if _bbox_overlaps(_pbb, _lbb, tol=0.01):
                collision_errors.append(f"CITY_LED_COLLISION:{_po.name}<->{_lnm}")

    # Verify utility poles & powerlines against every LED screen at actual polygon level (since poles/wires are merged meshes)
    for _m_nm in ("TkyUtilPoles", "TkyPowerLines"):
        _mo = bpy.data.objects.get(_m_nm)
        if _mo and _mo.type == 'MESH':
            _mw = _mo.matrix_world
            for _lnm, _lbb in _led_bbs:
                _hit = False
                for _v in _mo.data.vertices:
                    _wp = _mw @ _v.co
                    if (_lbb[0] <= _wp.x <= _lbb[1] and _lbb[2] <= _wp.y <= _lbb[3] and _lbb[4] <= _wp.z <= _lbb[5]):
                        _hit = True
                        break
                if _hit:
                    collision_errors.append(f"CITY_LED_MESH_HIT:{_m_nm}<->{_lnm}")

    # Verify ZERO 'CONSTANT' cut on 17.28s & smooth city->rooftop transition
    _has_17s_cut = False
    if cam_obj.animation_data and cam_obj.animation_data.action:
        for _fc in cam_obj.animation_data.action.fcurves:
            if _fc.data_path == "location":
                for _kp in _fc.keyframe_points:
                    _tk = _kp.co.x / float(FPS)
                    if 16.0 <= _tk <= 18.0 and _kp.interpolation == 'CONSTANT':
                        _has_17s_cut = True
    if _has_17s_cut:
        collision_errors.append("TRANSITION_FAIL:CONSTANT cut still present in 16..18s")
    coll_ok = (len(collision_errors) == 0)
    print(f"[COLLISION_AUDIT] Room/Door/Sign/Pole/Wire/LED collisions={len(collision_errors)} ({collision_errors}) -> {'PASS' if coll_ok else 'FAIL'}", flush=True)

    probe_targets = [
        ( 0.45, "01 MBP_Open",  None,     studio_info["mbp_holder"]),
        ( 2.08, "02 YT_Click",  None,     yt_btn["root"]),
        ( 2.95, "02b YT_Spin",  None,     yt_win["root"]),
        ( 4.10, "03 WideRoomA", None,     apt_info["phone_root"]),
        ( 6.85, "04 WideRoomB", None,     apt_info["macbook"]["laptop_root"]),
        (11.45, "05 L01a",      p_L01a,   None),
        (12.50, "06 L01b",      p_L01b,   None),
        (13.45, "07 L01c",      p_L01c,   None),
        (14.55, "08 L02a",      p_L02a,   bb_canyon_L["root"]),
        (16.95, "09 L02c2",     p_L02c_2, None),
        (17.45, "09b Crest",    None,     None),
        (18.22, "10 L03a1",     p_L03a_1, bb_roof_left["root"]),
        (20.92, "11 L03b1",     p_L03b_1, bb_roof_right["root"]),
        (21.75, "12 L03b2",     p_L03b_2, None),
    ]
    all_ok = (len(dither_bad) == 0) and mesh_ok and uv_ok and coll_ok
    for ts_s, lbl, p_ent, extra_obj in probe_targets:
        fr = int(round(ts_s * FPS))
        eval_dynamic_props(fr)
        bpy.context.view_layer.update()
        cp = cam_obj.location
        msg = f"[{lbl:12s} t={ts_s:5.2f}s lens={cam_data.lens:4.1f}mm f/{cam_data.dof.aperture_fstop:.1f} cam=({cp.x:.2f},{cp.y:.2f},{cp.z:.2f})]"
        if p_ent is not None:
            rpts = []
            for ce in p_ent["chars"]: rpts.extend(_wverts(ce["obj"]))
            ru = [world_to_camera_view(scene, cam_obj, p).x for p in rpts]
            rv = [world_to_camera_view(scene, cam_obj, p).y for p in rpts]
            ok_u = (min(ru) > 0.03 and max(ru) < 0.97)
            ok_v = (min(rv) > 0.12 and max(rv) < 0.90)
            msg += f" ROM u[{min(ru):.2f},{max(ru):.2f}] v[{min(rv):.2f},{max(rv):.2f}]"
            if not (ok_u and ok_v):
                msg += " !!WARN_CLIP!!"
                all_ok = False
        if extra_obj is not None:
            epts = _wverts(extra_obj)
            if epts:
                eu = [world_to_camera_view(scene, cam_obj, p).x for p in epts]
                ev = [world_to_camera_view(scene, cam_obj, p).y for p in epts]
                ez = [world_to_camera_view(scene, cam_obj, p).z for p in epts]
                msg += f" | OBJ u[{min(eu):.2f},{max(eu):.2f}] v[{min(ev):.2f},{max(ev):.2f}] z={min(ez):.1f}m"
        print(msg, flush=True)
    print(f"=== ACT I PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)

elif MODE == "qa":
    os.makedirs(QA_OUT, exist_ok=True)
    for ts_s in QA_TIMES:
        fr = int(round(ts_s * FPS))
        eval_dynamic_props(fr)
        out_p = os.path.join(QA_OUT, f"qa_{ts_s:05.2f}s.png")
        scene.render.filepath = out_p
        bpy.ops.render.render(write_still=True)
        purge_unused_images()
        print(f"ACT1_QA t={ts_s:05.2f}s -> {out_p}", flush=True)
