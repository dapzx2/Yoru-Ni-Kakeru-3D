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
    clamp_roll_rad, eval_keyed_spline, orient_phrase_to_cam_lock, link_obj, set_tree_vis, make_pbr_mat,
    build_architectural_billboard, build_hyperreal_dawn_rooftop,
    build_sculpted_3d_phrase, animate_sculpted_phrase,
    build_mv_butterflies, animate_mv_butterflies,
    bake_audio_bass_driver, get_phrase_world_bbox, compute_dynamic_fstop,
    setup_cinema_camera_fcurves, attach_focus_anchor, build_subtitle_2d_compositor,
    build_popart_2d_beat_card,
    configure_render_engine, swap_image_node_file, purge_unused_images, enforce_eevee_no_dither,
    is_valid_png_file,
)
from act2_world import (
    clamp_billboard_struts_radial,
    build_calendar_rotunda,
    build_kanji_sanctuary,
    update_sanctuary_fluid,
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
WAV_PATH     = str(PROJ / "audio" / "audio_v3.wav")
RENDERS_DIR  = str(PROJ / "renders")
HERO_DIR     = str(PROJ / "renders" / "act2" / "hero")
SEQ_DIR      = str(PROJ / "renders" / "act2" / "sequence")
COMBINED_DIR = str(PROJ / "renders" / "combined")
FINAL_DIR    = str(PROJ / "renders" / "final")
for _d in (HERO_DIR, SEQ_DIR, COMBINED_DIR, FINAL_DIR):
    os.makedirs(_d, exist_ok=True)

CLIP_COUNTS = {
    nm: len([x for x in os.listdir(os.path.join(MV_CLIPS_DIR, nm)) if x.endswith(".jpg")])
    for nm in os.listdir(MV_CLIPS_DIR)
    if os.path.isdir(os.path.join(MV_CLIPS_DIR, nm))
}

ACT2_START = 22.20
ACT2_END   = 40.20
TOTAL_FRAMES = int(round((ACT2_END - ACT2_START) * FPS))  # 432 frames at 24fps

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

ACT2_SUB_KEYS = [
    "L03b2", "L04a", "L04b", "L05a", "L05b", "L06a", "L06b",
    "L07a", "L07b", "L08a", "L08b", "L09a", "L09b", "L09c", "L10a", "L10b",
]
comp = build_subtitle_2d_compositor(
    scene, SUB_DIR, ACT2_SUB_KEYS,
    glare_threshold=1.55, glare_size=7, glare_mix=-0.56, enable_light_wrap=False
)

col = scene.collection

# ---------------------------------------------------------------------------
# DUAL-RAY WORLD SHADER (BELL PARK DAWN EXR -> SHANGHAI BUND NIGHT EXR + PROCEDURAL SKY)
# ---------------------------------------------------------------------------
world = bpy.data.worlds.new("Act2DualRayHDRIWorld")
scene.world = world
world.use_nodes = True
wnt = world.node_tree
wnt.nodes.clear()
w_out = wnt.nodes.new("ShaderNodeOutputWorld")
w_lp  = wnt.nodes.new("ShaderNodeLightPath")
w_tc  = wnt.nodes.new("ShaderNodeTexCoord")
w_sep = wnt.nodes.new("ShaderNodeSeparateXYZ")
wnt.links.new(w_tc.outputs["Generated"], w_sep.inputs["Vector"])

w_mp = wnt.nodes.new("ShaderNodeMapping")
w_mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(-115.0))
wnt.links.new(w_tc.outputs["Generated"], w_mp.inputs["Vector"])
img_night = bpy.data.images.load(os.path.join(CC0_DIR, "hdris", "shanghai_bund_2k.exr"), check_existing=True)
img_dawn  = bpy.data.images.load(os.path.join(CC0_DIR, "hdris", "bell_park_dawn_2k.exr"), check_existing=True)
env_night = wnt.nodes.new("ShaderNodeTexEnvironment"); env_night.image = img_night
env_dawn  = wnt.nodes.new("ShaderNodeTexEnvironment"); env_dawn.image  = img_dawn
wnt.links.new(w_mp.outputs["Vector"], env_night.inputs["Vector"])
wnt.links.new(w_mp.outputs["Vector"], env_dawn.inputs["Vector"])
bg_ref_n = wnt.nodes.new("ShaderNodeBackground"); bg_ref_n.inputs["Strength"].default_value = 0.56
bg_ref_d = wnt.nodes.new("ShaderNodeBackground"); bg_ref_d.inputs["Strength"].default_value = 1.85
wnt.links.new(env_night.outputs["Color"], bg_ref_n.inputs["Color"])
wnt.links.new(env_dawn.outputs["Color"],  bg_ref_d.inputs["Color"])
mix_ref = wnt.nodes.new("ShaderNodeMixShader")
wnt.links.new(bg_ref_n.outputs["Background"], mix_ref.inputs[1])
wnt.links.new(bg_ref_d.outputs["Background"], mix_ref.inputs[2])

sky_map = wnt.nodes.new("ShaderNodeMapRange")
sky_map.clamp = True
sky_map.inputs["From Min"].default_value = 0.46
sky_map.inputs["From Max"].default_value = 0.68
sky_map.inputs["To Min"].default_value   = 0.0
sky_map.inputs["To Max"].default_value   = 1.0
wnt.links.new(w_sep.outputs["Z"], sky_map.inputs["Value"])

rmp_sky = wnt.nodes.new("ShaderNodeValToRGB")
rmp_sky.color_ramp.interpolation = 'EASE'
rmp_sky.color_ramp.elements[0].position = 0.00
rmp_sky.color_ramp.elements[0].color = (1.00, 0.48, 0.56, 1.0)
e_mid = rmp_sky.color_ramp.elements.new(0.42)
e_mid.color = (1.00, 0.78, 0.84, 1.0)
rmp_sky.color_ramp.elements[-1].position = 0.98
rmp_sky.color_ramp.elements[-1].color = (0.28, 0.56, 0.96, 1.0)
wnt.links.new(sky_map.outputs["Result"], rmp_sky.inputs["Fac"])

cld_mp = wnt.nodes.new("ShaderNodeMapping")
cld_mp.inputs["Scale"].default_value = (2.8, 2.8, 12.0)
wnt.links.new(w_tc.outputs["Generated"], cld_mp.inputs["Vector"])
cld_ns = wnt.nodes.new("ShaderNodeTexNoise")
cld_ns.inputs["Scale"].default_value = 3.2
cld_ns.inputs["Detail"].default_value = 6.0
cld_ns.inputs["Roughness"].default_value = 0.62
wnt.links.new(cld_mp.outputs["Vector"], cld_ns.inputs["Vector"])
cld_rmp = wnt.nodes.new("ShaderNodeValToRGB")
cld_rmp.color_ramp.elements[0].position = 0.52; cld_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
cld_rmp.color_ramp.elements[1].position = 0.82; cld_rmp.color_ramp.elements[1].color = (0.28, 0.28, 0.28, 1.0)
wnt.links.new(cld_ns.outputs["Fac"], cld_rmp.inputs["Fac"])

cld_mix = wnt.nodes.new("ShaderNodeMix"); cld_mix.data_type = 'RGBA'
cld_mix.inputs[7].default_value = (1.00, 0.94, 0.90, 1.0)
wnt.links.new(cld_rmp.outputs["Color"], cld_mix.inputs[0])
wnt.links.new(rmp_sky.outputs["Color"], cld_mix.inputs[6])

bg_cam = wnt.nodes.new("ShaderNodeBackground")
bg_cam.inputs["Strength"].default_value = 1.65
wnt.links.new(cld_mix.outputs[2], bg_cam.inputs["Color"])

# Pure Procedural Cobalt Twilight Reflection Environment for Sanctuary (ZERO foreign HDRI towers in water!)
bg_ref_sanc = wnt.nodes.new("ShaderNodeBackground")
bg_ref_sanc.inputs["Strength"].default_value = 0.85
wnt.links.new(cld_mix.outputs[2], bg_ref_sanc.inputs["Color"])

mix_sanc_ref = wnt.nodes.new("ShaderNodeMixShader")
mix_sanc_ref.inputs["Fac"].default_value = 0.0
wnt.links.new(mix_ref.outputs["Shader"],         mix_sanc_ref.inputs[1])
wnt.links.new(bg_ref_sanc.outputs["Background"], mix_sanc_ref.inputs[2])

mix_final = wnt.nodes.new("ShaderNodeMixShader")
wnt.links.new(w_lp.outputs["Is Camera Ray"],  mix_final.inputs["Fac"])
wnt.links.new(mix_sanc_ref.outputs["Shader"], mix_final.inputs[1])
wnt.links.new(bg_cam.outputs["Background"],   mix_final.inputs[2])
wnt.links.new(mix_final.outputs["Shader"],    w_out.inputs["Surface"])

# ---------------------------------------------------------------------------
# CINEMA CAMERA + LIGHT-LINKED ASYMMETRIC TYPO SCULPT RIG + REAL WORLD SUNS
# ---------------------------------------------------------------------------
cam_data = bpy.data.cameras.new("Act2CinemaCam")
cam_data.lens = 28.0
cam_data.sensor_width = 36.0
cam_data.clip_start = 0.05
cam_data.clip_end = 360.0
cam_data.dof.use_dof = True
cam_data.dof.aperture_fstop = 6.2
cam_data.dof.aperture_blades = 7
cam_data.dof.focus_distance = 8.0
cam_obj = bpy.data.objects.new("Act2CinemaCam", cam_data)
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

L_TYPO_KEY  = add_area_rig("TypoKey",  (-3.8, 3.2, -2.2), (math.radians(-26), math.radians(-50), 0), 0.90, 0.90, 340.0, (0.92, 0.96, 1.0))
L_TYPO_RIM  = add_area_rig("TypoRim",  ( 4.6, 0.4, -4.4), (math.radians( -8), math.radians(108), 0), 1.60, 1.20,  70.0, (1.00, 0.34, 0.66))
L_TYPO_WARM = add_area_rig("TypoWarm", ( 0.0,-3.2, -3.6), (math.radians( 36), 0, 0),                 1.00, 1.00,   0.0, (1.0, 0.78, 0.84))
for _tl in (L_TYPO_KEY, L_TYPO_RIM, L_TYPO_WARM):
    _tl.light_linking.receiver_collection = typo_col

ld_dsun = bpy.data.lights.new("WorldDawnSun", type='SUN')
ld_dsun.energy = 3.8; ld_dsun.color = (1.0, 0.78, 0.58); ld_dsun.angle = math.radians(3.6)
L_WORLD_DAWN_SUN = bpy.data.objects.new("WorldDawnSun", ld_dsun)
L_WORLD_DAWN_SUN.rotation_euler = Vector((0.55, 0.35, -0.76)).normalized().to_track_quat('-Z', 'Y').to_euler()
L_WORLD_DAWN_SUN.visible_glossy = False
link_obj(L_WORLD_DAWN_SUN, col)

