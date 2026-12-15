import bpy
import bmesh
import math
import os
import shutil
import sys
import time
from pathlib import Path
from mathutils import Vector, Matrix
from bpy_extras.object_utils import world_to_camera_view

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from world import (
    clamp01, lerp, vlerp, smootherstep,
    clamp_roll_rad, eval_keyed_spline, orient_phrase_to_cam_lock, link_obj, set_tree_vis,
    build_sculpted_3d_phrase, animate_sculpted_phrase,
    bake_audio_bass_driver, get_object_world_bbox_center, get_phrase_world_bbox,
    compute_dynamic_fstop, setup_cinema_camera_fcurves, attach_focus_anchor,
    build_subtitle_2d_compositor,
    configure_render_engine, swap_image_node_file, purge_unused_images, enforce_eevee_no_dither,
    is_valid_png_file,
)
from act4_world import (
    ARENA_Y_OFFSET,
    build_clockwork_sanctuary,
    animate_clockwork_sanctuary,
    build_live_concert_arena,
    animate_live_concert_arena,
)

# ---------------------------------------------------------------------------
# CLI INTERFACE (100% COMPATIBLE WITH render_act3.py + --start-frame/--end-frame)
# ---------------------------------------------------------------------------
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODE = "hero"     # probe | hero | stills | seq | qa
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
    SEQ_FPS = FPS

BLENDER_DIR  = SCRIPT_DIR.parent
PROJ         = BLENDER_DIR.parent
ASSETS_D     = str(BLENDER_DIR / "assets")
TEX_DIR      = str(BLENDER_DIR / "assets" / "textures")
SUB_DIR      = str(BLENDER_DIR / "assets" / "textures" / "subtitles_2d")
CC0_DIR      = str(BLENDER_DIR / "assets" / "cc0")
HDRI_PATH    = str(BLENDER_DIR / "assets" / "cc0" / "hdris" / "modern_buildings_night_2k.exr")
FONT_DIR     = str(BLENDER_DIR / "assets" / "fonts")
MV_CLIPS_DIR = str(BLENDER_DIR / "assets" / "textures" / "mv_clips")
WAV_PATH     = str(PROJ / "audio" / "audio_v3.wav")
RENDERS_DIR  = str(PROJ / "renders")
HERO_DIR     = str(PROJ / "renders" / "act4" / "hero")
SEQ_DIR      = str(PROJ / "renders" / "act4" / "sequence")
COMBINED_DIR = str(PROJ / "renders" / "combined")
FULL_HERO_D  = str(PROJ / "renders" / "combined" / "full_hero")
CS_DIR       = str(PROJ / "renders" / "combined" / "contact_sheets")
FINAL_DIR    = str(PROJ / "renders" / "final")
for _d in (HERO_DIR, SEQ_DIR, COMBINED_DIR, FULL_HERO_D, CS_DIR, FINAL_DIR):
    os.makedirs(_d, exist_ok=True)

CLIP_COUNTS = {
    nm: len([x for x in os.listdir(os.path.join(MV_CLIPS_DIR, nm)) if x.endswith(".jpg")])
    for nm in os.listdir(MV_CLIPS_DIR)
    if os.path.isdir(os.path.join(MV_CLIPS_DIR, nm))
}

ACT4_START = 67.50
ACT4_END   = 88.00
TOTAL_FRAMES = int(round((ACT4_END - ACT4_START) * FPS))  # 492 frames @ 24 fps (global 1620..2112)

# ---------------------------------------------------------------------------
# HARDWARE-TUNED RENDER ENGINE (BLENDER_EEVEE_NEXT, 1280x720, 14 samples, RT=OFF)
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
scene.view_settings.exposure = 0.14

# Reuse world.py 2-stage AgX lower-third scrim compositor (scrim_grad.png + L15a..L18b.png!)
ACT4_SUB_KEYS = ["L15a", "L15b", "L16a", "L16b", "L17a", "L17b", "L18a", "L18b"]
comp = build_subtitle_2d_compositor(
    scene, SUB_DIR, ACT4_SUB_KEYS,
    glare_threshold=1.55, glare_size=7, glare_mix=-0.62, enable_light_wrap=False
)

col = scene.collection

# ---------------------------------------------------------------------------
# DUAL-SCENE WORLD SHADER:
#   - S06 (t < 78.70s): Deep Midnight Sapphire -> Lavender -> Crimson Sanctuary Sky
#   - S07 (t >= 78.70s): Darkened `modern_buildings_night_2k.exr` + Crisp Procedural Starfield!
# ---------------------------------------------------------------------------
world = bpy.data.worlds.new("Act4DualFinaleWorld")
scene.world = world
world.use_nodes = True
wnt = world.node_tree; wnt.nodes.clear()
w_out = wnt.nodes.new("ShaderNodeOutputWorld")
w_tc  = wnt.nodes.new("ShaderNodeTexCoord")
w_sep = wnt.nodes.new("ShaderNodeSeparateXYZ")
wnt.links.new(w_tc.outputs["Generated"], w_sep.inputs["Vector"])

# Branch A: S06 Clockwork Sanctuary Sky (deep obsidian-sapphire twilight strata)
s06_map = wnt.nodes.new("ShaderNodeMapRange"); s06_map.clamp = True
s06_map.inputs["From Min"].default_value = 0.0; s06_map.inputs["From Max"].default_value = 0.55
wnt.links.new(w_sep.outputs["Z"], s06_map.inputs["Value"])

s06_rmp = wnt.nodes.new("ShaderNodeValToRGB"); s06_rmp.color_ramp.interpolation = 'EASE'
s06_rmp.color_ramp.elements[0].position = 0.00; s06_rmp.color_ramp.elements[0].color = (0.012, 0.022, 0.068, 1.0)
se_mid = s06_rmp.color_ramp.elements.new(0.42); se_mid.color = (0.008, 0.014, 0.048, 1.0)
s06_rmp.color_ramp.elements[-1].position = 0.96; s06_rmp.color_ramp.elements[-1].color = (0.004, 0.006, 0.022, 1.0)
wnt.links.new(s06_map.outputs["Result"], s06_rmp.inputs["Fac"])

bg_s06 = wnt.nodes.new("ShaderNodeBackground")
bg_s06.inputs["Strength"].default_value = 1.05
wnt.links.new(s06_rmp.outputs["Color"], bg_s06.inputs["Color"])

# Branch B: S07 Grand Night Concert Arena:
# - Non-camera rays (reflections/ambient): clamped `modern_buildings_night_2k.exr` (ZERO 255 HDRI flare spikes!)
# - Camera rays: pure deep midnight-obsidian starry night sky (ZERO bright glass office building or blown floodlight behind End Title!)
w_lp = wnt.nodes.new("ShaderNodeLightPath")

hdri_mp = wnt.nodes.new("ShaderNodeMapping")
hdri_mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(42.0))
wnt.links.new(w_tc.outputs["Generated"], hdri_mp.inputs["Vector"])

env_tex = wnt.nodes.new("ShaderNodeTexEnvironment")
if os.path.exists(HDRI_PATH):
    im_hdri = bpy.data.images.load(HDRI_PATH, check_existing=False)
    im_hdri.colorspace_settings.name = 'Linear Rec.709'
    env_tex.image = im_hdri
wnt.links.new(hdri_mp.outputs["Vector"], env_tex.inputs["Vector"])

# Clamp EXR HDR peaks <= 1.8 linear so ZERO 255 white specular explosions reflect off metallic stage trim or trusses!
env_clamp = wnt.nodes.new("ShaderNodeVectorMath"); env_clamp.operation = 'MINIMUM'
env_clamp.inputs[1].default_value = (1.8, 1.8, 1.8)
wnt.links.new(env_tex.outputs["Color"], env_clamp.inputs[0])

hdri_tint = wnt.nodes.new("ShaderNodeMix"); hdri_tint.data_type = 'RGBA'; hdri_tint.blend_type = 'MULTIPLY'
hdri_tint.inputs[0].default_value = 1.0
hdri_tint.inputs[7].default_value = (0.20, 0.26, 0.56, 1.0)
wnt.links.new(env_clamp.outputs["Vector"], hdri_tint.inputs[6])

bg_s07_ref = wnt.nodes.new("ShaderNodeBackground")
bg_s07_ref.inputs["Strength"].default_value = 0.08
wnt.links.new(hdri_tint.outputs[2], bg_s07_ref.inputs["Color"])

# Pure deep midnight concert night sky + dual-scale crisp Voronoi starfield strictly for S07 camera rays!
s07_map = wnt.nodes.new("ShaderNodeMapRange"); s07_map.clamp = True
s07_map.inputs["From Min"].default_value = -0.02; s07_map.inputs["From Max"].default_value = 0.42
wnt.links.new(w_sep.outputs["Z"], s07_map.inputs["Value"])

