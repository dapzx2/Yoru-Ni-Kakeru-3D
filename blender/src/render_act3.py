import bpy
import bmesh
import math
import os
import sys
import time
from pathlib import Path
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
from bpy_extras.object_utils import world_to_camera_view

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from world import (
    clamp01, lerp, vlerp, smootherstep, ease_out_expo, cubic_bezier_ease,
    build_am_buttery_track, orient_phrase_to_cam_lock, link_obj, set_tree_vis,
    build_sculpted_3d_phrase, animate_sculpted_phrase, animate_mv_butterflies,
    configure_cycles_colab, apply_glare_safe, is_valid_png_file, swap_image_node_file, purge_unused_images,
)
from act3_world import (
    build_apple_music_studio,
    build_sunset_rooftop_fall,
    animate_sunset_fall,
    build_dark_teal_bedroom_sanctuary,
)

# ---------------------------------------------------------------------------
# CLI INTERFACE (COLAB T4 CYCLES NATIVE, RESUME-SAFE CHUNKS & --out-dir)
# ---------------------------------------------------------------------------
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
AM_SING_DIR  = str(BLENDER_DIR / "assets" / "textures" / "am_sing_frames")
HERO_DIR     = str(Path(OUT_DIR_OVERRIDE).resolve()) if (OUT_DIR_OVERRIDE and MODE in ("stills", "hero")) else str(PROJ / "renders" / "act3" / "hero")
SEQ_DIR      = str(Path(OUT_DIR_OVERRIDE).resolve()) if (OUT_DIR_OVERRIDE and MODE == "seq") else str(PROJ / "renders" / "act3" / "sequence")
os.makedirs(HERO_DIR, exist_ok=True)
os.makedirs(SEQ_DIR, exist_ok=True)

CLIP_COUNTS = {
    nm: len([x for x in os.listdir(os.path.join(MV_CLIPS_DIR, nm)) if x.endswith(".jpg")])
    for nm in os.listdir(MV_CLIPS_DIR)
    if os.path.isdir(os.path.join(MV_CLIPS_DIR, nm))
}

AM_SING_KEYS = sorted(
    int(fn.replace("am_", "").replace(".jpg", ""))
    for fn in os.listdir(AM_SING_DIR)
    if fn.startswith("am_") and fn.endswith(".jpg")
) if os.path.isdir(AM_SING_DIR) else []

ACT3_START = 40.20
ACT3_END   = 67.50
TOTAL_FRAMES = int(round((ACT3_END - ACT3_START) * FPS))  # 655@24fps | 819@30fps | 1638@60fps

# ---------------------------------------------------------------------------
# HYPER-REALISTIC CYCLES PATH TRACING (COLAB T4 GPU + 16 TRANSPARENT BOUNCES!)
# ---------------------------------------------------------------------------
scene = bpy.context.scene
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