ld_moon = bpy.data.lights.new("WorldMoonSun", type='SUN')
ld_moon.energy = 2.6; ld_moon.color = (0.62, 0.78, 1.0); ld_moon.angle = math.radians(3.4)
L_WORLD_MOON = bpy.data.objects.new("WorldMoonSun", ld_moon)
L_WORLD_MOON.rotation_euler = Vector((0.48, 0.36, -0.78)).normalized().to_track_quat('-Z', 'Y').to_euler()
L_WORLD_MOON.visible_glossy = False
link_obj(L_WORLD_MOON, col)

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
# BUILD ALL ACT II V3 ENVIRONMENTS & PERMANENT ARCHITECTURAL MV BILLBOARDS
# ---------------------------------------------------------------------------
# A. Seam Zone 3 Dawn Rooftop (exact match to Act I 22.20s -> eclipse plunge 23.60..25.12s)
sky_root = build_hyperreal_dawn_rooftop(col, CC0_DIR, tex_assets_dir=TEX_DIR, y_center=100.0)
_dawn_bounce_light = next((o.data for o in sky_root.children_recursive if o.name == "DawnSkyBounce" and o.type == 'LIGHT'), None)
_dawn_sil_mat  = bpy.data.materials.get("DawnSkylineSil")
_dawn_sil_bsdf = _dawn_sil_mat.node_tree.nodes.get("Principled BSDF") if _dawn_sil_mat else None
_dawn_sil_brick = next((n for n in _dawn_sil_mat.node_tree.nodes if n.type == 'TEX_BRICK'), None) if _dawn_sil_mat else None

mat_dawn_nb = make_pbr_mat(
    "Act2RoofNeighborMat", (0.68, 0.58, 0.68, 1.0), metallic=0.06, roughness=0.84, coat=0.0,
    emission=(0.82, 0.64, 0.72, 1.0), emission_str=0.32
)
_dawn_nb_bsdf = mat_dawn_nb.node_tree.nodes["Principled BSDF"]

def _build_roof_tower(grp_name, bb_name, bldg_name, clip_dir, loc, bldg_loc, rot_deg, spill_col):
    grp = bpy.data.objects.new(grp_name, None)
    link_obj(grp, col); grp.parent = sky_root
    bb = build_architectural_billboard(
        bb_name, col, w=5.8, h=3.26,
        image_path=os.path.join(MV_CLIPS_DIR, clip_dir, "f_0001.jpg"),
        truss_style='rooftop_tower', leg_height=3.4, emission_strength=0.95,
        spill_color=spill_col, spill_energy=68.0, parent=grp, palette='dawn'
    )
    bb["root"].location = loc
    bb["root"].rotation_euler = (0.0, 0.0, math.radians(rot_deg))
    bm_b = bmesh.new(); bmesh.ops.create_cube(bm_b, size=1.0)
    for v in bm_b.verts: v.co.x *= 7.2; v.co.y *= 5.6; v.co.z *= 12.5
    mb = bpy.data.meshes.new(bldg_name + "M"); bm_b.to_mesh(mb); bm_b.free()
    ob = bpy.data.objects.new(bldg_name, mb)
    ob.location = bldg_loc; ob.rotation_euler = (0.0, 0.0, math.radians(rot_deg))
    ob.data.materials.append(mat_dawn_nb)
    link_obj(ob, col); ob.parent = grp
    return bb

bb_roof_left = _build_roof_tower(
    "Act2RoofLeftGrp", "Act2RoofTowerL", "Act2RoofBldgL", "act2_1",
    (-16.50, 138.0, 3.60), (-17.00, 139.6, -7.80), 20.0, (1.0, 0.56, 0.48)
)
bb_roof_right = _build_roof_tower(
    "Act2RoofRightGrp", "Act2RoofTowerR", "Act2RoofBldgR", "act2_1",
    (26.50, 136.5, 4.60), (27.30, 138.0, -7.40), -28.0, (1.0, 0.58, 0.52)
)

# Cleaned Dawn Rooftop Butterflies (lowered top butterfly height + banked angles -> ZERO top-edge clip on Frame 14 & ZERO edge-on line!)
roof_butterflies = build_mv_butterflies(col, sky_root, [
    {"pos": (-5.2, 101.8, 2.8), "scale": 0.24, "yaw":  34, "pitch": 32, "phase": 0.4, "freq": 3.4, "drift": ( 0.14, 0.18, 0.14)},
    {"pos": ( 4.8, 101.2, 2.3), "scale": 0.28, "yaw": -30, "pitch": 28, "phase": 1.7, "freq": 3.9, "drift": (-0.10, 0.16, 0.14)},
    {"pos": (-6.4, 107.6, 4.4), "scale": 0.28, "yaw":  32, "pitch": 32, "phase": 2.9, "freq": 3.6, "drift": ( 0.12, 0.20, 0.14)},
    {"pos": ( 7.2, 107.6, 4.1), "scale": 0.34, "yaw": -26, "pitch": 30, "phase": 4.0, "freq": 4.1, "drift": (-0.08, 0.15, 0.14)},
    {"pos": ( 0.4, 111.5, 4.7), "scale": 0.34, "yaw":  28, "pitch": 32, "phase": 5.2, "freq": 3.5, "drift": ( 0.10, 0.18, 0.14)},
    {"pos": ( 6.4, 112.8, 5.1), "scale": 0.34, "yaw": -26, "pitch": 30, "phase": 0.9, "freq": 3.8, "drift": (-0.08, 0.16, 0.14)},
], prefix="MVBflyRoof")

# B. Zone 4 Widened 58m-Diameter Calendar Rotunda (Center (0, 165), Radius 29.0m -> flush with Kanji Portal at Y=194m!)
# Outer perimeter LED billboards sit far back in shallow-DoF bokeh behind sharp foreground 3D lyrics!
ROT_CY = 165.0
ROT_R  = 29.0
rot_info = build_calendar_rotunda(col, CC0_DIR, TEX_DIR, cy_center=ROT_CY, radius=ROT_R)
cal_root = rot_info["root"]
bay_centers = rot_info["bay_centers"]

def _mount_rotunda_billboard(name, bay_idx, clip_dir, spill_col, z_h=2.75):
    am, rad_v, _, _ = bay_centers[bay_idx]
    pos_b = Vector((0.0, ROT_CY, z_h)) + rad_v * (ROT_R - 1.38)
    bb = build_architectural_billboard(
        name, col, w=6.40, h=3.60,
        image_path=os.path.join(MV_CLIPS_DIR, clip_dir, "f_0001.jpg"),
        truss_style='facade_bracket', emission_strength=0.88,
        spill_color=spill_col, spill_energy=155.0, parent=cal_root
    )
    bb["root"].location = pos_b
    bb["root"].rotation_euler = (0.0, 0.0, -am)
    clamp_billboard_struts_radial(bb, 0.0, ROT_CY, r_limit=ROT_R - 0.18)
    return bb

# Bay 11 (-101.25 deg West-SW), Bay 3 (+78.75 deg East-NE), Bay 14 (-33.75 deg North-NW) on distant R=29m perimeter!
bb_rot_W  = _mount_rotunda_billboard("BBRotWest", 11, "act2_2", (0.34, 0.46, 1.0), z_h=2.75)
bb_rot_E  = _mount_rotunda_billboard("BBRotEast",  3, "act2_3", (0.76, 0.24, 0.72), z_h=2.75)
bb_rot_NW = _mount_rotunda_billboard("BBRotNW",   14, "act2_4", (0.78, 0.22, 0.64), z_h=2.85)

# C. Zone 5 Widened Crimson Kanji Cathedral (Y=194..248) + Cobalt Sanctuary & REAL 3D Fluid Engine (Center 0, 274)
SANC_CY = 274.0
vault_info = build_kanji_sanctuary(col, CC0_DIR, TEX_DIR, y_start=194.0, y_vault_end=248.0, cy_sanc=SANC_CY)
vault_root = vault_info["root"]

bb_sanc_grp = bpy.data.objects.new("BBSancGroup", None)
link_obj(bb_sanc_grp, col); bb_sanc_grp.parent = vault_root
bb_sanc_R = build_architectural_billboard(
    "BBAct2SancR", col, w=6.20, h=3.48,
    image_path=os.path.join(MV_CLIPS_DIR, "act2_5", "f_0001.jpg"),
    truss_style='rooftop_tower', leg_height=2.6, emission_strength=0.88,
    spill_color=(0.45, 0.56, 1.0), spill_energy=135.0, parent=bb_sanc_grp
)
bb_sanc_R["root"].location = (15.20, 276.5, 3.85)
bb_sanc_R["root"].rotation_euler = (0.0, 0.0, math.radians(-54.0))
bm_sp = bmesh.new(); bmesh.ops.create_cube(bm_sp, size=1.0)
for v in bm_sp.verts: v.co.x *= 6.2; v.co.y *= 2.5; v.co.z *= 1.30
m_sp = bpy.data.meshes.new("BBSancPodiumM"); bm_sp.to_mesh(m_sp); bm_sp.free()
o_sp = bpy.data.objects.new("BBSancPodium", m_sp)
o_sp.location = (15.70, 276.9, -1.55)
o_sp.rotation_euler = (0.0, 0.0, math.radians(-54.0))
o_sp.data.materials.append(make_pbr_mat("BBSancPodiumMat", (0.018, 0.024, 0.088, 1.0), metallic=0.35, roughness=0.42, coat=0.45))
link_obj(o_sp, col); o_sp.parent = bb_sanc_grp

# Cleanly scaled Sanctuary butterflies in open upper sky ONLY (removed distant speck butterflies causing stray cyan dots on Frames 23-24!)
sanc_butterflies = build_mv_butterflies(col, vault_root, [
    {"pos": (-4.8, 260.5, 4.9), "scale": 0.42, "yaw":  28, "pitch": 28, "phase": 0.3, "freq": 3.5, "drift": ( 0.06, 0.10, 0.08)},
    {"pos": ( 5.8, 262.8, 5.4), "scale": 0.40, "yaw": -28, "pitch": 26, "phase": 1.6, "freq": 3.9, "drift": (-0.05, 0.10, 0.08)},
], prefix="Act2BflySanc")

# ---------------------------------------------------------------------------
# AUTOMATED 3D BILLBOARD RADIAL & FLOOR CLEARANCE AUDIT
# ---------------------------------------------------------------------------
bpy.context.view_layer.update()
def _world_verts(root_obj):
    pts = []
    def _rec(o):
        if o.type == 'MESH' and len(o.data.vertices) > 0:
            mw = o.matrix_world
            pts.extend([mw @ v.co for v in o.data.vertices])
        for ch in o.children: _rec(ch)
    _rec(root_obj)
    return pts

for _bb_nm, _bb_obj in (
    ("BBRotWest", bb_rot_W["root"]),
    ("BBRotEast", bb_rot_E["root"]),
    ("BBRotNW",   bb_rot_NW["root"]),
):
    _pts = _world_verts(_bb_obj)
    _rmax = max(math.hypot(p.x, p.y - ROT_CY) for p in _pts)
    _zmin = min(p.z for p in _pts)
    print(f"[AUDIT] {_bb_nm} R_max={_rmax:.2f}m (limit {ROT_R-0.12:.2f}m) Z_min={_zmin:.2f}m", flush=True)
    assert _rmax < ROT_R - 0.10, f"FAIL: {_bb_nm} pierces circular rotunda wall (R_max={_rmax:.2f})!"
    assert _zmin > -2.15, f"FAIL: {_bb_nm} clips floor (Z_min={_zmin:.2f})!"

_sr_pts = _world_verts(bb_sanc_R["root"])
_sr_zmin = min(p.z for p in _sr_pts)
print(f"[AUDIT] BBAct2SancR Z_min={_sr_zmin:.2f}m", flush=True)
assert _sr_zmin > -2.15, f"FAIL: BBAct2SancR clips floor (Z_min={_sr_zmin:.2f})!"

# ---------------------------------------------------------------------------
# CAMERA TRANSITION VEIL (ECLIPSE DIVE 24.84..25.40s + SOFT FINALE DISSOLVE 40.06..40.20s)
# ---------------------------------------------------------------------------
bm_fl = bmesh.new(); bmesh.ops.create_grid(bm_fl, x_segments=1, y_segments=1, size=2.0)
uv_fl = bm_fl.loops.layers.uv.new("UVMap")
for f in bm_fl.faces:
    for lp in f.loops:
        lp[uv_fl].uv = ((lp.vert.co.x + 1.0) * 0.5, (lp.vert.co.y + 1.0) * 0.5)
