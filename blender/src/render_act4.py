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
    clamp01, lerp, vlerp, smootherstep, cubic_bezier_ease,
    build_am_buttery_track, orient_phrase_to_cam_lock, link_obj, set_tree_vis,
    build_sculpted_3d_phrase, animate_sculpted_phrase,
    bake_audio_bass_driver, configure_cycles_colab, configure_render_engine,
    apply_glare_safe, swap_image_node_file, purge_unused_images, enforce_eevee_no_dither,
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
# CLI INTERFACE (CYCLES T4 NATIVE DEFAULT + --out-dir SUPPORT FOR STILLS & SEQ)
# ---------------------------------------------------------------------------
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODE = "stills"          # probe | hero | stills | seq | qa
ENGINE = "cycles"        # cycles (Colab T4 GPU primary!) | eevee (optional fallback)
PRESET = "final"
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
        if PRESET in ("motion_preview", "colab_preview", "colab_final", "draft", "preview", "final"):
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
    FPS = 60 if QUALITY == "colab_final" else (30 if QUALITY in ("colab_preview", "motion_preview") else 24)
if SEQ_FPS is None:
    SEQ_FPS = FPS

BLENDER_DIR  = SCRIPT_DIR.parent
PROJ         = BLENDER_DIR.parent
ASSETS_D     = str(BLENDER_DIR / "assets")
TEX_DIR      = str(BLENDER_DIR / "assets" / "textures")
CC0_DIR      = str(BLENDER_DIR / "assets" / "cc0")
HDRI_PATH    = str(BLENDER_DIR / "assets" / "cc0" / "hdris" / "modern_buildings_night_2k.exr")
FONT_DIR     = str(BLENDER_DIR / "assets" / "fonts")
MV_CLIPS_DIR = str(BLENDER_DIR / "assets" / "textures" / "mv_clips")
WAV_PATH     = str(PROJ / "audio" / "audio_v3.wav")
HERO_DIR     = str(Path(OUT_DIR_OVERRIDE).resolve()) if (OUT_DIR_OVERRIDE and MODE in ("stills", "hero")) else str(PROJ / "renders" / "act4" / "hero")
SEQ_DIR      = str(Path(OUT_DIR_OVERRIDE).resolve()) if (OUT_DIR_OVERRIDE and MODE == "seq") else str(PROJ / "renders" / "act4" / "sequence")
os.makedirs(HERO_DIR, exist_ok=True)
os.makedirs(SEQ_DIR, exist_ok=True)

CLIP_COUNTS = {
    nm: len([x for x in os.listdir(os.path.join(MV_CLIPS_DIR, nm)) if x.endswith(".jpg")])
    for nm in os.listdir(MV_CLIPS_DIR)
    if os.path.isdir(os.path.join(MV_CLIPS_DIR, nm))
}

ACT4_START = 67.50
ACT4_END   = 88.00
TOTAL_FRAMES = int(round((ACT4_END - ACT4_START) * FPS))  # 492@24fps | 615@30fps | 1230@60fps

# ---------------------------------------------------------------------------
# CYCLES T4 GPU NATIVE ENGINE (24 TRANSPARENT BOUNCES FOR 14 ADDITIVE BEAMS!)
# ---------------------------------------------------------------------------
scene = bpy.context.scene
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

if str(ENGINE).strip().lower() == "cycles" or str(QUALITY).strip().lower() == "motion_preview":
    RCFG = configure_cycles_colab(
        scene, quality=QUALITY, fps=FPS, res_override=RES_OVERRIDE, samples_override=SAMPLES_OVERRIDE,
        max_bounces=6, diffuse_bounces=2, glossy_bounces=3, transmission_bounces=4,
        transparent_max_bounces=24, volume_bounces=0, sample_clamp_indirect=8.0, shutter_default=0.14,
        motion_preview_transparent_bounces=12,
    )
else:
    RCFG = configure_render_engine(
        scene, engine=ENGINE, preset=PRESET, quality=QUALITY,
        res_override=RES_OVERRIDE, samples_override=SAMPLES_OVERRIDE, fps=FPS,
    )
RES_X, RES_Y = RCFG["res_x"], RCFG["res_y"]
SAMPLES = RCFG["samples"]
ALLOW_MB = RCFG["allow_motion_blur"]
SKIP_TEX_DEFAULT = bool(RCFG.get("skip_tex", False))
OUT_EXT = str(RCFG.get("file_ext", ".png"))

scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Punchy'
scene.view_settings.exposure = 0.16

# Clean Glare-Only Compositor (bypassed in motion_preview for max speed; ZERO 2D lower-third dark scrim!)
c_gl = None
if RCFG.get("use_compositor", True):
    scene.use_nodes = True
    cnt = scene.node_tree
    cnt.nodes.clear()
    c_rl = cnt.nodes.new("CompositorNodeRLayers")
    c_gl = cnt.nodes.new("CompositorNodeGlare")
    apply_glare_safe(c_gl, threshold=1.55, size=7, mix=-0.60)
    c_out = cnt.nodes.new("CompositorNodeComposite")
    cnt.links.new(c_rl.outputs["Image"], c_gl.inputs["Image"])
    cnt.links.new(c_gl.outputs["Image"], c_out.inputs["Image"])
else:
    scene.use_nodes = False

col = scene.collection

# ---------------------------------------------------------------------------
# DUAL-SCENE CYCLES WORLD SHADER:
#   - S06 (Clockwork): Lifted Deep Midnight Sapphire -> Crimson Sanctuary Sky (ZERO crushed black!)
#   - S07 (Live Arena): Clamped `modern_buildings_night_2k.exr` reflections + Pure Starry Night Camera Sky
# ---------------------------------------------------------------------------
world = bpy.data.worlds.new("Act4DualFinaleWorldV2")
scene.world = world
world.use_nodes = True
wnt = world.node_tree; wnt.nodes.clear()
w_out = wnt.nodes.new("ShaderNodeOutputWorld")
w_tc  = wnt.nodes.new("ShaderNodeTexCoord")
w_sep = wnt.nodes.new("ShaderNodeSeparateXYZ")
wnt.links.new(w_tc.outputs["Generated"], w_sep.inputs["Vector"])

# Branch A: S06 Clockwork Sanctuary Sky (calibrated dynamic range for Cycles 20 samples + OIDN!)
s06_map = wnt.nodes.new("ShaderNodeMapRange"); s06_map.clamp = True
s06_map.inputs["From Min"].default_value = -0.02; s06_map.inputs["From Max"].default_value = 0.52
wnt.links.new(w_sep.outputs["Z"], s06_map.inputs["Value"])

s06_rmp = wnt.nodes.new("ShaderNodeValToRGB"); s06_rmp.color_ramp.interpolation = 'EASE'
s06_rmp.color_ramp.elements[0].position = 0.00; s06_rmp.color_ramp.elements[0].color = (0.024, 0.042, 0.115, 1.0)
se_mid = s06_rmp.color_ramp.elements.new(0.42); se_mid.color = (0.015, 0.026, 0.078, 1.0)
s06_rmp.color_ramp.elements[-1].position = 0.96; s06_rmp.color_ramp.elements[-1].color = (0.008, 0.014, 0.044, 1.0)
wnt.links.new(s06_map.outputs["Result"], s06_rmp.inputs["Fac"])

bg_s06 = wnt.nodes.new("ShaderNodeBackground")
bg_s06.inputs["Strength"].default_value = 1.22
wnt.links.new(s06_rmp.outputs["Color"], bg_s06.inputs["Color"])

# Branch B: S07 Grand Night Concert Arena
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

env_clamp = wnt.nodes.new("ShaderNodeVectorMath"); env_clamp.operation = 'MINIMUM'
env_clamp.inputs[1].default_value = (1.8, 1.8, 1.8)
wnt.links.new(env_tex.outputs["Color"], env_clamp.inputs[0])

hdri_tint = wnt.nodes.new("ShaderNodeMix"); hdri_tint.data_type = 'RGBA'; hdri_tint.blend_type = 'MULTIPLY'
hdri_tint.inputs[0].default_value = 1.0
hdri_tint.inputs[7].default_value = (0.20, 0.26, 0.56, 1.0)
wnt.links.new(env_clamp.outputs["Vector"], hdri_tint.inputs[6])

bg_s07_ref = wnt.nodes.new("ShaderNodeBackground")
bg_s07_ref.inputs["Strength"].default_value = 0.14
wnt.links.new(hdri_tint.outputs[2], bg_s07_ref.inputs["Color"])

s07_map = wnt.nodes.new("ShaderNodeMapRange"); s07_map.clamp = True
s07_map.inputs["From Min"].default_value = -0.02; s07_map.inputs["From Max"].default_value = 0.42
wnt.links.new(w_sep.outputs["Z"], s07_map.inputs["Value"])

s07_rmp = wnt.nodes.new("ShaderNodeValToRGB"); s07_rmp.color_ramp.interpolation = 'EASE'
s07_rmp.color_ramp.elements[0].position = 0.00; s07_rmp.color_ramp.elements[0].color = (0.018, 0.020, 0.056, 1.0)
s7e1 = s07_rmp.color_ramp.elements.new(0.28);   s7e1.color = (0.009, 0.012, 0.038, 1.0)
s07_rmp.color_ramp.elements[-1].position = 0.96; s07_rmp.color_ramp.elements[-1].color = (0.003, 0.004, 0.016, 1.0)
wnt.links.new(s07_map.outputs["Result"], s07_rmp.inputs["Fac"])

star_mp = wnt.nodes.new("ShaderNodeMapping")
wnt.links.new(w_tc.outputs["Generated"], star_mp.inputs["Vector"])

star_vor = wnt.nodes.new("ShaderNodeTexVoronoi")
star_vor.inputs["Scale"].default_value = 165.0
wnt.links.new(star_mp.outputs["Vector"], star_vor.inputs["Vector"])
star_rmp = wnt.nodes.new("ShaderNodeValToRGB")
star_rmp.color_ramp.elements[0].position = 0.000; star_rmp.color_ramp.elements[0].color = (0.95, 0.95, 1.00, 1.0)
star_rmp.color_ramp.elements[1].position = 0.048; star_rmp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
wnt.links.new(star_vor.outputs["Distance"], star_rmp.inputs["Fac"])

star_vor2 = wnt.nodes.new("ShaderNodeTexVoronoi")
star_vor2.inputs["Scale"].default_value = 310.0
wnt.links.new(star_mp.outputs["Vector"], star_vor2.inputs["Vector"])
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
star_add.inputs[7].default_value = (0.76, 0.82, 0.98, 1.0)
wnt.links.new(star_mul.outputs["Value"], star_add.inputs[0])
wnt.links.new(s07_rmp.outputs["Color"], star_add.inputs[6])

bg_s07_cam = wnt.nodes.new("ShaderNodeBackground")
bg_s07_cam.inputs["Strength"].default_value = 0.96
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
# CINEMA CAMERA + CYCLES-CLEAN LIGHT-LINKED TYPO SCULPT RIG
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
    lo.visible_camera = False
    lo.visible_glossy = False
    link_obj(lo, col); lo.parent = cam_obj
    return lo

typo_col = bpy.data.collections.new("TypoOnlyCol")
scene.collection.children.link(typo_col)

L_TYPO_KEY = add_area_rig("TypoKey", (-3.2, 2.8, -2.0), (math.radians(-24), math.radians(-46), 0), 1.40, 1.20, 185.0, (0.94, 0.97, 1.00))
L_TYPO_RIM = add_area_rig("TypoRim", ( 4.2, 0.5, -4.0), (math.radians( -8), math.radians(108), 0), 1.80, 1.40,  90.0, (0.18, 0.80, 1.00))
for _tl in (L_TYPO_KEY, L_TYPO_RIM):
    _tl.light_linking.receiver_collection = typo_col

