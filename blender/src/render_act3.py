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
    eval_keyed_spline, orient_phrase_to_cam_lock, link_obj, set_tree_vis,
    build_sculpted_3d_phrase, animate_sculpted_phrase, animate_mv_butterflies,
    configure_cycles_colab, apply_glare_safe, is_valid_png_file, swap_image_node_file, purge_unused_images,
)
from act3_world import (
    build_apple_music_studio,
    build_sunset_rooftop_fall,
    animate_sunset_fall,
    build_dark_teal_bedroom_sanctuary,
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
# HYPER-REALISTIC CYCLES PATH TRACING (COLAB T4 GPU + 12 TRANSPARENT BOUNCES!)
# ---------------------------------------------------------------------------
scene = bpy.context.scene
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

RCFG = configure_cycles_colab(
    scene, quality=QUALITY, fps=FPS, res_override=RES_OVERRIDE, samples_override=SAMPLES_OVERRIDE,
    max_bounces=6, diffuse_bounces=2, glossy_bounces=3, transmission_bounces=4,
    transparent_max_bounces=12, volume_bounces=0, sample_clamp_indirect=8.0, shutter_default=0.14,
)
RES_X, RES_Y = RCFG["res_x"], RCFG["res_y"]
SAMPLES = RCFG["samples"]
ALLOW_MB = RCFG["allow_motion_blur"]

scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Punchy'
scene.view_settings.exposure = 0.15

scene.use_nodes = True
cnt = scene.node_tree
cnt.nodes.clear()
c_rl = cnt.nodes.new("CompositorNodeRLayers")
c_gl = cnt.nodes.new("CompositorNodeGlare")
apply_glare_safe(c_gl, threshold=1.52, size=7, mix=-0.58)
c_out = cnt.nodes.new("CompositorNodeComposite")
cnt.links.new(c_rl.outputs["Image"], c_gl.inputs["Image"])
cnt.links.new(c_gl.outputs["Image"], c_out.inputs["Image"])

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
# EDITORIAL DISPLAY FONTS
# ---------------------------------------------------------------------------
FONT_MINCHO_EB   = bpy.data.fonts.load(os.path.join(FONT_DIR, "ShipporiMincho-ExtraBold.ttf"))
FONT_GOTHIC_BK   = bpy.data.fonts.load(os.path.join(FONT_DIR, "ZenKakuGothicNew-Black.ttf"))
FONT_JAKARTA_EB  = bpy.data.fonts.load(os.path.join(FONT_DIR, "PlusJakartaSans-ExtraBold.ttf"))
FONT_CORMORANT_B = bpy.data.fonts.load(os.path.join(FONT_DIR, "CormorantGaramond-Bold.ttf"))
FONT_SF_HEAVY    = bpy.data.fonts.load(os.path.join(FONT_DIR, "SF-Pro-Display-Heavy.otf"))

# ---------------------------------------------------------------------------
# BUILD ALL 3 ACT III V2 ENVIRONMENTS
# ---------------------------------------------------------------------------
am_init_p = os.path.join(AM_SING_DIR, f"am_{AM_SING_KEYS[0]:04d}.jpg") if AM_SING_KEYS else os.path.join(TEX_DIR, "am_base_hd.png")

z6_am   = build_apple_music_studio(col, CC0_DIR, TEX_DIR)
z7_sun  = build_sunset_rooftop_fall(col, CC0_DIR, TEX_DIR)
z8_room = build_dark_teal_bedroom_sanctuary(col, CC0_DIR, TEX_DIR, MV_CLIPS_DIR, am_init_p)

# ---------------------------------------------------------------------------
# CAMERA TRANSITION VEIL
# ---------------------------------------------------------------------------
bm_fl = bmesh.new(); bmesh.ops.create_grid(bm_fl, x_segments=1, y_segments=1, size=2.0)
uv_fl = bm_fl.loops.layers.uv.new("UVMap")
for f in bm_fl.faces:
    for lp in f.loops:
        lp[uv_fl].uv = ((lp.vert.co.x + 1.0) * 0.5, (lp.vert.co.y + 1.0) * 0.5)
m_fl = bpy.data.meshes.new("Act3CamVeilM"); bm_fl.to_mesh(m_fl); bm_fl.free()
veil_quad = bpy.data.objects.new("Act3CamVeil", m_fl)
veil_quad.location = (0.0, 0.0, -0.35)
link_obj(veil_quad, col); veil_quad.parent = cam_obj

mat_veil = bpy.data.materials.new("Act3CamVeilMat")
mat_veil.use_nodes = True
vnt = mat_veil.node_tree; vnt.nodes.clear()
v_out = vnt.nodes.new("ShaderNodeOutputMaterial")
v_em  = vnt.nodes.new("ShaderNodeEmission")
v_em.inputs["Color"].default_value = (0.008, 0.012, 0.044, 1.0)
v_em.inputs["Strength"].default_value = 1.0
v_tr  = vnt.nodes.new("ShaderNodeBsdfTransparent")
v_mx  = vnt.nodes.new("ShaderNodeMixShader")
v_al  = vnt.nodes.new("ShaderNodeValue"); v_al.outputs[0].default_value = 0.0
vnt.links.new(v_al.outputs[0], v_mx.inputs["Fac"])
vnt.links.new(v_tr.outputs["BSDF"], v_mx.inputs[1])
vnt.links.new(v_em.outputs["Emission"], v_mx.inputs[2])
vnt.links.new(v_mx.outputs["Shader"], v_out.inputs["Surface"])
veil_quad.data.materials.append(mat_veil)

# ---------------------------------------------------------------------------
# HIGH-CONTRAST SCULPTED 3D KINETIC LYRICS FOR L12 & L14
# Boost Indonesian subtitle material emission cleanly to pure razor-white (ZERO invisible dusty-pink sub!)
# ---------------------------------------------------------------------------
def _boost_id_crisp_white(phrase_ent, emit_str=1.65):
    id_o = phrase_ent.get("id_obj")
    if not id_o or not id_o.data or not id_o.data.materials:
        return
    for mat in id_o.data.materials:
        if mat and mat.use_nodes:
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (1.0, 1.0, 1.0, 1.0)
                bsdf.inputs["Emission Color"].default_value = (0.98, 0.99, 1.0, 1.0)
                bsdf.inputs["Emission Strength"].default_value = emit_str

p_L12a = build_sculpted_3d_phrase(
    "L12a", typo_col,
    words_data=[
        {"text": "Gamushara ni", "start": 56.24, "end": 57.32},
        {"text": "sashinobeta",  "start": 57.32, "end": 58.46},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Yang kuulurkan sekuat tenaga", font_id=FONT_SF_HEAVY,
    size=0.56, id_size=0.380, extrude=0.068, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.90, 0.92, 0.98, 1.0),
    side_metal_col=(0.08, 0.05, 0.20, 1.0), side_rough=0.18, side_metallic=0.90,
    tracking=1.055, word_space=0.60, lit_emit_cap=1.90
)
_boost_id_crisp_white(p_L12a, 1.38)

p_L12b = build_sculpted_3d_phrase(
    "L12b", typo_col,
    words_data=[
        {"text": "boku no", "start": 58.46, "end": 59.26},
        {"text": "te wo",   "start": 59.26, "end": 59.74},
    ],
    font_obj=FONT_GOTHIC_BK, id_text="tanganku ini", font_id=FONT_SF_HEAVY,
    size=0.76, id_size=0.470, extrude=0.078, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.88, 0.95, 1.0, 1.0),
    side_metal_col=(0.04, 0.16, 0.26, 1.0), side_rough=0.16, side_metallic=0.92,
    tracking=1.04, word_space=0.66, lit_emit_cap=1.80
)
_boost_id_crisp_white(p_L12b, 1.42)