m_fl = bpy.data.meshes.new("Act2CamVeilM"); bm_fl.to_mesh(m_fl); bm_fl.free()
veil_quad = bpy.data.objects.new("Act2CamVeil", m_fl)
veil_quad.location = (0.0, 0.0, -0.35)
link_obj(veil_quad, col); veil_quad.parent = cam_obj
mat_veil = bpy.data.materials.new("Act2CamVeilMat")
mat_veil.use_nodes = True
if hasattr(mat_veil, "surface_render_method"):
    mat_veil.surface_render_method = 'BLENDED'
vnt = mat_veil.node_tree; vnt.nodes.clear()
v_out = vnt.nodes.new("ShaderNodeOutputMaterial")
v_em  = vnt.nodes.new("ShaderNodeEmission")
v_tr  = vnt.nodes.new("ShaderNodeBsdfTransparent")
v_mx  = vnt.nodes.new("ShaderNodeMixShader")
v_al  = vnt.nodes.new("ShaderNodeValue"); v_al.outputs[0].default_value = 0.0
v_rad_on = vnt.nodes.new("ShaderNodeValue"); v_rad_on.outputs[0].default_value = 1.0

v_tc  = vnt.nodes.new("ShaderNodeTexCoord")
v_sub = vnt.nodes.new("ShaderNodeVectorMath"); v_sub.operation = 'SUBTRACT'; v_sub.inputs[1].default_value = (0.50, 0.45, 0.0)
v_scl = vnt.nodes.new("ShaderNodeVectorMath"); v_scl.operation = 'MULTIPLY'; v_scl.inputs[1].default_value = (1.45, 2.05, 1.0)
w_len = vnt.nodes.new("ShaderNodeVectorMath"); w_len.operation = 'LENGTH'
v_rmp = vnt.nodes.new("ShaderNodeValToRGB")
v_rmp.color_ramp.interpolation = 'EASE'
v_rmp.color_ramp.elements[0].position = 0.00; v_rmp.color_ramp.elements[0].color = (0.94, 0.14, 0.46, 1.0)
vr1 = v_rmp.color_ramp.elements.new(0.32);    vr1.color = (0.28, 0.08, 0.42, 1.0)
v_rmp.color_ramp.elements[-1].position = 0.95; v_rmp.color_ramp.elements[-1].color = (0.014, 0.028, 0.115, 1.0)

v_cmix = vnt.nodes.new("ShaderNodeMix"); v_cmix.data_type = 'RGBA'
v_cmix.inputs[6].default_value = (0.008, 0.012, 0.044, 1.0)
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
# ALL 15 WORLD-ANCHORED 3D SCULPTED LYRIC PHRASES (L04a..L10b)
# Exact timings aligned to FLAC (OFF = -106.10s, matching lyrics.json + 0.10s)
# ---------------------------------------------------------------------------
OFF = -106.10
def ts(ft): return round(ft + OFF, 2)

# Seam-Bridge Carryover Phrase from Act I (exact p_L03b_2 "you na" in unified Serif Italic!)
p_L03b_2_seam = build_sculpted_3d_phrase(
    "L03b2", typo_col,
    words_data=[{"text": "you na", "start": ts(127.34), "end": ts(128.12)}],
    font_obj=FONT_SERIF, id_text="jatuh cinta", font_id=FONT_SANS,
    size=1.08, id_size=0.700, extrude=0.145, bevel=0.0,
    front_lit=(0.008, 0.068, 0.190, 1.0), front_dim=(0.018, 0.052, 0.138, 1.0),
    side_metal_col=(0.96, 0.97, 1.0, 1.0), side_rough=0.10, side_metallic=0.95,
    tracking=1.06, id_dark=True, lit_emit_cap=0.05, italic_shear=0.18
)
p_L03b_2_seam["root"].location = (3.55, 109.20, 7.12)
orient_phrase_to_cam_lock(
    p_L03b_2_seam["root"],
    Vector((2.75, 100.70, 2.77)), Vector((3.60, 109.20, 7.31)), 0.0,
    extra_yaw_deg=-5.0, extra_pitch_deg=-2.0
)

p_L04a = build_sculpted_3d_phrase(
    "L04a", typo_col,
    words_data=[
        {"text": "Sonna", "start": ts(128.32), "end": ts(128.86)},
        {"text": "kao",   "start": ts(128.86), "end": ts(129.36)},
        {"text": "ga",    "start": ts(129.36), "end": ts(129.64)},
    ],
    font_obj=FONT_SERIF, id_text="Wajah yang", font_id=FONT_SANS,
    size=0.84, id_size=0.490, extrude=0.132, bevel=0.0,
    front_lit=(0.012, 0.056, 0.175, 1.0), front_dim=(0.018, 0.044, 0.125, 1.0),
    side_metal_col=(0.98, 0.90, 0.94, 1.0), side_rough=0.22, side_metallic=0.88,
    tracking=1.05, id_dark=True, lit_emit_cap=0.03
)
for _ce4 in p_L04a["chars"]:
    _ce4["bsdf"].inputs["Coat Roughness"].default_value = 0.24
if "SideMetal_L04a" in bpy.data.materials:
    bpy.data.materials["SideMetal_L04a"].node_tree.nodes["Principled BSDF"].inputs["Coat Roughness"].default_value = 0.24

# Evenly illuminated Coral-Rose #FF6B8B hue so "da" matches "kirai" brightness identically over purple dusk sky!
p_L04b = build_sculpted_3d_phrase(
    "L04b", typo_col,
    words_data=[
        {"text": "kirai", "start": ts(129.64), "end": ts(130.38)},
        {"text": "da",    "start": ts(130.38), "end": ts(130.68)},
    ],
    font_obj=FONT_SERIF, id_text="kubenci seperti itu", font_id=FONT_SANS,
    size=1.00, id_size=0.560, extrude=0.132, bevel=0.0,
    front_lit=(1.00, 0.26, 0.40, 1.0), front_dim=(1.00, 0.26, 0.40, 1.0),
    side_metal_col=(0.24, 0.035, 0.080, 1.0), side_rough=0.24, side_metallic=0.84,
    tracking=1.08, word_space=1.22, id_dark=False, lit_emit_cap=1.42, italic_shear=0.18
)
for _ce4b in p_L04b["chars"]:
    _ce4b["bsdf"].inputs["Coat Roughness"].default_value = 0.42
    _ce4b["bsdf"].inputs["Roughness"].default_value = 0.50
if "SideMetal_L04b" in bpy.data.materials:
    bpy.data.materials["SideMetal_L04b"].node_tree.nodes["Principled BSDF"].inputs["Coat Roughness"].default_value = 0.28

p_L05a = build_sculpted_3d_phrase(
    "L05a", typo_col,
    words_data=[
        {"text": "Shinjite", "start": ts(131.64), "end": ts(132.42)},
        {"text": "itai",     "start": ts(132.42), "end": ts(132.60)},
        {"text": "kedo",     "start": ts(132.60), "end": ts(132.86)},
    ],
    font_obj=FONT_SERIF, id_text="Ingin kupercaya", font_id=FONT_SANS,
    size=0.70, id_size=0.500, extrude=0.128, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.94, 0.96, 1.0, 1.0),
    side_metal_col=(0.045, 0.125, 0.340, 1.0), side_rough=0.15, side_metallic=0.92,
    tracking=1.04, word_space=1.20, lit_emit_cap=1.75
)

p_L05b = build_sculpted_3d_phrase(
    "L05b", typo_col,
    words_data=[
        {"text": "shinjirenai", "start": ts(132.86), "end": ts(133.44)},
        {"text": "koto",        "start": ts(133.44), "end": ts(133.72)},
    ],
    font_obj=FONT_SANS, id_text="namun tak bisa", font_id=FONT_SANS,
    size=0.62, id_size=0.550, extrude=0.092, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.94, 0.96, 1.0, 1.0),
    side_metal_col=(0.06, 0.10, 0.30, 1.0), side_rough=0.16, side_metallic=0.90,
    chrome_front=False, tracking=1.13, word_space=2.10, lit_emit_cap=1.78
)

# Crisp Graphic Unlit Midnight-Indigo Ink Face + pure-white 3D rim over Vivid Sakura-Coral & Cyan Pop-Art card (ZERO welded "tt" or specular wash!)
p_L06a = build_sculpted_3d_phrase(
    "L06a", typo_col,
    words_data=[
        {"text": "Sonna no",     "start": ts(133.72), "end": ts(134.26)},
        {"text": "dou shitatte", "start": ts(134.26), "end": ts(134.94)},
    ],
    font_obj=FONT_SANS, id_text="Hal semacam itu", font_id=FONT_SANS,
    size=0.56, id_size=0.500, extrude=0.088, bevel=0.0,
    front_lit=(0.008, 0.012, 0.055, 1.0), front_dim=(0.010, 0.014, 0.068, 1.0),
    side_metal_col=(1.00, 0.99, 1.00, 1.0), side_rough=0.22, side_metallic=0.35,
    tracking=1.20, word_space=2.10, lit_emit_cap=0.0
)
for _ce6a in p_L06a["chars"]:
    _nt6 = _ce6a["bsdf"].id_data
    _o6 = next(n for n in _nt6.nodes if n.type == 'OUTPUT_MATERIAL')
    _e6 = _nt6.nodes.new("ShaderNodeEmission"); _e6.inputs["Color"].default_value = (0.006, 0.010, 0.052, 1.0); _e6.inputs["Strength"].default_value = 1.0
    _nt6.links.new(_e6.outputs["Emission"], _o6.inputs["Surface"])
if "SideMetal_L06a" in bpy.data.materials:
    _sm6a = bpy.data.materials["SideMetal_L06a"].node_tree.nodes["Principled BSDF"]
    _sm6a.inputs["Emission Color"].default_value = (1.0, 0.99, 1.0, 1.0)
    _sm6a.inputs["Emission Strength"].default_value = 0.55

p_L06b = build_sculpted_3d_phrase(
    "L06b", typo_col,
    words_data=[{"text": "kitto", "start": ts(134.94), "end": ts(135.36)}],
    font_obj=FONT_SERIF, id_text="pastilah...", font_id=FONT_SANS,
    size=1.00, id_size=0.520, extrude=0.138, bevel=0.0,
    front_lit=(1.00, 0.22, 0.36, 1.0), front_dim=(0.92, 0.18, 0.30, 1.0),
    side_metal_col=(0.30, 0.040, 0.095, 1.0), side_rough=0.22, side_metallic=0.86,
    tracking=1.06, lit_emit_cap=1.18, italic_shear=0.18
)
for _ce6b in p_L06b["chars"]:
    _ce6b["bsdf"].inputs["Coat Roughness"].default_value = 0.24
if "SideMetal_L06b" in bpy.data.materials:
    bpy.data.materials["SideMetal_L06b"].node_tree.nodes["Principled BSDF"].inputs["Coat Roughness"].default_value = 0.24

p_L07a = build_sculpted_3d_phrase(
    "L07a", typo_col,
    words_data=[
        {"text": "Korekara", "start": ts(135.36), "end": ts(136.08)},
        {"text": "datte",    "start": ts(136.08), "end": ts(136.48)},
    ],
    font_obj=FONT_SANS, id_text="Ke depannya pun", font_id=FONT_SANS,
    size=0.60, id_size=0.530, extrude=0.094, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.94, 0.96, 1.0, 1.0),
    side_metal_col=(0.048, 0.130, 0.340, 1.0), side_rough=0.16, side_metallic=0.90,
    tracking=1.13, word_space=2.05, lit_emit_cap=1.78
)

