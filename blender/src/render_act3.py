import bpy
import bmesh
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
    clamp_roll_rad, eval_keyed_spline, orient_phrase_to_cam_lock, link_obj, set_tree_vis,
    animate_wind_curtains, animate_room_zero_g,
    build_sculpted_3d_phrase, animate_sculpted_phrase, animate_mv_butterflies,
    bake_audio_bass_driver, get_object_world_bbox_center, get_phrase_world_bbox,
    compute_dynamic_fstop, setup_cinema_camera_fcurves, attach_focus_anchor,
    build_subtitle_2d_compositor,
    configure_render_engine, swap_image_node_file, purge_unused_images, enforce_eevee_no_dither,
    is_valid_png_file,
)
from act3_world import (
    build_apartment_apple_music_scene,
    build_sunset_rooftop_fall,
    animate_rooftop_chars,
    animate_sunset_fall,
    build_dark_teal_bedroom_sanctuary,
)

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODE = "stills"   # stills | seq | probe | qa
ENGINE = "eevee"  # eevee (BLENDER_EEVEE_NEXT) | cycles
PRESET = "final"  # draft | preview | final
QUALITY = "colab_final"  # colab_preview | colab_final | draft | preview | final
FPS = None
RES_OVERRIDE = None
SAMPLES_OVERRIDE = None
SEQ_FPS = None
FRAME_START = None
FRAME_END   = None
OUT_DIR_OVERRIDE = None
SKIP_EXISTING = True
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
    FPS = 60 if QUALITY == "colab_final" else (30 if QUALITY == "colab_preview" else 24)
if SEQ_FPS is None:
    SEQ_FPS = FPS if (FRAME_START is not None or FRAME_END is not None or QUALITY in ("colab_preview", "colab_final")) else 8

BLENDER_DIR  = SCRIPT_DIR.parent
PROJ         = BLENDER_DIR.parent
ASSETS_D     = str(BLENDER_DIR / "assets")
TEX_DIR      = str(BLENDER_DIR / "assets" / "textures")
SUB_DIR      = str(BLENDER_DIR / "assets" / "textures" / "subtitles_2d")
CC0_DIR      = str(BLENDER_DIR / "assets" / "cc0")
FONT_DIR     = str(BLENDER_DIR / "assets" / "fonts")
MV_CLIPS_DIR = str(BLENDER_DIR / "assets" / "textures" / "mv_clips")
AM_SING_DIR  = str(BLENDER_DIR / "assets" / "textures" / "am_sing_frames")
AM_LYR_DIR   = str(BLENDER_DIR / "assets" / "textures" / "am_sing_lyrics")
WAV_PATH     = str(PROJ / "audio" / "audio_v3.wav")
RENDERS_DIR  = str(PROJ / "renders")
HERO_DIR     = str(PROJ / "renders" / "act3" / "hero")
SEQ_DIR      = str(PROJ / "renders" / "act3" / "sequence")
COMBINED_DIR = str(PROJ / "renders" / "combined")
FINAL_DIR    = str(PROJ / "renders" / "final")
for _d in (HERO_DIR, SEQ_DIR, COMBINED_DIR, FINAL_DIR):
    os.makedirs(_d, exist_ok=True)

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
AM_LYR_KEYS = sorted(
    int(fn.replace("lyr_", "").replace(".png", ""))
    for fn in os.listdir(AM_LYR_DIR)
    if fn.startswith("lyr_") and fn.endswith(".png")
) if os.path.isdir(AM_LYR_DIR) else []

ACT3_START = 40.20
ACT3_END   = 67.50
TOTAL_FRAMES = int(round((ACT3_END - ACT3_START) * FPS))  # 655 frames at 24fps

# ---------------------------------------------------------------------------
# HARDWARE-TUNED RENDER ENGINE (BLENDER_EEVEE_NEXT default on Intel Iris Xe | RAM-safe Cycles CPU)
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
scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Punchy'
scene.view_settings.exposure = 0.15

# Cycles AOV CharAlpha Light Wrap + FOG_GLOW + 2D Static Lower-Third Indonesian Subtitles!
ACT3_SUB_KEYS = ["L11", "L12a", "L12b", "L12c", "L13", "L14a", "L14b"]
comp = build_subtitle_2d_compositor(
    scene, SUB_DIR, ACT3_SUB_KEYS,
    glare_threshold=1.52, glare_size=7, glare_mix=-0.58, enable_light_wrap=True
)

col = scene.collection

# ---------------------------------------------------------------------------
# DUAL-RAY PROCEDURAL WORLD SHADER (BLAZING MV CORAL SUNSET STRATA + DEEP VIOLET SANCTUARY!)
# Replaces plastic 3D UFO clouds with lush painted horizontal sunset cloud strata directly in world sky!
# ---------------------------------------------------------------------------
world = bpy.data.worlds.new("Act3DualRayWorldV2")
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
sky_map.inputs["From Min"].default_value = 0.42
sky_map.inputs["From Max"].default_value = 0.72
sky_map.inputs["To Min"].default_value   = 0.0
sky_map.inputs["To Max"].default_value   = 1.0
wnt.links.new(w_sep.outputs["Z"], sky_map.inputs["Value"])

rmp_sky = wnt.nodes.new("ShaderNodeValToRGB")
rmp_sky.color_ramp.interpolation = 'EASE'
rmp_sky.color_ramp.elements[0].position = 0.00
rmp_sky.color_ramp.elements[0].color = (0.012, 0.016, 0.044, 1.0)
e_mid = rmp_sky.color_ramp.elements.new(0.45)
e_mid.color = (0.010, 0.018, 0.056, 1.0)
rmp_sky.color_ramp.elements[-1].position = 0.98
rmp_sky.color_ramp.elements[-1].color = (0.006, 0.010, 0.032, 1.0)
wnt.links.new(sky_map.outputs["Result"], rmp_sky.inputs["Fac"])

# Stretched painterly wispy horizontal sunset cloud strata (ZERO elliptical UFO blobs!)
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
cld_rmp.color_ramp.elements[1].position = 0.78; cld_rmp.color_ramp.elements[1].color = (0.58, 0.58, 0.58, 1.0)
wnt.links.new(cld_ns.outputs["Fac"], cld_rmp.inputs["Fac"])

cld_mix = wnt.nodes.new("ShaderNodeMix"); cld_mix.data_type = 'RGBA'
cld_mix.inputs[7].default_value = (0.90, 0.14, 0.34, 1.0)
wnt.links.new(cld_rmp.outputs["Color"], cld_mix.inputs[0])
wnt.links.new(rmp_sky.outputs["Color"], cld_mix.inputs[6])

bg_cam = wnt.nodes.new("ShaderNodeBackground")
bg_cam.inputs["Strength"].default_value = 1.0
wnt.links.new(cld_mix.outputs[2], bg_cam.inputs["Color"])

bg_ref = wnt.nodes.new("ShaderNodeBackground")
bg_ref.inputs["Strength"].default_value = 0.65
wnt.links.new(cld_mix.outputs[2], bg_ref.inputs["Color"])

mix_final = wnt.nodes.new("ShaderNodeMixShader")
wnt.links.new(w_lp.outputs["Is Camera Ray"], mix_final.inputs["Fac"])
wnt.links.new(bg_ref.outputs["Background"],  mix_final.inputs[1])
wnt.links.new(bg_cam.outputs["Background"],  mix_final.inputs[2])
wnt.links.new(mix_final.outputs["Shader"],   w_out.inputs["Surface"])

# ---------------------------------------------------------------------------
# CINEMA CAMERA + LIGHT-LINKED TYPO SCULPT RIG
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
    ld.energy = energy; ld.color = color
    lo = bpy.data.objects.new(name, ld)
    lo.location = loc; lo.rotation_euler = rot
    link_obj(lo, col); lo.parent = cam_obj
    return lo

typo_col = bpy.data.collections.new("TypoOnlyCol")
scene.collection.children.link(typo_col)

L_TYPO_KEY = add_area_rig("TypoKey", (-3.4, 3.0, -2.0), (math.radians(-26), math.radians(-48), 0), 0.90, 0.90, 320.0, (0.94, 0.98, 1.0))
L_TYPO_RIM = add_area_rig("TypoRim", ( 4.4, 0.4, -4.2), (math.radians( -8), math.radians(108), 0), 1.50, 1.20,  85.0, (1.00, 0.28, 0.58))
for _tl in (L_TYPO_KEY, L_TYPO_RIM):
    _tl.light_linking.receiver_collection = typo_col

# ---------------------------------------------------------------------------
# STANDARDIZED 2-FONT EDITORIAL SYSTEM (1 Bold Editorial Serif + 1 Bold Geometric Sans-Serif!)
# ---------------------------------------------------------------------------
FONT_SERIF = bpy.data.fonts.load(os.path.join(FONT_DIR, "ShipporiMincho-ExtraBold.ttf"))
FONT_SANS  = bpy.data.fonts.load(os.path.join(FONT_DIR, "PlusJakartaSans-ExtraBold.ttf"))
FONT_MINCHO_EB   = FONT_SERIF
FONT_CORMORANT_B = FONT_SERIF
FONT_GOTHIC_BK   = FONT_SANS
FONT_JAKARTA_EB  = FONT_SANS
FONT_SF_HEAVY    = FONT_SANS