p_L12c = build_sculpted_3d_phrase(
    "L12c", typo_col,
    words_data=[
        {"text": "furiharau", "start": 59.74, "end": 60.86},
        {"text": "kimi",      "start": 60.86, "end": 61.22},
    ],
    font_obj=FONT_CORMORANT_B, id_text="kau tepis begitu saja", font_id=FONT_SF_HEAVY,
    size=0.82, id_size=0.480, extrude=0.070, bevel=0.0,
    front_lit=(1.00, 0.24, 0.42, 1.0), front_dim=(0.76, 0.14, 0.30, 1.0),
    side_metal_col=(0.46, 0.08, 0.20, 1.0), side_rough=0.20, side_metallic=0.86,
    tracking=1.13, word_space=0.76, lit_emit_cap=2.05, italic_shear=0.16
)
for _ce12c in p_L12c["chars"]:
    _ce12c["bsdf"].inputs["Coat Roughness"].default_value = 0.20
_boost_id_crisp_white(p_L12c, 1.45)

p_L14a = build_sculpted_3d_phrase(
    "L14a", typo_col,
    words_data=[
        {"text": "Hontou wa", "start": 63.60, "end": 64.84},
        {"text": "boku mo",   "start": 64.84, "end": 65.54},
    ],
    font_obj=FONT_JAKARTA_EB, id_text="Sejujurnya aku pun", font_id=FONT_SF_HEAVY,
    size=0.66, id_size=0.440, extrude=0.078, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.86, 0.92, 0.99, 1.0),
    side_metal_col=(0.14, 0.36, 0.44, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.03, word_space=0.62, lit_emit_cap=1.65
)
_boost_id_crisp_white(p_L14a, 1.45)