p_L07b = build_sculpted_3d_phrase(
    "L07b", typo_col,
    words_data=[
        {"text": "ikutsu mo", "start": ts(136.48), "end": ts(136.94)},
        {"text": "atte",      "start": ts(136.94), "end": ts(137.24)},
    ],
    font_obj=FONT_SERIF, id_text="akan ada begitu banyak", font_id=FONT_SANS,
    size=0.74, id_size=0.520, extrude=0.128, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.94, 0.96, 1.0, 1.0),
    side_metal_col=(0.24, 0.065, 0.28, 1.0), side_rough=0.14, side_metallic=0.92,
    chrome_front=False, tracking=1.04, word_space=1.18, lit_emit_cap=1.78
)

# Corrected Indonesian subtitle "Setiap kali itu, kau marah" + Brightened #FF6B8B / warm rose-white high-contrast hue!
p_L08a = build_sculpted_3d_phrase(
    "L08a", typo_col,
    words_data=[
        {"text": "Sono tanbi", "start": ts(137.24), "end": ts(137.84)},
        {"text": "okotte",     "start": ts(137.84), "end": ts(138.30)},
    ],
    font_obj=FONT_SANS, id_text="Setiap kali itu, kau marah", font_id=FONT_SANS,
    size=0.68, id_size=0.500, extrude=0.126, bevel=0.0,
    front_lit=(1.00, 0.26, 0.40, 1.0), front_dim=(0.98, 0.68, 0.76, 1.0),
    side_metal_col=(0.28, 0.035, 0.090, 1.0), side_rough=0.20, side_metallic=0.88,
    tracking=1.04, word_space=1.40, lit_emit_cap=1.22
)
for _ce8a in p_L08a["chars"]:
    _ce8a["bsdf"].inputs["Coat Roughness"].default_value = 0.22

p_L08b = build_sculpted_3d_phrase(
    "L08b", typo_col,
    words_data=[
        {"text": "naite",  "start": ts(138.30), "end": ts(138.64)},
        {"text": "iku no", "start": ts(138.64), "end": ts(139.08)},
    ],
    font_obj=FONT_SERIF, id_text="lalu menangis", font_id=FONT_SANS,
    size=0.76, id_size=0.540, extrude=0.132, bevel=0.0,
    front_lit=(0.98, 0.99, 1.0, 1.0), front_dim=(0.90, 0.94, 1.0, 1.0),
    side_metal_col=(0.045, 0.120, 0.340, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.04, word_space=1.18, lit_emit_cap=1.62, italic_shear=0.18
)

# Radiant Luminous Pure-Ivory 3D Serif + Deep Metallic Cyan-Indigo Bevels over 52mm Reflective Dark-Glass Bridge Corridor (Frame 22 -> ZERO polka-dot redundancy!)
p_L09a = build_sculpted_3d_phrase(
    "L09a", typo_col,
    words_data=[
        {"text": "Soredemo", "start": ts(139.22), "end": ts(139.68)},
        {"text": "kitto",    "start": ts(139.68), "end": ts(140.14)},
    ],
    font_obj=FONT_SERIF, id_text="Meski begitu pasti", font_id=FONT_SANS,
    size=0.53, id_size=0.500, extrude=0.090, bevel=0.0,
    front_lit=(1.00, 0.995, 1.00, 1.0), front_dim=(0.92, 0.96, 1.00, 1.0),
    side_metal_col=(0.06, 0.28, 0.58, 1.0), side_rough=0.16, side_metallic=0.88,
    tracking=1.04, word_space=1.24, lit_emit_cap=1.95
)

p_L09b = build_sculpted_3d_phrase(
    "L09b", typo_col,
    words_data=[
        {"text": "itsuka wa", "start": ts(140.14), "end": ts(140.62)},
        {"text": "kitto,",    "start": ts(140.62), "end": ts(141.06)},
    ],
    font_obj=FONT_SANS, id_text="suatu hari nanti", font_id=FONT_SANS,
    size=0.72, id_size=0.560, extrude=0.132, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.92, 0.94, 1.0, 1.0),
    side_metal_col=(0.36, 0.050, 0.165, 1.0), side_rough=0.13, side_metallic=0.92,
    chrome_front=False, tracking=1.04, word_space=1.40, lit_emit_cap=1.65
)

p_L09c = build_sculpted_3d_phrase(
    "L09c", typo_col,
    words_data=[
        {"text": "bokura wa", "start": ts(141.06), "end": ts(141.56)},
        {"text": "kitto",     "start": ts(141.56), "end": ts(142.06)},
    ],
    font_obj=FONT_SANS, id_text="kita berdua pasti", font_id=FONT_SANS,
    size=0.68, id_size=0.520, extrude=0.128, bevel=0.0,
    front_lit=(1.0, 0.98, 1.0, 1.0), front_dim=(0.92, 0.94, 1.0, 1.0),
    side_metal_col=(0.14, 0.10, 0.36, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.04, word_space=1.40, lit_emit_cap=1.65
)

p_L10a = build_sculpted_3d_phrase(
    "L10a", typo_col,
    words_data=[
        {"text": "Wakariaeru", "start": ts(142.06), "end": ts(143.38)},
        {"text": "sa,",        "start": ts(143.38), "end": ts(143.66)},
    ],
    font_obj=FONT_SERIF, id_text="Akan saling mengerti,", font_id=FONT_SANS,
    size=0.70, id_size=0.510, extrude=0.130, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.94, 0.96, 1.0, 1.0),
    side_metal_col=(0.10, 0.22, 0.48, 1.0), side_rough=0.12, side_metallic=0.94,
    tracking=1.04, word_space=1.22, lit_emit_cap=1.78, add_soft_scrim=True, scrim_alpha=0.50
)

p_L10b = build_sculpted_3d_phrase(
    "L10b", typo_col,
    words_data=[
        {"text": "shinjiteru", "start": ts(143.66), "end": ts(145.12)},
        {"text": "yo",         "start": ts(145.12), "end": ts(146.04)},
    ],
    font_obj=FONT_SERIF, id_text="aku percaya itu", font_id=FONT_SANS,
    size=0.64, id_size=0.450, extrude=0.120, bevel=0.0,
    front_lit=(1.0, 0.98, 0.99, 1.0), front_dim=(0.94, 0.92, 0.98, 1.0),
    side_metal_col=(0.48, 0.14, 0.30, 1.0), side_rough=0.12, side_metallic=0.94,
    tracking=1.05, word_space=1.28, lit_emit_cap=1.78, italic_shear=0.18,
    add_soft_scrim=True, scrim_alpha=0.54, scrim_pad=(0.72, 0.48)
)

# ---------------------------------------------------------------------------
# DIVERSE NON-REDUNDANT 12-TECHNIQUE CINEMA CAMERA CHOREOGRAPHY
# (ZERO straight corridor rail AND ZERO 360-orbit spam! Every beat has its own distinct cinema move!)
#   1. 22.20-23.60s : Lateral Crab Truck Left across Dawn Rooftop (exact Act I seam at 22.20s!)
#   2. 23.60-25.12s : Vertical Boom-Dive Plunge over Rooftop Ledge into Twilight Eclipse
#   3. 25.14-26.76s : Low Worm's-Eye Pedestal Rise inside 44m Calendar Rotunda
#   4. 26.76-27.64s : Anchored Whip-Pan Snap (~85 deg horizontal pivot onto West MV Bay!)
#   5. 27.64-28.76s : Diagonal Canted Dutch Track (-15 deg roll upward-right)
#   6. 28.76-29.32s : Hitchcock Vertigo Dolly-Zoom (pull BACK while zooming 23mm -> 44mm on crimson "kitto"!)
#   7. 29.32-30.38s : Reverse Dolly-Out Reveal pulling backward away from East MV Bay!
#   8. 30.38-31.18s : High 60-deg Bird's-Eye Overhead Crane Drift over glowing compass floor!
#   9. 31.18-33.04s : Jib Swoop Down to NW MV Bay -> Lateral Slide Reveal into Kanji Portal!
#  10. 33.04-35.00s : 52mm Telephoto Compression Lateral Slider across crimson Kanji Cathedral piers -> Low Tilt-Up!
#  11. 35.00-37.56s : Wide Open Sanctuary Breathing Steadicam Glide past colonnade & Right MV
#  12. 37.56-40.20s : THE ONE DEDICATED HERO ORBIT (110 deg around falling ruby liquid sphere) ->
#                     50mm Macro Low-Waterline Glide across 3D Splash Crown, Droplets & Worthington Jet!
# ---------------------------------------------------------------------------
# Compute exact West/East/NW Rotunda bay look anchors from bay_centers
def _bay_pt(bi, r_off, z):
    _, rad_v, _, _ = bay_centers[bi]
    p = Vector((0.0, ROT_CY, z)) + rad_v * r_off
    return (round(p.x, 3), round(p.y, 3), round(p.z, 3))

# Bay 11 (-101.25 deg, West-SW): rad_v ~ (-0.981, -0.195), wall at (-21.6, 165.7)
# Bay  3 (+78.75 deg, East-NE):  rad_v ~ (+0.981, +0.195), wall at (+21.6, 174.3)
# Bay 13 (-56.25 deg, NW):       rad_v ~ (-0.831, +0.556), wall at (-18.3, 182.2)