RCFG = configure_cycles_colab(
    scene, quality=QUALITY, fps=FPS, res_override=RES_OVERRIDE, samples_override=SAMPLES_OVERRIDE,
    max_bounces=6, diffuse_bounces=2, glossy_bounces=3, transmission_bounces=4,
    transparent_max_bounces=16, volume_bounces=0, sample_clamp_indirect=8.0, shutter_default=0.14,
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

if RCFG.get("use_compositor", True):
    scene.use_nodes = True
    cnt = scene.node_tree
    cnt.nodes.clear()
    c_rl = cnt.nodes.new("CompositorNodeRLayers")
    c_gl = cnt.nodes.new("CompositorNodeGlare")
    apply_glare_safe(c_gl, threshold=1.52, size=7, mix=-0.58)
    c_out = cnt.nodes.new("CompositorNodeComposite")
    cnt.links.new(c_rl.outputs["Image"], c_gl.inputs["Image"])
    cnt.links.new(c_gl.outputs["Image"], c_out.inputs["Image"])
else:
    scene.use_nodes = False

col = scene.collection

# ---------------------------------------------------------------------------
# ACT III V3 DUAL-RAY PROCEDURAL WORLD SHADER:
# - Fixed sky_map [-0.02 .. +0.48] so full gradient spans horizon to upper sky (0 clamped flat sky!)
# - Procedural sunset sun corona (active strictly in Zone 7A Sunset Rooftop)
# - Altitude-masked wispy sunset clouds & vertical freefall wind-rush streaks
# ---------------------------------------------------------------------------
world = bpy.data.worlds.new("Act3DualRayWorldV3")
scene.world = world
world.use_nodes = True
wnt = world.node_tree
wnt.nodes.clear()
w_out = wnt.nodes.new("ShaderNodeOutputWorld")
w_lp  = wnt.nodes.new("ShaderNodeLightPath")
w_tc  = wnt.nodes.new("ShaderNodeTexCoord")
w_sep = wnt.nodes.new("ShaderNodeSeparateXYZ")
wnt.links.new(w_tc.outputs["Generated"], w_sep.inputs["Vector"])

sky_map = wnt.nodes.new("ShaderNodeMapRange")
sky_map.clamp = True
sky_map.inputs["From Min"].default_value = -0.02
sky_map.inputs["From Max"].default_value =  0.48
sky_map.inputs["To Min"].default_value   =  0.0
sky_map.inputs["To Max"].default_value   =  1.0
wnt.links.new(w_sep.outputs["Z"], sky_map.inputs["Value"])

rmp_sky = wnt.nodes.new("ShaderNodeValToRGB")
rmp_sky.color_ramp.interpolation = 'EASE'
rmp_sky.color_ramp.elements[0].position = 0.00
rmp_sky.color_ramp.elements[0].color = (0.018, 0.022, 0.044, 1.0)
e_mid = rmp_sky.color_ramp.elements.new(0.42)
e_mid.color = (0.012, 0.016, 0.036, 1.0)
rmp_sky.color_ramp.elements[-1].position = 0.96
rmp_sky.color_ramp.elements[-1].color = (0.008, 0.010, 0.024, 1.0)
wnt.links.new(sky_map.outputs["Result"], rmp_sky.inputs["Fac"])

# Wispy clouds / vertical wind-rush streaks with toggleable altitude floor
cld_mp = wnt.nodes.new("ShaderNodeMapping")
cld_mp.inputs["Scale"].default_value = (1.6, 1.6, 16.0)
wnt.links.new(w_tc.outputs["Generated"], cld_mp.inputs["Vector"])
cld_ns = wnt.nodes.new("ShaderNodeTexNoise")
cld_ns.inputs["Scale"].default_value = 3.8
cld_ns.inputs["Detail"].default_value = 7.0
cld_ns.inputs["Roughness"].default_value = 0.56
wnt.links.new(cld_mp.outputs["Vector"], cld_ns.inputs["Vector"])
cld_rmp = wnt.nodes.new("ShaderNodeValToRGB")
cld_rmp.color_ramp.elements[0].position = 0.46; cld_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
cld_rmp.color_ramp.elements[1].position = 0.78; cld_rmp.color_ramp.elements[1].color = (0.52, 0.52, 0.52, 1.0)
wnt.links.new(cld_ns.outputs["Fac"], cld_rmp.inputs["Fac"])

cld_alt = wnt.nodes.new("ShaderNodeMapRange"); cld_alt.clamp = True; cld_alt.interpolation_type = 'SMOOTHSTEP'
cld_alt.inputs["From Min"].default_value = 0.02; cld_alt.inputs["From Max"].default_value = 0.14
wnt.links.new(w_sep.outputs["Z"], cld_alt.inputs["Value"])

cld_str_v = wnt.nodes.new("ShaderNodeValue"); cld_str_v.outputs[0].default_value = 0.0
cld_fac1 = wnt.nodes.new("ShaderNodeMath"); cld_fac1.operation = 'MULTIPLY'
cld_fac2 = wnt.nodes.new("ShaderNodeMath"); cld_fac2.operation = 'MULTIPLY'; cld_fac2.use_clamp = True
wnt.links.new(cld_rmp.outputs["Color"], cld_fac1.inputs[0])
wnt.links.new(cld_alt.outputs["Result"], cld_fac1.inputs[1])
wnt.links.new(cld_fac1.outputs["Value"], cld_fac2.inputs[0])
wnt.links.new(cld_str_v.outputs[0], cld_fac2.inputs[1])

cld_mix = wnt.nodes.new("ShaderNodeMix"); cld_mix.data_type = 'RGBA'
cld_mix.inputs[7].default_value = (0.90, 0.14, 0.34, 1.0)
wnt.links.new(cld_fac2.outputs["Value"], cld_mix.inputs[0])
wnt.links.new(rmp_sky.outputs["Color"], cld_mix.inputs[6])

# Procedural Sunset Sun Corona (low coral-gold glow behind parapet in Zone 7A Sunset Rooftop!)
sun_dir_n = wnt.nodes.new("ShaderNodeCombineXYZ")
_sd_v = Vector((-0.36, 0.90, 0.24)).normalized()
sun_dir_n.inputs["X"].default_value = _sd_v.x
sun_dir_n.inputs["Y"].default_value = _sd_v.y
sun_dir_n.inputs["Z"].default_value = _sd_v.z
sun_dot = wnt.nodes.new("ShaderNodeVectorMath"); sun_dot.operation = 'DOT_PRODUCT'
wnt.links.new(w_tc.outputs["Generated"], sun_dot.inputs[0])
wnt.links.new(sun_dir_n.outputs["Vector"], sun_dot.inputs[1])
sun_glow = wnt.nodes.new("ShaderNodeMapRange"); sun_glow.clamp = True; sun_glow.interpolation_type = 'SMOOTHSTEP'
sun_glow.inputs["From Min"].default_value = 0.84; sun_glow.inputs["From Max"].default_value = 0.996
wnt.links.new(sun_dot.outputs["Value"], sun_glow.inputs["Value"])
sun_pow = wnt.nodes.new("ShaderNodeMath"); sun_pow.operation = 'POWER'
sun_pow.inputs[1].default_value = 2.6
wnt.links.new(sun_glow.outputs["Result"], sun_pow.inputs[0])
sun_cor_v = wnt.nodes.new("ShaderNodeValue"); sun_cor_v.outputs[0].default_value = 0.0
sun_mul = wnt.nodes.new("ShaderNodeMath"); sun_mul.operation = 'MULTIPLY'
wnt.links.new(sun_pow.outputs["Value"], sun_mul.inputs[0])
wnt.links.new(sun_cor_v.outputs[0], sun_mul.inputs[1])
sun_add = wnt.nodes.new("ShaderNodeMix"); sun_add.data_type = 'RGBA'; sun_add.blend_type = 'ADD'
sun_add.inputs[7].default_value = (1.00, 0.54, 0.34, 1.0)
wnt.links.new(sun_mul.outputs["Value"], sun_add.inputs[0])
wnt.links.new(cld_mix.outputs[2], sun_add.inputs[6])

bg_cam = wnt.nodes.new("ShaderNodeBackground")
bg_cam.inputs["Strength"].default_value = 1.0
wnt.links.new(sun_add.outputs[2], bg_cam.inputs["Color"])

bg_ref = wnt.nodes.new("ShaderNodeBackground")
bg_ref.inputs["Strength"].default_value = 0.65
wnt.links.new(cld_mix.outputs[2], bg_ref.inputs["Color"])

mix_final = wnt.nodes.new("ShaderNodeMixShader")
wnt.links.new(w_lp.outputs["Is Camera Ray"], mix_final.inputs["Fac"])
wnt.links.new(bg_ref.outputs["Background"],  mix_final.inputs[1])
wnt.links.new(bg_cam.outputs["Background"],  mix_final.inputs[2])
wnt.links.new(mix_final.outputs["Shader"],   w_out.inputs["Surface"])

# ---------------------------------------------------------------------------
# CINEMA CAMERA + CYCLES-CLEAN LIGHT-LINKED TYPO SCULPT RIG
# ---------------------------------------------------------------------------
cam_data = bpy.data.cameras.new("Act3CinemaCam")
cam_data.lens = 32.0
cam_data.sensor_width = 36.0
cam_data.clip_start = 0.04
cam_data.clip_end = 360.0
cam_data.dof.use_dof = True
cam_data.dof.aperture_fstop = 5.6
cam_data.dof.aperture_blades = 7
cam_data.dof.focus_distance = 5.0
cam_obj = bpy.data.objects.new("Act3CinemaCam", cam_data)
link_obj(cam_obj, col)
scene.camera = cam_obj

def add_area_rig(name, loc, rot, sx, sy, energy, color):
    ld = bpy.data.lights.new(name, type='AREA')
    ld.shape = 'RECTANGLE'; ld.size = sx; ld.size_y = sy
    ld.energy = energy; ld.color = color; ld.use_shadow = False
    lo = bpy.data.objects.new(name, ld)
    lo.location = loc; lo.rotation_euler = rot
    lo.visible_camera = False
    lo.visible_glossy = False
    link_obj(lo, col); lo.parent = cam_obj
    return lo

typo_col = bpy.data.collections.new("TypoOnlyCol")
scene.collection.children.link(typo_col)

L_TYPO_KEY = add_area_rig("TypoKey", (-3.4, 3.0, -2.0), (math.radians(-26), math.radians(-48), 0), 1.10, 1.00, 290.0, (0.94, 0.98, 1.0))
L_TYPO_RIM = add_area_rig("TypoRim", ( 4.4, 0.4, -4.2), (math.radians( -8), math.radians(108), 0), 1.50, 1.20,  85.0, (1.00, 0.28, 0.58))
for _tl in (L_TYPO_KEY, L_TYPO_RIM):
    _tl.light_linking.receiver_collection = typo_col

# ---------------------------------------------------------------------------
# STRICTLY 2 OFFICIAL PROJECT FONTS ONLY!
# ---------------------------------------------------------------------------
FONT_SERIF = bpy.data.fonts.load(os.path.join(FONT_DIR, "ShipporiMincho-ExtraBold.ttf"))
FONT_SANS  = bpy.data.fonts.load(os.path.join(FONT_DIR, "PlusJakartaSans-ExtraBold.ttf"))

# ---------------------------------------------------------------------------
# BUILD ALL 3 ACT III V3 ENVIRONMENTS
# ---------------------------------------------------------------------------
am_init_p = os.path.join(AM_SING_DIR, f"am_{AM_SING_KEYS[0]:04d}.jpg") if AM_SING_KEYS else os.path.join(TEX_DIR, "am_base_hd.png")

z6_am   = build_apple_music_studio(col, CC0_DIR, TEX_DIR)
z7_sun  = build_sunset_rooftop_fall(col, CC0_DIR, TEX_DIR)
z8_room = build_dark_teal_bedroom_sanctuary(col, CC0_DIR, TEX_DIR, MV_CLIPS_DIR, am_init_p)

# ---------------------------------------------------------------------------
# CAMERA TRANSITION VEIL (CYCLES-CLEAN: invisible to shadow/diffuse/glossy!)
# ---------------------------------------------------------------------------
bm_fl = bmesh.new(); bmesh.ops.create_grid(bm_fl, x_segments=1, y_segments=1, size=2.0)
uv_fl = bm_fl.loops.layers.uv.new("UVMap")
for f in bm_fl.faces:
    for lp in f.loops:
        lp[uv_fl].uv = ((lp.vert.co.x + 1.0) * 0.5, (lp.vert.co.y + 1.0) * 0.5)
m_fl = bpy.data.meshes.new("Act3CamVeilM"); bm_fl.to_mesh(m_fl); bm_fl.free()
veil_quad = bpy.data.objects.new("Act3CamVeil", m_fl)
veil_quad.location = (0.0, 0.0, -0.35)
veil_quad.visible_shadow = False
veil_quad.visible_diffuse = False
veil_quad.visible_glossy = False
link_obj(veil_quad, col); veil_quad.parent = cam_obj

mat_veil = bpy.data.materials.new("Act3CamVeilMat")
mat_veil.use_nodes = True
if hasattr(mat_veil, "surface_render_method"):
    mat_veil.surface_render_method = 'BLENDED'
vnt = mat_veil.node_tree; vnt.nodes.clear()
v_out = vnt.nodes.new("ShaderNodeOutputMaterial")
v_em  = vnt.nodes.new("ShaderNodeEmission")
v_em.inputs["Color"].default_value = (0.008, 0.012, 0.044, 1.0)
v_em.inputs["Strength"].default_value = 0.90
v_tr  = vnt.nodes.new("ShaderNodeBsdfTransparent")
v_mx  = vnt.nodes.new("ShaderNodeMixShader")
v_al  = vnt.nodes.new("ShaderNodeValue"); v_al.outputs[0].default_value = 0.0
vnt.links.new(v_al.outputs[0], v_mx.inputs["Fac"])
vnt.links.new(v_tr.outputs["BSDF"], v_mx.inputs[1])
vnt.links.new(v_em.outputs["Emission"], v_mx.inputs[2])
vnt.links.new(v_mx.outputs["Shader"], v_out.inputs["Surface"])
veil_quad.data.materials.append(mat_veil)

# ---------------------------------------------------------------------------
# EDITORIAL-CALM 3D KINETIC LYRICS FOR L12 & L14 (ON-BEAT data/lyrics.json, 2 FONTS, ZERO SHADOW!)
# L11 & L13 stay 100% pure diegetic on the 4K Apple Music Sing screens.
# ---------------------------------------------------------------------------
p_L12a = build_sculpted_3d_phrase(
    "L12a", typo_col,
    words_data=[
        {"text": "Gamushara ni", "start": 56.14, "end": 57.22},
        {"text": "sashinobeta",  "start": 57.22, "end": 58.36},
    ],
    font_obj=FONT_SERIF, id_text="Yang kuulurkan sekuat tenaga", font_id=FONT_SANS,
    size=0.58, id_size=0.31, extrude=0.068, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.86, 0.88, 0.96, 1.0),
    side_metal_col=(0.08, 0.05, 0.20, 1.0), side_rough=0.18, side_metallic=0.90,
    tracking=1.05, word_space=0.72, lit_emit_cap=1.68,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[1], line_gap_mult=1.20,
)