# ---------------------------------------------------------------------------
# STRICTLY 2 OFFICIAL PROJECT FONTS ONLY!
# ---------------------------------------------------------------------------
FONT_SERIF = bpy.data.fonts.load(os.path.join(FONT_DIR, "ShipporiMincho-ExtraBold.ttf"))
FONT_SANS  = bpy.data.fonts.load(os.path.join(FONT_DIR, "PlusJakartaSans-ExtraBold.ttf"))

# ---------------------------------------------------------------------------
# BUILD BOTH ACT IV V2 ENVIRONMENTS
# ---------------------------------------------------------------------------
z_clock = build_clockwork_sanctuary(col, CC0_DIR, MV_CLIPS_DIR)
z_arena = build_live_concert_arena(col, MV_CLIPS_DIR)

# ---------------------------------------------------------------------------
# CAMERA TRANSITION VEIL (CYCLES-CLEAN + 1:1 SEAM MATCH AT 67.50s vstr=0.85!)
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
veil_quad.visible_diffuse = False
veil_quad.visible_glossy = False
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
v_em.inputs["Strength"].default_value = 0.85

v_ana_on      = vnt.nodes.new("ShaderNodeValue"); v_ana_on.outputs[0].default_value = 0.0
v_portal_fill = vnt.nodes.new("ShaderNodeValue"); v_portal_fill.outputs[0].default_value = 0.0
v_al          = vnt.nodes.new("ShaderNodeValue"); v_al.outputs[0].default_value = 0.0
v_tc  = vnt.nodes.new("ShaderNodeTexCoord")
v_sep = vnt.nodes.new("ShaderNodeSeparateXYZ")
vnt.links.new(v_tc.outputs["Window"], v_sep.inputs["Vector"])

v_dy  = vnt.nodes.new("ShaderNodeMath"); v_dy.operation = 'SUBTRACT'; v_dy.inputs[1].default_value = 0.50
v_ady = vnt.nodes.new("ShaderNodeMath"); v_ady.operation = 'ABSOLUTE'
vnt.links.new(v_sep.outputs["Y"], v_dy.inputs[0]); vnt.links.new(v_dy.outputs["Value"], v_ady.inputs[0])
v_band = vnt.nodes.new("ShaderNodeMapRange"); v_band.clamp = True; v_band.interpolation_type = 'SMOOTHSTEP'
v_band.inputs["From Min"].default_value = 0.00; v_band.inputs["From Max"].default_value = 0.36
v_band.inputs["To Min"].default_value = 1.00;   v_band.inputs["To Max"].default_value = 0.00
vnt.links.new(v_ady.outputs["Value"], v_band.inputs["Value"])

v_band_fill = vnt.nodes.new("ShaderNodeMath"); v_band_fill.operation = 'MAXIMUM'; v_band_fill.use_clamp = True
vnt.links.new(v_band.outputs["Result"], v_band_fill.inputs[0])
vnt.links.new(v_portal_fill.outputs[0], v_band_fill.inputs[1])

v_cr = vnt.nodes.new("ShaderNodeValToRGB"); v_cr.color_ramp.interpolation = 'EASE'
v_cr.color_ramp.elements[0].position = 0.05; v_cr.color_ramp.elements[0].color = (0.36, 0.78, 1.00, 1.0)
ve1 = v_cr.color_ramp.elements.new(0.50);    ve1.color = (1.00, 0.84, 0.46, 1.0)
v_cr.color_ramp.elements[-1].position = 0.95; v_cr.color_ramp.elements[-1].color = (1.00, 0.36, 0.62, 1.0)
vnt.links.new(v_sep.outputs["X"], v_cr.inputs["Fac"])

v_ana_em = vnt.nodes.new("ShaderNodeEmission")
v_ana_em.inputs["Strength"].default_value = 1.18
vnt.links.new(v_cr.outputs["Color"], v_ana_em.inputs["Color"])

v_col_mx = vnt.nodes.new("ShaderNodeMixShader")
vnt.links.new(v_ana_on.outputs[0], v_col_mx.inputs["Fac"])
vnt.links.new(v_em.outputs["Emission"], v_col_mx.inputs[1])
vnt.links.new(v_ana_em.outputs["Emission"], v_col_mx.inputs[2])

v_ana_fac = vnt.nodes.new("ShaderNodeMath"); v_ana_fac.operation = 'MULTIPLY'
vnt.links.new(v_al.outputs[0], v_ana_fac.inputs[0])
vnt.links.new(v_band_fill.outputs["Value"], v_ana_fac.inputs[1])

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
# EDITORIAL-CALM 3D OPSI 3A LYRICS (L15..L18 + END TITLE, ZERO SHADOW, ZERO 2D SCRIM!)
# ---------------------------------------------------------------------------
def _polish_antiglare_phrase(pe, side_emit_rgb=None, side_emit_str=0.0):
    sm = bpy.data.materials.get(f"SideMetal_{pe['root'].name.replace('Sculpt3D_', '')}")
    if sm and sm.use_nodes:
        bs = sm.node_tree.nodes.get("Principled BSDF")
        if bs:
            bs.inputs["Specular IOR Level"].default_value = 0.24
            bs.inputs["Coat Weight"].default_value = 0.20
            bs.inputs["Coat Roughness"].default_value = 0.28
            if side_emit_rgb is not None and side_emit_str > 0.0:
                bs.inputs["Emission Color"].default_value = (*side_emit_rgb, 1.0)
                bs.inputs["Emission Strength"].default_value = side_emit_str
    for ce in pe["chars"]:
        bs = ce["bsdf"]
        bs.inputs["Specular IOR Level"].default_value = 0.20
        bs.inputs["Coat Weight"].default_value = 0.18
        bs.inputs["Coat Roughness"].default_value = 0.22

# L15a (68.28..69.56s): "Hora mata" / "chikutaku to,"
p_L15a = build_sculpted_3d_phrase(
    "L15a", typo_col,
    words_data=[
        {"text": "Hora",      "start": 68.28, "end": 68.44},
        {"text": "mata",      "start": 68.44, "end": 68.68},
        {"text": "chikutaku", "start": 68.68, "end": 69.32},
        {"text": "to,",       "start": 69.32, "end": 69.56},
    ],
    font_obj=FONT_SERIF, id_text="Lihat, berdetak lagi", font_id=FONT_SANS,
    size=0.50, id_size=0.25, extrude=0.082, bevel=0.0,
    front_lit=(1.00, 0.96, 0.90, 1.0), front_dim=(0.82, 0.86, 0.94, 1.0),
    side_metal_col=(0.36, 0.22, 0.10, 1.0), side_rough=0.28, side_metallic=0.72,
    tracking=1.05, word_space=1.18, lit_emit_cap=1.48,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[2], line_gap_mult=1.22,
)
_polish_antiglare_phrase(p_L15a, (0.85, 0.58, 0.24), 0.18)

# L15b (69.56..71.36s): "naru sekai de" / "nando datte sa"
p_L15b = build_sculpted_3d_phrase(
    "L15b", typo_col,
    words_data=[
        {"text": "naru sekai de",  "start": 69.56, "end": 70.48},
        {"text": "nando datte sa", "start": 70.48, "end": 71.36},
    ],
    font_obj=FONT_SANS, id_text="di dunia ini, berkali-kali", font_id=FONT_SANS,
    size=0.48, id_size=0.24, extrude=0.082, bevel=0.0,
    front_lit=(0.98, 0.99, 1.00, 1.0), front_dim=(0.76, 0.86, 0.98, 1.0),
    side_metal_col=(0.10, 0.16, 0.42, 1.0), side_rough=0.28, side_metallic=0.72,
    tracking=1.04, word_space=1.18, lit_emit_cap=1.48,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[1], line_gap_mult=1.24,
)
_polish_antiglare_phrase(p_L15b, (0.28, 0.50, 0.92), 0.18)

# L16a (71.36..73.38s): "Kimi no tame ni" / "youi shita kotoba,"
p_L16a = build_sculpted_3d_phrase(
    "L16a", typo_col,
    words_data=[
        {"text": "Kimi no",    "start": 71.36, "end": 71.92},
        {"text": "tame ni",    "start": 71.92, "end": 72.30},
        {"text": "youi shita", "start": 72.30, "end": 72.92},
        {"text": "kotoba,",    "start": 72.92, "end": 73.38},
    ],
    font_obj=FONT_SERIF, id_text="Kata yang kusiapkan untukmu,", font_id=FONT_SANS,
    size=0.46, id_size=0.24, extrude=0.078, bevel=0.0,
    front_lit=(0.94, 0.94, 1.00, 1.0), front_dim=(0.74, 0.82, 0.96, 1.0),
    side_metal_col=(0.18, 0.14, 0.46, 1.0), side_rough=0.28, side_metallic=0.72,
    tracking=1.04, word_space=1.16, lit_emit_cap=1.46,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[2], line_gap_mult=1.22,
)
_polish_antiglare_phrase(p_L16a, (0.48, 0.42, 0.96), 0.18)

# L16b (73.58..74.70s): "dore mo todokanai"
p_L16b = build_sculpted_3d_phrase(
    "L16b", typo_col,
    words_data=[
        {"text": "dore mo",   "start": 73.58, "end": 73.88},
        {"text": "todokanai", "start": 73.88, "end": 74.70},
    ],
    font_obj=FONT_SERIF, id_text="tak satu pun sampai", font_id=FONT_SANS,
    size=0.58, id_size=0.28, extrude=0.086, bevel=0.0, italic_shear=0.12,
    front_lit=(0.90, 0.97, 1.00, 1.0), front_dim=(0.72, 0.84, 0.98, 1.0),
    side_metal_col=(0.06, 0.18, 0.44, 1.0), side_rough=0.26, side_metallic=0.74,
    tracking=1.05, word_space=1.20, lit_emit_cap=1.48,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
)
_polish_antiglare_phrase(p_L16b, (0.20, 0.58, 0.92), 0.18)

# L17a (74.70..76.94s): '"Owari ni shitai"' / "da nante sa,"
p_L17a = build_sculpted_3d_phrase(
    "L17a", typo_col,
    words_data=[
        {"text": "\"Owari ni",   "start": 74.70, "end": 75.74},
        {"text": "shitai\"",     "start": 75.74, "end": 76.30},
        {"text": "da nante sa,", "start": 76.30, "end": 76.94},
    ],
    font_obj=FONT_SERIF, id_text="\"Ingin kuakhiri saja\" katamu,", font_id=FONT_SANS,
    size=0.45, id_size=0.24, extrude=0.078, bevel=0.0,
    front_lit=(1.00, 0.96, 0.98, 1.0), front_dim=(0.88, 0.72, 0.82, 1.0),
    side_metal_col=(0.48, 0.04, 0.18, 1.0), side_rough=0.28, side_metallic=0.72,
    tracking=1.04, word_space=1.18, lit_emit_cap=1.54,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[2], line_gap_mult=1.24,
)
_polish_antiglare_phrase(p_L17a, (0.86, 0.10, 0.36), 0.24)

# L17b (77.22..78.66s -> DEAD FREEZE 78.52..78.68s -> HARD CUT TO LIVE ARENA!)
p_L17b = build_sculpted_3d_phrase(
    "L17b", typo_col,
    words_data=[
        {"text": "tsurarete",  "start": 77.22, "end": 77.50},
        {"text": "kotoba ni",  "start": 77.50, "end": 78.08},
        {"text": "shita toki", "start": 78.08, "end": 78.66},
    ],
    font_obj=FONT_SERIF, id_text="saat aku terpancing mengucapkannya", font_id=FONT_SANS,
    size=0.46, id_size=0.23, extrude=0.082, bevel=0.0,
    front_lit=(1.00, 0.96, 0.98, 1.0), front_dim=(0.86, 0.78, 0.86, 1.0),
    side_metal_col=(0.46, 0.05, 0.22, 1.0), side_rough=0.28, side_metallic=0.72,
    tracking=1.04, word_space=1.18, lit_emit_cap=1.54,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[2], line_gap_mult=1.24,
)
_polish_antiglare_phrase(p_L17b, (0.92, 0.14, 0.42), 0.24)

