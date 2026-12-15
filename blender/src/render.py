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
    eval_keyed_spline, orient_phrase_to_cam_lock, link_obj, set_tree_vis, make_pbr_mat, build_oled_frame,
    build_modern_oled_tv_3d, build_small_macos_cursor, build_youtube_spinner, build_click_ripple,
    build_architectural_billboard, build_youtube_intro_studio,
    build_hyperreal_apartment, build_hyperreal_tokyo_canyon, build_hyperreal_dawn_rooftop,
    build_sculpted_3d_phrase, animate_sculpted_phrase,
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
# Flush parallel to left skyscraper facade (rot +82 deg -> cabinet strictly outside X=-8.10 wall, steel struts bolt cleanly into facade!)
bb_canyon_L["root"].location = (-7.35, 48.2, 4.10)
bb_canyon_L["root"].rotation_euler = (0.0, 0.0, math.radians(82.0))

bb_canyon_R = build_architectural_billboard(
    "BBCanyonShinjukuR", col, w=5.4, h=3.04,
    image_path=os.path.join(MV_CLIPS_DIR, "city_3", "f_0001.jpg"),
    truss_style='facade_bracket', emission_strength=0.92,
    spill_color=(0.30, 0.78, 1.0), spill_energy=165.0, parent=city_root
)
bb_canyon_R["root"].location = (7.35, 58.6, 3.55)
bb_canyon_R["root"].rotation_euler = (0.0, 0.0, math.radians(-82.0))

bb_canyon_crown_grp = bpy.data.objects.new("BBCrownGroup", None)
link_obj(bb_canyon_crown_grp, col); bb_canyon_crown_grp.parent = city_root
bb_canyon_crown = build_architectural_billboard(
    "BBCanyonCrown", col, w=4.15, h=2.34,
    image_path=os.path.join(MV_CLIPS_DIR, "city_5", "f_0001.jpg"),
    truss_style='rooftop_tower', leg_height=2.8, emission_strength=0.92,
    spill_color=(0.92, 0.44, 0.86), spill_energy=155.0, parent=bb_canyon_crown_grp
)
# Freestanding podium cleanly inside open canyon vista (leftmost X = -6.70 vs left facade at X = -7.80 -> >1.05m clearance, ZERO wall penetration!)
bb_canyon_crown["root"].location = (-3.85, 82.0, 3.80)
bb_canyon_crown["root"].rotation_euler = (0.0, 0.0, math.radians(16.0))
bm_cp = bmesh.new(); bmesh.ops.create_cube(bm_cp, size=1.0)
for v in bm_cp.verts: v.co.x *= 4.55; v.co.y *= 4.00; v.co.z *= 11.5
m_cp = bpy.data.meshes.new("BBCrownPodiumM"); bm_cp.to_mesh(m_cp); bm_cp.free()
o_cp = bpy.data.objects.new("BBCrownPodium", m_cp)
o_cp.location = (-4.05, 83.0, -6.15)
o_cp.rotation_euler = (0.0, 0.0, math.radians(16.0))
o_cp.data.materials.append(make_pbr_mat("BBCrownPodiumMat", (0.036, 0.068, 0.145, 1.0), metallic=0.14, roughness=0.84, coat=0.0))
link_obj(o_cp, col); o_cp.parent = bb_canyon_crown_grp
bm_cpc = bmesh.new(); bmesh.ops.create_cube(bm_cpc, size=1.0)
for v in bm_cpc.verts: v.co.x *= 4.80; v.co.y *= 4.25; v.co.z *= 0.24
m_cpc = bpy.data.meshes.new("BBCrownCopingM"); bm_cpc.to_mesh(m_cpc); bm_cpc.free()
o_cpc = bpy.data.objects.new("BBCrownCoping", m_cpc)
o_cpc.location = (-4.05, 83.0, -0.34)
o_cpc.rotation_euler = (0.0, 0.0, math.radians(16.0))
o_cpc.data.materials.append(make_pbr_mat("BBCrownCopingMat", (0.14, 0.18, 0.28, 1.0), metallic=0.72, roughness=0.40, coat=0.0))
link_obj(o_cpc, col); o_cpc.parent = bb_canyon_crown_grp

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
    truss_style='rooftop_tower', leg_height=3.6, emission_strength=0.96,
    spill_color=(1.0, 0.74, 0.78), spill_energy=68.0, parent=bb_roof_right_grp, palette='dawn'
)
bb_roof_right["root"].location = (21.50, 123.5, 3.85)
bb_roof_right["root"].rotation_euler = (0.0, 0.0, math.radians(-34.0))
bm_nbr = bmesh.new(); bmesh.ops.create_cube(bm_nbr, size=1.0)
for v in bm_nbr.verts: v.co.x *= 7.0; v.co.y *= 5.4; v.co.z *= 13.0
m_nbr = bpy.data.meshes.new("BBRoofNeighborRM"); bm_nbr.to_mesh(m_nbr); bm_nbr.free()
o_nbr = bpy.data.objects.new("BBRoofNeighborBldgR", m_nbr)
o_nbr.location = (22.20, 124.7, -7.85)
o_nbr.rotation_euler = (0.0, 0.0, math.radians(-34.0))
o_nbr.data.materials.append(mat_dawn_nb)
link_obj(o_nbr, col); o_nbr.parent = bb_roof_right_grp

# V13 OFFICIAL MV LUMINOUS PASTEL-MINT 3D BUTTERFLIES (#B8FFD4) in Tokyo Night Canyon & Dawn Rooftop!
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
print(f"[AUDIT] CrownGrp X[{_cr_bb[0]:.2f},{_cr_bb[1]:.2f}] (CanyonWallL=-7.80 -> clear={_cr_bb[0]-(-7.80):.2f}m)", flush=True)
print(f"[AUDIT] RoofMV_L Y[{_rf_bb[2]:.2f},{_rf_bb[3]:.2f}] (FenceY=111.8 -> clear={_rf_bb[2]-111.8:.2f}m)", flush=True)
print(f"[AUDIT] RoofMV_R Y[{_rfr_bb[2]:.2f},{_rfr_bb[3]:.2f}] (FenceY=111.8 -> clear={_rfr_bb[2]-111.8:.2f}m)", flush=True)
assert _tv_bb[0] > -3.54, f"FAIL: AptTV pierces AptWallL ({_tv_bb[0]:.3f} <= -3.54)!"
assert _cr_bb[0] > -7.70, f"FAIL: CrownBillboard/Podium pierces Left Canyon Skyscraper ({_cr_bb[0]:.3f} <= -7.70)!"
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
# V8 ALTERNATING LEFT <-> RIGHT HIGH-CONTRAST 3D TYPOGRAPHY BEATS (ZERO OVERLAP, RAZOR READABILITY!)
# Luminous pure ivory/crimson fronts + deep dark obsidian 3D sides at night; bold velvet ink/wine fronts at dawn!
# ---------------------------------------------------------------------------
OFF = -106.10
def ts(ft): return round(ft + OFF, 2)