p_L12b = build_sculpted_3d_phrase(
    "L12b", typo_col,
    words_data=[
        {"text": "boku no", "start": 58.36, "end": 59.16},
        {"text": "te wo",   "start": 59.16, "end": 59.64},
    ],
    font_obj=FONT_SANS, id_text="tanganku ini", font_id=FONT_SANS,
    size=0.72, id_size=0.36, extrude=0.076, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.84, 0.93, 1.0, 1.0),
    side_metal_col=(0.04, 0.16, 0.26, 1.0), side_rough=0.16, side_metallic=0.92,
    tracking=1.04, word_space=0.78, lit_emit_cap=1.65,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
)

p_L12c = build_sculpted_3d_phrase(
    "L12c", typo_col,
    words_data=[
        {"text": "furiharau", "start": 59.64, "end": 60.76},
        {"text": "kimi",      "start": 60.76, "end": 61.12},
    ],
    font_obj=FONT_SERIF, id_text="kau tepis begitu saja", font_id=FONT_SANS,
    size=0.74, id_size=0.36, extrude=0.072, bevel=0.0,
    front_lit=(1.00, 0.28, 0.46, 1.0), front_dim=(0.76, 0.16, 0.32, 1.0),
    side_metal_col=(0.44, 0.08, 0.20, 1.0), side_rough=0.20, side_metallic=0.86,
    tracking=1.08, word_space=0.80, lit_emit_cap=1.82, italic_shear=0.14,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
)

p_L14a = build_sculpted_3d_phrase(
    "L14a", typo_col,
    words_data=[
        {"text": "Hontou wa", "start": 63.50, "end": 64.74},
        {"text": "boku mo",   "start": 64.74, "end": 65.44},
    ],
    font_obj=FONT_SANS, id_text="Sejujurnya aku pun", font_id=FONT_SANS,
    size=0.60, id_size=0.33, extrude=0.074, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.82, 0.90, 0.99, 1.0),
    side_metal_col=(0.14, 0.36, 0.44, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.03, word_space=0.72, lit_emit_cap=1.58,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[1], line_gap_mult=1.22,
)