# L18a (79.44..81.48s): "Kimi wa hajimete" (Sized clearly ~76px + warm champagne-gold 3D sub!)
p_L18a = build_sculpted_3d_phrase(
    "L18a", typo_col,
    words_data=[
        {"text": "Kimi",     "start": 79.44, "end": 79.86},
        {"text": "wa",       "start": 79.86, "end": 80.40},
        {"text": "hajimete", "start": 80.40, "end": 81.48},
    ],
    font_obj=FONT_SANS, id_text="Untuk pertama kalinya,", font_id=FONT_SANS,
    size=0.66, id_size=0.31, extrude=0.095, bevel=0.0,
    front_lit=(1.00, 0.96, 0.88, 1.0), front_dim=(0.88, 0.82, 0.72, 1.0),
    side_metal_col=(0.64, 0.34, 0.24, 1.0), side_rough=0.26, side_metallic=0.74,
    tracking=1.05, word_space=1.22, lit_emit_cap=1.58,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
)
_polish_antiglare_phrase(p_L18a, (0.92, 0.52, 0.36), 0.24)

# L18b (81.48..83.05s): "waratta" (Dead-symmetric warm gold hero centerpiece + 3D sub!)
p_L18b = build_sculpted_3d_phrase(
    "L18b", typo_col,
    words_data=[{"text": "waratta", "start": 81.48, "end": 82.66}],
    font_obj=FONT_SERIF, id_text="kau tersenyum", font_id=FONT_SANS,
    size=0.96, id_size=0.36, extrude=0.120, bevel=0.0,
    front_lit=(1.00, 0.96, 0.86, 1.0), front_dim=(0.94, 0.86, 0.72, 1.0),
    side_metal_col=(0.72, 0.46, 0.18, 1.0), side_rough=0.24, side_metallic=0.78,
    tracking=1.08, word_space=1.20, lit_emit_cap=1.66,
    create_3d_sub=True, center_sub_to_bbox=True, cast_world_shadow=False,
)
_polish_antiglare_phrase(p_L18b, (1.00, 0.70, 0.28), 0.28)

# END_TITLE (84.85..87.25s): Minimalist Cinema End-Title Card (2 official fonts, ZERO em-dash!)
p_END_TOP = build_sculpted_3d_phrase(
    "END_TOP", typo_col,
    words_data=[{"text": "YOASOBI", "start": 84.85, "end": 85.40}],
    font_obj=FONT_SANS, id_text="", font_id=FONT_SANS,
    size=0.34, id_size=0.1, extrude=0.044, bevel=0.0,
    front_lit=(0.96, 0.91, 0.82, 1.0), front_dim=(0.88, 0.84, 0.76, 1.0),
    side_metal_col=(0.42, 0.28, 0.16, 1.0), side_rough=0.28, side_metallic=0.72,
    tracking=1.46, word_space=1.20, lit_emit_cap=1.36,
    create_3d_sub=False, cast_world_shadow=False,
)
_polish_antiglare_phrase(p_END_TOP, (0.75, 0.56, 0.32), 0.16)

p_END_MAIN = build_sculpted_3d_phrase(
    "END_MAIN", typo_col,
    words_data=[{"text": "夜に駆ける - Yoru ni Kakeru", "start": 85.15, "end": 86.20}],
    font_obj=FONT_SERIF, id_text="", font_id=FONT_SANS,
    size=0.50, id_size=0.1, extrude=0.056, bevel=0.0,
    front_lit=(1.00, 0.99, 0.98, 1.0), front_dim=(0.92, 0.91, 0.95, 1.0),
    side_metal_col=(0.16, 0.14, 0.28, 1.0), side_rough=0.28, side_metallic=0.70,
    tracking=1.06, word_space=1.20, lit_emit_cap=1.46,
    create_3d_sub=False, cast_world_shadow=False,
)
_polish_antiglare_phrase(p_END_MAIN, (0.42, 0.36, 0.72), 0.14)

# ---------------------------------------------------------------------------
# ACT IV V2 BUTTERY-SILK 2-SHOT CAMERA (ZERO DAMPED_TRACK, ZERO NOISE, ZERO SLALOM!)
# Shot 0 (67.50..78.68s): S06 Clockwork Sanctuary - 2 majestic unidirectional sweeping arcs + Dead Freeze!
# Shot 1 (78.68..88.00s): S07 Live Concert Arena - Integer Hard Cut Drop -> Symmetric Golden Finale -> Starry Crane!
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

AY = ARENA_Y_OFFSET
CUT_T = 78.68
FR_CUT = int(round((CUT_T - ACT4_START) * FPS))  # Exact integer cut frame (S06: 0..FR_CUT-1, S07: FR_CUT..TOTAL_FRAMES)
CUT_MB_GUARD_FRAMES = {FR_CUT - 1, FR_CUT}

# Shot 0: S06 Clockwork Sanctuary V4 (Continuous 6-Ring Forward Fly-Through Tunnel Y=6->81m + Slow-Breath -> Golden Portal Rush!)
S06_POS = [
    (67.50, ( 0.00,  6.20, 2.05), 'am_glide'),   # Solid veil reveal on Obsidian Pedestal & Mantel Clock
    (67.90, (-0.45,  7.35, 2.12), 'am_settle'),  # Still 01: Hero Mantel Clock + Monumental Ring 1!
    (68.26, (-1.25, 10.05, 2.30), 'am_glide'),   # L15a start: Low worm's-eye left-flank rising orbit!
    (68.90, (-0.40, 11.70, 2.75), 'am_settle'),  # L15a t_hold center (hands crown cleanly above Z=7.6m!)
    (69.54, ( 0.45, 13.45, 3.25), 'am_glide'),   # L15a end
    (69.85, ( 2.05, 18.80, 4.95), 'am_snap'),    # Banked climb & fly-through approach into Ring 1!
    (70.55, ( 1.35, 21.35, 5.25), 'am_settle'),  # L15b t_hold high-right crane sweep!
    (70.85, ( 0.90, 22.45, 5.18), 'am_settle'),  # Still 02: L15b gliding through Ring 1 + right flank MV screen!
    (71.34, (-0.15, 24.30, 4.85), 'am_glide'),   # L15b end (passes smoothly through Ring 1 plane Y=24.0!)
    (71.68, (-2.05, 29.20, 3.90), 'am_snap'),    # Diagonal dive left past Ring 1 into flanking gears & glass arcs!
    (72.45, (-1.05, 31.80, 4.65), 'am_settle'),  # L16a t_hold left-flank rising orbital sweep!
    (73.44, ( 0.45, 34.80, 5.45), 'am_glide'),   # L16a end approaching Ring 2!
    (73.76, ( 2.15, 40.40, 6.00), 'am_snap'),    # Banked fly-through Ring 2 (Y=39.0) into deep tunnel!
    (74.15, ( 1.15, 42.30, 5.35), 'am_settle'),  # L16b t_hold: Ring 4 + Colonnade + Spur Gears framing flanks!
    (74.68, (-0.25, 44.60, 4.55), 'am_glide'),   # L16b end!
    (74.84, ( 1.05, 48.20, 5.45), 'am_snap'),    # V5 Early peak bank before L17a full settle (clears left colonnade!)
    (75.05, ( 0.55, 50.90, 5.45), 'am_settle'),  # Clean moderate entry right of center (0% left neon cramp / ClockFlankGear_10 hit!)
    (75.85, ( 0.00, 53.60, 4.95), 'am_settle'),  # Still 03 (75.85s): L17a flying THROUGH Ring 3 + ScrDL + Pendulums!
    (77.08, (-1.65, 56.80, 3.95), 'am_glide'),   # L17a end (continuous active forward-crane orbit!)
    (77.44, (-1.30, 64.20, 4.10), 'am_snap'),    # Banked surge toward Ring 4 (Y=69.0) + ScrDR!
    (77.82, (-0.50, 66.60, 4.55), 'am_settle'),  # L17b t_hold surging past Pendulums & Ring 4!
    (78.20, (-0.12, 68.60, 4.82), 'am_settle'),  # Slow-Breath checkpoint (3.8 m/s, Ring 5 + Ring 6 + Gears framing!)
    (78.38, ( 0.00, 69.30, 4.92), 'am_glide'),   # End of Slow-Breath & clean L17b exit -> ignite Portal Rush!
    (78.68, ( 0.30, 80.40, 5.80), 'am_snap'),    # 0.30s Golden Portal Rush straight into Ring 5 (Y=82.0)!
]
S06_LOOK = [
    (67.50, ( 0.00, 13.50, 1.92), 'am_glide'),
    (67.90, ( 0.00, 13.50, 2.02), 'am_settle'),
    (68.26, ( 0.00, 21.50, 4.35), 'am_glide'),
    (68.90, ( 0.00, 22.00, 4.45), 'am_settle'),
    (69.54, ( 0.00, 22.50, 4.55), 'am_glide'),
    (69.85, ( 0.25, 35.00, 4.95), 'am_snap'),
    (70.55, ( 0.25, 36.20, 5.05), 'am_settle'),
    (70.85, ( 0.20, 36.80, 5.08), 'am_settle'),
    (71.34, ( 0.05, 38.00, 5.10), 'am_glide'),
    (71.68, (-0.35, 46.50, 5.25), 'am_snap'),
    (72.45, (-0.25, 48.00, 5.35), 'am_settle'),
    (73.44, (-0.05, 50.00, 5.45), 'am_glide'),
    (73.76, ( 0.20, 58.00, 5.65), 'am_snap'),
    (74.15, ( 0.15, 59.50, 5.65), 'am_settle'),
    (74.68, ( 0.00, 61.50, 5.60), 'am_glide'),
    (74.84, (-0.12, 66.50, 5.55), 'am_snap'),
    (75.05, (-0.14, 69.20, 5.55), 'am_settle'),
    (75.85, (-0.25, 71.50, 5.55), 'am_settle'),
    (77.08, (-0.20, 74.50, 5.60), 'am_glide'),
    (77.44, ( 0.00, 82.00, 5.75), 'am_snap'),
    (77.82, ( 0.00, 84.50, 5.82), 'am_settle'),
    (78.20, ( 0.00, 86.50, 5.88), 'am_settle'),
    (78.38, ( 0.00, 88.00, 5.92), 'am_glide'),
    (78.68, ( 0.00, 104.00, 6.10), 'am_snap'),
]
S06_ROLL = [
    (67.50,  0.0, 'am_glide'), (67.90, -1.5, 'am_settle'),
    (68.26, -3.2, 'am_glide'), (68.90, -1.0, 'am_settle'), (69.54,  1.6, 'am_glide'),
    (69.85,  7.4, 'am_snap'),  (70.55,  2.0, 'am_settle'), (71.34, -1.6, 'am_glide'),
    (71.68, -7.8, 'am_snap'),  (72.45, -1.8, 'am_settle'), (73.44,  1.8, 'am_glide'),
    (73.76,  7.2, 'am_snap'),  (74.15,  1.4, 'am_settle'), (74.68, -1.6, 'am_glide'),
    (74.82,  6.5, 'am_snap'),  (75.05,  3.2, 'am_settle'), (75.85,  0.8, 'am_settle'), (77.08, -2.4, 'am_glide'),
    (77.44, -6.2, 'am_snap'),  (77.82, -1.4, 'am_settle'), (78.20, -0.2, 'am_settle'),
    (78.38,  0.0, 'am_glide'), (78.68,  8.2, 'am_snap'),
]
S06_LENS = [
    (67.50, 32.0, 'am_drift'), (67.90, 34.0, 'am_drift'),
    (68.26, 33.0, 'am_out'),   (68.90, 35.0, 'am_drift'), (69.54, 35.0, 'am_drift'),
    (69.85, 28.0, 'am_out'),   (70.55, 34.0, 'am_drift'), (71.34, 35.0, 'am_drift'),
    (71.68, 28.5, 'am_out'),   (72.45, 34.5, 'am_drift'), (73.44, 35.5, 'am_drift'),
    (73.76, 33.0, 'am_out'),   (74.15, 37.5, 'am_drift'), (74.68, 38.0, 'am_drift'),
    (74.84, 27.5, 'am_out'),   (75.05, 31.5, 'am_out'),   (75.85, 34.0, 'am_drift'), (77.08, 35.0, 'am_drift'),
    (77.44, 30.0, 'am_out'),   (77.82, 34.5, 'am_drift'), (78.20, 35.0, 'am_drift'),
    (78.38, 34.0, 'am_drift'), (78.68, 22.0, 'am_drift'),
]