p_L14b = build_sculpted_3d_phrase(
    "L14b", typo_col,
    words_data=[
        {"text": "iitai", "start": 65.54, "end": 66.48},
        {"text": "nda",   "start": 66.48, "end": 66.94},
    ],
    font_obj=FONT_CORMORANT_B, id_text="ingin mengatakan itu", font_id=FONT_SF_HEAVY,
    size=0.92, id_size=0.500, extrude=0.088, bevel=0.0,
    front_lit=(0.78, 1.00, 0.92, 1.0), front_dim=(0.52, 0.86, 0.78, 1.0),
    side_metal_col=(0.18, 0.38, 0.46, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.06, word_space=0.68, lit_emit_cap=1.55, italic_shear=0.16
)
_boost_id_crisp_white(p_L14b, 1.45)

# ---------------------------------------------------------------------------
# ACT III V2 CINEMA CAMERA CHOREOGRAPHY (ZERO BLACK VOID, ZERO WIRE CUT ON 04, ZERO 3D-ON-2D COLLISION ON 13-14!)
# ---------------------------------------------------------------------------
_btn_p = z6_am["btn_pos"]
_scr_c = z6_am["scr_center"]

CAM_POS_KEYS = [
    # 1. Zone 6: Commercial Pro Display XDR Wide -> Macro '▶ Play' Click (40.20..44.80s)
    (40.20, (-2.65, -4.65,  1.52), 'smooth'), # Luxury wide commercial angle showing machined stand, desk, keyboard & lit acoustic wall!
    (41.80, (-1.65, -4.25,  1.46), 'smooth'), # HERO 01: Full Pro Display XDR aluminum chassis + lit desk/wall ambiance!
    (43.40, (-0.38, -2.55,  1.34), 'smooth'), # Smooth push toward 3D rounded '▶ Play' pill as cursor arrives!
    (44.55, (_btn_p.x, -1.62, _btn_p.z + 0.04), 'smooth'), # HERO 02: Tack-sharp close-up at beat drop click (44.60s)!
    (44.78, (_scr_c.x, -0.45, _scr_c.z), 'cut'),
    # 2. Zone 7A: Sunset Coral-Pink Rooftop + 2.5D Girl (behind coping Y=+1.76) & Boy (inside fence Y=-2.45) (44.82..47.40s)
    (44.84, (-0.34,  93.27,  2.95), 'smooth'), # High 3/4 diagonal framing Boy INSIDE 3D chainlink fence + Girl OUTSIDE on coping edge!
    (45.55, (-0.66,  94.20,  2.72), 'smooth'), # HERO 03: Top fence bar cleanly clears Girl's head/eyes; solid Boy hair + real 3D wire depth!
    (46.75, (-2.30,  99.78,  1.66), 'smooth'), # HERO 04: Hero low-angle outside fence -> concrete coping naturally masks lower dress edge!
    (47.38, (-0.65, 102.32,  1.25), 'cut'),
    # 3. Zone 7B: Iconic 3D Freefall Together - Dramatic Scale & Roll Progression 05 -> 06!
    (47.44, (-1.45, 211.60,  0.22), 'smooth'), # Wide 31mm canted -14 deg opening fall showing huge silky wind-ribbon tunnel!
    (48.35, (-1.15, 211.75,  0.16), 'smooth'), # HERO 05: Wide dramatic freefall embrace + vertical wind-rush clouds!
    (50.65, ( 1.55, 213.45,  0.34), 'smooth'), # HERO 06: Intimate 38.5mm push-in + roll flip (+9.5 deg) & rotated couple progression!
    (52.58, ( 2.05, 215.20, -0.75), 'cut'),
    # 4. Zone 8A: Dark-Teal Neon-Pink Arch Bedroom - Embedded 4K Apple Music Sing Wall (52.62..56.24s)
    (52.64, (-1.65, 354.40,  2.28), 'smooth'), # Wide establish: Lit Ocean-Teal walls + Cyan Window L + AM Sing Wall C + Sculpted Pink Arch Bed R!
    (53.05, (-1.45, 354.85,  2.30), 'smooth'), # HERO 07: Richly lit 3D room architecture with ALL 3 room landmarks visible!
    (54.85, (-1.15, 359.60,  2.52), 'smooth'), # HERO 08: Oblique 8 deg architectural angle proving AM Sing Wall is embedded inside Ocean-Teal wall!
    (56.18, (-0.85, 359.75,  2.52), 'smooth'),
    # 5. Bedroom Breakout: Sculpted Act I MV Bed under Velvet Pink Arch (L12a) -> Panoramic Cyan Window & Cosmos Vase (L12b/L12c)
    (56.55, (-0.95, 357.80,  2.10), 'smooth'), # Pull-back & swing RIGHT framing Sculpted MV Bed + Velvet Pink Arch + L12a!
    (58.10, (-0.45, 357.50,  2.15), 'smooth'),
    (58.55, ( 0.90, 358.80,  2.28), 'smooth'), # Swing LEFT framing clean Panoramic Cyan Window & Delicate Cosmos Vase + L12b!
    (59.65, ( 0.65, 359.10,  2.34), 'smooth'),
    (59.95, ( 0.35, 359.50,  2.40), 'smooth'), # Intimate push framing crimson italic L12c cleanly in unobstructed center glass bay!
    (61.18, (-2.60, 359.80,  2.60), 'cut'),
    # 6. Zone 8B: Deep Violet-Indigo Mint-Butterfly Sanctuary - Grounded AM Sing Monolith (61.24..63.60s)
    (61.26, (-2.95, 439.40,  2.10), 'smooth'), # Low-angle lateral slider across reflective indigo floor past dainty butterflies!
    (62.45, (-1.35, 439.95,  2.28), 'smooth'), # HERO 12: Spotless Grounded Titanium AM Monolith (Right MV Bay tucked 100% off right edge!)
    (63.48, ( 1.65, 441.50,  2.45), 'smooth'),
    (63.82, ( 3.40, 445.80,  2.72), 'smooth'), # Clean outer arc clearing Monolith right stanchion (X=+1.84) by >1.5m - ZERO wall clip!
    # 7. GLIDE FORWARD PAST MONOLITH -> 100% PURE UNOBSTRUCTED VIOLET SKY FOR L14a & L14b (ZERO 3D-ON-2D COLLISION!)
    (64.25, ( 2.25, 449.60,  3.00), 'smooth'), # Camera now FORWARD of Monolith (Y=446.8 behind camera!) -> PURE sky + full Right MV Tower!
    (64.65, ( 2.15, 450.30,  3.10), 'smooth'), # HERO 13: Crisp L14a LEFT over pure violet sky + full uncropped Right MV Gallery Tower!
    (65.70, ( 2.35, 451.80,  3.35), 'smooth'), # Smooth ascending crane-glide on mint-luminous L14b!
    (66.25, ( 2.45, 452.60,  3.48), 'smooth'), # HERO 14: Pure sky L14b ('iitai nda') + uncropped MV Tower + dainty butterflies!
    (67.50, ( 2.55, 454.00,  3.90), 'smooth'),
]

CAM_LOOK_KEYS = [
    # 1. Pro Display XDR Studio
    (40.20, ( 0.05,  0.00,  1.24), 'smooth'),
    (41.80, ( 0.00,  0.00,  1.28), 'smooth'),
    (43.40, (_btn_p.x + 0.12, 0.00, _btn_p.z + 0.06), 'smooth'),
    (44.55, (_btn_p.x, 0.00, _btn_p.z), 'smooth'),
    (44.78, (_scr_c.x, 0.00, _scr_c.z), 'cut'),
    # 2. Sunset Rooftop & Fence Split
    (44.84, ( 0.00,  99.66,  1.52), 'smooth'),
    (45.55, ( 0.05,  99.87,  1.56), 'smooth'),
    (46.75, ( 0.25, 101.82,  1.86), 'smooth'), # Subtle heroic low-angle looking slightly UP toward Girl over textured parapet coping!
    (47.38, ( 2.14, 105.07, -1.20), 'cut'),
    # 3. Freefall Together
    (47.44, ( 0.00, 220.00,  0.05), 'smooth'),
    (48.35, ( 0.00, 220.00,  0.05), 'smooth'),
    (50.65, ( 0.00, 220.00,  0.04), 'smooth'),
    (52.58, ( 0.00, 220.00, -0.55), 'cut'),
    # 4. Dark-Teal Bedroom (Embedded AM Sing Wall at (0, 365.84, 2.60))
    (52.64, ( 0.45, 365.80,  2.42), 'smooth'), # Frames Left Cyan Window + Center AM Wall + Right Pink Arch Bed!
    (53.05, ( 0.40, 365.80,  2.44), 'smooth'),
    (54.85, ( 0.22, 365.84,  2.54), 'smooth'), # Oblique 8-deg view showing AM Wall embedded cleanly inside teal fluted wall!
    (56.18, ( 0.35, 365.60,  2.52), 'smooth'),
    # 5. Bedroom Breakout: Velvet Pink Arch Bed -> Panoramic Cyan Window
    (56.55, ( 6.40, 361.20,  2.05), 'smooth'),
    (58.10, ( 6.40, 361.30,  2.10), 'smooth'),
    (58.55, (-6.80, 360.10,  2.65), 'smooth'), # Aims slightly higher into unobstructed cyan glass pane well above delicate cosmos vase!
    (59.65, (-6.80, 360.10,  2.68), 'smooth'),
    (59.95, (-6.80, 360.10,  2.72), 'smooth'),
    (61.18, (-7.20, 360.10,  2.75), 'cut'),
    # 6. Violet Sanctuary - Grounded AM Sing Monolith (12) -> Pure Sky + Right MV Tower (13, 14)!
    (61.26, (-1.10, 446.80,  2.45), 'smooth'),
    (62.45, (-1.15, 446.82,  2.48), 'smooth'),
    (63.48, ( 0.50, 450.50,  2.65), 'smooth'),
    (63.82, ( 2.80, 460.00,  2.95), 'smooth'),
    (64.25, ( 3.10, 467.00,  3.25), 'smooth'), # Aims cleanly forward past Monolith toward open sky + Right MV Gallery (8.35, 468.0)!
    (64.65, ( 3.15, 467.50,  3.35), 'smooth'),
    (65.70, ( 3.25, 468.00,  3.55), 'smooth'),
    (66.25, ( 3.35, 468.50,  3.65), 'smooth'),
    (67.50, ( 3.20, 470.00,  4.10), 'smooth'),
]

CAM_ROLL_KEYS = [
    (40.20,   0.0, 'smooth'),
    (44.80,   0.0, 'cut'),
    (44.84,  -5.0, 'smooth'),
    (47.38,  -7.0, 'cut'),
    (47.44, -14.0, 'smooth'),
    (48.35, -13.5, 'smooth'),
    (50.65,   9.5, 'smooth'),  # Sweeping emotional roll flip between 05 & 06!
    (52.58,  11.5, 'cut'),
    (52.64,   0.0, 'smooth'),
    (67.50,   0.0, 'smooth'),
]

CAM_LENS_KEYS = [
    (40.20, 29.0, 'smooth'),
    (41.80, 29.5, 'smooth'),   # Reveals machined XDR aluminum bezel, stand, desk & lit acoustic wall!
    (43.40, 42.0, 'smooth'),
    (44.55, 52.0, 'smooth'),
    (44.78, 32.0, 'cut'),
    (44.84, 29.0, 'smooth'),
    (45.55, 30.0, 'smooth'),
    (46.75, 29.0, 'smooth'),
    (47.38, 28.0, 'cut'),
    (47.44, 31.0, 'smooth'),   # Wide dynamic 31mm freefall establish (05) -> intimate 35.5mm push-in (06) with full headroom!
    (48.35, 31.0, 'smooth'),
    (50.65, 35.5, 'smooth'),
    (52.58, 30.0, 'cut'),
    (52.64, 21.5, 'smooth'),   # Wide architectural establish showing all 3 bedroom walls!
    (53.05, 22.0, 'smooth'),
    (54.85, 29.5, 'smooth'),   # Oblique architectural framing of embedded 4K AM Sing Wall!
    (56.55, 24.0, 'smooth'),
    (58.55, 26.0, 'smooth'),
    (59.95, 28.0, 'smooth'),
    (61.18, 24.0, 'cut'),
    (61.26, 30.5, 'smooth'),
    (62.45, 32.5, 'smooth'),   # Spotless framing of Grounded AM Monolith (ZERO cropped right MV bay!)
    (64.05, 28.0, 'smooth'),
    (64.65, 28.5, 'smooth'),
    (66.25, 31.0, 'smooth'),
    (67.50, 33.0, 'smooth'),
]

def place_phrase_at_hold(p_ent, t_hold, dist, off_right=0.0, off_up=0.0, eyaw=0.0, epitch=-2.0):
    cp = eval_keyed_spline(CAM_POS_KEYS,  t_hold, vec=True)
    cl = eval_keyed_spline(CAM_LOOK_KEYS, t_hold, vec=True)
    cr = eval_keyed_spline(CAM_ROLL_KEYS, t_hold, vec=False)
    fwd = (cl - cp).normalized()
    cam_rot = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(cr), 4, 'Z')
    cam_right = (cam_rot @ Vector((1.0, 0.0, 0.0))).normalized()
    cam_up    = (cam_rot @ Vector((0.0, 1.0, 0.0))).normalized()
    p_ent["root"].location = cp + fwd * dist + cam_right * off_right + cam_up * off_up
    orient_phrase_to_cam_lock(p_ent["root"], cp, cl, cr, extra_yaw_deg=eyaw, extra_pitch_deg=epitch)

