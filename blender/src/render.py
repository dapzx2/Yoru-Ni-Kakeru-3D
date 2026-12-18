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
    eval_keyed_spline, build_multicut_camera, eval_multicut_camera,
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
    FPS = 60 if QUALITY == "colab_final" else (30 if QUALITY == "colab_preview" else 24)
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
    transparent_max_bounces=6, volume_bounces=0, sample_clamp_indirect=8.0, shutter_default=0.42,
)
RES_X, RES_Y = RCFG["res_x"], RCFG["res_y"]
SAMPLES = RCFG["samples"]
ALLOW_MB = RCFG["allow_motion_blur"]

scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Punchy'
scene.view_settings.exposure = 0.15

# Subtle Cinema Halation / Fog Glow (Blender 4.5.9 LTS safe)
scene.use_nodes = True
cnt = scene.node_tree
cnt.nodes.clear()
c_rl = cnt.nodes.new("CompositorNodeRLayers")
c_gl = cnt.nodes.new("CompositorNodeGlare")
apply_glare_safe(c_gl, threshold=1.50, size=7, mix=-0.54)
c_out = cnt.nodes.new("CompositorNodeComposite")
cnt.links.new(c_rl.outputs["Image"], c_gl.inputs["Image"])
cnt.links.new(c_gl.outputs["Image"], c_out.inputs["Image"])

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
ld_moon.energy = 2.4; ld_moon.color = (0.64, 0.76, 1.0); ld_moon.angle = math.radians(9.0)
L_WORLD_MOON = bpy.data.objects.new("WorldMoonSun", ld_moon)
L_WORLD_MOON.rotation_euler = Vector((0.52, 0.42, -0.74)).normalized().to_track_quat('-Z', 'Y').to_euler()
link_obj(L_WORLD_MOON, col)

ld_dsun = bpy.data.lights.new("WorldDawnSun", type='SUN')
ld_dsun.energy = 3.8; ld_dsun.color = (1.0, 0.78, 0.58); ld_dsun.angle = math.radians(10.0)
L_WORLD_DAWN_SUN = bpy.data.objects.new("WorldDawnSun", ld_dsun)
L_WORLD_DAWN_SUN.rotation_euler = Vector((0.55, 0.35, -0.76)).normalized().to_track_quat('-Z', 'Y').to_euler()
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
# BUILD ALL 4 HYPER-REALISTIC ZONES
# ---------------------------------------------------------------------------
# ZONE 0 (Y = 0): REAL 92K-VERTEX MACBOOK PRO 3D MODEL (MIT GLB) + REFLECTIVE OLED GLASS + SMOOTH 3-STAGE YOUTUBE CLICK!
yt_stage = bpy.data.objects.new("Zone0_YTStage_Root", None)
link_obj(yt_stage, col)
studio_info = build_youtube_intro_studio(col, CC0_DIR, yt_stage, yt_w=5.38, yt_h=3.455, tex_assets_dir=TEX_DIR)
laptop_root = studio_info["laptop_root"]
screen_anchor = studio_info["screen_anchor"]
YT_W = studio_info["screen_w"]
YT_H = studio_info["screen_h"]

yt_win = build_oled_frame(
    "YTIntro", col, w=YT_W, h=YT_H, depth=0.012, radius=0.04, bezel_pad=0.0,
    image_path=os.path.join(TEX_DIR, "yt_base_hd.png"),
    emission_strength=1.12, physical_glass=True, skip_bezel=True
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

# ZONE 1 (Y = 9..26, width=7.4 -> WallL=-3.55): V13 OFFICIAL MV STYLIZED 1K BEDROOM + GROUNDED 65" OLED TV!
apt_root = build_hyperreal_apartment(col, CC0_DIR, tex_assets_dir=TEX_DIR, y_start=9.0, length=17.0, width=7.4, height=3.85)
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

# ZONE 2 (Y = 29..96): Tokyo Night Canyon + 3 COLLISION-FREE PHYSICAL SHIBUYA LED BILLBOARDS!
# STRICT ZERO-PENETRATION & MAX 1 BILLBOARD PER SHOT RULE!
city_root = build_hyperreal_tokyo_canyon(col, CC0_DIR, tex_assets_dir=TEX_DIR, y_start=29.0, y_end=96.0)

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

# ZONE 3 (Y = 92..135): Sakura Dawn Rooftop + 2 PERMANENT PASTEL-HARMONIZED NEIGHBOR-TOWER MV BILLBOARDS (LEFT & RIGHT)!
sky_root = build_hyperreal_dawn_rooftop(col, CC0_DIR, tex_assets_dir=TEX_DIR, y_center=100.0)
mat_dawn_nb = make_pbr_mat("BBRoofNeighborMat", (0.68, 0.58, 0.68, 1.0), metallic=0.06, roughness=0.84, coat=0.0,
                           emission=(0.82, 0.64, 0.72, 1.0), emission_str=0.32)

bb_roof_left_grp = bpy.data.objects.new("BBRoofLeftGroup", None)
link_obj(bb_roof_left_grp, col); bb_roof_left_grp.parent = sky_root
bb_roof_left = build_architectural_billboard(
    "BBRoofNeighborTowerL", col, w=5.8, h=3.26,
    image_path=os.path.join(MV_CLIPS_DIR, "roof_2", "f_0001.jpg"),
    truss_style='rooftop_tower', leg_height=3.4, emission_strength=0.95,
    spill_color=(1.0, 0.70, 0.78), spill_energy=68.0, parent=bb_roof_left_grp, palette='dawn'
)
bb_roof_left["root"].location = (-10.80, 124.5, 2.75)
bb_roof_left["root"].rotation_euler = (0.0, 0.0, math.radians(26.0))
bm_nb = bmesh.new(); bmesh.ops.create_cube(bm_nb, size=1.0)
for v in bm_nb.verts: v.co.x *= 7.2; v.co.y *= 5.6; v.co.z *= 12.0
m_nb = bpy.data.meshes.new("BBRoofNeighborM"); bm_nb.to_mesh(m_nb); bm_nb.free()
o_nb = bpy.data.objects.new("BBRoofNeighborBldg", m_nb)
o_nb.location = (-11.15, 125.9, -8.35)
o_nb.rotation_euler = (0.0, 0.0, math.radians(26.0))
o_nb.data.materials.append(mat_dawn_nb)
link_obj(o_nb, col); o_nb.parent = bb_roof_left_grp

# Second Permanent Dawn Rooftop Tower LED Screen on FAR RIGHT (100% clear of still 10's right border & showcased cleanly on "koi suru"!)
bb_roof_right_grp = bpy.data.objects.new("BBRoofRightGroup", None)
link_obj(bb_roof_right_grp, col); bb_roof_right_grp.parent = sky_root
bb_roof_right = build_architectural_billboard(
    "BBRoofNeighborTowerR", col, w=5.6, h=3.15,
    image_path=os.path.join(MV_CLIPS_DIR, "roof_4", "f_0001.jpg"),
    truss_style='rooftop_tower', leg_height=4.3, emission_strength=0.96,
    spill_color=(1.0, 0.74, 0.78), spill_energy=68.0, parent=bb_roof_right_grp, palette='dawn'
)
bb_roof_right["root"].location = (21.50, 123.5, 4.55)
bb_roof_right["root"].rotation_euler = (0.0, 0.0, math.radians(-34.0))
bm_nbr = bmesh.new(); bmesh.ops.create_cube(bm_nbr, size=1.0)
for v in bm_nbr.verts: v.co.x *= 7.0; v.co.y *= 5.4; v.co.z *= 13.0
m_nbr = bpy.data.meshes.new("BBRoofNeighborRM"); bm_nbr.to_mesh(m_nbr); bm_nbr.free()
o_nbr = bpy.data.objects.new("BBRoofNeighborBldgR", m_nbr)
o_nbr.location = (22.20, 124.7, -7.85)
o_nbr.rotation_euler = (0.0, 0.0, math.radians(-34.0))
o_nbr.data.materials.append(mat_dawn_nb)
link_obj(o_nbr, col); o_nbr.parent = bb_roof_right_grp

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
    front_lit=(0.20, 0.005, 0.044, 1.0), front_dim=(0.48, 0.26, 0.38, 1.0),
    side_metal_col=(0.98, 0.86, 0.90, 1.0), side_rough=0.22, side_metallic=0.92,
    tracking=1.06, word_space=0.70, id_dark=True, lit_emit_cap=0.06,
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
    front_lit=(0.008, 0.052, 0.175, 1.0), front_dim=(0.30, 0.34, 0.54, 1.0),
    side_metal_col=(0.96, 0.97, 1.0, 1.0), side_rough=0.22, side_metallic=0.95,
    tracking=1.07, word_space=0.70, id_dark=True, lit_emit_cap=0.05, italic_shear=0.16,
    center_sub_to_bbox=True, cast_world_shadow=False
)