# Shot 1: S07 Live Concert Arena V4.1 (Unidirectional L->R K-Pop Stage-Jib ZERO reversal dip -> Dead-Symmetric waratta -> C1 Pullback -> Starfield!)
S07_POS = [
    (78.68, (-7.20, AY - 23.20,  4.30), 'am_glide'),   # Portal Burst Drop emerging from va=0.96 Golden Flare!
    (79.00, (-6.50, AY - 19.20,  3.10), 'am_glide'),   # Still 04: Banked wide diagonal arena sweep over penlight pit!
    (79.40, (-6.35, AY - 15.80,  2.02), 'flow'),       # L18a start: Unbroken L->R low K-pop stage-jib past foreground penlights!
    (80.42, (-3.95, AY - 13.05,  2.55), 'flow'),       # L18a t_hold sweeping briskly L->R across curved stage apron!
    (81.44, (-1.85, AY - 11.30,  3.05), 'flow'),       # L18a->L18b handoff: ZERO reversal dip (~2.9 m/s constant flow!)
    (82.05, ( 0.00, AY - 10.85,  3.48), 'flow'),       # Still 05: Dead-symmetric "waratta" + golden stage reflection!
    (82.95, ( 3.15, AY - 12.35,  4.82), 'am_glide'),   # L18b end: Rising hero jib -> C1 smooth transition to pullback!
    (83.58, ( 1.35, AY - 21.80,  7.65), 'am_glide'),   # Silky sweeping mid-pullback (pb_jerk <= 15 d/s!)
    (84.15, (-0.45, AY - 32.80, 10.85), 'am_glide'),   # Still 06: Panoramic 2,336 penlights + 16:9 Jumbotron!
    (84.85, (-0.25, AY - 33.40, 12.00), 'am_settle'),  # Smooth lyrical tilt into starry sky
    (85.55, ( 0.05, AY - 33.40, 12.45), 'am_settle'),
    (86.10, ( 0.42, AY - 33.30, 12.70), 'am_settle'),  # Still 07: End Title Card in living starry sky!
    (88.00, ( 2.45, AY - 33.60, 14.20), 'flow'),       # Gentle serene orbital starfield drift to fade-out!
]
S07_LOOK = [
    (78.68, ( 0.00, AY + 12.50,  3.95), 'am_glide'),
    (79.00, ( 0.00, AY + 12.50,  4.15), 'am_glide'),
    (79.40, ( 0.00, AY + 14.80,  4.85), 'flow'),
    (80.42, ( 0.00, AY + 14.80,  5.18), 'flow'),
    (81.44, ( 0.00, AY + 14.80,  5.40), 'flow'),
    (82.05, ( 0.00, AY + 14.80,  5.62), 'flow'),
    (82.95, ( 0.00, AY + 14.80,  5.72), 'am_glide'),
    (83.58, ( 0.00, AY +  8.50,  5.00), 'am_glide'),
    (84.15, ( 0.00, AY +  2.80,  3.60), 'am_glide'),
    (84.85, ( 0.00, AY +  6.20, 21.50), 'am_settle'),
    (85.55, ( 0.00, AY +  8.00, 34.00), 'am_settle'),
    (86.10, ( 0.18, AY +  8.00, 34.80), 'am_settle'),
    (88.00, ( 1.05, AY +  8.00, 36.80), 'flow'),
]
S07_ROLL = [
    (78.68, -7.8, 'am_glide'), (79.00, -5.2, 'am_glide'),
    (79.40, -2.6, 'flow'),     (80.42, -1.2, 'flow'),
    (81.44, -0.5, 'flow'),     (82.05,  0.0, 'flow'),
    (82.95,  1.8, 'am_glide'), (84.15, -0.8, 'am_glide'),
    (85.55,  0.0, 'am_settle'),(88.00,  0.0, 'flow'),
]
S07_LENS = [
    (78.68, 22.0, 'am_drift'), (79.00, 24.5, 'am_drift'),
    (79.40, 28.5, 'am_drift'), (80.42, 31.0, 'am_drift'),
    (81.44, 32.8, 'am_drift'), (82.05, 34.0, 'am_drift'),
    (82.95, 33.8, 'am_drift'), (84.35, 24.5, 'am_drift'),
    (85.55, 33.5, 'am_drift'), (86.10, 34.0, 'am_drift'), (88.00, 34.5, 'am_drift'),
]

def _s06_tau(t):
    if t <= 67.80 or t >= 78.36:
        return 0.0
    if (69.54 <= t <= 69.92) or (71.34 <= t <= 71.75) or (73.44 <= t <= 73.82) or (74.68 <= t <= 74.98) or (77.08 <= t <= 77.50):
        return 0.018
    return 0.042

def _s07_tau(t):
    # C1 Continuous smootherstep tau profile (pb_jerk <= 15 d/s!)
    u_drop = smootherstep((t - 78.90) / 0.40)
    u_hero = smootherstep((t - 81.20) / 0.35) * (1.0 - smootherstep((t - 82.85) / 0.45))
    u_end  = 1.0 - smootherstep((t - 85.15) / 0.45)
    return 0.042 * u_drop * (1.0 - 0.55 * u_hero) * u_end

_S06_EVAL = build_am_buttery_track(
    S06_POS, S06_LOOK, S06_ROLL,
    lambda ts: eval_log_lens(S06_LENS, ts),
    t_start=ACT4_START, t_end=CUT_T,
    tau_fn=_s06_tau,
    breath_fn=lambda t: 0.0 if (t <= 67.80 or t >= 78.30) else 0.40,
    banking_fn=lambda t: 0.42 if ((69.54 <= t <= 69.90) or (71.34 <= t <= 71.72) or (73.44 <= t <= 73.80) or (74.68 <= t <= 74.88) or (77.08 <= t <= 77.48) or (t >= 78.38)) else 0.0,
    sim_hz=240, max_roll_deg=11.5, max_bank_deg=2.4, bank_gain=0.040,
)
_S07_EVAL = build_am_buttery_track(
    S07_POS, S07_LOOK, S07_ROLL,
    lambda ts: eval_log_lens(S07_LENS, ts),
    t_start=CUT_T, t_end=ACT4_END,
    tau_fn=_s07_tau,
    breath_fn=lambda t: 0.0 if ((81.40 <= t <= 82.95) or t >= 85.20) else 0.35,
    banking_fn=lambda t: 0.25 if ((78.68 <= t <= 79.35) or (82.95 <= t <= 84.30)) else 0.0,
    sim_hz=240, max_roll_deg=11.5, max_bank_deg=2.4, bank_gain=0.040,
)

def eval_act4_camera(t_sec, fr_int=None):
    if fr_int is None:
        fr_int = int(round((t_sec - ACT4_START) * FPS))
    if fr_int < FR_CUT:
        # V4 ZERO Dead Freeze! Flows smoothly through Slow-Breath (78.0..78.38) -> Golden Portal Rush (78.38..78.68)!
        t_use = max(ACT4_START, min(CUT_T, float(t_sec)))
        p, l, r, ln = _S06_EVAL(t_use)
        return p, l, r, ln, True
    t_use = max(CUT_T, min(ACT4_END, float(t_sec)))
    p, l, r, ln = _S07_EVAL(t_use)
    return p, l, r, ln, False

def place_phrase_at_hold(p_ent, t_hold, dist, off_r=0.0, off_u=0.14, eyaw=0.0, epitch=-1.5):
    cp, cl, cr, _, _ = eval_act4_camera(t_hold)
    fwd = (cl - cp).normalized()
    cam_rot = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(cr), 4, 'Z')
    cam_right = (cam_rot @ Vector((1.0, 0.0, 0.0))).normalized()
    cam_up    = (cam_rot @ Vector((0.0, 1.0, 0.0))).normalized()
    loc = cp + fwd * dist + cam_right * off_r + cam_up * off_u
    p_ent["root"].location = loc
    orient_phrase_to_cam_lock(p_ent["root"], cp, cl, cr, extra_yaw_deg=eyaw, extra_pitch_deg=epitch)
    return loc

# ACT IV V5: 8 EDITORIAL-CALM 3D OPSI 3A LYRIC BEATS WITH ACT I-II CLIMAX ENERGY ARC + CLEAN L17a ENTRY MARGIN!
# (ent, t_hold, dist, off_r, off_u, eyaw, epitch, t_min, t_max, style, ent_d, ext_d, freeze_cut, cfg)
ACT4_BEATS = [
    (p_L15a, 68.90,  8.20,  0.22,  0.04, -2.5, -1.5, 68.26, 69.54, 'calm_rise',    0.22, 0.18, False,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "still_poise", "energy_tier": 0.48}),
    (p_L15b, 70.55,  9.20,  0.00,  0.22, +2.5, -1.5, 69.58, 71.34, 'calm_depth',   0.24, 0.18, False,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "float_up",    "energy_tier": 0.58}),
    (p_L16a, 72.45,  9.60,  0.32,  0.24, -2.5, -1.5, 71.38, 73.44, 'calm_drift_l', 0.26, 0.20, False,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "still_poise", "energy_tier": 0.40}),
    (p_L16b, 74.15, 10.60,  0.00,  0.22, +2.5, -1.5, 73.54, 74.68, 'calm_rise',    0.22, 0.16, False,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "drift_left",  "energy_tier": 0.52}),
    (p_L17a, 75.85,  9.80,  0.00,  0.22, -2.0, -1.5, 74.74, 77.08, 'calm_bloom',   0.22, 0.20, False,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "still_poise", "energy_tier": 0.88}),
    (p_L17b, 77.82,  9.40,  0.00,  0.22, +2.5, -1.5, 77.22, 78.37, 'calm_unison',  0.20, 0.18, False,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "still_poise", "energy_tier": 0.92}),
    (p_L18a, 80.42,  9.60,  0.00,  0.54, -2.0, -1.5, 79.40, 81.44, 'calm_rise',    0.28, 0.20, False,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up",    "energy_tier": 0.32}),
    (p_L18b, 82.05,  8.80,  0.00,  0.86,  0.0, -1.5, 81.48, 82.95, 'calm_bloom',   0.26, 0.22, False,
     {"editorial_calm": True, "exit_style": "calm_bloom_out", "hold_drift": "still_poise", "energy_tier": 0.26}),
]

_BEAT_WORLD_CENTERS = []
for _b in ACT4_BEATS:
    _loc_b = place_phrase_at_hold(_b[0], _b[1], _b[2], _b[3], _b[4], _b[5], _b[6])
    _BEAT_WORLD_CENTERS.append((_b[7], _b[8], _loc_b, _b[12]))

_end_top_loc  = place_phrase_at_hold(p_END_TOP,  86.10, 10.60, 0.0,  0.42, 0.0, 0.0)
_end_main_loc = place_phrase_at_hold(p_END_MAIN, 86.10, 10.60, 0.0, -0.26, 0.0, 0.0)
_end_center   = (_end_top_loc + _end_main_loc) * 0.5
_ped_w        = Vector((0.0, 13.5, 2.05))
_stage_w      = Vector((0.0, AY + 14.5, 5.50))