PHRASE_HOLD_SPECS = [
    (p_L12a, 57.35, 5.55,  0.00,  0.18,   3.0, -2.0),  # Centered cleanly above sculpted MV bed inside velvet Pink Arch!
    (p_L12b, 59.10, 5.30,  0.12,  0.18,  -3.0, -2.0),  # Crisp white over moody ocean-cyan glass bay (well above delicate cosmos vase!)
    (p_L12c, 60.45, 5.40,  0.10,  0.18,   3.0, -2.0),  # Crimson italic + crisp white sub inside wide center glass bay!
    (p_L14a, 64.65, 7.60, -1.92,  0.18,   8.0, -2.0),  # Wide ~115px pure violet-sky clearance between 'mo' & SancMV left bezel!
    (p_L14b, 66.25, 7.40, -1.42,  0.22,   6.0, -2.0),  # Luminous mint-white finale over 100% pure violet sky!
]
for _pe, _th, _d, _or, _ou, _ey, _ep in PHRASE_HOLD_SPECS:
    place_phrase_at_hold(_pe, _th, _d, _or, _ou, _ey, _ep)

scene.frame_start = 0
scene.frame_end = TOTAL_FRAMES
prev_cam_euler = None
for fr in range(0, TOTAL_FRAMES + 2):
    t = ACT3_START + fr / FPS
    pos  = eval_keyed_spline(CAM_POS_KEYS,  t, vec=True)
    look = eval_keyed_spline(CAM_LOOK_KEYS, t, vec=True)
    roll = math.radians(eval_keyed_spline(CAM_ROLL_KEYS, t, vec=False))
    lens = eval_keyed_spline(CAM_LENS_KEYS, t, vec=False)
    fwd = (look - pos).normalized()
    rot_m = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(roll, 4, 'Z')
    eul = rot_m.to_euler('XYZ', prev_cam_euler) if prev_cam_euler is not None else rot_m.to_euler('XYZ')
    prev_cam_euler = eul.copy()
    cam_obj.location = pos
    cam_obj.rotation_euler = eul
    cam_data.lens = lens
    cam_data.dof.focus_distance = max(0.8, (look - pos).length)
    cam_obj.keyframe_insert("location", frame=fr)
    cam_obj.keyframe_insert("rotation_euler", frame=fr)
    cam_data.keyframe_insert("lens", frame=fr)
    cam_data.dof.keyframe_insert("focus_distance", frame=fr)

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