s07_rmp = wnt.nodes.new("ShaderNodeValToRGB"); s07_rmp.color_ramp.interpolation = 'EASE'
s07_rmp.color_ramp.elements[0].position = 0.00; s07_rmp.color_ramp.elements[0].color = (0.015, 0.016, 0.048, 1.0)
s7e1 = s07_rmp.color_ramp.elements.new(0.28);   s7e1.color = (0.007, 0.010, 0.032, 1.0)
s07_rmp.color_ramp.elements[-1].position = 0.96; s07_rmp.color_ramp.elements[-1].color = (0.002, 0.003, 0.012, 1.0)
wnt.links.new(s07_map.outputs["Result"], s07_rmp.inputs["Fac"])

star_vor = wnt.nodes.new("ShaderNodeTexVoronoi")
star_vor.inputs["Scale"].default_value = 165.0
wnt.links.new(w_tc.outputs["Generated"], star_vor.inputs["Vector"])
star_rmp = wnt.nodes.new("ShaderNodeValToRGB")
star_rmp.color_ramp.elements[0].position = 0.000; star_rmp.color_ramp.elements[0].color = (0.95, 0.95, 1.00, 1.0)
star_rmp.color_ramp.elements[1].position = 0.048; star_rmp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
wnt.links.new(star_vor.outputs["Distance"], star_rmp.inputs["Fac"])

star_vor2 = wnt.nodes.new("ShaderNodeTexVoronoi")
star_vor2.inputs["Scale"].default_value = 310.0
wnt.links.new(w_tc.outputs["Generated"], star_vor2.inputs["Vector"])
star_rmp2 = wnt.nodes.new("ShaderNodeValToRGB")
star_rmp2.color_ramp.elements[0].position = 0.000; star_rmp2.color_ramp.elements[0].color = (0.58, 0.66, 0.92, 1.0)
star_rmp2.color_ramp.elements[1].position = 0.055; star_rmp2.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
wnt.links.new(star_vor2.outputs["Distance"], star_rmp2.inputs["Fac"])

star_sum = wnt.nodes.new("ShaderNodeMath"); star_sum.operation = 'MAXIMUM'
wnt.links.new(star_rmp.outputs["Color"],  star_sum.inputs[0])
wnt.links.new(star_rmp2.outputs["Color"], star_sum.inputs[1])

star_alt = wnt.nodes.new("ShaderNodeMapRange"); star_alt.clamp = True; star_alt.interpolation_type = 'SMOOTHSTEP'
star_alt.inputs["From Min"].default_value = 0.03; star_alt.inputs["From Max"].default_value = 0.16
wnt.links.new(w_sep.outputs["Z"], star_alt.inputs["Value"])

star_mul = wnt.nodes.new("ShaderNodeMath"); star_mul.operation = 'MULTIPLY'
wnt.links.new(star_sum.outputs["Value"], star_mul.inputs[0])
wnt.links.new(star_alt.outputs["Result"], star_mul.inputs[1])

star_add = wnt.nodes.new("ShaderNodeMix"); star_add.data_type = 'RGBA'; star_add.blend_type = 'ADD'
star_add.inputs[7].default_value = (0.72, 0.78, 0.95, 1.0)
wnt.links.new(star_mul.outputs["Value"], star_add.inputs[0])
wnt.links.new(s07_rmp.outputs["Color"], star_add.inputs[6])

bg_s07_cam = wnt.nodes.new("ShaderNodeBackground")
bg_s07_cam.inputs["Strength"].default_value = 0.92
wnt.links.new(star_add.outputs[2], bg_s07_cam.inputs["Color"])

bg_s07_dual = wnt.nodes.new("ShaderNodeMixShader")
wnt.links.new(w_lp.outputs["Is Camera Ray"], bg_s07_dual.inputs["Fac"])
wnt.links.new(bg_s07_ref.outputs["Background"], bg_s07_dual.inputs[1])
wnt.links.new(bg_s07_cam.outputs["Background"], bg_s07_dual.inputs[2])

w_is_arena = wnt.nodes.new("ShaderNodeValue"); w_is_arena.outputs[0].default_value = 0.0
w_mix = wnt.nodes.new("ShaderNodeMixShader")
wnt.links.new(w_is_arena.outputs[0], w_mix.inputs["Fac"])
wnt.links.new(bg_s06.outputs["Background"], w_mix.inputs[1])
wnt.links.new(bg_s07_dual.outputs["Shader"], w_mix.inputs[2])
wnt.links.new(w_mix.outputs["Shader"], w_out.inputs["Surface"])

# ---------------------------------------------------------------------------
# CINEMA CAMERA + LIGHT-LINKED TYPO SCULPT RIG
# ---------------------------------------------------------------------------
cam_data = bpy.data.cameras.new("Act4CinemaCam")
cam_data.lens = 35.0
cam_data.sensor_width = 36.0
cam_data.clip_start = 0.04
cam_data.clip_end = 420.0
cam_data.dof.use_dof = True
cam_data.dof.aperture_fstop = 4.5
cam_data.dof.aperture_blades = 7
cam_data.dof.focus_distance = 8.0
cam_obj = bpy.data.objects.new("Act4CinemaCam", cam_data)
link_obj(cam_obj, col)
scene.camera = cam_obj

def add_area_rig(name, loc, rot, sx, sy, energy, color):
    ld = bpy.data.lights.new(name, type='AREA')
    ld.shape = 'RECTANGLE'; ld.size = sx; ld.size_y = sy
    ld.energy = energy; ld.color = color; ld.use_shadow = False
    lo = bpy.data.objects.new(name, ld)
    lo.location = loc; lo.rotation_euler = rot
    link_obj(lo, col); lo.parent = cam_obj
    return lo

typo_col = bpy.data.collections.new("TypoOnlyCol")
scene.collection.children.link(typo_col)

# Controlled soft sculpting key & rim strictly linked to TypoOnlyCol (ZERO bevel specular clipping!)
L_TYPO_KEY = add_area_rig("TypoKey", (-3.2, 2.8, -2.0), (math.radians(-24), math.radians(-46), 0), 1.40, 1.20, 145.0, (0.94, 0.97, 1.00))
L_TYPO_RIM = add_area_rig("TypoRim", ( 4.2, 0.5, -4.0), (math.radians( -8), math.radians(108), 0), 1.80, 1.40,  75.0, (0.18, 0.80, 1.00))
for _tl in (L_TYPO_KEY, L_TYPO_RIM):
    _tl.light_linking.receiver_collection = typo_col

# ---------------------------------------------------------------------------
# STRICTLY 2 PROJECT FONTS ONLY!
# ---------------------------------------------------------------------------
FONT_SERIF = bpy.data.fonts.load(os.path.join(FONT_DIR, "ShipporiMincho-ExtraBold.ttf"))
FONT_SANS  = bpy.data.fonts.load(os.path.join(FONT_DIR, "PlusJakartaSans-ExtraBold.ttf"))

# ---------------------------------------------------------------------------
# BUILD BOTH ACT IV ENVIRONMENTS
# ---------------------------------------------------------------------------
z_clock = build_clockwork_sanctuary(col, CC0_DIR, MV_CLIPS_DIR)
z_arena = build_live_concert_arena(col, MV_CLIPS_DIR)

# ---------------------------------------------------------------------------
# CAMERA TRANSITION VEIL (Entry Continuity 67.50s + Anamorphic Stage Drop 78.65..79.15s + Fade-Out 87.15..88.00s)
# ---------------------------------------------------------------------------
bm_fl = bmesh.new(); bmesh.ops.create_grid(bm_fl, x_segments=1, y_segments=1, size=0.14)
uv_fl = bm_fl.loops.layers.uv.new("UVMap")
for f in bm_fl.faces:
    for lp in f.loops:
        lp[uv_fl].uv = ((lp.vert.co.x / 0.14 + 1.0) * 0.5, (lp.vert.co.y / 0.14 + 1.0) * 0.5)
m_fl = bpy.data.meshes.new("Act4CamVeilM"); bm_fl.to_mesh(m_fl); bm_fl.free()
veil_quad = bpy.data.objects.new("Act4CamVeil", m_fl)
veil_quad.location = (0.0, 0.0, -0.075)
veil_quad.scale = (1.60, 0.90, 1.0)
veil_quad.visible_shadow = False
link_obj(veil_quad, col); veil_quad.parent = cam_obj

mat_veil = bpy.data.materials.new("Act4CamVeilMat")
mat_veil.use_nodes = True
if hasattr(mat_veil, "surface_render_method"):
    mat_veil.surface_render_method = 'BLENDED'
vnt = mat_veil.node_tree; vnt.nodes.clear()
v_out = vnt.nodes.new("ShaderNodeOutputMaterial")
v_tr  = vnt.nodes.new("ShaderNodeBsdfTransparent")
v_em  = vnt.nodes.new("ShaderNodeEmission")
v_em.inputs["Color"].default_value = (0.008, 0.010, 0.042, 1.0)
v_em.inputs["Strength"].default_value = 0.60