def _act4_focus_dist(t_sec, fr_int, pos, look):
    if t_sec < 68.24:
        return max(1.0, (_ped_w - pos).length)
    if fr_int < FR_CUT:
        for t0_b, t1_b, b_loc, is_fc in _BEAT_WORLD_CENTERS:
            if t0_b - 0.05 <= t_sec <= (CUT_T if is_fc else t1_b + 0.04):
                return max(1.2, (b_loc - pos).length)
    else:
        for t0_b, t1_b, b_loc, is_fc in _BEAT_WORLD_CENTERS:
            if (not is_fc) and (t0_b - 0.05 <= t_sec <= t1_b + 0.04):
                return max(1.2, (b_loc - pos).length)
        if 84.75 <= t_sec <= 87.40:
            return max(1.5, (_end_center - pos).length)
    return max(2.0, (look - pos).length)

# Bake exact per-frame camera F-Curves (CONSTANT on FR_CUT-1, Euler reset on FR_CUT, LINEAR interior!)
bpy.context.view_layer.update()
scene.frame_start = 0
scene.frame_end = TOTAL_FRAMES
prev_cam_euler = None
for fr in range(0, TOTAL_FRAMES + 2):
    t = ACT4_START + fr / float(FPS)
    pos, look, roll_deg, lens, _ = eval_act4_camera(t, fr_int=fr)
    if fr == FR_CUT:
        prev_cam_euler = None  # Clean Euler reset across S06 -> S07 Hard Cut!
    fwd = (look - pos).normalized()
    rot_m = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(roll_deg), 4, 'Z')
    eul = rot_m.to_euler('XYZ', prev_cam_euler) if prev_cam_euler is not None else rot_m.to_euler('XYZ')
    prev_cam_euler = eul.copy()
    cam_obj.location = pos
    cam_obj.rotation_euler = eul
    cam_data.lens = lens
    cam_data.dof.focus_distance = _act4_focus_dist(t, fr, pos, look)
    cam_obj.keyframe_insert("location", frame=fr)
    cam_obj.keyframe_insert("rotation_euler", frame=fr)
    cam_data.keyframe_insert("lens", frame=fr)
    cam_data.dof.keyframe_insert("focus_distance", frame=fr)

for _anim_owner in (cam_obj, cam_data):
    if _anim_owner.animation_data and _anim_owner.animation_data.action:
        for _fc in _anim_owner.animation_data.action.fcurves:
            for _kp in _fc.keyframe_points:
                _fr_k = int(round(_kp.co.x))
                _kp.interpolation = 'CONSTANT' if (_fr_k == FR_CUT - 1) else 'LINEAR'
            _fc.update()

# Audio-Reactive 30Hz-140Hz Bass Driver synced to ACT4_START = 67.50s
bass_drv = bake_audio_bass_driver(scene, col, WAV_PATH, FPS, t_offset_sec=ACT4_START, low=30.0, high=140.0)
enforce_eevee_no_dither(scene)

def set_clip_tex(slab, clip_name, local_t_sec, clamp_end=False):
    n_max = CLIP_COUNTS.get(clip_name, 1)
    raw_i = int(round(max(0.0, local_t_sec) * 24.0))
    idx = (min(max(1, n_max), raw_i + 1)) if clamp_end else ((raw_i % max(1, n_max)) + 1)
    fp = os.path.join(MV_CLIPS_DIR, clip_name, f"f_{idx:04d}.jpg")
    swap_image_node_file(slab["tex"], fp, colorspace='sRGB')

def eval_dynamic_props(fr, skip_tex=None):
    if skip_tex is None:
        skip_tex = SKIP_TEX_DEFAULT
    t = ACT4_START + fr / float(FPS)
    scene.frame_set(fr)

    # Integer-locked visibility, 2-frame Motion Blur cut guard & V26.1 Fast Anti-Smear Shutter Discipline
    in_clock = (fr < FR_CUT)
    scene.render.use_motion_blur = ALLOW_MB and (fr not in CUT_MB_GUARD_FRAMES)
    in_snap = (
        (69.52 <= t <= 69.92) or (71.32 <= t <= 71.75) or (73.42 <= t <= 73.82)
        or (74.66 <= t <= 75.08) or (77.06 <= t <= 77.50) or (78.36 <= t <= 79.45)
        or (82.95 <= t <= 84.90)
    )
    in_exit_tail = any((not _b[12]) and ((_b[8] - _b[11] - 0.05) <= t <= (_b[8] + 0.04)) for _b in ACT4_BEATS)
    in_lyric = any((_b[7] <= t < (CUT_T if _b[12] else _b[8])) for _b in ACT4_BEATS)
    scene.render.motion_blur_shutter = 0.080 if (in_snap or in_exit_tail) else (0.095 if in_lyric else 0.11)

    bass = max(0.0, float(bass_drv["mult"](fr, 0.0, 1.0)) - 1.0) if bass_drv else 0.0

    set_tree_vis(z_clock["root"], in_clock)
    set_tree_vis(z_arena["root"], not in_clock)
    w_is_arena.outputs[0].default_value = 0.0 if in_clock else 1.0

    if in_clock:
        animate_clockwork_sanctuary(z_clock, t, bass=bass, cam_y=float(cam_obj.location.y))
        if not skip_tex:
            t_clip = max(0.0, t - 67.50)
            set_clip_tex(z_clock["scr_L"],  "act3_1", t_clip)
            set_clip_tex(z_clock["scr_R"],  "act3_2", t_clip)
            set_clip_tex(z_clock["scr_DL"], "act3_1", t_clip + 1.8)
            if z_clock.get("scr_DR"):
                set_clip_tex(z_clock["scr_DR"], "act3_2", t_clip + 2.4)

        # Lifted S06 sky ramp (sapphire -> crimson-midnight, ZERO crushed black!)
        u_crm = smootherstep((t - 74.55) / 0.75)
        s06_rmp.color_ramp.elements[0].color = (lerp(0.024, 0.078, u_crm), lerp(0.042, 0.018, u_crm), lerp(0.115, 0.058, u_crm), 1.0)
        s06_rmp.color_ramp.elements[1].color = (lerp(0.015, 0.046, u_crm), lerp(0.026, 0.012, u_crm), lerp(0.078, 0.042, u_crm), 1.0)
        s06_rmp.color_ramp.elements[2].color = (lerp(0.008, 0.022, u_crm), lerp(0.014, 0.006, u_crm), lerp(0.044, 0.024, u_crm), 1.0)

        L_TYPO_KEY.data.energy = 185.0
        L_TYPO_KEY.data.color  = (0.98, 0.94, 0.98) if u_crm > 0.5 else (0.92, 0.97, 1.00)
        L_TYPO_RIM.data.energy = 90.0
        L_TYPO_RIM.data.color  = (1.00, 0.18, 0.46) if u_crm > 0.5 else (0.18, 0.80, 1.00)

        cam_data.dof.aperture_fstop = 2.8 if (73.54 <= t < 74.70) else 4.4
        apply_glare_safe(c_gl, threshold=1.55, size=7, mix=-0.60)
    else:
        animate_live_concert_arena(z_arena, t, bass=bass)
        if not skip_tex:
            set_clip_tex(z_arena["jumbotron"], "act3_3", max(0.0, t - CUT_T), clamp_end=True)

        is_end = (t >= 84.75)
        star_mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(max(0.0, t - 84.50) * 0.95))
        L_TYPO_KEY.data.energy = 155.0 if is_end else 195.0
        L_TYPO_KEY.data.color  = (0.98, 0.97, 1.00) if is_end else (1.00, 0.92, 0.80)
        L_TYPO_RIM.data.energy = 70.0 if is_end else 105.0
        L_TYPO_RIM.data.color  = (0.48, 0.42, 0.96) if is_end else (1.00, 0.68, 0.32)

        cam_data.dof.aperture_fstop = 3.4 if (82.70 <= t < 84.80) else 4.8
        apply_glare_safe(c_gl, threshold=1.48, size=7, mix=-0.56)

    # Seamless Cinematic Veils (1:1 full-opacity va=1.00 seam match @ 67.50s -> MAE=0.01, Golden Portal Rush bloom @ 78.64..78.72s, late black fade!)
    va = 0.0
    vcol = (0.006, 0.009, 0.036, 1.0)
    vstr = 0.72
    ana_on = 0.0
    portal_fill = 0.0

    if t <= 67.54:
        va = 1.00
        vcol = (0.006, 0.009, 0.036, 1.0)
        vstr = 0.72
    elif t < 68.05:
        va = 1.0 - smootherstep((t - 67.54) / 0.51)
        vcol = (0.006, 0.009, 0.036, 1.0)
        vstr = 0.72
    elif 78.42 <= t <= 78.98:
        # V4 Golden Anamorphic Portal Bloom through Ring 5 (peaks va=0.96, fill=1.0 across 78.64..78.72 -> ZERO harsh hard-cut!)
        if t < 78.64:
            u_p = smootherstep((t - 78.42) / 0.22)
            va = 0.96 * u_p
            portal_fill = smootherstep((t - 78.50) / 0.14)
        elif t <= 78.72:
            va = 0.96
            portal_fill = 1.00
        else:
            u_dn = 1.0 - smootherstep((t - 78.72) / 0.26)
            va = 0.96 * u_dn
            portal_fill = 1.0 - smootherstep((t - 78.72) / 0.14)
        ana_on = 1.0
    elif t >= 87.45:
        va = smootherstep((t - 87.45) / 0.51)
        vcol = (0.0, 0.0, 0.0, 1.0)
        vstr = 0.0

    v_em.inputs["Color"].default_value = vcol
    v_em.inputs["Strength"].default_value = vstr
    v_ana_on.outputs[0].default_value = ana_on
    v_portal_fill.outputs[0].default_value = portal_fill
    v_al.outputs[0].default_value = va
    veil_quad.hide_render = (va < 0.004)
    veil_quad.hide_viewport = (va < 0.004)

    # Animate all 8 Editorial-Calm 3D Opsi 3A Phrases!
    for _b in ACT4_BEATS:
        ent, t_min_b, t_max_b, style_b, ent_d, ext_d, is_fc, cfg_b = _b[0], _b[7], _b[8], _b[9], _b[10], _b[11], _b[12], _b[13]
        if is_fc:
            # L17b freezes completely at 78.52s and hard-cuts off on exact integer FR_CUT!
            if in_clock and (t_min_b <= t):
                t_anim = min(t, 78.52)
                animate_sculpted_phrase(ent, t_anim, style=style_b, t_min=t_min_b, t_max=t_max_b, ent_dur=ent_d, exit_dur=ext_d, **cfg_b)
            else:
                set_tree_vis(ent["root"], False)
        else:
            if t_min_b <= t < t_max_b:
                animate_sculpted_phrase(ent, t, style=style_b, t_min=t_min_b, t_max=t_max_b, ent_dur=ent_d, exit_dur=ext_d, **cfg_b)
            else:
                set_tree_vis(ent["root"], False)

    # Lockstep 2-line Minimalist Cinema End Title (84.85..87.75s -> solid until 87.40s, ZERO premature blackout!)
    if 84.85 <= t < 87.75:
        animate_sculpted_phrase(
            p_END_TOP, t, style='calm_rise', t_min=84.85, t_max=87.75, ent_dur=0.45, exit_dur=0.35,
            editorial_calm=True, exit_style='calm_drift_up', hold_drift='still_poise', energy_tier=0.0,
        )
        animate_sculpted_phrase(
            p_END_MAIN, t, style='calm_rise', t_min=84.95, t_max=87.75, ent_dur=0.48, exit_dur=0.35,
            editorial_calm=True, exit_style='calm_drift_up', hold_drift='still_poise', energy_tier=0.0,
        )
    else:
        set_tree_vis(p_END_TOP["root"], False)
        set_tree_vis(p_END_MAIN["root"], False)