p_L14b = build_sculpted_3d_phrase(
    "L14b", typo_col,
    words_data=[
        {"text": "iitai", "start": 65.44, "end": 66.38},
        {"text": "nda",   "start": 66.38, "end": 66.84},
    ],
    font_obj=FONT_SERIF, id_text="ingin mengatakan itu", font_id=FONT_SANS,
    size=0.82, id_size=0.38, extrude=0.084, bevel=0.0,
    front_lit=(0.78, 1.00, 0.92, 1.0), front_dim=(0.52, 0.86, 0.78, 1.0),
    side_metal_col=(0.18, 0.38, 0.46, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.05, word_space=0.76, lit_emit_cap=1.52, italic_shear=0.14,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
)

# ---------------------------------------------------------------------------
# ACT III V3 SEGMENTED BUTTERY-SILK CAMERA (6 INTEGER-LOCKED SHOTS, 0 VOID FRAMES!)
# Shot 0: 40.20..44.80s Zone 6 Pro Display XDR
# Shot 1: 44.80..47.40s Zone 7A Sunset Rooftop
# Shot 2: 47.40..52.60s Zone 7B Freefall Together (calm roll -7.5..+5.5 deg, full couple framing!)
# Shot 3: 52.60..58.36s Zone 8A Bedroom Part A (AM Sing Wall -> Pink Arch L12a)
# Shot 4: 58.36..61.20s Zone 8A Bedroom Part B (Opsi A Beat-Cut -> Panoramic Cyan Window L12b/L12c!)
# Shot 5: 61.20..67.50s Zone 8B Violet Sanctuary (AM Monolith -> L14a/L14b pure sky!)
# ---------------------------------------------------------------------------
AM_ZOOM_PRESETS = {
    "am_io":    (0.83, 0.00, 0.17, 1.00),
    "am_out":   (0.16, 1.00, 0.30, 1.00),
    "am_drift": (0.37, 0.00, 0.63, 1.00),
}

def eval_log_lens(keys, t):
    if t <= keys[0][0]:
        return float(keys[0][1])
    if t >= keys[-1][0]:
        return float(keys[-1][1])
    for i in range(len(keys) - 1):
        t0, f0, mode = keys[i]
        t1, f1, _ = keys[i + 1]
        if t0 <= t <= t1:
            ru = clamp01((t - t0) / max(1e-5, t1 - t0))
            if mode in AM_ZOOM_PRESETS:
                x1, y1, x2, y2 = AM_ZOOM_PRESETS[mode]
                u = cubic_bezier_ease(x1, y1, x2, y2, ru)
            elif mode == 'smooth':
                u = smootherstep(ru)
            else:
                u = ru
            return float(f0) if abs(f1 - f0) < 1e-6 else float(f0) * ((float(f1) / float(f0)) ** u)
    return float(keys[-1][1])

_btn_p = z6_am["btn_pos"]
_scr_c = z6_am["scr_center"]

SHOT_DEFS = [
    {
        "name": "S0_XDR_Studio", "zone": "am_studio", "t0": 40.20, "t1": 44.80,
        "pos": [
            (40.20, (-2.65, -4.65, 1.52), 'am_glide'),
            (41.80, (-1.65, -4.25, 1.46), 'am_glide'),
            (43.40, (-0.38, -2.55, 1.34), 'am_settle'),
            (44.56, (_btn_p.x, -1.62, _btn_p.z + 0.04), 'am_settle'),
            (44.80, (_btn_p.x, -1.30, _btn_p.z + 0.04), 'flow'),
        ],
        "look": [
            (40.20, ( 0.05, 0.00, 1.24), 'am_glide'),
            (41.80, ( 0.00, 0.00, 1.28), 'am_glide'),
            (43.40, (_btn_p.x + 0.10, 0.00, _btn_p.z + 0.05), 'am_settle'),
            (44.56, (_btn_p.x, 0.00, _btn_p.z), 'am_settle'),
            (44.80, (_btn_p.x, 0.00, _btn_p.z), 'flow'),
        ],
        "roll": [(40.20, 0.0, 'flow'), (44.80, 0.0, 'flow')],
        "lens": [
            (40.20, 29.0, 'am_drift'), (41.80, 29.5, 'am_io'),
            (43.40, 42.0, 'am_out'), (44.56, 52.0, 'am_drift'), (44.80, 54.0, 'am_drift'),
        ],
        "tau": lambda t: 0.0 if t >= 44.20 else 0.045,
        "breath": lambda t: 0.0 if t >= 44.10 else 0.45,
        "bank": lambda t: 0.0,
    },
    {
        "name": "S1_Sunset_Roof", "zone": "sun_roof", "t0": 44.80, "t1": 47.40,
        "pos": [
            (44.80, (-0.30,  93.20, 2.95), 'am_glide'),
            (45.55, (-0.66,  94.20, 2.76), 'am_glide'),
            (46.28, (-1.82,  98.45, 2.68), 'am_glide'),  # Glides cleanly OVER 2.08m fence top rail (+0.60m BVH clearance!)
            (46.90, (-2.26, 100.15, 1.98), 'am_settle'), # Smooth 0.62s crane descent outside fence (<= 55 deg/s!)
            (47.40, (-1.90, 100.90, 1.82), 'flow'),
        ],
        "look": [
            (44.80, ( 0.00,  99.66, 1.52), 'am_glide'),
            (45.55, ( 0.05,  99.87, 1.56), 'am_glide'),
            (46.28, ( 0.16, 101.10, 1.76), 'am_glide'),
            (46.90, ( 0.24, 101.85, 1.88), 'am_settle'),
            (47.40, ( 0.52, 102.75, 1.70), 'flow'),
        ],
        "roll": [(44.80, -3.2, 'am_glide'), (46.90, -4.0, 'am_settle'), (47.40, -4.4, 'flow')],
        "lens": [(44.80, 29.0, 'am_drift'), (45.55, 30.0, 'am_drift'), (46.90, 29.0, 'am_drift'), (47.40, 28.5, 'am_drift')],
        "tau": lambda t: 0.045,
        "breath": lambda t: 0.55,
        "bank": lambda t: 0.0,
    },
    {
        "name": "S2_Freefall", "zone": "sun_fall", "t0": 47.40, "t1": 52.60,
        "pos": [
            (47.40, (-1.45, 211.30,  0.22), 'am_glide'),
            (48.35, (-1.10, 211.65,  0.16), 'am_glide'),
            (50.65, ( 1.25, 212.15,  0.22), 'am_settle'),
            (52.60, ( 1.85, 213.40, -0.35), 'flow'),
        ],
        "look": [
            (47.40, (0.00, 220.00,  0.04), 'am_glide'),
            (48.35, (0.00, 220.00,  0.04), 'am_glide'),
            (50.65, (0.00, 220.00,  0.00), 'am_settle'),
            (52.60, (0.00, 220.00, -0.30), 'flow'),
        ],
        # Base roll within [-4.8, +4.8]; smooth extra freefall cant (-2.7 -> +1.2 deg) applied outside clamp!
        "roll": [(47.40, -4.8, 'am_glide'), (48.35, -4.4, 'am_glide'), (50.65, 3.8, 'am_settle'), (52.60, 4.3, 'flow')],
        "lens": [(47.40, 30.5, 'am_drift'), (48.35, 31.0, 'am_drift'), (50.65, 32.5, 'am_drift'), (52.60, 31.0, 'am_drift')],
        "tau": lambda t: 0.055,
        "breath": lambda t: 0.65,
        "bank": lambda t: 0.0,
        "extra_roll": lambda t: lerp(-2.7, 1.2, smootherstep((t - 47.40) / 5.20)),
    },
    {
        "name": "S3_Bedroom_AM_Arch", "zone": "bed", "t0": 52.60, "t1": 58.36,
        "pos": [
            (52.60, (-1.65, 354.40, 2.28), 'am_glide'),
            (53.05, (-1.45, 354.85, 2.30), 'am_glide'),
            (54.85, (-1.15, 359.60, 2.52), 'am_settle'),
            (55.25, (-1.10, 359.35, 2.46), 'am_glide'),
            (55.90, (-1.04, 358.55, 2.28), 'am_glide'),
            (56.60, (-0.98, 357.85, 2.15), 'am_settle'),
            (57.35, (-0.75, 357.65, 2.16), 'am_settle'),
            (58.36, (-0.42, 357.50, 2.18), 'flow'),
        ],
        "look": [
            (52.60, (0.45, 365.80, 2.42), 'am_glide'),
            (53.05, (0.40, 365.80, 2.44), 'am_glide'),
            (54.85, (0.22, 365.84, 2.54), 'am_settle'),
            (55.25, (0.55, 365.60, 2.48), 'am_glide'),
            (55.90, (3.80, 364.20, 2.26), 'am_glide'),
            (56.60, (6.40, 361.20, 2.08), 'am_settle'),
            (57.35, (6.40, 361.25, 2.10), 'am_settle'),
            (58.36, (6.40, 361.35, 2.14), 'flow'),
        ],
        "roll": [(52.60, 0.0, 'flow'), (58.36, 0.0, 'flow')],
        "lens": [
            (52.60, 21.5, 'am_drift'), (53.05, 22.0, 'am_io'),
            (54.85, 29.5, 'am_drift'), (55.25, 28.5, 'am_out'),
            (56.60, 24.5, 'am_drift'), (58.36, 25.5, 'am_drift'),
        ],
        "tau": lambda t: 0.028 if (55.20 <= t <= 56.75) else 0.052,
        "breath": lambda t: 0.45,
        "bank": lambda t: 0.0,
    },
    {
        # OPSI A: Clean Integer-Frame Beat-Cut at 58.36s onto Panoramic Cyan Window (ZERO 1,631 deg/s whip-pan!)
        "name": "S4_Bedroom_CyanWin", "zone": "bed", "t0": 58.36, "t1": 61.20,
        "pos": [
            (58.36, ( 0.92, 358.82, 2.28), 'am_settle'),
            (59.10, ( 0.72, 359.02, 2.33), 'am_settle'),
            (59.70, ( 0.48, 359.32, 2.38), 'am_glide'),
            (60.45, ( 0.25, 359.58, 2.42), 'am_settle'),
            (61.20, (-0.15, 359.78, 2.46), 'flow'),
        ],
        "look": [
            (58.36, (-6.80, 360.10, 2.66), 'am_settle'),
            (59.10, (-6.80, 360.10, 2.68), 'am_settle'),
            (60.45, (-6.80, 360.10, 2.72), 'am_settle'),
            (61.20, (-6.95, 360.10, 2.74), 'flow'),
        ],
        "roll": [(58.36, 0.0, 'flow'), (61.20, 0.0, 'flow')],
        "lens": [(58.36, 25.8, 'am_drift'), (59.10, 26.4, 'am_drift'), (60.45, 28.0, 'am_drift'), (61.20, 29.0, 'am_drift')],
        "tau": lambda t: 0.045,
        "breath": lambda t: 0.45,
        "bank": lambda t: 0.0,
    },
    {
        "name": "S5_Violet_Sanctuary", "zone": "sanc", "t0": 61.20, "t1": 67.50,
        "pos": [
            (61.20, (-2.85, 439.40, 2.12), 'am_glide'),
            (62.45, (-1.35, 439.95, 2.28), 'am_settle'),
            (63.45, ( 1.45, 441.55, 2.45), 'am_snap'),
            (63.92, ( 3.25, 445.80, 2.72), 'am_glide'),
            (64.35, ( 2.25, 449.65, 3.00), 'am_settle'),
            (64.65, ( 2.18, 450.25, 3.08), 'am_settle'),
            (65.70, ( 2.32, 451.75, 3.34), 'am_settle'),
            (66.25, ( 2.40, 452.50, 3.46), 'am_settle'),
            (67.50, ( 2.52, 453.90, 3.86), 'flow'),
        ],
        "look": [
            (61.20, (-1.10, 446.80, 2.45), 'am_glide'),
            (62.45, (-1.15, 446.82, 2.48), 'am_settle'),
            (63.45, ( 0.65, 451.00, 2.66), 'am_snap'),
            (63.92, ( 2.85, 461.00, 2.98), 'am_glide'),
            (64.35, ( 3.15, 467.00, 3.25), 'am_settle'),
            (64.65, ( 3.20, 467.50, 3.35), 'am_settle'),
            (65.70, ( 3.35, 468.00, 3.55), 'am_settle'),
            (66.25, ( 3.42, 468.50, 3.65), 'am_settle'),
            (67.50, ( 3.30, 470.00, 4.05), 'flow'),
        ],
        "roll": [(61.20, 0.0, 'flow'), (67.50, 0.0, 'flow')],
        "lens": [
            (61.20, 30.5, 'am_drift'), (62.45, 32.5, 'am_io'),
            (64.15, 28.0, 'am_drift'), (64.65, 28.5, 'am_drift'),
            (66.25, 30.5, 'am_drift'), (67.50, 32.5, 'am_drift'),
        ],
        "tau": lambda t: 0.032 if (63.35 <= t <= 64.30) else 0.055,
        "breath": lambda t: 0.0 if t >= 67.20 else 0.45,
        "bank": lambda t: 0.55 if (63.40 <= t <= 64.25) else 0.0,
    },
]

# Resolve exact integer frame boundaries for all 6 shots (ZERO float/frame zone mismatch!)
RESOLVED_SHOTS = []
_cur_fr = 0
for _si, _sd in enumerate(SHOT_DEFS):
    _is_last = (_si == len(SHOT_DEFS) - 1)
    _fr_end = TOTAL_FRAMES if _is_last else (int(round((_sd["t1"] - ACT3_START) * FPS)) - 1)
    _fr_end = max(_cur_fr, _fr_end)
    _ev = build_am_buttery_track(
        _sd["pos"], _sd["look"], _sd["roll"],
        lambda ts, _lk=_sd["lens"]: eval_log_lens(_lk, ts),
        t_start=_sd["t0"], t_end=_sd["t1"],
        tau_fn=_sd["tau"], breath_fn=_sd["breath"], banking_fn=_sd["bank"], sim_hz=240,
    )
    RESOLVED_SHOTS.append({
        "idx": _si,
        "name": _sd["name"],
        "zone": _sd["zone"],
        "t0": _sd["t0"],
        "t1": _sd["t1"],
        "fr_start": _cur_fr,
        "fr_end": _fr_end,
        "eval_fn": _ev,
        "extra_roll": _sd.get("extra_roll"),
    })
    _cur_fr = _fr_end + 1

CUT_END_FRAMES = {s["fr_end"] for s in RESOLVED_SHOTS[:-1]}
CUT_START_FRAMES = {s["fr_start"] for s in RESOLVED_SHOTS[1:]}
CUT_MB_GUARD_FRAMES = CUT_END_FRAMES | CUT_START_FRAMES

def get_shot_for_frame(fr_int):
    for s in RESOLVED_SHOTS:
        if s["fr_start"] <= fr_int <= s["fr_end"]:
            return s
    return RESOLVED_SHOTS[-1] if fr_int > RESOLVED_SHOTS[-1]["fr_end"] else RESOLVED_SHOTS[0]

def eval_act3_camera(t_sec, fr_int=None):
    if fr_int is None:
        fr_int = int(round((t_sec - ACT3_START) * FPS))
    sh = get_shot_for_frame(fr_int)
    t_clamped = max(sh["t0"], min(sh["t1"], float(t_sec)))
    p, l, r, ln = sh["eval_fn"](t_clamped)
    if sh["extra_roll"] is not None:
        r = float(r) + float(sh["extra_roll"](t_clamped))
    return p, l, r, ln, sh

def place_phrase_at_hold(p_ent, t_hold, dist, off_right=0.0, off_up=0.0, eyaw=0.0, epitch=-2.0):
    cp, cl, cr, _, _ = eval_act3_camera(t_hold)
    fwd = (cl - cp).normalized()
    cam_rot = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(cr), 4, 'Z')
    cam_right = (cam_rot @ Vector((1.0, 0.0, 0.0))).normalized()
    cam_up    = (cam_rot @ Vector((0.0, 1.0, 0.0))).normalized()
    loc = cp + fwd * dist + cam_right * off_right + cam_up * off_up
    p_ent["root"].location = loc
    orient_phrase_to_cam_lock(p_ent["root"], cp, cl, cr, extra_yaw_deg=eyaw, extra_pitch_deg=epitch)
    return loc