# ---------------------------------------------------------------------------
# BUILD ALL 3 ACT III V2 ENVIRONMENTS
# ---------------------------------------------------------------------------
am_init_p = os.path.join(AM_SING_DIR, f"am_{AM_SING_KEYS[0]:04d}.jpg") if AM_SING_KEYS else os.path.join(TEX_DIR, "am_base_hd.png")
lyr_init_p = os.path.join(AM_LYR_DIR, f"lyr_{AM_LYR_KEYS[0]:04d}.png") if AM_LYR_KEYS else None

z6_am   = build_apartment_apple_music_scene(col, CC0_DIR, TEX_DIR)
z7_sun  = build_sunset_rooftop_fall(col, CC0_DIR, TEX_DIR)
z8_room = build_dark_teal_bedroom_sanctuary(col, CC0_DIR, TEX_DIR, MV_CLIPS_DIR, am_init_p, lyr_init_img=lyr_init_p)

# ---------------------------------------------------------------------------
# CAMERA TRANSITION VEIL WITH RADIAL IRIS REVEAL (Circle Match-Cut 40.20s -> 40.45s!)
# ---------------------------------------------------------------------------
bm_fl = bmesh.new(); bmesh.ops.create_grid(bm_fl, x_segments=1, y_segments=1, size=0.14)
uv_fl = bm_fl.loops.layers.uv.new("UVMap")
for f in bm_fl.faces:
    for lp in f.loops:
        lp[uv_fl].uv = ((lp.vert.co.x / 0.14 + 1.0) * 0.5, (lp.vert.co.y / 0.14 + 1.0) * 0.5)
m_fl = bpy.data.meshes.new("Act3CamVeilM"); bm_fl.to_mesh(m_fl); bm_fl.free()
veil_quad = bpy.data.objects.new("Act3CamVeil", m_fl)
# Sits at Z=-0.075 (safely > clip_start=0.04 & IN FRONT OF MacBook screen at 0.34m for 40.20..40.45s Radial Iris!)
veil_quad.location = (0.0, 0.0, -0.075)
veil_quad.scale = (1.60, 0.90, 1.0)
link_obj(veil_quad, col); veil_quad.parent = cam_obj

mat_veil = bpy.data.materials.new("Act3CamVeilMat")
mat_veil.use_nodes = True
if hasattr(mat_veil, "surface_render_method"):
    mat_veil.surface_render_method = 'BLENDED'
vnt = mat_veil.node_tree; vnt.nodes.clear()
v_out = vnt.nodes.new("ShaderNodeOutputMaterial")
v_em  = vnt.nodes.new("ShaderNodeEmission")
v_em.inputs["Color"].default_value = (0.008, 0.012, 0.044, 1.0)
v_em.inputs["Strength"].default_value = 0.65
v_tr  = vnt.nodes.new("ShaderNodeBsdfTransparent")
v_mx  = vnt.nodes.new("ShaderNodeMixShader")
v_al  = vnt.nodes.new("ShaderNodeValue"); v_al.outputs[0].default_value = 0.0

# Radial Iris Mask in EXACT normalized screen space (TexCoord -> Window!) centered dead-on (0.5, 0.5)!
v_iris_on  = vnt.nodes.new("ShaderNodeValue"); v_iris_on.outputs[0].default_value = 0.0
v_iris_rad = vnt.nodes.new("ShaderNodeValue"); v_iris_rad.outputs[0].default_value = 0.40
v_tc  = vnt.nodes.new("ShaderNodeTexCoord")
v_sub = vnt.nodes.new("ShaderNodeVectorMath"); v_sub.operation = 'SUBTRACT'; v_sub.inputs[1].default_value = (0.5, 0.5, 0.0)
v_scl = vnt.nodes.new("ShaderNodeVectorMath"); v_scl.operation = 'MULTIPLY'; v_scl.inputs[1].default_value = (1.7778, 1.0, 0.0)
v_len = vnt.nodes.new("ShaderNodeVectorMath"); v_len.operation = 'LENGTH'
vnt.links.new(v_tc.outputs["Window"], v_sub.inputs[0])
vnt.links.new(v_sub.outputs["Vector"], v_scl.inputs[0])
vnt.links.new(v_scl.outputs["Vector"], v_len.inputs[0])

# Outer veil opacity: 0 inside circle (r < iris_rad), smoothly 1 outside (r > iris_rad + 0.12)
v_rhi = vnt.nodes.new("ShaderNodeMath"); v_rhi.operation = 'ADD'; v_rhi.inputs[1].default_value = 0.12
vnt.links.new(v_iris_rad.outputs[0], v_rhi.inputs[0])
v_ir_mr = vnt.nodes.new("ShaderNodeMapRange"); v_ir_mr.clamp = True; v_ir_mr.interpolation_type = 'SMOOTHSTEP'
vnt.links.new(v_len.outputs["Value"], v_ir_mr.inputs["Value"])
vnt.links.new(v_iris_rad.outputs[0],  v_ir_mr.inputs["From Min"])
vnt.links.new(v_rhi.outputs["Value"], v_ir_mr.inputs["From Max"])
v_ir_mr.inputs["To Min"].default_value = 0.0; v_ir_mr.inputs["To Max"].default_value = 1.0

# Glowing #FF4D8D magenta rim ring hugging the expanding iris aperture border!
v_rim_lo = vnt.nodes.new("ShaderNodeMath"); v_rim_lo.operation = 'SUBTRACT'; v_rim_lo.inputs[1].default_value = 0.03
v_rim_hi = vnt.nodes.new("ShaderNodeMath"); v_rim_hi.operation = 'ADD';      v_rim_hi.inputs[1].default_value = 0.07
vnt.links.new(v_iris_rad.outputs[0], v_rim_lo.inputs[0])
vnt.links.new(v_iris_rad.outputs[0], v_rim_hi.inputs[0])
v_mr1 = vnt.nodes.new("ShaderNodeMapRange"); v_mr1.clamp = True; v_mr1.interpolation_type = 'SMOOTHSTEP'
v_mr2 = vnt.nodes.new("ShaderNodeMapRange"); v_mr2.clamp = True; v_mr2.interpolation_type = 'SMOOTHSTEP'
vnt.links.new(v_len.outputs["Value"],   v_mr1.inputs["Value"]); vnt.links.new(v_rim_lo.outputs["Value"], v_mr1.inputs["From Min"]); vnt.links.new(v_iris_rad.outputs[0], v_mr1.inputs["From Max"])
vnt.links.new(v_len.outputs["Value"],   v_mr2.inputs["Value"]); vnt.links.new(v_iris_rad.outputs[0], v_mr2.inputs["From Min"]); vnt.links.new(v_rim_hi.outputs["Value"], v_mr2.inputs["From Max"])
v_mr2.inputs["To Min"].default_value = 1.0; v_mr2.inputs["To Max"].default_value = 0.0
v_rim_band = vnt.nodes.new("ShaderNodeMath"); v_rim_band.operation = 'MULTIPLY'
vnt.links.new(v_mr1.outputs["Result"], v_rim_band.inputs[0])
vnt.links.new(v_mr2.outputs["Result"], v_rim_band.inputs[1])
v_rim_em = vnt.nodes.new("ShaderNodeEmission")
v_rim_em.inputs["Color"].default_value = (1.00, 0.24, 0.56, 1.0)
v_rim_em.inputs["Strength"].default_value = 2.15
v_col_mx = vnt.nodes.new("ShaderNodeMixShader")
v_rim_act = vnt.nodes.new("ShaderNodeMath"); v_rim_act.operation = 'MULTIPLY'
vnt.links.new(v_rim_band.outputs["Value"], v_rim_act.inputs[0])
vnt.links.new(v_iris_on.outputs[0],        v_rim_act.inputs[1])
vnt.links.new(v_rim_act.outputs["Value"],  v_col_mx.inputs["Fac"])
vnt.links.new(v_em.outputs["Emission"],    v_col_mx.inputs[1])
vnt.links.new(v_rim_em.outputs["Emission"], v_col_mx.inputs[2])

# Mix between full veil alpha (iris_on=0) and radial iris alpha (iris_on=1)
v_fac_mix = vnt.nodes.new("ShaderNodeMix"); v_fac_mix.data_type = 'FLOAT'
vnt.links.new(v_iris_on.outputs[0], v_fac_mix.inputs[0])
vnt.links.new(v_al.outputs[0],      v_fac_mix.inputs[2])
v_ir_max = vnt.nodes.new("ShaderNodeMath"); v_ir_max.operation = 'MAXIMUM'
vnt.links.new(v_ir_mr.outputs["Result"], v_ir_max.inputs[0])
vnt.links.new(v_rim_band.outputs["Value"], v_ir_max.inputs[1])
v_ir_mul = vnt.nodes.new("ShaderNodeMath"); v_ir_mul.operation = 'MULTIPLY'
vnt.links.new(v_al.outputs[0],         v_ir_mul.inputs[0])
vnt.links.new(v_ir_max.outputs["Value"], v_ir_mul.inputs[1])
vnt.links.new(v_ir_mul.outputs["Value"], v_fac_mix.inputs[3])

vnt.links.new(v_fac_mix.outputs[0], v_mx.inputs["Fac"])
vnt.links.new(v_tr.outputs["BSDF"], v_mx.inputs[1])
vnt.links.new(v_col_mx.outputs["Shader"], v_mx.inputs[2])
vnt.links.new(v_mx.outputs["Shader"], v_out.inputs["Surface"])
veil_quad.data.materials.append(mat_veil)