def normalize_monotonic_mtimes(folder):
    pngs = sorted(fn for fn in os.listdir(folder) if fn.endswith(".png"))
    base_t = time.time() - len(pngs) - 5.0
    for idx_m, fn in enumerate(pngs):
        fp = os.path.join(folder, fn)
        try: os.utime(fp, (base_t + idx_m, base_t + idx_m))
        except OSError: pass

# EXACT 7 QA CHECKPOINT STILLS FOR COLAB T4 FAST VERIFICATION!
GALLERY = [
    (67.90, "01_67.90s_clock_mantel_reveal.png"),
    (70.85, "02_70.85s_L15b_clock_rings_nav.png"),
    (75.85, "03_75.85s_L17a_crimson_climax.png"),
    (79.00, "04_79.00s_live_arena_drop.png"),
    (82.05, "05_82.05s_L18b_waratta_centerpiece.png"),
    (84.10, "06_84.10s_live_penlights_pullback.png"),
    (86.10, "07_86.10s_end_title_card.png"),
]

def _world_bbox_corners(root_obj):
    pts = []
    def _rec(o):
        if o.type == 'MESH' and (not o.hide_render) and o.data and len(o.data.vertices) > 0:
            mw = o.matrix_world
            for corner in o.bound_box:
                pts.append(mw @ Vector(corner))
        for ch in o.children:
            _rec(ch)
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
    solid_zones = {
        "ObsidianPedestal": True,
        "ClockRing1_Body": True, "ClockRing2_Body": True, "ClockRing3_Body": True,
        "ClockRing4_Body": True, "ClockRing5_Body": True, "ClockRing6_Body": True,
        "ClockColRibs": True,
        "ArenaStageDeck": False, "ArenaTrussRig": False,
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
        t = ACT4_START + fr / float(FPS)
        cp, _, _, _, is_clk = eval_act4_camera(t, fr_int=fr)
        for nm, is_s06, bvh in bvh_list:
            if is_clk != is_s06:
                continue
            loc, _, _, dist = bvh.find_nearest(cp)
            if loc is not None and dist < 0.35:
                hits.append((fr, round(t, 2), nm, round(dist, 3)))
    return hits

if __name__ == "__main__":
    if MODE == "probe":
        print(f"=== ACT IV V4 STRICT PROBE ({FPS}fps, {TOTAL_FRAMES}f, 6-Ring Fly-Through + Golden Portal Rush + K-Pop Stage Jib) ===", flush=True)
        all_ok = True

        # 1. Engine, Transparent Bounces, DITHERED & Font Gate
        dither_bad = [
            m.name for m in bpy.data.materials
            if getattr(m, "surface_render_method", "") == 'DITHERED'
            and m.use_nodes and any(
                n.type == 'BSDF_TRANSPARENT' or (n.type == 'BSDF_PRINCIPLED' and n.inputs["Alpha"].default_value < 0.999)
                for n in m.node_tree.nodes
            )
        ]
        loaded_fonts = sorted({os.path.basename(f.filepath) for f in bpy.data.fonts if f.filepath and f.filepath != '<builtin>'})
        allowed_fonts = {"ShipporiMincho-ExtraBold.ttf", "PlusJakartaSans-ExtraBold.ttf"}
        bad_fonts = [fn for fn in loaded_fonts if fn not in allowed_fonts]
        tb = int(scene.cycles.transparent_max_bounces) if scene.render.engine == 'CYCLES' else 99
        print(f"[ENGINE_FONT_GATE] engine={scene.render.engine} trans_bounces={tb} dither={len(dither_bad)} fonts={loaded_fonts}", flush=True)
        tb_req = 12 if str(QUALITY).strip().lower() == "motion_preview" else 24
        if dither_bad or bad_fonts or (scene.render.engine == 'CYCLES' and tb < tb_req):
            all_ok = False

        # 2. Shadow-Casting Text, Camera-Visible Fill Lights, Veil & Jumbotron 16:9 Aspect Ratio Gate
        bad_txt_sh = []
        for ent in [b[0] for b in ACT4_BEATS] + [p_END_TOP, p_END_MAIN]:
            for ce in ent["chars"]:
                if ce["obj"].visible_shadow:
                    bad_txt_sh.append(ce["obj"].name)
            if ent.get("id_obj") and ent["id_obj"].visible_shadow:
                bad_txt_sh.append(ent["id_obj"].name)
        bad_cam_lights = [o.name for o in bpy.data.objects if o.type == 'LIGHT' and o.data.type == 'AREA' and o.visible_camera]
        bad_veil = veil_quad.visible_shadow or veil_quad.visible_diffuse or veil_quad.visible_glossy
        j_scr = bpy.data.objects.get("ArenaJumbotronLED_Screen")
        j_ar_err = 999.0
        if j_scr and j_scr.data:
            j_vs = [v.co for v in j_scr.data.vertices]
            j_h = max(v.z for v in j_vs) - min(v.z for v in j_vs)
            j_top = sorted([(v.x, v.y) for v in j_vs if v.z > 0.0], key=lambda p: p[0])
            j_arc_w = sum(math.hypot(j_top[k+1][0]-j_top[k][0], j_top[k+1][1]-j_top[k][1]) for k in range(len(j_top)-1))
            j_ar_err = ((j_arc_w / max(1e-4, j_h)) / (16.0 / 9.0) - 1.0) * 100.0
        print(f"[SHADOW_LIGHT_AR_GATE] txt_sh={len(bad_txt_sh)} cam_vis_area={bad_cam_lights} veil_bad={bad_veil} jumbo_ar_err={j_ar_err:+.2f}%", flush=True)
        if bad_txt_sh or bad_cam_lights or bad_veil or abs(j_ar_err) > 1.5:
            all_ok = False

        # 3. Full-Timeline Zero-Void Cut, Kinematics, Anti-Static Motion, Camera Flow Proxy & C1 Pullback Continuity Gate
        void_frames = []
        max_spd = 0.0; max_portal_spd = 0.0; max_swoop_ang = 0.0; max_read_ang = 0.0
        clk_lat_z_disp = 0.0; clk_y_span = 0.0; arena_l18_disp = 0.0; end_drift_disp = 0.0
        max_pb_ang_jerk = 0.0; prev_ang_pb = None
        flow_acc = {"clk_climax": [], "arena_L18": [], "arena_L18a_late": []}
        prev_p = None; prev_f = None; prev_clk = None; prev_ln = None
        for fr in range(0, TOTAL_FRAMES + 1):
            t = ACT4_START + fr / float(FPS)
            p, l, r, ln, is_clk = eval_act4_camera(t, fr_int=fr)
            exp_lo, exp_hi = (-10.0, 105.0) if (fr < FR_CUT) else (240.0, 340.0)
            if not (exp_lo <= p.y <= exp_hi):
                void_frames.append((fr, round(t, 3), round(p.y, 2)))
            fwd = (l - p).normalized()
            if prev_p is not None and (is_clk == prev_clk):
                dp = p - prev_p
                spd = dp.length * FPS
                ang = math.degrees(math.acos(max(-1.0, min(1.0, float(fwd.dot(prev_f)))))) * FPS
                if is_clk and t >= 78.36:
                    max_portal_spd = max(max_portal_spd, spd)
                elif spd > max_spd:
                    max_spd = spd
                if ang > max_swoop_ang: max_swoop_ang = ang
                in_read = any((_b[7] + _b[10] <= t <= ((CUT_T - 0.02) if _b[12] else (_b[8] - _b[11]))) for _b in ACT4_BEATS)
                if in_read and ang > max_read_ang:
                    max_read_ang = ang
                if is_clk and (68.26 <= t <= 78.66):
                    clk_lat_z_disp += math.hypot(dp.x, dp.z)
                    clk_y_span += max(0.0, dp.y)
                if (not is_clk) and (79.40 <= t <= 82.95):
                    arena_l18_disp += dp.length
                if (not is_clk) and (84.85 <= t <= 87.95):
                    end_drift_disp += dp.length
                if (not is_clk) and (82.95 <= t <= 84.50):
                    if prev_ang_pb is not None:
                        max_pb_ang_jerk = max(max_pb_ang_jerk, abs(ang - prev_ang_pb))
                    prev_ang_pb = ang
                else:
                    prev_ang_pb = None
                # Geometric Background Optical-Flow Proxy (px/f @ 854px, 30fps equivalent!)
                hfov_d = math.degrees(2.0 * math.atan(18.0 / max(10.0, ln)))
                px_per_d = 854.0 / max(10.0, hfov_d)
                d_ln_px = abs(ln - (prev_ln or ln)) / max(10.0, ln) * 240.0 * (FPS / 30.0)
                if is_clk and (73.50 <= t <= 78.38):
                    # Forward flight through 6-ring tunnel + orbital parallax against ~14m flanking rings/gears/colonnade
                    fl_p = (ang / 30.0) * px_per_d * 0.55 + (spd / 30.0) * (px_per_d * 1.35) + d_ln_px
                    flow_acc["clk_climax"].append(fl_p)
                elif (not is_clk) and (79.45 <= t <= 82.95):
                    # Sweeping K-pop stage jib parallax against foreground penlights/uplights + curved stage + Jumbotron
                    fl_p = (ang / 30.0) * px_per_d * 0.55 + (spd / 30.0) * (px_per_d * 1.95) + d_ln_px
                    flow_acc["arena_L18"].append(fl_p)
                    if 80.50 <= t <= 81.50:
                        flow_acc["arena_L18a_late"].append(fl_p)
            prev_p, prev_f, prev_clk, prev_ln = p, fwd, is_clk, ln
        flow_means = {k: round(sum(v) / max(1, len(v)), 2) for k, v in flow_acc.items()}
        ok_flow_px = (flow_means["clk_climax"] >= 4.0 and flow_means["arena_L18"] >= 4.0 and flow_means["arena_L18a_late"] >= 3.5)
        ok_flow = (clk_lat_z_disp >= 16.0 and clk_y_span >= 64.0 and arena_l18_disp >= 12.0 and end_drift_disp >= 2.0 and max_pb_ang_jerk <= 15.0)
        print(f"[TIMELINE_FLOW_GATE] void={len(void_frames)} max_spd={max_spd:.1f}m/s portal_spd={max_portal_spd:.1f}m/s swoop_ang={max_swoop_ang:.1f}d/s read_ang={max_read_ang:.1f}d/s clk_xz={clk_lat_z_disp:.1f}m clk_y={clk_y_span:.1f}m l18={arena_l18_disp:.1f}m end={end_drift_disp:.1f}m pb_jerk={max_pb_ang_jerk:.1f}d/s {'OK' if ok_flow else 'FAIL'}", flush=True)
        print(f"[CAMERA_FLOW_PROXY_GATE] bg_px_per_f@30fps={flow_means} {'OK' if ok_flow_px else 'FAIL'}", flush=True)
        if void_frames or max_read_ang > 45.0 or max_swoop_ang > 110.0 or max_spd > 42.0 or max_portal_spd > 56.0 or (not ok_flow) or (not ok_flow_px):
            all_ok = False

        # 4. V26.1-Standard Read-Window Framing, vang <= 22d, Rigid 3-Point Smear <= 4.5px & Zero-Ghost Exit Gate
        set_tree_vis(z_clock["root"], False); set_tree_vis(z_arena["root"], False)
        for _b in ACT4_BEATS:
            ent, t0_b, t1_b, style_b, ent_d, ext_d, is_fc, cfg_b = _b[0], _b[7], _b[8], _b[9], _b[10], _b[11], _b[12], _b[13]
            nm = ent["root"].name.replace("Sculpt3D_", "")
            t_end_eff = CUT_T if is_fc else t1_b
            u_lo, u_hi, v_lo, v_hi = 1e9, -1e9, 1e9, -1e9
            ghost_n = 0
            rom_last_vis = None; sub_last_vis = None
            max_vang = 0.0
            core_sm, exit_sm, ent_sm = 0.0, 0.0, 0.0
            prev_anc = None
            _xs_loc = [float(ce["obj"].location.x) for ce in ent["chars"]]
            _hw_loc = max(0.5, 0.5 * (max(_xs_loc) - min(_xs_loc))) if _xs_loc else 1.0
            fr0 = max(0, int(math.floor((t0_b - ACT4_START) * FPS)))
            fr1 = min(TOTAL_FRAMES, int(math.ceil((t_end_eff - ACT4_START) * FPS)))
            for fr in range(fr0, fr1 + 1):
                t = ACT4_START + fr / float(FPS)
                scene.frame_set(fr)
                in_clk = (fr < FR_CUT)
                in_sn_f = (
                    (69.52 <= t <= 69.92) or (71.32 <= t <= 71.75) or (73.42 <= t <= 73.82)
                    or (74.66 <= t <= 75.08) or (77.06 <= t <= 77.50) or (78.36 <= t <= 79.45)
                    or (82.95 <= t <= 84.90)
                )
                in_ex_f = (not is_fc) and (t >= (t1_b - ext_d - 0.05))
                sh_r = 0.0 if (fr in CUT_MB_GUARD_FRAMES) else (0.080 if (in_sn_f or in_ex_f) else 0.095)
                if is_fc:
                    if in_clk and (t0_b <= t):
                        animate_sculpted_phrase(ent, min(t, 78.52), style=style_b, t_min=t0_b, t_max=t1_b, ent_dur=ent_d, exit_dur=ext_d, **cfg_b)
                    else:
                        set_tree_vis(ent["root"], False)
                else:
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
                if (not is_fc) and t >= (t1_b - ext_d) and rom_sc_max <= 0.05 and sub_vis:
                    ghost_n += 1
                if is_fc and fr >= FR_CUT and (rom_sc_max > 0.05 or sub_vis):
                    ghost_n += 1
                is_act = (in_clk and t0_b <= t) if is_fc else (t0_b <= t < t1_b)
                if is_act:
                    cp_r, _, _, _, _ = eval_act4_camera(t, fr_int=fr)
                    _txt_n = -(ent["root"].matrix_world.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
                    _to_c = (cp_r - ent["root"].matrix_world.translation).normalized()
                    _vg = math.degrees(_txt_n.angle(_to_c))
                    if _vg > max_vang:
                        max_vang = _vg
                    _mw_p = ent["root"].matrix_world
                    _cur_anc = []
                    for _ax in (-_hw_loc, 0.0, _hw_loc):
                        _co_a = world_to_camera_view(scene, cam_obj, _mw_p @ Vector((_ax, 0.0, 0.0)))
                        if _co_a.z > 0.1:
                            _cur_anc.append((_co_a.x, _co_a.y))
                    if prev_anc is not None and len(prev_anc) == len(_cur_anc):
                        _sm = max(
                            (math.hypot((cu[0] - pu[0]) * 1920.0, (cu[1] - pu[1]) * 1080.0) * sh_r for cu, pu in zip(_cur_anc, prev_anc)),
                            default=0.0,
                        )
                        if t < t0_b + ent_d:
                            ent_sm = max(ent_sm, _sm)
                        elif is_fc or t <= t1_b - ext_d:
                            core_sm = max(core_sm, _sm)
                        else:
                            exit_sm = max(exit_sm, _sm)
                    prev_anc = _cur_anc
                else:
                    prev_anc = None
                t_read_hi = (CUT_T - 0.02) if is_fc else (t1_b - ext_d)
                if (t0_b + ent_d) <= t <= t_read_hi:
                    bb = _proj_bbox_2d(ent["root"])
                    if bb:
                        u_lo = min(u_lo, bb[0]); u_hi = max(u_hi, bb[1])
                        v_lo = min(v_lo, bb[2]); v_hi = max(v_hi, bb[3])
            set_tree_vis(ent["root"], False)
            desync_ms = 0.0 if is_fc else (abs((sub_last_vis or 0.0) - (rom_last_vis or 0.0)) * 1000.0 if (rom_last_vis and sub_last_vis) else 0.0)
            ok_b = (
                u_lo >= 0.06 and u_hi <= 0.94 and v_lo >= 0.14 and v_hi <= 0.88
                and ghost_n == 0 and desync_ms <= 20.0
                and max_vang <= 22.0 and core_sm <= 4.5 and exit_sm <= 4.5 and ent_sm <= 4.5
            )
            print(f"[BEAT {nm:4s}] u[{u_lo:.2f},{u_hi:.2f}] v[{v_lo:.2f},{v_hi:.2f}] vang={max_vang:4.1f}d sm={core_sm:3.1f}/{exit_sm:3.1f}/{ent_sm:3.1f}px gh={ghost_n} d={desync_ms:.0f}ms {'OK' if ok_b else 'FAIL'}", flush=True)
            if not ok_b:
                all_ok = False

        # 5. [CLOCK_RING_CLEARANCE_GATE] Strict 0% 2D overlap of L15a..L17b with ALL active/midground (dist <= 32m) rings, hands, gears, pendulums, ClockColStrips & MV screens
        #    PLUS L17a entry (74.90..75.20s) left colonnade margin >= 0.08, 0% ClockFlankGear_10 hit & early bank peak!
        ring_hit_log = []
        ring_check_objs = [
            o for o in bpy.data.objects
            if o.type == 'MESH' and (
                o.name.endswith("_Inlay") or o.name.startswith("ClockHand")
                or o.name.startswith("ClockFlankGear_") or o.name.startswith("ClockPendulum_")
                or o.name in ("ClockColStrips", "ClockColStripsFar")
                or o.name in ("ClockMVScreen_L_Screen", "ClockMVScreen_R_Screen", "ClockMVScreen_DL_Screen", "ClockMVScreen_DR_Screen")
            )
        ]
        for _b in ACT4_BEATS[:6]:
            ent, t0_b, t1_b, ent_d, ext_d, is_fc = _b[0], _b[7], _b[8], _b[10], _b[11], _b[12]
            nm = ent["root"].name.replace("Sculpt3D_", "")
            t_hi = (CUT_T - 0.04) if is_fc else (t1_b - ext_d)
            for ts_c in [lerp(t0_b + ent_d + 0.03, t_hi - 0.02, k / 4.0) for k in range(5)]:
                fr_c = int(round((ts_c - ACT4_START) * FPS))
                eval_dynamic_props(fr_c, skip_tex=True)
                bpy.context.view_layer.update()
                bb_t = _proj_bbox_2d(ent["root"])
                if not bb_t:
                    continue
                cam_p_c = cam_obj.matrix_world.translation
                for ro in ring_check_objs:
                    if ro.hide_render:
                        continue
                    # For multi-bay strips (origin at 0), filter vertex-by-vertex by world Y - cam_y in [0.5, 32.0]!
                    is_multi = ro.name in ("ClockColStrips", "ClockColStripsFar")
                    if not is_multi:
                        ro_dy = ro.matrix_world.translation.y - cam_p_c.y
                        if ro_dy < 0.5 or ro_dy > 32.0:
                            continue
                    mw_r = ro.matrix_world
                    hit_ro = False
                    step_v = 1 if is_multi else max(1, len(ro.data.vertices) // 96)
                    for vi in range(0, len(ro.data.vertices), step_v):
                        wp_r = mw_r @ ro.data.vertices[vi].co
                        if is_multi and not (0.5 <= (wp_r.y - cam_p_c.y) <= 32.0):
                            continue
                        co = world_to_camera_view(scene, cam_obj, wp_r)
                        if co.z > 0.5 and (bb_t[0] - 0.005 <= co.x <= bb_t[1] + 0.005) and (bb_t[2] - 0.005 <= co.y <= bb_t[3] + 0.005):
                            hit_ro = True
                            break
                    if hit_ro:
                        ring_hit_log.append((nm, round(ts_c, 2), ro.name))

        # Dedicated L17a Entry Margin Audit (74.90..75.20s): left_margin >= 0.08 from nearest active left neon pillar, 0% ClockFlankGear_10 hit, bank peak <= 74.92s!
        l17_left_margin = 999.0
        l17_g10_hits = 0
        g10_obj = bpy.data.objects.get("ClockFlankGear_10")
        for ts_e in (74.90, 74.95, 75.00, 75.05, 75.12, 75.20):
            fr_e = int(round((ts_e - ACT4_START) * FPS))
            eval_dynamic_props(fr_e, skip_tex=True)
            bpy.context.view_layer.update()
            bb_17 = _proj_bbox_2d(p_L17a["root"])
            if not bb_17:
                continue
            # Check active left colonnade neon pillars Y=64 & Y=76 (X=-10.36)
            max_pil_u = -9.0
            for py_p in (64.0, 76.0):
                for pz_p in (2.5, 5.5, 8.5):
                    co_p = world_to_camera_view(scene, cam_obj, Vector((-10.36, py_p, pz_p)))
                    if co_p.z > 2.0 and (bb_17[2] - 0.10 <= co_p.y <= bb_17[3] + 0.10):
                        max_pil_u = max(max_pil_u, co_p.x)
            if max_pil_u > -5.0:
                l17_left_margin = min(l17_left_margin, bb_17[0] - max_pil_u)
            if g10_obj and not g10_obj.hide_render:
                mw_g = g10_obj.matrix_world
                step_g = max(1, len(g10_obj.data.vertices) // 120)
                for vi in range(0, len(g10_obj.data.vertices), step_g):
                    co_g = world_to_camera_view(scene, cam_obj, mw_g @ g10_obj.data.vertices[vi].co)
                    if co_g.z > 0.5 and (bb_17[0] - 0.005 <= co_g.x <= bb_17[1] + 0.005) and (bb_17[2] - 0.005 <= co_g.y <= bb_17[3] + 0.005):
                        l17_g10_hits += 1
                        break
        # Check L17a bank peak occurs early (<= 74.92s)
        peak_r_17, peak_t_17 = -999.0, 74.68
        for k_r in range(0, 26):
            ts_r = 74.68 + k_r * 0.02
            _, _, r_v, _, _ = eval_act4_camera(ts_r)
            if r_v > peak_r_17:
                peak_r_17, peak_t_17 = r_v, ts_r

        # Verify distant rings (> 36m ahead) actually dim emission via distance falloff!
        far_dim_ok = True
        far_dim_samples = []
        for ts_d in (74.15, 75.85):
            eval_dynamic_props(int(round((ts_d - ACT4_START) * FPS)), skip_tex=True)
            cy_d = float(cam_obj.location.y)
            for r_in in z_clock.get("ring_inlays", []):
                if (r_in["y"] - cy_d) >= 38.0:
                    bs = r_in["mat"].node_tree.nodes.get("Principled BSDF")
                    es = float(bs.inputs["Emission Strength"].default_value) if bs else 99.0
                    ratio = es / max(0.1, r_in["base_s"])
                    far_dim_samples.append((round(ts_d, 2), round(r_in["y"] - cy_d, 1), round(ratio, 2)))
                    if ratio > 0.65:
                        far_dim_ok = False
        ok_ring_clr = (not ring_hit_log) and far_dim_ok and (l17_left_margin >= 0.08) and (l17_g10_hits == 0) and (peak_t_17 <= 74.92)
        print(f"[CLOCK_RING_CLEARANCE_GATE] hits={len(ring_hit_log)} {ring_hit_log[:6]} L17a_entry=(lmargin={l17_left_margin:+.3f}>=0.08, g10={l17_g10_hits}, bank_pk={peak_r_17:+.1f}d@{peak_t_17:.2f}s<=74.92) far_dim={far_dim_samples} {'OK' if ok_ring_clr else 'FAIL'}", flush=True)
        if not ok_ring_clr:
            all_ok = False

        # 5A. [L15A_PORTAL_CONTRAST_GATE] Verify clean 68.50s L15a visual separation (MixShader haze, dimmed hands v_min>=0.76, far emission <=0.30x)!
        eval_dynamic_props(int(round((68.50 - ACT4_START) * FPS)), skip_tex=True)
        bpy.context.view_layer.update()
        mm0 = z_clock["mid_mists"][0]
        mm0_uses_add = any(n.type == 'ADD_SHADER' for n in mm0["mat"]["mat"].node_tree.nodes)
        mm0_al = float(mm0["mat"]["al_val"].outputs[0].default_value)
        hm_es = float(z_clock["mat_hand_min"].node_tree.nodes.get("Principled BSDF").inputs["Emission Strength"].default_value)
        hs_es = float(z_clock["mat_hand_sec"].node_tree.nodes.get("Principled BSDF").inputs["Emission Strength"].default_value)
        hand_vmin = 999.0
        for h_o in (z_clock["hand_hr"], z_clock["hand_min"], z_clock["hand_sec"]):
            bb_h = _proj_bbox_2d(h_o)
            if bb_h:
                hand_vmin = min(hand_vmin, bb_h[2])
        cy_685 = float(cam_obj.location.y)
        far_r_max = max(
            (float(r_in["mat"].node_tree.nodes.get("Principled BSDF").inputs["Emission Strength"].default_value) / max(0.1, r_in["base_s"])
             for r_in in z_clock["ring_inlays"] if (r_in["y"] - cy_685) >= 40.0),
            default=0.0,
        )
        far_cs_ratio = float(z_clock["mat_col_strip_far"].node_tree.nodes.get("Principled BSDF").inputs["Emission Strength"].default_value) / 1.95
        ok_l15a = (not mm0_uses_add) and (not mm0["obj"].hide_render) and (mm0_al >= 0.45) and (hm_es <= 0.95) and (hs_es <= 0.95) and (hand_vmin >= 0.76) and (far_r_max <= 0.30) and (far_cs_ratio <= 0.30)
        print(f"[L15A_PORTAL_CONTRAST_GATE] mist_mix={not mm0_uses_add}(al={mm0_al:.2f}) hands_em=({hm_es:.2f},{hs_es:.2f}<=0.95) hand_vmin={hand_vmin:.2f}(>=0.76) far_em=(ring={far_r_max:.2f},strip={far_cs_ratio:.2f}<=0.30) {'OK' if ok_l15a else 'FAIL'}", flush=True)
        if not ok_l15a:
            all_ok = False

        # 5B. [CLOCK_DEPTH_PRESENCE_GATE] Verify >= 2 monumental tunnel elements visibly frame outer perimeter at 74.15s, 75.85s & 78.20s!
        depth_arch_objs = [
            o for o in bpy.data.objects
            if o.type == 'MESH' and (
                o.name.endswith("_Body") or o.name.startswith("ClockFlankGear_")
                or o.name.startswith("ClockPendulum_") or o.name == "ClockColRibs"
                or o.name.endswith("_Screen") and o.name.startswith("ClockMVScreen_")
            )
        ]
        depth_counts = {}
        depth_ok = True
        for ts_dp in (74.15, 75.85, 78.20):
            eval_dynamic_props(int(round((ts_dp - ACT4_START) * FPS)), skip_tex=True)
            bpy.context.view_layer.update()
            vis_names = []
            for ao in depth_arch_objs:
                if ao.hide_render:
                    continue
                mw_a = ao.matrix_world
                step_a = max(1, len(ao.data.vertices) // 120)
                found_a = False
                for vi in range(0, len(ao.data.vertices), step_a):
                    co = world_to_camera_view(scene, cam_obj, mw_a @ ao.data.vertices[vi].co)
                    if co.z > 2.0 and (0.05 <= co.y <= 0.95) and ((0.02 <= co.x <= 0.28) or (0.72 <= co.x <= 0.98)):
                        found_a = True
                        break
                if found_a:
                    vis_names.append(ao.name)
            depth_counts[f"{ts_dp:.2f}s"] = len(vis_names)
            if len(vis_names) < 2:
                depth_ok = False
        print(f"[CLOCK_DEPTH_PRESENCE_GATE] framing_elements={depth_counts}(>=2) {'OK' if depth_ok else 'FAIL'}", flush=True)
        if not depth_ok:
            all_ok = False

        # 6. [JUMBO_BOTTOM_GATE] Verify L18b "waratta" + 3D sub stay strictly ABOVE Jumbotron bottom trim (+0.15 margin)!
        min_jumbo_margin = 999.0
        for fr_j in range(int(math.ceil((81.48 + 0.28 - ACT4_START) * FPS)), int(math.floor((82.95 - 0.22 - ACT4_START) * FPS)) + 1):
            eval_dynamic_props(fr_j, skip_tex=True)
            bpy.context.view_layer.update()
            bb_l18b = _proj_bbox_2d(p_L18b["root"])
            # Project center bottom of Jumbotron screen (0, AY + 14.8, 7.30 - 5.70 = 1.60m)
            co_jb = world_to_camera_view(scene, cam_obj, Vector((0.0, AY + 14.8, 1.60)))
            if bb_l18b and co_jb.z > 0.5:
                min_jumbo_margin = min(min_jumbo_margin, bb_l18b[2] - co_jb.y)
        ok_jb = (min_jumbo_margin >= 0.15)
        print(f"[JUMBO_BOTTOM_GATE] L18b_sub_above_jumbo_bot={min_jumbo_margin:+.3f}(>=+0.15) {'OK' if ok_jb else 'FAIL'}", flush=True)
        if not ok_jb:
            all_ok = False

        # 7. [ENDING_GATE] End Title solid through 87.35s, late black fade va >= 0.99 at 87.98s, ArenaSkyMotes active!
        eval_dynamic_props(int(round((87.35 - ACT4_START) * FPS)), skip_tex=True)
        bpy.context.view_layer.update()
        end_vis_8735 = (not p_END_MAIN["root"].hide_render) and any((not ce["obj"].hide_render and ce["obj"].scale.x > 0.5) for ce in p_END_MAIN["chars"])
        va_8735 = float(v_al.outputs[0].default_value)
        sm_vis_8735 = bool(z_arena.get("sky_motes") and (not z_arena["sky_motes"].hide_render))
        eval_dynamic_props(int(round((87.98 - ACT4_START) * FPS)), skip_tex=True)
        va_8798 = float(v_al.outputs[0].default_value)
        ok_end = (end_vis_8735 and va_8735 <= 0.01 and sm_vis_8735 and va_8798 >= 0.99)
        print(f"[ENDING_GATE] vis@87.35={end_vis_8735} va@87.35={va_8735:.2f} sky_motes={sm_vis_8735} va@87.98={va_8798:.2f} {'OK' if ok_end else 'FAIL'}", flush=True)
        if not ok_end:
            all_ok = False

        # 8. Hero Objects, MV Screen Depth (z > 1.0m), End Title & Seam 67.50s (EXACT va=1.00, vstr=0.72!) + BVH Clearance
        hero_checks = [
            (67.90, "01 Mantel", z_clock["mantel_obj"] or z_clock["ped_root"], 0.25, 0.78, 0.12, 0.58, 2.0),
            (70.85, "02 ScrR",   z_clock["scr_R"]["root"],                     0.45, 1.45, 0.15, 0.95, 2.0),
            (75.85, "03 ScrDL",  z_clock["scr_DL"]["root"],                   -0.45, 0.55, 0.15, 0.95, 2.0),
            (79.00, "04 Jumbo",  z_arena["jumbotron"]["root"],                 0.12, 0.92, 0.28, 0.92, 15.0),
            (84.15, "05 Pullbk", z_arena["jumbotron"]["root"],                 0.20, 0.85, 0.40, 0.92, 25.0),
            (86.10, "06 EndMn",  p_END_MAIN["root"],                           0.15, 0.85, 0.30, 0.72, 5.0),
        ]
        for ts_s, lbl, obj_c, ul, uh, vl, vh, zmin in hero_checks:
            fr = int(round((ts_s - ACT4_START) * FPS))
            eval_dynamic_props(fr, skip_tex=True)
            bpy.context.view_layer.update()
            bb = _proj_bbox_2d(obj_c)
            ok_h = (bb is not None and bb[0] >= ul and bb[1] <= uh and bb[2] >= vl and bb[3] <= vh and bb[4] >= zmin)
            print(f"[HERO {lbl:9s} t={ts_s:5.2f}s] u[{bb[0]:.2f},{bb[1]:.2f}] v[{bb[2]:.2f},{bb[3]:.2f}] z={bb[4]:.1f}m {'OK' if ok_h else 'FAIL'}", flush=True)
            if not ok_h:
                all_ok = False

        eval_dynamic_props(0, skip_tex=True)
        va0, vs0 = float(v_al.outputs[0].default_value), float(v_em.inputs["Strength"].default_value)
        bvh_hits = _check_camera_bvh_clearance(range(0, TOTAL_FRAMES + 1, max(1, FPS // 6)))
        print(f"[SEAM_BVH] seam67.5=({va0:.2f},{vs0:.2f}) bvh_hits={len(bvh_hits)} {bvh_hits[:5]}", flush=True)
        if abs(va0 - 1.00) > 0.01 or abs(vs0 - 0.72) > 0.02 or bvh_hits:
            all_ok = False

        print(f"=== ACT IV V4 PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)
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
            fr = int(round((ts_s - ACT4_START) * FPS))
            eval_dynamic_props(fr)
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            purge_unused_images()
            rendered_n += 1
            print(f"ACT4_V2_STILL t={ts_s:5.2f}s -> {out_fn} ({time.time()-t0:.1f}s elapsed)", flush=True)
        normalize_monotonic_mtimes(HERO_DIR)
        print(f"ACT4_V2_STILLS_DONE ({rendered_n}) in {time.time()-t0:.1f}s", flush=True)

    elif MODE == "seq":
        is_chunk = (FRAME_START is not None or FRAME_END is not None)
        if ONLY_SET is None and not is_chunk and not SKIP_EXISTING:
            for fn in os.listdir(SEQ_DIR):
                if fn.endswith((".png", ".jpg")):
                    try: os.remove(os.path.join(SEQ_DIR, fn))
                    except OSError: pass
        step_uniform = max(1, int(round(FPS / SEQ_FPS)))
        frames = list(range(step_uniform, TOTAL_FRAMES + 1, step_uniform))
        t0 = time.time()
        rendered_n = 0
        skipped_n = 0
        chunk_lbl = f" chunk=[{FRAME_START if FRAME_START is not None else 0}..{FRAME_END if FRAME_END is not None else TOTAL_FRAMES}]" if is_chunk else ""
        print(f"[ACT4_SEQ] Uniform {SEQ_FPS} FPS (step={step_uniform}/{FPS}f, ext={OUT_EXT}), total={len(frames)} frames{chunk_lbl} -> {SEQ_DIR}", flush=True)
        for idx_s, fr in enumerate(frames):
            if FRAME_START is not None and fr < FRAME_START:
                continue
            if FRAME_END is not None and fr > FRAME_END:
                continue
            prefix = f"{idx_s+1:03d}"
            if ONLY_SET is not None and prefix not in ONLY_SET:
                continue
            ts_s = ACT4_START + fr / float(FPS)
            fname = f"{prefix}_{ts_s:05.2f}s_f{fr:03d}{OUT_EXT}"
            out_p = os.path.join(SEQ_DIR, fname)
            min_sz = 512 if (OUT_EXT == ".jpg" or ts_s >= 87.50) else 2048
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
            normalize_monotonic_mtimes(SEQ_DIR)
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