# L01a..c (Balcony Window Trio: Sculptural Porcelain + Deep Brushed Metallic 3D Sidewalls - ZERO cheap black outline!)
p_L01a = build_sculpted_3d_phrase(
    "L01a", typo_col,
    words_data=[
        {"text": "Kimi", "start": ts(117.44), "end": ts(117.92)},
        {"text": "ni",   "start": ts(117.92), "end": ts(118.20)},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Untukmu", font_id=FONT_SF_HEAVY,
    size=0.80, id_size=0.340, extrude=0.138, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.86, 0.90, 0.98, 1.0),
    side_metal_col=(0.045, 0.115, 0.280, 1.0), side_rough=0.16, side_metallic=0.90,
    tracking=1.08, lit_emit_cap=1.42
)
p_L01a["root"].location = (-0.88, 22.8, 0.92)
p_L01a["root"].rotation_euler = (math.radians(-4.0), 0.0, math.radians(15.0))

p_L01b = build_sculpted_3d_phrase(
    "L01b", typo_col,
    words_data=[{"text": "shika", "start": ts(118.24), "end": ts(118.86)}],
    font_obj=FONT_GOTHIC_BK, id_text="yang hanya", font_id=FONT_SF_HEAVY,
    size=0.76, id_size=0.340, extrude=0.136, bevel=0.0,
    front_lit=(1.0, 0.97, 0.99, 1.0), front_dim=(0.90, 0.86, 0.94, 1.0),
    side_metal_col=(0.240, 0.045, 0.160, 1.0), side_rough=0.16, side_metallic=0.88,
    tracking=1.05, lit_emit_cap=1.40
)
p_L01b["root"].location = (0.94, 24.4, 0.68)
p_L01b["root"].rotation_euler = (math.radians(-4.0), 0.0, math.radians(-15.0))

p_L01c = build_sculpted_3d_phrase(
    "L01c", typo_col,
    words_data=[{"text": "mienai", "start": ts(118.90), "end": ts(119.96)}],
    font_obj=FONT_MINCHO_EB, id_text="bisa kau lihat", font_id=FONT_SF_HEAVY,
    size=0.84, id_size=0.370, extrude=0.145, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.86, 0.91, 0.99, 1.0),
    side_metal_col=(0.055, 0.135, 0.340, 1.0), side_rough=0.15, side_metallic=0.92,
    tracking=1.08, lit_emit_cap=1.46
)
p_L01c["root"].location = (-0.72, 26.2, 0.88)
p_L01c["root"].rotation_euler = (math.radians(-5.0), 0.0, math.radians(14.0))

# L02a: ZenKakuGothicNew-Black (360-deg Step 3: -270 deg LOCKED + BOLD CLOSE OPEN-COBALT SKY PLACEMENT!)
p_L02a = build_sculpted_3d_phrase(
    "L02a", typo_col,
    words_data=[
        {"text": "Nanika", "start": ts(120.24), "end": ts(120.82)},
        {"text": "wo",     "start": ts(120.82), "end": ts(121.04)},
    ],
    font_obj=FONT_GOTHIC_BK, id_text="Menatap sesuatu", font_id=FONT_SF_HEAVY,
    size=0.86, id_size=0.460, extrude=0.146, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.86, 0.91, 0.99, 1.0),
    side_metal_col=(0.050, 0.130, 0.320, 1.0), side_rough=0.15, side_metallic=0.92,
    tracking=1.05, word_space=0.78, lit_emit_cap=1.46
)
p_L02a["root"].location = (-1.10, 44.6, 2.35)
p_L02a["root"].rotation_euler = (math.radians(-16.0), 0.0, math.radians(18.0))

# L02b: PlusJakartaSans-ExtraBold (360-deg Step 4: -360 deg = 0 deg normal + sweeping lateral orbit, Split-Zone LEFT!)
p_L02b = build_sculpted_3d_phrase(
    "L02b", typo_col,
    words_data=[{"text": "mitsumeru", "start": ts(121.06), "end": ts(121.94)}],
    font_obj=FONT_JAKARTA_EB, id_text="kau pandangi lekat", font_id=FONT_SF_HEAVY,
    size=0.72, id_size=0.500, extrude=0.145, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.88, 0.92, 0.99, 1.0),
    side_metal_col=(0.060, 0.125, 0.340, 1.0), side_rough=0.14, side_metallic=0.92,
    chrome_front=True, tracking=1.04
)
p_L02b["root"].location = (1.65, 55.6, 1.50)
p_L02b["root"].rotation_euler = (math.radians(-4.0), 0.0, math.radians(-42.0))

# L02c Split into 2 HUGE Crimson Climax Beats (Horizontal 65-deg Orbit on "kimi ga" + Low-Angle Tilt-Up on "kirai da"!)
p_L02c_1 = build_sculpted_3d_phrase(
    "L02c1", typo_col,
    words_data=[
        {"text": "kimi", "start": ts(121.96), "end": ts(122.30)},
        {"text": "ga",   "start": ts(122.30), "end": ts(122.70)},
    ],
    font_obj=FONT_CORMORANT_B, id_text="dirimu itu", font_id=FONT_SF_HEAVY,
    size=0.94, id_size=0.440, extrude=0.135, bevel=0.0,
    front_lit=(0.86, 0.008, 0.032, 1.0), front_dim=(0.48, 0.006, 0.022, 1.0),
    side_metal_col=(0.88, 0.44, 0.54, 1.0), side_rough=0.14, side_metallic=0.90,
    tracking=1.08, lit_emit_cap=0.72, italic_shear=0.20
)
p_L02c_1["root"].location = (-1.12, 64.6, 1.54)
p_L02c_1["root"].rotation_euler = (math.radians(-5.0), 0.0, math.radians(15.0))

p_L02c_2 = build_sculpted_3d_phrase(
    "L02c2", typo_col,
    words_data=[
        {"text": "kirai", "start": ts(122.74), "end": ts(123.22)},
        {"text": "da",    "start": ts(123.22), "end": ts(123.58)},
    ],
    font_obj=FONT_CORMORANT_B, id_text="aku benci", font_id=FONT_SF_HEAVY,
    size=1.00, id_size=0.560, extrude=0.142, bevel=0.0,
    front_lit=(0.88, 0.008, 0.030, 1.0), front_dim=(0.50, 0.006, 0.022, 1.0),
    side_metal_col=(0.88, 0.44, 0.54, 1.0), side_rough=0.14, side_metallic=0.90,
    tracking=1.08, lit_emit_cap=0.74, italic_shear=0.20
)
p_L02c_2["root"].location = (1.12, 69.2, 1.24)
p_L02c_2["root"].rotation_euler = (math.radians(-5.0), 0.0, math.radians(-15.0))