# ---------------------------------------------------------------------------
# HIGH-CONTRAST SCULPTED 3D KINETIC LYRICS FOR L12 & L14 (2-FONT STANDARDIZED + SCRIMS!)
# ---------------------------------------------------------------------------
p_L12a = build_sculpted_3d_phrase(
    "L12a", typo_col,
    words_data=[
        {"text": "Gamushara ni", "start": 56.24, "end": 57.32},
        {"text": "sashinobeta",  "start": 57.32, "end": 58.46},
    ],
    font_obj=FONT_SERIF, id_text="Yang kuulurkan sekuat tenaga", font_id=FONT_SANS,
    size=0.20, id_size=0.195, extrude=0.042, bevel=0.0,
    front_lit=(0.045, 0.012, 0.115, 1.0), front_dim=(0.068, 0.022, 0.155, 1.0),
    side_metal_col=(1.00, 0.84, 0.80, 1.0), side_rough=0.14, side_metallic=0.90,
    tracking=1.04, word_space=1.18, id_dark=True, lit_emit_cap=0.10,
    add_soft_scrim=False
)

p_L12b = build_sculpted_3d_phrase(
    "L12b", typo_col,
    words_data=[
        {"text": "boku no", "start": 58.46, "end": 59.26},
        {"text": "te wo",   "start": 59.26, "end": 59.74},
    ],
    font_obj=FONT_SANS, id_text="tanganku ini", font_id=FONT_SANS,
    size=0.30, id_size=0.255, extrude=0.044, bevel=0.0,
    front_lit=(0.010, 0.004, 0.038, 1.0), front_dim=(0.016, 0.008, 0.056, 1.0),
    side_metal_col=(0.30, 0.060, 0.22, 1.0), side_rough=0.56, side_metallic=0.25,
    tracking=1.04, word_space=1.32, id_dark=True, lit_emit_cap=0.02
)
# Deep matte-lacquer indigo front + satin plum-crimson 3D bevel edge (Coat=0, low Specular ->
# ZERO 250-255 white glare/bloom halo from CyanWinRim while preserving clean dark-mullion separation!)
_side_m12b = bpy.data.materials.get("SideMetal_L12b")
if _side_m12b and _side_m12b.use_nodes:
    _sb12b = _side_m12b.node_tree.nodes.get("Principled BSDF")
    if _sb12b:
        _sb12b.inputs["Specular IOR Level"].default_value = 0.12
        _sb12b.inputs["Coat Weight"].default_value = 0.0
        _sb12b.inputs["Coat Roughness"].default_value = 0.45
        _sb12b.inputs["Emission Color"].default_value = (0.44, 0.09, 0.30, 1.0)
        _sb12b.inputs["Emission Strength"].default_value = 0.32

p_L12c = build_sculpted_3d_phrase(
    "L12c", typo_col,
    words_data=[
        {"text": "furiharau", "start": 59.74, "end": 60.86},
        {"text": "kimi",      "start": 60.86, "end": 61.14},
    ],
    font_obj=FONT_SERIF, id_text="kau tepis begitu saja", font_id=FONT_SANS,
    size=0.23, id_size=0.265, extrude=0.028, bevel=0.0,
    front_lit=(0.24, 0.010, 0.070, 1.0), front_dim=(0.28, 0.022, 0.095, 1.0),
    side_metal_col=(1.00, 0.80, 0.72, 1.0), side_rough=0.16, side_metallic=0.90,
    tracking=1.06, word_space=1.22, id_dark=True, lit_emit_cap=0.16, italic_shear=0.18
)
for _ce12c in p_L12c["chars"]:
    _ce12c["bsdf"].inputs["Coat Roughness"].default_value = 0.20