# Optional Anamorphic Horizontal Stage Flare Mask (warm gold center + cyan/magenta wings -> AgX-safe, ZERO flat white clip!)
v_ana_on = vnt.nodes.new("ShaderNodeValue"); v_ana_on.outputs[0].default_value = 0.0
v_al     = vnt.nodes.new("ShaderNodeValue"); v_al.outputs[0].default_value = 0.0
v_tc  = vnt.nodes.new("ShaderNodeTexCoord")
v_sep = vnt.nodes.new("ShaderNodeSeparateXYZ")
vnt.links.new(v_tc.outputs["Window"], v_sep.inputs["Vector"])

# Horizontal thin anamorphic streak centered at y=0.50
v_dy  = vnt.nodes.new("ShaderNodeMath"); v_dy.operation = 'SUBTRACT'; v_dy.inputs[1].default_value = 0.50
v_ady = vnt.nodes.new("ShaderNodeMath"); v_ady.operation = 'ABSOLUTE'
vnt.links.new(v_sep.outputs["Y"], v_dy.inputs[0]); vnt.links.new(v_dy.outputs["Value"], v_ady.inputs[0])
v_band = vnt.nodes.new("ShaderNodeMapRange"); v_band.clamp = True; v_band.interpolation_type = 'SMOOTHSTEP'
v_band.inputs["From Min"].default_value = 0.00; v_band.inputs["From Max"].default_value = 0.34
v_band.inputs["To Min"].default_value = 1.00;   v_band.inputs["To Max"].default_value = 0.00
vnt.links.new(v_ady.outputs["Value"], v_band.inputs["Value"])

# Anamorphic color sweep across X: cyan left -> warm champagne-gold center -> neon magenta right
v_cr = vnt.nodes.new("ShaderNodeValToRGB"); v_cr.color_ramp.interpolation = 'EASE'
v_cr.color_ramp.elements[0].position = 0.05; v_cr.color_ramp.elements[0].color = (0.14, 0.84, 1.00, 1.0)
ve1 = v_cr.color_ramp.elements.new(0.50);    ve1.color = (1.00, 0.78, 0.36, 1.0)
v_cr.color_ramp.elements[-1].position = 0.95; v_cr.color_ramp.elements[-1].color = (1.00, 0.16, 0.56, 1.0)
vnt.links.new(v_sep.outputs["X"], v_cr.inputs["Fac"])

v_ana_em = vnt.nodes.new("ShaderNodeEmission")
v_ana_em.inputs["Strength"].default_value = 1.25
vnt.links.new(v_cr.outputs["Color"], v_ana_em.inputs["Color"])

v_col_mx = vnt.nodes.new("ShaderNodeMixShader")
vnt.links.new(v_ana_on.outputs[0], v_col_mx.inputs["Fac"])
vnt.links.new(v_em.outputs["Emission"], v_col_mx.inputs[1])
vnt.links.new(v_ana_em.outputs["Emission"], v_col_mx.inputs[2])

v_ana_fac = vnt.nodes.new("ShaderNodeMath"); v_ana_fac.operation = 'MULTIPLY'
vnt.links.new(v_al.outputs[0], v_ana_fac.inputs[0])
vnt.links.new(v_band.outputs["Result"], v_ana_fac.inputs[1])

v_fac_mx = vnt.nodes.new("ShaderNodeMix"); v_fac_mx.data_type = 'FLOAT'
vnt.links.new(v_ana_on.outputs[0], v_fac_mx.inputs[0])
vnt.links.new(v_al.outputs[0],     v_fac_mx.inputs[2])
vnt.links.new(v_ana_fac.outputs["Value"], v_fac_mx.inputs[3])

v_mx = vnt.nodes.new("ShaderNodeMixShader")
vnt.links.new(v_fac_mx.outputs[0], v_mx.inputs["Fac"])
vnt.links.new(v_tr.outputs["BSDF"], v_mx.inputs[1])
vnt.links.new(v_col_mx.outputs["Shader"], v_mx.inputs[2])
vnt.links.new(v_mx.outputs["Shader"], v_out.inputs["Surface"])
veil_quad.data.materials.append(mat_veil)

# ---------------------------------------------------------------------------
# ANTI-GLARE MULTI-LINE 3D KINETIC PHRASE BUILDER (ZERO >=245 BEVEL CLIPPING!)
# ---------------------------------------------------------------------------
def _polish_side_mat_antiglare(side_mat_name, side_rgb, rough=0.34, metallic=0.62, emit_rgb=None, emit_str=0.0):
    sm = bpy.data.materials.get(side_mat_name)
    if sm and sm.use_nodes:
        bs = sm.node_tree.nodes.get("Principled BSDF")
        if bs:
            bs.inputs["Specular IOR Level"].default_value = 0.22
            bs.inputs["Coat Weight"].default_value = 0.14
            bs.inputs["Coat Roughness"].default_value = 0.34
            bs.inputs["Metallic"].default_value = metallic
            if emit_rgb is not None and emit_str > 0.0:
                bs.inputs["Emission Color"].default_value = (*emit_rgb, 1.0)
                bs.inputs["Emission Strength"].default_value = emit_str


def build_multiline_phrase(name, lines_cfg, line_gap=0.72):
    """
    Wraps 1 or 2 `build_sculpted_3d_phrase` lines under one shared parent Empty so balanced
    2-4 word kinetic beats sit cleanly stacked in 3D space with unified placement & anti-glare shaders!
    """
    root = bpy.data.objects.new(f"Multi3D_{name}", None)
    link_obj(root, typo_col)
    sub_entries = []
    n_l = len(lines_cfg)
    for li, cfg in enumerate(lines_cfg):
        sub_nm = f"{name}_L{li}"
        pe = build_sculpted_3d_phrase(
            sub_nm, typo_col,
            words_data=cfg["words"],
            font_obj=cfg["font"],
            id_text="", font_id=FONT_SANS,
            size=cfg["size"], id_size=0.1,
            extrude=cfg.get("extrude", 0.088),
            bevel=0.0,
            front_lit=cfg["front_lit"],
            front_dim=cfg["front_dim"],
            side_metal_col=cfg["side_col"],
            side_rough=cfg.get("side_rough", 0.32),
            side_metallic=cfg.get("side_metallic", 0.62),
            tracking=cfg.get("tracking", 1.05),
            word_space=cfg.get("word_space", 1.24),
            lit_emit_cap=cfg.get("emit_cap", 1.45),
            italic_shear=cfg.get("shear", 0.0),
            create_3d_sub=False, add_soft_scrim=False,
        )
        _polish_side_mat_antiglare(
            f"SideMetal_{sub_nm}", cfg["side_col"],
            rough=cfg.get("side_rough", 0.32),
            metallic=cfg.get("side_metallic", 0.62),
            emit_rgb=cfg.get("side_emit_rgb"),
            emit_str=cfg.get("side_emit_str", 0.0),
        )
        pe["root"].parent = root
        z_off = (0.5 * (n_l - 1) - li) * line_gap + cfg.get("z_nudge", 0.0)
        pe["root"].location = (0.0, 0.0, z_off)
        sub_entries.append({
            "pe": pe,
            "emit_hi": cfg.get("front_emit_hi", 1.42),
            "emit_lo": cfg.get("front_emit_lo", 0.88),
            "front_lit": cfg["front_lit"],
            "front_dim": cfg["front_dim"],
        })
    return {"root": root, "lines": sub_entries}


def animate_multiline_phrase(mp, t, style='hinge_flip', t_min=0.0, t_max=1.0, ent_dur=0.34, exit_dur=0.16,
                             tick_kick=0.0, drift_y=0.0, freeze_at=None):
    t_anim = min(t, freeze_at) if (freeze_at is not None and t >= freeze_at) else t
    set_tree_vis(mp["root"], True)
    u_vis_max = 0.0
    for ln in mp["lines"]:
        pe = ln["pe"]
        u_v = animate_sculpted_phrase(
            pe, t_anim, style=style, t_min=t_min, t_max=t_max, ent_dur=ent_dur, exit_dur=exit_dur
        )
        u_vis_max = max(u_vis_max, u_v)
        # Anti-glare matte-lacquer front calibration (ZERO specular bevel blowout >= 245!)
        for ce in pe["chars"]:
            bs = ce["bsdf"]
            bs.inputs["Metallic"].default_value = 0.04
            bs.inputs["Specular IOR Level"].default_value = 0.16
            bs.inputs["Coat Weight"].default_value = 0.12
            bs.inputs["Coat Roughness"].default_value = 0.28
            u_lit = smootherstep(clamp01((t_anim - (ce["cs"] - 0.02)) / max(0.06, ce["ce"] - ce["cs"])))
            em_s = lerp(ln["emit_lo"], ln["emit_hi"], u_lit) * u_v
            bs.inputs["Emission Strength"].default_value = em_s
            if tick_kick != 0.0:
                ce["obj"].location.z += 0.055 * tick_kick
                sc_k = 1.0 + 0.055 * tick_kick
                ce["obj"].scale = (sc_k, sc_k, sc_k)
            if drift_y != 0.0:
                ce["obj"].location.y += drift_y
    return u_vis_max