# L03a..b Dawn Rooftop Beats (Crane -> Side-Tracking -> Low Deck Skim -> Diagonal Orbit + Right LED Tower -> Skyward Pull-Back Finale!)
p_L03a_1 = build_sculpted_3d_phrase(
    "L03a1", typo_col,
    words_data=[{"text": "Mitorete", "start": ts(123.62), "end": ts(124.58)}],
    font_obj=FONT_MINCHO_EB, id_text="Seolah terpesona", font_id=FONT_SF_HEAVY,
    size=0.84, id_size=0.500, extrude=0.132, bevel=0.0,
    front_lit=(0.24, 0.008, 0.052, 1.0), front_dim=(0.12, 0.025, 0.095, 1.0),
    side_metal_col=(0.98, 0.86, 0.90, 1.0), side_rough=0.12, side_metallic=0.92,
    tracking=1.07, id_dark=True, lit_emit_cap=0.06
)
p_L03a_1["root"].location = (-1.08, 97.2, 3.24)
p_L03a_1["root"].rotation_euler = (math.radians(-4.0), 0.0, math.radians(15.0))

p_L03a_2 = build_sculpted_3d_phrase(
    "L03a2", typo_col,
    words_data=[
        {"text": "iru",   "start": ts(124.60), "end": ts(125.10)},
        {"text": "ka no", "start": ts(125.10), "end": ts(125.66)},
    ],
    font_obj=FONT_MINCHO_EB, id_text="bagaikan sedang", font_id=FONT_SF_HEAVY,
    size=0.82, id_size=0.390, extrude=0.130, bevel=0.0,
    front_lit=(0.24, 0.008, 0.052, 1.0), front_dim=(0.12, 0.025, 0.095, 1.0),
    side_metal_col=(0.98, 0.86, 0.90, 1.0), side_rough=0.12, side_metallic=0.92,
    tracking=1.07, id_dark=True, lit_emit_cap=0.06
)
p_L03a_2["root"].location = (1.16, 100.4, 3.12)
p_L03a_2["root"].rotation_euler = (math.radians(-4.0), 0.0, math.radians(-15.0))

p_L03a_3 = build_sculpted_3d_phrase(
    "L03a3", typo_col,
    words_data=[{"text": "you na,", "start": ts(125.70), "end": ts(126.40)}],
    font_obj=FONT_CORMORANT_B, id_text="terpaku indah,", font_id=FONT_SF_HEAVY,
    size=1.04, id_size=0.500, extrude=0.134, bevel=0.0,
    front_lit=(0.24, 0.008, 0.056, 1.0), front_dim=(0.12, 0.025, 0.095, 1.0),
    side_metal_col=(0.98, 0.86, 0.90, 1.0), side_rough=0.12, side_metallic=0.92,
    tracking=1.08, id_dark=True, lit_emit_cap=0.06, italic_shear=0.20
)
p_L03a_3["root"].location = (-1.02, 103.2, 3.22)
p_L03a_3["root"].rotation_euler = (math.radians(-4.0), 0.0, math.radians(15.0))

# Distinct Typography Contrast on "koi suru": Bold Upright Editorial Mincho (breaks italic repetition!) paired with Right LED Tower!
p_L03b_1 = build_sculpted_3d_phrase(
    "L03b1", typo_col,
    words_data=[
        {"text": "koi",  "start": ts(126.56), "end": ts(126.94)},
        {"text": "suru", "start": ts(126.94), "end": ts(127.32)},
    ],
    font_obj=FONT_MINCHO_EB, id_text="seolah sedang", font_id=FONT_SF_HEAVY,
    size=0.88, id_size=0.480, extrude=0.138, bevel=0.0,
    front_lit=(0.014, 0.070, 0.195, 1.0), front_dim=(0.024, 0.055, 0.140, 1.0),
    side_metal_col=(0.98, 0.90, 0.94, 1.0), side_rough=0.11, side_metallic=0.94,
    tracking=1.06, id_dark=True, lit_emit_cap=0.05, italic_shear=0.0
)
p_L03b_1["root"].location = (3.15, 106.5, 3.45)
p_L03b_1["root"].rotation_euler = (math.radians(-4.0), 0.0, math.radians(-15.0))

# Giant Sweeping Sculptural Italic Finale "you na" soaring high in open sakura-to-cerulean sunrise clouds!
p_L03b_2 = build_sculpted_3d_phrase(
    "L03b2", typo_col,
    words_data=[{"text": "you na", "start": ts(127.34), "end": ts(128.12)}],
    font_obj=FONT_CORMORANT_B, id_text="jatuh cinta", font_id=FONT_SF_HEAVY,
    size=1.18, id_size=0.700, extrude=0.145, bevel=0.0,
    front_lit=(0.008, 0.068, 0.190, 1.0), front_dim=(0.018, 0.052, 0.138, 1.0),
    side_metal_col=(0.96, 0.97, 1.0, 1.0), side_rough=0.10, side_metallic=0.95,
    tracking=1.08, id_dark=True, lit_emit_cap=0.05, italic_shear=0.20
)
p_L03b_2["root"].location = (3.85, 109.2, 4.62)
p_L03b_2["root"].rotation_euler = (math.radians(-4.0), 0.0, math.radians(14.0))