# Luminous crisp ivory + deep indigo side bevels over clear Sanctuary night sky (ZERO foreground cloud occlusion!)
p_L14a = build_sculpted_3d_phrase(
    "L14a", typo_col,
    words_data=[
        {"text": "Hontou wa", "start": 63.60, "end": 64.84},
        {"text": "boku mo",   "start": 64.84, "end": 65.54},
    ],
    font_obj=FONT_SANS, id_text="Sejujurnya aku pun", font_id=FONT_SANS,
    size=0.58, id_size=0.440, extrude=0.074, bevel=0.0,
    front_lit=(1.0, 0.995, 1.0, 1.0), front_dim=(0.94, 0.96, 1.0, 1.0),
    side_metal_col=(0.30, 0.06, 0.28, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.04, word_space=1.35, lit_emit_cap=2.05,
    add_soft_scrim=True, scrim_alpha=0.42, scrim_color=(0.008, 0.012, 0.048, 1.0), scrim_pad=(0.65, 0.45)
)

p_L14b = build_sculpted_3d_phrase(
    "L14b", typo_col,
    words_data=[
        {"text": "iitai", "start": 65.54, "end": 66.48},
        {"text": "nda",   "start": 66.48, "end": 66.94},
    ],
    font_obj=FONT_SERIF, id_text="ingin mengatakan itu", font_id=FONT_SANS,
    size=0.86, id_size=0.500, extrude=0.086, bevel=0.0,
    front_lit=(1.00, 0.96, 0.99, 1.0), front_dim=(0.94, 0.88, 0.96, 1.0),
    side_metal_col=(0.44, 0.06, 0.32, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.05, word_space=1.22, lit_emit_cap=2.05, italic_shear=0.18,
    add_soft_scrim=True, scrim_alpha=0.42, scrim_color=(0.008, 0.012, 0.048, 1.0), scrim_pad=(0.65, 0.45)
)

# ---------------------------------------------------------------------------
# ACT III REFACTOR CINEMA CAMERA CHOREOGRAPHY:
# - Zone 6: Real MacBook Pro on study desk INSIDE Unified 1K Apartment (Cold Blue-Violet Night!)
# - Zone 7: Sunset Rooftop Fence & Freefall Together (Orange-Coral-Pink!)
# - Zone 8A: EXACT SAME Unified 1K Apartment in Sunset Zero-G Mode (open balcony, billowing curtains, floating props, frameless L11 HUD!)
# - Zone 8B: Midnight Blue + Neon Magenta Cloud Sanctuary with Frameless Frosted-Glass HUD!
# ---------------------------------------------------------------------------
_btn_p  = z6_am["btn_pos"]
_port_p = z6_am["portal_pos"]
_scr_c  = z6_am["scr_center"]
_scr_n  = z6_am["scr_normal"]
_scr_r  = z6_am["scr_right"]
_scr_u  = z6_am["scr_up"]

# Exact world center of Sunset Rooftop Girl for mathematical Hitchcock Vertigo Dolly-Zoom (45.55s..47.00s)!
bpy.context.view_layer.update()
_girl_w = get_object_world_bbox_center(z7_sun["roof_girl"])
# Vertigo Dolly-Zoom axis: at 45.55s lens=35mm at d0=7.4m -> at 47.00s lens=65mm at d1=d0*(65/35)=13.74m!
_dz_start = Vector((-0.66, 94.35, 2.52))
_dz_dir   = (_dz_start - _girl_w).normalized()
_dz_d0    = (_dz_start - _girl_w).length
_dz_mid   = _girl_w + _dz_dir * (_dz_d0 * (50.0 / 35.0))
_dz_end   = _girl_w + _dz_dir * (_dz_d0 * (65.0 / 35.0))

def _t3(v): return (round(v.x, 4), round(v.y, 4), round(v.z, 4))

CAM_POS_KEYS = [
    # 1. Zone 6: Circle Match-Cut Radial Iris Reveal centered on (0.5, 0.5) MacBook UI -> Dolly-Out -> Macro Play Click -> Album Art Portal Push-Through!
    (40.20, _t3(_btn_p + _scr_n * 0.34), 'smooth'),                                 # Aligned dead-center (0.5, 0.5) for Circle Match-Cut from Act II ripples!
    (40.45, _t3(_btn_p + _scr_n * 0.44), 'smooth'),                                 # Radial iris finishes opening -> smooth dolly-out to wide 1K desk!
    (41.80, _t3(_scr_c + _scr_n * 0.84 - _scr_r * 0.14 + _scr_u * 0.06), 'smooth'), # HERO 01: Real MacBook Pro + Apple Music UI on lived-in desk!
    (43.40, _t3(_btn_p + _scr_n * 0.42 - _scr_r * 0.03 + _scr_u * 0.015), 'smooth'),# Retina glass close-up approaching 3D '▶ Play' pill!
    (44.58, _t3(_btn_p + _scr_n * 0.25 + _scr_u * 0.004), 'smooth'),                # HERO 02: Tack-sharp macro click + Retina subpixel glass at 44.58s!
    (44.74, _t3(_port_p + _scr_n * 0.17), 'smooth'),                                # Align straight onto AM_CoverArt_Portal sunset rooftop preview!
    (44.83, _t3(_port_p + _scr_n * 0.118), 'smooth'),                               # Flying straight into razor-sharp AM_CoverArt_Portal!
    (44.91, _t3(_port_p + _scr_n * 0.068), 'cut'),                                  # Portal outer bezel exits frame cleanly -> cuts straight into real Zone 7A!
    # 2. Zone 7A: Sunset Rooftop + TRUE DOLLY-ZOOM ("Vertigo", 45.55s..47.00s: dolly-out while zooming 35mm -> 65mm locked on Girl!)
    (44.95, (-0.42,  93.55,  2.72), 'smooth'),
    (45.55, _t3(_dz_start), 'smooth'),                                              # Vertigo start: lens=35.0mm, Girl & Boy + diagonal fence!
    (46.28, _t3(_dz_mid),   'smooth'),                                              # Vertigo mid:   lens=50.0mm, background compresses behind Girl!
    (47.00, _t3(_dz_end),   'smooth'),                                              # Vertigo end:   lens=65.0mm, dramatic telephoto compression!
    (47.38, (-0.90, 100.80,  1.65), 'cut'),
    # 3. Zone 7B: Iconic 3D Freefall Together - Organic Swaying Parallax Orbit around Living 2.5D Couple (anti-dizzy, zero foot crop!)
    (47.44, (-1.65, 211.35,  0.36), 'smooth'),
    (48.35, (-1.15, 211.50,  0.14), 'smooth'),
    (49.45, ( 0.05, 211.75, -0.14), 'smooth'),
    (50.65, ( 1.38, 212.15,  0.30), 'smooth'),
    (51.60, ( 1.65, 212.35,  0.04), 'smooth'),
    (52.30, ( 1.78, 212.55, -0.16), 'smooth'),
    (52.58, ( 1.85, 212.90, -0.35), 'cut'),
    # 4. Zone 8A: SAME UNIFIED 1K APARTMENT IN SUNSET ZERO-G MODE (0.25s cross-dissolve 52.45..52.70s!)
    (52.62, (-1.28, 361.30,  1.42), 'smooth'),
    (53.05, (-1.12, 361.55,  1.44), 'smooth'),
    (54.85, (-0.28, 362.50,  1.48), 'smooth'),
    (56.18, (-0.22, 362.65,  1.48), 'smooth'),
    # 5. Sunset Zero-G Room Breakout (L12a shifted clear of bed/arch -> L12b -> L12c -> clean cut at 61.18 -> 61.20s!)
    (56.50, (-1.42, 362.50,  1.52), 'smooth'),
    (58.10, (-1.30, 362.72,  1.52), 'smooth'),
    (58.55, ( 0.62, 363.55,  1.44), 'smooth'),
    (59.65, ( 0.48, 363.95,  1.46), 'smooth'),
    (59.95, ( 0.28, 364.45,  1.48), 'smooth'),
    (61.18, ( 0.05, 365.40,  1.54), 'cut'),
    # 6. Zone 8B: Midnight Blue + Neon Magenta Cloud Sanctuary - TRUE 3D Glass Monolith (+10 deg yaw + gentle lateral camera parallax!)
    (61.20, (-2.10, 440.15,  2.76), 'smooth'),
    (62.45, (-1.52, 440.25,  2.86), 'smooth'), # HERO 38: Natural 3D perspective angle revealing slim chamfered glass thickness + crisp PIL lyrics!
    (63.48, (-0.82, 440.75,  2.88), 'smooth'),
    (63.82, ( 1.85, 445.60,  2.72), 'smooth'),
    # 7. Midnight Blue & Neon Magenta Climax Leap (L14a safe margin across 65.20..65.45s -> L14b!)
    (64.25, ( 2.25, 449.60,  3.00), 'smooth'),
    (64.65, ( 2.15, 450.30,  3.10), 'smooth'),
    (65.30, ( 2.22, 451.15,  3.22), 'smooth'),
    (65.70, ( 2.35, 451.80,  3.35), 'smooth'),
    (66.25, ( 2.45, 452.60,  3.48), 'smooth'),
    (67.50, ( 2.55, 454.00,  3.90), 'smooth'),
]

CAM_LOOK_KEYS = [
    # 1. Unified 1K Study Desk MacBook Pro -> Album Art Portal Center
    (40.20, _t3(_btn_p), 'smooth'),
    (40.45, _t3(_btn_p), 'smooth'),
    (41.80, _t3(_scr_c), 'smooth'),
    (43.40, _t3(_btn_p + _scr_r * 0.008 + _scr_u * 0.005), 'smooth'),
    (44.58, _t3(_btn_p), 'smooth'),
    (44.74, _t3(_port_p), 'smooth'),
    (44.83, _t3(_port_p), 'smooth'),
    (44.91, _t3(_port_p), 'cut'),
    # 2. Sunset Rooftop Fence & Hitchcock Vertigo Dolly-Zoom locked dead-on Girl!
    (44.95, _t3(_girl_w), 'smooth'),
    (45.55, _t3(_girl_w), 'smooth'),
    (46.28, _t3(_girl_w), 'smooth'),
    (47.00, _t3(_girl_w), 'smooth'),
    (47.38, ( 1.60, 104.50,  0.20), 'cut'),
    # 3. Freefall Together
    (47.44, ( 0.00, 220.00,  0.02), 'smooth'),
    (48.35, ( 0.00, 220.00,  0.02), 'smooth'),
    (50.65, ( 0.00, 220.00, -0.02), 'smooth'),
    (52.30, ( 0.00, 220.00, -0.08), 'smooth'),
    (52.58, ( 0.00, 220.00, -0.18), 'cut'),
    # 4. Sunset Zero-G Unified 1K Apartment
    (52.62, (-0.06, 365.20,  1.44), 'smooth'),
    (53.05, (-0.10, 365.20,  1.46), 'smooth'),
    (54.85, (-0.14, 365.20,  1.48), 'smooth'),
    (56.18, (-0.14, 365.20,  1.48), 'smooth'),
    # 5. Sunset Zero-G Breakout
    (56.50, ( 1.45, 364.55,  1.48), 'smooth'),
    (58.10, ( 1.45, 364.65,  1.48), 'smooth'),
    (58.55, (-0.20, 368.50,  1.44), 'smooth'),
    (59.65, (-0.20, 368.60,  1.46), 'smooth'),
    (59.95, (-0.15, 369.40,  1.48), 'smooth'),
    (61.18, (-0.10, 370.40,  1.52), 'cut'),
    # 6. Midnight Blue + Neon Magenta Cloud Sanctuary (3D Glass Monolith aim -> clean L14a/L14b aim!)
    (61.20, (-0.95, 446.80,  2.90), 'smooth'),
    (62.45, (-0.95, 446.80,  2.92), 'smooth'),
    (63.48, (-0.95, 446.80,  2.94), 'smooth'),
    (63.82, ( 2.40, 460.00,  2.95), 'smooth'),
    (64.25, ( 2.85, 467.00,  3.25), 'smooth'),
    (64.65, ( 2.90, 467.50,  3.35), 'smooth'),
    (65.30, ( 2.95, 468.00,  3.45), 'smooth'),
    (65.70, ( 3.10, 468.20,  3.55), 'smooth'),
    (66.25, ( 3.20, 468.50,  3.65), 'smooth'),
    (67.50, ( 3.20, 470.00,  4.10), 'smooth'),
]

# ANTI-DIZZY DUTCH ROLL: strictly [-12 deg, +12 deg] everywhere, with SOLE exception +/-25 deg ONLY in 47.50s..49.50s climax fall!
CAM_ROLL_KEYS = [
    (40.20,   0.0, 'smooth'),
    (44.91,   0.0, 'cut'),
    (44.95,  -4.5, 'smooth'),
    (47.38,  -7.0, 'cut'),
    (47.44, -10.5, 'smooth'),
    (48.35,  -7.5, 'smooth'),  # Graceful organic anti-dizzy sway across freefall!
    (49.45,  -1.5, 'smooth'),
    (50.65,   7.5, 'smooth'),
    (52.58,  10.5, 'cut'),
    (52.62,   0.0, 'smooth'),
    (61.18,   0.0, 'cut'),
    (61.20,   0.0, 'smooth'),
    (67.50,   0.0, 'smooth'),
]

CAM_LENS_KEYS = [
    (40.20, 46.0, 'smooth'),   # Tight circle match-cut iris opening on MacBook UI center
    (40.45, 40.0, 'smooth'),
    (41.80, 32.0, 'smooth'),   # Wide cozy study desk MacBook Pro
    (43.40, 44.0, 'smooth'),
    (44.58, 54.0, 'smooth'),   # Macro click on 3D '▶ Play' pill + Retina glass!
    (44.74, 52.0, 'smooth'),
    (44.83, 56.0, 'smooth'),   # Album Art Portal push-through!
    (44.91, 60.0, 'cut'),
    # Hitchcock Vertigo Dolly-Zoom on Sunset Rooftop Fence: 35.0mm (45.55s) -> 65.0mm (47.00s)!
    (44.95, 32.0, 'smooth'),
    (45.55, 35.0, 'smooth'),
    (46.28, 50.0, 'smooth'),
    (47.00, 65.0, 'smooth'),
    (47.38, 36.0, 'cut'),
    # Freefall Together: 6% wider framing on 50.65..52.58s -> ZERO foot crop!
    (47.44, 30.0, 'smooth'),
    (48.35, 30.0, 'smooth'),
    (50.65, 31.5, 'smooth'),
    (52.30, 27.5, 'smooth'),
    (52.58, 27.0, 'cut'),
    # Sunset Zero-G 1K Apartment
    (52.62, 22.0, 'smooth'),
    (53.05, 22.5, 'smooth'),
    (54.85, 29.0, 'smooth'),
    (56.50, 24.5, 'smooth'),
    (58.55, 24.0, 'smooth'),
    (59.95, 26.0, 'smooth'),
    (61.18, 24.0, 'cut'),
    # Midnight Blue + Neon Magenta Cloud Sanctuary (Frontal HUD -> L14a/L14b)
    (61.20, 31.0, 'smooth'),
    (62.45, 32.0, 'smooth'),
    (63.48, 31.0, 'smooth'),
    (64.05, 28.0, 'smooth'),
    (64.65, 28.0, 'smooth'),
    (65.30, 28.0, 'smooth'),
    (66.25, 30.5, 'smooth'),
    (67.50, 32.5, 'smooth'),
]

def place_phrase_at_hold(p_ent, t_hold, dist, off_right=0.0, off_up=0.0, eyaw=0.0, epitch=-2.0):
    cp = eval_keyed_spline(CAM_POS_KEYS,  t_hold, vec=True)
    cl = eval_keyed_spline(CAM_LOOK_KEYS, t_hold, vec=True)
    cr = math.degrees(clamp_roll_rad(t_hold, math.radians(eval_keyed_spline(CAM_ROLL_KEYS, t_hold, vec=False))))
    fwd = (cl - cp).normalized()
    cam_rot = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(cr), 4, 'Z')
    cam_right = (cam_rot @ Vector((1.0, 0.0, 0.0))).normalized()
    cam_up    = (cam_rot @ Vector((0.0, 1.0, 0.0))).normalized()
    p_ent["root"].location = cp + fwd * dist + cam_right * off_right + cam_up * off_up
    orient_phrase_to_cam_lock(p_ent["root"], cp, cl, cr, extra_yaw_deg=eyaw, extra_pitch_deg=epitch)

PHRASE_HOLD_SPECS = [
    (p_L12a, 56.95, 2.95,  0.18,  0.26,   2.0, -2.0),  # Shifted right cleanly inside pink wall well clear of corner & curtain rod tip (Frame 35)!
    (p_L12b, 59.10, 2.35,  0.02,  0.08,  -3.0, -2.0),  # Pulled cleanly IN FRONT OF billowing curtains (Y~366.1 vs curtains 368.14)!
    (p_L12c, 60.45, 1.62, -0.06,  0.08,  -2.0, -2.0),  # Pulled >1.2m cleanly IN FRONT OF BOTH pink curtains (ZERO bleached "mi" on Frame 37)!
    (p_L14a, 64.85, 8.40, -0.30,  0.18,   4.0, -2.0),  # Clear night sky in front of rear clouds!
    (p_L14b, 66.25, 7.60, -0.45,  0.22,   4.0, -2.0),  # Tack-sharp locked DOF luminous finale!
]
for _pe, _th, _d, _or, _ou, _ey, _ep in PHRASE_HOLD_SPECS:
    place_phrase_at_hold(_pe, _th, _d, _or, _ou, _ey, _ep)
bpy.context.view_layer.update()

BEAT_SPECS = [
    ("L12a", p_L12a, 56.24, 58.46, 'ribbon_arc',    0.34, 0.16),
    ("L12b", p_L12b, 58.46, 59.74, 'depth_rush',    0.28, 0.14),
    ("L12c", p_L12c, 59.74, 61.14, 'slam_drop',     0.30, 0.16),  # Ends cleanly before 61.18 -> 61.20s Sanctuary cut!
    ("L14a", p_L14a, 63.60, 65.54, 'monolith_rise', 0.34, 0.16),
    ("L14b", p_L14b, 65.54, 67.32, 'ribbon_arc',    0.36, 0.22),
]

_act3_phrase_centers = {}
_act3_phrase_widths  = {}
for _sk, _pe, _, _, _, _, _ in BEAT_SPECS:
    _cv, _wv = get_phrase_world_bbox(_pe)
    _act3_phrase_centers[_sk] = _cv
    _act3_phrase_widths[_sk]  = _wv

_couple_w = get_object_world_bbox_center(z7_sun["fall_couple"])
_am_bed_w = get_object_world_bbox_center(z8_room["am_bed_obj"])
_am_snc_w = get_object_world_bbox_center(z8_room["am_sanc_obj"])

ACT3_BED_EYE_LEAD = [
    (56.10, 56.55, _am_bed_w, _act3_phrase_centers["L12a"] + Vector((0.0, 0.0, 0.46))),
    (58.25, 58.75, _act3_phrase_centers["L12a"] + Vector((0.0, 0.0, 0.46)), _act3_phrase_centers["L12b"] + Vector((0.0, 0.0, 0.42))),
    (59.55, 60.05, _act3_phrase_centers["L12b"] + Vector((0.0, 0.0, 0.42)), _act3_phrase_centers["L12c"] + Vector((0.0, 0.0, 0.42))),
]
ACT3_SANC_EYE_LEAD = [
    (63.40, 64.05, _am_snc_w, _act3_phrase_centers["L14a"]),
    (65.30, 65.85, _act3_phrase_centers["L14a"], _act3_phrase_centers["L14b"]),
]

def _act3_focus_dist(t, pos, look):
    if t < 44.93:
        return max(0.02, (look - pos).length)
    if 44.95 <= t < 47.40:
        return max(0.25, (_girl_w - pos).length)
    if 47.40 <= t < 52.60:
        return max(0.25, (_couple_w - pos).length)
    for _sk, ent, t0_b, t1_b, _, _, _ in BEAT_SPECS:
        if t0_b <= t < t1_b:
            return max(0.25, (_act3_phrase_centers[_sk] - pos).length)
    return max(0.20, (look - pos).length)

scene.frame_start = 0
scene.frame_end = TOTAL_FRAMES

ACT3_HOLD_WINDOWS = [
    (41.65, 42.10), (44.45, 44.62), (45.42, 45.66), (48.20, 48.55), (50.45, 50.85),
    (53.00, 56.10), (56.45, 58.10), (58.65, 59.60), (60.05, 60.95),
    (61.35, 63.40), (64.25, 65.35), (65.80, 67.15),
]
setup_cinema_camera_fcurves(
    cam_obj, cam_data, CAM_POS_KEYS, CAM_LOOK_KEYS, CAM_ROLL_KEYS, CAM_LENS_KEYS,
    fps=FPS, t_start=ACT3_START, total_frames=TOTAL_FRAMES,
    focus_dist_fn=_act3_focus_dist,
    hold_windows=ACT3_HOLD_WINDOWS,
    noise_ranges=[(40.55, 44.45), (45.00, 47.30), (52.75, 61.10)],
    cut_times=[44.91, 47.38, 52.58, 61.18],
    extra_sample_times=[40.33, 44.58, 44.83, 45.55, 46.28, 47.00, 50.65, 52.30, 56.50, 61.20, 62.45, 65.30],
)

# Attach Cam_Focus_Anchor Empty + DAMPED_TRACK (influence=0.75 on couple & lyrics, 0.0 on MacBook Portal / Iris Match-Cut / Vertigo / Frontal HUD!)
ACT3_ANCHOR_KEYS = [
    (40.20, _btn_p, 'smooth'),
    (44.91, _port_p, 'cut'),
    (44.95, _girl_w, 'smooth'),
    (47.38, _girl_w, 'cut'),
    (47.44, _couple_w, 'smooth'),
    (52.58, _couple_w, 'cut'),
    (52.62, _am_bed_w, 'smooth'),
    (56.18, _am_bed_w, 'smooth'),
    (57.35, _act3_phrase_centers["L12a"], 'smooth'),
    (59.10, _act3_phrase_centers["L12b"], 'smooth'),
    (60.45, _act3_phrase_centers["L12c"], 'smooth'),
    (61.18, _act3_phrase_centers["L12c"], 'cut'),
    (61.20, _am_snc_w, 'smooth'),
    (63.48, _am_snc_w, 'smooth'),
    (64.85, _act3_phrase_centers["L14a"], 'smooth'),
    (66.25, _act3_phrase_centers["L14b"], 'smooth'),
    (67.50, _act3_phrase_centers["L14b"], 'smooth'),
]
ACT3_ANCHOR_INF = [
    (40.20, 0.00), (44.95, 0.00), (47.38, 0.00),
    (47.55, 0.75), (52.40, 0.75), (52.55, 0.00),
    (53.00, 0.75), (61.05, 0.75), (61.16, 0.00),
    (63.55, 0.00), (63.85, 0.75), (67.50, 0.75),
]
cam_focus_anchor, cam_damped_track = attach_focus_anchor(
    cam_obj, col, ACT3_ANCHOR_KEYS, ACT3_ANCHOR_INF, fps=FPS, t_start=ACT3_START, total_frames=TOTAL_FRAMES
)

# Audio-Reactive 30Hz-140Hz Bass Driver synced to ACT3_START=40.20s!
bass_drv = bake_audio_bass_driver(scene, col, WAV_PATH, FPS, t_offset_sec=ACT3_START, low=30.0, high=140.0)
enforce_eevee_no_dither(scene)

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

def set_am_lyr_tex(tex_node, t_sec):
    if not AM_LYR_KEYS or tex_node is None:
        return
    target_k = int(round(t_sec * 24.0))
    best_k = min(AM_LYR_KEYS, key=lambda k: abs(k - target_k))
    fp = os.path.join(AM_LYR_DIR, f"lyr_{best_k:04d}.png")
    swap_image_node_file(tex_node, fp, colorspace='sRGB')

def eval_dynamic_props(fr):
    t = ACT3_START + fr / FPS
    scene.frame_set(fr)

    in_cut = (44.88 <= t <= 44.98) or (47.34 <= t <= 47.46) or (52.54 <= t <= 52.64) or (61.15 <= t <= 61.22)
    scene.render.use_motion_blur = ALLOW_MOTION_BLUR and (not in_cut)
    scene.render.motion_blur_shutter = 0.38

    in_am_studio = (t < 44.93)
    in_sun_roof  = (44.93 <= t < 47.40)
    in_sun_fall  = (47.40 <= t < 52.60)
    in_bed       = (52.60 <= t < 61.20)
    in_sanc      = (t >= 61.20)

    set_tree_vis(z6_am["root"],        in_am_studio)
    set_tree_vis(z7_sun["roof_root"],  in_sun_roof)
    set_tree_vis(z7_sun["fall_root"],  in_sun_fall)
    set_tree_vis(z8_room["bed_root"],  in_bed)
    set_tree_vis(z8_room["sanc_root"], in_sanc)

    # Dynamic Shallow DoF locked LIVE to active 3D text/HUD/subject center with fstop >= 2.4 (100% razor-sharp "iitai nda" on Frame 40!)
    cam_data.dof.use_dof = True
    active_w = 0.0
    active_sk = None
    for _sk, _ent, t0_b, t1_b, _, _, _ in BEAT_SPECS:
        if t0_b <= t < t1_b:
            active_w = _act3_phrase_widths.get(_sk, 2.2)
            active_sk = _sk
            break
    if active_sk is not None:
        cam_data.dof.focus_distance = max(0.5, (_act3_phrase_centers[active_sk] - cam_obj.matrix_world.translation).length)
    elif in_bed and 53.45 <= t < 56.30:
        # Lock live DoF strictly onto AM_WallBedScreen (Frame 34) so album art, icons & lyrics match Frame 38 razor sharpness!
        cam_data.dof.focus_distance = max(0.8, (_am_bed_w - cam_obj.matrix_world.translation).length)
    elif in_sanc and t < 63.60:
        cam_data.dof.focus_distance = max(1.0, (_am_snc_w - cam_obj.matrix_world.translation).length)
    if in_am_studio:
        cam_data.dof.aperture_fstop = 8.0 if t >= 44.50 else (2.8 if t >= 43.40 else 2.4)
    elif in_sun_roof or in_sun_fall:
        cam_data.dof.aperture_fstop = 3.2 if in_sun_roof else 3.4
    elif in_bed:
        if 53.45 <= t < 56.30:
            cam_data.dof.aperture_fstop = 4.0
        elif 58.46 <= t < 59.74:
            # Slightly shallower DoF during L12b keeps "boku no te wo" 100% tack-sharp while softly separating background window mullions!
            cam_data.dof.aperture_fstop = compute_dynamic_fstop(cam_data.dof.focus_distance, active_w, cam_data.lens, min_fstop=1.8, max_fstop=2.4)
        else:
            cam_data.dof.aperture_fstop = compute_dynamic_fstop(cam_data.dof.focus_distance, active_w, cam_data.lens, min_fstop=2.4, max_fstop=3.6)
    else:
        if t < 63.55:
            # Keep entire angled 3D Glass Monolith + crisp PIL lyrics razor-sharp across +10 deg yaw depth!
            cam_data.dof.aperture_fstop = 4.2
        else:
            cam_data.dof.aperture_fstop = compute_dynamic_fstop(cam_data.dof.focus_distance, active_w, cam_data.lens, min_fstop=2.4, max_fstop=3.6)

    # Compositor Cycles AOV CharAlpha Light Wrap: warm coral sunset wrap on rooftop (0.24) & lush cyan-pink on freefall (0.52)!
    if in_sun_roof:
        comp["set_light_wrap"](0.24, (1.00, 0.50, 0.34))
    elif in_sun_fall:
        u_lw = smootherstep((t - 49.60) / 0.80)
        comp["set_light_wrap"](0.52, (lerp(0.96, 0.44, u_lw), lerp(0.46, 0.82, u_lw), lerp(0.56, 0.96, u_lw)))
    else:
        comp["set_light_wrap"](0.0)

    # Audio-Reactive Bass Pulse (+12%..+18%) on MacBook desk bounce & Sanctuary neon edges!
    bass_m = bass_drv["mult"](fr, 0.12, 0.18)
    if z6_am["apt_info"].get("macbook_bounce_light"):
        _bl6 = z6_am["apt_info"]["macbook_bounce_light"]
        _bl6.energy = _bl6["base_energy"] * bass_m
    if z8_room["apt_sunset"].get("macbook_bounce_light"):
        _bl8 = z8_room["apt_sunset"]["macbook_bounce_light"]
        _bl8.energy = _bl8["base_energy"] * bass_m
    for m_em, base_e in z8_room.get("emissive_mats", []):
        bsdf_e = m_em.node_tree.nodes.get("Principled BSDF")
        if bsdf_e:
            bsdf_e.inputs["Emission Strength"].default_value = base_e * bass_m

    # 1. CHRONOLOGICAL COLOR PROGRESSION + SCENE ANIMATIONS
    if in_am_studio:
        cld_mp.inputs["Scale"].default_value = (1.6, 1.6, 16.0)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        rmp_sky.color_ramp.elements[0].color = (0.036, 0.044, 0.240, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.018, 0.022, 0.135, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.006, 0.008, 0.048, 1.0)
        cld_mix.inputs[7].default_value = (0.26, 0.14, 0.42, 1.0)
        bg_cam.inputs["Strength"].default_value = 0.85
        bg_ref.inputs["Strength"].default_value = 0.65
        animate_wind_curtains(z6_am["apt_info"], t, wind_amp=0.12, wind_speed=2.2)

        # Animate 3D '▶ Play' Pill, Cursor, Click Ripple & AM_CoverArt_Portal Push-Through!
        bp = z6_am["btn_local"]
        cur = z6_am["cursor_root"]
        if t < 41.40:
            cur.location = (bp.x + 0.085, bp.y - 0.0026, bp.z - 0.065)
            set_tree_vis(cur, False)
        else:
            set_tree_vis(cur, t < 44.70)
            u_c = smootherstep((t - 41.40) / 2.75)
            cx = lerp(bp.x + 0.085, bp.x + 0.009, u_c)
            cz = lerp(bp.z - 0.055, bp.z - 0.003, u_c) + 0.008 * math.sin(math.pi * u_c)
            cur.location = (cx, bp.y - 0.0026, cz)
        u_hov = smootherstep((t - 43.95) / 0.30)
        # Authentic Tactile UI Pill Press (micro scale-down 1.0 -> 0.94 -> 1.0 + pill-hugging soft glow, ZERO giant white ring!)
        u_prs = math.sin(math.pi * clamp01((t - 44.50) / 0.14)) if (44.50 <= t <= 44.64) else 0.0
        sc_btn = 1.0 - 0.06 * u_prs
        z6_am["btn_root"].location = (bp.x, bp.y + 0.0014 * u_prs, bp.z)
        z6_am["btn_root"].scale = (sc_btn, 1.0, sc_btn)
        z6_am["btn_emit"].outputs[0].default_value = 1.16 + 0.16 * u_hov + 0.30 * u_prs
        pg_o = z6_am["pill_glow_obj"]
        pg_a = clamp01(0.14 * u_hov + 0.58 * u_prs) if (43.95 <= t < 44.74) else 0.0
        pg_o.hide_render = (pg_a < 0.01); pg_o.hide_viewport = (pg_a < 0.01)
        z6_am["pill_glow_al"].outputs[0].default_value = pg_a

        # AM_CoverArt_Portal: wakes crisply across 44.28..44.54s so sunset rooftop is 100% vivid on Play click (44.58s) & razor-sharp through 44.83s!
        u_port = smootherstep((t - 44.28) / 0.26) if t >= 44.28 else 0.0
        z6_am["portal_alpha"].outputs[0].default_value = u_port
        z6_am["portal_obj"].hide_render = (u_port < 0.01)

    elif in_sun_roof:
        cld_mp.inputs["Scale"].default_value = (1.6, 1.6, 16.0)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        rmp_sky.color_ramp.elements[0].color = (1.00, 0.36, 0.20, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.98, 0.22, 0.38, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.58, 0.10, 0.30, 1.0)
        cld_mix.inputs[7].default_value = (0.88, 0.14, 0.26, 1.0)
        bg_cam.inputs["Strength"].default_value = 1.40
        bg_ref.inputs["Strength"].default_value = 1.15
        animate_rooftop_chars(z7_sun, t)
        animate_mv_butterflies(z7_sun["roof_bfly"], t, t_ref=44.95)

    elif in_sun_fall:
        dt_f = max(0.0, t - 47.40)
        cld_mp.inputs["Scale"].default_value = (14.0, 14.0, 1.35)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, -dt_f * 1.45)
        # Smooth cyan-sky -> coral-pink sunset blend across 52.45..52.60s leading into 0.25s cross-dissolve!
        u_xd = smootherstep((t - 52.45) / 0.15) if t >= 52.45 else 0.0
        rmp_sky.color_ramp.elements[0].color = (lerp(0.14, 1.00, u_xd), lerp(0.38, 0.34, u_xd), lerp(0.48, 0.20, u_xd), 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.98, lerp(0.26, 0.28, u_xd), lerp(0.32, 0.46, u_xd), 1.0)
        rmp_sky.color_ramp.elements[2].color = (lerp(0.86, 0.30, u_xd), lerp(0.22, 0.14, u_xd), lerp(0.54, 0.42, u_xd), 1.0)
        cld_mix.inputs[7].default_value = (1.00, 0.52, 0.44, 1.0)
        bg_cam.inputs["Strength"].default_value = lerp(1.28, 1.42, u_xd)
        bg_ref.inputs["Strength"].default_value = 0.98
        animate_sunset_fall(z7_sun, t, t_fall_start=47.40)
        animate_mv_butterflies(z7_sun["fall_bfly"], t, t_ref=47.40)

    elif in_bed:
        cld_mp.inputs["Scale"].default_value = (1.6, 1.6, 16.0)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        rmp_sky.color_ramp.elements[0].color = (1.00, 0.34, 0.20, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.98, 0.28, 0.46, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.30, 0.14, 0.42, 1.0)
        cld_mix.inputs[7].default_value = (1.00, 0.54, 0.46, 1.0)
        bg_cam.inputs["Strength"].default_value = 1.42
        bg_ref.inputs["Strength"].default_value = 1.05
        # Smooth light ramp-in across 52.60..52.75s + electric cyan window accent during L12b (58.45s..59.70s)!
        u_bed_in = smootherstep((t - 52.58) / 0.16)
        u_cyan_w = smootherstep((t - 58.35) / 0.25) * (1.0 - smootherstep((t - 59.55) / 0.25))
        for _al in z8_room["apt_sunset"].get("ambient_lights", []):
            if _al.name.endswith("CyanWinRim"):
                _al.energy = 155.0 * u_cyan_w
            else:
                _al.energy = _al["base_energy"] * lerp(0.35, 1.0, u_bed_in) * (1.0 - 0.35 * u_cyan_w)
        if u_cyan_w > 0.01:
            rmp_sky.color_ramp.elements[0].color = (lerp(1.00, 0.09, u_cyan_w), lerp(0.34, 0.56, u_cyan_w), lerp(0.20, 0.82, u_cyan_w), 1.0)
            rmp_sky.color_ramp.elements[1].color = (lerp(0.98, 0.12, u_cyan_w), lerp(0.28, 0.46, u_cyan_w), lerp(0.46, 0.88, u_cyan_w), 1.0)
            bg_cam.inputs["Strength"].default_value = lerp(1.42, 1.18, u_cyan_w)
        set_am_sing_tex(z8_room["tex_am_bed"], t)
        set_am_lyr_tex(z8_room.get("tex_lyr_bed"), t)
        # Hide L11 HUD during wide establishing shot (53.05s) so it NEVER bleeds onto brown wall on Frame 33; show cleanly for L11 (53.45..56.30s)!
        set_tree_vis(z8_room["am_bed_obj"], 53.45 <= t < 56.30)
        # Keep curtain breeze gentler during L12c (59.65..61.20s) so right curtain NEVER blows inward in front of "kimi" (Frame 37)!
        curt_amp = 0.28 if (t >= 59.65) else 0.64
        animate_wind_curtains(z8_room["apt_sunset"], t, wind_amp=curt_amp, wind_speed=3.2)
        zg_str = 0.42 if (56.20 <= t <= 58.45) else 1.0
        animate_room_zero_g(z8_room["apt_sunset"], t, t_ref=52.60, strength=zg_str)
        animate_mv_butterflies(z8_room["bed_bfly"], t, t_ref=52.60, eye_lead_paths=ACT3_BED_EYE_LEAD)
        is_12b = (58.46 <= t < 59.74)
        is_12c = (59.70 <= t < 61.20)
        L_TYPO_KEY.data.energy = 240.0 if is_12c else (115.0 if is_12b else 220.0)
        L_TYPO_KEY.data.color  = (1.00, 0.88, 0.84)
        L_TYPO_RIM.data.energy = 95.0 if is_12c else (42.0 if is_12b else 78.0)
        L_TYPO_RIM.data.color  = (1.00, 0.34, 0.56)

    else:
        cld_mp.inputs["Scale"].default_value = (1.6, 1.6, 16.0)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        rmp_sky.color_ramp.elements[0].color = (0.020, 0.042, 0.235, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.008, 0.018, 0.125, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.003, 0.007, 0.048, 1.0)
        cld_mix.inputs[7].default_value = (0.82, 0.12, 0.50, 1.0)
        bg_cam.inputs["Strength"].default_value = 1.12
        bg_ref.inputs["Strength"].default_value = 0.72
        set_am_sing_tex(z8_room["tex_am_sanc"], t)
        set_am_lyr_tex(z8_room.get("tex_lyr_sanc"), t)
        # Clean smooth Sanctuary 3D Glass Monolith fade-in right from 61.20s (ZERO white glitch frame at 61.20s!)
        _s_fade = lerp(0.66, 0.99, smootherstep((t - 61.20) / 0.22))
        if z8_room.get("am_sanc_fade"):
            z8_room["am_sanc_fade"].outputs[0].default_value = _s_fade
        if z8_room.get("am_lyr_sanc_fade"):
            z8_room["am_lyr_sanc_fade"].outputs[0].default_value = _s_fade
        set_tree_vis(z8_room["bb_sanc_mv"]["root"], t >= 63.60)
        if t >= 63.60:
            set_clip_tex(z8_room["bb_sanc_mv"], "act3_4", max(0.0, t - 61.20))
        animate_mv_butterflies(z8_room["sanc_bfly"], t, t_ref=61.20, eye_lead_paths=ACT3_SANC_EYE_LEAD)
        L_TYPO_KEY.data.energy = 320.0
        L_TYPO_KEY.data.color  = (0.88, 0.94, 1.00)
        L_TYPO_RIM.data.energy = 115.0
        L_TYPO_RIM.data.color  = (1.00, 0.14, 0.58)

    # 2. Smooth Cinematic Transition Veils:
    #    - 40.20..40.45s: 0.25s RADIAL IRIS REVEAL (#FF4D8D-tinted midnight rim) matching Act II circular water ripples!
    #    - 44.88..44.98s: subtle soft coral breath after flying through AM_CoverArt_Portal (ZERO pink wash at 44.83s!)
    #    - 52.45..52.70s: 0.25s cross-dissolve from cyan sky into blazing coral-pink sunset 1K room!
    #    - 61.08..61.32s: deep low-luminance midnight indigo veil (Strength=0.40, va<=0.32 -> ZERO white glare/glitch at 61.20s!)
    va = 0.0
    vcol = (0.008, 0.012, 0.044, 1.0)
    vstr = 0.65
    v_iris_on.outputs[0].default_value = 0.0
    if t < 40.46:
        u_ir = smootherstep((t - 40.20) / 0.25)
        v_iris_on.outputs[0].default_value = 1.0
        v_iris_rad.outputs[0].default_value = lerp(0.05, 1.15, u_ir)
        va = lerp(0.96, 0.0, smootherstep((t - 40.40) / 0.06))
        vcol = (0.04, 0.010, 0.032, 1.0)  # Deep midnight velvet outside the glowing #FF4D8D iris ring!
        vstr = 0.55
    elif 44.88 <= t <= 45.02:
        va = smootherstep((t - 44.88) / 0.05) * (1.0 - smootherstep((t - 44.93) / 0.09)) * 0.42
        vcol = (0.98, 0.36, 0.32, 1.0)
        vstr = 0.85
    elif 47.26 <= t <= 47.52:
        va = smootherstep((t - 47.26) / 0.14) * (1.0 - smootherstep((t - 47.40) / 0.12)) * 0.55
        vcol = (0.96, 0.34, 0.40, 1.0)
        vstr = 0.85
    elif 52.45 <= t <= 52.70:
        # True 0.25s cross-dissolve (52.45..52.70s) bridging cyan freefall sky -> Sunset Zero-G 1K apartment!
        va = smootherstep((t - 52.45) / 0.13) * (1.0 - smootherstep((t - 52.58) / 0.12)) * 0.64
        vcol = (0.86, 0.36, 0.44, 1.0)
        vstr = 0.82
    elif 61.08 <= t <= 61.32:
        # Deep controlled indigo seam - strictly low luminance so ZERO white frame/glare EVER occurs at 61.20s!
        va = smootherstep((t - 61.08) / 0.10) * (1.0 - smootherstep((t - 61.19) / 0.13)) * 0.34
        vcol = (0.010, 0.015, 0.062, 1.0)
        vstr = 0.42
    elif t >= 67.28:
        va = smootherstep((t - 67.28) / 0.22) * 0.82
        vcol = (0.008, 0.010, 0.042, 1.0)
        vstr = 0.60

    v_em.inputs["Color"].default_value = vcol
    v_em.inputs["Strength"].default_value = vstr
    v_al.outputs[0].default_value = va
    veil_quad.hide_render = (va < 0.005)
    veil_quad.hide_viewport = (va < 0.005)

    # Animate 3D Kinetic Phrases + Synchronized 2D Static Lower-Third Subtitles (including L11 & L13 HUD beats!)
    active_sub_key, active_sub_alpha = None, 0.0
    if 53.55 <= t < 56.20:
        u11 = smootherstep((t - 53.55) / 0.20) * (1.0 - smootherstep((t - 56.02) / 0.18))
        if u11 > active_sub_alpha:
            active_sub_key, active_sub_alpha = "L11", u11
    elif 61.22 <= t < 63.55:
        u13 = smootherstep((t - 61.22) / 0.20) * (1.0 - smootherstep((t - 63.38) / 0.17))
        if u13 > active_sub_alpha:
            active_sub_key, active_sub_alpha = "L13", u13

    for sub_k, ent, t_min, t_max, style, ent_d, ext_d in BEAT_SPECS:
        if t_min <= t < t_max:
            u_vis = animate_sculpted_phrase(ent, t, style=style, t_min=t_min, t_max=t_max, ent_dur=ent_d, exit_dur=ext_d)
            if sub_k == "L12b":
                # Override animate_sculpted_phrase glossy coat on L12b so front stays deep velvet midnight-indigo (ZERO cyan-sky washout!)
                for _ce12b in ent["chars"]:
                    _ce12b["bsdf"].inputs["Specular IOR Level"].default_value = 0.14
                    _ce12b["bsdf"].inputs["Coat Weight"].default_value = 0.10
                    _ce12b["bsdf"].inputs["Coat Roughness"].default_value = 0.28
            if u_vis > active_sub_alpha:
                active_sub_key, active_sub_alpha = sub_k, u_vis
        else:
            set_tree_vis(ent["root"], False)
    comp["set_subtitle"](active_sub_key, active_sub_alpha)