def get_multiline_bbox_center(mp):
    pts = []
    def _rec(o):
        if o.type == 'MESH' and len(o.data.vertices) > 0:
            mw = o.matrix_world
            pts.extend([mw @ v.co for v in o.data.vertices])
        for ch in o.children:
            _rec(ch)
    _rec(mp["root"])
    if not pts:
        return mp["root"].matrix_world.translation.copy()
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return (mn + mx) * 0.5


# ---------------------------------------------------------------------------
# ALL 9 ACT IV 3D KINETIC BEATS (EXACT `data/lyrics.json` WORD TIMINGS!)
# ---------------------------------------------------------------------------
# L15a (68.28..69.56s): "Hora mata" / "chikutaku to,"
p_L15a = build_multiline_phrase("L15a", [
    {
        "words": [{"text": "Hora", "start": 68.28, "end": 68.44}, {"text": "mata", "start": 68.44, "end": 68.68}],
        "font": FONT_SANS, "size": 0.44, "extrude": 0.078,
        "front_lit": (0.96, 0.98, 1.00, 1.0), "front_dim": (0.78, 0.86, 0.96, 1.0),
        "side_col": (0.04, 0.22, 0.42, 1.0), "side_emit_rgb": (0.10, 0.58, 0.82), "side_emit_str": 0.16,
        "front_emit_hi": 1.38, "front_emit_lo": 0.84, "word_space": 1.28,
    },
    {
        "words": [{"text": "chikutaku", "start": 68.68, "end": 69.32}, {"text": "to,", "start": 69.32, "end": 69.56}],
        "font": FONT_SERIF, "size": 0.54, "extrude": 0.088,
        "front_lit": (1.00, 0.96, 0.90, 1.0), "front_dim": (0.86, 0.82, 0.78, 1.0),
        "side_col": (0.36, 0.22, 0.10, 1.0), "side_emit_rgb": (0.85, 0.58, 0.24), "side_emit_str": 0.18,
        "front_emit_hi": 1.46, "front_emit_lo": 0.90, "word_space": 1.24,
    },
], line_gap=0.66)

# L15b (69.56..71.36s): "naru sekai de" / "nando datte sa"
p_L15b = build_multiline_phrase("L15b", [
    {
        "words": [{"text": "naru sekai de", "start": 69.56, "end": 70.48}],
        "font": FONT_SANS, "size": 0.46, "extrude": 0.080,
        "front_lit": (0.94, 0.98, 1.00, 1.0), "front_dim": (0.76, 0.86, 0.98, 1.0),
        "side_col": (0.04, 0.16, 0.40, 1.0), "side_emit_rgb": (0.12, 0.54, 0.88), "side_emit_str": 0.16,
        "front_emit_hi": 1.40, "front_emit_lo": 0.88, "word_space": 1.26,
    },
    {
        "words": [{"text": "nando datte sa", "start": 70.48, "end": 71.36}],
        "font": FONT_SANS, "size": 0.52, "extrude": 0.088,
        "front_lit": (1.00, 0.98, 1.00, 1.0), "front_dim": (0.82, 0.90, 1.00, 1.0),
        "side_col": (0.14, 0.10, 0.36, 1.0), "side_emit_rgb": (0.48, 0.30, 0.88), "side_emit_str": 0.16,
        "front_emit_hi": 1.46, "front_emit_lo": 0.92, "word_space": 1.26,
    },
], line_gap=0.66)

# L16a (71.36..73.38s): "Kimi no tame ni" / "youi shita kotoba," (Cool sapphire-cyan + lavender)
p_L16a = build_multiline_phrase("L16a", [
    {
        "words": [{"text": "Kimi no", "start": 71.36, "end": 71.92}, {"text": "tame ni", "start": 71.92, "end": 72.30}],
        "font": FONT_SERIF, "size": 0.44, "extrude": 0.076,
        "front_lit": (0.86, 0.94, 1.00, 1.0), "front_dim": (0.70, 0.82, 0.96, 1.0),
        "side_col": (0.08, 0.18, 0.46, 1.0), "side_emit_rgb": (0.24, 0.56, 0.96), "side_emit_str": 0.18,
        "front_emit_hi": 1.38, "front_emit_lo": 0.88, "word_space": 1.22,
    },
    {
        "words": [{"text": "youi shita", "start": 72.30, "end": 72.92}, {"text": "kotoba,", "start": 72.92, "end": 73.38}],
        "font": FONT_SERIF, "size": 0.48, "extrude": 0.082,
        "front_lit": (0.94, 0.92, 1.00, 1.0), "front_dim": (0.78, 0.78, 0.96, 1.0),
        "side_col": (0.22, 0.12, 0.46, 1.0), "side_emit_rgb": (0.56, 0.40, 0.96), "side_emit_str": 0.18,
        "front_emit_hi": 1.44, "front_emit_lo": 0.90, "word_space": 1.22,
    },
], line_gap=0.64)

# L16b (73.58..74.70s): "dore mo todokanai" (Telephoto 55mm drifting into cool sapphire mist)
p_L16b = build_multiline_phrase("L16b", [
    {
        "words": [{"text": "dore mo", "start": 73.58, "end": 73.88}, {"text": "todokanai", "start": 73.88, "end": 74.70}],
        "font": FONT_SERIF, "size": 0.52, "extrude": 0.086, "shear": 0.13,
        "front_lit": (0.88, 0.96, 1.00, 1.0), "front_dim": (0.74, 0.86, 0.98, 1.0),
        "side_col": (0.06, 0.16, 0.40, 1.0), "side_emit_rgb": (0.20, 0.58, 0.92), "side_emit_str": 0.18,
        "front_emit_hi": 1.44, "front_emit_lo": 0.92, "word_space": 1.26,
    },
], line_gap=0.0)

# L17a (74.70..76.94s): '"Owari ni shitai"' / "da nante sa," (Deep crimson-magenta + alabaster white, lush clearance inside Ring3Inner ticks!)
p_L17a = build_multiline_phrase("L17a", [
    {
        "words": [{"text": "\"Owari ni", "start": 74.70, "end": 75.74}, {"text": "shitai\"", "start": 75.74, "end": 76.30}],
        "font": FONT_SERIF, "size": 0.42, "extrude": 0.078,
        "front_lit": (1.00, 0.98, 0.98, 1.0), "front_dim": (0.90, 0.86, 0.90, 1.0),
        "side_col": (0.48, 0.04, 0.18, 1.0), "side_emit_rgb": (0.86, 0.10, 0.36), "side_emit_str": 0.24,
        "front_emit_hi": 1.54, "front_emit_lo": 1.00, "word_space": 1.22,
    },
    {
        "words": [{"text": "da nante sa,", "start": 76.30, "end": 76.94}],
        "font": FONT_SERIF, "size": 0.35, "extrude": 0.064, "shear": 0.15,
        "front_lit": (1.00, 0.68, 0.78, 1.0), "front_dim": (0.86, 0.52, 0.64, 1.0),
        "side_col": (0.34, 0.03, 0.14, 1.0), "side_emit_rgb": (0.72, 0.08, 0.28), "side_emit_str": 0.20,
        "front_emit_hi": 1.38, "front_emit_lo": 0.92, "word_space": 1.24,
    },
], line_gap=0.58)

# L17b (77.22..78.66s): "tsurarete kotoba ni" / "shita toki" (Time-dilation -> DEAD FREEZE 78.52..78.65s!)
p_L17b = build_multiline_phrase("L17b", [
    {
        "words": [{"text": "tsurarete", "start": 77.22, "end": 77.50}, {"text": "kotoba ni", "start": 77.50, "end": 78.08}],
        "font": FONT_SANS, "size": 0.42, "extrude": 0.074,
        "front_lit": (0.98, 0.94, 0.96, 1.0), "front_dim": (0.86, 0.80, 0.86, 1.0),
        "side_col": (0.40, 0.04, 0.18, 1.0), "side_emit_rgb": (0.78, 0.10, 0.34), "side_emit_str": 0.22,
        "front_emit_hi": 1.44, "front_emit_lo": 0.96, "word_space": 1.26,
    },
    {
        "words": [{"text": "shita toki", "start": 78.08, "end": 78.66}],
        "font": FONT_SERIF, "size": 0.56, "extrude": 0.090,
        "front_lit": (1.00, 0.96, 0.98, 1.0), "front_dim": (0.90, 0.84, 0.88, 1.0),
        "side_col": (0.48, 0.05, 0.22, 1.0), "side_emit_rgb": (0.92, 0.14, 0.42), "side_emit_str": 0.24,
        "front_emit_hi": 1.54, "front_emit_lo": 1.02, "word_space": 1.24,
    },
], line_gap=0.68)