# ---------------------------------------------------------------------------
# V13 CINEMA CAMERA CHOREOGRAPHY - 100% CONTINUOUS 1-FLOW ROOM + TRUE WORLD-ANCHORED 3D PARALLAX!
# - ZERO hard cuts inside the bedroom (1 silky unbroken Steadicam S-curve from 3.64s -> 10.98s -> balcony -> night canyon!)
# - ZERO HUD-lock LOOK_AT pinning on lyrics: CAM_LOOK flows smoothly FAR AHEAD down the 3D world so every 3D lyric
#   moves in 100% locked perspective with the walls, balcony & skyscrapers beside it (NEVER fighting camera flow!)
# - Centered comfortable "Nanika wo" right in mid-screen open cobalt sky + full uncropped BB L!
# ---------------------------------------------------------------------------
CAM_POS_KEYS = [
    ( 0.00, ( 2.55, -11.15,  3.00), 'smooth'), # Hero 3/4 establishing soft-matte MacBook Pro + visibly lit cozy desk lamp!
    ( 0.85, ( 1.45,  -9.80,  2.58), 'smooth'), # Smooth glide across subtle backlit QWERTY & warm matte desk
    ( 1.92, ( _btn_world.x - 0.16, -5.20, _btn_world.z + 1.74), 'smooth'), # Smooth arrival onto YouTube button
    ( 2.18, ( _btn_world.x - 0.16, -5.22, _btn_world.z + 1.74), 'smooth'), # Settled tactile click + translucent ripple
    ( 2.72, ( _scr_world.x - 0.36, -6.65, _scr_world.z + 2.25), 'smooth'), # Silky 0.54s re-center framing FULL YouTube UI!
    ( 3.24, ( _scr_world.x - 0.36, -6.55, _scr_world.z + 2.22), 'smooth'), # Settled crisp white spinner inside full YT UI!
    ( 3.60, ( _scr_world.x - 0.14, -2.15, _scr_world.z + 0.72), 'cut'),    # Push straight into player viewport
    # 1 UNBROKEN CONTINUOUS STEADICAM S-CURVE THROUGH OFFICIAL MV 1K BEDROOM (ZERO CUTS, SILKY SETTLED BEAT 1 + HERO BED!):
    ( 3.64, ( 0.95,  12.15,  0.34), 'smooth'), # Enters smoothly framing grounded 65" OLED MV TV + diagonal wall + MV sideboard!
    ( 4.65, ( 0.55,  12.50,  0.38), 'smooth'), # Velvety calm establishing glide -> RAZOR-SHARP OLED TV, vases & floor planks!
    ( 6.45, (-1.72,  14.05,  0.60), 'smooth'), # Smooth sweeping S-curve to left side -> HERO-FRAMING sculpted arched-slat MV bed!
    ( 6.95, (-1.75,  14.40,  0.62), 'smooth'), # Settled hero hold showcasing bed, duvet, nightstands, glowing lamp & cosmos table!
    ( 8.65, (-0.95,  17.45,  0.52), 'smooth'), # Gliding smoothly past sculpted bed & lathed cosmos pedestal table toward balcony!
    ( 9.95, (-0.18,  19.65,  0.70), 'smooth'), # Flowing onto balcony axis framing dark curtains, neon canyon & mint butterflies!
    (11.02, ( 0.08,  20.65,  0.78), 'smooth'), # Step 0 (0 deg): Continuous forward glide through world-anchored "Kimi ni"!
    (11.88, (-0.16,  21.65,  0.82), 'smooth'),
    (12.30, (-0.12,  22.70,  0.86), 'smooth'), # TURN 1 (0 -> -90 deg): Continuous forward flow through world-anchored "shika"!
    (12.76, ( 0.02,  23.65,  0.88), 'smooth'),
    (13.20, (-0.14,  25.25,  0.94), 'smooth'), # TURN 2 (-90 -> -180 deg): Gliding out over balcony through upside-down "mienai"!
    (13.84, (-0.28,  26.55,  0.98), 'smooth'),
    (14.34, ( 0.85,  32.60,  3.25), 'smooth'), # TURN 3 (-180 -> -270 deg): Open canyon corridor -> DEAD-CENTER "Nanika wo" + uncropped BB L!
    (14.84, ( 0.55,  33.80,  3.35), 'smooth'),
    (15.32, (-0.85,  48.80,  1.25), 'smooth'), # TURN 4 (-270 -> -360 = 0 deg!): Full 360 complete -> forward glide through "mitsumeru"!
    (15.80, (-0.42,  50.55,  1.38), 'smooth'),
    (15.98, (-2.65,  59.40,  1.48), 'smooth'), # Horizontal 65-deg lateral orbit around Ruby-Crimson "kimi ga" (+ MV Calendar facade!)
    (16.56, ( 2.35,  60.15,  1.48), 'smooth'),
    (16.78, ( 1.15,  63.40,  0.28), 'smooth'), # Low-angle hero tilt-up: Permanent Crown Billboard LEFT + Crimson "kirai da" RIGHT!
    (17.16, ( 0.92,  64.25,  0.56), 'smooth'),
    (17.44, ( 0.15,  66.60,  4.20), 'cut'),    # Clean climb directly into backlit Sakura Dawn rooftop (ZERO blank cream gap!)
    # E. Dawn Rooftop (17.48..22.20s): 5 Distinct Non-Repetitive Architectural Compositions + Rising Mint Butterflies!
    (17.48, (-1.25,  86.80,  8.60), 'smooth'), # Early high Sakura Dawn crane reveal so 17.46..17.70s is alive with architecture!
    (17.72, (-1.15,  88.20,  7.20), 'smooth'), # 1. Top-Down Crane Descent (Pastel Rooftop MV Left + "Mitorete" Right)
    (18.06, (-0.85,  91.20,  3.05), 'smooth'),
    (18.46, (-0.88,  91.85,  3.05), 'smooth'),
    (18.68, (-1.15,  94.80,  2.96), 'smooth'), # 2. Side-Tracking Fence Parallax ("iru ka no")
    (19.50, ( 2.35,  95.80,  2.98), 'smooth'),
    (19.74, ( 1.45,  96.80,  0.98), 'smooth'), # 3. Low-Angle Rooftop Deck Skim ("you na,")
    (20.28, ( 1.75,  98.10,  1.46), 'smooth'),
    (20.46, ( 1.85,  99.85,  2.55), 'smooth'), # 4. 3D Diagonal Orbit arriving into sharp settled drift ("koi suru" + Right LED Tower!)
    (20.78, ( 3.40, 101.10,  3.22), 'smooth'),
    (21.18, ( 3.72, 101.55,  3.30), 'smooth'),
    (21.44, ( 3.15, 102.00,  2.68), 'smooth'), # 5. Wide Pull-Back & High Skyward Tilt-Up Finale (+26 deg pure sakura sky!)
    (22.20, ( 2.35,  99.40,  2.86), 'smooth'),
]