# ACT III V3: 5 ON-BEAT EDITORIAL-CALM PHRASES (ZERO +0.10s lag, ZERO ghost exit, 2 official fonts!)
ACT3_BEATS = [
    # (phrase, t_hold, dist, off_r, off_u, eyaw, epitch, t_min, t_max, style, ent_d, ext_d, calm_cfg)
    (p_L12a, 57.35, 5.45,  0.00,  0.22,  2.5, -1.5, 56.14, 58.32, 'calm_rise',    0.26, 0.20,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up",    "energy_tier": 0.42}),
    (p_L12b, 59.10, 5.35,  0.10,  0.18, -2.5, -1.5, 58.38, 59.62, 'calm_depth',   0.22, 0.18,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "still_poise", "energy_tier": 0.58}),
    (p_L12c, 60.45, 5.45,  0.08,  0.18,  2.5, -1.5, 59.64, 61.14, 'calm_drift_r', 0.24, 0.20,
     {"editorial_calm": True, "exit_style": "calm_bloom_out", "hold_drift": "drift_left",  "energy_tier": 0.78}),
    (p_L14a, 64.65, 7.80, -1.62,  0.24,  6.5, -1.5, 63.50, 65.42, 'calm_drift_l', 0.26, 0.20,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "still_poise", "energy_tier": 0.35}),
    (p_L14b, 66.25, 7.50, -1.35,  0.22,  5.5, -1.5, 65.44, 67.18, 'calm_bloom',   0.28, 0.24,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up",    "energy_tier": 0.25}),
]

_BEAT_WORLD_CENTERS = []
for _b in ACT3_BEATS:
    _loc_b = place_phrase_at_hold(_b[0], _b[1], _b[2], _b[3], _b[4], _b[5], _b[6])
    _BEAT_WORLD_CENTERS.append((_b[7], _b[8], _loc_b))

def _compute_act3_focus_dist(t_sec, pos, look, sh):
    for t0_b, t1_b, b_loc in _BEAT_WORLD_CENTERS:
        if t0_b - 0.05 <= t_sec <= t1_b + 0.05:
            return max(1.0, (b_loc - pos).length)
    z = sh["zone"]
    if z == "am_studio":
        return max(0.8, (_btn_p - pos).length if t_sec >= 43.20 else (_scr_c - pos).length)
    if z == "sun_roof":
        return max(1.2, (z7_sun["roof_girl"].matrix_world.translation - pos).length)
    if z == "sun_fall":
        return max(1.5, (z7_sun["fall_couple"].matrix_world.translation - pos).length)
    return max(1.2, (look - pos).length)

# Bake exact per-frame camera F-Curves with CONSTANT cut locks & clean Euler reset on every Hard Cut!
bpy.context.view_layer.update()
scene.frame_start = 0
scene.frame_end = TOTAL_FRAMES
prev_cam_euler = None
for fr in range(0, TOTAL_FRAMES + 2):
    t = ACT3_START + fr / float(FPS)
    pos, look, roll_deg, lens, sh = eval_act3_camera(t, fr_int=fr)
    if fr in CUT_START_FRAMES:
        prev_cam_euler = None  # Clean Euler reset across Hard Cuts (ZERO gimbal spin!)
    fwd = (look - pos).normalized()
    rot_m = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(roll_deg), 4, 'Z')
    eul = rot_m.to_euler('XYZ', prev_cam_euler) if prev_cam_euler is not None else rot_m.to_euler('XYZ')
    prev_cam_euler = eul.copy()
    cam_obj.location = pos
    cam_obj.rotation_euler = eul
    cam_data.lens = lens
    cam_data.dof.focus_distance = _compute_act3_focus_dist(t, pos, look, sh)
    cam_obj.keyframe_insert("location", frame=fr)
    cam_obj.keyframe_insert("rotation_euler", frame=fr)
    cam_data.keyframe_insert("lens", frame=fr)
    cam_data.dof.keyframe_insert("focus_distance", frame=fr)

for _anim_owner in (cam_obj, cam_data):
    if _anim_owner.animation_data and _anim_owner.animation_data.action:
        for _fc in _anim_owner.animation_data.action.fcurves:
            for _kp in _fc.keyframe_points:
                _fr_k = int(round(_kp.co.x))
                _kp.interpolation = 'CONSTANT' if (_fr_k in CUT_END_FRAMES) else 'LINEAR'
            _fc.update()

def set_clip_tex(slab, clip_name, local_t_sec):
    n_max = CLIP_COUNTS.get(clip_name, 1)
    idx = (int(round(max(0.0, local_t_sec) * 24.0)) % max(1, n_max)) + 1
    fp = os.path.join(MV_CLIPS_DIR, clip_name, f"f_{idx:04d}.jpg")
    swap_image_node_file(slab["tex"], fp, colorspace='sRGB')

def set_am_sing_tex(tex_node, t_sec):
    if not AM_SING_KEYS:
        return
    target_k = int(round(t_sec * 24.0))
    best_k = min(AM_SING_KEYS, key=lambda k: abs(k - target_k))
    fp = os.path.join(AM_SING_DIR, f"am_{best_k:04d}.jpg")
    swap_image_node_file(tex_node, fp, colorspace='sRGB')