BEAT_SPECS = [
    (p_L12a, 56.24, 58.46, 'ribbon_arc',    0.34, 0.16),
    (p_L12b, 58.46, 59.74, 'depth_rush',    0.28, 0.14),
    (p_L12c, 59.74, 61.18, 'slam_drop',     0.30, 0.16),
    (p_L14a, 63.60, 65.54, 'monolith_rise', 0.34, 0.16),
    (p_L14b, 65.54, 67.32, 'ribbon_arc',    0.36, 0.22),
]

def eval_dynamic_props(fr):
    t = ACT3_START + fr / FPS
    scene.frame_set(fr)

    in_cut = (44.74 <= t <= 44.88) or (47.34 <= t <= 47.48) or (52.54 <= t <= 52.68) or (61.14 <= t <= 61.28)
    scene.render.use_motion_blur = ALLOW_MB and (not in_cut)
    scene.render.motion_blur_shutter = 0.20 if (47.42 <= t <= 52.55) else 0.14

    in_am_studio = (t < 44.80)
    in_sun_roof  = (44.80 <= t < 47.40)
    in_sun_fall  = (47.40 <= t < 52.60)
    in_bed       = (52.60 <= t < 61.20)
    in_sanc      = (t >= 61.20)

    set_tree_vis(z6_am["root"],        in_am_studio)
    set_tree_vis(z7_sun["roof_root"],  in_sun_roof)
    set_tree_vis(z7_sun["fall_root"],  in_sun_fall)
    set_tree_vis(z8_room["bed_root"],  in_bed)
    set_tree_vis(z8_room["sanc_root"], in_sanc)

    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = 5.6 if in_am_studio else (6.4 if (in_sun_roof or in_sun_fall) else 6.2)

    # 1. Zone-Specific Vibrant World Sky Palette (linear RGB calibrated for AgX - Punchy!)
    if in_am_studio:
        rmp_sky.color_ramp.elements[0].color = (0.018, 0.022, 0.044, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.012, 0.016, 0.036, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.008, 0.010, 0.024, 1.0)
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
            # Land cursor cleanly on bottom-right margin of '▶ Play' pill so '▶ Play' text is 100% UNOBSTRUCTED!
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
        # BLAZING VIBRANT MV CORAL-SALMON SUNSET SKY (#F36C82 -> #FFA089) + horizontal sunset strata!
        cld_mp.inputs["Scale"].default_value = (1.6, 1.6, 16.0)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        rmp_sky.color_ramp.elements[0].color = (1.00, 0.30, 0.28, 1.0)  # Blazing warm coral-peach horizon!
        rmp_sky.color_ramp.elements[1].color = (0.94, 0.14, 0.24, 1.0)  # Rich vivid MV Coral-Salmon (#F36C82 under AgX!)
        rmp_sky.color_ramp.elements[2].color = (0.68, 0.05, 0.18, 1.0)  # Deep Crimson-Coral upper zenith
        cld_mix.inputs[7].default_value = (0.78, 0.04, 0.16, 1.0)       # Painterly wispy Raspberry-Crimson sunset cloud strata!
        bg_cam.inputs["Strength"].default_value = 1.38
        bg_ref.inputs["Strength"].default_value = 1.15
        animate_mv_butterflies(z7_sun["roof_bfly"], t, t_ref=44.80)

    elif in_sun_fall:
        # VIVID LUMINOUS CORAL-ROSE & PASTEL-MINT FREEFALL SKY + VERTICAL FALLING WIND-RUSH STREAKS!
        dt_f = max(0.0, t - 47.40)
        cld_mp.inputs["Scale"].default_value = (14.0, 14.0, 1.35)       # Vertical wind streaks matching upward rush of ribbons!
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, -dt_f * 1.45)
        rmp_sky.color_ramp.elements[0].color = (0.12, 0.42, 0.48, 1.0)  # Rich MV Slate-Teal base
        rmp_sky.color_ramp.elements[1].color = (0.92, 0.16, 0.30, 1.0)  # Blazing MV Coral-Sakura midband
        rmp_sky.color_ramp.elements[2].color = (0.14, 0.78, 0.56, 1.0)  # Luminous Mint-Aqua zenith
        cld_mix.inputs[7].default_value = (1.00, 0.44, 0.54, 1.0)
        bg_cam.inputs["Strength"].default_value = 1.25
        bg_ref.inputs["Strength"].default_value = 0.95
        animate_sunset_fall(z7_sun, t, t_fall_start=47.40)
        animate_mv_butterflies(z7_sun["fall_bfly"], t, t_ref=47.40)

    elif in_bed:
        cld_mp.inputs["Scale"].default_value = (1.6, 1.6, 16.0)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        rmp_sky.color_ramp.elements[0].color = (0.04, 0.24, 0.36, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.02, 0.12, 0.22, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.01, 0.04, 0.12, 1.0)
        bg_cam.inputs["Strength"].default_value = 0.85
        bg_ref.inputs["Strength"].default_value = 0.65
        set_am_sing_tex(z8_room["tex_am_bed"], t)
        set_clip_tex(z8_room["bb_bed_mv"], "act3_2", max(0.0, t - 52.60))
        animate_mv_butterflies(z8_room["bed_bfly"], t, t_ref=52.60)
        is_12c = (59.70 <= t < 61.20)
        L_TYPO_KEY.data.energy = 380.0 if is_12c else 320.0
        L_TYPO_KEY.data.color  = (1.00, 0.94, 0.96) if is_12c else (0.94, 0.99, 1.0)
        L_TYPO_RIM.data.energy = 135.0 if is_12c else 85.0

    else:
        cld_mp.inputs["Scale"].default_value = (1.6, 1.6, 16.0)
        cld_mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
        rmp_sky.color_ramp.elements[0].color = (0.09, 0.08, 0.34, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.05, 0.04, 0.22, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.02, 0.02, 0.10, 1.0)
        cld_mix.inputs[7].default_value = (0.36, 0.88, 0.72, 1.0)
        bg_cam.inputs["Strength"].default_value = 1.15
        bg_ref.inputs["Strength"].default_value = 0.72
        set_am_sing_tex(z8_room["tex_am_sanc"], t)
        set_clip_tex(z8_room["bb_sanc_mv"], "act3_4", max(0.0, t - 61.20))
        animate_mv_butterflies(z8_room["sanc_bfly"], t, t_ref=61.20)
        L_TYPO_KEY.data.energy = 310.0
        L_TYPO_KEY.data.color  = (0.88, 1.00, 0.96)
        L_TYPO_RIM.data.energy = 95.0

    # 2. Smooth Translucent Cinematic Transition Veils (ZERO 61.20s white flash & ZERO flat opaque pink/cyan walls!)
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
        va = smootherstep((t - 67.28) / 0.22) * 0.82
        vcol = (0.008, 0.010, 0.042, 1.0)
        vstr = 0.85

    v_em.inputs["Color"].default_value = vcol
    v_em.inputs["Strength"].default_value = vstr
    v_al.outputs[0].default_value = va
    veil_quad.hide_render = (va < 0.005)
    veil_quad.hide_viewport = (va < 0.005)

    for ent, t_min, t_max, style, ent_d, ext_d in BEAT_SPECS:
        if t_min <= t < t_max:
            animate_sculpted_phrase(ent, t, style=style, t_min=t_min, t_max=t_max, ent_dur=ent_d, exit_dur=ext_d)
        else:
            set_tree_vis(ent["root"], False)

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
        for seam_t in (44.80, 52.60, 61.20):
            fr_s = int(round((seam_t - ACT3_START) * FPS))
            eval_dynamic_props(fr_s)
            va_s = float(v_al.outputs[0].default_value)
            vs_s = float(v_em.inputs["Strength"].default_value)
            print(f"[SEAM_AUDIT t={seam_t:5.2f}s] veilA={va_s:.3f} (expected <=0.45) emitStr={vs_s:.2f}", flush=True)
            if va_s > 0.45:
                all_ok = False
        print(f"=== ACT III V2 PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)

    elif MODE in ("stills", "hero"):
        if ONLY_SET is None and not SKIP_EXISTING:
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
            out_p = os.path.join(HERO_DIR, fname)
            if SKIP_EXISTING and is_valid_png_file(out_p):
                continue
            fr = int(round((ts_s - ACT3_START) * FPS))
            eval_dynamic_props(fr)
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            rendered_n += 1
            print(f"ACT3_V2_HERO t={ts_s:5.2f}s -> {fname} ({time.time()-t0:.1f}s elapsed)", flush=True)
        normalize_monotonic_mtimes(HERO_DIR)
        print(f"ACT3_V2_HERO_DONE ({rendered_n}) in {time.time()-t0:.1f}s", flush=True)

    elif MODE == "seq":
        is_chunk = (FRAME_START is not None) or (FRAME_END is not None)
        if ONLY_SET is None and (not is_chunk) and (not SKIP_EXISTING):
            for fn in os.listdir(SEQ_DIR):
                if fn.endswith(".png"):
                    try: os.remove(os.path.join(SEQ_DIR, fn))
                    except OSError: pass
        step_uniform = max(1, int(round(FPS / SEQ_FPS)))
        f_lo = max(1, FRAME_START) if FRAME_START is not None else step_uniform
        f_hi = min(TOTAL_FRAMES, FRAME_END) if FRAME_END is not None else TOTAL_FRAMES
        frames = list(range(f_lo, f_hi + 1, step_uniform))
        t0 = time.time()
        rendered_n = 0
        skipped_n = 0
        print(f"[ACT3_SEQ] Uniform {SEQ_FPS} FPS (step={step_uniform}/{FPS}f, range={f_lo}..{f_hi}), total={len(frames)} frames, out={SEQ_DIR}", flush=True)
        for idx_s, fr in enumerate(frames):
            prefix = f"{fr:03d}"
            if ONLY_SET is not None and prefix not in ONLY_SET:
                continue
            ts_s = ACT3_START + fr / float(FPS)
            fname = f"{prefix}_{ts_s:05.2f}s_f{fr:03d}.png"
            out_p = os.path.join(SEQ_DIR, fname)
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
                print(f"[ACT3_SEQ] rendered={rendered_n} skipped={skipped_n} total={len(frames)} ({prefix} {ts_s:.2f}s) | {el:.1f}s elapsed", flush=True)
        if not is_chunk:
            normalize_monotonic_mtimes(SEQ_DIR)
        print(f"ACT3_SEQ_DONE rendered={rendered_n} skipped={skipped_n} in {(time.time()-t0)/60:.2f}m", flush=True)