CAM_LOOK_KEYS = [
    ( 0.00, ( 0.00, -1.75, -0.45), 'smooth'),
    ( 0.85, ( 0.00, -1.30, -0.34), 'smooth'),
    ( 1.92, ( _btn_world.x, _btn_world.y, _btn_world.z), 'smooth'),
    ( 2.18, ( _btn_world.x, _btn_world.y, _btn_world.z), 'smooth'),
    ( 2.72, ( _scr_world.x, _scr_world.y, _scr_world.z), 'smooth'),
    ( 3.24, ( _scr_world.x, _scr_world.y, _scr_world.z), 'smooth'),
    ( 3.60, ( _scr_world.x, _scr_world.y, _scr_world.z), 'cut'),
    # 1 UNBROKEN CONTINUOUS S-CURVE LOOK PATH (Calm Sharp OLED TV -> Smooth Sweep to Sculpted MV Bed -> Cosmos Pedestal -> Balcony!)
    ( 3.64, (-2.55, 16.65,  0.00), 'smooth'),
    ( 4.65, (-2.38, 16.75,  0.00), 'smooth'),
    ( 6.45, ( 2.15, 17.45, -0.32), 'smooth'),
    ( 6.95, ( 2.12, 17.65, -0.30), 'smooth'),
    ( 8.65, ( 0.95, 22.05, -0.08), 'smooth'),
    ( 9.95, (-0.08, 27.50,  0.80), 'smooth'),
    # FAR-AHEAD WORLD-ANCHORED SIGHTLINES (NEVER pinned to exact lyric center -> ZERO HUD-lock "melawan arus"!)
    (11.02, (-0.15, 29.80,  0.86), 'smooth'),
    (11.88, (-0.05, 32.20,  0.86), 'smooth'),
    (12.30, ( 0.12, 34.80,  0.88), 'smooth'),
    (12.76, ( 0.15, 37.20,  0.90), 'smooth'),
    (13.20, (-0.22, 39.50,  0.96), 'smooth'),
    (13.84, (-0.32, 42.20,  0.98), 'smooth'),
    (14.34, (-3.35,  51.40,  5.45), 'smooth'), # Corridor sightline: 100% uncropped BB L top band + DEAD-CENTER open-sky "Nanika wo"!
    (14.84, (-3.45,  52.60,  5.55), 'smooth'),
    (15.32, ( 0.75, 62.00,  2.05), 'smooth'),
    (15.80, ( 0.85, 64.50,  2.15), 'smooth'),
    (15.98, ( 0.10, 65.40,  1.52), 'smooth'),
    (16.56, ( 0.25, 66.20,  1.56), 'smooth'),
    (16.78, ( 0.10, 72.50,  2.08), 'smooth'),
    (17.16, ( 0.10, 74.00,  2.18), 'smooth'),
    (17.44, ( 0.00, 76.00,  9.20), 'cut'),
    (17.48, (-1.65, 96.40,  2.15), 'smooth'),
    (17.72, (-1.65, 97.20,  2.40), 'smooth'),
    (18.06, (-1.65, 99.50,  3.18), 'smooth'),
    (18.46, (-1.65,101.00,  3.20), 'smooth'),
    (18.68, ( 1.85,103.50,  3.12), 'smooth'),
    (19.50, ( 2.45,104.50,  3.12), 'smooth'),
    (19.74, ( 2.30,105.50,  3.35), 'smooth'),
    (20.28, ( 2.55,106.80,  3.38), 'smooth'),
    (20.46, ( 6.50,108.50,  3.35), 'smooth'),
    (20.78, ( 6.82,108.50,  3.35), 'smooth'),
    (21.18, ( 6.95,109.20,  3.38), 'smooth'),
    (21.44, ( 3.60,109.20,  7.08), 'smooth'),
    (22.20, ( 3.60,109.20,  7.55), 'smooth'),
]

CAM_ROLL_KEYS = [
    ( 0.00,    -2.0, 'smooth'),
    ( 0.85,     0.0, 'smooth'),
    ( 1.92,     0.0, 'smooth'),
    ( 3.60,     0.0, 'cut'),
    ( 3.64,     0.0, 'smooth'),
    (11.02,     0.0, 'smooth'),
    (11.88,     0.0, 'smooth'),  # 0 deg ("Kimi ni")
    (12.30,    -8.5, 'smooth'),  # Anti-dizzy expressive canted roll (-8.5 deg, strictly within [-12, +12]) ("shika")
    (12.76,    -8.5, 'smooth'),
    (13.20,    +9.0, 'smooth'),  # Anti-dizzy expressive canted roll (+9.0 deg, ZERO upside-down vertigo!) ("mienai")
    (13.84,    +9.0, 'smooth'),
    (14.34,    -9.5, 'smooth'),  # Anti-dizzy expressive canted roll (-9.5 deg) ("Nanika wo")
    (14.84,    -9.5, 'smooth'),
    (15.32,     0.0, 'smooth'),  # Clean return to 0 deg level ("mitsumeru")
    (15.80,     0.0, 'smooth'),
    (15.98,     0.0, 'smooth'),  # ZERO ROLL from here onward (matches Act II 0.0 deg seam!)
    (22.20,     0.0, 'smooth'),
]

CAM_LENS_KEYS = [
    ( 0.00, 34.0, 'smooth'),
    ( 0.85, 36.0, 'smooth'),
    ( 1.92, 54.0, 'smooth'),
    ( 2.18, 54.0, 'smooth'),
    ( 2.72, 38.0, 'smooth'),
    ( 3.24, 38.5, 'smooth'),
    ( 3.60, 52.0, 'cut'),
    ( 3.64, 26.0, 'smooth'),
    ( 4.65, 26.0, 'smooth'),
    ( 6.45, 23.5, 'smooth'),
    ( 6.95, 23.5, 'smooth'),
    ( 8.65, 26.0, 'smooth'),
    ( 9.95, 29.0, 'smooth'),
    (11.02, 31.0, 'smooth'),
    (13.84, 30.0, 'smooth'),
    (14.34, 20.0, 'smooth'),
    (14.84, 20.0, 'smooth'),
    (15.32, 25.0, 'smooth'),
    (15.80, 25.0, 'smooth'),
    (15.98, 29.0, 'smooth'),
    (16.56, 29.0, 'smooth'),
    (16.78, 27.0, 'smooth'),
    (17.16, 27.0, 'smooth'),
    (17.44, 24.0, 'cut'),
    (17.48, 25.0, 'smooth'),
    (17.72, 26.0, 'smooth'),
    (18.06, 26.0, 'smooth'),
    (18.46, 26.0, 'smooth'),
    (18.68, 31.0, 'smooth'),
    (19.50, 31.0, 'smooth'),
    (19.74, 28.0, 'smooth'),
    (20.46, 26.0, 'smooth'),
    (20.78, 26.0, 'smooth'),
    (21.18, 26.0, 'smooth'),
    (21.44, 30.0, 'smooth'),
    (22.20, 28.0, 'smooth'),
]