CAM_POS_KEYS = [
    # 0. Pre-seam Act I ghost tangent anchor (21.44s -> 22.20s) + silky continuous linear-eased crab transition (ZERO pause & ZERO whip-jerk!)
    (21.44, ( 3.15, 102.00,  2.68), 'smooth'),
    (22.20, ( 2.35,  99.40,  2.86), 'lin'),
    (22.55, ( 0.45,  99.65,  2.96), 'lin'),
    (22.88, (-1.80, 100.10,  3.05), 'smooth'),
    (23.50, (-4.10, 100.80,  3.12), 'smooth'),
    # 2. Twilight Eclipse Pull + Vertical Boom-Dive over Rooftop Parapet!
    (24.15, (-2.60, 103.50,  2.95), 'smooth'),
    (24.72, (-0.50, 107.80,  0.40), 'smooth'),
    (25.10, ( 0.00, 110.20, -4.40), 'cut'),
    # 3. Low Worm's-Eye Pedestal Rise in Calendar Rotunda (L05a)
    (25.14, ( 0.80, 155.80, -1.42), 'smooth'),
    (26.05, ( 0.60, 157.80,  0.35), 'smooth'),
    (26.68, ( 0.50, 159.40,  1.85), 'whip'),   # Fast Whip-Pan pivot into Bay 11 West!
    # 4. Anchored Whip-Pan Snap onto West MV Bay 11 (L05b: camera pivots ~85 deg, 27mm lens keeps ONLY Bay 11 in frame!)
    (26.94, (-2.80, 168.40,  2.25), 'smooth'),
    (27.54, (-3.30, 169.10,  2.32), 'smooth'),
    # 5. Diagonal Canted Dutch Track (L06a: silky controlled diagonal glide -> tack-sharp lyrics!)
    (27.84, (-4.40, 164.60,  1.45), 'smooth'),
    (28.58, (-2.60, 166.20,  2.45), 'smooth'),
    # 6. Hitchcock Vertigo Dolly-Zoom on Crimson "kitto" (strict symmetric X=0.00 lock across 28.86..29.26 -> ZERO spline drift!)
    (28.86, ( 0.00, 165.40,  2.05), 'lin'),
    (29.08, ( 0.00, 163.45,  2.05), 'lin'),
    (29.26, ( 0.00, 161.80,  2.05), 'whip'),   # Pure backward dolly while lens zooms 23->44mm!
    # 7. Reverse Dolly-Out Reveal away from East MV Bay 3 (L07a: settles cleanly by 29.42s -> tack-sharp 29.57s!)
    (29.42, ( 6.90, 172.20,  2.46), 'smooth'),
    (30.28, ( 4.40, 171.60,  2.58), 'smooth'),
    # 8. High 48-deg Bird's-Eye Overhead Crane -> Continuous Whip-Pan straight into Crimson Corridor (ZERO dark gap!)
    (30.56, (-1.80, 160.20,  9.20), 'smooth'),
    (31.04, ( 0.60, 165.40,  7.40), 'smooth'), # Seamless continuous sweep downward-forward into red corridor!
    (31.24, ( 1.32, 172.30,  2.52), 'smooth'), # Already settled cleanly inside vibrant crimson corridor before 31.32s!
    # 9. Jib Swoop into Crimson NW MV Bay 14 -> Lateral Slide into Kanji Portal (L08b)
    (31.46, ( 1.24, 172.65,  2.46), 'smooth'),
    (32.10, ( 0.80, 173.40,  2.42), 'smooth'),
    (32.42, ( 3.40, 181.20,  1.85), 'smooth'),
    (32.98, (-0.20, 186.80,  1.65), 'smooth'),
    # 10. 52mm Telephoto Compression Lateral Slider across Crimson Kanji Cathedral
    (33.24, (-2.20, 207.20,  1.95), 'smooth'),
    (33.96, ( 1.40, 207.60,  1.95), 'smooth'),
    (34.26, ( 2.20, 224.00, -1.25), 'smooth'),
    (34.92, ( 0.60, 232.00, -1.15), 'smooth'),
    # 11. Wide Open Sanctuary Breathing Steadicam Glide (L09c -> L10a)
    (35.22, (-1.20, 248.50,  1.15), 'smooth'),
    (35.88, (-2.80, 254.00,  1.60), 'smooth'),
    (36.22, (-4.40, 256.80,  1.75), 'smooth'),
    (37.38, (-3.60, 259.60,  1.65), 'smooth'),
    # 12. Hero Orbit around Falling Ruby Liquid Sphere -> Macro Splash -> Nadir Circle Match-Cut over Worthington Ripples (39.40..40.20s)!
    (37.75, (-5.80, 265.20,  1.85), 'smooth'),
    (38.30, (-8.10, 270.40,  1.65), 'smooth'),
    (38.75, (-8.20, 275.40,  1.45), 'smooth'),
    (39.12, (-6.20, 279.80,  0.70), 'smooth'),
    (39.34, (-3.10, 280.40, -0.15), 'smooth'),
    (39.54, ( 0.45, 280.20,  0.30), 'smooth'), # Macro Splash Crown rising smoothly toward overhead nadir!
    (39.78, ( 0.25, 276.60,  2.45), 'smooth'), # Arcing smoothly directly overhead above Worthington center!
    (40.00, ( 0.00, 273.96,  3.55), 'smooth'), # Pure Nadir Top-Down Lock centered dead-on (0.5, 0.5) Worthington Ripples!
    (40.20, ( 0.00, 273.96,  3.15), 'smooth'), # Circle Match-Cut handoff with glowing #FF4D8D pink-magenta water rings!
]

CAM_LOOK_KEYS = [
    # 0. Pre-seam Act I ghost tangent anchor + silky continuous pitch-down across 22.20..22.88s
    (21.44, ( 3.60, 109.20,  7.08), 'smooth'),
    (22.20, ( 3.60, 109.20,  7.55), 'lin'),
    (22.55, ( 1.05, 111.50,  5.95), 'lin'),
    (22.88, (-1.60, 113.80,  4.45), 'smooth'),
    (23.50, (-1.20, 115.20,  4.25), 'smooth'),
    # 2. Twilight Eclipse + Vertical Boom-Dive
    (24.15, ( 4.80, 117.50,  3.75), 'smooth'),
    (24.72, ( 0.40, 118.50, -3.40), 'smooth'),
    (25.10, ( 0.00, 121.00, -10.50), 'cut'),
    # 3. Low Worm's-Eye Pedestal Rise in Calendar Rotunda (L05a)
    (25.14, (-1.00, 174.00,  3.80), 'smooth'),
    (26.05, (-0.80, 176.00,  3.20), 'smooth'),
    (26.68, (-1.50, 175.00,  2.80), 'whip'),
    # 4. Anchored Whip-Pan Snap onto Distant West MV Bay 11
    (26.94, (-26.50, 163.80, 2.75), 'smooth'),
    (27.54, (-26.20, 164.30, 2.75), 'smooth'),
    # 5. Subtle Canted Track (L06a)
    (27.84, ( 9.50, 180.50,  4.00), 'smooth'),
    (28.58, (11.00, 181.50,  3.95), 'smooth'),
    # 6. Hitchcock Vertigo Dolly-Zoom on Crimson "kitto" (strict dead-center X=0.00 linear lock across 28.86..29.26!)
    (28.86, ( 0.00, 184.00,  2.25), 'lin'),
    (29.08, ( 0.00, 184.00,  2.25), 'lin'),
    (29.26, ( 0.00, 184.00,  2.25), 'whip'),
    # 7. Reverse Dolly-Out Reveal away from Distant East MV Bay 3 (settled cleanly by 29.42s!)
    (29.42, ( 26.50, 175.80, 2.75), 'smooth'),
    (30.28, ( 26.20, 176.20, 2.80), 'smooth'),
    # 8. Bird's-Eye -> Seamless Continuous Whip-Pan straight into Crimson Corridor & NW MV Bay 14
    (30.56, ( 0.00, 172.00, -0.40), 'smooth'),
    (31.04, (-1.20, 180.50,  1.20), 'smooth'),
    (31.24, (-6.20, 188.80,  2.80), 'smooth'),
    (31.46, (-6.60, 189.00,  2.85), 'smooth'),
    (32.10, (-6.40, 189.20,  2.85), 'smooth'),
    (32.42, ( 0.00, 206.00,  2.80), 'smooth'),
    (32.98, ( 0.00, 210.00,  2.80), 'smooth'),
    # 10. 52mm Telephoto Compression Lateral Slider across Kanji Cathedral
    (33.24, ( 0.60, 232.00,  2.20), 'smooth'),
    (33.96, (-0.40, 233.00,  2.20), 'smooth'),
    (34.26, (-0.50, 246.00,  3.80), 'smooth'),
    (34.92, (-0.30, 250.00,  3.80), 'smooth'),
    # 11. Wide Open Sanctuary Breathing Steadicam Glide
    (35.22, ( 0.80, 270.00,  2.80), 'smooth'),
    (35.88, ( 2.20, 271.00,  2.85), 'smooth'),
    (36.22, ( 5.20, 269.50,  2.75), 'smooth'),
    (37.38, ( 4.80, 271.00,  2.65), 'smooth'),
    # 12. Hero Orbit -> Macro Splash -> Dead-Center Nadir Lock on Worthington Ripples (0.5, 0.5)!
    (37.75, ( 0.00, 274.80,  1.35), 'smooth'),
    (38.30, ( 0.00, 275.80,  1.30), 'smooth'),
    (38.75, ( 0.00, 276.80,  1.25), 'smooth'),
    (39.12, ( 0.00, 274.00, -0.80), 'smooth'),
    (39.34, ( 0.00, 274.00, -1.55), 'smooth'),
    (39.54, ( 0.00, 274.00, -1.50), 'smooth'),
    (39.78, ( 0.00, 274.00, -1.65), 'smooth'),
    (40.00, ( 0.00, 274.00, -1.70), 'smooth'),
    (40.20, ( 0.00, 274.00, -1.70), 'smooth'),
]

# STRICTLY CLAMPED DUTCH ROLL WITHIN [-12.0 deg, +12.0 deg] ([-0.2094, +0.2094] rad)!
CAM_ROLL_KEYS = [
    (22.20,  0.0, 'smooth'),
    (27.55,  0.0, 'smooth'),
    (27.84, -4.0, 'smooth'),  # Subtle -4 deg architectural cant
    (28.58, -4.0, 'smooth'),
    (28.86,  0.0, 'smooth'),  # Level 0 deg for Hitchcock Vertigo Dolly-Zoom & onward!
    (40.20,  0.0, 'smooth'),
]

CAM_LENS_KEYS = [
    (22.20, 28.0, 'smooth'),
    (22.85, 28.5, 'smooth'),
    (24.15, 25.0, 'smooth'),
    (25.10, 24.0, 'cut'),
    (25.14, 23.0, 'smooth'),
    (26.68, 25.0, 'whip'),
    (26.94, 27.5, 'smooth'),
    (27.54, 27.5, 'smooth'),
    (27.84, 24.0, 'smooth'),
    (28.58, 24.0, 'smooth'),
    (28.86, 23.0, 'smooth'),
    (29.26, 44.0, 'whip'),
    (29.42, 22.5, 'smooth'),
    (30.28, 22.5, 'smooth'),
    (30.56, 22.0, 'smooth'),
    (31.04, 22.5, 'smooth'),
    (31.24, 23.0, 'smooth'),
    (31.46, 23.0, 'smooth'),
    (32.10, 23.0, 'smooth'),
    (32.42, 26.0, 'smooth'),
    (32.98, 26.0, 'smooth'),
    (33.24, 52.0, 'smooth'),
    (33.96, 52.0, 'smooth'),
    (34.26, 24.0, 'smooth'),
    (34.92, 24.0, 'smooth'),
    (35.22, 23.0, 'smooth'),
    (36.22, 22.5, 'smooth'),
    (37.38, 22.5, 'smooth'),
    (37.75, 26.0, 'smooth'),
    (38.75, 28.0, 'smooth'),
    (39.34, 34.0, 'smooth'),
    (39.54, 36.0, 'smooth'),
    (40.00, 35.5, 'smooth'),
    (40.20, 38.0, 'smooth'),
]

def place_phrase_at_hold(p_ent, t_hold, dist, off_right=0.0, off_up=0.0, eyaw=0.0, epitch=-2.0):
    cp = eval_keyed_spline(CAM_POS_KEYS,  t_hold, vec=True)
    cl = eval_keyed_spline(CAM_LOOK_KEYS, t_hold, vec=True)
    cr = math.degrees(clamp_roll_rad(t_hold, math.radians(eval_keyed_spline(CAM_ROLL_KEYS, t_hold, vec=False))))
    fwd = (cl - cp).normalized()
    cam_rot = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(cr), 4, 'Z')
    cam_right = (cam_rot @ Vector((1.0, 0.0, 0.0))).normalized()
    cam_up    = (cam_rot @ Vector((0.0, 1.0, 0.0))).normalized()
    loc = cp + fwd * dist + cam_right * off_right + cam_up * off_up
    p_ent["root"].location = loc
    orient_phrase_to_cam_lock(p_ent["root"], cp, cl, cr, extra_yaw_deg=eyaw, extra_pitch_deg=epitch)