# ---------------------------------------------------------------------------
# V21 3D FOREGROUND-PARALLAX CRANE ARC CAMERA (3 WORLD-JUMP SHOTS, ONLY 2 HARD CUTS!)
# - Shot 0 (0.00..3.60s): Locked MacBook Pro YouTube Content Warning opening.
# - Shot 1 (3.60..17.46s): Unbroken 3D spatial crane through Japanese 1K Apartment (grazing TV credenza,
#   bed foot, "さよなら" Phone, White Cosmos Vase & billowing balcony curtains) -> Tokyo Night Canyon
#   controlled crane arcs across L01, L02a, and relaxed 0.64s jib descent into low-angle L02b!
# - Shot 2 (17.46..22.20s): Unbroken Sakura Dawn Rooftop crane sweep (grazing water tank & bulkhead)
#   locking exact 0.0000m Opsi A shared seam + velocity tangent with Act II at 22.20s!
# ---------------------------------------------------------------------------
T_CUT_ROOM_SPEC = 3.60
T_CUT_ROOF_SPEC = 17.46
Z0_POS_KEYS = [
    (0.00, ( 2.55, -11.15,  3.00), 'silk'),
    (0.90, ( 1.38,  -9.50,  2.48), 'arrive'),
    (1.92, ( _btn_world.x - 0.16, -5.20, _btn_world.z + 1.74), 'flow'),
    (2.22, ( _btn_world.x - 0.20, -5.32, _btn_world.z + 1.78), 'whip_in'),
    (2.74, ( _scr_world.x - 0.34, -6.58, _scr_world.z + 2.22), 'flow'),
    (3.18, ( _scr_world.x - 0.26, -5.85, _scr_world.z + 1.98), 'silk'),
    (T_CUT_ROOM_SPEC, ( _scr_world.x - 0.08, -2.15, _scr_world.z + 0.72), 'lin'),
]
Z0_LOOK_KEYS = [
    (0.00, ( 0.00, -1.75, -0.45), 'silk'),
    (0.90, ( 0.00, -1.28, -0.32), 'arrive'),
    (1.92, ( _btn_world.x, _btn_world.y, _btn_world.z), 'flow'),
    (2.22, ( _btn_world.x, _btn_world.y, _btn_world.z), 'whip_in'),
    (2.74, ( _scr_world.x, _scr_world.y, _scr_world.z), 'flow'),
    (3.26, ( _scr_world.x, _scr_world.y, _scr_world.z), 'whip_out'),
    (T_CUT_ROOM_SPEC, ( _scr_world.x, _scr_world.y, _scr_world.z), 'lin'),
]
Z0_ROLL_KEYS = [
    (0.00, -2.0, 'silk'),
    (0.90,  0.0, 'flow'),
    (T_CUT_ROOM_SPEC, 0.0, 'lin'),
]
Z0_LENS_KEYS = [
    (0.00, 34.0, 'silk'),
    (0.90, 36.5, 'arrive'),
    (1.92, 52.0, 'flow'),
    (2.22, 52.0, 'whip_in'),
    (2.74, 38.0, 'flow'),
    (3.26, 39.0, 'whip_out'),
    (T_CUT_ROOM_SPEC, 54.0, 'lin'),
]