# Apply exact V13 World-Anchored 3D Positions & Camera-Aligned Orientations to ALL 12 Act I 3D Phrases!
_phrase_lock_specs = [
    (p_L01a,   (-0.18,  24.60, 0.86), 11.45,   8.0, -2.0),  # 0 deg (physically anchored in balcony portal!)
    (p_L01b,   ( 0.08,  26.90, 0.88), 12.50,  -6.0, -2.0),  # -90 deg (physically anchored outside balcony -> 1:1 3D parallax!)
    (p_L01c,   (-0.22,  29.90, 0.94), 13.45,   6.0, -2.0),  # -180 deg upside-down skyline (world-anchored!)
    (p_L02a,   ( 0.22,  37.00, 3.74), 14.55,  -4.0, -2.0),  # -270 deg DEAD-CENTER HERO (u=[0.26,0.76], v=[0.40,0.55]) + ZERO wall overlap + uncropped BB L!
    (p_L02b,   (-0.95,  55.60, 1.50), 15.52,   8.0, -3.0),  # -360 deg = 0 deg (Split Left vs Permanent BB R!)
    (p_L02c_1, ( 0.00,  64.60, 1.50), 16.28,   0.0, -2.0),  # Horizontal 65-deg orbit hero center (+ MV Calendar facade!)
    (p_L02c_2, ( 1.72,  69.20, 1.48), 16.95, -10.0, -3.0),  # Low-angle tilt-up RIGHT (clear of blade sign & crown -> casts real shadow onto facade!)
    (p_L03a_1, (-0.25,  97.20, 3.82), 18.22, -10.0, -3.0),  # Dawn Crane Split RIGHT (cleanly above bulkhead & fence!)
    (p_L03a_2, ( 2.15, 100.40, 3.54), 19.08,   0.0, -2.0),  # Side-Tracking Fence Parallax (cleanly above bulkhead & fence!)
    (p_L03a_3, ( 2.40, 103.20, 3.32), 20.00,   8.0, -3.0),  # Low-angle deck skim pitching up into sunrise sky!
    (p_L03b_1, ( 4.22, 106.40, 3.92), 20.92,   8.0, -2.0),  # Diagonal Orbit Split LEFT (cleanly above bulkhead & inside left margin!)
    (p_L03b_2, ( 3.55, 109.20, 7.12), 21.75,  -6.0, -2.0),  # Wide Pull-Back & Skyward Tilt-Up Poetic Finale ("you na")!
]
for _p_ent, _p_loc, _t_hold, _eyaw, _epitch in _phrase_lock_specs:
    _p_ent["root"].location = _p_loc
    _cp = eval_keyed_spline(CAM_POS_KEYS,  _t_hold, vec=True)
    _cl = eval_keyed_spline(CAM_LOOK_KEYS, _t_hold, vec=True)
    _cr = eval_keyed_spline(CAM_ROLL_KEYS, _t_hold, vec=False)
    orient_phrase_to_cam_lock(_p_ent["root"], _cp, _cl, _cr, extra_yaw_deg=_eyaw, extra_pitch_deg=_epitch)
for _rp, _dz_sub in ((p_L03a_1, 0.14), (p_L03a_2, 0.12), (p_L03b_1, 0.14)):
    if _rp.get("id_obj"):
        _rp["id_obj"].location.z += _dz_sub

scene.frame_start = 0
scene.frame_end = TOTAL_FRAMES
prev_cam_euler = None
for fr in range(0, TOTAL_FRAMES + 2):
    t = fr / FPS
    pos  = eval_keyed_spline(CAM_POS_KEYS, t, vec=True)
    look = eval_keyed_spline(CAM_LOOK_KEYS, t, vec=True)
    roll = math.radians(eval_keyed_spline(CAM_ROLL_KEYS, t, vec=False))
    lens = eval_keyed_spline(CAM_LENS_KEYS, t, vec=False)
    fwd = (look - pos).normalized()
    rot_m = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(roll, 4, 'Z')
    # CRITICAL EULER CONTINUITY: passing prev_cam_euler eliminates +/-180 deg single-frame 360-deg wrap streaks in Cycles motion blur!
    eul = rot_m.to_euler('XYZ', prev_cam_euler) if prev_cam_euler is not None else rot_m.to_euler('XYZ')
    prev_cam_euler = eul.copy()
    cam_obj.location = pos
    cam_obj.rotation_euler = eul
    cam_data.lens = lens
    cam_data.dof.focus_distance = max(1.2, (look - pos).length)
    cam_obj.keyframe_insert("location", frame=fr)
    cam_obj.keyframe_insert("rotation_euler", frame=fr)
    cam_data.keyframe_insert("lens", frame=fr)
    cam_data.dof.keyframe_insert("focus_distance", frame=fr)

def set_clip_tex(slab, clip_name, local_t_sec):
    n_max = CLIP_COUNTS.get(clip_name, 1)
    idx = (int(round(max(0.0, local_t_sec) * 24.0)) % max(1, n_max)) + 1
    fp = os.path.join(MV_CLIPS_DIR, clip_name, f"f_{idx:04d}.jpg")
    swap_image_node_file(slab["tex"], fp, colorspace='sRGB')