def normalize_monotonic_mtimes(folder):
    pngs = sorted(fn for fn in os.listdir(folder) if fn.endswith(".png"))
    base_t = time.time() - len(pngs) - 5.0
    for idx_m, fn in enumerate(pngs):
        fp = os.path.join(folder, fn)
        try: os.utime(fp, (base_t + idx_m, base_t + idx_m))
        except OSError: pass

GALLERY = [
    (41.80, "01_41.80s_am_studio_wide.png"),
    (44.56, "02_44.56s_am_play_click_3d.png"),
    (45.55, "03_45.55s_sunset_rooftop_fence.png"),
    (46.75, "04_46.75s_sunset_girl_edge.png"),
    (48.35, "05_48.35s_sunset_fall_embrace_a.png"),
    (50.65, "06_50.65s_sunset_fall_ribbons_b.png"),
    (53.05, "07_53.05s_bedroom_arch_establish.png"),
    (54.85, "08_54.85s_L11_am_wall_bedroom.png"),
    (57.35, "09_57.35s_L12a_pink_arch_gamushara.png"),
    (59.10, "10_59.10s_L12b_cyan_win_bokuno.png"),
    (60.45, "11_60.45s_L12c_crimson_furiharau.png"),
    (62.45, "12_62.45s_L13_am_monolith_sanc.png"),
    (64.65, "13_64.65s_L14a_sanc_hontouwa.png"),
    (66.25, "14_66.25s_L14b_sanc_iitainda.png"),
]