# SHOT 1 (3.60..17.46s): Continuous Bedroom Parallax Crane -> Open Balcony Curtain Exit -> Tokyo Canyon Arcs
Z12_POS_KEYS = [
    # Bedroom foreground-parallax crane (all waypoints strictly inside room & >=0.45m clear of all props!)
    ( 3.60, (-1.35, 11.35, -0.18), 'arrive'),  # Low graze past TV credenza edge toward 65" OLED & balcony glow
    ( 5.10, (-1.45, 13.85, -0.06), 'flow'),    # Wide 1K depth parallax sweep
    ( 6.85, (-0.75, 16.55,  0.48), 'flow'),    # Crane rise past bed foot -> glowing lamp, MV Calendar & clock
    ( 8.65, (-1.08, 19.15, -0.34), 'flow'),    # Intimate low crane dip past coffee table -> "さよなら" Phone
    ( 9.95, (-0.38, 21.15, -0.08), 'flow'),    # Sweep right-and-up past White Cosmos Vase & lounge chair
    (10.95, ( 0.02, 23.85,  0.66), 'flow'),    # Center through billowing sheer balcony curtains & mint butterflies
    (11.55, (-0.25, 27.60,  1.32), 'flow'),    # Emerge cleanly out into Tokyo Night Canyon!
    # Arc 1: Left-flank Canyon Crane for L01 ("Kimi ni shika / mienai")
    (11.95, (-1.45, 30.90,  1.68), 'flow'),
    (12.60, (-2.10, 34.20,  1.95), 'flow'),    # Calm parallax drift during L01 hold (~5.0 m/s)
    (13.68, (-1.85, 38.60,  2.20), 'flow'),    # L01 exits -> diagonal cross-canyon climb
    # Arc 2: Right-upper Canyon Crane for L02a ("Nanika wo / mitsumeru")
    (14.32, ( 2.00, 44.80,  2.90), 'flow'),
    (14.90, ( 2.25, 47.40,  2.82), 'flow'),    # Calm elevated right drift during L02a hold (~4.5 m/s)
    (15.48, ( 1.80, 49.90,  2.55), 'flow'),    # L02a clears -> relaxed 0.64s jib descent (dX=-3.10, dZ=-1.95m!)
    # Arc 3: Low-angle Canyon Hero Crane for L02b ("kimi ga kirai da")
    (16.12, (-1.30, 55.60,  0.60), 'flow'),
    (16.65, (-1.55, 58.10,  0.48), 'flow'),    # Poised low-angle hero drift during L02b hold (~4.7 m/s)
    (17.20, (-1.20, 60.80,  0.85), 'flow'),
    (T_CUT_ROOF_SPEC, (-0.90, 62.60, 1.25), 'flow'),
]
Z12_LOOK_KEYS = [
    ( 3.60, (-1.75, 17.60, -0.02), 'arrive'),
    ( 5.10, (-0.60, 17.80, -0.05), 'flow'),
    ( 6.85, ( 2.15, 18.25, -0.25), 'flow'),
    ( 8.65, ( 0.05, 20.68, -1.16), 'flow'),
    ( 9.95, ( 0.85, 23.60,  0.18), 'flow'),
    (10.95, ( 0.00, 34.50,  1.65), 'flow'),
    (11.55, (-0.15, 42.00,  2.10), 'flow'),
    (11.95, ( 0.45, 46.50,  2.40), 'flow'),
    (12.60, ( 0.75, 50.50,  2.65), 'flow'),
    (13.68, ( 0.90, 55.20,  2.85), 'flow'),
    (14.32, (-0.95, 60.80,  3.30), 'flow'),
    (14.90, (-1.15, 63.60,  3.28), 'flow'),
    (15.48, (-0.80, 66.20,  3.15), 'flow'),
    (16.12, ( 0.90, 72.50,  3.65), 'flow'),
    (16.65, ( 0.80, 75.00,  3.95), 'flow'),
    (17.20, ( 0.55, 77.80,  4.50), 'flow'),
    (T_CUT_ROOF_SPEC, ( 0.40, 79.60, 4.90), 'flow'),
]
Z12_ROLL_KEYS = [
    ( 3.60,  0.0, 'flow'),
    (11.55,  0.0, 'flow'),
    (11.95, -1.5, 'flow'),
    (12.60, -1.8, 'flow'),
    (13.68, -1.2, 'flow'),
    (14.32,  2.2, 'flow'),
    (14.90,  2.4, 'flow'),
    (15.48,  1.6, 'flow'),
    (16.12, -2.6, 'flow'),
    (16.65, -2.8, 'flow'),
    (17.20, -1.8, 'flow'),
    (T_CUT_ROOF_SPEC, -1.0, 'flow'),
]
Z12_LENS_KEYS = [
    ( 3.60, 26.0, 'arrive'),
    ( 5.10, 28.0, 'flow'),
    ( 6.85, 32.0, 'flow'),
    ( 8.65, 34.0, 'flow'),
    ( 9.95, 30.0, 'flow'),
    (10.95, 26.0, 'flow'),
    (11.95, 26.0, 'flow'),
    (12.60, 27.0, 'flow'),
    (13.68, 28.0, 'flow'),
    (14.32, 32.0, 'flow'),
    (14.90, 33.0, 'flow'),
    (15.48, 31.0, 'flow'),
    (16.12, 29.0, 'flow'),
    (16.65, 30.0, 'flow'),
    (T_CUT_ROOF_SPEC, 28.0, 'flow'),
]

# SHOT 2 (17.46..22.20s): Unbroken Sakura Dawn Rooftop Crane Sweep -> Exact Opsi A Seam with Act II @ 22.20s!
# Shared pre-seam ghost anchor (21.70s) & exact 22.20s anchor mirrored 1:1 in render_act2.py -> 0.0000m seamless handoff!
ACT1_SEAM_PRE_POS  = ( 2.55, 100.10, 3.08)
ACT1_SEAM_PRE_LOOK = ( 4.35, 115.80, 5.20)
ACT1_SEAM_END_POS  = ( 3.15, 100.00, 3.08)
ACT1_SEAM_END_LOOK = ( 4.80, 115.60, 5.15)
Z3_POS_KEYS = [
    (T_CUT_ROOF_SPEC, (-4.85, 100.80, 1.25), 'arrive'),  # Low left deck grazing RoofWaterTank & railing parallax
    (18.30, (-3.20, 100.55, 1.90), 'flow'),              # Rising crane sweep for L03a ("Mitorete iru ka no / you na,")
    (19.65, (-0.75, 100.30, 2.60), 'flow'),              # Floating poetic arc above dawn fence
    (20.55, ( 1.20, 100.20, 2.95), 'flow'),              # Clearing RoofBulkhead into L03b ("koi suru you na")
    (21.70, ACT1_SEAM_PRE_POS, 'flow'),                  # Shared pre-seam ghost anchor with Act II
    (22.20, ACT1_SEAM_END_POS, 'flow'),                  # Exact 0.0000m Opsi A seam with Act II
]
Z3_LOOK_KEYS = [
    (T_CUT_ROOF_SPEC, (-3.20, 116.50, 3.55), 'arrive'),
    (18.30, (-1.90, 116.20, 3.85), 'flow'),
    (19.65, ( 0.40, 116.00, 4.30), 'flow'),
    (20.55, ( 2.80, 115.90, 4.85), 'flow'),
    (21.70, ACT1_SEAM_PRE_LOOK, 'flow'),
    (22.20, ACT1_SEAM_END_LOOK, 'flow'),
]
Z3_ROLL_KEYS = [
    (T_CUT_ROOF_SPEC, 0.0, 'flow'),
    (22.20, 0.0, 'flow'),
]
Z3_LENS_KEYS = [
    (T_CUT_ROOF_SPEC, 26.0, 'arrive'),
    (19.65, 27.0, 'flow'),
    (20.55, 28.0, 'flow'),
    (21.70, 28.0, 'flow'),
    (22.20, 28.0, 'flow'),
]