def eval_dynamic_props(fr):
    t = fr / FPS
    scene.frame_set(fr)

    in_cut_seam = (3.58 <= t <= 3.68) or (17.42 <= t <= 17.52)
    in_roll_turn = (
        (11.86 <= t <= 12.32) or (12.74 <= t <= 13.22) or
        (13.82 <= t <= 14.36) or (14.82 <= t <= 15.34)
    )
    in_spinner_hold = (2.60 <= t <= 3.32)
    scene.render.use_motion_blur = ALLOW_MB and (not in_cut_seam) and (not in_spinner_hold)
    # Controlled shutter during smooth turns eliminates radial smudge; ZERO camera blur on settled white spinner!
    in_sharp_settle = (20.72 <= t <= 21.22) or (3.64 <= t <= 10.98)
    scene.render.motion_blur_shutter = 0.16 if in_roll_turn else (0.20 if in_sharp_settle else 0.34)

    # Crisp balanced DOF: creamy bokeh on MacBook studio, f/6.2 on rooftop so lyrics + subtitles + distant LED towers stay razor-sharp!
    cam_data.dof.use_dof = True
    if t < 3.62:
        cam_data.dof.aperture_fstop = 4.6
    elif t < 13.90:
        cam_data.dof.aperture_fstop = 4.4
    elif t < 17.46:
        cam_data.dof.aperture_fstop = 5.4
    else:
        cam_data.dof.aperture_fstop = 6.2

    # Smooth 0.28s interior light ramp across 3.60..3.88s (eliminates 03.62s->03.75s exposure snap; 100% full energy at >=3.88s!)
    apt_ramp = smootherstep((t - 3.60) / 0.28) if (3.60 <= t < 3.92) else (1.0 if t >= 3.92 else 0.0)
    for _ld, _base_e in APT_LIGHTS_BASE:
        _ld.energy = _base_e * apt_ramp

    # Typography lights + Real World-Space Moon/Dawn Sun Lights casting true physical shadows onto world & 3D text!
    u_tl = smootherstep((t - 10.96) / 0.25)
    for lo in (L_TYPO_KEY, L_TYPO_RIM, L_TYPO_WARM):
        lo.hide_render = (u_tl < 0.01)
    u_ms = smootherstep((t - 10.60) / 0.45) * (1.0 - smootherstep((t - 17.24) / 0.24))
    L_WORLD_MOON.hide_render = (t < 10.60) or (t >= 17.46) or (u_ms < 0.005)
    L_WORLD_MOON.data.energy = 2.4 * u_ms
    L_WORLD_DAWN_SUN.hide_render = (t < 17.46)
    u_dsun = smootherstep((t - 17.46) / 0.30) if t >= 17.46 else 0.0
    L_WORLD_DAWN_SUN.data.energy = lerp(0.85, 3.80, u_dsun)
    # Unobstructed sub-lintel raking balcony key/rim across 10.96..13.25s so 05/06 match 07's bright key vs deep shadow!
    u_bal = 1.0 - smootherstep((t - 12.75) / 0.50)
    L_TYPO_KEY.location = vlerp((-3.8, 3.2, -2.2), (-1.10, 0.95, -2.95), u_bal)
    L_TYPO_KEY.rotation_euler = (math.radians(lerp(-26.0, -30.0, u_bal)), math.radians(lerp(-50.0, -38.0, u_bal)), 0.0)
    L_TYPO_KEY.data.size = lerp(0.90, 0.65, u_bal)
    L_TYPO_KEY.data.size_y = lerp(0.90, 0.65, u_bal)
    L_TYPO_RIM.location = vlerp((4.6, 0.4, -4.4), (1.35, -0.35, -3.85), u_bal)
    if t >= 17.46:
        L_TYPO_KEY.data.energy = 95.0;  L_TYPO_KEY.data.color = (1.0, 0.88, 0.76)
        L_TYPO_RIM.data.energy = 55.0;  L_TYPO_RIM.data.color = (0.76, 0.88, 1.0)
        L_TYPO_WARM.data.energy = 0.0
    else:
        L_TYPO_KEY.data.energy = lerp(420.0, 125.0, u_bal) * u_tl; L_TYPO_KEY.data.color = (0.92, 0.96, 1.0)
        L_TYPO_RIM.data.energy = lerp(75.0,   26.0, u_bal) * u_tl; L_TYPO_RIM.data.color = (1.0, 0.36, 0.68)
        L_TYPO_WARM.data.energy = 0.0

    # 100% PERMANENT PHYSICAL BILLBOARDS + ZERO BLANK GAP AT 17.46s (city_root hands straight off to sky_root!)
    set_tree_vis(yt_stage,  t < 3.62)
    set_tree_vis(apt_root,  3.62 <= t < 14.05)
    set_tree_vis(city_root, 3.62 <= t < 17.46)
    set_tree_vis(sky_root,  t >= 17.46)

    # Dual-Ray World Control: Clean Studio Reflection in Zone 0 (ZERO golden Shanghai glare!) + EXR HDRIs in Zones 1..3!
    if t < 3.62:
        mix_studio.inputs["Fac"].default_value = 1.0
        mix_ref.inputs["Fac"].default_value = 0.0
        rmp_sky.color_ramp.elements[0].color = (0.002, 0.003, 0.006, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.004, 0.005, 0.012, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.002, 0.003, 0.007, 1.0)
        cld_mix.inputs[7].default_value = (0.004, 0.005, 0.010, 1.0)
        bg_cam.inputs["Strength"].default_value = 0.85
    elif t < 17.24:
        mix_studio.inputs["Fac"].default_value = 0.0
        bg_ref_n.inputs["Strength"].default_value = 1.25
        # OFFICIAL MV ROYAL-COBALT NIGHT SKY + SOFT SAKURA-ROSE TWILIGHT CLOUD WISPS!
        mix_ref.inputs["Fac"].default_value = 0.0
        rmp_sky.color_ramp.elements[0].color = (0.036, 0.088, 0.300, 1.0)  # Electric Royal-Cobalt horizon (#2142A8)!
        rmp_sky.color_ramp.elements[1].color = (0.014, 0.036, 0.155, 1.0)  # Deep Royal-Indigo mid-sky (#162F8A)
        rmp_sky.color_ramp.elements[2].color = (0.004, 0.012, 0.058, 1.0)  # Midnight Navy zenith (#0A1752)
        cld_mix.inputs[7].default_value = (0.34, 0.14, 0.24, 1.0)          # Subtle Coral-Rose MV twilight clouds!
        bg_cam.inputs["Strength"].default_value = 1.30
    elif t < 17.72:
        mix_studio.inputs["Fac"].default_value = 0.0
        u_sw = smootherstep((t - 17.24) / 0.48)
        mix_ref.inputs["Fac"].default_value = u_sw
        rmp_sky.color_ramp.elements[0].color = (lerp(0.036, 1.00, u_sw), lerp(0.088, 0.48, u_sw), lerp(0.300, 0.56, u_sw), 1.0)
        rmp_sky.color_ramp.elements[1].color = (lerp(0.014, 1.00, u_sw), lerp(0.036, 0.78, u_sw), lerp(0.155, 0.84, u_sw), 1.0)
        rmp_sky.color_ramp.elements[2].color = (lerp(0.004, 0.28, u_sw), lerp(0.012, 0.56, u_sw), lerp(0.058, 0.96, u_sw), 1.0)
        cld_mix.inputs[7].default_value = (lerp(0.34, 1.00, u_sw), lerp(0.14, 0.94, u_sw), lerp(0.24, 0.90, u_sw), 1.0)
        bg_cam.inputs["Strength"].default_value = lerp(1.30, 1.65, u_sw)
    else:
        mix_studio.inputs["Fac"].default_value = 0.0
        # TRUE LUMINOUS WARM PEACH-SAKURA HORIZON -> PALE MORNING BLUE ZENITH + SUNLIT CLOUDS (ZERO FLAT GREY!)
        mix_ref.inputs["Fac"].default_value = 1.0
        rmp_sky.color_ramp.elements[0].color = (1.00, 0.48, 0.56, 1.0)     # Rich sunlit sakura-peach sunrise glow!
        rmp_sky.color_ramp.elements[1].color = (1.00, 0.78, 0.84, 1.0)     # Soft luminous apricot-blush mid-sky!
        rmp_sky.color_ramp.elements[2].color = (0.28, 0.56, 0.96, 1.0)     # Crisp morning cerulean blue zenith!
        cld_mix.inputs[7].default_value = (1.00, 0.94, 0.90, 1.0)          # Warm sunlit cream cloud wisps!
        bg_cam.inputs["Strength"].default_value = 1.65

    # Camera Veil (soft black aperture cut + delicate translucent rose-gold sunrise mist at 17.46s - ZERO blank opaque cream wall!)
    if 3.52 <= t <= 3.86:
        va = smootherstep((t - 3.52) / 0.10) * (1.0 - smootherstep((t - 3.62) / 0.24)) * 0.78
        v_rad_on.outputs[0].default_value = 0.0
        v_em.inputs["Strength"].default_value = 1.0
        v_al.outputs[0].default_value = va
        veil_quad.hide_render = (va < 0.005)
    elif 17.34 <= t <= 17.66:
        va = smootherstep((t - 17.34) / 0.12) * (1.0 - smootherstep((t - 17.46) / 0.20))
        v_rad_on.outputs[0].default_value = 1.0
        v_em.inputs["Strength"].default_value = 1.35
        v_al.outputs[0].default_value = va * 0.34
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

    # DIEGETIC ARCHITECTURAL MV PLAYBACK (100% Permanent Grounded TV + Permanent Canyon Billboards + Left & Right Pastel Dawn Towers!)
    if 3.62 <= t < 14.05:
        set_clip_tex(mv_apt, "apt", max(0.0, t - 3.62))
    if 3.62 <= t < 17.46:
        set_clip_tex(bb_canyon_L,     "city_1" if t < 14.40 else "city_2", max(0.0, t - 10.00))
        set_clip_tex(bb_canyon_R,     "city_3" if t < 15.40 else "city_4", max(0.0, t - 11.00))
        set_clip_tex(bb_canyon_crown, "city_5" if t < 17.00 else "city_6", max(0.0, t - 12.00))
    if t >= 17.46:
        rc_l = "roof_2" if t < 19.20 else "roof_1"
        rc_r = "roof_4" if t < 21.10 else "roof_3"
        set_clip_tex(bb_roof_left,  rc_l, max(0.0, t - 17.46))
        set_clip_tex(bb_roof_right, rc_r, max(0.0, t - 17.46))

    # Animate Official MV Luminous Pastel-Mint 3D Butterflies!
    if 3.62 <= t < 17.46:
        animate_mv_butterflies(canyon_butterflies, t, t_ref=11.0)
    if t >= 17.46:
        animate_mv_butterflies(roof_butterflies, t, t_ref=17.72)

    # V13 NON-SCRAMBLING, FLOW-ALIGNED, WORLD-ANCHORED 3D KINETIC LYRICS (ZERO "sih k" scramble, ZERO anti-flow exits!)
    def run_beat(ent, t_min, t_max, style='hinge_flip', ent_dur=0.40, exit_dur=0.18):
        if t_min <= t < t_max:
            animate_sculpted_phrase(ent, t, style=style, t_min=t_min, t_max=t_max, ent_dur=ent_dur, exit_dur=exit_dur)
        else:
            set_tree_vis(ent["root"], False)

    run_beat(p_L01a,   10.98, 12.10, 'hinge_flip',    0.42, 0.18)
    run_beat(p_L01b,   12.10, 12.78, 'wave_cascade',  0.34, 0.16)
    run_beat(p_L01c,   12.78, 13.94, 'slam_drop',     0.40, 0.20)
    run_beat(p_L02a,   13.94, 14.94, 'slam_drop',     0.40, 0.18)
    run_beat(p_L02b,   14.94, 15.84, 'depth_rush',    0.40, 0.18)
    run_beat(p_L02c_1, 15.84, 16.60, 'wave_cascade',  0.34, 0.16)
    run_beat(p_L02c_2, 16.60, 17.36, 'ribbon_arc',    0.38, 0.18)
    run_beat(p_L03a_1, 17.70, 18.48, 'monolith_rise', 0.40, 0.16)
    run_beat(p_L03a_2, 18.48, 19.56, 'hinge_flip',    0.42, 0.18)
    run_beat(p_L03a_3, 19.56, 20.36, 'monolith_rise', 0.36, 0.16)
    run_beat(p_L03b_1, 20.36, 21.24, 'ribbon_arc',    0.38, 0.16)
    run_beat(p_L03b_2, 21.24, 22.35, 'monolith_rise', 0.44, 0.22)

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
    print("=== ACT I CYCLES RESTORED MATHEMATICAL 3D FRAMING & BUGFIX PROBE ===", flush=True)
    stool_exists = ("MVPedestalStool" in bpy.data.objects)
    max_roll_deg = max(abs(r) for _, r, _ in CAM_ROLL_KEYS)
    print(f"[AUDIT] MVPedestalStool_present={stool_exists} (expected False) | max_roll_deg={max_roll_deg:.1f} (expected <=12.0)", flush=True)
    probe_targets = [
        ( 0.45, "01 MacBk", None,     ("MacBook", laptop_root)),
        ( 4.10, "03 MVTV",  None,     ("MVTV",    mv_apt["root"])),
        (11.30, "05 L01a",  p_L01a,   None),
        (12.35, "06 L01b",  p_L01b,   None),
        (13.45, "07 L01c",  p_L01c,   None),
        (14.55, "08 L02a",  p_L02a,   ("BBL",     bb_canyon_L["root"])),
        (15.52, "08b L02b", p_L02b,   ("BBR",     bb_canyon_R["root"])),
        (16.28, "08c L02c1",p_L02c_1, None),
        (16.95, "09 L02c2", p_L02c_2, ("Crown",   bb_canyon_crown["root"])),
        (17.50, "09b Seam", None,     ("RoofL",   bb_roof_left["root"])),
        (18.22, "10 L03a1", p_L03a_1, None),
        (19.08, "10b L03a2",p_L03a_2, None),
        (20.00, "10c L03a3",p_L03a_3, None),
        (20.92, "11 L03b1", p_L03b_1, ("RoofR",   bb_roof_right["root"])),
        (21.75, "12 L03b2", p_L03b_2, None),
    ]
    all_ok = (not stool_exists) and (max_roll_deg <= 12.01)
    for ts_s, lbl, p_ent, extra in probe_targets:
        fr = int(round(ts_s * FPS))
        eval_dynamic_props(fr)
        bpy.context.view_layer.update()
        msg = f"[{lbl:9s} t={ts_s:5.2f}s lens={cam_data.lens:4.1f}mm veilA={v_al.outputs[0].default_value:.2f}]"
        if p_ent is not None:
            rom_pts = []
            for ce in p_ent["chars"]:
                rom_pts.extend(_world_verts(ce["obj"]))
            r_u = [world_to_camera_view(scene, cam_obj, p).x for p in rom_pts]
            r_v = [world_to_camera_view(scene, cam_obj, p).y for p in rom_pts]
            ok_u = (min(r_u) > 0.03 and max(r_u) < 0.97)
            ok_v = (min(r_v) > 0.12 and max(r_v) < 0.90)
            msg += f" ROM u[{min(r_u):.2f},{max(r_u):.2f}] v[{min(r_v):.2f},{max(r_v):.2f}]"
            if not (ok_u and ok_v):
                msg += " !!WARN_CLIP!!"
                all_ok = False
        if extra is not None:
            enm, eobj = extra
            ebb = _proj_bbox_2d(eobj)
            if ebb:
                msg += f" | {enm} vis={not eobj.hide_render} u[{ebb[0]:.2f},{ebb[1]:.2f}] v[{ebb[2]:.2f},{ebb[3]:.2f}] z={ebb[4]:.1f}m"
        if abs(ts_s - 17.50) < 0.01:
            if sky_root.hide_render or v_al.outputs[0].default_value > 0.45:
                msg += " !!WARN_SEAM_BLANK!!"
                all_ok = False
        print(msg, flush=True)
    print(f"=== ACT I PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)

elif MODE in ("stills", "hero"):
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