def eval_dynamic_props(fr, skip_tex=None):
    if skip_tex is None:
        skip_tex = SKIP_TEX_DEFAULT
    t = ACT3_START + fr / float(FPS)
    scene.frame_set(fr)
    sh = get_shot_for_frame(fr)
    zone = sh["zone"]

    # 2-Frame Integer Cut Motion Blur Guard + dynamic anti-smear shutter
    scene.render.use_motion_blur = ALLOW_MB and (fr not in CUT_MB_GUARD_FRAMES)
    in_lyric = any(_b[7] <= t < _b[8] for _b in ACT3_BEATS)
    scene.render.motion_blur_shutter = 0.20 if (zone == "sun_fall") else (0.14 if in_lyric else 0.12)

    in_am_studio = (zone == "am_studio")
    in_sun_roof  = (zone == "sun_roof")
    in_sun_fall  = (zone == "sun_fall")
    in_bed       = (zone == "bed")
    in_sanc      = (zone == "sanc")

    set_tree_vis(z6_am["root"],        in_am_studio)
    set_tree_vis(z7_sun["roof_root"],  in_sun_roof)
    set_tree_vis(z7_sun["fall_root"],  in_sun_fall)
    set_tree_vis(z8_room["bed_root"],  in_bed)
    set_tree_vis(z8_room["sanc_root"], in_sanc)

    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = 5.6 if in_am_studio else (6.4 if (in_sun_roof or in_sun_fall) else 5.8)

    # 1. Zone-Specific Vibrant World Sky Palette (sky_map fixed [-0.02..+0.48] -> full lush AgX gradients!)
    if in_am_studio:
        rmp_sky.color_ramp.elements[0].color = (0.018, 0.022, 0.044, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.012, 0.016, 0.036, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.008, 0.010, 0.024, 1.0)
        cld_str_v.outputs[0].default_value = 0.0
        sun_cor_v.outputs[0].default_value = 0.0
        bg_cam.inputs["Strength"].default_value = 0.65
        bg_ref.inputs["Strength"].default_value = 0.65

        bp = z6_am["btn_pos"]
        cur = z6_am["cursor_root"]
        if t < 41.40:
            cur.location = (bp.x + 1.10, bp.y - 0.020, bp.z - 0.65)
            set_tree_vis(cur, False)
        else:
            set_tree_vis(cur, True)
            u_c = smootherstep((t - 41.40) / 2.75)
            cx = lerp(bp.x + 0.92, bp.x + 0.145, u_c)
            cz = lerp(bp.z - 0.54, bp.z - 0.042, u_c) + 0.08 * math.sin(math.pi * u_c)
            cur.location = (cx, bp.y - 0.018, cz)
        u_hov = smootherstep((t - 43.95) / 0.30)
        u_prs = math.sin(math.pi * clamp01((t - 44.52) / 0.14)) if (44.52 <= t <= 44.66) else 0.0
        z6_am["btn_root"].location = (bp.x, bp.y + 0.008 * u_prs, bp.z)
        sc_btn = 1.0 - 0.055 * u_prs
        z6_am["btn_root"].scale = (sc_btn, 1.0, sc_btn)
        z6_am["btn_emit"].outputs[0].default_value = 1.08 + 0.16 * u_hov + 0.30 * u_prs
        rip = z6_am["ripple_obj"]
        if 44.58 <= t < 44.80:
            ur = clamp01((t - 44.58) / 0.22)
            rip.hide_render = False; rip.hide_viewport = False
            sc_r = lerp(0.28, 1.35, ease_out_expo(ur))
            rip.scale = (sc_r, 1.0, sc_r)
            z6_am["ripple_al"].outputs[0].default_value = lerp(0.28, 0.0, ur)
        else:
            rip.hide_render = True; rip.hide_viewport = True

    elif in_sun_roof:
        # BLAZING VIBRANT MV CORAL-SALMON SUNSET SKY (#F36C82 -> #FFA089) + Sunset Corona + Wispy Strata!
        cld_mp.inputs["Scale"].default_value = (1.8, 1.8, 15.0)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        cld_alt.inputs["From Min"].default_value = 0.04
        cld_alt.inputs["From Max"].default_value = 0.16
        rmp_sky.color_ramp.elements[0].color = (1.00, 0.36, 0.30, 1.0)  # Glowing coral-peach horizon
        rmp_sky.color_ramp.elements[1].color = (0.94, 0.16, 0.28, 1.0)  # Rich Nina Ai coral-salmon midsky
        rmp_sky.color_ramp.elements[2].color = (0.48, 0.06, 0.24, 1.0)  # Deep plum-crimson twilight zenith
        cld_mix.inputs[7].default_value = (0.86, 0.10, 0.24, 1.0)
        cld_str_v.outputs[0].default_value = 0.85
        sun_cor_v.outputs[0].default_value = 0.95
        bg_cam.inputs["Strength"].default_value = 1.32
        bg_ref.inputs["Strength"].default_value = 1.08
        animate_mv_butterflies(z7_sun["roof_bfly"], t, t_ref=44.80)

    elif in_sun_fall:
        # VIVID CORAL-ROSE & PASTEL-MINT FREEFALL SKY + VERTICAL WIND-RUSH STREAKS ACROSS FULL VIEWPORT!
        dt_f = max(0.0, t - 47.40)
        cld_mp.inputs["Scale"].default_value = (14.0, 14.0, 1.35)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, -dt_f * 1.45)
        cld_alt.inputs["From Min"].default_value = -0.50
        cld_alt.inputs["From Max"].default_value = -0.35
        rmp_sky.color_ramp.elements[0].color = (0.14, 0.44, 0.50, 1.0)  # MV Slate-Teal lower void
        rmp_sky.color_ramp.elements[1].color = (0.94, 0.22, 0.36, 1.0)  # MV Coral-Sakura midband (visible across horizon!)
        rmp_sky.color_ramp.elements[2].color = (0.18, 0.78, 0.58, 1.0)  # Luminous Mint-Aqua upper sky
        cld_mix.inputs[7].default_value = (1.00, 0.48, 0.58, 1.0)
        cld_str_v.outputs[0].default_value = 0.72
        sun_cor_v.outputs[0].default_value = 0.0
        bg_cam.inputs["Strength"].default_value = 1.22
        bg_ref.inputs["Strength"].default_value = 0.92
        animate_sunset_fall(z7_sun, t, t_fall_start=47.40)
        animate_mv_butterflies(z7_sun["fall_bfly"], t, t_ref=47.40)

    elif in_bed:
        cld_mp.inputs["Scale"].default_value = (1.6, 1.6, 16.0)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        rmp_sky.color_ramp.elements[0].color = (0.04, 0.24, 0.36, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.02, 0.12, 0.22, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.01, 0.04, 0.12, 1.0)
        cld_str_v.outputs[0].default_value = 0.0
        sun_cor_v.outputs[0].default_value = 0.0
        bg_cam.inputs["Strength"].default_value = 0.85
        bg_ref.inputs["Strength"].default_value = 0.65
        if not skip_tex:
            set_am_sing_tex(z8_room["tex_am_bed"], t)
            set_clip_tex(z8_room["bb_bed_mv"], "act3_2", max(0.0, t - 52.60))
        animate_mv_butterflies(z8_room["bed_bfly"], t, t_ref=52.60)
        is_12c = (59.62 <= t < 61.20)
        L_TYPO_KEY.data.energy = 340.0 if is_12c else 290.0
        L_TYPO_KEY.data.color  = (1.00, 0.94, 0.96) if is_12c else (0.94, 0.99, 1.0)
        L_TYPO_RIM.data.energy = 115.0 if is_12c else 85.0

    else:
        cld_mp.inputs["Scale"].default_value = (1.6, 1.6, 16.0)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        cld_alt.inputs["From Min"].default_value = 0.06
        cld_alt.inputs["From Max"].default_value = 0.22
        rmp_sky.color_ramp.elements[0].color = (0.11, 0.10, 0.38, 1.0)  # Luminous indigo-violet twilight horizon
        rmp_sky.color_ramp.elements[1].color = (0.055, 0.048, 0.24, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.018, 0.018, 0.11, 1.0)
        cld_mix.inputs[7].default_value = (0.28, 0.72, 0.64, 1.0)
        cld_str_v.outputs[0].default_value = 0.32
        sun_cor_v.outputs[0].default_value = 0.0
        bg_cam.inputs["Strength"].default_value = 1.15
        bg_ref.inputs["Strength"].default_value = 0.74
        if not skip_tex:
            set_am_sing_tex(z8_room["tex_am_sanc"], t)
            set_clip_tex(z8_room["bb_sanc_mv"], "act3_4", max(0.0, t - 61.20))
        animate_mv_butterflies(z8_room["sanc_bfly"], t, t_ref=61.20)
        L_TYPO_KEY.data.energy = 285.0
        L_TYPO_KEY.data.color  = (0.88, 1.00, 0.96)
        L_TYPO_RIM.data.energy = 90.0

    # 2. Smooth Translucent Cinematic Transition Veils (1:1 seam match @ 40.20s & 67.50s; crisp cut @ 58.36s!)
    va = 0.0
    vstr = 0.90
    vcol = (0.008, 0.012, 0.044, 1.0)
    if t < 40.52:
        va = lerp(0.68, 0.0, smootherstep((t - 40.20) / 0.32))
        vstr = 0.90
    elif 44.66 <= t <= 44.96:
        va = smootherstep((t - 44.66) / 0.14) * (1.0 - smootherstep((t - 44.80) / 0.16)) * 0.36
        vcol = (0.72, 0.24, 0.38, 1.0)
        vstr = 0.85
    elif 47.24 <= t <= 47.56:
        va = smootherstep((t - 47.24) / 0.16) * (1.0 - smootherstep((t - 47.40) / 0.16)) * 0.34
        vcol = (0.68, 0.22, 0.36, 1.0)
        vstr = 0.85
    elif 52.40 <= t <= 52.78:
        va = smootherstep((t - 52.40) / 0.20) * (1.0 - smootherstep((t - 52.60) / 0.18)) * 0.42
        vcol = (0.04, 0.16, 0.24, 1.0)
        vstr = 0.70
    elif 61.02 <= t <= 61.36:
        va = smootherstep((t - 61.02) / 0.18) * (1.0 - smootherstep((t - 61.20) / 0.16)) * 0.35
        vcol = (0.025, 0.045, 0.14, 1.0)
        vstr = 0.55
    elif t >= 67.28:
        # Exact 1:1 seam continuity to Act IV V2 entry (va=0.82, vcol=(0.008,0.010,0.042), vstr=0.85!)
        va = smootherstep((t - 67.28) / 0.22) * 0.82
        vcol = (0.008, 0.010, 0.042, 1.0)
        vstr = 0.85

    v_em.inputs["Color"].default_value = vcol
    v_em.inputs["Strength"].default_value = vstr
    v_al.outputs[0].default_value = va
    veil_quad.hide_render = (va < 0.005)
    veil_quad.hide_viewport = (va < 0.005)

    for _b in ACT3_BEATS:
        ent, t_min_b, t_max_b, style_b, ent_d, ext_d, cfg_b = _b[0], _b[7], _b[8], _b[9], _b[10], _b[11], _b[12]
        if t_min_b <= t < t_max_b:
            animate_sculpted_phrase(ent, t, style=style_b, t_min=t_min_b, t_max=t_max_b, ent_dur=ent_d, exit_dur=ext_d, **cfg_b)
        else:
            set_tree_vis(ent["root"], False)