ACT1_SHOTS_SPEC = [
    # SHOT 0 (0.00..3.60s): MacBook Pro Opening (LOCKED!)
    {
        "name": "S0_MacBook", "zone": "yt", "t_end": T_CUT_ROOM_SPEC, "fstop": 4.4,
        "pos_keys": Z0_POS_KEYS, "look_keys": Z0_LOOK_KEYS,
        "roll_keys": Z0_ROLL_KEYS, "lens_keys": Z0_LENS_KEYS,
    },
    # SHOT 1 (3.60..17.46s): Unbroken Bedroom Foreground-Parallax Crane -> Balcony Exit -> Tokyo Canyon Arcs
    {
        "name": "S1_RoomCity", "zone": "room_city", "t_end": T_CUT_ROOF_SPEC, "fstop": 3.4,
        "pos_keys": Z12_POS_KEYS, "look_keys": Z12_LOOK_KEYS,
        "roll_keys": Z12_ROLL_KEYS, "lens_keys": Z12_LENS_KEYS, "breath": 0.0,
    },
    # SHOT 2 (17.46..22.20s): Unbroken Sakura Dawn Rooftop Crane -> Seamless 0.0000m Opsi A Seam to Act II!
    {
        "name": "S2_DawnRoof", "zone": "roof", "t_end": 22.20, "fstop": 5.2,
        "pos_keys": Z3_POS_KEYS, "look_keys": Z3_LOOK_KEYS,
        "roll_keys": Z3_ROLL_KEYS, "lens_keys": Z3_LENS_KEYS, "breath": 0.0,
    },
]

# Pre-resolve shots first so world-anchored 3D lyrics place precisely along each crane arc's mid-hold ray!
from world import resolve_multicut_shots
_RESOLVED_SHOTS = resolve_multicut_shots(ACT1_SHOTS_SPEC, fps=FPS, t_start=0.0, total_frames=TOTAL_FRAMES)
_SHOTS_BY_NAME  = {s["name"]: s for s in _RESOLVED_SHOTS}
CUT_ROOM_FR = _SHOTS_BY_NAME["S0_MacBook"]["fr_end"]
T_CUT_ROOM  = CUT_ROOM_FR / float(FPS)
T_POST_ROOM = (CUT_ROOM_FR + 1) / float(FPS)
CUT_ROOF_FR = _SHOTS_BY_NAME["S1_RoomCity"]["fr_end"]
T_CUT_ROOF  = CUT_ROOF_FR / float(FPS)
T_POST_ROOF = (CUT_ROOF_FR + 1) / float(FPS)

def eval_act1_camera(t_sec, fr_int=None):
    pos, look, roll, lens, _ = eval_multicut_camera(
        _RESOLVED_SHOTS, t_sec=t_sec, fr_int=fr_int, fps=FPS, t_start=0.0
    )
    return pos, look, roll, lens

# ---------------------------------------------------------------------------
# RAY-CALIBRATED WORLD-ANCHORED 3D LYRIC PLACEMENT (WHOLE READABLE CLAUSES IN 3D CRANE SPACE!)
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

# V21 5-CLAUSE EDITORIAL CALM TIMELINE (hold 1.08s..2.12s, 0.00s overlap, living karaoke glow, Opsi 3A subtitle!)
# (phrase, t_hold, dist_m, off_r, off_u, extra_yaw, extra_pitch, t_min, t_max, style, ent_dur, exit_dur, calm_cfg)
ACT1_BEATS = [
    (p_L01,  12.75,  9.20, -1.10, -0.30,  -3.0, -1.5, 11.16, 13.93, 'calm_rise',    0.40, 0.26,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up"}),
    (p_L02a, 14.90,  8.20,  0.85, -0.58,   3.0, -1.5, 13.97, 15.73, 'calm_drift_r', 0.36, 0.24,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "drift_left"}),
    (p_L02b, 16.65,  7.70,  0.00, -0.16,  -3.5, -1.5, 15.77, 17.43, 'calm_bloom',   0.34, 0.24,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "still_poise"}),
    (p_L03a, 18.95,  8.80,  0.95,  0.52,  -3.5, -1.5, 17.50, 20.28, 'calm_rise',    0.40, 0.26,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up"}),
    (p_L03b, 21.25,  8.20, -0.45,  0.24,   3.5, -1.5, 20.32, 22.14, 'calm_bloom',   0.36, 0.26,
     {"editorial_calm": True, "exit_style": "calm_bloom_out", "hold_drift": "float_up"}),
]
_BEAT_WORLD_CENTERS = []
for _b in ACT1_BEATS:
    _loc_b = place_phrase_on_cam_ray(_b[0], _b[1], _b[2], _b[3], _b[4], _b[5], _b[6])
    _BEAT_WORLD_CENTERS.append((_b[7], _b[8], _loc_b))

def _compute_act1_focus_dist(t_sec, fr_int, pos, look, shot=None):
    if fr_int <= CUT_ROOM_FR:
        return max(0.8, (look - pos).length)
    for t0_b, t1_b, b_loc in _BEAT_WORLD_CENTERS:
        if t0_b - 0.10 <= t_sec <= t1_b + 0.06:
            return max(1.4, (b_loc - pos).length)
    return max(1.0, (look - pos).length)

scene.frame_start = 0
scene.frame_end = TOTAL_FRAMES
CAM_MC = build_multicut_camera(
    cam_obj, cam_data, ACT1_SHOTS_SPEC, fps=FPS, t_start=0.0,
    total_frames=TOTAL_FRAMES, focus_dist_fn=_compute_act1_focus_dist
)

def set_clip_tex(slab, clip_name, local_t_sec):
    n_max = CLIP_COUNTS.get(clip_name, 1)
    idx = (int(round(max(0.0, local_t_sec) * 24.0)) % max(1, n_max)) + 1
    fp = os.path.join(MV_CLIPS_DIR, clip_name, f"f_{idx:04d}.jpg")
    swap_image_node_file(slab["tex"], fp, colorspace='sRGB')