PHRASE_HOLD_SPECS = [
    (p_L04a, 22.85,  8.20,  0.00,  0.15,  -4.0, -2.0),
    (p_L04b, 24.15,  7.60, -1.25,  0.10,   6.0, -2.0),
    (p_L05a, 26.05,  7.10,  0.00,  0.10,   4.0, -2.0),
    (p_L05b, 27.20,  7.45,  1.65,  0.65,  -6.0, -2.0),  # Shifted right/up cleanly clear of bright blue "03|04" monitor!
    (p_L06a, 28.25,  7.10,  0.00,  0.05,   3.0, -2.0),
    (p_L06b, 29.08,  9.60,  0.00,  0.10,   0.0, -2.0),  # Dead-center on symmetrical pink archway vanishing point!
    (p_L07a, 29.85,  7.65, -1.28,  0.52,   4.0, -2.0),  # Shifted left/up cleanly clear of bright "05|06" monitor!
    (p_L07b, 30.78,  6.70,  0.00,  0.22,  -4.0, -2.0),
    (p_L08a, 31.55,  8.00,  0.15,  0.12,  -4.0, -2.0),  # Bright #FF6B8B centered cleanly in crimson corridor
    (p_L08b, 32.66,  7.80,  0.00,  0.10,   0.0, -2.0),  # Safe margin across 32.83..32.98s
    (p_L09a, 33.55, 13.00, -0.09,  0.15,   0.0, -2.0),  # Mathematically symmetric ~58px clearance inside BOTH cyan/magenta glass bridge pillars!
    (p_L09b, 34.50,  7.10,  0.00,  0.10,   4.0, -2.0),
    (p_L09c, 35.48,  7.80,  0.00,  0.15,  -4.0, -2.0),
    (p_L10a, 36.85,  7.05, -1.85,  1.58,   6.0, -2.0),  # Raised cleanly high into open sky well above skyline roofs!
    (p_L10b, 38.65,  7.30, -1.45,  1.15,   5.0, -2.0),  # Shifted cleanly left/up away from vertical pink pillar neon!
]
for _p_ent, _th, _dist, _or, _ou, _ey, _ep in PHRASE_HOLD_SPECS:
    place_phrase_at_hold(_p_ent, _th, _dist, _or, _ou, _ey, _ep)
# Enforce exact X=0.00 symmetry on L06b ("kitto") centered dead-on the pink archway corridor (Frame 18)!
p_L06b["root"].location = Vector((0.0, 173.15, 2.24))
orient_phrase_to_cam_lock(p_L06b["root"], Vector((0.0, 163.45, 2.05)), Vector((0.0, 184.0, 2.25)), 0.0, extra_yaw_deg=0.0, extra_pitch_deg=-1.5)
bpy.context.view_layer.update()

# SOLE HYBRID 2D POP-ART HALFTONE GRAPHIC BEAT (Frame 17 ONLY: 27.64s..28.60s behind L06a)
# Upgraded with 2 floating mid-plane 2.5D parallax geometric accent bars (+1.15m in front of card) for layered depth!
# Frame 22 (L09a) uses the redesigned 3D Reflective Dark-Glass Bridge Corridor instead (ZERO polka-dot redundancy!)
popart_1 = build_popart_2d_beat_card("PopArtBeat_L06a", col, parent=None, w=16.0, h=9.0, palette_variant=0)
_cp1 = eval_keyed_spline(CAM_POS_KEYS, 28.25, vec=True); _cl1 = eval_keyed_spline(CAM_LOOK_KEYS, 28.25, vec=True)
_fwd1 = (_cl1 - _cp1).normalized()
_cam_rot1 = _fwd1.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(-4.0), 4, 'Z')
_cr1 = (_cam_rot1 @ Vector((1.0, 0.0, 0.0))).normalized()
_cu1 = (_cam_rot1 @ Vector((0.0, 1.0, 0.0))).normalized()
popart_1["obj"].location = p_L06a["root"].location + _fwd1 * 2.40
orient_phrase_to_cam_lock(popart_1["obj"], _cp1, _cl1, -4.0)

popart_parallax_bars = []
for _pbi, (_pb_nm, _pb_w, _pb_h, _pb_off_r, _pb_off_u, _pb_col, _pb_al) in enumerate((
    ("PopArtDepthBar_L", 1.15, 7.6, -4.35,  0.30, (0.04, 0.04, 0.14), 0.24),
    ("PopArtDepthBar_R", 0.95, 7.2,  4.45, -0.25, (1.00, 0.96, 0.88), 0.28),
)):
    _bm_pb = bmesh.new()
    _bm_pb.faces.new([
        _bm_pb.verts.new((-_pb_w * 0.5, 0.0, -_pb_h * 0.5)),
        _bm_pb.verts.new(( _pb_w * 0.5, 0.0, -_pb_h * 0.5)),
        _bm_pb.verts.new(( _pb_w * 0.5, 0.0,  _pb_h * 0.5)),
        _bm_pb.verts.new((-_pb_w * 0.5, 0.0,  _pb_h * 0.5)),
    ])
    _m_pb = bpy.data.meshes.new(f"{_pb_nm}M"); _bm_pb.to_mesh(_m_pb); _bm_pb.free()
    _o_pb = bpy.data.objects.new(_pb_nm, _m_pb)
    _mat_pb = bpy.data.materials.new(f"{_pb_nm}Mat"); _mat_pb.use_nodes = True
    if hasattr(_mat_pb, "surface_render_method"):
        _mat_pb.surface_render_method = 'BLENDED'
    _nt_pb = _mat_pb.node_tree; _nt_pb.nodes.clear()
    _po = _nt_pb.nodes.new("ShaderNodeOutputMaterial")
    _pt = _nt_pb.nodes.new("ShaderNodeBsdfTransparent")
    _pe = _nt_pb.nodes.new("ShaderNodeEmission"); _pe.inputs["Color"].default_value = (*_pb_col, 1.0); _pe.inputs["Strength"].default_value = 1.35
    _pa = _nt_pb.nodes.new("ShaderNodeValue"); _pa.outputs[0].default_value = 0.0
    _pm = _nt_pb.nodes.new("ShaderNodeMixShader")
    _nt_pb.links.new(_pa.outputs[0], _pm.inputs["Fac"])
    _nt_pb.links.new(_pt.outputs["BSDF"], _pm.inputs[1]); _nt_pb.links.new(_pe.outputs["Emission"], _pm.inputs[2])
    _nt_pb.links.new(_pm.outputs["Shader"], _po.inputs["Surface"])
    _o_pb.data.materials.append(_mat_pb)
    _o_pb.visible_shadow = False; _o_pb.visible_glossy = False; _o_pb.hide_render = True
    _base_loc = p_L06a["root"].location + _fwd1 * 1.25 + _cr1 * _pb_off_r + _cu1 * _pb_off_u
    _o_pb.location = _base_loc
    orient_phrase_to_cam_lock(_o_pb, _cp1, _cl1, -4.0 + (18.0 if _pbi == 0 else -18.0))
    link_obj(_o_pb, col)
    popart_parallax_bars.append({"obj": _o_pb, "alpha": _pa, "base_loc": _base_loc, "max_a": _pb_al, "dir": -1.0 if _pbi == 0 else 1.0})

BEAT_SPECS = [
    ("L03b2", p_L03b_2_seam, 21.24, 22.42, 'monolith_rise', 0.44, 0.28),
    ("L04a",  p_L04a,        22.48, 23.56, 'ribbon_arc',    0.34, 0.16),
    ("L04b",  p_L04b,        23.56, 24.58, 'slam_drop',     0.34, 0.20),  # Synced fade-out with subtitle at 24.45s!
    ("L05a",  p_L05a,        25.44, 26.76, 'monolith_rise', 0.36, 0.16),
    ("L05b",  p_L05b,        26.76, 27.64, 'depth_rush',    0.32, 0.14),
    ("L06a",  p_L06a,        27.64, 28.76, 'hinge_flip',    0.34, 0.14),
    ("L06b",  p_L06b,        28.76, 29.32, 'slam_drop',     0.22, 0.12),
    ("L07a",  p_L07a,        29.32, 30.38, 'wave_cascade',  0.34, 0.14),
    ("L07b",  p_L07b,        30.38, 31.14, 'ribbon_arc',    0.30, 0.14),
    ("L08a",  p_L08a,        31.16, 32.20, 'slam_drop',     0.32, 0.14),  # Enters immediately inside 31.20..31.45s crimson whip-pan!
    ("L08b",  p_L08b,        32.20, 32.98, 'monolith_rise', 0.30, 0.20),  # Clean margin & fade-out across 32.83..32.98s!
    ("L09a",  p_L09a,        33.04, 34.04, 'hinge_flip',    0.34, 0.14),
    ("L09b",  p_L09b,        34.04, 35.00, 'wave_cascade',  0.32, 0.14),
    ("L09c",  p_L09c,        35.00, 35.92, 'depth_rush',    0.32, 0.16),
    ("L10a",  p_L10a,        35.96, 37.56, 'ribbon_arc',    0.38, 0.16),
    ("L10b",  p_L10b,        37.56, 39.08, 'monolith_rise', 0.36, 0.26),  # Starts fade-out at exact 38.82s (39.08 - 0.26)!
]

# Precompute World BBox Centers for Cam_Focus_Anchor & Figure-8 Eye-Leading Butterflies!
_act2_phrase_centers = {}
_act2_phrase_widths  = {}
for _sk, _pe, _, _, _, _, _ in BEAT_SPECS:
    _cv, _wv = get_phrase_world_bbox(_pe)
    _act2_phrase_centers[_sk] = _cv
    _act2_phrase_widths[_sk]  = _wv

ACT2_ROOF_EYE_LEAD = [
    (23.35, 23.85, _act2_phrase_centers["L04a"], _act2_phrase_centers["L04b"]),
]
ACT2_SANC_EYE_LEAD = [
    (35.75, 36.25, _act2_phrase_centers["L09c"], _act2_phrase_centers["L10a"]),
    (37.45, 37.90, _act2_phrase_centers["L10a"], _act2_phrase_centers["L10b"]),
]

def _act2_focus_dist(t, pos, look):
    if t >= 39.10:
        return max(1.2, (Vector((0.0, SANC_CY, -1.55)) - pos).length)
    for _sk, ent, t0_b, t1_b, _, _, _ in BEAT_SPECS:
        if t0_b <= t < t1_b:
            return max(1.5, (_act2_phrase_centers[_sk] - pos).length)
    return max(1.5, (look - pos).length)

scene.frame_start = 0
scene.frame_end = TOTAL_FRAMES

ACT2_HOLD_WINDOWS = [
    (22.65, 23.45), (23.85, 24.35), (25.75, 26.55), (26.95, 27.54),
    (27.84, 28.58), (28.86, 29.22), (29.42, 30.28), (30.56, 31.00),
    (31.24, 32.10), (32.42, 32.88), (33.24, 33.96), (34.26, 34.92),
    (35.22, 35.85), (36.22, 37.38), (38.30, 38.82), (39.95, 40.20),
]
setup_cinema_camera_fcurves(
    cam_obj, cam_data, CAM_POS_KEYS, CAM_LOOK_KEYS, CAM_ROLL_KEYS, CAM_LENS_KEYS,
    fps=FPS, t_start=ACT2_START, total_frames=TOTAL_FRAMES,
    focus_dist_fn=_act2_focus_dist,
    hold_windows=ACT2_HOLD_WINDOWS,
    noise_ranges=[(22.25, 25.02)],
    cut_times=[25.10],
    extra_sample_times=[29.57, 31.28, 31.32, 39.54, 39.78, 40.00, 40.20],
)