# L18a (79.44..81.48s): "Kimi wa hajimete" (Warm champagne-ivory + rose-gold rim!)
p_L18a = build_multiline_phrase("L18a", [
    {
        "words": [
            {"text": "Kimi",     "start": 79.44, "end": 79.86},
            {"text": "wa",       "start": 79.86, "end": 80.40},
            {"text": "hajimete", "start": 80.40, "end": 81.48},
        ],
        "font": FONT_SANS, "size": 0.54, "extrude": 0.095,
        "front_lit": (1.00, 0.95, 0.86, 1.0), "front_dim": (0.90, 0.84, 0.74, 1.0),
        "side_col": (0.64, 0.34, 0.24, 1.0), "side_emit_rgb": (0.92, 0.52, 0.36), "side_emit_str": 0.24,
        "front_emit_hi": 1.56, "front_emit_lo": 1.02, "word_space": 1.26,
    },
], line_gap=0.0)

# L18b (81.48..82.66s): "waratta" (Symmetric hero ShipporiMincho centerpiece + warm gold glow!)
p_L18b = build_multiline_phrase("L18b", [
    {
        "words": [{"text": "waratta", "start": 81.48, "end": 82.66}],
        "font": FONT_SERIF, "size": 0.96, "extrude": 0.125,
        "front_lit": (1.00, 0.95, 0.84, 1.0), "front_dim": (0.94, 0.86, 0.72, 1.0),
        "side_col": (0.72, 0.46, 0.18, 1.0), "side_emit_rgb": (1.00, 0.70, 0.28), "side_emit_str": 0.28,
        "front_emit_hi": 1.66, "front_emit_lo": 1.15, "tracking": 1.08,
    },
], line_gap=0.0)

# END_TITLE (84.80..87.15s): Minimalist Cinema End-Title Card ("YOASOBI" / "夜に駆ける - Yoru ni Kakeru")
p_END = build_multiline_phrase("END_TITLE", [
    {
        "words": [{"text": "YOASOBI", "start": 84.85, "end": 85.40}],
        "font": FONT_SANS, "size": 0.32, "extrude": 0.042,
        "front_lit": (0.94, 0.90, 0.82, 1.0), "front_dim": (0.86, 0.82, 0.76, 1.0),
        "side_col": (0.42, 0.28, 0.16, 1.0), "side_emit_rgb": (0.75, 0.56, 0.32), "side_emit_str": 0.16,
        "front_emit_hi": 1.32, "front_emit_lo": 1.12, "tracking": 1.48,
    },
    {
        "words": [{"text": "夜に駆ける - Yoru ni Kakeru", "start": 85.15, "end": 86.20}],
        "font": FONT_SERIF, "size": 0.48, "extrude": 0.056,
        "front_lit": (1.00, 0.99, 0.98, 1.0), "front_dim": (0.92, 0.91, 0.94, 1.0),
        "side_col": (0.16, 0.14, 0.28, 1.0), "side_emit_rgb": (0.42, 0.36, 0.72), "side_emit_str": 0.14,
        "front_emit_hi": 1.46, "front_emit_lo": 1.24, "tracking": 1.06, "word_space": 1.20,
    },
], line_gap=0.68)

# ---------------------------------------------------------------------------
# ACT IV CINEMA CAMERA CHOREOGRAPHY (MAX DUTCH ROLL <= 12.0 deg, ZERO PUSING!)
# ---------------------------------------------------------------------------
AY = ARENA_Y_OFFSET

CAM_POS_KEYS = [
    # S06 Clockwork Sanctuary (67.50s..78.66s)
    (67.50, ( 0.00,   6.00,  2.15), 'smooth'),  # Entry reveal on Obsidian Pedestal & CC0 Mantel Clock
    (67.90, ( 0.00,   7.10,  2.22), 'smooth'),  # Hero 41: Mantel Clock centered cleanly + Monumental Ring 1 behind!
    (68.40, (-0.50,   9.60,  3.10), 'smooth'),
    (68.95, (-0.65,  10.80,  3.45), 'smooth'),  # Hero 42: L15a "Hora mata / chikutaku to," + giant hands
    (69.56, ( 0.20,  14.20,  3.65), 'smooth'),  # Begin smooth dolly through Ring 1!
    (70.85, ( 0.75,  21.80,  3.58), 'smooth'),  # Hero 43: L15b gliding through Ring 1, crisp floor reflection
    (71.50, (-0.95,  24.80,  4.10), 'smooth'),
    (72.60, (-1.50,  26.50,  4.30), 'smooth'),  # Hero 44: L16a cool sapphire-lavender parallax between glass arcs
    (73.45, ( 1.10,  29.80,  4.70), 'smooth'),
    (74.20, ( 1.35,  30.80,  4.80), 'smooth'),  # Hero 45: L16b telephoto 55mm shallow DoF
    (74.80, (-0.75,  34.60,  4.15), 'smooth'),
    (75.85, (-0.90,  35.80,  4.20), 'smooth'),  # Hero 46: L17a deep crimson-magenta hero quote
    (77.22, ( 0.35,  39.60,  4.50), 'smooth'),  # Begin time-dilation deceleration
    (78.50, ( 0.40,  41.80,  4.65), 'lin'),     # Hero 47: L17b suspended dead freeze!
    (78.66, ( 0.40,  41.80,  4.65), 'cut'),     # TOTAL DEAD FREEZE 78.52..78.65s -> cut into Live Arena!

    # S07 Grand Night Concert Arena (78.70s..88.00s, offset Y = +300m)
    (78.70, ( 0.00, AY - 21.40,  3.15), 'smooth'),  # Live drop explosion!
    (79.00, ( 0.00, AY - 20.20,  3.05), 'smooth'),  # Hero 48: glowing front-row pit penlights + curved stage + additive beams!
    (79.55, (-1.55, AY - 11.40,  2.05), 'smooth'),
    (80.60, (-1.30, AY - 10.60,  2.15), 'smooth'),  # Hero 49: L18a glossy floor reflection below matte Jumbotron rail!
    (81.45, ( 0.00, AY - 10.50,  2.20), 'smooth'),
    (82.05, ( 0.00, AY - 10.40,  2.20), 'smooth'),  # Hero 50: L18b dead-symmetric "waratta" + golden floor reflection!
    (82.75, ( 0.00, AY - 16.00,  4.40), 'smooth'),  # Grand crane pull-back starts
    (84.10, ( 0.00, AY - 35.50, 10.80), 'smooth'),  # Hero 51: panoramic sea of 2,300 swaying penlights + curved stage!
    (85.00, ( 0.00, AY - 34.20, 12.40), 'smooth'),  # Tilt high into pure starry night sky (truss clears bottom!)
    (86.10, ( 0.00, AY - 34.00, 12.60), 'smooth'),  # Hero 52: End Title Card in pure starry night sky negative space!
    (88.00, ( 0.00, AY - 34.40, 13.00), 'smooth'),  # Smooth fade to pure black at frame 2112!
]

CAM_LOOK_KEYS = [
    # S06
    (67.50, ( 0.00,  13.50,  1.92), 'smooth'),
    (67.90, ( 0.00,  14.20,  2.05), 'smooth'),
    (68.95, ( 0.00,  24.00,  5.30), 'smooth'),  # Tilts subtly up so ClockHub (Z=6.60) crowns cleanly ABOVE L15a!
    (70.85, ( 0.00,  38.50,  4.95), 'smooth'),
    (72.60, ( 0.00,  39.50,  5.15), 'smooth'),
    (74.20, ( 0.00,  59.50,  5.70), 'smooth'),  # Aims right through Ring3_Inner (Y=60.5, Z=5.85)!
    (75.85, ( 0.00,  59.50,  5.75), 'smooth'),
    (77.22, ( 0.00,  59.50,  5.80), 'smooth'),
    (78.50, ( 0.00,  59.50,  5.85), 'lin'),
    (78.66, ( 0.00,  59.50,  5.85), 'cut'),
    # S07
    (78.70, ( 0.00, AY + 12.00,  3.20), 'smooth'),
    (79.00, ( 0.00, AY + 12.00,  3.30), 'smooth'),
    (80.60, ( 0.00, AY + 14.80,  4.10), 'smooth'),  # Keeps gold Jumbotron rail cleanly above 2D subtitle + shows stage reflection!
    (82.05, ( 0.00, AY + 14.80,  4.15), 'smooth'),
    (84.10, ( 0.00, AY +  1.50,  2.20), 'smooth'),  # Frames massive foreground penlight ocean + curved stage + soaring beams!
    (85.00, ( 0.00, AY +  8.00, 34.50), 'smooth'),  # Clears arena truss 100% below frame bottom!
    (86.10, ( 0.00, AY +  8.00, 35.50), 'smooth'),
    (88.00, ( 0.00, AY +  8.00, 36.50), 'smooth'),
]