def eval_dynamic_props(fr, skip_tex=False):
    t = fr / float(FPS)
    scene.frame_set(fr)

    in_yt   = (fr <= CUT_ROOM_FR)
    in_room = (fr > CUT_ROOM_FR) and (t < 13.50)
    in_city = (fr > CUT_ROOM_FR) and (fr <= CUT_ROOF_FR)
    in_roof = (fr > CUT_ROOF_FR)

    # 2-frame Cycles Motion Blur guard on ONLY the 2 World-Jump Hard Cuts (3.60s & 17.46s) -> ZERO smear frames!
    in_cut_seam = (fr in CAM_MC["mb_guard_frames"])
    in_spinner_hold = (2.60 <= t <= 3.32)
    scene.render.use_motion_blur = ALLOW_MB and (not in_cut_seam) and (not in_spinner_hold)
    # Calm cinema shutter: 0.15 during active lyrics, 0.22 during spatial crane arcs
    in_active_lyric = any(_b[7] <= t < _b[8] for _b in ACT1_BEATS)
    scene.render.motion_blur_shutter = 0.15 if in_active_lyric else 0.22

    # Smooth continuous cinema DoF curve (creamy f/2.8 bokeh on "さよなら" Phone -> crisp canyon & dawn depth!)
    cam_data.dof.use_dof = True
    if in_yt:
        cam_data.dof.aperture_fstop = 4.4
    elif in_roof:
        cam_data.dof.aperture_fstop = 5.2
    elif t < 7.80:
        cam_data.dof.aperture_fstop = 4.2
    elif t < 9.95:
        _u_ph = math.sin(math.pi * clamp01((t - 7.80) / 2.15))
        cam_data.dof.aperture_fstop = lerp(4.0, 2.8, _u_ph)
    elif t < 11.10:
        cam_data.dof.aperture_fstop = lerp(4.0, 3.4, smootherstep((t - 9.95) / 1.15))
    else:
        cam_data.dof.aperture_fstop = 3.4

    # Smooth interior light ramp: gentle entry after CUT_ROOM_FR + smooth exit fade as we fly out balcony!
    if in_room:
        apt_in  = smootherstep((t - T_POST_ROOM) / 0.28) if t < T_POST_ROOM + 0.32 else 1.0
        apt_out = 1.0 - smootherstep((t - 11.80) / 1.40) if t > 11.80 else 1.0
        apt_ramp = apt_in * apt_out
    else:
        apt_ramp = 0.0
    for _ld, _base_e in APT_LIGHTS_BASE:
        _ld.energy = _base_e * apt_ramp

    # Typography lights + Real World-Space Moon/Dawn Sun Lights (silky ramp-in across balcony threshold 10.75..11.20s!)
    city_typo_u = smootherstep((t - 10.75) / 0.45) if in_city else 0.0
    in_typo_lit = in_roof or (city_typo_u > 0.005)
    for lo in (L_TYPO_KEY, L_TYPO_RIM, L_TYPO_WARM):
        lo.hide_render = (not in_typo_lit)
    L_WORLD_MOON.hide_render = (not (in_city and city_typo_u > 0.005))
    L_WORLD_MOON.data.energy = 2.4 * city_typo_u if in_city else 0.0
    L_WORLD_DAWN_SUN.hide_render = (not in_roof)
    u_dsun = smootherstep((t - T_POST_ROOF) / 0.24) if in_roof else 0.0
    L_WORLD_DAWN_SUN.data.energy = lerp(1.60, 3.80, u_dsun)

    L_TYPO_KEY.location = (-3.8, 3.2, -2.2)
    L_TYPO_KEY.rotation_euler = (math.radians(-26.0), math.radians(-50.0), 0.0)
    L_TYPO_KEY.data.size = 0.90
    L_TYPO_KEY.data.size_y = 0.90
    L_TYPO_RIM.location = (4.6, 0.4, -4.4)
    if in_roof:
        L_TYPO_KEY.data.energy = 95.0;  L_TYPO_KEY.data.color = (1.0, 0.88, 0.76)
        L_TYPO_RIM.data.energy = 55.0;  L_TYPO_RIM.data.color = (0.76, 0.88, 1.0)
        L_TYPO_WARM.data.energy = 0.0
    elif in_city and city_typo_u > 0.005:
        L_TYPO_KEY.data.energy = 380.0 * city_typo_u; L_TYPO_KEY.data.color = (0.94, 0.97, 1.0)
        L_TYPO_RIM.data.energy =  80.0 * city_typo_u; L_TYPO_RIM.data.color = (1.0, 0.36, 0.68)
        L_TYPO_WARM.data.energy = 0.0
    else:
        L_TYPO_KEY.data.energy = 0.0
        L_TYPO_RIM.data.energy = 0.0
        L_TYPO_WARM.data.energy = 0.0

    # EXACT FRAME-LOCKED ZONE VISIBILITY (ZERO under-floor / behind-wall leakage at ANY FPS!)
    set_tree_vis(yt_stage,  in_yt)
    set_tree_vis(apt_root,  in_room)
    set_tree_vis(city_root, in_city)
    set_tree_vis(sky_root,  in_roof)

    # Dual-Ray World Control (Crisp instant night -> dawn switch on CUT_ROOF_FR!)
    if in_yt:
        mix_studio.inputs["Fac"].default_value = 1.0
        mix_ref.inputs["Fac"].default_value = 0.0
        rmp_sky.color_ramp.elements[0].color = (0.002, 0.003, 0.006, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.004, 0.005, 0.012, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.002, 0.003, 0.007, 1.0)
        cld_mix.inputs[7].default_value = (0.004, 0.005, 0.010, 1.0)
        bg_cam.inputs["Strength"].default_value = 0.85
    elif in_city:
        mix_studio.inputs["Fac"].default_value = 0.0
        bg_ref_n.inputs["Strength"].default_value = 1.25
        mix_ref.inputs["Fac"].default_value = 0.0
        rmp_sky.color_ramp.elements[0].color = (0.036, 0.088, 0.300, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.014, 0.036, 0.155, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.004, 0.012, 0.058, 1.0)
        cld_mix.inputs[7].default_value = (0.34, 0.14, 0.24, 1.0)
        bg_cam.inputs["Strength"].default_value = 1.30
    else:
        mix_studio.inputs["Fac"].default_value = 0.0
        mix_ref.inputs["Fac"].default_value = 1.0
        rmp_sky.color_ramp.elements[0].color = (1.00, 0.48, 0.56, 1.0)
        rmp_sky.color_ramp.elements[1].color = (1.00, 0.78, 0.84, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.28, 0.56, 0.96, 1.0)
        cld_mix.inputs[7].default_value = (1.00, 0.94, 0.90, 1.0)
        bg_cam.inputs["Strength"].default_value = 1.65

    # Camera Veil (silky black portal breath on MacBook->Room + whisper sunlit flare entering Dawn Rooftop!)
    if T_CUT_ROOM - 0.10 <= t <= T_POST_ROOM + 0.24:
        va = smootherstep((t - (T_CUT_ROOM - 0.10)) / 0.10) * (1.0 - smootherstep((t - T_POST_ROOM) / 0.24)) * 0.76
        v_rad_on.outputs[0].default_value = 0.0
        v_em.inputs["Strength"].default_value = 1.0
        v_al.outputs[0].default_value = va
        veil_quad.hide_render = (va < 0.005)
    elif in_roof and (T_POST_ROOF <= t <= T_POST_ROOF + 0.16):
        va = (1.0 - smootherstep((t - T_POST_ROOF) / 0.16)) * 0.22
        v_rad_on.outputs[0].default_value = 1.0
        v_em.inputs["Strength"].default_value = 1.25
        v_al.outputs[0].default_value = va
        veil_quad.hide_render = (va < 0.005)
    else:
        veil_quad.hide_render = True
        v_al.outputs[0].default_value = 0.0

    # ZONE 0: SMOOTH 3-STAGE YOUTUBE CLICK (HOVER -> PRESS + DELICATE THIN RIPPLE -> SMOOTH MODAL FADE -> RAZOR-CRISP CENTERED SPINNER!)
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

        u_rip = clamp01((t - 2.02) / 0.30)
        rip_a = math.sin(math.pi * u_rip) * (1.0 - u_rip * 0.55) * 0.30 if (0.0 < u_rip < 1.0) else 0.0
        rip_r = lerp(0.04, 0.28, ease_out_expo(u_rip))
        click_ripple_obj.location = (yt_bx + 0.06, -0.032, yt_bz - 0.01)
        click_ripple_obj.scale = (rip_r, 1.0, rip_r)
        click_ripple_alpha.outputs[0].default_value = rip_a
        click_ripple_obj.hide_render = (rip_a < 0.01)

        sp_in  = smootherstep((t - 2.66) / 0.18)
        sp_out = 1.0 - smootherstep((t - 3.24) / 0.18)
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
            set_clip_tex(mv_apt, "apt", max(0.0, t - T_POST_ROOM))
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
            set_clip_tex(bb_roof_left,  rc_l, max(0.0, t - T_POST_ROOF))
            set_clip_tex(bb_roof_right, rc_r, max(0.0, t - T_POST_ROOF))
        animate_mv_butterflies(roof_butterflies, t, t_ref=17.72)

    # V16 5-FAMILY EDITORIAL WORLD-ANCHORED 3D KINETIC LYRICS (WORD-BEAT SYNC + DISTINCT EXITS + SPOTIFY HIGHLIGHT!)
    for _ent, _, _, _, _, _, _, _tmin, _tmax, _sty, _ed, _xd, _v16 in ACT1_BEATS:
        if _tmin <= t < _tmax:
            animate_sculpted_phrase(_ent, t, style=_sty, t_min=_tmin, t_max=_tmax, ent_dur=_ed, exit_dur=_xd, **_v16)
        else:
            set_tree_vis(_ent["root"], False)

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
    print("=== ACT I V21 3D FOREGROUND-PARALLAX CRANE ARC, EDITORIAL-CALM 5-CLAUSE LYRICS, SHADOWS & 3D-CLIPPING PROBE ===", flush=True)
    stool_exists = ("MVPedestalStool" in bpy.data.objects)
    all_rolls = []
    for _sh in _RESOLVED_SHOTS:
        if "roll_keys" in _sh:
            all_rolls.extend([abs(r) for _, r, _ in _sh["roll_keys"]])
        else:
            all_rolls.extend([abs(r) for r in _sh.get("roll", (0.0, 0.0))])
    max_roll_deg = max(all_rolls)
    oidn_ok = (scene.cycles.denoiser == 'OPENIMAGEDENOISE')
    all_ok = (not stool_exists) and (max_roll_deg <= 5.01) and oidn_ok and (len(CAM_MC["cut_frames"]) == 2)
    print(f"[AUDIT_CORE] shots={len(_RESOLVED_SHOTS)} cuts={len(CAM_MC['cut_frames'])} denoiser={scene.cycles.denoiser} (OIDN={oidn_ok}) | MVPedestalStool={stool_exists} | max_roll={max_roll_deg:.1f}deg (limit <=5.0deg)", flush=True)

    # 1. WORLD-JUMP CUT INTEGRITY (ONLY 2 CUTS: 3.60s & 17.46s, CONSTANT F-CURVES, 2-FRAME MB GUARD, FLOOR-CLIP & ZERO-BACKSIDE!)
    fcurve_cut_bad = []
    for _anim_owner in (cam_obj, cam_data):
        if _anim_owner.animation_data and _anim_owner.animation_data.action:
            for _fc in _anim_owner.animation_data.action.fcurves:
                for _kp in _fc.keyframe_points:
                    _fk = int(round(_kp.co.x))
                    if _fk in CAM_MC["cut_frames"] and _kp.interpolation != 'CONSTANT':
                        fcurve_cut_bad.append((_anim_owner.name, _fc.data_path, _fk, _kp.interpolation))
    mb_guard_bad = []
    for _mfr in sorted(CAM_MC["mb_guard_frames"]):
        if 0 <= _mfr <= TOTAL_FRAMES:
            eval_dynamic_props(_mfr, skip_tex=True)
            if scene.render.use_motion_blur:
                mb_guard_bad.append(_mfr)

    floor_clip_bad = []
    seam_overlap_bad = []
    backside_bad = []
    # Check exact analytical camera position & forward direction on EVERY frame (0..TOTAL_FRAMES)
    for f_a in range(0, TOTAL_FRAMES + 1):
        t_a = f_a / float(FPS)
        cp, cl, _, _, sh_a = eval_multicut_camera(_RESOLVED_SHOTS, t_sec=t_a, fr_int=f_a, fps=FPS, t_start=0.0)
        fwd_a = (cl - cp).normalized()
        if sh_a["zone"] == "room_city":
            if cp.y <= 25.45:
                # Inside Japanese 1K Apartment + Balcony Doorway threshold
                if cp.z < -1.15 or cp.z > 1.85 or cp.y < 9.50 or abs(cp.x) > 3.05:
                    floor_clip_bad.append((f_a, "room", round(cp.x, 2), round(cp.y, 2), round(cp.z, 2)))
                if cp.y >= 24.70 and (abs(cp.x) > 1.25 or cp.z < -1.20 or cp.z > 1.50):
                    floor_clip_bad.append((f_a, "balc_door", round(cp.x, 2), round(cp.y, 2), round(cp.z, 2)))
                if fwd_a.y < 0.15:
                    backside_bad.append((f_a, "room", f"fwd_y={fwd_a.y:.2f}"))
            else:
                # Tokyo Night Canyon
                if abs(cp.x) > 5.80 or fwd_a.y < 0.55:
                    backside_bad.append((f_a, "city", f"x={cp.x:.1f},fwd_y={fwd_a.y:.2f}"))
        elif sh_a["zone"] == "roof":
            if cp.y < 93.0 or cp.z < 0.20 or abs(cp.x) > 12.0 or fwd_a.y < 0.65:
                backside_bad.append((f_a, "roof", f"y={cp.y:.1f},z={cp.z:.1f},fwd_y={fwd_a.y:.2f}"))
    # Check live Blender scene visibility isolation densely around every Hard Cut + shot midpoints
    _vis_check_frames = {0, TOTAL_FRAMES}
    for _cfr in CAM_MC["cut_frames"]:
        for _df in (-2, -1, 0, 1, 2):
            _fr_k = _cfr + _df
            if 0 <= _fr_k <= TOTAL_FRAMES:
                _vis_check_frames.add(_fr_k)
    for _sh in _RESOLVED_SHOTS:
        _vis_check_frames.add((_sh["fr_start"] + _sh["fr_end"]) // 2)
    for f_a in sorted(_vis_check_frames):
        eval_dynamic_props(f_a, skip_tex=True)
        yt_v = not yt_stage.hide_render
        apt_v = not apt_root.hide_render
        ct_v = not city_root.hide_render
        sk_v = not sky_root.hide_render
        if yt_v and (apt_v or ct_v or sk_v):
            seam_overlap_bad.append((f_a, "yt_leak"))
        if ct_v and sk_v:
            seam_overlap_bad.append((f_a, "city_roof_leak"))

    print(
        f"[AUDIT_WORLD_CUTS] fcurve_non_const={len(fcurve_cut_bad)} | mb_guard_bad={len(mb_guard_bad)} | "
        f"floor_clip={len(floor_clip_bad)} {floor_clip_bad[:2]} | seam_leak={len(seam_overlap_bad)} | "
        f"backside_bad={len(backside_bad)} {backside_bad[:2]}",
        flush=True,
    )
    if fcurve_cut_bad or mb_guard_bad or floor_clip_bad or seam_overlap_bad or backside_bad:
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
    for f_r in range(CUT_ROOM_FR + 1, CUT_ROOF_FR + 1):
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

    # 3. 3D CRANE SPEED & EXACT 22.20s OPSI A SEAM AUDIT (Z0<=26m/s, Room/City/Roof<=18m/s, Seam=0.0000m!)
    max_spd_z0 = 0.0
    max_spd_crane = 0.0
    max_spd_crane_lbl = ""
    shot_speeds = []
    for _sh in _RESOLVED_SHOTS:
        sh_max = 0.0
        prev_p = None
        for _fr_s in range(_sh["fr_start"], _sh["fr_end"] + 1):
            p_v, _, _, _ = eval_act1_camera(_fr_s / float(FPS), fr_int=_fr_s)
            if prev_p is not None:
                spd = (p_v - prev_p).length * float(FPS)
                if spd > sh_max:
                    sh_max = spd
            prev_p = p_v
        shot_speeds.append(f"{_sh['name']}={sh_max:.1f}m/s")
        if _sh["zone"] == "yt":
            max_spd_z0 = max(max_spd_z0, sh_max)
        elif sh_max > max_spd_crane:
            max_spd_crane = sh_max
            max_spd_crane_lbl = _sh["name"]
    p_end, l_end, r_end, m_end = eval_act1_camera(22.20, fr_int=TOTAL_FRAMES)
    seam_err = (p_end - Vector(ACT1_SEAM_END_POS)).length + (l_end - Vector(ACT1_SEAM_END_LOOK)).length + abs(r_end) + abs(m_end - 28.0)
    print(f"[AUDIT_MOTION] Z0_max={max_spd_z0:.1f}m/s | Crane_max={max_spd_crane:.2f}m/s ({max_spd_crane_lbl}, limit <=18.0m/s) | Act1->Act2_seam={seam_err:.4f}m", flush=True)
    print(f"  per_shot: {', '.join(shot_speeds)}", flush=True)
    if max_spd_z0 > 26.0 or max_spd_crane > 18.0 or seam_err > 0.001:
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
        f_r0 = int(round(t_all_set * FPS))
        f_r1 = int(round((t_max_b - xd_b) * FPS))
        u_lo, u_hi, v_lo, v_hi = 9.0, -9.0, 9.0, -9.0
        sub_v_lo, sub_v_hi = 9.0, -9.0
        h_hold = 0.0
        max_smear = 0.0
        max_ang = 0.0
        rib_hits = 0
        bb_ov_max = {}
        bb_far_note = {}
        prev_ctr = None
        prev_fwd = None
        for fr_r in range(f_r0, max(f_r0, f_r1) + 1):
            t_r = fr_r / float(FPS)
            eval_dynamic_props(fr_r, skip_tex=True)
            bpy.context.view_layer.update()
            cp_r, cl_r, _, _ = eval_act1_camera(t_r, fr_int=fr_r)
            fwd_r = (cl_r - cp_r).normalized()
            if prev_fwd is not None:
                ang_r = math.degrees(prev_fwd.angle(fwd_r)) * float(FPS)
                if ang_r > max_ang: max_ang = ang_r
            prev_fwd = fwd_r

            def _fast_bb(o_m):
                mw_m = o_m.matrix_world
                return [mw_m @ Vector(_c) for _c in o_m.bound_box]
            rom_pts = []
            for ce in p_ent["chars"]:
                rom_pts.extend(_fast_bb(ce["obj"]))
            sub_pts = _fast_bb(p_ent["id_obj"]) if p_ent.get("id_obj") else []
            rb = _bb2(_proj_uvz(rom_pts))
            sb = _bb2(_proj_uvz(sub_pts))
            if not rb:
                continue
            u_lo = min(u_lo, rb[0]); u_hi = max(u_hi, rb[1])
            v_lo = min(v_lo, rb[2]); v_hi = max(v_hi, rb[3])
            if sb:
                sub_v_lo = min(sub_v_lo, sb[2]); sub_v_hi = max(sub_v_hi, sb[3])
            if abs(t_r - t_hold) <= (0.6 / float(FPS)) or h_hold == 0.0:
                h_hold = max(h_hold, rb[3] - rb[2])
            ctr = ((rb[0] + rb[1]) * 0.5, (rb[2] + rb[3]) * 0.5)
            sh_r = scene.render.motion_blur_shutter if scene.render.use_motion_blur else 0.0
            if prev_ctr is not None:
                sm_r = math.hypot((ctr[0] - prev_ctr[0]) * 1920.0, (ctr[1] - prev_ctr[1]) * 1080.0) * sh_r
                if sm_r > max_smear: max_smear = sm_r
            prev_ctr = ctr

            if t_r < T_CUT_ROOF:
                for ro in _ribbons:
                    if ro and not ro.hide_render:
                        rv = _proj_uvz(_world_verts(ro))
                        for (ru, rv_y, _) in rv:
                            if (rb[0] - 0.01 <= ru <= rb[1] + 0.01 and rb[2] - 0.01 <= rv_y <= rb[3] + 0.01) or (
                                sb and sb[0] - 0.01 <= ru <= sb[1] + 0.01 and sb[2] - 0.01 <= rv_y <= sb[3] + 0.01
                            ):
                                rib_hits += 1
                                break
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

        # Verify Opsi 3A subtitle enters early & fades out LAST + karaoke contrast is genuinely alive!
        fr_sub_early = int(round((t_min_b + 0.22) * FPS))
        eval_dynamic_props(fr_sub_early, skip_tex=True)
        sub_a_early = float(p_ent["id_val"].outputs[0].default_value) if p_ent.get("id_val") else 0.0
        fr_sub_late = int(round((t_max_b - xd_b * 0.50) * FPS))
        eval_dynamic_props(fr_sub_late, skip_tex=True)
        sub_a_late = float(p_ent["id_val"].outputs[0].default_value) if p_ent.get("id_val") else 0.0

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

        ok_u = (u_lo >= 0.06 and u_hi <= 0.94)
        ok_v = (v_lo >= 0.22 and v_hi <= 0.88)
        ok_subv = (sub_v_lo >= 0.11)
        ok_h = (h_hold >= 0.095)
        ok_sm = (max_smear <= 5.0)
        ok_ang = (max_ang <= 35.0)
        ok_rib = (rib_hits == 0)
        ok_bb = (len(bb_ov_max) == 0)
        ok_hold = (full_hold >= 1.00)
        ok_sub3a = (sub_a_early >= 0.45 and sub_a_late >= 0.60)
        ex_lbl = cfg_b.get("exit_style", "-")
        v_mid_b = 0.5 * (v_lo + v_hi)
        msg = (
            f"[{lbl:5s} read={t_all_set:5.2f}..{t_max_b-xd_b:5.2f}s hold={full_hold:.2f}s "
            f"{sty_b:12s}->{ex_lbl:14s}] "
            f"u[{u_lo:.2f},{u_hi:.2f}] v[{v_lo:.2f},{v_hi:.2f}](m={v_mid_b:.2f}) sub[{sub_v_lo:.2f},{sub_v_hi:.2f}] "
            f"H={h_hold*100:.1f}% sm={max_smear:3.1f}px ang={max_ang:4.1f}d/s rib={rib_hits} "
            f"sub3A=({sub_a_early:.2f},{sub_a_late:.2f}) kar={kar_delta:.2f}"
        )
        if bb_ov_max:
            msg += " bb_ov=" + str({k: f"{v*100:.0f}%" for k, v in bb_ov_max.items()})
        if bb_far_note:
            msg += " far_bokeh=" + str(bb_far_note)
        if not (ok_u and ok_v and ok_subv and ok_h and ok_sm and ok_ang and ok_rib and ok_bb and ok_hold and ok_sub3a and ok_kar):
            fails = [k for k, ok in (
                ("u", ok_u), ("v", ok_v), ("subv", ok_subv), ("H", ok_h), ("smear", ok_sm),
                ("ang", ok_ang), ("rib", ok_rib), ("bb", ok_bb), ("hold", ok_hold), ("sub3A", ok_sub3a), ("karaoke", ok_kar),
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
            if _r_objs[_rac][1].z < -0.865:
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
        ( 4.60, "03_04.60s_room_tv_parallax.png"),
        ( 6.85, "04_06.85s_room_bed_calendar.png"),
        ( 8.65, "05_08.65s_room_sayonara_phone.png"),
        (10.95, "06_10.95s_balcony_curtain_exit.png"),
        (12.60, "07_12.60s_L01_kimi_ni_shika_mienai.png"),
        (14.90, "08_14.90s_L02a_nanika_wo_mitsumeru.png"),
        (16.65, "09_16.65s_L02b_kimi_ga_kirai_da.png"),
        (18.95, "10_18.95s_L03a_mitorete_2line.png"),
        (21.25, "11_21.25s_L03b_koi_suru_you_na.png"),
    ]
    if ONLY_SET is None and not SKIP_EXISTING:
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
        out_p = os.path.join(STILL_V5, fname)
        if SKIP_EXISTING and is_valid_png_file(out_p):
            continue
        fr = int(round(ts_s * FPS))
        eval_dynamic_props(fr)
        scene.render.filepath = out_p
        bpy.ops.render.render(write_still=True)
        rendered_n += 1
        print(f"V9_HERO t={ts_s:5.2f}s -> {fname} ({time.time()-t0:.1f}s elapsed)", flush=True)
    normalize_monotonic_mtimes(STILL_V5)
    print(f"V9_HERO_DONE ({rendered_n}) in {time.time()-t0:.1f}s", flush=True)

elif MODE == "seq":
    is_chunk = (FRAME_START is not None) or (FRAME_END is not None)
    if ONLY_SET is None and (not is_chunk) and (not SKIP_EXISTING):
        for fn in os.listdir(SEQ_V5):
            if fn.endswith(".png"):
                try: os.remove(os.path.join(SEQ_V5, fn))
                except OSError: pass
    step_uniform = max(1, int(round(FPS / SEQ_FPS)))
    f_lo = max(0, FRAME_START) if FRAME_START is not None else 0
    f_hi = min(TOTAL_FRAMES - 1, FRAME_END) if FRAME_END is not None else (TOTAL_FRAMES - 1)
    frames = list(range(f_lo, f_hi + 1, step_uniform))
    t0 = time.time()
    rendered_n = 0
    skipped_n = 0
    print(f"[ACT1_SEQ] Uniform {SEQ_FPS} FPS (step={step_uniform}/{FPS}f, range={f_lo}..{f_hi}), total={len(frames)} frames, out={SEQ_V5}", flush=True)
    for idx_s, fr in enumerate(frames):
        prefix = f"{fr + 1:03d}"
        if ONLY_SET is not None and prefix not in ONLY_SET:
            continue
        ts_s = fr / float(FPS)
        fname = f"{prefix}_{ts_s:05.2f}s_f{fr:03d}.png"
        out_p = os.path.join(SEQ_V5, fname)
        if SKIP_EXISTING and is_valid_png_file(out_p):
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