# Attach Cam_Focus_Anchor Empty + DAMPED_TRACK (influence=0.75 on lyrics, 0.0 on plunge cut & vertical nadir match-cut 39.45..40.20s!)
ACT2_ANCHOR_KEYS = [
    (22.20, _act2_phrase_centers["L03b2"], 'smooth'),
    (22.85, _act2_phrase_centers["L04a"],  'smooth'),
    (24.15, _act2_phrase_centers["L04b"],  'smooth'),
    (25.10, _act2_phrase_centers["L04b"],  'cut'),
    (26.05, _act2_phrase_centers["L05a"],  'smooth'),
    (27.20, _act2_phrase_centers["L05b"],  'smooth'),
    (28.25, _act2_phrase_centers["L06a"],  'smooth'),
    (29.08, _act2_phrase_centers["L06b"],  'smooth'),
    (29.24, _act2_phrase_centers["L06b"],  'smooth'),
    (29.40, _act2_phrase_centers["L07a"],  'smooth'),
    (30.28, _act2_phrase_centers["L07a"],  'smooth'),
    (30.56, _act2_phrase_centers["L07b"],  'smooth'),
    (31.02, _act2_phrase_centers["L07b"],  'smooth'),
    (31.20, _act2_phrase_centers["L08a"],  'smooth'),
    (32.10, _act2_phrase_centers["L08a"],  'smooth'),
    (32.66, _act2_phrase_centers["L08b"],  'smooth'),
    (33.55, _act2_phrase_centers["L09a"],  'smooth'),
    (34.50, _act2_phrase_centers["L09b"],  'smooth'),
    (35.48, _act2_phrase_centers["L09c"],  'smooth'),
    (36.85, _act2_phrase_centers["L10a"],  'smooth'),
    (38.65, _act2_phrase_centers["L10b"],  'smooth'),
    (39.54, Vector((0.0, SANC_CY, -1.55)), 'smooth'),
    (40.20, Vector((0.0, SANC_CY, -1.70)), 'smooth'),
]
ACT2_ANCHOR_INF = [
    (22.20, 0.00), (22.55, 0.75), (24.50, 0.75), (24.85, 0.00),
    (25.35, 0.00), (25.65, 0.75), (28.60, 0.75), (28.76, 0.00), (29.32, 0.00),
    (29.48, 0.75), (38.85, 0.75), (39.35, 0.00), (40.20, 0.00),
]
cam_focus_anchor, cam_damped_track = attach_focus_anchor(
    cam_obj, col, ACT2_ANCHOR_KEYS, ACT2_ANCHOR_INF, fps=FPS, t_start=ACT2_START, total_frames=TOTAL_FRAMES
)

# Audio-Reactive 30Hz-140Hz Bass Driver synced to ACT2_START=22.20s!
bass_drv = bake_audio_bass_driver(scene, col, WAV_PATH, FPS, t_offset_sec=ACT2_START, low=30.0, high=140.0)
enforce_eevee_no_dither(scene)

def set_clip_tex(slab, clip_name, local_t_sec):
    n_max = CLIP_COUNTS.get(clip_name, 1)
    idx = (int(round(max(0.0, local_t_sec) * 24.0)) % max(1, n_max)) + 1
    fp = os.path.join(MV_CLIPS_DIR, clip_name, f"f_{idx:04d}.jpg")
    swap_image_node_file(slab["tex"], fp, colorspace='sRGB')

def eval_dynamic_props(fr):
    t = ACT2_START + fr / FPS
    scene.frame_set(fr)

    in_cut_seam = (25.04 <= t <= 25.18)
    scene.render.use_motion_blur = ALLOW_MOTION_BLUR and (not in_cut_seam)
    scene.render.motion_blur_shutter = 0.38

    # Preserve global Colab T4 raytracing when enabled; otherwise enable selective RT ONLY on water macro
    if ENGINE == "eevee" and scene.render.engine == 'BLENDER_EEVEE_NEXT' and (not RCFG.get("rt_enabled", False)):
        in_macro_water = (39.20 <= t <= 40.25)
        scene.eevee.use_raytracing = in_macro_water
        if in_macro_water:
            scene.eevee.ray_tracing_method = 'SCREEN'
            scene.eevee.ray_tracing_options.resolution_scale = '2'
            scene.eevee.taa_render_samples = 20
        else:
            scene.eevee.taa_render_samples = RCFG["samples"]

    # Dynamic Shallow DoF locked LIVE to active text center with fstop >= 2.0 (100% tack-sharp text, creamy bokeh billboards!)
    cam_data.dof.use_dof = True
    active_w = 0.0
    active_sk = None
    for _sk, _ent, t0_b, t1_b, _, _, _ in BEAT_SPECS:
        if t0_b <= t < t1_b:
            active_w = _act2_phrase_widths.get(_sk, 2.4)
            active_sk = _sk
            break
    if active_sk is not None and t < 39.15:
        cam_data.dof.focus_distance = max(1.5, (_act2_phrase_centers[active_sk] - cam_obj.matrix_world.translation).length)
    if t >= 39.15:
        cam_data.dof.aperture_fstop = 2.6
    elif 33.04 <= t < 34.04:
        # Creamy 52mm telephoto shallow DoF on Frame 22 ("Soredemo kitto" tack-sharp, receding glass bridge pillars & cyan-magenta horizon silky bokeh!)
        cam_data.dof.aperture_fstop = compute_dynamic_fstop(cam_data.dof.focus_distance, active_w, cam_data.lens, min_fstop=1.6, max_fstop=2.0)
    else:
        cam_data.dof.aperture_fstop = compute_dynamic_fstop(cam_data.dof.focus_distance, active_w, cam_data.lens, min_fstop=2.0, max_fstop=3.2)

    # Audio-Reactive Bass Pulse (+12%..+18%) on Rotunda & Sanctuary Energy Lines!
    bass_m = bass_drv["mult"](fr, 0.12, 0.18)
    for m_em, base_e in rot_info.get("emissive_mats", []) + vault_info.get("emissive_mats", []):
        bsdf_e = m_em.node_tree.nodes.get("Principled BSDF")
        if bsdf_e:
            bsdf_e.inputs["Emission Strength"].default_value = base_e * bass_m

    # SOLE Hybrid 2D Pop-Art Halftone Graphic Beat on Frame 17 (27.64s..28.60s) + floating 2.5D parallax depth bars!
    if 27.64 <= t < 28.60:
        pa_in  = smootherstep((t - 27.64) / 0.10)
        pa_out = 1.0 - smootherstep((t - (28.60 - 0.12)) / 0.12)
        pa_a = clamp01(pa_in * pa_out)
        popart_1["alpha"].outputs[0].default_value = pa_a
        popart_1["obj"].hide_render = (pa_a < 0.01)
        u_pb = (t - 28.25)
        for pb in popart_parallax_bars:
            pb["alpha"].outputs[0].default_value = pa_a * pb["max_a"]
            pb["obj"].hide_render = (pa_a < 0.01)
            pb["obj"].location = pb["base_loc"] + _cr1 * (pb["dir"] * u_pb * 0.45) + _cu1 * (u_pb * 0.25)
    else:
        popart_1["obj"].hide_render = True
        popart_1["alpha"].outputs[0].default_value = 0.0
        for pb in popart_parallax_bars:
            pb["obj"].hide_render = True
            pb["alpha"].outputs[0].default_value = 0.0

    # Smooth Cyan-Magenta Sanctuary Horizon Backlight Veil behind Frame 22 Bridge Corridor (32.85s..34.18s)
    if vault_info.get("bridge_horizon_obj"):
        if 32.85 <= t < 34.18:
            bh_in  = smootherstep((t - 32.85) / 0.22)
            bh_out = 1.0 - smootherstep((t - 33.92) / 0.26)
            bh_a = clamp01(bh_in * bh_out)
            vault_info["bridge_horizon_al"].outputs[0].default_value = bh_a
            vault_info["bridge_horizon_obj"].hide_render = (bh_a < 0.01)
        else:
            vault_info["bridge_horizon_al"].outputs[0].default_value = 0.0
            vault_info["bridge_horizon_obj"].hide_render = True

    # Zone Visibility: Sunset Rooftop -> Continuous Widened Calendar Rotunda + Kanji Vault + Sanctuary
    is_rooftop = (t < 25.12)
    set_tree_vis(sky_root,   is_rooftop)
    set_tree_vis(cal_root,   not is_rooftop)
    set_tree_vis(vault_root, not is_rooftop)

    if is_rooftop:
        # Phase 2 Continuation: Orange-Coral-Pink Sunset cooling smoothly into Cold Blue-Violet Dusk!
        u_ec = smootherstep((t - 23.25) / 0.85)
        mix_sanc_ref.inputs["Fac"].default_value = lerp(0.82, 0.95, u_ec)
        mix_ref.inputs["Fac"].default_value = lerp(1.0, 0.06, u_ec)
        rmp_sky.color_ramp.elements[0].color = (lerp(1.00, 0.14, u_ec), lerp(0.36, 0.055, u_ec), lerp(0.24, 0.30, u_ec), 1.0)
        rmp_sky.color_ramp.elements[1].color = (lerp(1.00, 0.055, u_ec), lerp(0.44, 0.032, u_ec), lerp(0.54, 0.20, u_ec), 1.0)
        rmp_sky.color_ramp.elements[2].color = (lerp(0.28, 0.014, u_ec), lerp(0.22, 0.012, u_ec), lerp(0.56, 0.062, u_ec), 1.0)
        cld_mix.inputs[7].default_value = (lerp(1.00, 0.30, u_ec), lerp(0.78, 0.14, u_ec), lerp(0.62, 0.44, u_ec), 1.0)
        bg_cam.inputs["Strength"].default_value = lerp(1.62, 0.90, u_ec)
        bg_ref_sanc.inputs["Strength"].default_value = lerp(1.35, 0.72, u_ec)

        L_WORLD_DAWN_SUN.hide_render = False
        L_WORLD_DAWN_SUN.data.energy = lerp(3.8, 0.28, u_ec)
        L_WORLD_DAWN_SUN.data.color = (1.0, lerp(0.60, 0.38, u_ec), lerp(0.42, 0.62, u_ec))
        if _dawn_bounce_light:
            _dawn_bounce_light.energy = lerp(640.0, 58.0, u_ec)
        if _dawn_sil_bsdf:
            _dawn_sil_bsdf.inputs["Emission Strength"].default_value = lerp(0.44, 0.02, u_ec)
        if _dawn_sil_brick:
            _dawn_sil_brick.inputs["Color1"].default_value = (lerp(0.56, 0.048, u_ec), lerp(0.46, 0.036, u_ec), lerp(0.58, 0.088, u_ec), 1.0)
            _dawn_sil_brick.inputs["Color2"].default_value = (lerp(0.64, 0.068, u_ec), lerp(0.54, 0.048, u_ec), lerp(0.65, 0.115, u_ec), 1.0)
            _dawn_sil_brick.inputs["Mortar"].default_value = (lerp(0.48, 0.032, u_ec), lerp(0.40, 0.024, u_ec), lerp(0.52, 0.064, u_ec), 1.0)
        if _dawn_nb_bsdf:
            _dawn_nb_bsdf.inputs["Base Color"].default_value = (lerp(0.64, 0.065, u_ec), lerp(0.44, 0.048, u_ec), lerp(0.52, 0.115, u_ec), 1.0)
            _dawn_nb_bsdf.inputs["Emission Strength"].default_value = lerp(0.28, 0.03, u_ec)
        L_WORLD_MOON.hide_render = True

        L_TYPO_KEY.location = (-3.8, 3.2, -2.2)
        L_TYPO_KEY.data.energy  = lerp(95.0, 175.0, u_ec)
        L_TYPO_KEY.data.color   = (lerp(1.0, 0.96, u_ec), lerp(0.80, 0.88, u_ec), lerp(0.68, 1.0, u_ec))
        L_TYPO_RIM.data.energy  = lerp(55.0, 72.0, u_ec)
        L_TYPO_RIM.data.color   = (lerp(1.0, 0.82, u_ec), lerp(0.48, 0.34, u_ec), lerp(0.62, 0.96, u_ec))
        L_TYPO_WARM.data.energy = 0.0
    else:
        # Hollow Days: Pure Cold Blue-Violet Night Reflections (mix_sanc_ref=1.0 -> ZERO foreign amber glare on Rotunda glass!)
        mix_ref.inputs["Fac"].default_value = 0.0
        mix_sanc_ref.inputs["Fac"].default_value = 1.0
        bg_ref_sanc.inputs["Strength"].default_value = 0.92
        rmp_sky.color_ramp.elements[0].color = (0.042, 0.048, 0.265, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.022, 0.024, 0.150, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.007, 0.008, 0.055, 1.0)
        cld_mix.inputs[7].default_value = (0.28, 0.15, 0.44, 1.0)
        bg_cam.inputs["Strength"].default_value = 1.24

        L_WORLD_DAWN_SUN.hide_render = True
        L_WORLD_MOON.hide_render = False
        is_crim_corridor = (31.05 <= t <= 32.22)
        L_WORLD_MOON.data.energy = 3.8 if is_crim_corridor else 2.6
        L_WORLD_MOON.data.color  = (1.00, 0.10, 0.30) if is_crim_corridor else (0.62, 0.78, 1.00)
        if rot_info.get("crimson_guide_light"):
            rot_info["crimson_guide_light"].energy = 6800.0 if is_crim_corridor else 420.0
            rot_info["crimson_guide_light"].color  = (1.00, 0.05, 0.20) if is_crim_corridor else (1.00, 0.16, 0.42)
        # Shift Rotunda cove/floor/niche LED strips from cool cobalt to blazing crimson across 31.05..32.22s!
        for _cm in rot_info.get("crimson_shift_mats", []):
            _bs = _cm.node_tree.nodes.get("Principled BSDF")
            if _bs:
                if is_crim_corridor:
                    _bs.inputs["Emission Color"].default_value = (1.00, 0.06, 0.24, 1.0)
                    _bs.inputs["Emission Strength"].default_value = 3.4 * bass_m
                else:
                    _bs.inputs["Emission Color"].default_value = (0.30, 0.40, 0.96, 1.0)

        is_sanc = (t >= 35.0)
        is_crim = (28.76 <= t < 29.34) or (31.16 <= t < 32.22)
        is_l09a = (33.04 <= t < 34.04)
        L_TYPO_KEY.location = (-1.6, 3.2, -2.2) if is_crim else (-3.8, 3.2, -2.2)
        L_TYPO_KEY.data.energy  = 340.0 if is_l09a else (360.0 if is_crim else (310.0 if is_sanc else 290.0))
        L_TYPO_KEY.data.color   = (0.98, 0.94, 0.96) if is_crim else (0.92, 0.97, 1.0)
        L_TYPO_RIM.data.energy  = 115.0 if is_l09a else (130.0 if is_crim else (66.0 if is_sanc else 62.0))
        L_TYPO_RIM.data.color   = (0.28, 0.82, 1.00) if is_l09a else ((1.0, 0.38, 0.64) if is_crim else (1.0, 0.34, 0.66))
        L_TYPO_WARM.data.energy = 0.0

    # Circle Match-Cut Pink-Magenta (#FF4D8D) Reflection Boost on Water Basin across 39.40s..40.20s (calibrated -> glossy liquid depth, ZERO flat salmon clipping!)
    if vault_info.get("magenta_ring_light"):
        u_mag = smootherstep((t - 39.40) / 0.65) if t >= 39.40 else 0.0
        vault_info["magenta_ring_light"].energy = 260.0 * u_mag
    # Hide rear Sanctuary pillars ONLY during top-down nadir lock (t>=39.75) so ZERO diagonal dark rectangular slab cuts across bottom-left water on Frame 26!
    if vault_info.get("sanc_pillars_objs"):
        show_spil = (not is_rooftop) and (t < 39.75)
        for _spo in vault_info["sanc_pillars_objs"]:
            _spo.hide_render = not show_spil
            _spo.hide_viewport = not show_spil

    # Camera Transition Veil (24.84..25.40s eclipse plunge ONLY; 40.20s stays 100% visible for Circle Match-Cut into Act III!)
    if 24.84 <= t <= 25.40:
        va = smootherstep((t - 24.84) / 0.26) * (1.0 - smootherstep((t - 25.12) / 0.28))
        v_rad_on.outputs[0].default_value = 1.0
        v_em.inputs["Strength"].default_value = 1.65
        v_al.outputs[0].default_value = va * 0.88
        veil_quad.hide_render = (va < 0.005)
    else:
        veil_quad.hide_render = True
        v_al.outputs[0].default_value = 0.0

    # Diegetic Architectural MV Video Playback & Real 3D Fluid Update + Figure-8 Eye-Leading Butterflies!
    if is_rooftop:
        set_clip_tex(bb_roof_left,  "act2_1", max(0.0, t - 22.20))
        set_clip_tex(bb_roof_right, "act2_1", max(0.0, t - 22.20 + 0.8))
        animate_mv_butterflies(roof_butterflies, t, t_ref=17.72, eye_lead_paths=ACT2_ROOF_EYE_LEAD)
    else:
        # Unclipped centered MV clip timing on Rotunda monitors (eliminates mid-scroll clipped "03|04" & "05|06" half-digits on Frames 16 & 19!)
        set_clip_tex(bb_rot_W,  "act2_2", max(0.0, t - 27.02))
        set_clip_tex(bb_rot_E,  "city_3", max(0.0, t - 28.50))
        set_clip_tex(bb_rot_NW, "act2_4", max(0.0, t - 30.00))
        set_clip_tex(bb_sanc_R, "act2_5", max(0.0, t - 35.00))
        animate_mv_butterflies(sanc_butterflies, t, t_ref=35.00, eye_lead_paths=ACT2_SANC_EYE_LEAD)
        update_sanctuary_fluid(vault_info, t, t_impact=39.20)
        if t >= 39.40 and vault_info.get("bed_emit_val"):
            u_mg = smootherstep((t - 39.40) / 0.65)
            vault_info["bed_emit_val"].outputs[0].default_value = max(
                vault_info["bed_emit_val"].outputs[0].default_value, 1.35 * u_mg
            )

    # Animate all 16 Sculpted 3D Kinetic Phrases + Synchronized 2D Static Lower-Third Subtitles!
    active_sub_key, active_sub_alpha = None, 0.0
    for sub_k, ent, t_min, t_max, style, ent_d, ext_d in BEAT_SPECS:
        if t_min <= t < t_max:
            u_vis = animate_sculpted_phrase(ent, t, style=style, t_min=t_min, t_max=t_max, ent_dur=ent_d, exit_dur=ext_d)
            if sub_k == "L09a" and u_vis > 0.001:
                # Crisp luminous pure-white pop over the dark reflective glass bridge & cyan-magenta horizon fog!
                for _ce in ent["chars"]:
                    _bs = _ce["bsdf"]
                    _bs.inputs["Emission Color"].default_value = (1.00, 0.995, 1.00, 1.0)
                    _bs.inputs["Emission Strength"].default_value = 2.05 * u_vis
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
        ts_m = base_t + idx_m
        try: os.utime(fp, (ts_m, ts_m))
        except OSError: pass