CAM_ROLL_KEYS = [
    (67.50,  0.0, 'smooth'),
    (67.90,  0.0, 'smooth'),
    (68.95, -3.5, 'smooth'),
    (70.85,  3.0, 'smooth'),
    (72.60, -4.5, 'smooth'),
    (74.20,  2.5, 'smooth'),
    (75.85, -5.5, 'smooth'),
    (77.22,  3.5, 'smooth'),
    (78.50,  3.8, 'lin'),
    (78.66,  3.8, 'cut'),
    (78.70, -3.0, 'smooth'),
    (79.00, -2.2, 'smooth'),
    (80.60,  2.0, 'smooth'),
    (81.50,  0.0, 'smooth'),
    (82.05,  0.0, 'smooth'),
    (84.10,  0.0, 'smooth'),
    (86.10,  0.0, 'smooth'),
    (88.00,  0.0, 'smooth'),
]

CAM_LENS_KEYS = [
    (67.50, 34.0, 'smooth'),
    (67.90, 35.0, 'smooth'),
    (68.62, 35.0, 'smooth'),
    (68.69, 36.8, 'smooth'),  # Mechanical escapement camera punch on 'chiku'!
    (68.95, 35.5, 'smooth'),
    (69.02, 37.2, 'smooth'),  # Mechanical escapement camera punch on 'taku'!
    (69.56, 35.0, 'smooth'),
    (70.85, 39.8, 'smooth'),  # Smooth 35mm -> 40mm forward dolly through Ring 1
    (72.60, 40.0, 'smooth'),
    (73.50, 52.0, 'smooth'),
    (74.20, 55.5, 'smooth'),  # Telephoto compression 52-58mm on L16b!
    (74.75, 36.0, 'smooth'),
    (75.85, 36.5, 'smooth'),
    (77.22, 37.5, 'smooth'),
    (78.50, 38.5, 'lin'),
    (78.66, 38.5, 'cut'),
    (78.70, 24.0, 'smooth'),
    (79.00, 24.5, 'smooth'),  # Wide dramatic live arena drop showing pit penlights + stage + beams!
    (79.55, 31.0, 'smooth'),
    (80.60, 32.0, 'smooth'),  # 32mm rising sweep showing obsidian stage reflection cleanly below gold rail!
    (82.05, 34.0, 'smooth'),  # Symmetric hero 34mm on "waratta" + warm stage reflection!
    (84.10, 24.0, 'smooth'),  # Grand panoramic 24mm crane pull-back over massive sea of 2,300 penlights!
    (86.10, 34.0, 'smooth'),  # Serene cinema End Title Card
    (88.00, 34.0, 'smooth'),
]

# ---------------------------------------------------------------------------
# PLACE ALL 9 PHRASES DEAD-CLEAN ON THEIR EXACT CAMERA HOLD RAYS!
# ---------------------------------------------------------------------------
def place_multiline_at_hold(mp, t_hold, dist, off_r=0.0, off_u=0.10, eyaw=0.0, epitch=-1.5):
    cp = eval_keyed_spline(CAM_POS_KEYS, t_hold, vec=True)
    cl = eval_keyed_spline(CAM_LOOK_KEYS, t_hold, vec=True)
    cr = math.degrees(clamp_roll_rad(t_hold, math.radians(eval_keyed_spline(CAM_ROLL_KEYS, t_hold, vec=False))))
    fwd = (cl - cp).normalized()
    cam_rot = (cp - cl).to_track_quat('Z', 'Y').to_matrix() @ Matrix.Rotation(math.radians(cr), 3, 'Z')
    cam_right = (cam_rot @ Vector((1.0, 0.0, 0.0))).normalized()
    cam_up    = (cam_rot @ Vector((0.0, 1.0, 0.0))).normalized()
    mp["root"].location = cp + fwd * dist + cam_right * off_r + cam_up * off_u
    orient_phrase_to_cam_lock(mp["root"], cp, cl, cr, extra_yaw_deg=eyaw, extra_pitch_deg=epitch)

PHRASE_PLACEMENTS = [
    (p_L15a, 68.95,  8.20,  0.00, -0.34,   0.0, -1.5),  # Cleanly below ClockHub (Z=6.60) & hands!
    (p_L15b, 70.85,  9.20,  0.00,  0.14,   0.0, -1.5),
    (p_L16a, 72.60,  8.95,  0.06,  0.14,   0.0, -1.5),
    (p_L16b, 74.20, 12.20,  0.06,  0.12,   0.0, -1.5),  # Dead-centered inside Ring3_Inner telephoto bokeh (clear of 9-o'clock tick)!
    (p_L17a, 75.85,  8.65,  0.00,  0.14,   0.0, -1.5),
    (p_L17b, 78.50,  8.50,  0.00,  0.14,   0.0, -1.5),
    (p_L18a, 80.60,  9.20,  0.18,  0.34,   0.0, -1.5),  # Framed cleanly in dark matte Jumbotron center above floor reflection!
    (p_L18b, 82.05,  8.60,  0.00,  0.38,   0.0, -1.5),  # Dead-symmetric warm hero centerpiece!
    (p_END,  86.10, 10.60,  0.00,  0.15,   0.0,  0.0),
]
for _mp, _th, _d, _or, _ou, _ey, _ep in PHRASE_PLACEMENTS:
    place_multiline_at_hold(_mp, _th, _d, _or, _ou, _ey, _ep)
bpy.context.view_layer.update()

# Exact timing windows (matched to data/lyrics.json + smooth exit fades!)
BEAT_SPECS = [
    # (sub_key_or_None, mp, t_min, t_max, style, ent_dur, exit_dur, freeze_at)
    ("L15a", p_L15a, 68.26, 69.56, 'slam_drop',     0.26, 0.14, None),
    ("L15b", p_L15b, 69.56, 71.36, 'depth_rush',    0.32, 0.16, None),
    ("L16a", p_L16a, 71.36, 73.44, 'ribbon_arc',    0.34, 0.16, None),
    ("L16b", p_L16b, 73.54, 74.70, 'monolith_rise', 0.30, 0.18, None),
    ("L17a", p_L17a, 74.70, 77.04, 'hinge_flip',    0.34, 0.18, None),
    ("L17b", p_L17b, 77.20, 78.68, 'monolith_rise', 0.32, 0.04, 78.52),  # Freezes cleanly at 78.52..78.65s!
    ("L18a", p_L18a, 79.40, 81.48, 'monolith_rise', 0.36, 0.16, None),
    ("L18b", p_L18b, 81.48, 82.68, 'hinge_flip',    0.34, 0.22, None),
    (None,   p_END,  84.80, 87.30, 'monolith_rise', 0.55, 0.45, None),
]

_act4_centers = {}
for _sk, _mp, _, _, _, _, _, _ in BEAT_SPECS:
    _key = _sk if _sk else "END_TITLE"
    _act4_centers[_key] = get_multiline_bbox_center(_mp)

_ped_w   = Vector((0.0, 13.5, 2.05))
_stage_w = Vector((0.0, AY + 14.5, 5.50))

def _act4_focus_dist(t, pos, look):
    if t < 68.24:
        return max(1.0, (_ped_w - pos).length)
    for _sk, _mp, t0_b, t1_b, _, _, _, _ in BEAT_SPECS:
        if t0_b <= t < t1_b:
            _key = _sk if _sk else "END_TITLE"
            return max(1.0, (_act4_centers[_key] - pos).length)
    return max(2.0, (look - pos).length)

scene.frame_start = 0
scene.frame_end = TOTAL_FRAMES

ACT4_HOLD_WINDOWS = [
    (67.75, 68.10), (68.72, 69.25), (70.50, 71.10), (72.25, 73.05),
    (73.90, 74.45), (75.40, 76.45), (78.15, 78.65),
    (78.90, 79.20), (80.15, 81.10), (81.75, 82.45), (83.80, 84.50), (85.60, 86.95),
]
setup_cinema_camera_fcurves(
    cam_obj, cam_data, CAM_POS_KEYS, CAM_LOOK_KEYS, CAM_ROLL_KEYS, CAM_LENS_KEYS,
    fps=FPS, t_start=ACT4_START, total_frames=TOTAL_FRAMES,
    focus_dist_fn=_act4_focus_dist,
    hold_windows=ACT4_HOLD_WINDOWS,
    noise_ranges=[(67.60, 78.20)],  # Subtle handheld breathing in S06 (0 noise during dead freeze & symmetric S07 crane!)
    cut_times=[78.68],
    extra_sample_times=[67.90, 68.68, 68.95, 69.00, 70.85, 72.60, 74.20, 75.85, 78.50, 79.00, 80.60, 82.05, 84.10, 86.10],
)

