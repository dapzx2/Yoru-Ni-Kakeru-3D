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
    clamp01, lerp, vlerp, smootherstep, ease_out_expo, ease_in_out_expo, ease_in_out_quint,
    eval_keyed_spline, build_am_buttery_track, make_dawn_neighbor_mat,
    DAWN_SUN_RAY_DIR, build_shared_world_sky_cam, update_shared_world_sky_cam,
    orient_phrase_to_cam_lock, link_obj, set_tree_vis, make_pbr_mat, build_oled_frame,
    build_modern_oled_tv_3d, build_small_macos_cursor, build_youtube_spinner, build_click_ripple,
    build_architectural_billboard, build_youtube_intro_studio,
    build_hyperreal_apartment, build_hyperreal_tokyo_canyon, build_hyperreal_dawn_rooftop,
    build_sculpted_3d_phrase, animate_sculpted_phrase, compute_word_sync_windows,
    build_mv_butterflies, animate_mv_butterflies,
    configure_cycles_colab, apply_glare_safe, is_valid_png_file, swap_image_node_file, purge_unused_images,
)

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODE = "stills"   # probe | stills | hero | seq
ENGINE = "cycles"
QUALITY = "colab_final"  # colab_preview | colab_final | draft | preview | final
FPS = None
RES_OVERRIDE = None
SAMPLES_OVERRIDE = None
SEQ_FPS = None
FRAME_START = None
FRAME_END = None
OUT_DIR_OVERRIDE = None
SKIP_EXISTING = True
ONLY_SET = None

for i, a in enumerate(argv):
    if a == "--mode" and i + 1 < len(argv): MODE = argv[i + 1]
    elif a == "--engine" and i + 1 < len(argv): ENGINE = argv[i + 1]
    elif a == "--quality" and i + 1 < len(argv): QUALITY = argv[i + 1]
    elif a == "--preset" and i + 1 < len(argv): QUALITY = argv[i + 1]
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

if FPS is None:
    FPS = 60 if QUALITY == "colab_final" else (30 if QUALITY in ("colab_preview", "motion_preview") else 24)
if SEQ_FPS is None:
    SEQ_FPS = FPS

BLENDER_DIR  = SCRIPT_DIR.parent
PROJ         = BLENDER_DIR.parent
ASSETS_D     = str(BLENDER_DIR / "assets")
TEX_DIR      = str(BLENDER_DIR / "assets" / "textures")
CC0_DIR      = str(BLENDER_DIR / "assets" / "cc0")
FONT_DIR     = str(BLENDER_DIR / "assets" / "fonts")
MV_CLIPS_DIR = str(BLENDER_DIR / "assets" / "textures" / "mv_clips")
STILL_V5     = str(Path(OUT_DIR_OVERRIDE).resolve()) if (OUT_DIR_OVERRIDE and MODE in ("stills", "hero")) else str(PROJ / "renders" / "act1" / "hero")
SEQ_V5       = str(Path(OUT_DIR_OVERRIDE).resolve()) if (OUT_DIR_OVERRIDE and MODE == "seq") else str(PROJ / "renders" / "act1" / "sequence")
os.makedirs(STILL_V5, exist_ok=True)
os.makedirs(SEQ_V5, exist_ok=True)

with open(os.path.join(TEX_DIR, "ui_rects.json"), "r", encoding="utf-8") as f:
    UI_RECTS = json.load(f)

CLIP_COUNTS = {
    nm: len([x for x in os.listdir(os.path.join(MV_CLIPS_DIR, nm)) if x.endswith(".jpg")])
    for nm in os.listdir(MV_CLIPS_DIR)
    if os.path.isdir(os.path.join(MV_CLIPS_DIR, nm))
}
TOTAL_SEC = 22.20
TOTAL_FRAMES = int(round(TOTAL_SEC * FPS))

# ---------------------------------------------------------------------------
# HYPER-REALISTIC CYCLES PATH TRACING (COLAB T4 GPU AUTO-DETECT + ORIGINAL LOOK)
# ---------------------------------------------------------------------------
scene = bpy.context.scene
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

RCFG = configure_cycles_colab(
    scene, quality=QUALITY, fps=FPS, res_override=RES_OVERRIDE, samples_override=SAMPLES_OVERRIDE,
    max_bounces=4, diffuse_bounces=2, glossy_bounces=3, transmission_bounces=4,
    transparent_max_bounces=12, volume_bounces=0, sample_clamp_indirect=8.0, shutter_default=0.42,
    motion_preview_transparent_bounces=8,
)
RES_X, RES_Y = RCFG["res_x"], RCFG["res_y"]
SAMPLES = RCFG["samples"]
ALLOW_MB = RCFG["allow_motion_blur"]
SKIP_TEX_DEFAULT = bool(RCFG.get("skip_tex", False))
OUT_EXT = str(RCFG.get("file_ext", ".png"))

scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Punchy'
scene.view_settings.exposure = 0.15

# Subtle Cinema Halation / Fog Glow (Blender 4.5.9 LTS safe; bypassed in motion_preview for max speed!)
if RCFG.get("use_compositor", True):
    scene.use_nodes = True
    cnt = scene.node_tree
    cnt.nodes.clear()
    c_rl = cnt.nodes.new("CompositorNodeRLayers")
    c_gl = cnt.nodes.new("CompositorNodeGlare")
    apply_glare_safe(c_gl, threshold=1.50, size=7, mix=-0.54)
    c_out = cnt.nodes.new("CompositorNodeComposite")
    cnt.links.new(c_rl.outputs["Image"], c_gl.inputs["Image"])
    cnt.links.new(c_gl.outputs["Image"], c_out.inputs["Image"])
else:
    scene.use_nodes = False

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
bg_ref_d = wnt.nodes.new("ShaderNodeBackground"); bg_ref_d.inputs["Strength"].default_value = 1.38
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

# Branch 2 (Camera Visible Sky): V25 Shared Procedural Horizon-to-Zenith Gradient + Front-Left Sunrise Corona + 2-Octave Backlit Clouds!
sky_nodes = build_shared_world_sky_cam(wnt, w_tc, w_sep)
bg_cam = sky_nodes["bg_cam"]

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
ld_moon.energy = 2.4; ld_moon.color = (0.64, 0.76, 1.0); ld_moon.angle = math.radians(9.0)
L_WORLD_MOON = bpy.data.objects.new("WorldMoonSun", ld_moon)
L_WORLD_MOON.rotation_euler = Vector((0.52, 0.42, -0.74)).normalized().to_track_quat('-Z', 'Y').to_euler()
link_obj(L_WORLD_MOON, col)

ld_dsun = bpy.data.lights.new("WorldDawnSun", type='SUN')
ld_dsun.energy = 3.2; ld_dsun.color = (1.0, 0.74, 0.52); ld_dsun.angle = math.radians(10.0)
L_WORLD_DAWN_SUN = bpy.data.objects.new("WorldDawnSun", ld_dsun)
L_WORLD_DAWN_SUN.rotation_euler = DAWN_SUN_RAY_DIR.to_track_quat('-Z', 'Y').to_euler()
link_obj(L_WORLD_DAWN_SUN, col)

# ---------------------------------------------------------------------------
# V8 100% MANIFOLD-CLEAN, HIGH-READABILITY PRO EDITORIAL DISPLAY FONTS
# Verified bad_chars=[] on every Act I glyph (ZERO squished Syne blobs, ZERO skinny InstrumentSerif, ZERO broken Bodoni/Playfair!)
# ---------------------------------------------------------------------------
FONT_MINCHO_EB   = bpy.data.fonts.load(os.path.join(FONT_DIR, "ShipporiMincho-ExtraBold.ttf"))
FONT_GOTHIC_BK   = bpy.data.fonts.load(os.path.join(FONT_DIR, "ZenKakuGothicNew-Black.ttf"))
FONT_JAKARTA_EB  = bpy.data.fonts.load(os.path.join(FONT_DIR, "PlusJakartaSans-ExtraBold.ttf"))
FONT_CORMORANT_B = bpy.data.fonts.load(os.path.join(FONT_DIR, "CormorantGaramond-Bold.ttf"))
FONT_SF_HEAVY    = bpy.data.fonts.load(os.path.join(FONT_DIR, "SF-Pro-Display-Heavy.otf"))

# ---------------------------------------------------------------------------
# BUILD ALL 4 PHYSICALLY CONNECTED 3D ZONES (0 HARD CUTS 00:00..22.20s!)
# ---------------------------------------------------------------------------
YT_Y_SHIFT    = 6.20   # MacBook screen sits at world Y=6.20, 2.80m directly in front of Apartment Y=9.0!
ROOF_Z_OFFSET = 29.50  # Dawn Rooftop sits atop 44m glass skyscraper at Z=+28.65m (Rotunda Z<=17.4m hidden cleanly below parapet during L04!)

# ZONE 0 (Y = 6.20): REAL 92K-VERTEX MACBOOK PRO + SCREEN-THROUGH 3D PORTAL APERTURE!
yt_stage = bpy.data.objects.new("Zone0_YTStage_Root", None)
yt_stage.location = (0.0, YT_Y_SHIFT, 0.0)
link_obj(yt_stage, col)
studio_info = build_youtube_intro_studio(col, CC0_DIR, yt_stage, yt_w=5.38, yt_h=3.455, tex_assets_dir=TEX_DIR, portal_mode=True)
laptop_root = studio_info["laptop_root"]
screen_anchor = studio_info["screen_anchor"]
portal_open_val = studio_info["portal_open_val"]
portal_shutter = studio_info["portal_shutter"]
portal_rear_wall_objs = studio_info["portal_rear_wall_objs"]
STUDIO_LIGHTS_BASE = studio_info.get("studio_lights", [])
studio_col = studio_info.get("studio_col", None)
YT_W = studio_info["screen_w"]
YT_H = studio_info["screen_h"]

yt_win = build_oled_frame(
    "YTIntro", col, w=YT_W, h=YT_H, depth=0.012, radius=0.04, bezel_pad=0.0,
    image_path=os.path.join(TEX_DIR, "yt_base_hd.png"),
    emission_strength=1.12, physical_glass=True, skip_bezel=True
)
yt_win["root"].parent = screen_anchor
yt_win["root"].location = (0.0, -0.008, 0.0)

# Wrap YTIntro screen shader output with portal transparency MixShader so screen opens into 3D Bedroom behind it!
_yt_smat = yt_win["screen"].data.materials[0]
_yt_snt = _yt_smat.node_tree
_yt_sout = next((n for n in _yt_snt.nodes if n.type == 'OUTPUT_MATERIAL'), None)
_yt_sin = _yt_sout.inputs["Surface"].links[0].from_socket if (_yt_sout and _yt_sout.inputs["Surface"].is_linked) else None
yt_screen_portal_val = _yt_snt.nodes.new("ShaderNodeValue")
yt_screen_portal_val.outputs[0].default_value = 0.0
if _yt_sout and _yt_sin:
    _yt_snt.links.remove(_yt_sout.inputs["Surface"].links[0])
    _yt_str = _yt_snt.nodes.new("ShaderNodeBsdfTransparent")
    _yt_smx = _yt_snt.nodes.new("ShaderNodeMixShader")
    _yt_snt.links.new(yt_screen_portal_val.outputs[0], _yt_smx.inputs["Fac"])
    _yt_snt.links.new(_yt_sin, _yt_smx.inputs[1])
    _yt_snt.links.new(_yt_str.outputs["BSDF"], _yt_smx.inputs[2])
    _yt_snt.links.new(_yt_smx.outputs["Shader"], _yt_sout.inputs["Surface"])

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
if studio_col is not None:
    for _st_r in (yt_win["root"], yt_btn["root"]):
        for _st_m in _st_r.children_recursive:
            if _st_m.type == 'MESH' and _st_m.name not in studio_col.objects:
                studio_col.objects.link(_st_m)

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

# ZONE 1 (Y = 9..26, width=7.4 -> WallL=-3.55): V13 OFFICIAL MV STYLIZED 1K BEDROOM + GROUNDED 65" OLED TV!
apt_root = build_hyperreal_apartment(col, CC0_DIR, tex_assets_dir=TEX_DIR, y_start=9.0, length=17.0, width=7.4, height=3.85)
apt_back_wall = bpy.data.objects.get("AptBackWall")
APT_LIGHTS_BASE = [
    (o.data, float(o.data.energy))
    for o in apt_root.children_recursive
    if o.type == 'LIGHT' and o.data is not None
]
mv_apt = build_modern_oled_tv_3d(
    "MVAptModernTV", col, w=2.48, h=1.40,
    image_path=os.path.join(MV_CLIPS_DIR, "apt", "f_0001.jpg"),
    emission_strength=0.92, spill_color=(0.95, 0.52, 0.72), spill_energy=54.0, parent=apt_root
)
mv_apt["root"].location = (-3.22, 16.80, -1.65 + 0.680 * 1.05)
mv_apt["root"].rotation_euler = (0.0, 0.0, math.radians(90.0))

# ZONE 2 (Y = 29..96): Tokyo Night Canyon + Dawn Cloud Ascent Layers (dist towers clamped < 25.8m below Rooftop!)
city_root = build_hyperreal_tokyo_canyon(col, CC0_DIR, tex_assets_dir=TEX_DIR, y_start=29.0, y_end=96.0, roof_clearance_z=ROOF_Z_OFFSET - 1.40)
_cloud_mat = bpy.data.materials.get("TkySkyCloudLayerMat")
cloud_alpha_node = _cloud_mat.node_tree.nodes.get("CloudAlpha") if (_cloud_mat and _cloud_mat.use_nodes) else None
cloud_tint_node  = _cloud_mat.node_tree.nodes.get("CloudTint")  if (_cloud_mat and _cloud_mat.use_nodes) else None
cloud_objs = [bpy.data.objects.get("TkySkyCloud_0"), bpy.data.objects.get("TkySkyCloud_1")]
_mist_mat = bpy.data.materials.get("TkyNightMist")
night_mist_mix = _mist_mat.node_tree.nodes.get("NightMistMix") if (_mist_mat and _mist_mat.use_nodes) else None

bb_canyon_L = build_architectural_billboard(
    "BBCanyonShibuyaL", col, w=5.4, h=3.04,
    image_path=os.path.join(MV_CLIPS_DIR, "city_1", "f_0001.jpg"),
    truss_style='facade_bracket', emission_strength=0.92,
    spill_color=(1.0, 0.36, 0.52), spill_energy=165.0, parent=city_root
)
# Flush parallel to left skyscraper facade (upper-story Shibuya LED height Z=5.85 -> 0% overlap with eye-level lyrics!)
bb_canyon_L["root"].location = (-7.35, 48.2, 5.85)
bb_canyon_L["root"].rotation_euler = (0.0, 0.0, math.radians(82.0))

bb_canyon_R = build_architectural_billboard(
    "BBCanyonShinjukuR", col, w=5.4, h=3.04,
    image_path=os.path.join(MV_CLIPS_DIR, "city_3", "f_0001.jpg"),
    truss_style='facade_bracket', emission_strength=0.92,
    spill_color=(0.30, 0.78, 1.0), spill_energy=165.0, parent=city_root
)
bb_canyon_R["root"].location = (7.35, 58.6, 5.75)
bb_canyon_R["root"].rotation_euler = (0.0, 0.0, math.radians(-82.0))

bb_canyon_crown_grp = bpy.data.objects.new("BBCrownGroup", None)
link_obj(bb_canyon_crown_grp, col); bb_canyon_crown_grp.parent = city_root
bb_canyon_crown = build_architectural_billboard(
    "BBCanyonCrown", col, w=5.12, h=2.88,
    image_path=os.path.join(MV_CLIPS_DIR, "city_5", "f_0001.jpg"),
    truss_style='facade_bracket', emission_strength=0.92,
    spill_color=(0.92, 0.44, 0.86), spill_energy=155.0, parent=bb_canyon_crown_grp
)
# Option A: Mounted authentically onto tall 23.2m left canyon skyscraper (Y=[78.63,85.20], face_x=-8.63) - ZERO mid-road box!
bb_canyon_crown["root"].location = (-7.45, 81.20, 8.35)
bb_canyon_crown["root"].rotation_euler = (0.0, 0.0, math.radians(82.0))

# ZONE 3 (Y = 94..112, ELEVATED Z = +29.5m atop twin skyscraper + skybridge crown!): Sakura Dawn Rooftop + 2 Grounded Neighbor-Tower Billboards!
sky_root = build_hyperreal_dawn_rooftop(
    col, CC0_DIR, tex_assets_dir=TEX_DIR, y_center=100.0,
    support_tower_h=44.0, horizon_min_y_off=108.0, horizon_z_base=-36.0,
)
sky_root.location = (0.0, 0.0, ROOF_Z_OFFSET)
_dawn_bounce_light = next((o.data for o in sky_root.children_recursive if o.name == "DawnSkyBounce" and o.type == 'LIGHT'), None)
_dawn_horizon_obj  = bpy.data.objects.get("DawnTokyoHorizon")
mat_dawn_nb = make_dawn_neighbor_mat("BBRoofNeighborMat")

bb_roof_left_grp = bpy.data.objects.new("BBRoofLeftGroup", None)
link_obj(bb_roof_left_grp, col); bb_roof_left_grp.parent = sky_root
bb_roof_left = build_architectural_billboard(
    "BBRoofNeighborTowerL", col, w=5.8, h=3.26,
    image_path=os.path.join(MV_CLIPS_DIR, "roof_2", "f_0001.jpg"),
    truss_style='rooftop_tower', leg_height=3.4, emission_strength=0.95,
    spill_color=(1.0, 0.70, 0.78), spill_energy=68.0, parent=bb_roof_left_grp, palette='dawn'
)
# Grounded outside Rotunda radius (R > 32m from (0,136)) & clear of 18.20s rooftop arrival edges (1:1 identical with Act II!)
bb_roof_left["root"].location = (-31.50, 127.0, 1.85)
bb_roof_left["root"].rotation_euler = (0.0, 0.0, math.radians(30.0))
bm_nb = bmesh.new(); bmesh.ops.create_cube(bm_nb, size=1.0)
for v in bm_nb.verts: v.co.x *= 7.2; v.co.y *= 5.6; v.co.z *= 39.0
m_nb = bpy.data.meshes.new("BBRoofNeighborM"); bm_nb.to_mesh(m_nb); bm_nb.free()
o_nb = bpy.data.objects.new("BBRoofNeighborBldg", m_nb)
o_nb.location = (-32.20, 128.2, -22.85)
o_nb.rotation_euler = (0.0, 0.0, math.radians(30.0))
o_nb.data.materials.append(mat_dawn_nb)
link_obj(o_nb, col); o_nb.parent = bb_roof_left_grp