def normalize_monotonic_mtimes(folder):
    pngs = sorted(fn for fn in os.listdir(folder) if fn.endswith(".png"))
    base_t = time.time() - len(pngs) - 5.0
    for idx_m, fn in enumerate(pngs):
        fp = os.path.join(folder, fn)
        try: os.utime(fp, (base_t + idx_m, base_t + idx_m))
        except OSError: pass

# EXACT 6 QA CHECKPOINT STILLS FOR COLAB T4 FAST VERIFICATION!
GALLERY = [
    (44.56, "01_44.56s_am_play_click_3d.png"),
    (45.55, "02_45.55s_sunset_rooftop_fence.png"),
    (50.65, "03_50.65s_sunset_fall_couple_ribbons.png"),
    (54.85, "04_54.85s_L11_am_wall_bedroom.png"),
    (59.10, "05_59.10s_L12b_cyan_window_bokuno.png"),
    (64.65, "06_64.65s_L14a_violet_sanc_hontouwa.png"),
]

def _world_bbox_corners(root_obj):
    pts = []
    def _rec(o):
        if o.type == 'MESH' and (not o.hide_render) and o.data and len(o.data.vertices) > 0:
            mw = o.matrix_world
            for corner in o.bound_box:
                pts.append(mw @ Vector(corner))
        for ch in o.children: _rec(ch)
    _rec(root_obj)
    return pts

def _proj_bbox_2d(obj_root):
    pts = _world_bbox_corners(obj_root)
    if not pts:
        return None
    us, vs, zs = [], [], []
    for p in pts:
        co = world_to_camera_view(scene, cam_obj, p)
        us.append(co.x); vs.append(co.y); zs.append(co.z)
    return (min(us), max(us), min(vs), max(vs), min(zs))

def _check_camera_bvh_clearance(fr_samples):
    """Fast direct 3D BVH clearance of camera path against solid room walls, monolith stanchions, and rooftop fence."""
    solid_zones = {
        "AM_StudioChassis": "am_studio",
        "SunRoofFenceM":    "sun_roof",
        "BedTealWalls":     "bed",
        "IndStanchM":       "sanc",
        "IndSancColsM":     "sanc",
    }
    bvh_list = []
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    for o in bpy.data.objects:
        if o.type == 'MESH' and o.name in solid_zones:
            ev = o.evaluated_get(dg)
            me = ev.to_mesh()
            bm = bmesh.new(); bm.from_mesh(me); bm.transform(o.matrix_world)
            bvh_list.append((o.name, solid_zones[o.name], BVHTree.FromBMesh(bm)))
            bm.free(); ev.to_mesh_clear()
    hits = []
    for fr in fr_samples:
        t = ACT3_START + fr / float(FPS)
        cp, _, _, _, sh = eval_act3_camera(t, fr_int=fr)
        for nm, zn, bvh in bvh_list:
            if sh["zone"] != zn:
                continue
            loc, _, _, dist = bvh.find_nearest(cp)
            if loc is not None and dist < 0.22:
                hits.append((fr, round(t, 2), nm, round(dist, 3)))
    return hits