# Attach Cam_Focus_Anchor Empty + DAMPED_TRACK (influence=0.75 on active hero subjects, 0.0 across cut & dead-symmetric shots!)
ACT4_ANCHOR_KEYS = [
    (67.50, _ped_w, 'smooth'),
    (68.25, _act4_centers["L15a"], 'smooth'),
    (69.56, _act4_centers["L15b"], 'smooth'),
    (71.36, _act4_centers["L16a"], 'smooth'),
    (73.54, _act4_centers["L16b"], 'smooth'),
    (74.70, _act4_centers["L17a"], 'smooth'),
    (77.20, _act4_centers["L17b"], 'smooth'),
    (78.66, _act4_centers["L17b"], 'cut'),
    (78.70, _stage_w, 'smooth'),
    (79.40, _act4_centers["L18a"], 'smooth'),
    (81.48, _act4_centers["L18b"], 'smooth'),
    (84.80, _act4_centers["END_TITLE"], 'smooth'),
    (88.00, _act4_centers["END_TITLE"], 'smooth'),
]
ACT4_ANCHOR_INF = [
    (67.50, 0.72), (78.40, 0.72), (78.52, 0.00), (78.78, 0.00),
    (79.45, 0.68), (81.25, 0.68), (81.45, 0.00), (84.70, 0.00),
    (84.95, 0.55), (88.00, 0.55),
]
cam_focus_anchor, cam_damped_track = attach_focus_anchor(
    cam_obj, col, ACT4_ANCHOR_KEYS, ACT4_ANCHOR_INF, fps=FPS, t_start=ACT4_START, total_frames=TOTAL_FRAMES
)

# Audio-Reactive 30Hz-140Hz Bass Driver synced to ACT4_START = 67.50s!
bass_drv = bake_audio_bass_driver(scene, col, WAV_PATH, FPS, t_offset_sec=ACT4_START, low=30.0, high=140.0)
enforce_eevee_no_dither(scene)


def set_clip_tex(slab, clip_name, local_t_sec, clamp_end=False):
    n_max = CLIP_COUNTS.get(clip_name, 1)
    raw_i = int(round(max(0.0, local_t_sec) * 24.0))
    idx = (min(max(1, n_max), raw_i + 1)) if clamp_end else ((raw_i % max(1, n_max)) + 1)
    fp = os.path.join(MV_CLIPS_DIR, clip_name, f"f_{idx:04d}.jpg")
    swap_image_node_file(slab["tex"], fp, colorspace='sRGB')


def eval_dynamic_props(fr):
    t = ACT4_START + fr / FPS
    scene.frame_set(fr)
    scene.render.use_motion_blur = ALLOW_MOTION_BLUR and not (78.60 <= t <= 78.76)

    bass = max(0.0, float(bass_drv["mult"](fr, 0.0, 1.0)) - 1.0) if bass_drv else 0.0
    in_clock = (t < 78.70)

    # Toggle S06 vs S07 environments & Dual-Scene World Shader
    set_tree_vis(z_clock["root"], in_clock)
    set_tree_vis(z_arena["root"], not in_clock)
    w_is_arena.outputs[0].default_value = 0.0 if in_clock else 1.0

    if in_clock:
        animate_clockwork_sanctuary(z_clock, t, bass=bass)
        # Unused MV clips act3_1 & act3_2 playing smoothly on angled chamfered-glass screens (freezing with time at 78.52s!)
        t_clip = min(t, 78.52) - 67.50
        set_clip_tex(z_clock["scr_L"],  "act3_1", max(0.0, t_clip))
        set_clip_tex(z_clock["scr_R"],  "act3_2", max(0.0, t_clip))
        set_clip_tex(z_clock["scr_DL"], "act3_1", max(0.0, t_clip + 1.8))

        # Subtle world background palette tint across S06 (sapphire -> lavender -> crimson-midnight!)
        u_crm = smootherstep((t - 74.55) / 0.75)
        s06_rmp.color_ramp.elements[0].color = (lerp(0.012, 0.055, u_crm), lerp(0.022, 0.010, u_crm), lerp(0.068, 0.044, u_crm), 1.0)
        s06_rmp.color_ramp.elements[1].color = (lerp(0.008, 0.032, u_crm), lerp(0.014, 0.008, u_crm), lerp(0.048, 0.032, u_crm), 1.0)

        # Light-linked Typo Rig tint calibrated per beat (ZERO glare blowout!)
        L_TYPO_KEY.data.energy = 140.0
        L_TYPO_KEY.data.color  = (0.96, 0.94, 0.98) if u_crm > 0.5 else (0.92, 0.97, 1.00)
        L_TYPO_RIM.data.energy = 78.0
        L_TYPO_RIM.data.color  = (1.00, 0.16, 0.44) if u_crm > 0.5 else (0.16, 0.80, 1.00)

        # Calibrated DoF: shallow telephoto bokeh on L16b (73.54..74.70s), crisp full-text sharpness everywhere!
        cam_data.dof.aperture_fstop = 2.6 if (73.54 <= t < 74.70) else 4.2
        comp["set_glare"](size=7, threshold=1.55, mix=-0.62)
    else:
        animate_live_concert_arena(z_arena, t, bass=bass)
        # Unused MV clip act3_3 playing across curved giant LED Jumbotron (clamped at smile climax -> clean continuity on Frame 51!)
        set_clip_tex(z_arena["jumbotron"], "act3_3", max(0.0, t - 78.70), clamp_end=True)

        # Warm champagne-gold & rose-magenta light-linked Typo Rig for S07 Live Finale!
        is_end = (t >= 84.75)
        L_TYPO_KEY.data.energy = 125.0 if is_end else 155.0
        L_TYPO_KEY.data.color  = (0.98, 0.97, 1.00) if is_end else (1.00, 0.92, 0.80)
        L_TYPO_RIM.data.energy = 60.0 if is_end else 92.0
        L_TYPO_RIM.data.color  = (0.48, 0.42, 0.96) if is_end else (1.00, 0.66, 0.30)

        cam_data.dof.aperture_fstop = 3.2 if (82.70 <= t < 84.80) else 4.6
        comp["set_glare"](size=7, threshold=1.48, mix=-0.56)

    # Smooth Cinematic Transition Veils:
    # 1. Entry continuity from Act III (67.50s -> 68.15s): linear (0.008, 0.010, 0.042), start alpha=0.82
    # 2. Live Arena Drop (78.65s -> 79.15s): AgX-safe anamorphic warm-gold/magenta-cyan stage flash
    # 3. Finale Fade-Out (87.15s -> 88.00s): smooth fade to pure black at frame 2112!
    va = 0.0
    vcol = (0.008, 0.010, 0.042, 1.0)
    vstr = 0.60
    ana_on = 0.0

    if t < 67.85:
        # Seamless continuity from Act III (va=0.82 at 67.50s), fully clear before Frame 41 (67.90s)!
        u_ent = smootherstep((t - 67.50) / 0.35)
        va = 0.82 * ((1.0 - u_ent) ** 1.35)
        vcol = (0.008, 0.010, 0.042, 1.0)
        vstr = 0.60
    elif 78.65 <= t <= 78.96:
        # Fast AgX-safe anamorphic warm-gold/magenta-cyan flash across cut seam 78.65..78.95s (ZERO milky washout on Frame 48 @ 79.00s!)
        u_up = smootherstep((t - 78.65) / 0.05)
        u_dn = 1.0 - smootherstep((t - 78.70) / 0.26)
        va = 0.54 * u_up * u_dn
        ana_on = 1.0
    elif t >= 87.15:
        va = smootherstep((t - 87.15) / 0.85)
        vcol = (0.0, 0.0, 0.0, 1.0)
        vstr = 0.0

    v_em.inputs["Color"].default_value = vcol
    v_em.inputs["Strength"].default_value = vstr
    v_ana_on.outputs[0].default_value = ana_on
    v_al.outputs[0].default_value = va
    veil_quad.hide_render = (va < 0.004)
    veil_quad.hide_viewport = (va < 0.004)

    # Animate all 9 3D Kinetic Phrases + Synchronized 2D Static Lower-Third Subtitles!
    active_sub_key, active_sub_alpha = None, 0.0
    # Mechanical escapement impulse strictly on L15a at 68.68s ('chiku') & 69.00s ('taku')
    l15a_kick = 0.0
    for tk_t in (68.68, 69.00):
        dt_k = t - tk_t
        if 0.0 <= dt_k < 0.16:
            l15a_kick = max(l15a_kick, math.exp(-dt_k * 22.0) * math.sin(dt_k * 45.0))

    for sub_k, mp, t_min, t_max, style, ent_d, ext_d, frz_t in BEAT_SPECS:
        if t_min <= t < t_max:
            drift = 0.75 * smootherstep((t - 73.60) / 1.10) if (sub_k == "L16b") else 0.0
            tk_use = l15a_kick if (sub_k == "L15a") else 0.0
            u_vis = animate_multiline_phrase(
                mp, t, style=style, t_min=t_min, t_max=t_max,
                ent_dur=ent_d, exit_dur=ext_d, tick_kick=tk_use, drift_y=drift, freeze_at=frz_t
            )
            if sub_k is not None and u_vis > active_sub_alpha:
                active_sub_key, active_sub_alpha = sub_k, u_vis
        else:
            set_tree_vis(mp["root"], False)

    comp["set_subtitle"](active_sub_key, active_sub_alpha)