# Second Permanent Dawn Rooftop Tower LED Screen on FAR RIGHT (outside Rotunda radius & clear of 18.20s edges, 1:1 with Act II!)
bb_roof_right_grp = bpy.data.objects.new("BBRoofRightGroup", None)
link_obj(bb_roof_right_grp, col); bb_roof_right_grp.parent = sky_root
bb_roof_right = build_architectural_billboard(
    "BBRoofNeighborTowerR", col, w=5.6, h=3.15,
    image_path=os.path.join(MV_CLIPS_DIR, "roof_4", "f_0001.jpg"),
    truss_style='rooftop_tower', leg_height=4.3, emission_strength=0.96,
    spill_color=(1.0, 0.74, 0.78), spill_energy=68.0, parent=bb_roof_right_grp, palette='dawn'
)
bb_roof_right["root"].location = (31.80, 127.0, 2.85)
bb_roof_right["root"].rotation_euler = (0.0, 0.0, math.radians(-32.0))
bm_nbr = bmesh.new(); bmesh.ops.create_cube(bm_nbr, size=1.0)
for v in bm_nbr.verts: v.co.x *= 7.0; v.co.y *= 5.4; v.co.z *= 39.0
m_nbr = bpy.data.meshes.new("BBRoofNeighborRM"); bm_nbr.to_mesh(m_nbr); bm_nbr.free()
o_nbr = bpy.data.objects.new("BBRoofNeighborBldgR", m_nbr)
o_nbr.location = (32.60, 128.2, -22.55)
o_nbr.rotation_euler = (0.0, 0.0, math.radians(-32.0))
o_nbr.data.materials.append(mat_dawn_nb)
link_obj(o_nbr, col); o_nbr.parent = bb_roof_right_grp
_dawn_upper_only = [bb_roof_left_grp, bb_roof_right_grp] + ([_dawn_horizon_obj] if _dawn_horizon_obj else [])

# V14 OFFICIAL MV LUMINOUS PASTEL-MINT 3D BUTTERFLIES (#B8FFD4) leading smoothly from bedroom doorway -> night canyon -> dawn rooftop!
room_butterflies = build_mv_butterflies(col, apt_root, [
    {"pos": (-0.65, 23.85,  0.42), "scale": 0.24, "yaw":  22, "pitch": 18, "phase": 0.5, "freq": 3.8, "drift": ( 0.04, 0.10, 0.08)},
    {"pos": ( 0.72, 24.95,  0.76), "scale": 0.26, "yaw": -18, "pitch": 20, "phase": 2.1, "freq": 3.5, "drift": (-0.03, 0.12, 0.10)},
], prefix="MVBflyRoom")

canyon_butterflies = build_mv_butterflies(col, city_root, [
    {"pos": (-3.6, 33.5, 2.3), "scale": 0.42, "yaw":  28, "pitch": 20, "phase": 0.2, "freq": 3.5, "drift": ( 0.08, 0.14, 0.12)},
    {"pos": ( 3.4, 39.8, 2.9), "scale": 0.38, "yaw": -22, "pitch": 18, "phase": 1.3, "freq": 4.0, "drift": (-0.06, 0.16, 0.15)},
    {"pos": (-4.4, 50.8, 2.2), "scale": 0.44, "yaw":  35, "pitch": 22, "phase": 2.4, "freq": 3.3, "drift": ( 0.10, 0.12, 0.14)},
    {"pos": ( 4.4, 57.2, 3.6), "scale": 0.40, "yaw": -30, "pitch": 15, "phase": 3.5, "freq": 3.8, "drift": (-0.08, 0.15, 0.16)},
    {"pos": (-3.5, 65.8, 3.8), "scale": 0.45, "yaw":  20, "pitch": 24, "phase": 4.2, "freq": 3.6, "drift": ( 0.07, 0.14, 0.18)},
    {"pos": ( 4.2, 72.8, 2.9), "scale": 0.42, "yaw": -26, "pitch": 20, "phase": 5.1, "freq": 4.2, "drift": (-0.09, 0.12, 0.15)},
    {"pos": (-1.9, 75.5, 5.2), "scale": 0.48, "yaw":  14, "pitch": 26, "phase": 0.8, "freq": 3.4, "drift": ( 0.06, 0.18, 0.22)},
], prefix="MVBflyCity")