GALLERY = [
    (22.85, "01_22.85s_L04a_crab_sonnakao.png"),
    (24.15, "02_24.15s_L04b_eclipse_kiraida.png"),
    (26.05, "03_26.05s_L05a_pedestal_shinjite.png"),
    (27.20, "04_27.20s_L05b_whippan_shinjirenai.png"),
    (28.25, "05_28.25s_L06a_dutch_sonnano.png"),
    (29.08, "06_29.08s_L06b_vertigo_kitto.png"),
    (29.90, "07_29.90s_L07a_dollyout_korekara.png"),
    (30.78, "08_30.78s_L07b_birdseye_ikutsumo.png"),
    (31.72, "09_31.72s_L08a_jibswoop_okotte.png"),
    (33.55, "10_33.55s_L09a_tele52mm_soredemo.png"),
    (36.85, "11_36.85s_L10a_sanctuary_wakariaeru.png"),
    (38.70, "12_38.70s_L10b_orbit_drop_shinjiteru.png"),
    (39.54, "13_39.54s_macro_splash_crown.png"),
    (40.00, "14_40.00s_macro_worthington_ripples.png"),
]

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
        print("=== ACT II V3 MATHEMATICAL 3D FRAMING, BILLBOARD & FLUID PROBE ===", flush=True)
        probe_targets = [
            (22.85, "01 L04a", p_L04a, None),
            (24.15, "02 L04b", p_L04b, ("RoofR", bb_roof_right["root"])),
            (26.05, "03 L05a", p_L05a, None),
            (27.20, "04 L05b", p_L05b, ("RotW",  bb_rot_W["root"])),
            (28.25, "05 L06a", p_L06a, None),
            (29.08, "06 L06b", p_L06b, None),
            (29.90, "07 L07a", p_L07a, ("RotE",  bb_rot_E["root"])),
            (30.78, "08 L07b", p_L07b, None),
            (31.72, "09 L08a", p_L08a, ("RotNW", bb_rot_NW["root"])),
            (33.55, "10 L09a", p_L09a, None),
            (36.85, "11 L10a", p_L10a, ("SancR", bb_sanc_R["root"])),
            (38.70, "12 L10b", p_L10b, ("LiqDrop", vault_info["drop_obj"])),
            (39.54, "13 Crown", None,  ("Crown",   vault_info["crown_obj"])),
            (40.00, "14 Jet",   None,  ("Jet",     vault_info["jet_obj"])),
        ]
        all_ok = True
        for ts_s, lbl, p_ent, extra in probe_targets:
            fr = int(round((ts_s - ACT2_START) * FPS))
            eval_dynamic_props(fr)
            bpy.context.view_layer.update()
            msg = f"[{lbl:8s} t={ts_s:5.2f}s lens={cam_data.lens:4.1f}mm]"
            if p_ent is not None:
                # Measure Romaji chars vs ID text separately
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
        print(f"=== PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)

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
            fr = int(round((ts_s - ACT2_START) * FPS))
            eval_dynamic_props(fr)
            out_p = os.path.join(HERO_DIR, fname)
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            purge_unused_images()
            rendered_n += 1
            print(f"ACT2_V3_HERO t={ts_s:5.2f}s -> {fname} ({time.time()-t0:.1f}s elapsed)", flush=True)
        normalize_monotonic_mtimes(HERO_DIR)
        print(f"ACT2_V3_HERO_DONE ({rendered_n}) in {time.time()-t0:.1f}s", flush=True)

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
        frames = list(range(0, TOTAL_FRAMES + 1, step_uniform))
        t0 = time.time()
        rendered_n = 0
        skipped_n = 0
        chunk_lbl = f" chunk=[{FRAME_START if FRAME_START is not None else 0}..{FRAME_END if FRAME_END is not None else TOTAL_FRAMES}]" if is_chunk else ""
        print(f"[ACT2_V3_SEQ] Uniform {SEQ_FPS} FPS (step={step_uniform}/{FPS}f, dt={step_uniform/FPS:.4f}s), total={len(frames)} frames{chunk_lbl} -> {seq_out_dir}", flush=True)
        for idx_s, fr in enumerate(frames):
            if FRAME_START is not None and fr < FRAME_START:
                continue
            if FRAME_END is not None and fr > FRAME_END:
                continue
            prefix = f"{idx_s+1:03d}"
            if ONLY_SET is not None and prefix not in ONLY_SET:
                continue
            ts_s = ACT2_START + fr / FPS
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
                print(f"[ACT2_V3_SEQ] rendered={rendered_n} skipped={skipped_n} ({prefix} {ts_s:.2f}s) | {el:.1f}s elapsed", flush=True)
        if not is_chunk:
            normalize_monotonic_mtimes(seq_out_dir)
        print(f"ACT2_V3_SEQ_DONE (rendered={rendered_n}, skipped={skipped_n}) in {(time.time()-t0)/60:.2f}m", flush=True)

    elif MODE == "qa":
        os.makedirs(QA_OUT, exist_ok=True)
        for ts_s in QA_TIMES:
            fr = int(round((ts_s - ACT2_START) * FPS))
            eval_dynamic_props(fr)
            out_p = os.path.join(QA_OUT, f"qa_{ts_s:05.2f}s.png")
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            purge_unused_images()
            print(f"ACT2_QA t={ts_s:05.2f}s -> {out_p}", flush=True)