if __name__ == "__main__":
    if MODE == "probe":
        print(f"=== ACT III V3 STRICT PROBE ({FPS}fps, {TOTAL_FRAMES}f, Cycles T4 + Editorial-Calm + Zero-Void) ===", flush=True)
        all_ok = True

        # 1. Font Compliance Gate (strictly <= 2 official fonts, ignoring Blender's unused '<builtin>' Bfont)
        loaded_fonts = sorted({os.path.basename(f.filepath) for f in bpy.data.fonts if f.filepath and f.filepath != '<builtin>'})
        allowed_fonts = {"ShipporiMincho-ExtraBold.ttf", "PlusJakartaSans-ExtraBold.ttf"}
        bad_fonts = [fn for fn in loaded_fonts if fn not in allowed_fonts]
        print(f"[FONT_GATE] loaded={loaded_fonts} bad={bad_fonts}", flush=True)
        if bad_fonts:
            all_ok = False

        # 2. Shadow & Visible-Camera Light Gate
        bad_txt_sh = []
        for _b in ACT3_BEATS:
            ent = _b[0]
            for ce in ent["chars"]:
                if ce["obj"].visible_shadow:
                    bad_txt_sh.append(ce["obj"].name)
            if ent.get("id_obj") and ent["id_obj"].visible_shadow:
                bad_txt_sh.append(ent["id_obj"].name)
        bad_cam_lights = [
            o.name for o in bpy.data.objects
            if o.type == 'LIGHT' and o.data.type == 'AREA' and o.visible_camera
        ]
        bad_veil = veil_quad.visible_shadow or veil_quad.visible_diffuse or veil_quad.visible_glossy
        print(f"[SHADOW_LIGHT_GATE] txt_shadow={len(bad_txt_sh)} cam_vis_area={bad_cam_lights} veil_bad={bad_veil}", flush=True)
        if bad_txt_sh or bad_cam_lights or bad_veil:
            all_ok = False

        # 3. Full-Timeline Zero-Void Zone Match & Kinematics Gate
        zone_y_bounds = {
            "am_studio": (-20.0, 20.0),
            "sun_roof":  ( 80.0, 120.0),
            "sun_fall":  (200.0, 240.0),
            "bed":       (340.0, 380.0),
            "sanc":      (420.0, 480.0),
        }
        void_frames = []
        max_spd = 0.0; max_ang = 0.0; max_ang_t = 0.0; max_read_ang = 0.0; max_smear = 0.0
        prev_p = None; prev_f = None; prev_sh_idx = -1
        for fr in range(0, TOTAL_FRAMES + 1):
            t = ACT3_START + fr / float(FPS)
            p, l, r, ln, sh = eval_act3_camera(t, fr_int=fr)
            yl, yh = zone_y_bounds[sh["zone"]]
            if not (yl <= p.y <= yh):
                void_frames.append((fr, round(t, 3), sh["zone"], round(p.y, 2)))
            fwd = (l - p).normalized()
            if prev_p is not None and sh["idx"] == prev_sh_idx:
                spd = (p - prev_p).length * FPS
                ang = math.degrees(math.acos(max(-1.0, min(1.0, float(fwd.dot(prev_f)))))) * FPS
                if spd > max_spd: max_spd = spd
                if ang > max_ang: max_ang = ang; max_ang_t = t
                in_read = any((_b[7] + _b[10] <= t <= _b[8] - _b[11]) for _b in ACT3_BEATS)
                if in_read:
                    if ang > max_read_ang: max_read_ang = ang
                    px_per_deg = (RES_X / max(1.0, math.degrees(2.0 * math.atan(18.0 / ln))))
                    sm = ang * (0.14 / float(FPS)) * px_per_deg
                    if sm > max_smear: max_smear = sm
            prev_p, prev_f, prev_sh_idx = p, fwd, sh["idx"]
        print(f"[TIMELINE_GATE] void_frames={len(void_frames)} max_spd={max_spd:.1f}m/s max_ang={max_ang:.1f}d/s@{max_ang_t:.2f}s read_ang={max_read_ang:.1f}d/s smear={max_smear:.2f}px", flush=True)
        if void_frames or max_read_ang > 55.0 or max_smear > 6.0 or max_ang > 90.0:
            all_ok = False

        # 4. Read-Window Framing, Zero-Ghost Lockstep Exit & Phrase Overlap Gate (fast direct phrase eval!)
        set_tree_vis(z6_am["root"], False); set_tree_vis(z7_sun["roof_root"], False); set_tree_vis(z7_sun["fall_root"], False)
        set_tree_vis(z8_room["bed_root"], False); set_tree_vis(z8_room["sanc_root"], False)
        for _b in ACT3_BEATS:
            ent, t0_b, t1_b, style_b, ent_d, ext_d, cfg_b = _b[0], _b[7], _b[8], _b[9], _b[10], _b[11], _b[12]
            nm = ent["root"].name.replace("Sculpt3D_", "")
            u_lo, u_hi, v_lo, v_hi = 1e9, -1e9, 1e9, -1e9
            ghost_n = 0
            rom_last_vis = None; sub_last_vis = None
            fr0 = max(0, int(math.floor((t0_b - ACT3_START) * FPS)))
            fr1 = min(TOTAL_FRAMES, int(math.ceil((t1_b - ACT3_START) * FPS)))
            for fr in range(fr0, fr1 + 1):
                t = ACT3_START + fr / float(FPS)
                scene.frame_set(fr)
                if t0_b <= t < t1_b:
                    animate_sculpted_phrase(ent, t, style=style_b, t_min=t0_b, t_max=t1_b, ent_dur=ent_d, exit_dur=ext_d, **cfg_b)
                else:
                    set_tree_vis(ent["root"], False)
                bpy.context.view_layer.update()
                rom_sc_max = max((ce["obj"].scale.x for ce in ent["chars"] if not ce["obj"].hide_render), default=0.0)
                sub_o = ent.get("id_obj")
                sub_vis = (sub_o is not None) and (not sub_o.hide_render)
                if rom_sc_max > 0.05:
                    rom_last_vis = t
                if sub_vis:
                    sub_last_vis = t
                if t >= (t1_b - ext_d) and rom_sc_max <= 0.05 and sub_vis:
                    ghost_n += 1
                if (t0_b + ent_d) <= t <= (t1_b - ext_d):
                    bb = _proj_bbox_2d(ent["root"])
                    if bb:
                        u_lo = min(u_lo, bb[0]); u_hi = max(u_hi, bb[1])
                        v_lo = min(v_lo, bb[2]); v_hi = max(v_hi, bb[3])
            set_tree_vis(ent["root"], False)
            desync_ms = abs((sub_last_vis or 0.0) - (rom_last_vis or 0.0)) * 1000.0 if (rom_last_vis and sub_last_vis) else 0.0
            ok_b = (u_lo >= 0.075 and u_hi <= 0.925 and v_lo >= 0.14 and v_hi <= 0.88 and ghost_n == 0 and desync_ms <= 20.0)
            print(f"[BEAT {nm:4s}] u[{u_lo:.2f},{u_hi:.2f}] v[{v_lo:.2f},{v_hi:.2f}] gh={ghost_n} desync={desync_ms:.1f}ms {'OK' if ok_b else 'FAIL'}", flush=True)
            if not ok_b:
                all_ok = False

        # 5. Hero Plate, Screen & Seam Continuity Audit
        hero_checks = [
            (44.56, "01 AMPlay", z6_am["btn_root"],      0.20, 0.80, 0.25, 0.75),
            (45.55, "02 RoofFn", z7_sun["roof_girl"],    0.20, 0.80, 0.20, 0.90),
            (50.65, "03 FallB",  z7_sun["fall_couple"],  0.10, 0.92, 0.04, 0.95),
            (54.85, "04 L11AM",  z8_room["am_bed_obj"],  0.08, 0.88, 0.10, 0.92),
            (62.45, "05 L13AM",  z8_room["am_sanc_obj"], 0.08, 0.92, 0.10, 0.92),
            (66.25, "06 SancMV", z8_room["bb_sanc_mv"]["root"], 0.55, 0.97, 0.08, 0.78),
        ]
        for ts_s, lbl, obj_c, ul, uh, vl, vh in hero_checks:
            fr = int(round((ts_s - ACT3_START) * FPS))
            eval_dynamic_props(fr, skip_tex=True)
            bpy.context.view_layer.update()
            bb = _proj_bbox_2d(obj_c)
            ok_h = (bb is not None and bb[0] >= ul and bb[1] <= uh and bb[2] >= vl and bb[3] <= vh and bb[4] > 0.5)
            print(f"[HERO {lbl:9s} t={ts_s:5.2f}s] u[{bb[0]:.2f},{bb[1]:.2f}] v[{bb[2]:.2f},{bb[3]:.2f}] z={bb[4]:.1f}m {'OK' if ok_h else 'FAIL'}", flush=True)
            if not ok_h:
                all_ok = False

        # 6. Seam 40.20s & 67.50s + BVH Camera Clearance
        eval_dynamic_props(0, skip_tex=True)
        va0, vs0 = float(v_al.outputs[0].default_value), float(v_em.inputs["Strength"].default_value)
        eval_dynamic_props(TOTAL_FRAMES, skip_tex=True)
        va1, vs1 = float(v_al.outputs[0].default_value), float(v_em.inputs["Strength"].default_value)
        bvh_hits = _check_camera_bvh_clearance(range(0, TOTAL_FRAMES + 1, max(1, FPS // 6)))
        print(f"[SEAM_BVH] seam40=({va0:.2f},{vs0:.2f}) seam67.5=({va1:.2f},{vs1:.2f}) bvh_hits={len(bvh_hits)} {bvh_hits[:5]}", flush=True)
        if abs(va0 - 0.68) > 0.02 or abs(va1 - 0.82) > 0.02 or abs(vs1 - 0.85) > 0.02 or bvh_hits:
            all_ok = False

        print(f"=== ACT III V3 PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)
        if not all_ok:
            sys.exit(1)

    elif MODE in ("stills", "hero"):
        if ONLY_SET is None and not SKIP_EXISTING:
            for fn in os.listdir(HERO_DIR):
                if fn.endswith((".png", ".jpg")):
                    try: os.remove(os.path.join(HERO_DIR, fn))
                    except OSError: pass
        t0 = time.time()
        rendered_n = 0
        for ts_s, fname in GALLERY:
            prefix = fname.split("_")[0]
            if ONLY_SET is not None and prefix not in ONLY_SET:
                continue
            out_fn = fname[:-4] + OUT_EXT if fname.endswith(".png") else fname
            out_p = os.path.join(HERO_DIR, out_fn)
            if SKIP_EXISTING and is_valid_png_file(out_p, min_bytes=512 if OUT_EXT == ".jpg" else 2048):
                continue
            fr = int(round((ts_s - ACT3_START) * FPS))
            eval_dynamic_props(fr)
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            rendered_n += 1
            print(f"ACT3_V3_STILL t={ts_s:5.2f}s -> {out_fn} ({time.time()-t0:.1f}s elapsed)", flush=True)
        normalize_monotonic_mtimes(HERO_DIR)
        print(f"ACT3_V3_STILLS_DONE ({rendered_n}) in {time.time()-t0:.1f}s", flush=True)

    elif MODE == "seq":
        is_chunk = (FRAME_START is not None) or (FRAME_END is not None)
        if ONLY_SET is None and (not is_chunk) and (not SKIP_EXISTING):
            for fn in os.listdir(SEQ_DIR):
                if fn.endswith((".png", ".jpg")):
                    try: os.remove(os.path.join(SEQ_DIR, fn))
                    except OSError: pass
        step_uniform = max(1, int(round(FPS / SEQ_FPS)))
        f_lo = max(1, FRAME_START) if FRAME_START is not None else step_uniform
        f_hi = min(TOTAL_FRAMES, FRAME_END) if FRAME_END is not None else TOTAL_FRAMES
        frames = list(range(f_lo, f_hi + 1, step_uniform))
        t0 = time.time()
        rendered_n = 0
        skipped_n = 0
        print(f"[ACT3_SEQ] Uniform {SEQ_FPS} FPS (step={step_uniform}/{FPS}f, range={f_lo}..{f_hi}, ext={OUT_EXT}), total={len(frames)} frames, out={SEQ_DIR}", flush=True)
        for idx_s, fr in enumerate(frames):
            prefix = f"{fr:03d}"
            if ONLY_SET is not None and prefix not in ONLY_SET:
                continue
            ts_s = ACT3_START + fr / float(FPS)
            fname = f"{prefix}_{ts_s:05.2f}s_f{fr:03d}{OUT_EXT}"
            out_p = os.path.join(SEQ_DIR, fname)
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
                print(f"[ACT3_SEQ] rendered={rendered_n} skipped={skipped_n} total={len(frames)} ({prefix} {ts_s:.2f}s) | {el:.1f}s elapsed", flush=True)
        if not is_chunk:
            normalize_monotonic_mtimes(SEQ_DIR)
        print(f"ACT3_SEQ_DONE rendered={rendered_n} skipped={skipped_n} in {(time.time()-t0)/60:.2f}m", flush=True)