def normalize_monotonic_mtimes(folder):
    pngs = sorted(fn for fn in os.listdir(folder) if fn.endswith(".png"))
    base_t = time.time() - len(pngs) - 5.0
    for idx_m, fn in enumerate(pngs):
        fp = os.path.join(folder, fn)
        try: os.utime(fp, (base_t + idx_m, base_t + idx_m))
        except OSError: pass


# EXACT 12 HERO STILLS SPECIFIED FOR ACT IV (41..52)
GALLERY = [
    (67.90, "41_A4_67.90s_clock_reveal.png"),
    (68.95, "42_A4_68.95s_L15a_chikutaku.png"),
    (70.85, "43_A4_70.85s_L15b_nandodatte.png"),
    (72.60, "44_A4_72.60s_L16a_kotoba.png"),
    (74.20, "45_A4_74.20s_L16b_todokanai.png"),
    (75.85, "46_A4_75.85s_L17a_owarinishitai.png"),
    (78.50, "47_A4_78.50s_L17b_freeze_tension.png"),
    (79.00, "48_A4_79.00s_live_stage_drop.png"),
    (80.60, "49_A4_80.60s_L18a_kimiwahajimete.png"),
    (82.05, "50_A4_82.05s_L18b_waratta.png"),
    (84.10, "51_A4_84.10s_live_penlights_pullback.png"),
    (86.10, "52_A4_86.10s_end_title_card.png"),
]


def _world_verts(root_obj):
    pts = []
    def _rec(o):
        if o.type == 'MESH' and len(o.data.vertices) > 0:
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


if __name__ == "__main__":
    if MODE == "probe":
        print("=== ACT IV MATHEMATICAL 3D FRAMING, CLOCKWORK, LIVE ARENA & ANTI-DITHER PROBE ===", flush=True)
        # Verify ZERO DITHERED translucent materials anywhere in scene!
        dither_bad = [
            m.name for m in bpy.data.materials
            if getattr(m, "surface_render_method", "") == 'DITHERED'
            and m.use_nodes and any(
                n.type == 'BSDF_TRANSPARENT' or (n.type == 'BSDF_PRINCIPLED' and n.inputs["Alpha"].default_value < 0.999)
                for n in m.node_tree.nodes
            )
        ]
        probe_targets = [
            (67.90, "41 ClckRv", None,   ("Mantel", z_clock["mantel_obj"] or z_clock["ped_root"])),
            (68.95, "42 L15a",   p_L15a, ("Ring1",  z_clock["ring1"])),
            (70.85, "43 L15b",   p_L15b, ("ScrR",   z_clock["scr_R"]["root"])),
            (72.60, "44 L16a",   p_L16a, ("Ring2",  z_clock["ring2"])),
            (74.20, "45 L16b",   p_L16b, ("Ring3",  z_clock["ring3"])),
            (75.85, "46 L17a",   p_L17a, ("ScrDL",  z_clock["scr_DL"]["root"])),
            (78.50, "47 L17b",   p_L17b, ("Ring3",  z_clock["ring3"])),
            (79.00, "48 LvDrop", None,   ("Jumbo",  z_arena["jumbotron"]["root"])),
            (80.60, "49 L18a",   p_L18a, ("Jumbo",  z_arena["jumbotron"]["root"])),
            (82.05, "50 L18b",   p_L18b, ("Jumbo",  z_arena["jumbotron"]["root"])),
            (84.10, "51 Penlgt", None,   ("Jumbo",  z_arena["jumbotron"]["root"])),
            (86.10, "52 EndTtl", p_END,  None),
        ]
        all_ok = (len(dither_bad) == 0)
        print(f"[DITHER_AUDIT] translucent DITHERED count={len(dither_bad)} ({dither_bad})", flush=True)
        for ts_s, lbl, mp_ent, extra in probe_targets:
            fr = int(round((ts_s - ACT4_START) * FPS))
            eval_dynamic_props(fr)
            bpy.context.view_layer.update()
            msg = f"[{lbl:9s} t={ts_s:5.2f}s lens={cam_data.lens:4.1f}mm]"
            if mp_ent is not None:
                pts = _world_verts(mp_ent["root"])
                r_u = [world_to_camera_view(scene, cam_obj, p).x for p in pts]
                r_v = [world_to_camera_view(scene, cam_obj, p).y for p in pts]
                r_h = (max(r_v) - min(r_v)) * 720.0
                u_min, u_max, v_min, v_max = min(r_u), max(r_u), min(r_v), max(r_v)
                asym = abs((1.0 - u_max) - u_min)
                ok_u = (u_min > 0.06 and u_max < 0.94)
                ok_v = (v_min > 0.16 and v_max < 0.88)
                msg += f" TXT u[{u_min:.2f},{u_max:.2f}] v[{v_min:.2f},{v_max:.2f}] h={r_h:.0f}px asym={asym:.3f}"
                if not (ok_u and ok_v):
                    msg += " !!WARN_CLIP!!"
                    all_ok = False
            if extra is not None:
                enm, eobj = extra
                ebb = _proj_bbox_2d(eobj)
                if ebb:
                    msg += f" | {enm} u[{ebb[0]:.2f},{ebb[1]:.2f}] v[{ebb[2]:.2f},{ebb[3]:.2f}] z={ebb[4]:.1f}m"
            print(msg, flush=True)
        print(f"=== ACT IV PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)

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
            fr = int(round((ts_s - ACT4_START) * FPS))
            eval_dynamic_props(fr)
            out_p = os.path.join(HERO_DIR, fname)
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            shutil.copy2(out_p, os.path.join(FULL_HERO_D, fname))
            purge_unused_images()
            rendered_n += 1
            print(f"ACT4_HERO t={ts_s:5.2f}s -> {fname} ({time.time()-t0:.1f}s elapsed)", flush=True)
        normalize_monotonic_mtimes(HERO_DIR)
        print(f"ACT4_HERO_DONE ({rendered_n}) in {time.time()-t0:.1f}s", flush=True)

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
        print(f"[ACT4_SEQ] Uniform {SEQ_FPS} FPS (step={step_uniform}/{FPS}f), total={len(frames)} frames{chunk_lbl} -> {seq_out_dir}", flush=True)
        for idx_s, fr in enumerate(frames):
            if FRAME_START is not None and fr < FRAME_START:
                continue
            if FRAME_END is not None and fr > FRAME_END:
                continue
            prefix = f"{idx_s+1:03d}"
            if ONLY_SET is not None and prefix not in ONLY_SET:
                continue
            ts_s = ACT4_START + fr / FPS
            fname = f"{prefix}_{ts_s:05.2f}s_f{fr:03d}.png"
            out_p = os.path.join(seq_out_dir, fname)
            min_sz = 1024 if ts_s >= 87.50 else 2048
            if SKIP_EXISTING and is_valid_png_file(out_p, min_bytes=min_sz):
                skipped_n += 1
                continue
            eval_dynamic_props(fr)
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            purge_unused_images()
            rendered_n += 1
            if rendered_n % 5 == 0 or idx_s == len(frames) - 1:
                print(f"[ACT4_SEQ] rendered={rendered_n} skipped={skipped_n} ({prefix} {ts_s:.2f}s) | {time.time()-t0:.1f}s elapsed", flush=True)
        if not is_chunk:
            normalize_monotonic_mtimes(seq_out_dir)
        print(f"ACT4_SEQ_DONE (rendered={rendered_n}, skipped={skipped_n}) in {(time.time()-t0)/60:.2f}m", flush=True)

    elif MODE == "qa":
        os.makedirs(QA_OUT, exist_ok=True)
        for ts_s in QA_TIMES:
            fr = int(round((ts_s - ACT4_START) * FPS))
            eval_dynamic_props(fr)
            out_p = os.path.join(QA_OUT, f"qa_{ts_s:05.2f}s.png")
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            purge_unused_images()
            print(f"ACT4_QA t={ts_s:05.2f}s -> {out_p}", flush=True)