def _world_verts(root_obj):
    pts = []
    def _rec(o):
        if o.type == 'MESH' and len(o.data.vertices) > 0:
            mw = o.matrix_world
            pts.extend([mw @ v.co for v in o.data.vertices])
        for ch in o.children: _rec(ch)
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

if __name__ == "__main__":
    if MODE == "probe":
        print("=== ACT III V2 MATHEMATICAL 3D FRAMING, PLATES, AM-SING & LYRIC PROBE ===", flush=True)
        probe_targets = [
            (41.80, "01 AMWide", None,   ("AMBtn",   z6_am["btn_root"])),
            (44.56, "02 AMPlay", None,   ("AMBtn",   z6_am["btn_root"])),
            (45.55, "03 RoofFn", None,   ("Girl",    z7_sun["roof_girl"])),
            (46.75, "04 RoofEd", None,   ("Girl",    z7_sun["roof_girl"])),
            (48.35, "05 FallA",  None,   ("Couple",  z7_sun["fall_couple"])),
            (50.65, "06 FallB",  None,   ("Couple",  z7_sun["fall_couple"])),
            (53.05, "07 BedEst", None,   ("AMWall",  z8_room["am_bed_obj"])),
            (54.85, "08 L11AM",  None,   ("AMWall",  z8_room["am_bed_obj"])),
            (57.35, "09 L12a",   p_L12a, None),
            (59.10, "10 L12b",   p_L12b, None),
            (60.45, "11 L12c",   p_L12c, None),
            (62.45, "12 L13AM",  None,   ("AMMono",  z8_room["am_sanc_obj"])),
            (64.65, "13 L14a",   p_L14a, ("SancMV",  z8_room["bb_sanc_mv"]["root"])),
            (66.25, "14 L14b",   p_L14b, ("SancMV",  z8_room["bb_sanc_mv"]["root"])),
        ]
        all_ok = True
        for ts_s, lbl, p_ent, extra in probe_targets:
            fr = int(round((ts_s - ACT3_START) * FPS))
            eval_dynamic_props(fr)
            bpy.context.view_layer.update()
            msg = f"[{lbl:8s} t={ts_s:5.2f}s lens={cam_data.lens:4.1f}mm]"
            if p_ent is not None:
                rom_pts = []
                for ce in p_ent["chars"]:
                    rom_pts.extend(_world_verts(ce["obj"]))
                r_u = [world_to_camera_view(scene, cam_obj, p).x for p in rom_pts]
                r_v = [world_to_camera_view(scene, cam_obj, p).y for p in rom_pts]
                r_h = (max(r_v) - min(r_v)) * 720.0
                id_bb = _proj_bbox_2d(p_ent["id_obj"]) if p_ent.get("id_obj") else None
                id_h = (id_bb[3] - id_bb[2]) * 720.0 if id_bb else 0.0
                rat = r_h / max(1.0, id_h)
                ok_u = (min(r_u) > 0.04 and max(r_u) < 0.96)
                ok_v = (min(r_v) > 0.14 and max(r_v) < 0.88)
                msg += f" ROM u[{min(r_u):.2f},{max(r_u):.2f}] v[{min(r_v):.2f},{max(r_v):.2f}] rpx={r_h:.0f} spx={id_h:.0f} rat={rat:.2f}x"
                if not (ok_u and ok_v):
                    msg += " !!WARN_CLIP!!"
                    all_ok = False
            if extra is not None:
                enm, eobj = extra
                ebb = _proj_bbox_2d(eobj)
                if ebb:
                    msg += f" | {enm} u[{ebb[0]:.2f},{ebb[1]:.2f}] v[{ebb[2]:.2f},{ebb[3]:.2f}] z={ebb[4]:.1f}m"
            print(msg, flush=True)
        print(f"=== ACT III V2 PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)

    elif MODE in ("stills", "hero"):
        if ONLY_SET is None:
            for fn in os.listdir(HERO_DIR):
                if fn.endswith(".png"):
                    try: os.remove(os.path.join(HERO_DIR, fn))
                    except OSError: pass
        t0 = time.time()
        rendered_n = 0
        for ts_s, fname in GALLERY:
            prefix = fname.split("_")[0]
            if ONLY_SET is not None and prefix not in ONLY_SET:
                continue
            fr = int(round((ts_s - ACT3_START) * FPS))
            eval_dynamic_props(fr)
            out_p = os.path.join(HERO_DIR, fname)
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            purge_unused_images()
            rendered_n += 1
            print(f"ACT3_V2_HERO t={ts_s:5.2f}s -> {fname} ({time.time()-t0:.1f}s elapsed)", flush=True)
        normalize_monotonic_mtimes(HERO_DIR)
        print(f"ACT3_V2_HERO_DONE ({rendered_n}) in {time.time()-t0:.1f}s", flush=True)

    elif MODE == "seq":
        seq_out_dir = OUT_DIR_OVERRIDE if OUT_DIR_OVERRIDE else SEQ_DIR
        os.makedirs(seq_out_dir, exist_ok=True)
        is_chunk = (FRAME_START is not None or FRAME_END is not None)
        if ONLY_SET is None and not is_chunk and not SKIP_EXISTING:
            for fn in os.listdir(seq_out_dir):
                if fn.endswith(".png"):
                    try: os.remove(os.path.join(seq_out_dir, fn))
                    except OSError: pass
        step_uniform = max(1, int(round(FPS / SEQ_FPS)))
        frames = list(range(step_uniform, TOTAL_FRAMES + 1, step_uniform))
        t0 = time.time()
        rendered_n = 0
        skipped_n = 0
        chunk_lbl = f" chunk=[{FRAME_START if FRAME_START is not None else 0}..{FRAME_END if FRAME_END is not None else TOTAL_FRAMES}]" if is_chunk else ""
        print(f"[ACT3_V2_SEQ] Uniform {SEQ_FPS} FPS (step={step_uniform}/{FPS}f, dt={step_uniform/FPS:.4f}s), total={len(frames)} frames{chunk_lbl} -> {seq_out_dir}", flush=True)
        for idx_s, fr in enumerate(frames):
            if FRAME_START is not None and fr < FRAME_START:
                continue
            if FRAME_END is not None and fr > FRAME_END:
                continue
            prefix = f"{idx_s+1:03d}"
            if ONLY_SET is not None and prefix not in ONLY_SET:
                continue
            ts_s = ACT3_START + fr / FPS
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
                print(f"[ACT3_V2_SEQ] rendered={rendered_n} skipped={skipped_n} ({prefix} {ts_s:.2f}s) | {el:.1f}s elapsed", flush=True)
        if not is_chunk:
            normalize_monotonic_mtimes(seq_out_dir)
        print(f"ACT3_V2_SEQ_DONE (rendered={rendered_n}, skipped={skipped_n}) in {(time.time()-t0)/60:.2f}m", flush=True)

    elif MODE == "qa":
        os.makedirs(QA_OUT, exist_ok=True)
        for ts_s in QA_TIMES:
            fr = int(round((ts_s - ACT3_START) * FPS))
            eval_dynamic_props(fr)
            out_p = os.path.join(QA_OUT, f"qa_{ts_s:05.2f}s.png")
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            purge_unused_images()
            print(f"ACT3_QA t={ts_s:05.2f}s -> {out_p}", flush=True)