roof_butterflies = build_mv_butterflies(col, sky_root, [
    {"pos": (-5.2, 101.8, 2.9), "scale": 0.20, "yaw":  24, "pitch": 22, "phase": 0.4, "freq": 3.4, "drift": ( 0.14, 0.18, 0.22)},
    {"pos": ( 4.8, 101.2, 2.4), "scale": 0.26, "yaw": -28, "pitch": 20, "phase": 1.7, "freq": 3.9, "drift": (-0.10, 0.16, 0.20)},
    {"pos": (-6.4, 107.6, 5.4), "scale": 0.25, "yaw":  18, "pitch": 25, "phase": 2.9, "freq": 3.6, "drift": ( 0.12, 0.20, 0.24)},
    {"pos": ( 7.2, 107.6, 4.5), "scale": 0.34, "yaw": -20, "pitch": 22, "phase": 4.0, "freq": 4.1, "drift": (-0.08, 0.15, 0.24)},
    {"pos": ( 0.4, 111.5, 6.2), "scale": 0.38, "yaw":  22, "pitch": 26, "phase": 5.2, "freq": 3.5, "drift": ( 0.10, 0.22, 0.28)},
    {"pos": ( 6.4, 112.8, 7.6), "scale": 0.36, "yaw": -16, "pitch": 24, "phase": 0.9, "freq": 3.8, "drift": (-0.08, 0.20, 0.26)},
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

_tv_bb  = _world_bb(mv_apt["root"])
_cr_bb  = _world_bb(bb_canyon_crown_grp)
_rf_bb  = _world_bb(bb_roof_left_grp)
_rfr_bb = _world_bb(bb_roof_right_grp)
print(f"[AUDIT] AptTV X[{_tv_bb[0]:.2f},{_tv_bb[1]:.2f}] Z[{_tv_bb[4]:.3f},{_tv_bb[5]:.2f}] (WallL=-3.55, CabTop={-1.65+0.68*1.05:.3f})", flush=True)
print(f"[AUDIT] CrownFacade X[{_cr_bb[0]:.2f},{_cr_bb[1]:.2f}] Y[{_cr_bb[2]:.2f},{_cr_bb[3]:.2f}] (LeftSkyscraper face=-8.63, road>-6.40)", flush=True)
print(f"[AUDIT] RoofMV_L Y[{_rf_bb[2]:.2f},{_rf_bb[3]:.2f}] (FenceY=111.8 -> clear={_rf_bb[2]-111.8:.2f}m)", flush=True)
print(f"[AUDIT] RoofMV_R Y[{_rfr_bb[2]:.2f},{_rfr_bb[3]:.2f}] (FenceY=111.8 -> clear={_rfr_bb[2]-111.8:.2f}m)", flush=True)
assert _tv_bb[0] > -3.54, f"FAIL: AptTV pierces AptWallL ({_tv_bb[0]:.3f} <= -3.54)!"
assert _cr_bb[1] < -6.30, f"FAIL: CrownFacade protrudes into roadway ({_cr_bb[1]:.3f} >= -6.30)!"
assert _rf_bb[2] > 113.0, f"FAIL: RoofMVTowerL pierces Rooftop Fence ({_rf_bb[2]:.2f} <= 113.0)!"
assert _rfr_bb[2] > 113.0, f"FAIL: RoofMVTowerR pierces Rooftop Fence ({_rfr_bb[2]:.2f} <= 113.0)!"

# Camera Veil with RADIAL ROSE-GOLD SUNRISE FLARE (ZERO flat grey rectangle at 17.56s!)
bm_fl = bmesh.new(); bmesh.ops.create_grid(bm_fl, x_segments=1, y_segments=1, size=2.0)
uv_fl = bm_fl.loops.layers.uv.new("UVMap")
for f in bm_fl.faces:
    for lp in f.loops:
        lp[uv_fl].uv = ((lp.vert.co.x + 1.0) * 0.5, (lp.vert.co.y + 1.0) * 0.5)
m_fl = bpy.data.meshes.new("CamVeilM"); bm_fl.to_mesh(m_fl); bm_fl.free()
veil_quad = bpy.data.objects.new("CamVeil", m_fl)
veil_quad.location = (0.0, 0.0, -0.35)
veil_quad.visible_shadow = False
veil_quad.visible_diffuse = False
veil_quad.visible_glossy = False
link_obj(veil_quad, col); veil_quad.parent = cam_obj
mat_veil = bpy.data.materials.new("CamVeilMat")
mat_veil.use_nodes = True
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
v_rmp.color_ramp.elements[0].position = 0.00; v_rmp.color_ramp.elements[0].color = (1.00, 0.96, 0.78, 1.0)  # Blazing sunlit apricot-gold core!
vr1 = v_rmp.color_ramp.elements.new(0.24);    vr1.color = (1.00, 0.56, 0.44, 1.0)                         # Radiant warm golden-coral halo!
vr2 = v_rmp.color_ramp.elements.new(0.55);    vr2.color = (0.94, 0.38, 0.58, 1.0)                         # Electric sakura rose-magenta bloom!
v_rmp.color_ramp.elements[-1].position = 1.00; v_rmp.color_ramp.elements[-1].color = (0.14, 0.24, 0.54, 1.0)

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
# V20 EDITORIAL CALM 5-CLAUSE 3D KINETIC TYPOGRAPHY (Synced to data/lyrics.json 11.24s..21.92s!)
# - 5 whole readable clauses (hold 1.08s..2.12s, ZERO hyper-slicing, ZERO pop-in jump-scares!).
# - Living 3-stage karaoke word/syllable highlight (cool dim unsung -> luminous active crest -> crisp sung).
# - Opsi 3A: 3D Indonesian translation right below Romaji, enters together and fades out LAST!
# ---------------------------------------------------------------------------
p_L01 = build_sculpted_3d_phrase(
    "L01", typo_col,
    words_data=[
        {"text": "Kimi",   "start": 11.24, "end": 11.72},
        {"text": "ni",     "start": 11.72, "end": 12.04},
        {"text": "shika",  "start": 12.04, "end": 12.70},
        {"text": "mienai", "start": 12.70, "end": 13.78},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Yang hanya bisa kau lihat", font_id=FONT_SF_HEAVY,
    size=0.60, id_size=0.330, extrude=0.122, bevel=0.0,
    front_lit=(1.00, 0.99, 1.00, 1.0), front_dim=(0.48, 0.62, 0.86, 1.0),
    side_metal_col=(0.040, 0.105, 0.280, 1.0), side_rough=0.16, side_metallic=0.90,
    tracking=1.06, word_space=0.72, lit_emit_cap=1.40, center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[3], line_gap_mult=1.18
)

p_L02a = build_sculpted_3d_phrase(
    "L02a", typo_col,
    words_data=[
        {"text": "Nanika",    "start": 14.04, "end": 14.62},
        {"text": "wo",        "start": 14.62, "end": 14.86},
        {"text": "mitsumeru", "start": 14.86, "end": 15.76},
    ],
    font_obj=FONT_JAKARTA_EB, id_text="Menatap sesuatu itu", font_id=FONT_SF_HEAVY,
    size=0.58, id_size=0.310, extrude=0.120, bevel=0.0,
    front_lit=(0.96, 1.00, 1.00, 1.0), front_dim=(0.46, 0.62, 0.86, 1.0),
    side_metal_col=(0.055, 0.130, 0.340, 1.0), side_rough=0.14, side_metallic=0.92,
    chrome_front=True, tracking=1.04, word_space=0.72, lit_emit_cap=1.42, center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[2], line_gap_mult=1.18
)

# Vivid Nina Ai Coral-Crimson Lacquer Climax ("kimi ga kirai da") over midnight canyon!
p_L02b = build_sculpted_3d_phrase(
    "L02b", typo_col,
    words_data=[
        {"text": "kimi",  "start": 15.76, "end": 16.10},
        {"text": "ga",    "start": 16.10, "end": 16.54},
        {"text": "kirai", "start": 16.54, "end": 17.24},
        {"text": "da",    "start": 17.24, "end": 17.42},
    ],
    font_obj=FONT_CORMORANT_B, id_text="aku benci dirimu", font_id=FONT_SF_HEAVY,
    size=0.74, id_size=0.360, extrude=0.130, bevel=0.0,
    front_lit=(1.00, 0.22, 0.44, 1.0), front_dim=(0.50, 0.10, 0.24, 1.0),
    side_metal_col=(0.98, 0.64, 0.74, 1.0), side_rough=0.14, side_metallic=0.90,
    tracking=1.07, word_space=0.70, lit_emit_cap=1.54, italic_shear=0.16, center_sub_to_bbox=True, cast_world_shadow=False
)

# Dawn Rooftop Clauses: 2-line editorial L03a + italic L03b with vivid pastel-slate -> deep-ink karaoke sweep!
p_L03a = build_sculpted_3d_phrase(
    "L03a", typo_col,
    words_data=[
        {"text": "Mitorete", "start": 17.42, "end": 18.40},
        {"text": "iru",      "start": 18.40, "end": 18.94},
        {"text": "ka no",    "start": 18.94, "end": 19.50},
        {"text": "you na,",  "start": 19.50, "end": 20.30},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Seolah terpesona padanya,", font_id=FONT_SF_HEAVY,
    size=0.64, id_size=0.340, extrude=0.126, bevel=0.0,
    front_lit=(0.11, 0.002, 0.022, 1.0), front_dim=(0.34, 0.12, 0.24, 1.0),
    side_metal_col=(0.98, 0.86, 0.90, 1.0), side_rough=0.22, side_metallic=0.92,
    tracking=1.06, word_space=0.70, id_dark=True, lit_emit_cap=0.05,
    center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[3], line_gap_mult=1.24
)

p_L03b = build_sculpted_3d_phrase(
    "L03b", typo_col,
    words_data=[
        {"text": "koi",    "start": 20.36, "end": 20.76},
        {"text": "suru",   "start": 20.76, "end": 21.14},
        {"text": "you na", "start": 21.14, "end": 21.92},
    ],
    font_obj=FONT_CORMORANT_B, id_text="seolah sedang jatuh cinta", font_id=FONT_SF_HEAVY,
    size=0.74, id_size=0.360, extrude=0.130, bevel=0.0,
    front_lit=(0.005, 0.036, 0.145, 1.0), front_dim=(0.24, 0.28, 0.48, 1.0),
    side_metal_col=(0.96, 0.97, 1.0, 1.0), side_rough=0.22, side_metallic=0.95,
    tracking=1.07, word_space=0.70, id_dark=True, lit_emit_cap=0.05, italic_shear=0.16,
    center_sub_to_bbox=True, cast_world_shadow=False
)

# ---------------------------------------------------------------------------
# V22 TRUE CONNECTED 3D WORLD & REAL VERTICAL EXPLORATION (0 HARD CUTS 00:00..22.20s!)
# - 00:00..03.85s: MacBook Pro YouTube Content Warning -> Screen opens into real 3D portal -> flies THROUGH display!
# - 03.85..11.15s: True 3-axis 1K Bedroom exploration (low TV graze -> high ceiling crane -> low "さよなら" Phone -> balcony exit!)
# - 11.15..17.15s: Vertical Tokyo Canyon exploration (low street L01 -> 4th-floor billboard height L02a -> low street hero L02b!)
# - 17.15..18.28s: ZERO-CUT Vertical Sky-Ascent up skyscraper facade parting dawn clouds onto elevated Rooftop (Z=+26.65m)!
# - 18.28..22.20s: Full 3D Rooftop exploration (over Water Tower L03a -> low HVAC deck hero L03b -> exact 0.0000m Act II seam!)
# ---------------------------------------------------------------------------
ACT1_SEAM_PRE_POS  = ( 4.35, 102.40, ROOF_Z_OFFSET + 2.45)
ACT1_SEAM_PRE_LOOK = ( 1.80, 111.50, ROOF_Z_OFFSET + 3.25)
ACT1_SEAM_END_POS  = ( 4.80, 102.60, ROOF_Z_OFFSET + 2.85)
ACT1_SEAM_END_LOOK = ( 1.60, 112.00, ROOF_Z_OFFSET + 3.55)
ACT1_SEAM_END_LENS = 40.0

# ACT I V26.1: FPV CINEWHOOP / K-POP BOLT-CAM + SYMMETRIC TEXT-NORMAL ORBITS + EXIT-SAFE SWOOPS + AIRY PARAPET CREST-OVER!
#   - Symmetric Orbital Parallax (view_ang <= 22.0 deg) locked onto world-anchored 3D lyrics (0% perspective letter pinch!)
#   - Exit-safe swoop & focal-length hold through t_max + crisp shutter (rigid 3-point smear <= 4.5px through FULL exit!)
#   - Pulled-back exterior Tokyo Tower facade climb (+1.8m clearance at 18.00s over south parapet -> airy sunrise crest-over!)
ACT1_POS_KEYS = [
    # 1. MacBook Pro Opening -> Dynamic Arc Approach -> Monotonic Forward Creep (vy >= 0) -> Portal Fly-Through
    ( 0.00, ( 2.85, YT_Y_SHIFT - 11.20,  3.15), 'silk'),
    ( 0.95, ( 1.55, YT_Y_SHIFT -  9.35,  2.55), 'arrive'),
    ( 1.92, ( _btn_world.x - 0.16, YT_Y_SHIFT - 5.20, _btn_world.z + 1.74), 'am_settle'),
    ( 2.28, ( _btn_world.x - 0.14, YT_Y_SHIFT - 5.14, _btn_world.z + 1.66), 'am_settle'),
    ( 2.76, ( _scr_world.x - 0.16, YT_Y_SHIFT - 4.96, _scr_world.z + 1.54), 'am_glide'),
    ( 3.15, ( _scr_world.x - 0.10, YT_Y_SHIFT - 3.75, _scr_world.z + 0.96), 'am_glide'),
    ( 3.55, ( _scr_world.x - 0.05, YT_Y_SHIFT + 0.08, _scr_world.z + 0.02), 'am_glide'),
    # 2. Kamar 1K Cinewhoop Micro-Jib: Low TV Graze -> Bed Crane -> 28-deg "sayonara" Phone Wrap -> Cosmos Wipe -> Balcony Launch
    ( 3.95, (-1.05, 10.35, -0.58), 'am_glide'),
    ( 4.95, (-2.05, 13.15, -0.76), 'am_glide'),   # Low graze skimming past TV credenza looking up at OLED & neon cove
    ( 6.35, (-1.35, 16.00,  0.58), 'am_glide'),   # Overhead-to-eye crane arc sweeping across bed & MV Calendar
    ( 7.62, (-0.84, 19.45, -0.52), 'am_settle'),  # Dive wrap start around "sayonara" phone
    ( 8.15, ( 0.24, 19.65, -0.64), 'am_settle'),  # 28-deg intimate orbital wrap around glowing smartphone (dist<=1.25m!)
    ( 9.15, ( 0.78, 21.35, -0.24), 'am_glide'),   # Foreground bokeh wipe grazing White Cosmos vase
    (10.08, ( 0.30, 23.10,  0.35), 'am_glide'),   # Aligning cleanly for balcony slingshot
    (10.75, (-0.18, 26.80,  0.85), 'am_glide'),   # Smooth slingshot launch between sheer curtains & butterflies!
    # 3. Night Tokyo Canyon Bolt-Cam: Symmetric 24-deg Orbits Held Calmly Through Full Exit (smear <= 4.5px, view_ang <= 22d!)
    (11.20, (-2.00, 32.20,  1.25), 'am_settle'),  # Arrives cleanly BEFORE L01 t_min=11.24s (0% entrance smear!)
    (11.60, (-1.92, 32.80,  1.30), 'am_settle'),  # L01 symmetric low-left street graze (0% ribbons, BBL, Kanji & BBR!)
    (12.60, (-0.05, 33.40,  1.42), 'am_glide'),   # L01 orbital apex (0 deg normal!)
    (13.72, ( 1.85, 34.40,  1.56), 'am_settle'),  # Hold calm through L01 FULL exit (13.74s -> 0% exit smear!)
    (13.92, ( 3.10, 42.00,  4.50), 'flow'),       # Mid-swoop 1 bank (+12.0 deg, 24mm wide, <=48 m/s!)
    (14.12, ( 3.00, 50.00,  6.50), 'am_settle'),  # L02a arrives right at t_min=14.12s (0% entrance smear!)
    (14.92, ( 1.05, 51.20,  6.20), 'am_glide'),   # L02a high-angle crane-down orbit apex
    (15.64, (-0.85, 52.80,  5.75), 'am_settle'),  # Hold calm through L02a FULL exit (15.66s -> 0% exit smear!)
    (15.76, (-1.60, 57.00,  3.85), 'flow'),       # Mid-swoop 2 bank (-11.0 deg, 26mm wide, <=46 m/s!)
    (15.88, (-2.10, 61.20,  2.25), 'am_settle'),  # L02b arrives cleanly right at entrance (0% smear!)
    (16.52, (-0.15, 64.20,  2.80), 'am_glide'),   # L02b worm's-eye upward orbit apex
    (17.16, ( 1.55, 67.20,  3.45), 'am_settle'),  # Hold calm through L02b FULL exit (17.18s -> 0% exit smear!)
    # 4. Bridge 1: Pulled-Back Exterior Facade Vertical Climb (<=48 m/s, airy parapet crest-over at 18.00s!)
    (17.49, (-0.45, 76.60, 13.00), 'flow'),       # Banking into Tower South Facade (<=46 m/s, 22mm wide!)
    (17.81, (-2.15, 85.80, 23.40), 'flow'),       # Vertical rocket 7.8m off illuminated Tokyo balconies (+1.5m pulled back!)
    (18.10, (-3.50, 90.30, 31.50), 'am_settle'),  # High & back at 18.00s (Z~30.2m -> airy crest-over, 0% parapet block!)
    # 5. Sakura Dawn Rooftop Bolt-Cam: L03a High Tank Crane -> Hold Full Exit -> Low Drop -> L03b Chainlink -> 22.20s Seam!
    (18.34, (-5.10, 96.40, ROOF_Z_OFFSET + 3.55), 'am_settle'),  # Arrives right at L03a t_min=18.34s (0% entrance smear!)
    (19.26, (-2.45, 96.60, ROOF_Z_OFFSET + 3.20), 'am_glide'),   # L03a high rooftop panoramic orbit apex
    (20.14, ( 0.15, 97.60, ROOF_Z_OFFSET + 2.85), 'am_settle'),  # Hold calm through L03a FULL exit (20.16s -> 0% exit smear!)
    (20.28, ( 0.35, 100.10, ROOF_Z_OFFSET + 1.65), 'flow'),      # Mid-swoop 3 bank (+8.5 deg, 25mm wide)
    (20.42, ( 0.25, 102.30, ROOF_Z_OFFSET + 0.96), 'am_settle'), # L03b arrives cleanly right at entrance!
    (21.25, ( 2.45, 102.05, ROOF_Z_OFFSET + 1.65), 'am_glide'),  # L03b chainlink parallax orbit apex
    (21.95, ACT1_SEAM_PRE_POS, 'flow'),                          # Shared pre-seam ghost anchor (exact 240Hz grid!)
    (22.20, ACT1_SEAM_END_POS, 'flow'),                          # Exact 0.0000m Opsi A seam with Act II V12.1
]
ACT1_LOOK_KEYS = [
    ( 0.00, ( 0.00, YT_Y_SHIFT - 1.75, -0.45), 'silk'),
    ( 0.95, ( 0.00, YT_Y_SHIFT - 1.28, -0.32), 'arrive'),
    ( 1.92, ( _btn_world.x, _btn_world.y, _btn_world.z), 'am_settle'),
    ( 2.28, ( _btn_world.x, _btn_world.y, _btn_world.z), 'am_settle'),
    ( 2.76, ( _scr_world.x, _scr_world.y, _scr_world.z), 'am_glide'),
    ( 3.15, ( _scr_world.x, YT_Y_SHIFT + 6.50, 0.02), 'am_glide'),
    ( 3.55, (-0.55, 16.50, -0.10), 'am_glide'),
    ( 3.95, (-1.60, 17.00,  0.05), 'am_glide'),
    ( 4.95, (-0.95, 17.80,  0.35), 'am_glide'),
    ( 6.35, ( 2.35, 18.80,  0.15), 'am_glide'),
    ( 7.62, (-0.04, 20.62, -1.27), 'am_settle'),
    ( 8.15, (-0.04, 20.62, -1.27), 'am_settle'),
    ( 9.15, ( 1.65, 22.80, -0.15), 'am_glide'),
    (10.08, ( 0.05, 30.50,  0.90), 'am_glide'),
    (10.75, (-0.30, 38.00,  1.30), 'am_glide'),
    # L01 locked orbital target (-0.50, 44.00, 1.50) held steadily through 13.72s!
    (11.20, (-0.50, 44.00,  1.50), 'am_settle'),
    (11.60, (-0.50, 44.00,  1.50), 'am_settle'),
    (12.60, (-0.50, 44.00,  1.50), 'am_glide'),
    (13.72, (-0.50, 44.00,  1.50), 'am_settle'),
    (13.92, ( 0.45, 52.80,  4.20), 'flow'),
    # L02a locked orbital target (0.55, 60.40, 5.85) held steadily through 15.64s!
    (14.12, ( 0.55, 60.40,  5.85), 'am_settle'),
    (14.92, ( 0.55, 60.40,  5.85), 'am_glide'),
    (15.64, ( 0.55, 60.40,  5.85), 'am_settle'),
    (15.76, ( 0.45, 67.50,  4.65), 'flow'),
    # L02b locked orbital target (+0.35, 76.20, 3.80) held steadily through 17.16s!
    (15.88, ( 0.35, 76.20,  3.80), 'am_settle'),
    (16.52, ( 0.35, 76.20,  3.80), 'am_glide'),
    (17.16, ( 0.35, 76.20,  3.80), 'am_settle'),
    # Bridge 1 Exterior Facade Climb: earlier pitch lift -> clean airy parapet crest-over & sunrise reveal!
    (17.49, (-1.10, 94.50, 22.00), 'flow'),
    (17.81, (-2.25, 102.50, 34.40), 'flow'),
    (18.10, (-2.20, 107.60, ROOF_Z_OFFSET + 4.30), 'am_settle'),
    # L03a locked orbital target (-2.10, 108.40, ROOF + 3.90) held steadily through 20.14s!
    (18.34, (-2.10, 108.40, ROOF_Z_OFFSET + 3.90), 'am_settle'),
    (19.26, (-2.10, 108.40, ROOF_Z_OFFSET + 3.90), 'am_glide'),
    (20.14, (-2.10, 108.40, ROOF_Z_OFFSET + 3.90), 'am_settle'),
    (20.28, ( 0.15, 110.20, ROOF_Z_OFFSET + 3.35), 'flow'),
    # L03b locked orbital target (1.80, 111.50, ROOF + 2.95) -> 22.20s Seam
    (20.42, ( 1.80, 111.50, ROOF_Z_OFFSET + 2.95), 'am_settle'),
    (21.25, ( 1.80, 111.50, ROOF_Z_OFFSET + 2.95), 'am_glide'),
    (21.95, ACT1_SEAM_PRE_LOOK, 'flow'),
    (22.20, ACT1_SEAM_END_LOOK, 'flow'),
]
ACT1_ROLL_KEYS = [
    ( 0.00,  -4.8, 'silk'),
    ( 0.95,  -2.2, 'arrive'),
    ( 1.85,   0.0, 'flow'),
    ( 3.60,   0.0, 'flow'),   # Dead-level through MacBook portal!
    ( 4.00,  -4.2, 'flow'),
    ( 4.95,  -5.5, 'flow'),
    ( 6.35,  +4.5, 'flow'),
    ( 7.62,  -2.0, 'flow'),
    ( 8.15,  +2.0, 'flow'),
    ( 9.15,  +5.5, 'flow'),
    (10.10,  +3.8, 'flow'),
    (10.98,   0.0, 'flow'),   # Clean exit through balcony door (room roll <= 6.0 deg!)
    (11.20,  +8.2, 'flow'),   # Bank into Night City canyon
    (11.52,  +2.8, 'am_settle'),
    (12.60,  +1.0, 'flow'),
    (13.72,   0.0, 'am_settle'),
    (13.92, +11.5, 'flow'),   # Swoop 1 FPV Climb bank
    (14.18,  +2.8, 'am_settle'),
    (14.92,  +1.0, 'flow'),
    (15.64,  -1.0, 'am_settle'),
    (15.76, -10.5, 'flow'),   # Swoop 2 FPV Slalom Dive bank
    (15.92,  -2.8, 'am_settle'),
    (16.52,   0.0, 'flow'),
    (17.16,  +1.8, 'am_settle'),
    (17.48, +11.5, 'flow'),   # Bridge 1 Exterior Facade Climb bank
    (17.84,  +8.5, 'flow'),
    (18.18,  -2.0, 'am_settle'),
    (18.48,  -2.5, 'am_settle'),
    (19.26,  -1.0, 'flow'),
    (20.14,   0.0, 'am_settle'),
    (20.28,  +8.5, 'flow'),   # Swoop 3 Low Fence Drop bank
    (20.48,  +2.2, 'am_settle'),
    (21.25,  +1.0, 'flow'),
    (21.95,   0.0, 'flow'),
    (22.20,   0.0, 'flow'),
]
ACT1_LENS_KEYS = [
    ( 0.00, 32.0, 'silk'),
    ( 0.95, 36.0, 'arrive'),
    ( 1.92, 50.0, 'flow'),
    ( 2.28, 46.0, 'flow'),
    ( 2.76, 29.5, 'flow'),
    ( 3.15, 28.5, 'flow'),
    ( 3.55, 27.5, 'flow'),
    ( 3.95, 24.0, 'flow'),
    ( 4.95, 25.0, 'flow'),
    ( 6.35, 28.0, 'flow'),
    ( 7.62, 37.0, 'flow'),
    ( 8.15, 38.0, 'flow'),
    ( 9.15, 28.0, 'flow'),
    (10.08, 24.0, 'flow'),
    (10.90, 22.5, 'flow'),   # Wide slingshot out balcony
    (11.24, 33.5, 'am_settle'),  # Lens settles right as L01 enters!
    (12.60, 35.0, 'flow'),       # L01 telephoto orbital parallax
    (13.72, 35.0, 'flow'),       # Hold focal length steady through L01 FULL exit!
    (13.92, 24.0, 'flow'),       # Swoop 1 wide 24mm
    (14.12, 34.5, 'am_settle'),  # Lens settles right as L02a enters!
    (14.92, 36.0, 'flow'),       # L02a telephoto crane orbit
    (15.64, 35.5, 'flow'),       # Hold focal length steady through L02a FULL exit!
    (15.76, 26.5, 'flow'),       # Swoop 2 wide 26.5mm (smooth rate <= 5.5/s)
    (15.88, 34.0, 'am_settle'),  # Lens settles right as L02b enters!
    (16.52, 35.5, 'flow'),       # L02b worm's-eye orbit
    (17.16, 35.0, 'flow'),       # Hold focal length steady through L02b FULL exit!
    (17.48, 22.0, 'flow'),       # Bridge 1 wide 22mm exterior facade vertical launch!
    (18.02, 24.0, 'flow'),
    (18.34, 37.0, 'am_settle'),  # Lens settles right as L03a enters!
    (19.26, 38.5, 'flow'),       # L03a rooftop crane telephoto orbit
    (20.14, 38.0, 'flow'),       # Hold focal length steady through L03a FULL exit!
    (20.28, 25.5, 'flow'),       # Swoop 3 wide drop
    (20.42, 38.0, 'am_settle'),  # Lens settles right as L03b enters!
    (21.25, 40.0, 'flow'),       # L03b chainlink parallax orbit
    (21.95, 40.0, 'flow'),
    (22.20, ACT1_SEAM_END_LENS, 'flow'),
]

def _eval_act1_log_lens(t_sec):
    """Exponential Log-Space focal length interpolation (f0 * (f1/f0)**u) for natural optical zoom feel."""
    ks = ACT1_LENS_KEYS
    if t_sec <= ks[0][0]:
        return float(ks[0][1])
    if t_sec >= ks[-1][0]:
        return float(ks[-1][1])
    for idx_l in range(len(ks) - 1):
        t0_l, f0_l, _ = ks[idx_l]
        t1_l, f1_l, m1_l = ks[idx_l + 1]
        if t0_l <= t_sec <= t1_l:
            u = clamp01((t_sec - t0_l) / max(1e-6, t1_l - t0_l))
            if m1_l == 'am_settle':
                eu = ease_out_expo(u) * 0.65 + smootherstep(u) * 0.35
            elif m1_l == 'arrive':
                eu = 1.0 - (1.0 - u) ** 3
            else:
                eu = smootherstep(u)
            return float(f0_l) * ((float(f1_l) / max(1e-4, float(f0_l))) ** eu)
    return float(ks[-1][1])

def _act1_tau_fn(t):
    # Zero inertia on MacBook cursor click (0..2.75s) & exact 22.20s seam; smooth 0.036s during fast FPV swoops (<155 d/s)!
    if t <= 2.75 or t >= 22.02:
        return 0.0
    if t < 3.40:
        return 0.055 * smootherstep((t - 2.75) / 0.65)
    if t > 21.70:
        return 0.045 * (1.0 - smootherstep((t - 21.70) / 0.32))
    if (13.60 <= t <= 14.28) or (15.48 <= t <= 16.00) or (17.08 <= t <= 18.48) or (20.00 <= t <= 20.52):
        return 0.036
    return 0.042

def _act1_breath_fn(t):
    if t <= 3.55 or t >= 21.95:
        return 0.0
    w_in = smootherstep((t - 3.55) / 0.45) if t < 4.00 else 1.0
    w_out = 1.0 - smootherstep((t - 21.60) / 0.35) if t > 21.60 else 1.0
    w_br = 0.15 if (17.10 <= t <= 18.45) else 0.75
    return w_in * w_out * w_br

def _act1_banking_fn(t):
    # Explicit artistic banking is driven cleanly by ACT1_ROLL_KEYS; keep small dynamic micro-bank outside lyric holds!
    if t <= 3.70 or t >= 21.40:
        return 0.0
    if (11.50 <= t <= 13.60) or (14.22 <= t <= 15.52) or (15.96 <= t <= 17.08) or (18.42 <= t <= 20.04) or (20.52 <= t <= 21.95):
        return 0.0
    return 0.35

_ACT1_CAM_EVAL = build_am_buttery_track(
    ACT1_POS_KEYS, ACT1_LOOK_KEYS, ACT1_ROLL_KEYS,
    _eval_act1_log_lens,
    t_start=0.0, t_end=TOTAL_SEC,
    tau_fn=_act1_tau_fn, breath_fn=_act1_breath_fn, banking_fn=_act1_banking_fn, sim_hz=240,
    max_roll_deg=14.0, max_bank_deg=2.2, bank_gain=0.040,
)
_RESOLVED_SHOTS = [{"name": "S0_Connected3DWorld_V26_FPVBoltCam"}]

def eval_act1_camera(t_sec, fr_int=None):
    return _ACT1_CAM_EVAL(t_sec)

# ---------------------------------------------------------------------------
# RAY-CALIBRATED WORLD-ANCHORED 3D LYRIC PLACEMENT (ORBITAL-CENTER LOCKED + SPATIAL YAW!)
# ---------------------------------------------------------------------------
def place_phrase_on_cam_ray(phrase_ent, t_hold, dist_m, off_r=0.0, off_u=0.0, extra_yaw=0.0, extra_pitch=-2.0):
    cp, cl, cr, _ = eval_act1_camera(t_hold)
    fwd = (cl - cp).normalized()
    cam_rot = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(cr), 4, 'Z')
    cam_right = (cam_rot @ Vector((1.0, 0.0, 0.0))).normalized()
    cam_up    = (cam_rot @ Vector((0.0, 1.0, 0.0))).normalized()
    loc = cp + fwd * dist_m + cam_right * off_r + cam_up * off_u
    phrase_ent["root"].location = loc
    orient_phrase_to_cam_lock(phrase_ent["root"], cp, cl, cr, extra_yaw_deg=extra_yaw, extra_pitch_deg=extra_pitch)
    return loc

# V26.1 5-CLAUSE EDITORIAL CALM TIMELINE (Symmetric orbit-centered text normals <= 22d, 0% exit smear, 0% overlap!)
ACT1_BEATS = [
    (p_L01,  12.60, 10.60,  0.00, -0.06,  -3.0, -1.5, 11.24, 13.74, 'calm_rise',    0.34, 0.22,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up",    "energy_tier": 0.30}),
    (p_L02a, 14.92, 10.20,  0.00,  0.05,  +3.0, -1.5, 14.12, 15.66, 'calm_drift_r', 0.28, 0.20,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "drift_left",  "energy_tier": 0.48}),
    (p_L02b, 16.52, 11.00,  0.00,  0.12,  -3.0, -1.5, 15.82, 17.18, 'calm_unison',  0.18, 0.14,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "still_poise", "energy_tier": 0.65}),
    (p_L03a, 19.26, 11.82,  0.00,  0.10,  +3.0, -1.5, 18.34, 20.16, 'calm_rise',    0.30, 0.22,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up",    "energy_tier": 0.12}),
    (p_L03b, 21.25,  9.62,  0.00,  0.10,  -3.0, -1.5, 20.38, 22.12, 'calm_unison',  0.28, 0.22,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "float_up",    "energy_tier": 0.15}),
]
_BEAT_WORLD_CENTERS = []
for _b in ACT1_BEATS:
    _loc_b = place_phrase_on_cam_ray(_b[0], _b[1], _b[2], _b[3], _b[4], _b[5], _b[6])
    _BEAT_WORLD_CENTERS.append((_b[7], _b[8], _loc_b))

def _compute_act1_focus_dist(t_sec, fr_int, pos, look, shot=None):
    if t_sec <= 3.30:
        return max(0.8, (look - pos).length)
    for t0_b, t1_b, b_loc in _BEAT_WORLD_CENTERS:
        if t0_b - 0.10 <= t_sec <= t1_b + 0.06:
            return max(1.4, (b_loc - pos).length)
    return max(1.0, (look - pos).length)

scene.frame_start = 0
scene.frame_end = TOTAL_FRAMES
_prev_eul_a1 = None
for _fr_a1 in range(0, TOTAL_FRAMES + 2):
    _t_a1 = _fr_a1 / float(FPS)
    _p_a1, _l_a1, _r_a1, _f_a1 = eval_act1_camera(_t_a1, fr_int=_fr_a1)
    _fwd_a1 = (_l_a1 - _p_a1).normalized()
    _rm_a1 = _fwd_a1.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(_r_a1), 4, 'Z')
    _eul_a1 = _rm_a1.to_euler('XYZ', _prev_eul_a1) if _prev_eul_a1 is not None else _rm_a1.to_euler('XYZ')
    _prev_eul_a1 = _eul_a1.copy()
    cam_obj.location = _p_a1
    cam_obj.rotation_euler = _eul_a1
    cam_data.lens = _f_a1
    cam_data.dof.focus_distance = _compute_act1_focus_dist(_t_a1, _fr_a1, _p_a1, _l_a1)
    cam_obj.keyframe_insert("location", frame=_fr_a1)
    cam_obj.keyframe_insert("rotation_euler", frame=_fr_a1)
    cam_data.keyframe_insert("lens", frame=_fr_a1)
    cam_data.dof.keyframe_insert("focus_distance", frame=_fr_a1)

for _ao_a1 in (cam_obj, cam_data):
    if _ao_a1.animation_data and _ao_a1.animation_data.action:
        for _fc_a1 in _ao_a1.animation_data.action.fcurves:
            for _kp_a1 in _fc_a1.keyframe_points:
                _kp_a1.interpolation = 'LINEAR'
            _fc_a1.update()
CAM_MC = {"cut_frames": []}

def set_clip_tex(slab, clip_name, local_t_sec):
    n_max = CLIP_COUNTS.get(clip_name, 1)
    idx = (int(round(max(0.0, local_t_sec) * 24.0)) % max(1, n_max)) + 1
    fp = os.path.join(MV_CLIPS_DIR, clip_name, f"f_{idx:04d}.jpg")
    swap_image_node_file(slab["tex"], fp, colorspace='sRGB')

def eval_dynamic_props(fr, skip_tex=None):
    if skip_tex is None:
        skip_tex = SKIP_TEX_DEFAULT
    t = fr / float(FPS)
    scene.frame_set(fr)

    # Smooth continuous portal & 3-stage 1.8s sky blend factors (ZERO Hard Cuts across 00:00..22.20s!)
    u_portal = smootherstep((t - 2.90) / 0.38)   # 0 -> 1 cleanly across 2.90..3.28s (ceiling pendant 100% clear by 3.30s!)
    u_sky    = smootherstep((t - 16.70) / 1.80)  # 1.8s 3-stage Midnight -> Violet Twilight -> Sakura Dawn!
    u_twi    = smootherstep(clamp01(u_sky / 0.52))
    u_dawn   = smootherstep(clamp01((u_sky - 0.38) / 0.62))

    # Hide yt_stage cleanly right after bezel clears camera FOV (3.44s -> BEFORE tilted lid near-plane clip!)
    in_yt   = (t <= 3.44)
    in_room = (2.82 <= t < 13.50)
    in_city = (2.82 <= t <= 18.70)
    # Unified Tokyo High-Rise Tower & DawnDeck stay continuously visible with in_city from t>=2.82s (0% pop-in!)
    in_roof = (t >= 2.82)
    in_roof_upper = (t >= 17.00)

    # V26.1 Fast-Shutter FPV Discipline: 0.080 on fast swoops & lyric exit tails, 0.095 during orbits, 0.15 in bedroom!
    in_spinner_hold = (2.60 <= t <= 3.15)
    scene.render.use_motion_blur = ALLOW_MB and (not in_spinner_hold)
    in_fast_swoop = (
        (13.70 <= t <= 14.16) or (15.62 <= t <= 15.90)
        or (17.14 <= t <= 18.36) or (20.12 <= t <= 20.44)
    )
    in_lyric_exit = any((_b[8] - _b[11]) <= t < _b[8] for _b in ACT1_BEATS)
    in_active_lyric = any(_b[7] <= t < _b[8] for _b in ACT1_BEATS)
    scene.render.motion_blur_shutter = 0.080 if (in_fast_swoop or in_lyric_exit) else (0.095 if in_active_lyric else 0.15)

    # Smooth continuous cinema DoF curve
    cam_data.dof.use_dof = True
    if t < 3.40:
        cam_data.dof.aperture_fstop = 4.4
    elif t < 7.20:
        cam_data.dof.aperture_fstop = 4.2
    elif t < 9.20:
        _u_ph = math.sin(math.pi * clamp01((t - 7.20) / 2.00))
        cam_data.dof.aperture_fstop = lerp(4.0, 2.8, _u_ph)
    elif t < 11.10:
        cam_data.dof.aperture_fstop = lerp(4.0, 3.4, smootherstep((t - 9.20) / 1.90))
    elif t < 17.20:
        cam_data.dof.aperture_fstop = 3.4
    else:
        cam_data.dof.aperture_fstop = lerp(3.4, 5.2, u_dawn)

    # Smooth MacBook studio light ramp-out (already Cycles light-linked strictly to YTStudioOnlyCol -> 0% Bedroom color leak!)
    st_fade = 1.0 - smootherstep((t - 3.16) / 0.26) if t > 3.16 else 1.0
    for _sld, _sbase in STUDIO_LIGHTS_BASE:
        _sld.energy = _sbase * st_fade if in_yt else 0.0

    # Smooth Bedroom interior lighting steady at 100% by 3.25s (ZERO 03.40..05.40s color/brightness jump!)
    if in_room:
        apt_in  = smootherstep((t - 2.75) / 0.50) if t < 3.26 else 1.0
        apt_out = 1.0 - smootherstep((t - 11.80) / 1.40) if t > 11.80 else 1.0
        apt_ramp = apt_in * apt_out
    else:
        apt_ramp = 0.0
    for _ld, _base_e in APT_LIGHTS_BASE:
        _ld.energy = _base_e * apt_ramp

    # Typography lights + Real World-Space Moon/Dawn Sun Lights (continuous morph across climb!)
    city_typo_u = smootherstep((t - 10.75) / 0.45) if t >= 10.75 else 0.0
    for lo in (L_TYPO_KEY, L_TYPO_RIM, L_TYPO_WARM):
        lo.hide_render = (city_typo_u < 0.005)
    L_WORLD_MOON.hide_render = (not in_city) or (u_dawn > 0.98) or (city_typo_u < 0.005)
    L_WORLD_MOON.data.energy = 2.4 * city_typo_u * (1.0 - u_dawn)
    L_WORLD_DAWN_SUN.hide_render = (not in_roof) or (u_dawn < 0.02)
    L_WORLD_DAWN_SUN.data.energy = lerp(0.0, 3.20, u_dawn)
    if _dawn_bounce_light is not None:
        _dawn_bounce_light.energy = 260.0 * u_dawn

    L_TYPO_KEY.location = (-3.8, 3.2, -2.2)
    L_TYPO_KEY.rotation_euler = (math.radians(-26.0), math.radians(-50.0), 0.0)
    L_TYPO_KEY.data.size = 0.90
    L_TYPO_KEY.data.size_y = 0.90
    L_TYPO_RIM.location = (4.6, 0.4, -4.4)
    if city_typo_u > 0.005:
        L_TYPO_KEY.data.energy = lerp(380.0, 95.0, u_dawn) * city_typo_u
        L_TYPO_KEY.data.color  = (lerp(0.94, 1.00, u_dawn), lerp(0.97, 0.88, u_dawn), lerp(1.00, 0.76, u_dawn))
        L_TYPO_RIM.data.energy = lerp( 80.0, 55.0, u_dawn) * city_typo_u
        L_TYPO_RIM.data.color  = (lerp(1.00, 0.76, u_dawn), lerp(0.36, 0.88, u_dawn), lerp(0.68, 1.00, u_dawn))
        L_TYPO_WARM.data.energy = 0.0
    else:
        L_TYPO_KEY.data.energy = 0.0
        L_TYPO_RIM.data.energy = 0.0
        L_TYPO_WARM.data.energy = 0.0

    # Connected 3D Zone Visibility (overlapping cleanly across both physical 3D bridges!)
    set_tree_vis(yt_stage,  in_yt)
    if in_yt and t >= 3.20:
        # Once MacBook display fills 100% of camera FOV, hide rear desk wall/slats/shelf -> ZERO dark ceiling gap at Y=8.65m!
        for _rw_o in portal_rear_wall_objs:
            set_tree_vis(_rw_o, False)
    set_tree_vis(apt_root,  in_room)
    if apt_back_wall is not None:
        # Keep AptBackWall active for GI/diffuse/shadow from t=2.82s (0% blue HDRI leak & 0% 4.60s pop!),
        # hiding ONLY camera/transmission rays while flying through portal (t < 3.95s)!
        apt_back_wall.hide_render = not in_room
        apt_back_wall.hide_viewport = not in_room
        _bw_cam = (t >= 3.95)
        apt_back_wall.visible_camera = _bw_cam
        apt_back_wall.visible_transmission = _bw_cam
        apt_back_wall.visible_diffuse = True
        apt_back_wall.visible_glossy = True
        apt_back_wall.visible_shadow = True
    set_tree_vis(city_root, in_city)
    if night_mist_mix is not None:
        night_mist_mix.inputs["Fac"].default_value = 0.14 * (1.0 - u_twi)
    set_tree_vis(sky_root,  in_roof)
    if in_roof and not in_roof_upper:
        for _uo in _dawn_upper_only:
            set_tree_vis(_uo, False)

    # Animate luminous pastel Dawn Cloud Wisps ONLY after u_dawn >= 0.22 (ZERO muddy brown clouds under AgX!)
    u_cld_bridge = math.sin(math.pi * clamp01((t - 17.35) / 1.05)) * smootherstep((u_twi - 0.18) / 0.35) if (17.35 < t < 18.40) else 0.0
    if cloud_alpha_node is not None:
        cloud_alpha_node.outputs[0].default_value = 0.22 * u_cld_bridge
    if cloud_tint_node is not None:
        cloud_tint_node.outputs[0].default_value = (lerp(0.76, 1.00, u_dawn), lerp(0.68, 0.80, u_dawn), lerp(0.98, 0.88, u_dawn), 1.0)
    for _co in cloud_objs:
        if _co is not None:
            _co.hide_render = (not in_city) or (u_cld_bridge < 0.01)
            _co.hide_viewport = _co.hide_render

    # Continuous Dual-Ray World Shader Morph: V25 Shared 3-stage Midnight -> Violet Twilight -> Romantic Sakura Dawn (exact 22.20s match!)
    u_st_out = smootherstep((t - 2.55) / 0.42)
    mix_studio.inputs["Fac"].default_value = 1.0 - u_st_out
    bg_ref_n.inputs["Strength"].default_value = 1.25
    mix_ref.inputs["Fac"].default_value = u_dawn
    c0_n = (lerp(0.002, 0.036, u_st_out), lerp(0.003, 0.088, u_st_out), lerp(0.006, 0.300, u_st_out))
    c1_n = (lerp(0.003, 0.018, u_st_out), lerp(0.004, 0.044, u_st_out), lerp(0.010, 0.175, u_st_out))
    c2_n = (lerp(0.002, 0.008, u_st_out), lerp(0.003, 0.020, u_st_out), lerp(0.008, 0.092, u_st_out))
    c3_n = (lerp(0.001, 0.003, u_st_out), lerp(0.002, 0.009, u_st_out), lerp(0.005, 0.042, u_st_out))
    cb_n = (lerp(0.004, 0.260, u_st_out), lerp(0.005, 0.140, u_st_out), lerp(0.010, 0.280, u_st_out))
    c0_t = (lerp(c0_n[0], 0.52, u_twi), lerp(c0_n[1], 0.18, u_twi), lerp(c0_n[2], 0.44, u_twi))
    c1_t = (lerp(c1_n[0], 0.24, u_twi), lerp(c1_n[1], 0.14, u_twi), lerp(c1_n[2], 0.40, u_twi))
    c2_t = (lerp(c2_n[0], 0.09, u_twi), lerp(c2_n[1], 0.09, u_twi), lerp(c2_n[2], 0.28, u_twi))
    c3_t = (lerp(c3_n[0], 0.03, u_twi), lerp(c3_n[1], 0.05, u_twi), lerp(c3_n[2], 0.18, u_twi))
    cb_t = (lerp(cb_n[0], 0.76, u_twi), lerp(cb_n[1], 0.44, u_twi), lerp(cb_n[2], 0.68, u_twi))
    cr_t = (lerp(cb_n[0], 0.96, u_twi), lerp(cb_n[1], 0.68, u_twi), lerp(cb_n[2], 0.62, u_twi))
    update_shared_world_sky_cam(
        sky_nodes,
        c0=(lerp(c0_t[0], 1.00, u_dawn), lerp(c0_t[1], 0.50, u_dawn), lerp(c0_t[2], 0.44, u_dawn)),
        c1=(lerp(c1_t[0], 0.98, u_dawn), lerp(c1_t[1], 0.56, u_dawn), lerp(c1_t[2], 0.68, u_dawn)),
        c2=(lerp(c2_t[0], 0.54, u_dawn), lerp(c2_t[1], 0.50, u_dawn), lerp(c2_t[2], 0.84, u_dawn)),
        c3=(lerp(c3_t[0], 0.13, u_dawn), lerp(c3_t[1], 0.26, u_dawn), lerp(c3_t[2], 0.66, u_dawn)),
        cloud_body=(lerp(cb_t[0], 0.92, u_dawn), lerp(cb_t[1], 0.70, u_dawn), lerp(cb_t[2], 0.80, u_dawn)),
        cloud_rim=(lerp(cr_t[0], 1.00, u_dawn), lerp(cr_t[1], 0.88, u_dawn), lerp(cr_t[2], 0.72, u_dawn)),
        cloud_str=lerp(lerp(0.24, 0.36, u_twi), 0.42, u_dawn),
        corona_fac=lerp(0.25 * u_twi, 1.00, u_dawn),
        bg_strength=lerp(lerp(0.85, 1.24, u_st_out), 1.32, u_dawn),
    )

    # ZERO Hard-Cut Teleport Veil! (Only an ultra-subtle sunlit mist kiss <= 0.12 as we breach dawn clouds at 17.65s!)
    if 17.45 <= t <= 18.05:
        va = math.sin(math.pi * clamp01((t - 17.45) / 0.60)) * 0.12
        v_rad_on.outputs[0].default_value = 1.0
        v_em.inputs["Strength"].default_value = 1.15
        v_al.outputs[0].default_value = va
        veil_quad.hide_render = (va < 0.005)
    else:
        veil_quad.hide_render = True
        v_al.outputs[0].default_value = 0.0

    # ZONE 0: SMOOTH 3-STAGE YOUTUBE CLICK + DIMENSIONAL SCREEN-PORTAL OPENING INTO 3D BEDROOM!
    if in_yt:
        cu = ease_in_out_quint(clamp01((t - 0.25) / 1.50))
        cx = lerp(1.38, yt_bx + 0.06, cu) + 0.12 * math.sin(math.pi * cu)
        cz = lerp(-0.88, yt_bz - 0.01, cu) - 0.08 * math.sin(math.pi * cu)

        hov = smootherstep((t - 1.68) / 0.24)
        press_down = smootherstep((t - 2.00) / 0.10)
        press_up   = smootherstep((t - 2.14) / 0.08)
        clk = press_down * (1.0 - press_up)

        btn_sc = 1.005 + 0.050 * hov - 0.050 * clk
        btn_em = 1.00 + 0.18 * hov - 0.42 * clk
        btn_y  = -0.020 + 0.009 * clk

        # Fade underlying YouTube warning image cleanly to pure black by 2.56s (while YTLoaderCover is 100% opaque -> ZERO text ghosting!)
        yt_win["fade"].outputs[0].default_value = 1.0 - smootherstep((t - 2.32) / 0.24)
        # Modal dimmer covers video viewport at 2.22..2.58s, then melts open WITH screen portal at 2.95..3.38s!
        cover_in = smootherstep((t - 2.22) / 0.36)
        cover_a  = cover_in * (1.0 - u_portal)
        yt_cover_alpha.outputs[0].default_value = cover_a
        yt_loader_cover.hide_render = (cover_a < 0.005)

        if portal_open_val is not None:
            portal_open_val.outputs[0].default_value = u_portal
        yt_screen_portal_val.outputs[0].default_value = u_portal
        yt_win["screen"].hide_render = (u_portal >= 0.99)
        if portal_shutter is not None:
            portal_shutter.hide_render = (u_portal > 0.95)
            portal_shutter.hide_viewport = portal_shutter.hide_render

        btn_vis = (cover_in < 0.995) and (u_portal < 0.05)
        set_tree_vis(yt_btn["root"], btn_vis)
        if btn_vis:
            yt_btn["root"].location = (yt_bx, btn_y, yt_bz)
            yt_btn["root"].scale = (btn_sc, btn_sc, btn_sc)
            yt_btn["emit"].outputs[0].default_value = btn_em * (1.0 - cover_in)

        set_tree_vis(cursor_obj, cover_in < 0.88)
        cursor_obj.location = (cx, -0.052 + 0.012 * clk, cz)
        c_sc = max(0.05, (1.0 - 0.16 * clk) * (1.0 - cover_in * 0.7))
        cursor_obj.scale = (c_sc, c_sc, c_sc)

        u_rip = clamp01((t - 2.02) / 0.30)
        rip_a = math.sin(math.pi * u_rip) * (1.0 - u_rip * 0.55) * 0.30 if (0.0 < u_rip < 1.0) else 0.0
        rip_r = lerp(0.04, 0.28, ease_out_expo(u_rip))
        click_ripple_obj.location = (yt_bx + 0.06, -0.032, yt_bz - 0.01)
        click_ripple_obj.scale = (rip_r, 1.0, rip_r)
        click_ripple_alpha.outputs[0].default_value = rip_a
        click_ripple_obj.hide_render = (rip_a < 0.01)

        sp_in  = smootherstep((t - 2.60) / 0.16)
        sp_out = 1.0 - smootherstep((t - 3.02) / 0.18)
        sp_a = sp_in * sp_out
        sp_sc = lerp(0.80, 1.0, sp_in) * lerp(1.14, 1.0, sp_out)
        spinner_alpha.outputs[0].default_value = sp_a
        spinner_root.hide_render = (sp_a < 0.01)
        spinner_arc.hide_render  = (sp_a < 0.01)
        spinner_root.scale = (sp_sc, sp_sc, sp_sc)
        spinner_root.rotation_euler = (0.0, -t * 3.0, 0.0)

    # DIEGETIC ARCHITECTURAL MV PLAYBACK
    if in_room:
        if not skip_tex:
            set_clip_tex(mv_apt, "apt", max(0.0, t - 3.20))
        animate_mv_butterflies(room_butterflies, t, t_ref=8.5)
    if in_city:
        if not skip_tex:
            set_clip_tex(bb_canyon_L,     "city_1" if t < 14.40 else "city_2", max(0.0, t - 10.00))
            set_clip_tex(bb_canyon_R,     "city_3" if t < 15.40 else "city_4", max(0.0, t - 11.00))
            set_clip_tex(bb_canyon_crown, "city_5" if t < 17.00 else "city_6", max(0.0, t - 12.00))
        animate_mv_butterflies(canyon_butterflies, t, t_ref=11.0)
    if in_roof:
        if not skip_tex:
            rc_l = "roof_2" if t < 19.20 else "roof_1"
            rc_r = "roof_4" if t < 21.10 else "roof_3"
            set_clip_tex(bb_roof_left,  rc_l, max(0.0, t - 17.50))
            set_clip_tex(bb_roof_right, rc_r, max(0.0, t - 17.50))
        animate_mv_butterflies(roof_butterflies, t, t_ref=17.72)

    # V16 5-FAMILY EDITORIAL WORLD-ANCHORED 3D KINETIC LYRICS (WORD-BEAT SYNC + DISTINCT EXITS + SPOTIFY HIGHLIGHT!)
    for _ent, _, _, _, _, _, _, _tmin, _tmax, _sty, _ed, _xd, _v16 in ACT1_BEATS:
        if _tmin <= t < _tmax:
            animate_sculpted_phrase(_ent, t, style=_sty, t_min=_tmin, t_max=_tmax, ent_dur=_ed, exit_dur=_xd, **_v16)
        else:
            set_tree_vis(_ent["root"], False)

def normalize_monotonic_mtimes(folder):
    """Guarantee strictly ascending file modification timestamps so Photos shows exact 001..N order in ANY sort mode!"""
    imgs = sorted(fn for fn in os.listdir(folder) if fn.endswith((".png", ".jpg")))
    base_t = time.time() - len(imgs) - 5.0
    for idx_m, fn in enumerate(imgs):
        fp = os.path.join(folder, fn)
        ts_m = base_t + idx_m
        try:
            os.utime(fp, (ts_m, ts_m))
        except OSError:
            pass

def _world_verts(root_obj):
    pts = []
    def _rec(o):
        if o.type == 'MESH' and o.data and len(o.data.vertices) > 0:
            mw = o.matrix_world
            pts.extend([mw @ v.co for v in o.data.vertices])
        for ch in o.children:
            _rec(ch)
    _rec(root_obj)
    return pts

def _proj_bbox_2d(obj_root):
    pts = _world_verts(obj_root)
    if not pts:
        return None
    us, vs, zs = [], [], []
    for p in pts:
        co = world_to_camera_view(scene, cam_obj, p)
        us.append(co.x); vs.append(co.y); zs.append(co.z)
    return (min(us), max(us), min(vs), max(vs), min(zs))

if MODE == "probe":
    print(f"=== ACT I V26 FPV BOLT-CAM, UNIFIED TOKYO TOWER & CONNECTED 3D WORLD PROBE (FPS={FPS}) ===", flush=True)
    stool_exists = ("MVPedestalStool" in bpy.data.objects)
    max_roll_all = 0.0
    max_roll_room = 0.0
    max_roll_read = 0.0
    max_swoop_ang = 0.0
    max_swoop_t = 0.0
    _prev_f_roll = None
    for f_r in range(0, TOTAL_FRAMES + 1):
        t_r = f_r / float(FPS)
        _pr, _lr, _rr, _ = eval_act1_camera(t_r, fr_int=f_r)
        _ar = abs(_rr)
        max_roll_all = max(max_roll_all, _ar)
        if 3.60 <= t_r <= 11.10:
            max_roll_room = max(max_roll_room, _ar)
        if any((_b[7] + _b[10]) <= t_r <= (_b[8] - _b[11]) for _b in ACT1_BEATS):
            max_roll_read = max(max_roll_read, _ar)
        _fr_v = (_lr - _pr).normalized()
        if _prev_f_roll is not None:
            _av_r = math.degrees(_prev_f_roll.angle(_fr_v)) * float(FPS)
            if _av_r > max_swoop_ang:
                max_swoop_ang = _av_r
                max_swoop_t = t_r
        _prev_f_roll = _fr_v
    oidn_ok = (scene.cycles.denoiser == 'OPENIMAGEDENOISE') if QUALITY != "motion_preview" else (not scene.cycles.use_denoising)
    all_ok = (
        (not stool_exists)
        and (max_roll_all <= 14.5) and (max_roll_room <= 7.0) and (max_roll_read <= 4.5)
        and (max_swoop_ang <= 165.0)
        and oidn_ok and (len(CAM_MC["cut_frames"]) == 0)
    )
    print(
        f"[AUDIT_CORE] shots={len(_RESOLVED_SHOTS)} cuts={len(CAM_MC['cut_frames'])} (0_HARD_CUTS!) "
        f"denoiser={scene.cycles.denoiser if scene.cycles.use_denoising else 'OFF'} (ok={oidn_ok}) | "
        f"roll(all={max_roll_all:.1f}d<=14.5, room={max_roll_room:.1f}d<=7.0, read={max_roll_read:.1f}d<=4.5) | "
        f"swoop_ang={max_swoop_ang:.1f}d/s(@{max_swoop_t:.2f}s, <=165)",
        flush=True,
    )

    # 1. CONTINUOUS 3D WORLD PATH, PORTAL MACBOOK RAYCAST, J-ARC CLIMB RAYCAST & WIRE CLEARANCE AUDIT
    floor_clip_bad = []
    backside_bad = []
    climb_facade_bad = []
    z0_min_vy = 999.0
    bed_62_72_pitches = []
    phone_min_dist = 999.0
    _phone_obj = bpy.data.objects.get("AptSayonaraPhone_Root")
    _phone_wpos = _phone_obj.matrix_world.translation.copy() if _phone_obj else Vector((-0.04, 20.60, -1.28))
    max_spd_z0 = 0.0
    max_spd_room = 0.0
    max_spd_city = 0.0
    max_spd_climb = 0.0
    max_spd_roof = 0.0
    prev_p = None
    for f_a in range(0, TOTAL_FRAMES + 1):
        t_a = f_a / float(FPS)
        cp, cl, _, _ = eval_act1_camera(t_a, fr_int=f_a)
        fwd_a = (cl - cp).normalized()
        pitch_a = math.degrees(math.asin(max(-1.0, min(1.0, fwd_a.z))))
        if 6.20 <= t_a <= 7.20:
            bed_62_72_pitches.append(pitch_a)
        if 7.40 <= t_a <= 8.40:
            phone_min_dist = min(phone_min_dist, (cp - _phone_wpos).length)
        if prev_p is not None:
            spd = (cp - prev_p).length * float(FPS)
            if t_a <= 3.50:
                z0_min_vy = min(z0_min_vy, (cp.y - prev_p.y) * float(FPS))
            if t_a <= 3.95: max_spd_z0 = max(max_spd_z0, spd)
            elif t_a <= 11.15: max_spd_room = max(max_spd_room, spd)
            elif t_a <= 17.24: max_spd_city = max(max_spd_city, spd)
            elif t_a <= 18.52: max_spd_climb = max(max_spd_climb, spd)
            else: max_spd_roof = max(max_spd_roof, spd)
        prev_p = cp
        if 3.95 <= t_a <= 11.15 and cp.y <= 25.45:
            if cp.z < -1.15 or cp.z > 1.85 or cp.y < 9.50 or abs(cp.x) > 3.05:
                floor_clip_bad.append((f_a, "room", round(cp.x, 2), round(cp.y, 2), round(cp.z, 2)))
            if cp.y >= 24.70 and (abs(cp.x) > 1.25 or cp.z < -1.20 or cp.z > 1.50):
                floor_clip_bad.append((f_a, "balc_door", round(cp.x, 2), round(cp.y, 2), round(cp.z, 2)))
            if fwd_a.y < 0.15:
                backside_bad.append((f_a, "room", f"fwd_y={fwd_a.y:.2f}"))
        elif 11.15 < t_a <= 17.18:
            if abs(cp.x) > 5.30 or cp.z < 0.40 or cp.z > 13.50:
                climb_facade_bad.append((f_a, "city_box", round(cp.x, 2), round(cp.z, 2)))
            if fwd_a.y < 0.20:
                backside_bad.append((f_a, "city", f"fwd_y={fwd_a.y:.2f}"))
        elif 17.18 <= t_a <= 18.42:
            if cp.z < 26.5 and abs(cp.x) > 5.80:
                climb_facade_bad.append((f_a, round(cp.x, 2), round(cp.z, 2)))
            if cp.z < 30.20 and cp.y > 91.55:
                climb_facade_bad.append((f_a, "facade_clearance", round(cp.y, 2), round(cp.z, 2)))
        elif t_a > 18.42:
            if cp.z < ROOF_Z_OFFSET - 0.50 or fwd_a.y < 0.35:
                backside_bad.append((f_a, "roof", f"z={cp.z:.1f},fwd_y={fwd_a.y:.2f}"))

    # Bug #1 Portal Audit: YT warning faded by 2.65s, night sky lit BEFORE portal opens (3.00s), rear wall hidden (3.35s), bounces>=10, raycast clean!
    eval_dynamic_props(int(round(1.50 * FPS)), skip_tex=True)
    portal_closed_ok = (portal_open_val is not None and portal_open_val.outputs[0].default_value < 0.01 and yt_screen_portal_val.outputs[0].default_value < 0.01)
    eval_dynamic_props(int(round(2.65 * FPS)), skip_tex=True)
    yt_fade_clean = (float(yt_win["fade"].outputs[0].default_value) <= 0.01)
    eval_dynamic_props(int(round(3.00 * FPS)), skip_tex=True)
    night_sky_prelit = (float(mix_studio.inputs["Fac"].default_value) <= 0.02)
    eval_dynamic_props(int(round(3.38 * FPS)), skip_tex=True)
    bpy.context.view_layer.update()
    portal_open_ok = (portal_open_val is not None and portal_open_val.outputs[0].default_value >= 0.98 and yt_screen_portal_val.outputs[0].default_value >= 0.98)
    rear_wall_hidden = all(o.hide_render for o in portal_rear_wall_objs if o.type == 'MESH')
    tbounces_ok = (scene.cycles.transparent_max_bounces >= (6 if QUALITY == "motion_preview" else 10))
    _dg_p = bpy.context.evaluated_depsgraph_get()
    _ray_o = Vector((_scr_world.x, YT_Y_SHIFT - 2.0, _scr_world.z))
    _ray_d = Vector((0.0, 1.0, 0.0))
    portal_solid_block = None
    _cur_o = _ray_o.copy()
    for _step_r in range(12):
        _hit, _loc_h, _n_h, _fi, _obj_h, _ = scene.ray_cast(_dg_p, _cur_o, _ray_d, distance=18.0)
        if not _hit or _obj_h is None:
            break
        if _loc_h.y >= 9.05:
            break
        _mats_h = [m.name for m in (_obj_h.data.materials if (_obj_h.type == 'MESH' and _obj_h.data) else []) if m]
        _is_portal_glass = (
            _obj_h.hide_render
            or (not _obj_h.visible_camera)
            or _obj_h.name in ("YTIntro_Screen", "YTLoaderCover", "YTPortalBackShutter", "CamVeil")
            or ("MBP_PortalApertureMat" in _mats_h and _fi >= 0 and _obj_h.data.materials[_obj_h.data.polygons[_fi].material_index].name == "MBP_PortalApertureMat")
        )
        if not _is_portal_glass:
            portal_solid_block = f"{_obj_h.name}@Y={_loc_h.y:.2f}"
            break
        _cur_o = _loc_h + _ray_d * 0.02

    # V24 Bug #1/#2/#3/#13 Audit: Monotonic Z0 creep, 0 opaque verts in MBP aperture, 0 coplanar Apt shell, studio light isolation, pendant clear at 3.30s!
    _inv_scr_p = screen_anchor.matrix_world.inverted()
    _hx_ap_p, _hz_ap_p = 5.38 * 0.486, 3.455 * 0.478
    mbp_non_portal_verts = 0
    _mbp_hld = bpy.data.objects.get("RealMacBookPro_Holder")
    if _mbp_hld:
        for _mo_p in _mbp_hld.children_recursive:
            if _mo_p.type == 'MESH' and _mo_p.data and len(_mo_p.data.polygons) > 0:
                _mw_s = _inv_scr_p @ _mo_p.matrix_world
                _mats_p = _mo_p.data.materials
                for _poly_p in _mo_p.data.polygons:
                    _mn_p = _mats_p[_poly_p.material_index].name if (_poly_p.material_index < len(_mats_p) and _mats_p[_poly_p.material_index]) else ""
                    if _mn_p == "MBP_PortalApertureMat":
                        continue
                    for _vi_p in _poly_p.vertices:
                        _vs_p = _mw_s @ _mo_p.data.vertices[_vi_p].co
                        if abs(_vs_p.x) < _hx_ap_p - 0.002 and abs(_vs_p.z) < _hz_ap_p - 0.002 and -0.25 < _vs_p.y < 0.75:
                            mbp_non_portal_verts += 1
                            break
    _yt_dk_o = bpy.data.objects.get("YTDesk")
    yt_desk_ymax = max((p.y for p in _world_verts(_yt_dk_o)), default=0.0) if _yt_dk_o else 0.0
    _ac_bb = _world_bb(bpy.data.objects["AptCeiling"]) if "AptCeiling" in bpy.data.objects else (0, 0, 0, 0, 0, 0)
    _af_bb = _world_bb(bpy.data.objects["AptFloor"])   if "AptFloor" in bpy.data.objects else (0, 0, 0, 0, 0, 0)
    _wl_bb = _world_bb(bpy.data.objects["AptWallL"])   if "AptWallL" in bpy.data.objects else (0, 0, 0, 0, 0, 0)
    apt_front_coplanar = int(abs(_ac_bb[2] - _wl_bb[2]) < 0.015 or abs(_af_bb[2] - _wl_bb[2]) < 0.015 or _ac_bb[1] > 3.5495)
    _st_light_nms = ("YTDeskLampSpot", "YTLampSoftHalo", "YTDeskKeyL", "YTDeskFillR", "YTWallWashL", "YTWallWashR")
    _apt_objs_set = set(apt_root.children_recursive)
    yt_studio_light_isolated = (
        studio_col is not None
        and all(
            bpy.data.objects.get(_ln) is not None and bpy.data.objects[_ln].light_linking.receiver_collection == studio_col
            for _ln in _st_light_nms
        )
        and all(_ao_s not in _apt_objs_set for _ao_s in studio_col.objects)
    )
    eval_dynamic_props(int(round(3.30 * FPS)), skip_tex=True)
    bpy.context.view_layer.update()
    _apt_steady_330 = all(_ld.energy >= _be * 0.99 for _ld, _be in APT_LIGHTS_BASE if _be > 0.0)
    _bw_ok_330 = (apt_back_wall is not None and (not apt_back_wall.hide_render) and apt_back_wall.visible_diffuse and (not apt_back_wall.visible_camera))
    # Raycast from 3.30s camera straight to AptCeilingPendant verifying 100% unobstructed view!
    _dg_330 = bpy.context.evaluated_depsgraph_get()
    _pend_o = bpy.data.objects.get("AptCeilingPendant")
    _pend_set = ({_pend_o} | set(_pend_o.children_recursive)) if _pend_o else set()
    _pend_bb = _world_bb(_pend_o) if _pend_o else (-0.22, -0.22, 20.7, 20.7, 1.3, 1.7)
    _pend_tgt = Vector((0.5 * (_pend_bb[0] + _pend_bb[1]), 0.5 * (_pend_bb[2] + _pend_bb[3]), 0.5 * (_pend_bb[4] + _pend_bb[5])))
    _cp_330 = eval_act1_camera(3.30)[0]
    _rd_330 = (_pend_tgt - _cp_330)
    _dist_330 = _rd_330.length
    _rd_330.normalize()
    pendant_block_330 = None
    _co_330 = _cp_330.copy()
    for _sr3 in range(14):
        _rem_d = _dist_330 - (_co_330 - _cp_330).length
        if _rem_d <= 0.10:
            break
        _h3, _lh3, _, _fi3, _oh3, _ = scene.ray_cast(_dg_330, _co_330, _rd_330, distance=_rem_d)
        if (not _h3) or (_oh3 is None) or (_oh3 in _pend_set):
            break
        _m3 = [m.name for m in (_oh3.data.materials if (_oh3.type == 'MESH' and _oh3.data) else []) if m]
        _pass3 = (
            _oh3.hide_render or (not _oh3.visible_camera)
            or _oh3.name in ("YTIntro_Screen", "YTLoaderCover", "YTPortalBackShutter", "CamVeil")
            or ("MBP_PortalApertureMat" in _m3 and _fi3 >= 0 and _oh3.data.materials[_oh3.data.polygons[_fi3].material_index].name == "MBP_PortalApertureMat")
        )
        if not _pass3:
            pendant_block_330 = f"{_oh3.name}@Y={_lh3.y:.2f}"
            break
        _co_330 = _lh3 + _rd_330 * 0.02
    eval_dynamic_props(int(round(4.10 * FPS)), skip_tex=True)
    _bw_ok_410 = (apt_back_wall is not None and (not apt_back_wall.hide_render) and apt_back_wall.visible_camera)
    eval_dynamic_props(int(round(3.48 * FPS)), skip_tex=True)
    _yt_hidden_348 = yt_stage.hide_render
    apt_backwall_gi_ok = _apt_steady_330 and _bw_ok_330 and _bw_ok_410 and _yt_hidden_348
    bed_mean_pitch = sum(bed_62_72_pitches) / max(1, len(bed_62_72_pitches))
    bedroom_story_ok = (bed_mean_pitch >= -12.0) and (phone_min_dist <= 1.45)

    # V26 Opsi 1 Unified Grounded 3-Tier Tokyo High-Rise Tower Audit (0% pop-in, grounded Z<=-14m, L02b win em<=0.25, 0% skybridge hole!)
    _tw_o = bpy.data.objects.get("DawnSupportTower")
    eval_dynamic_props(int(round(10.50 * FPS)), skip_tex=True)
    _tw_vis_1050 = (_tw_o is not None and not _tw_o.hide_render)
    eval_dynamic_props(int(round(11.20 * FPS)), skip_tex=True)
    _tw_vis_1120 = (_tw_o is not None and not _tw_o.hide_render)
    tower_popin_11s = not (_tw_vis_1050 and _tw_vis_1120)
    _tw_pts = _world_verts(_tw_o) if _tw_o else []
    tower_zmin = min((p.z for p in _tw_pts), default=99.0)
    tower_grounded_ok = (tower_zmin <= -14.0)
    _tw_dim_mat = bpy.data.materials.get("DawnTowerWinDimMat")
    _tw_dim_em = float(_tw_dim_mat.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value) if (_tw_dim_mat and _tw_dim_mat.use_nodes) else 99.0
    tower_l02b_dim_ok = (_tw_dim_em <= 0.25)
    no_old_skybridge = all(nm not in bpy.data.objects for nm in ("DawnSkybridgeSteel", "DawnSkybridgeGlass", "DawnSkybridgeTrimC"))
    tokyo_tower_3tier_ok = all(
        nm in bpy.data.objects for nm in ("DawnTowerBalconies", "DawnTowerSteel", "DawnTowerGlass", "DawnTowerACUnits", "DawnTowerCrownLouvers", "DawnSouthParapetCoping")
    ) and no_old_skybridge

    def _probe_parapet_ratio(t_chk):
        eval_dynamic_props(int(round(t_chk * FPS)), skip_tex=True)
        bpy.context.view_layer.update()
        _dg_p = bpy.context.evaluated_depsgraph_get()
        _fr_p = [cam_obj.matrix_world @ v for v in cam_data.view_frame(scene=scene)]
        _co_p = cam_obj.matrix_world.translation
        _tot_p, _blk_p = 0, 0
        for _iu in range(7):
            _uu = 0.1 + 0.8 * (_iu / 6.0)
            for _iv in range(5):
                _vv = 0.1 + 0.8 * (_iv / 4.0)
                _pt_top = _fr_p[3].lerp(_fr_p[0], _uu)
                _pt_bot = _fr_p[2].lerp(_fr_p[1], _uu)
                _rd_g = (_pt_bot.lerp(_pt_top, _vv) - _co_p).normalized()
                _tot_p += 1
                _hg, _, _, _, _og, _ = scene.ray_cast(_dg_p, _co_p, _rd_g, distance=60.0)
                if _hg and _og and _og.name in ("DawnDeck", "DawnSupportTower", "DawnSouthParapet", "DawnSouthParapetCoping"):
                    _blk_p += 1
        return _blk_p / float(max(1, _tot_p))

    climb_underside_180 = _probe_parapet_ratio(18.00)
    climb_underside_ratio = _probe_parapet_ratio(18.10)
    cam_z_1808 = eval_act1_camera(18.08)[0].z
    mist_zmax = max(
        (max((p.z for p in _world_verts(bpy.data.objects[nm])), default=-99.0) for nm in ("TkyMist_0", "TkyMist_1") if nm in bpy.data.objects),
        default=-99.0,
    )
    eval_dynamic_props(int(round(18.25 * FPS)), skip_tex=True)
    bpy.context.view_layer.update()
    roof_bb_edge_peek_18_20 = False
    for _rb_o in (bb_roof_left["screen"], bb_roof_right["screen"]):
        _rbb = _proj_bbox_2d(_rb_o)
        if _rbb and _rbb[4] > 0.5 and _rbb[1] > 0.0 and _rbb[0] < 1.0 and _rbb[3] > 0.0 and _rbb[2] < 1.0:
            roof_bb_edge_peek_18_20 = True

    _ph_scr = bpy.data.objects.get("AptSayonaraPhone_Screen")
    _ph_em = 0.0
    if _ph_scr and _ph_scr.data and _ph_scr.data.materials:
        _ph_nt = _ph_scr.data.materials[0].node_tree
        for _nd_ph in _ph_nt.nodes:
            if _nd_ph.type == 'VALUE':
                _ph_em = max(_ph_em, float(_nd_ph.outputs[0].default_value))
    phone_glow_ok = (_ph_em >= 3.0) and ("AptPhoneBounce" in bpy.data.objects)
    ok_v26 = (
        z0_min_vy >= -0.05
        and mbp_non_portal_verts == 0
        and yt_desk_ymax <= 8.55
        and apt_front_coplanar == 0
        and yt_studio_light_isolated
        and apt_backwall_gi_ok
        and (pendant_block_330 is None)
        and bedroom_story_ok
        and (not tower_popin_11s)
        and tower_grounded_ok
        and tower_l02b_dim_ok
        and tokyo_tower_3tier_ok
        and climb_underside_180 <= 0.26
        and climb_underside_ratio <= 0.15
        and cam_z_1808 >= 30.2
        and mist_zmax <= 16.5
        and (not roof_bb_edge_peek_18_20)
        and phone_glow_ok
    )
    print(
        f"[AUDIT_V26_FORENSIC] z0_min_vy={z0_min_vy:+.2f}m/s mbp_ap={mbp_non_portal_verts} "
        f"desk_ymax={yt_desk_ymax:.2f} apt_copl={apt_front_coplanar} st_iso={yt_studio_light_isolated} "
        f"bw_gi={apt_backwall_gi_ok} pend330={pendant_block_330} bed(pitch={bed_mean_pitch:+.1f}d,ph={phone_min_dist:.2f}m,em={_ph_em:.1f}) | "
        f"tower3tier(ok={tokyo_tower_3tier_ok},zmin={tower_zmin:.1f}m<=-14,l02b_em={_tw_dim_em:.2f}<=0.25,popin={tower_popin_11s}) "
        f"climb(180={climb_underside_180*100:.0f}%<=26%,181={climb_underside_ratio*100:.0f}%<=15%) z1808={cam_z_1808:.1f}m(>=30.2) mist_z={mist_zmax:.1f}m "
        f"bb_peek={roof_bb_edge_peek_18_20} -> {'PASS' if ok_v26 else 'FAIL'}",
        flush=True,
    )
    if not ok_v26:
        all_ok = False

    # Bug #2 Bridge 1 J-Arc Raycast Audit: 0% graze/clip against DawnDeck or DawnSupportTower + TkyDistTowers clearance!
    eval_dynamic_props(int(round(17.90 * FPS)), skip_tex=True)
    bpy.context.view_layer.update()
    _dg_cl = bpy.context.evaluated_depsgraph_get()
    climb_deck_hit = None
    _fc0 = int(round(17.18 * FPS))
    _fc1 = int(round(18.44 * FPS))
    for _fc in range(_fc0, _fc1):
        _cp0 = eval_act1_camera(_fc / float(FPS))[0]
        _cp1 = eval_act1_camera((_fc + 1) / float(FPS))[0]
        _sv = _cp1 - _cp0
        if _sv.length > 1e-4:
            _hk, _, _, _, _ho, _ = scene.ray_cast(_dg_cl, _cp0, _sv / _sv.length, distance=_sv.length + 0.45)
            if _hk and _ho and any(k in _ho.name for k in ("DawnDeck", "DawnSupportTower", "DawnTower", "DawnParapet", "DawnSouthParapet", "DawnFence")):
                climb_deck_hit = f"{_ho.name}@{_fc/float(FPS):.2f}s"
                break
        # Also confirm camera stays strictly Y <= 91.55m until Z >= 30.20m (>=2.1m facade balcony clearance!)
        if _cp0.y >= 91.55 and _cp0.z < 30.20:
            climb_deck_hit = f"FacadeClearance@{_fc/float(FPS):.2f}s(Y={_cp0.y:.1f},Z={_cp0.z:.1f})"
            break

    # Bug #4 Powerlines Z-Height & Clearance Audit (must be strictly <= -1.30m, 100% below all lyrics & billboards!)
    _pl_obj = bpy.data.objects.get("TkyPowerLines")
    _pl_zmax = max((p.z for p in _world_verts(_pl_obj)), default=-99.0) if _pl_obj else -99.0

    # Verify TkyDistTowers stays strictly below elevated DawnDeck (Z = ROOF_Z_OFFSET - 0.85) in rooftop footprint!
    _dt_obj = bpy.data.objects.get("TkyDistTowers")
    _dt_poke = 0
    if _dt_obj and _dt_obj.data:
        _mw_dt = _dt_obj.matrix_world
        for _v_dt in _dt_obj.data.vertices:
            _w_dt = _mw_dt @ _v_dt.co
            if 90.0 <= _w_dt.y <= 116.0 and abs(_w_dt.x) <= 18.0 and _w_dt.z >= (ROOF_Z_OFFSET - 1.0):
                _dt_poke += 1
    eval_dynamic_props(int(round(17.72 * FPS)), skip_tex=True)
    climb_shutter = scene.render.motion_blur_shutter

    ok_bridges = (
        (not floor_clip_bad) and (not backside_bad) and (not climb_facade_bad)
        and portal_closed_ok and portal_open_ok and (portal_solid_block is None)
        and yt_fade_clean and rear_wall_hidden and night_sky_prelit and tbounces_ok
        and (climb_deck_hit is None) and (_pl_zmax <= -1.30)
        and (_dt_poke == 0) and (climb_shutter <= 0.10)
    )
    print(
        f"[AUDIT_CONNECTED_BRIDGES] portal(closed={portal_closed_ok},open={portal_open_ok},yt_fade={yt_fade_clean},"
        f"wall_hide={rear_wall_hidden},sky_pre={night_sky_prelit},tb={scene.cycles.transparent_max_bounces},block={portal_solid_block}) | "
        f"floor_clip={len(floor_clip_bad)} | climb_deck={climb_deck_hit} | wire_zmax={_pl_zmax:.2f}m(<=-1.30) | "
        f"dist_tower_poke={_dt_poke} | climb_shutter={climb_shutter:.2f} | backside={len(backside_bad)} -> {'PASS' if ok_bridges else 'FAIL'}",
        flush=True,
    )
    if not ok_bridges:
        all_ok = False

    # 2. ENRICHED BEDROOM PROPS PRESENCE, ROOM BOUNDS & CAMERA CLEARANCE AUDIT
    req_props = [
        "AptSayonaraPhone_Root", "AptCoffeeTable", "BalcLoungeChair",
        "RightConsoleClock", "AptMVCalendarArtR_Root", "AptMVFenceArtR_Root", "AptCeilingPendant",
    ]
    missing_props = [nm for nm in req_props if nm not in bpy.data.objects]
    prop_bounds_bad = []
    for nm in ("AptCoffeeTable", "BalcLoungeChair", "RightConsoleClock", "MVRightConsoleBody", "AptCeilingPendant"):
        if nm in bpy.data.objects:
            bb = _world_bb(bpy.data.objects[nm])
            if bb[0] < -3.60 or bb[1] > 3.60 or bb[2] < 8.90 or bb[3] > 26.10 or bb[4] < -1.70:
                prop_bounds_bad.append((nm, [round(x, 2) for x in bb]))
    cam_prop_hits = []
    obs_bbs = {
        nm: _world_bb(bpy.data.objects[nm])
        for nm in ("AptCoffeeTable", "AptCeilingPendant", "MVBedMattress", "MVPedestalTable", "BalcLoungeChair")
        if nm in bpy.data.objects
    }
    for f_r in range(int(round(3.95 * FPS)), int(round(11.30 * FPS)) + 1):
        cp_r, _, _, _ = eval_act1_camera(f_r / float(FPS), fr_int=f_r)
        if cp_r.y > 25.45:
            break
        if cp_r.z < -1.15 or cp_r.z > 1.85 or abs(cp_r.x) > 3.05:
            cam_prop_hits.append((f_r, "ROOM_SHELL", (round(cp_r.x, 2), round(cp_r.y, 2), round(cp_r.z, 2))))
        for nm, bb in obs_bbs.items():
            pad = 0.25
            if (bb[0] - pad <= cp_r.x <= bb[1] + pad) and (bb[2] - pad <= cp_r.y <= bb[3] + pad) and (bb[4] - pad <= cp_r.z <= bb[5] + pad):
                cam_prop_hits.append((f_r, nm, (round(cp_r.x, 2), round(cp_r.y, 2), round(cp_r.z, 2))))
    print(f"[AUDIT_BEDROOM] missing_props={missing_props} | prop_bounds_bad={prop_bounds_bad} | cam_prop_hits={len(cam_prop_hits)} {cam_prop_hits[:3]}", flush=True)
    if missing_props or prop_bounds_bad or cam_prop_hits:
        all_ok = False

    # 3. 3D EXPLORATION SPEED & EXACT 22.20s OPSI A SEAM AUDIT
    p_end, l_end, r_end, m_end = eval_act1_camera(22.20, fr_int=TOTAL_FRAMES)
    seam_err = (p_end - Vector(ACT1_SEAM_END_POS)).length + (l_end - Vector(ACT1_SEAM_END_LOOK)).length + abs(r_end) + abs(m_end - ACT1_SEAM_END_LENS)
    print(
        f"[AUDIT_MOTION] Z0={max_spd_z0:.1f} | Room={max_spd_room:.1f} | City={max_spd_city:.1f} | "
        f"Climb={max_spd_climb:.1f}(<=52) | Roof={max_spd_roof:.1f} m/s | Act1->Act2_seam={seam_err:.4f}m",
        flush=True,
    )
    if max_spd_z0 > 26.0 or max_spd_city > 52.0 or max_spd_climb > 52.0 or seam_err > 0.001:
        all_ok = False

    # 4. FULL-WINDOW PER-FRAME 5-CLAUSE LYRIC, OPSI-3A SUBTITLE & LIVING KARAOKE AUDIT
    no_podium_ok = ("BBCrownPodium" not in bpy.data.objects) and ("BBCrownCoping" not in bpy.data.objects)
    ratio_bad = []
    _ar_targets = [
        ("AptSayonaraPhone_Screen", 540.0 / 960.0, 0.002),
        ("AptMVCalendarArtR_Screen", 1024.0 / 1536.0, 0.002),
        ("MVAptModernTV_Screen", 16.0 / 9.0, 0.005),
        ("BBCanyonShibuyaL_Screen", 16.0 / 9.0, 0.005),
        ("BBCanyonShinjukuR_Screen", 16.0 / 9.0, 0.005),
        ("BBCanyonCrown_Screen", 16.0 / 9.0, 0.005),
        ("BBRoofNeighborTowerL_Screen", 16.0 / 9.0, 0.005),
        ("BBRoofNeighborTowerR_Screen", 16.0 / 9.0, 0.005),
    ]
    for _snm, _tar, _tol in _ar_targets:
        _so = bpy.data.objects.get(_snm)
        if _so and _so.data and len(_so.data.vertices) >= 4:
            _scl = _so.matrix_world.to_scale()
            _xs = [v.co.x for v in _so.data.vertices]
            _ys = [v.co.y for v in _so.data.vertices]
            _zs = [v.co.z for v in _so.data.vertices]
            _dx = (max(_xs) - min(_xs)) * abs(_scl.x)
            _dy = (max(_ys) - min(_ys)) * abs(_scl.y)
            _dz = (max(_zs) - min(_zs)) * abs(_scl.z)
            _wm = _dx if _dx > _dy else _dy
            _hm = _dz if _dz > 1e-4 else min(_dx, _dy)
            _err = abs((_wm / max(1e-6, _hm)) / _tar - 1.0)
            if _err > _tol:
                ratio_bad.append((_snm, round(_err * 100.0, 2)))
    print(f"[AUDIT_CROWN_AR] no_midroad_podium={no_podium_ok} | screen_ar_bad={ratio_bad}", flush=True)
    if (not no_podium_ok) or ratio_bad:
        all_ok = False

    _ribbons = [bpy.data.objects.get("TkyMVRibbon_0"), bpy.data.objects.get("TkyMVRibbon_1")]
    _bb_screens = {
        "BBL": bb_canyon_L["screen"],
        "BBR": bb_canyon_R["screen"],
        "Crown": bb_canyon_crown["screen"],
        "CalFac": bpy.data.objects.get("TkyMVCalendarFacade_Screen"),
        "Kanji": bpy.data.objects.get("TkyMVKanjiBanner_Screen"),
        "RoofL": bb_roof_left["screen"],
        "RoofR": bb_roof_right["screen"],
    }
    def _proj_uvz(pts):
        out = []
        for p in pts:
            co = world_to_camera_view(scene, cam_obj, p)
            if co.z > 0.05:
                out.append((co.x, co.y, co.z))
        return out
    def _bb2(uvz):
        if not uvz: return None
        return (min(p[0] for p in uvz), max(p[0] for p in uvz), min(p[1] for p in uvz), max(p[1] for p in uvz))
    def _ov_area(a, b):
        if not a or not b: return 0.0
        return max(0.0, min(a[1], b[1]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[2], b[2]))

    for _b in ACT1_BEATS:
        p_ent, t_hold = _b[0], _b[1]
        t_min_b, t_max_b, sty_b, ed_b, xd_b, cfg_b = _b[7], _b[8], _b[9], _b[10], _b[11], _b[12]
        lbl = p_ent["root"].name.replace("Sculpt3D_", "")
        t_all_set = t_min_b + ed_b
        full_hold = (t_max_b - xd_b) - t_all_set
        f_ent0 = max(0, int(round((t_min_b + 0.05) * FPS)))
        f_r0 = int(round(t_all_set * FPS))
        f_r1 = int(round((t_max_b - xd_b) * FPS))
        # V26.1 Full-Exit Smear & Symmetric Text-Normal View Angle Audit through FULL exit (t_max)!
        f_r1_ext = min(TOTAL_FRAMES, int(round((t_max_b - 0.30 * xd_b) * FPS)))
        f_exit_end = min(TOTAL_FRAMES, int(round(t_max_b * FPS)))
        u_lo, u_hi, v_lo, v_hi = 9.0, -9.0, 9.0, -9.0
        sub_v_lo, sub_v_hi = 9.0, -9.0
        h_hold = 0.0
        max_smear = 0.0
        ent_smear = 0.0
        exit_smear = 0.0
        max_view_ang = 0.0
        max_ang = 0.0
        rib_hits = 0
        wire_hits = 0
        bb_ov_max = {}
        bb_far_note = {}
        prev_ctr = None
        prev_fwd = None
        for fr_r in range(f_ent0, max(f_r0, f_exit_end) + 1):
            t_r = fr_r / float(FPS)
            in_ent_phase = (fr_r < f_r0)
            in_read_core = (f_r0 <= fr_r <= f_r1)
            in_margin_win = (f_r0 <= fr_r <= f_r1_ext)
            in_exit_phase = (fr_r > f_r1)
            eval_dynamic_props(fr_r, skip_tex=True)
            bpy.context.view_layer.update()
            cp_r, cl_r, _, _ = eval_act1_camera(t_r, fr_int=fr_r)
            fwd_r = (cl_r - cp_r).normalized()
            if in_read_core and prev_fwd is not None:
                ang_r = math.degrees(prev_fwd.angle(fwd_r)) * float(FPS)
                if ang_r > max_ang: max_ang = ang_r
            prev_fwd = fwd_r

            def _fast_bb(o_m):
                mw_m = o_m.matrix_world
                return [mw_m @ Vector(_c) for _c in o_m.bound_box]
            rom_pts = []
            for ce in p_ent["chars"]:
                if (not ce["obj"].hide_render) and ce["obj"].scale.x > 0.05:
                    rom_pts.extend(_fast_bb(ce["obj"]))
            sub_pts = _fast_bb(p_ent["id_obj"]) if (p_ent.get("id_obj") and not p_ent["id_obj"].hide_render) else []
            rb = _bb2(_proj_uvz(rom_pts))
            sb = _bb2(_proj_uvz(sub_pts))
            if not rb:
                prev_ctr = None
                continue
            if in_margin_win:
                u_lo = min(u_lo, rb[0]); u_hi = max(u_hi, rb[1])
                v_lo = min(v_lo, rb[2]); v_hi = max(v_hi, rb[3])
            if in_read_core and sb:
                sub_v_lo = min(sub_v_lo, sb[2]); sub_v_hi = max(sub_v_hi, sb[3])
            if in_read_core and (abs(t_r - t_hold) <= (0.6 / float(FPS)) or h_hold == 0.0):
                h_hold = max(h_hold, rb[3] - rb[2])
            # Exact 3D Text Surface Normal Viewing Angle (front face = local -Y -> must stay <= 22.0 deg!)
            _txt_n = -(p_ent["root"].matrix_world.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
            _to_cam_v = (cp_r - p_ent["root"].matrix_world.translation).normalized()
            _vang = math.degrees(_txt_n.angle(_to_cam_v))
            if _vang > max_view_ang:
                max_view_ang = _vang
            # V26.1 Honest Fixed-Span 3-Point Text-Surface Smear Audit through FULL exit (left + center + right x shutter!)
            _xs_loc = [float(ce["obj"].location.x) for ce in p_ent["chars"]]
            _hw_loc = max(0.5, 0.5 * (max(_xs_loc) - min(_xs_loc))) if _xs_loc else 1.0
            _mw_p = p_ent["root"].matrix_world
            _anc_pts = [
                _mw_p @ Vector((-_hw_loc, 0.0, 0.0)),
                _mw_p @ Vector((0.0, 0.0, 0.0)),
                _mw_p @ Vector((+_hw_loc, 0.0, 0.0)),
            ]
            _cur_uvs = []
            for _ap in _anc_pts:
                _co_a = world_to_camera_view(scene, cam_obj, _ap)
                if _co_a.z > 0.1:
                    _cur_uvs.append((_co_a.x, _co_a.y))
            sh_r = scene.render.motion_blur_shutter if scene.render.use_motion_blur else 0.0
            if prev_ctr is not None and len(prev_ctr) == len(_cur_uvs):
                sm_r = max(
                    (math.hypot((cu[0] - pu[0]) * 1920.0, (cu[1] - pu[1]) * 1080.0) * sh_r for cu, pu in zip(_cur_uvs, prev_ctr)),
                    default=0.0,
                )
                if in_ent_phase:
                    if sm_r > ent_smear: ent_smear = sm_r
                elif in_read_core:
                    if sm_r > max_smear: max_smear = sm_r
                elif in_exit_phase:
                    if sm_r > exit_smear: exit_smear = sm_r
            prev_ctr = _cur_uvs

            if in_read_core and t_r < 17.45:
                # Raycast sightline from camera to lyric chars confirming 0% TkyPowerLines obstruction!
                if fr_r == f_r0 or fr_r == f_r1 or (fr_r - f_r0) % 8 == 0:
                    _dg_wr = bpy.context.evaluated_depsgraph_get()
                    for ce in p_ent["chars"][::3]:
                        _rv = ce["obj"].matrix_world.translation - cp_r
                        if _rv.length > 0.5:
                            _wh, _, _, _, _wo, _ = scene.ray_cast(_dg_wr, cp_r, _rv / _rv.length, distance=_rv.length - 0.15)
                            if _wh and _wo and _wo.name == "TkyPowerLines":
                                wire_hits += 1
                for ro in _ribbons:
                    if ro and not ro.hide_render:
                        rv = _proj_uvz(_world_verts(ro))
                        for (ru, rv_y, _) in rv:
                            if (rb[0] - 0.01 <= ru <= rb[1] + 0.01 and rb[2] - 0.01 <= rv_y <= rb[3] + 0.01) or (
                                sb and sb[0] - 0.01 <= ru <= sb[1] + 0.01 and sb[2] - 0.01 <= rv_y <= sb[3] + 0.01
                            ):
                                rib_hits += 1
                                break
            if in_read_core:
                r_area = max(1e-6, (rb[1] - rb[0]) * (rb[3] - rb[2]))
                for bnm, bobj in _bb_screens.items():
                    if bobj and not bobj.hide_render:
                        bverts = _world_verts(bobj)
                        if not bverts:
                            continue
                        b_ctr = sum(bverts, Vector((0.0, 0.0, 0.0))) / float(len(bverts))
                        b_dist = (b_ctr - cp_r).length
                        bbb = _bb2(_proj_uvz(bverts))
                        ov = _ov_area(rb, bbb) / r_area
                        if ov > 0.005:
                            b_w = (bbb[1] - bbb[0]) if bbb else 0.0
                            if b_dist <= 28.0 or b_w >= 0.045:
                                bb_ov_max[bnm] = max(bb_ov_max.get(bnm, 0.0), ov)
                            else:
                                bb_far_note[bnm] = (round(b_dist, 1), round(b_w * 100.0, 1))

        # Verify Opsi 3A subtitle enters early, trails Romaji briefly (u_out=0.35), and clears CLEANLY (u_out=0.90 <= 0.02)!
        fr_sub_early = int(round((t_min_b + 0.22) * FPS))
        eval_dynamic_props(fr_sub_early, skip_tex=True)
        sub_a_early = float(p_ent["id_val"].outputs[0].default_value) if p_ent.get("id_val") else 0.0
        fr_sub_late = int(round((t_max_b - xd_b * 0.65) * FPS))
        eval_dynamic_props(fr_sub_late, skip_tex=True)
        sub_a_late = float(p_ent["id_val"].outputs[0].default_value) if p_ent.get("id_val") else 0.0
        fr_sub_tail = min(TOTAL_FRAMES, int(round((t_max_b - xd_b * 0.10) * FPS)))
        eval_dynamic_props(fr_sub_tail, skip_tex=True)
        sub_a_tail = 0.0 if (p_ent["root"].hide_render or (p_ent.get("id_obj") and p_ent["id_obj"].hide_render)) else (float(p_ent["id_val"].outputs[0].default_value) if p_ent.get("id_val") else 0.0)

        # Sample karaoke contrast: first word active vs last word still unsung!
        w0_mid = 0.5 * (p_ent["words_meta"][0][1] + p_ent["words_meta"][0][2])
        eval_dynamic_props(int(round(w0_mid * FPS)), skip_tex=True)
        c_first = p_ent["chars"][0]
        c_last  = p_ent["chars"][-1]
        if p_ent["id_dark"]:
            col_a = tuple(c_first["col_node"].outputs[0].default_value)[:3]
            col_u = tuple(c_last["col_node"].outputs[0].default_value)[:3]
            kar_delta = math.sqrt(sum((a - b) ** 2 for a, b in zip(col_a, col_u)))
            ok_kar = (kar_delta >= 0.14)
        else:
            em_a = float(c_first["bsdf"].inputs["Emission Strength"].default_value)
            em_u = float(c_last["bsdf"].inputs["Emission Strength"].default_value)
            kar_delta = em_a - em_u
            ok_kar = (kar_delta >= 0.50)

        # Verify Unison Lockstep Exit (delta <= 20ms AND ZERO subtitle/shadow ghost whenever Romaji scale <= 0.05!)
        _t_rom_first_h, _t_rom_last_h, _t_sub_h = None, None, None
        sub_ghost_hits = 0
        _n_ex_steps = int(round(xd_b * 500)) + 2
        for _ks in range(_n_ex_steps):
            _ts_e = (t_max_b - xd_b) + _ks * 0.002
            if _ts_e >= t_max_b:
                _ts_e = t_max_b - 1e-4
            animate_sculpted_phrase(p_ent, _ts_e, style=sty_b, t_min=t_min_b, t_max=t_max_b, ent_dur=ed_b, exit_dur=xd_b, **cfg_b)
            _any_h = any(ce["obj"].hide_render for ce in p_ent["chars"])
            _all_h = all(ce["obj"].hide_render for ce in p_ent["chars"])
            _sub_h = bool(p_ent.get("id_obj") and p_ent["id_obj"].hide_render)
            _rom_max_sc = max((0.0 if ce["obj"].hide_render else float(ce["obj"].scale.x)) for ce in p_ent["chars"])
            if _rom_max_sc <= 0.05:
                _id_vis = bool(p_ent.get("id_obj") and (not p_ent["id_obj"].hide_render))
                _sh_vis = bool(p_ent.get("sh_obj") and (not p_ent["sh_obj"].hide_render))
                if _id_vis or _sh_vis:
                    sub_ghost_hits += 1
            if _any_h and _t_rom_first_h is None: _t_rom_first_h = _ts_e
            if _all_h and _t_rom_last_h is None: _t_rom_last_h = _ts_e
            if _sub_h and _t_sub_h is None: _t_sub_h = _ts_e
        if _t_rom_first_h is None: _t_rom_first_h = t_max_b
        if _t_rom_last_h is None: _t_rom_last_h = t_max_b
        if _t_sub_h is None: _t_sub_h = t_max_b
        exit_desync_ms = max(abs(_t_rom_last_h - _t_rom_first_h), abs(_t_rom_last_h - _t_sub_h)) * 1000.0

        ok_u = (u_lo >= 0.05 and u_hi <= 0.95)
        ok_v = (v_lo >= 0.20 and v_hi <= 0.90)
        ok_subv = (sub_v_lo >= 0.11)
        ok_h = (h_hold >= 0.095)
        ok_sm = (max_smear <= 4.5 and exit_smear <= 4.5 and ent_smear <= 4.5)
        ok_vang = (max_view_ang <= 22.0)
        ok_ang = (max_ang <= 45.0)
        ok_rib = (rib_hits == 0 and wire_hits == 0)
        ok_bb = (len(bb_ov_max) == 0)
        ok_hold = (full_hold >= 1.00)
        ok_sub3a = (sub_a_early >= 0.45 and sub_a_late >= 0.45 and sub_a_tail <= 0.02 and exit_desync_ms <= 20.0 and sub_ghost_hits == 0)
        ok_uni = (sty_b == 'calm_unison') if lbl == "L03b" else True
        ex_lbl = cfg_b.get("exit_style", "-")
        v_mid_b = 0.5 * (v_lo + v_hi)
        msg = (
            f"[{lbl:5s} read={t_all_set:5.2f}..{t_max_b-xd_b:5.2f}s hold={full_hold:.2f}s "
            f"{sty_b:12s}->{ex_lbl:14s}] "
            f"u[{u_lo:.2f},{u_hi:.2f}] v[{v_lo:.2f},{v_hi:.2f}](m={v_mid_b:.2f}) sub[{sub_v_lo:.2f},{sub_v_hi:.2f}] "
            f"H={h_hold*100:.1f}% sm={max_smear:3.1f}/{exit_smear:3.1f}/{ent_smear:3.1f}px vang={max_view_ang:4.1f}d(<=22) ang={max_ang:4.1f}d/s rib={rib_hits} wire={wire_hits} "
            f"sub3A=({sub_a_early:.2f},{sub_a_late:.2f},{sub_a_tail:.2f},d={exit_desync_ms:.0f}ms,gh={sub_ghost_hits}) kar={kar_delta:.2f}"
        )
        if bb_ov_max:
            msg += " bb_ov=" + str({k: f"{v*100:.0f}%" for k, v in bb_ov_max.items()})
        if bb_far_note:
            msg += " far_bokeh=" + str(bb_far_note)
        if not (ok_u and ok_v and ok_subv and ok_h and ok_sm and ok_vang and ok_ang and ok_rib and ok_bb and ok_hold and ok_sub3a and ok_kar and ok_uni):
            fails = [k for k, ok in (
                ("u", ok_u), ("v", ok_v), ("subv", ok_subv), ("H", ok_h), ("smear", ok_sm), ("vang", ok_vang),
                ("ang", ok_ang), ("rib", ok_rib), ("bb", ok_bb), ("hold", ok_hold), ("sub3A", ok_sub3a), ("karaoke", ok_kar), ("unison", ok_uni),
            ) if not ok]
            msg += f" !!FAIL:{','.join(fails)}!!"
            all_ok = False
        print(msg, flush=True)

    # 5. STRICT 0% PHRASE-TO-PHRASE 2D OVERLAP, ZERO DUAL-SUBTITLE & CLEAN END-OF-ACT SEAM AUDIT (11.00s..22.20s)
    phrase_overlap_hits = []
    dual_sub_frames = []
    end_clean = True
    def _active_phrase_union_2d(p_ent):
        if p_ent["root"].hide_render:
            return None, False
        pts_u = []
        for _ce in p_ent["chars"]:
            if (not _ce["obj"].hide_render) and _ce["obj"].scale.x > 0.01:
                pts_u.extend(_world_verts(_ce["obj"]))
        sub_vis = False
        if p_ent.get("id_obj") and (not p_ent["id_obj"].hide_render):
            sa = p_ent["id_val"].outputs[0].default_value if p_ent.get("id_val") else 1.0
            if sa > 0.02:
                sub_vis = True
                pts_u.extend(_world_verts(p_ent["id_obj"]))
        return _bb2(_proj_uvz(pts_u)), sub_vis

    # Check exact analytical non-overlap on all consecutive pairs + live 2D projection densely across all transition seams & Act end!
    _ov_frames = {TOTAL_FRAMES}
    for _bi in range(len(ACT1_BEATS)):
        _t0_bi, _t1_bi = ACT1_BEATS[_bi][7], ACT1_BEATS[_bi][8]
        if _bi + 1 < len(ACT1_BEATS) and _t1_bi > ACT1_BEATS[_bi + 1][7] + 1e-6:
            phrase_overlap_hits.append((-1, round(_t1_bi, 2), f"time_overlap_{_bi}x{_bi+1}"))
        for _te in (_t0_bi, _t1_bi):
            _fc_e = int(round(_te * FPS))
            for _df in range(-3, 4):
                _fk = _fc_e + _df
                if 0 <= _fk <= TOTAL_FRAMES:
                    _ov_frames.add(_fk)
    for fr_ov in sorted(_ov_frames):
        t_ov = fr_ov / float(FPS)
        eval_dynamic_props(fr_ov, skip_tex=True)
        bpy.context.view_layer.update()
        vis_boxes = []
        vis_subs = []
        for _bo in ACT1_BEATS:
            _eo = _bo[0]
            _ub, _sv = _active_phrase_union_2d(_eo)
            if _ub is not None:
                _lb = _eo["root"].name.replace("Sculpt3D_", "")
                vis_boxes.append((_lb, _ub))
                if _sv:
                    vis_subs.append(_lb)
        if len(vis_subs) >= 2:
            dual_sub_frames.append((fr_ov, round(t_ov, 2), vis_subs))
        for _i1 in range(len(vis_boxes)):
            for _i2 in range(_i1 + 1, len(vis_boxes)):
                _l1, _b1 = vis_boxes[_i1]
                _l2, _b2 = vis_boxes[_i2]
                _ia = _ov_area(_b1, _b2)
                if _ia > 1e-6:
                    phrase_overlap_hits.append((fr_ov, round(t_ov, 2), f"{_l1}x{_l2}"))
        if fr_ov == TOTAL_FRAMES and (len(vis_boxes) > 0 or len(vis_subs) > 0):
            end_clean = False

    print(
        f"[AUDIT_ZERO_OVERLAP] phrase_2d_overlap={len(phrase_overlap_hits)} {phrase_overlap_hits[:3]} | "
        f"dual_sub_frames={len(dual_sub_frames)} {dual_sub_frames[:3]} | end_22.20s_clean={end_clean}",
        flush=True,
    )
    if phrase_overlap_hits or dual_sub_frames or (not end_clean):
        all_ok = False

    # 6. PHYSICAL SHADOW HYGIENE AUDIT (3D text, CamVeil, Streetlights, DawnSkyBounce, Moon/Dawn Sun, Bedroom Petals/Lamp)
    typo_shadow_casters = [o.name for o in typo_col.objects if o.type == 'MESH' and o.visible_shadow]
    st_spots = [o.data for o in bpy.data.objects if o.type == 'LIGHT' and o.name.startswith("StSpot_")]
    min_st_soft = min((ld_s.shadow_soft_size for ld_s in st_spots), default=0.0)
    o_dsb = bpy.data.objects.get("DawnSkyBounce")
    dsb_shadow = bool(o_dsb.data.use_shadow) if (o_dsb and o_dsb.type == 'LIGHT') else True
    o_fp_chk = bpy.data.objects.get("MVFloorPetals")
    o_shd_chk = bpy.data.objects.get("MVBedLampShade")
    ok_sh = (
        len(typo_shadow_casters) == 0
        and (not veil_quad.visible_shadow)
        and min_st_soft >= 0.40
        and (not dsb_shadow)
        and math.degrees(ld_moon.angle) >= 8.0
        and math.degrees(ld_dsun.angle) >= 9.0
        and (o_fp_chk is not None and o_fp_chk.visible_shadow)
        and (o_shd_chk is not None and (not o_shd_chk.visible_shadow))
    )
    print(
        f"[AUDIT_SHADOWS] typo_sh={len(typo_shadow_casters)} veil_sh={veil_quad.visible_shadow} "
        f"st_soft={min_st_soft:.2f}m dsb_sh={dsb_shadow} "
        f"moon_ang={math.degrees(ld_moon.angle):.1f}d dsun_ang={math.degrees(ld_dsun.angle):.1f}d "
        f"petals_sh={bool(o_fp_chk and o_fp_chk.visible_shadow)} shade_sh={bool(o_shd_chk and o_shd_chk.visible_shadow)} "
        f"-> {'PASS' if ok_sh else 'FAIL'}",
        flush=True,
    )
    if not ok_sh:
        all_ok = False

    # 7. STRICT 0% 3D BVH CLIPPING AUDIT (CITY HEROES vs ALL CLUTTER, NEON vs WIRES/WALLS, ROOFTOP & BEDROOM PROPS!)
    from mathutils.bvhtree import BVHTree
    for _o_v in bpy.data.objects:
        _o_v.hide_viewport = False
    bpy.context.view_layer.update()
    _dg_clip = bpy.context.evaluated_depsgraph_get()

    def _collect_m(rt):
        res = []
        if not rt:
            return res
        def _r(o):
            if o.type == 'MESH' and o.data and len(o.data.polygons) > 0:
                res.append(o)
            for ch in o.children:
                _r(ch)
        _r(rt)
        return res

    def _bvh_of(objs):
        bm_c = bmesh.new()
        wpts = []
        for o in objs:
            eo = o.evaluated_get(_dg_clip)
            me = eo.to_mesh()
            if not me or len(me.polygons) == 0:
                if me: eo.to_mesh_clear()
                continue
            mw = eo.matrix_world
            vm = []
            for v in me.vertices:
                w = mw @ v.co
                wpts.append(w)
                vm.append(bm_c.verts.new(w))
            bm_c.verts.ensure_lookup_table()
            for p in me.polygons:
                try:
                    bm_c.faces.new([vm[vi] for vi in p.vertices])
                except ValueError:
                    pass
            eo.to_mesh_clear()
        bmesh.ops.triangulate(bm_c, faces=bm_c.faces)
        bvh = BVHTree.FromBMesh(bm_c)
        bm_c.free()
        if wpts:
            mn = Vector((min(p.x for p in wpts), min(p.y for p in wpts), min(p.z for p in wpts)))
            mx = Vector((max(p.x for p in wpts), max(p.y for p in wpts), max(p.z for p in wpts)))
        else:
            mn = mx = Vector((0.0, 0.0, 0.0))
        return bvh, mn, mx

    def _gap3(mn1, mx1, mn2, mx2):
        return (
            max(0.0, max(mn1.x - mx2.x, mn2.x - mx1.x)),
            max(0.0, max(mn1.y - mx2.y, mn2.y - mx1.y)),
            max(0.0, max(mn1.z - mx2.z, mn2.z - mx1.z)),
        )

    city_hero_hits = []
    city_corner_hits = []
    city_clutter_hits = []
    roof_clip_hits = []
    apt_clip_hits = []

    _hero_nms = ("BBCanyonShibuyaL_Root", "BBCanyonShinjukuR_Root", "BBCanyonCrown_Root", "TkyMVKanjiBanner_Root", "TkyMVCalendarFacade_Root")
    _hero_data = {nm: _bvh_of(_collect_m(bpy.data.objects.get(nm))) for nm in _hero_nms if bpy.data.objects.get(nm)}
    _neon_data = {ch.name: _bvh_of(_collect_m(ch)) for ch in city_root.children if ch.name.startswith("TkyNeonSign_")}
    _ac_data   = {ch.name: _bvh_of(_collect_m(ch)) for ch in city_root.children if ch.name == "MasterCanyonAC" or ch.name.startswith("CanyonAC_")}
    _lamp_data = {ch.name: _bvh_of(_collect_m(ch)) for ch in city_root.children if ch.name == "MasterStreetLamp" or ch.name.startswith("StLamp_")}
    _rib_data  = {ch.name: _bvh_of(_collect_m(ch)) for ch in city_root.children if ch.name.startswith("TkyMVRibbon_")}
    _wire_bvh  = _bvh_of(_collect_m(bpy.data.objects.get("TkyPowerLines")))
    _pole_bvh  = _bvh_of(_collect_m(bpy.data.objects.get("TkyUtilPoles")))
    _ins_bvh   = _bvh_of(_collect_m(bpy.data.objects.get("TkyInsulators")))
    _bldg_bvh  = _bvh_of([bpy.data.objects[n] for n in ("TkyConcreteA", "TkyConcreteB", "TkyGlass", "TkyMullions") if n in bpy.data.objects])

    for _hnm, (_hb, _hmn, _hmx) in _hero_data.items():
        _hs = -1 if (_hmn.x + _hmx.x) < 0 else 1
        for _cnm, (_cb, _cmn, _cmx) in list(_neon_data.items()) + list(_ac_data.items()) + list(_lamp_data.items()) + list(_rib_data.items()):
            if _hb.overlap(_cb):
                city_hero_hits.append(f"{_hnm.replace('_Root','')}x{_cnm.replace('_Root','')}")
            elif _cnm.startswith(("TkyNeonSign_", "CanyonAC_", "MasterCanyonAC")):
                _cs = -1 if (_cmn.x + _cmx.x) < 0 else 1
                if _cs == _hs:
                    _, _gy, _gz = _gap3(_hmn, _hmx, _cmn, _cmx)
                    if _gy < 1.25 and _gz < 0.30:
                        city_corner_hits.append(f"{_hnm.replace('_Root','')}~{_cnm.replace('_Root','')}(gy={_gy:.2f},gz={_gz:.2f})")
        for _mnm, (_mb, _, _) in (("TkyPowerLines", _wire_bvh), ("TkyUtilPoles", _pole_bvh), ("TkyInsulators", _ins_bvh)):
            if _hb.overlap(_mb):
                city_hero_hits.append(f"{_hnm.replace('_Root','')}x{_mnm}")

    for _nnm, (_nb, _, _) in _neon_data.items():
        if _nb.overlap(_wire_bvh[0]):
            city_clutter_hits.append(f"{_nnm.replace('_Root','')}xWire")
        if _nb.overlap(_bldg_bvh[0]):
            city_clutter_hits.append(f"{_nnm.replace('_Root','')}xBldg")
        for _anm, (_ab, _, _) in _ac_data.items():
            if _nb.overlap(_ab):
                city_clutter_hits.append(f"{_nnm.replace('_Root','')}x{_anm}")
    for _anm, (_ab, _, _) in _ac_data.items():
        if _ab.overlap(_bldg_bvh[0]):
            city_clutter_hits.append(f"{_anm}xBldg")
        if _ab.overlap(_wire_bvh[0]):
            city_clutter_hits.append(f"{_anm}xWire")

    # Rooftop 3D prop clipping & AC deck-grounding audit
    _r_objs = {nm: _bvh_of(_collect_m(bpy.data.objects.get(nm))) for nm in (
        "RoofAC_0", "RoofAC_1", "RoofAC_2", "RoofVentCurb", "RoofVentHood",
        "RoofBulkhead", "RoofHVACDuctL", "RoofHVACDuctR", "RoofCableTrayL", "RoofCableTrayR"
    ) if bpy.data.objects.get(nm)}
    for _rac in ("RoofAC_0", "RoofAC_1", "RoofAC_2"):
        if _rac in _r_objs:
            if _r_objs[_rac][1].z < ROOF_Z_OFFSET - 0.865:
                roof_clip_hits.append(f"{_rac}_sunk(z={_r_objs[_rac][1].z:.2f})")
            for _rob in ("RoofVentCurb", "RoofVentHood", "RoofBulkhead", "RoofHVACDuctL", "RoofHVACDuctR"):
                if _rob in _r_objs and _r_objs[_rac][0].overlap(_r_objs[_rob][0]):
                    roof_clip_hits.append(f"{_rac}x{_rob}")
    if "RoofCableTrayL" in _r_objs and "RoofCableTrayR" in _r_objs:
        if _r_objs["RoofCableTrayL"][0].overlap(_r_objs["RoofCableTrayR"][0]):
            roof_clip_hits.append("RoofCableTrayLxR")

    # Bedroom 3D prop clipping audit (TV credenza props, bed pillows, balcony sheer/outer curtains)
    _a_pairs = [
        ("CabBoombox", "MVAptModernTV_Root"),
        ("CabCeramicVase", "MVAptModernTV_Root"),
        ("CabBoombox", "CabVintageCam"),
        ("MVBedPillow_0", "RealPillows"),
        ("MVBedPillow_1", "RealPillows"),
        ("SheerCurtainL", "WinSill"), ("SheerCurtainL", "WinBot"), ("SheerCurtainL", "WinHead"), ("SheerCurtainL", "CurtainL"),
        ("SheerCurtainR", "WinSill"), ("SheerCurtainR", "WinBot"), ("SheerCurtainR", "WinHead"), ("SheerCurtainR", "CurtainR"),
    ]
    _a_cache = {}
    for _a1, _a2 in _a_pairs:
        for _ak in (_a1, _a2):
            if _ak not in _a_cache and bpy.data.objects.get(_ak):
                _a_cache[_ak] = _bvh_of(_collect_m(bpy.data.objects.get(_ak)))
        if _a1 in _a_cache and _a2 in _a_cache and _a_cache[_a1][0].overlap(_a_cache[_a2][0]):
            apt_clip_hits.append(f"{_a1}x{_a2}")

    ok_clip = (not city_hero_hits) and (not city_corner_hits) and (not city_clutter_hits) and (not roof_clip_hits) and (not apt_clip_hits)
    print(
        f"[AUDIT_3D_CLIPPING] city_hero={len(city_hero_hits)} {city_hero_hits[:4]} | "
        f"city_corner={len(city_corner_hits)} {city_corner_hits[:4]} | "
        f"city_clutter={len(city_clutter_hits)} {city_clutter_hits[:4]} | "
        f"roof={len(roof_clip_hits)} {roof_clip_hits[:4]} | "
        f"apt={len(apt_clip_hits)} {apt_clip_hits[:4]} -> {'PASS' if ok_clip else 'FAIL'}",
        flush=True,
    )
    if not ok_clip:
        all_ok = False
    print(f"=== ACT I PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)

elif MODE in ("stills", "hero"):
    gallery = [
        ( 0.45, "01_00.45s_macbook_soft_lamp_on.png"),
        ( 2.85, "02_02.85s_youtube_settled_spinner.png"),
        ( 3.50, "03_03.50s_portal_room_ceiling.png"),
        ( 6.85, "04_06.85s_room_bed_calendar.png"),
        ( 8.00, "05_08.00s_room_sayonara_phone.png"),
        (10.95, "06_10.95s_balcony_curtain_exit.png"),
        (13.00, "07_13.00s_L01_kimi_ni_shika_mienai.png"),
        (14.90, "08_14.90s_L02a_nanika_wo_mitsumeru.png"),
        (16.65, "09_16.65s_L02b_kimi_ga_kirai_da.png"),
        (17.70, "10_17.70s_skybridge_ascent.png"),
        (19.20, "11_19.20s_L03a_dawn_rooftop_corona.png"),
        (21.25, "12_21.25s_L03b_koi_suru_you_na.png"),
    ]
    if ONLY_SET is None and not SKIP_EXISTING:
        for fn in os.listdir(STILL_V5):
            if fn.endswith((".png", ".jpg")):
                try: os.remove(os.path.join(STILL_V5, fn))
                except OSError: pass
    t0 = time.time()
    rendered_n = 0
    for ts_s, fname in gallery:
        prefix = fname.split("_")[0]
        if ONLY_SET is not None and prefix not in ONLY_SET:
            continue
        out_fn = fname[:-4] + OUT_EXT if fname.endswith(".png") else fname
        out_p = os.path.join(STILL_V5, out_fn)
        if SKIP_EXISTING and is_valid_png_file(out_p, min_bytes=512 if OUT_EXT == ".jpg" else 2048):
            continue
        fr = int(round(ts_s * FPS))
        eval_dynamic_props(fr)
        scene.render.filepath = out_p
        bpy.ops.render.render(write_still=True)
        rendered_n += 1
        print(f"V26_HERO t={ts_s:5.2f}s -> {out_fn} ({time.time()-t0:.1f}s elapsed)", flush=True)
    normalize_monotonic_mtimes(STILL_V5)
    print(f"V26_HERO_DONE ({rendered_n}) in {time.time()-t0:.1f}s", flush=True)

elif MODE == "seq":
    is_chunk = (FRAME_START is not None) or (FRAME_END is not None)
    if ONLY_SET is None and (not is_chunk) and (not SKIP_EXISTING):
        for fn in os.listdir(SEQ_V5):
            if fn.endswith((".png", ".jpg")):
                try: os.remove(os.path.join(SEQ_V5, fn))
                except OSError: pass
    step_uniform = max(1, int(round(FPS / SEQ_FPS)))
    f_lo = max(0, FRAME_START) if FRAME_START is not None else 0
    f_hi = min(TOTAL_FRAMES - 1, FRAME_END) if FRAME_END is not None else (TOTAL_FRAMES - 1)
    frames = list(range(f_lo, f_hi + 1, step_uniform))
    t0 = time.time()
    rendered_n = 0
    skipped_n = 0
    print(f"[ACT1_SEQ] Uniform {SEQ_FPS} FPS (step={step_uniform}/{FPS}f, range={f_lo}..{f_hi}, ext={OUT_EXT}), total={len(frames)} frames, out={SEQ_V5}", flush=True)
    for idx_s, fr in enumerate(frames):
        prefix = f"{fr + 1:03d}"
        if ONLY_SET is not None and prefix not in ONLY_SET:
            continue
        ts_s = fr / float(FPS)
        fname = f"{prefix}_{ts_s:05.2f}s_f{fr:03d}{OUT_EXT}"
        out_p = os.path.join(SEQ_V5, fname)
        if SKIP_EXISTING and is_valid_png_file(out_p, min_bytes=512 if OUT_EXT == ".jpg" else 2048):
            skipped_n += 1
            continue
        eval_dynamic_props(fr)
        scene.render.filepath = out_p
        bpy.ops.render.render(write_still=True)
        rendered_n += 1
        if rendered_n % 10 == 0:
            purge_unused_images()
        if rendered_n % 5 == 0 or idx_s == len(frames) - 1:
            el = time.time() - t0
            print(f"[ACT1_SEQ] rendered={rendered_n} skipped={skipped_n} total={len(frames)} ({prefix} {ts_s:.2f}s) | {el:.1f}s elapsed", flush=True)
    if not is_chunk:
        normalize_monotonic_mtimes(SEQ_V5)
    print(f"ACT1_SEQ_DONE rendered={rendered_n} skipped={skipped_n} in {(time.time()-t0)/60:.2f}m", flush=True)
