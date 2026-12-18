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
    eval_keyed_spline, orient_phrase_to_cam_lock, link_obj, set_tree_vis, make_pbr_mat,
    build_architectural_billboard, build_hyperreal_dawn_rooftop,
    build_sculpted_3d_phrase, animate_sculpted_phrase, compute_word_sync_windows,
    build_mv_butterflies, animate_mv_butterflies,
    configure_cycles_colab, apply_glare_safe, is_valid_png_file, swap_image_node_file, purge_unused_images,
)
from act2_world import (
    clamp_billboard_struts_radial,
    build_calendar_rotunda,
    build_rooftop_zero_g_drift,
    animate_rooftop_zero_g,
    animate_rotunda_zero_g,
    build_kanji_sanctuary,
    update_sanctuary_fluid,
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
HERO_DIR     = str(Path(OUT_DIR_OVERRIDE).resolve()) if (OUT_DIR_OVERRIDE and MODE in ("stills", "hero")) else str(PROJ / "renders" / "act2" / "hero")
SEQ_DIR      = str(Path(OUT_DIR_OVERRIDE).resolve()) if (OUT_DIR_OVERRIDE and MODE == "seq") else str(PROJ / "renders" / "act2" / "sequence")
os.makedirs(HERO_DIR, exist_ok=True)
os.makedirs(SEQ_DIR, exist_ok=True)

CLIP_COUNTS = {
    nm: len([x for x in os.listdir(os.path.join(MV_CLIPS_DIR, nm)) if x.endswith(".jpg")])
    for nm in os.listdir(MV_CLIPS_DIR)
    if os.path.isdir(os.path.join(MV_CLIPS_DIR, nm))
}

ACT2_START = 22.20
ACT2_END   = 40.20
TOTAL_FRAMES = int(round((ACT2_END - ACT2_START) * FPS))  # 432@24fps | 540@30fps | 1080@60fps

# ---------------------------------------------------------------------------
# HYPER-REALISTIC CYCLES PATH TRACING (COLAB T4 GPU + FULL FLUID REFRACTION BOUNCES!)
# ---------------------------------------------------------------------------
scene = bpy.context.scene
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

RCFG = configure_cycles_colab(
    scene, quality=QUALITY, fps=FPS, res_override=RES_OVERRIDE, samples_override=SAMPLES_OVERRIDE,
    max_bounces=8, diffuse_bounces=2, glossy_bounces=4, transmission_bounces=8,
    transparent_max_bounces=6, volume_bounces=2, sample_clamp_indirect=9.0, shutter_default=0.34,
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
apply_glare_safe(c_gl, threshold=1.55, size=7, mix=-0.56)
c_out = cnt.nodes.new("CompositorNodeComposite")
cnt.links.new(c_rl.outputs["Image"], c_gl.inputs["Image"])
cnt.links.new(c_gl.outputs["Image"], c_out.inputs["Image"])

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
ld_dsun.energy = 3.8; ld_dsun.color = (1.0, 0.78, 0.58); ld_dsun.angle = math.radians(10.0)
L_WORLD_DAWN_SUN = bpy.data.objects.new("WorldDawnSun", ld_dsun)
L_WORLD_DAWN_SUN.rotation_euler = Vector((0.55, 0.35, -0.76)).normalized().to_track_quat('-Z', 'Y').to_euler()
L_WORLD_DAWN_SUN.visible_glossy = False
link_obj(L_WORLD_DAWN_SUN, col)

ld_moon = bpy.data.lights.new("WorldMoonSun", type='SUN')
ld_moon.energy = 2.6; ld_moon.color = (0.62, 0.78, 1.0); ld_moon.angle = math.radians(9.0)
L_WORLD_MOON = bpy.data.objects.new("WorldMoonSun", ld_moon)
L_WORLD_MOON.rotation_euler = Vector((0.48, 0.36, -0.78)).normalized().to_track_quat('-Z', 'Y').to_euler()
L_WORLD_MOON.visible_glossy = False
link_obj(L_WORLD_MOON, col)

# ---------------------------------------------------------------------------
# EDITORIAL DISPLAY FONTS (100% MANIFOLD-CLEAN, PROVEN IN ACT I V14D)
# ---------------------------------------------------------------------------
FONT_MINCHO_EB   = bpy.data.fonts.load(os.path.join(FONT_DIR, "ShipporiMincho-ExtraBold.ttf"))
FONT_GOTHIC_BK   = bpy.data.fonts.load(os.path.join(FONT_DIR, "ZenKakuGothicNew-Black.ttf"))
FONT_JAKARTA_EB  = bpy.data.fonts.load(os.path.join(FONT_DIR, "PlusJakartaSans-ExtraBold.ttf"))
FONT_CORMORANT_B = bpy.data.fonts.load(os.path.join(FONT_DIR, "CormorantGaramond-Bold.ttf"))
FONT_SF_HEAVY    = bpy.data.fonts.load(os.path.join(FONT_DIR, "SF-Pro-Display-Heavy.otf"))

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

def _build_roof_tower(grp_name, bb_name, bldg_name, clip_dir, loc, bldg_loc, rot_deg, spill_col,
                      w=5.8, h=3.26, leg_height=3.4, bldg_size=(7.2, 5.6, 12.0)):
    grp = bpy.data.objects.new(grp_name, None)
    link_obj(grp, col); grp.parent = sky_root
    bb = build_architectural_billboard(
        bb_name, col, w=w, h=h,
        image_path=os.path.join(MV_CLIPS_DIR, clip_dir, "f_0001.jpg"),
        truss_style='rooftop_tower', leg_height=leg_height, emission_strength=0.95,
        spill_color=spill_col, spill_energy=68.0, parent=grp, palette='dawn'
    )
    bb["root"].location = loc
    bb["root"].rotation_euler = (0.0, 0.0, math.radians(rot_deg))
    bm_b = bmesh.new(); bmesh.ops.create_cube(bm_b, size=1.0)
    for v in bm_b.verts: v.co.x *= bldg_size[0]; v.co.y *= bldg_size[1]; v.co.z *= bldg_size[2]
    mb = bpy.data.meshes.new(bldg_name + "M"); bm_b.to_mesh(mb); bm_b.free()
    ob = bpy.data.objects.new(bldg_name, mb)
    ob.location = bldg_loc; ob.rotation_euler = (0.0, 0.0, math.radians(rot_deg))
    ob.data.materials.append(mat_dawn_nb)
    link_obj(ob, col); ob.parent = grp
    return bb

# EXACT 1:1 match to locked Act I V19 BBRoofNeighborTowerL & BBRoofNeighborTowerR (ZERO 70cm drop pop at 22.20s seam!)
bb_roof_left = _build_roof_tower(
    "Act2RoofLeftGrp", "Act2RoofTowerL", "Act2RoofBldgL", "act2_1",
    (-10.80, 124.5, 2.75), (-11.15, 125.9, -8.35), 26.0, (1.0, 0.70, 0.78),
    w=5.8, h=3.26, leg_height=3.4, bldg_size=(7.2, 5.6, 12.0)
)
bb_roof_right = _build_roof_tower(
    "Act2RoofRightGrp", "Act2RoofTowerR", "Act2RoofBldgR", "act2_1",
    (21.50, 123.5, 4.55), (22.20, 124.7, -7.85), -34.0, (1.0, 0.74, 0.78),
    w=5.6, h=3.15, leg_height=4.3, bldg_size=(7.0, 5.4, 13.0)
)

# EXACT MATCH to Act I render.py 6 Dawn Rooftop Butterflies (t_ref=17.72 -> ZERO butterfly teleport at Act I->II seam!)
roof_butterflies = build_mv_butterflies(col, sky_root, [
    {"pos": (-5.2, 101.8, 2.9), "scale": 0.20, "yaw":  24, "pitch": 22, "phase": 0.4, "freq": 3.4, "drift": ( 0.14, 0.18, 0.22)},
    {"pos": ( 4.8, 101.2, 2.4), "scale": 0.26, "yaw": -28, "pitch": 20, "phase": 1.7, "freq": 3.9, "drift": (-0.10, 0.16, 0.20)},
    {"pos": (-6.4, 107.6, 5.4), "scale": 0.25, "yaw":  18, "pitch": 25, "phase": 2.9, "freq": 3.6, "drift": ( 0.12, 0.20, 0.24)},
    {"pos": ( 7.2, 107.6, 4.5), "scale": 0.34, "yaw": -20, "pitch": 22, "phase": 4.0, "freq": 4.1, "drift": (-0.08, 0.15, 0.24)},
    {"pos": ( 0.4, 111.5, 6.2), "scale": 0.38, "yaw":  22, "pitch": 26, "phase": 5.2, "freq": 3.5, "drift": ( 0.10, 0.22, 0.28)},
    {"pos": ( 6.4, 112.8, 7.6), "scale": 0.36, "yaw": -16, "pitch": 24, "phase": 0.9, "freq": 3.8, "drift": (-0.08, 0.20, 0.26)},
], prefix="MVBflyRoof")

# Act II V6: Restrained rooftop anti-gravity petals & calendar sheets lifting subtly during 23.25..25.10s
roof_zero_g = build_rooftop_zero_g_drift(col, sky_root, TEX_DIR)

# B. Zone 4 Expansive 44m-Diameter Calendar Rotunda (Center (0, 170), Radius 22.0m) + 3 Compass-Mounted MV Bays
ROT_CY = 170.0
ROT_R  = 22.0
rot_info = build_calendar_rotunda(col, CC0_DIR, TEX_DIR, cy_center=ROT_CY, radius=ROT_R)
cal_root = rot_info["root"]
bay_centers = rot_info["bay_centers"]

def _mount_rotunda_billboard(name, bay_idx, clip_dir, spill_col, z_h=2.55):
    am, rad_v, _, _ = bay_centers[bay_idx]
    # Position billboard cleanly 1.35m inward from circular wall facing inward toward rotunda center!
    # Default architectural billboard face normal points along -Y (when rot_z = 0).
    # For face normal to point INWARD (-rad_v = (-sin(am), -cos(am))), we need rot_z = -am!
    pos_b = Vector((0.0, ROT_CY, z_h)) + rad_v * (ROT_R - 1.38)
    bb = build_architectural_billboard(
        name, col, w=5.80, h=3.26,
        image_path=os.path.join(MV_CLIPS_DIR, clip_dir, "f_0001.jpg"),
        truss_style='facade_bracket', emission_strength=0.94,
        spill_color=spill_col, spill_energy=175.0, parent=cal_root
    )
    bb["root"].location = pos_b
    bb["root"].rotation_euler = (0.0, 0.0, -am)
    # Clamp strictly inside louver inner face (R=21.78m -> r_limit=21.74m -> 0 BVH hits against CalHallSteelRibs!)
    clamp_billboard_struts_radial(bb, 0.0, ROT_CY, r_limit=ROT_R - 0.26)
    return bb

# Bay 11 (-101.25 deg West-SW), Bay 3 (+78.75 deg East-NE), Bay 14 (-33.75 deg North-NW -> 67.5 deg clear of Bay 11!)
bb_rot_W  = _mount_rotunda_billboard("BBRotWest", 11, "act2_2", (0.30, 0.62, 1.0), z_h=2.55)
bb_rot_E  = _mount_rotunda_billboard("BBRotEast",  3, "act2_3", (0.94, 0.26, 0.56), z_h=2.55)
bb_rot_NW = _mount_rotunda_billboard("BBRotNW",   14, "act2_4", (0.96, 0.20, 0.48), z_h=2.65)

# C. Zone 5 Widened Crimson Kanji Cathedral (Y=194..248) + Cobalt Sanctuary & REAL 3D Fluid Engine (Center 0, 274)
SANC_CY = 274.0
vault_info = build_kanji_sanctuary(col, CC0_DIR, TEX_DIR, y_start=194.0, y_vault_end=248.0, cy_sanc=SANC_CY)
vault_root = vault_info["root"]

bb_sanc_grp = bpy.data.objects.new("BBSancGroup", None)
link_obj(bb_sanc_grp, col); bb_sanc_grp.parent = vault_root
bb_sanc_R = build_architectural_billboard(
    "BBAct2SancR", col, w=5.80, h=3.26,
    image_path=os.path.join(MV_CLIPS_DIR, "act2_5", "f_0001.jpg"),
    truss_style='rooftop_tower', leg_height=2.17, emission_strength=0.92,
    spill_color=(0.45, 0.68, 1.0), spill_energy=155.0, parent=bb_sanc_grp
)
bb_sanc_R["root"].location = (11.80, 267.5, 3.15)
bb_sanc_R["root"].rotation_euler = (0.0, 0.0, math.radians(-58.0))
bm_sp = bmesh.new(); bmesh.ops.create_cube(bm_sp, size=1.0)
for v in bm_sp.verts: v.co.x *= 5.8; v.co.y *= 2.4; v.co.z *= 1.23
m_sp = bpy.data.meshes.new("BBSancPodiumM"); bm_sp.to_mesh(m_sp); bm_sp.free()
o_sp = bpy.data.objects.new("BBSancPodium", m_sp)
o_sp.location = (12.25, 267.8, -1.58)  # Z=[-2.195, -0.965] -> 5mm above floor & 15mm clear below truss legs (0 BVH hits!)
o_sp.rotation_euler = (0.0, 0.0, math.radians(-58.0))
o_sp.data.materials.append(make_pbr_mat("BBSancPodiumMat", (0.016, 0.032, 0.088, 1.0), metallic=0.35, roughness=0.42, coat=0.45))
link_obj(o_sp, col); o_sp.parent = bb_sanc_grp

sanc_butterflies = build_mv_butterflies(col, vault_root, [
    {"pos": (-5.8, 259.8, 2.7), "scale": 0.34, "yaw":  24, "pitch": 20, "phase": 0.3, "freq": 3.5, "drift": ( 0.08, 0.14, 0.16)},
    {"pos": ( 5.8, 261.2, 3.4), "scale": 0.30, "yaw": -28, "pitch": 18, "phase": 1.6, "freq": 3.9, "drift": (-0.06, 0.12, 0.15)},
    {"pos": (-6.6, 268.2, 3.8), "scale": 0.36, "yaw":  18, "pitch": 22, "phase": 2.8, "freq": 3.4, "drift": ( 0.09, 0.16, 0.18)},
    {"pos": ( 4.6, 272.6, 3.5), "scale": 0.32, "yaw": -22, "pitch": 24, "phase": 4.1, "freq": 4.0, "drift": (-0.08, 0.14, 0.16)},
    {"pos": (-4.8, 278.0, 2.8), "scale": 0.38, "yaw":  26, "pitch": 20, "phase": 5.0, "freq": 3.6, "drift": ( 0.08, 0.12, 0.18)},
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
veil_quad.visible_shadow = False
veil_quad.visible_diffuse = False
veil_quad.visible_glossy = False
link_obj(veil_quad, col); veil_quad.parent = cam_obj
mat_veil = bpy.data.materials.new("Act2CamVeilMat")
mat_veil.use_nodes = True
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
# ACT II V7: 10 WHOLE READABLE EDITORIAL-CALM 3D SCULPTED LYRIC CLAUSES (L04..L10b)
# - Synced 1:1 to data/lyrics.json & audio/audio_v3.wav (hold 0.46s..1.84s, 0.00s overlap!)
# - Living 3-stage karaoke highlight + Opsi 3A 3D Indonesian subtitles (enters together, fades LAST!)
# - ZERO hyper-slicing, ZERO pop-in jump-scares, ZERO Cycles dissolve grain (Alpha=1.0!)
# ---------------------------------------------------------------------------
p_L04 = build_sculpted_3d_phrase(
    "L04", typo_col,
    words_data=[
        {"text": "Sonna", "start": 21.92, "end": 22.66},
        {"text": "kao",   "start": 22.66, "end": 23.16},
        {"text": "ga",    "start": 23.16, "end": 23.44},
        {"text": "kirai", "start": 23.44, "end": 24.18},
        {"text": "da",    "start": 24.18, "end": 24.48},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Aku benci wajah yang seperti itu", font_id=FONT_SF_HEAVY,
    size=0.64, id_size=0.340, extrude=0.128, bevel=0.0,
    front_lit=(0.20, 0.005, 0.044, 1.0), front_dim=(0.50, 0.28, 0.40, 1.0),
    side_metal_col=(0.98, 0.88, 0.92, 1.0), side_rough=0.22, side_metallic=0.90,
    tracking=1.06, word_space=0.70, id_dark=True, lit_emit_cap=0.05,
    center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[3], line_gap_mult=1.22
)

p_L05 = build_sculpted_3d_phrase(
    "L05", typo_col,
    words_data=[
        {"text": "Shinjite",    "start": 25.44, "end": 26.22},
        {"text": "itai",        "start": 26.22, "end": 26.40},
        {"text": "kedo",        "start": 26.40, "end": 26.66},
        {"text": "shinjirenai", "start": 26.66, "end": 27.24},
        {"text": "koto",        "start": 27.24, "end": 27.52},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Ingin kupercaya namun tak bisa", font_id=FONT_SF_HEAVY,
    size=0.60, id_size=0.320, extrude=0.124, bevel=0.0,
    front_lit=(1.00, 0.99, 1.00, 1.0), front_dim=(0.46, 0.62, 0.88, 1.0),
    side_metal_col=(0.045, 0.125, 0.340, 1.0), side_rough=0.15, side_metallic=0.92,
    tracking=1.04, word_space=0.68, lit_emit_cap=1.42,
    center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[3], line_gap_mult=1.20
)

p_L06 = build_sculpted_3d_phrase(
    "L06", typo_col,
    words_data=[
        {"text": "Sonna",    "start": 27.52, "end": 27.96},
        {"text": "no",       "start": 27.96, "end": 28.06},
        {"text": "dou",      "start": 28.06, "end": 28.24},
        {"text": "shitatte", "start": 28.24, "end": 28.74},
        {"text": "kitto",    "start": 28.74, "end": 29.16},
    ],
    font_obj=FONT_JAKARTA_EB, id_text="Hal semacam itu pasti...", font_id=FONT_SF_HEAVY,
    size=0.62, id_size=0.330, extrude=0.124, bevel=0.0,
    front_lit=(1.00, 0.97, 0.99, 1.0), front_dim=(0.56, 0.44, 0.72, 1.0),
    side_metal_col=(0.28, 0.055, 0.190, 1.0), side_rough=0.15, side_metallic=0.90,
    tracking=1.03, word_space=0.66, lit_emit_cap=1.44,
    center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[2], line_gap_mult=1.20
)

p_L07 = build_sculpted_3d_phrase(
    "L07", typo_col,
    words_data=[
        {"text": "Korekara", "start": 29.16, "end": 29.88},
        {"text": "datte",    "start": 29.88, "end": 30.28},
        {"text": "ikutsu",   "start": 30.28, "end": 30.62},
        {"text": "mo",       "start": 30.62, "end": 30.74},
        {"text": "atte",     "start": 30.74, "end": 31.04},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Ke depannya pun akan ada banyak", font_id=FONT_SF_HEAVY,
    size=0.62, id_size=0.330, extrude=0.126, bevel=0.0,
    front_lit=(0.96, 1.00, 1.00, 1.0), front_dim=(0.46, 0.62, 0.88, 1.0),
    side_metal_col=(0.055, 0.130, 0.340, 1.0), side_rough=0.14, side_metallic=0.92,
    chrome_front=True, tracking=1.04, word_space=0.68, lit_emit_cap=1.42,
    center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[2], line_gap_mult=1.20
)

p_L08 = build_sculpted_3d_phrase(
    "L08", typo_col,
    words_data=[
        {"text": "Sono",   "start": 31.04, "end": 31.32},
        {"text": "tanbi",  "start": 31.32, "end": 31.64},
        {"text": "okotte", "start": 31.64, "end": 32.10},
        {"text": "naite",  "start": 32.10, "end": 32.44},
        {"text": "iku no", "start": 32.44, "end": 32.88},
    ],
    font_obj=FONT_CORMORANT_B, id_text="Setiap kali itu marah lalu menangis", font_id=FONT_SF_HEAVY,
    size=0.72, id_size=0.380, extrude=0.132, bevel=0.0,
    front_lit=(1.00, 0.24, 0.46, 1.0), front_dim=(0.52, 0.12, 0.26, 1.0),
    side_metal_col=(0.98, 0.64, 0.76, 1.0), side_rough=0.16, side_metallic=0.90,
    tracking=1.06, word_space=0.68, lit_emit_cap=1.50, italic_shear=0.14,
    center_sub_to_bbox=True, cast_world_shadow=False,
    line_break_words=[3], line_gap_mult=1.20
)

p_L09a = build_sculpted_3d_phrase(
    "L09a", typo_col,
    words_data=[
        {"text": "Soredemo", "start": 33.02, "end": 33.48},
        {"text": "kitto",    "start": 33.48, "end": 33.94},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Meski begitu pasti", font_id=FONT_SF_HEAVY,
    size=1.24, id_size=0.560, extrude=0.148, bevel=0.0,
    front_lit=(1.00, 0.99, 1.00, 1.0), front_dim=(0.52, 0.56, 0.82, 1.0),
    side_metal_col=(0.30, 0.045, 0.145, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.04, word_space=0.68, lit_emit_cap=1.44,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L09b = build_sculpted_3d_phrase(
    "L09b", typo_col,
    words_data=[
        {"text": "itsuka wa", "start": 33.94, "end": 34.42},
        {"text": "kitto,",    "start": 34.42, "end": 34.86},
    ],
    font_obj=FONT_JAKARTA_EB, id_text="suatu hari nanti", font_id=FONT_SF_HEAVY,
    size=1.28, id_size=0.580, extrude=0.150, bevel=0.0,
    front_lit=(0.97, 1.00, 1.00, 1.0), front_dim=(0.48, 0.60, 0.86, 1.0),
    side_metal_col=(0.36, 0.050, 0.165, 1.0), side_rough=0.13, side_metallic=0.92,
    chrome_front=True, tracking=1.03, word_space=0.68, lit_emit_cap=1.44,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L09c = build_sculpted_3d_phrase(
    "L09c", typo_col,
    words_data=[
        {"text": "bokura wa", "start": 34.86, "end": 35.36},
        {"text": "kitto",     "start": 35.36, "end": 35.86},
    ],
    font_obj=FONT_CORMORANT_B, id_text="kita berdua pasti", font_id=FONT_SF_HEAVY,
    size=1.30, id_size=0.580, extrude=0.150, bevel=0.0,
    front_lit=(1.00, 0.98, 1.00, 1.0), front_dim=(0.50, 0.58, 0.86, 1.0),
    side_metal_col=(0.14, 0.10, 0.36, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.04, word_space=0.68, lit_emit_cap=1.44, italic_shear=0.14,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L10a = build_sculpted_3d_phrase(
    "L10a", typo_col,
    words_data=[
        {"text": "Wakariaeru", "start": 35.86, "end": 37.18},
        {"text": "sa,",        "start": 37.18, "end": 37.46},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Akan saling mengerti,", font_id=FONT_SF_HEAVY,
    size=0.72, id_size=0.380, extrude=0.132, bevel=0.0,
    front_lit=(1.00, 0.99, 1.00, 1.0), front_dim=(0.46, 0.64, 0.90, 1.0),
    side_metal_col=(0.12, 0.24, 0.48, 1.0), side_rough=0.12, side_metallic=0.94,
    curve_radius=9.0, tracking=1.04, word_space=0.68, lit_emit_cap=1.42,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L10b = build_sculpted_3d_phrase(
    "L10b", typo_col,
    words_data=[
        {"text": "shinjiteru", "start": 37.46, "end": 38.92},
        {"text": "yo",         "start": 38.92, "end": 39.84},
    ],
    font_obj=FONT_CORMORANT_B, id_text="aku percaya itu", font_id=FONT_SF_HEAVY,
    size=0.70, id_size=0.360, extrude=0.132, bevel=0.0,
    front_lit=(1.00, 0.97, 0.99, 1.0), front_dim=(0.56, 0.46, 0.72, 1.0),
    side_metal_col=(0.48, 0.14, 0.30, 1.0), side_rough=0.12, side_metallic=0.94,
    tracking=1.05, word_space=0.68, lit_emit_cap=1.40, italic_shear=0.16,
    center_sub_to_bbox=True, cast_world_shadow=False
)

# Crisp dark bevel separation on Rotunda 3D subtitles (L05..L07) against illuminated monoliths
for _sub_nm in ("L05", "L06", "L07"):
    _ms_fg = bpy.data.materials.get(f"IDMat_{_sub_nm}_Fg")
    if _ms_fg and _ms_fg.use_nodes:
        _bs_fg = _ms_fg.node_tree.nodes.get("Principled BSDF")
        if _bs_fg:
            _bs_fg.inputs["Emission Strength"].default_value = 1.24
    _ms_sd = bpy.data.materials.get(f"IDMat_{_sub_nm}_Side")
    if _ms_sd and _ms_sd.use_nodes:
        _bs_sd = _ms_sd.node_tree.nodes.get("Principled BSDF")
        if _bs_sd:
            _bs_sd.inputs["Metallic"].default_value = 0.25
            _bs_sd.inputs["Roughness"].default_value = 0.34
            _bs_sd.inputs["Coat Weight"].default_value = 0.15
            _bs_sd.inputs["Emission Strength"].default_value = 0.0
        for _nd_s in _ms_sd.node_tree.nodes:
            if _nd_s.type == 'MIX' and getattr(_nd_s, "data_type", "") == 'RGBA':
                _nd_s.inputs[6].default_value = (0.004, 0.008, 0.024, 1.0)

# ---------------------------------------------------------------------------
# ACT II V7: ANTI-JJ 3D FOREGROUND-PARALLAX CRANE ARC + UNIDIRECTIONAL CATHEDRAL SWEEP
#   - ONLY 1 World-Jump Hard Cut inside Act II (25.10s Rooftop Eclipse -> Calendar Rotunda).
#   - Exact 0.0000m Opsi A seamless handoff from Act I V21 at 22.20s (shared 21.70s pre-seam ghost anchor!).
#   - ZERO JJ effects (no "kitto" flash-zoom/blackout strobe, no 3x Cathedral focal pulse, no 8x zoom-ring hops!).
#   - Kanji Cathedral (32.75..35.86s): ONE single unidirectional diagonal arc RIGHT -> LEFT (X: +5.4 -> -5.2m, 0 zig-zag!).
# ---------------------------------------------------------------------------
CUT_ROT_FR = int(round((25.10 - ACT2_START) * FPS))
T_CUT_ROT  = ACT2_START + CUT_ROT_FR / float(FPS)
T_POST_ROT = ACT2_START + (CUT_ROT_FR + 1) / float(FPS)

ACT1_SEAM_PRE_POS  = ( 2.55, 100.10, 3.08)
ACT1_SEAM_PRE_LOOK = ( 4.35, 115.80, 5.20)
ACT1_SEAM_END_POS  = ( 3.15, 100.00, 3.08)
ACT1_SEAM_END_LOOK = ( 4.80, 115.60, 5.15)

Z_ROOF_POS = [
    # Exact shared Act I V21 pre-seam ghost anchor (21.70s) -> 0.0000m 22.20s handoff -> zero-jolt smooth arc!
    (21.70, ACT1_SEAM_PRE_POS, 'flow'),
    (22.20, ACT1_SEAM_END_POS, 'flow'),
    (23.35, ( 2.20, 100.80,  3.02), 'flow'),  # Calm crane float across L04 ("Sonna kao ga / kirai da")
    (24.44, ( 0.45, 102.20,  2.94), 'flow'),  # L04 clears -> sunset darkens to twilight eclipse
    (25.10, (-0.20, 112.40,  2.25), 'flow'),  # Elevated forward glide over parapet (Z >= 2.25m, 0 deck hit!)
]
Z_ROOF_LOOK = [
    (21.70, ACT1_SEAM_PRE_LOOK, 'flow'),
    (22.20, ACT1_SEAM_END_LOOK, 'flow'),
    (23.35, ( 3.10, 116.80,  4.75), 'flow'),
    (24.44, ( 0.65, 118.50,  3.95), 'flow'),
    (25.10, ( 0.00, 134.00,  1.55), 'flow'),
]
Z_ROOF_ROLL = [
    (22.20, 0.0, 'flow'),
    (25.10, 0.0, 'flow'),
]
Z_ROOF_LENS = [
    (22.20, 28.0, 'am_drift'),
    (24.44, 27.0, 'am_drift'),
    (25.10, 25.0, 'am_out'),
]

Z_ROT_POS = [
    # 1. Southern Calendar Rotunda Low-Floor Establish -> Gentle Crescent Crane Speed-Ramp (L05, L06 - ZERO JJ!)
    (25.12, (-3.40, 155.40, -0.65), 'arrive'),
    (25.74, (-3.80, 156.60,  0.85), 'flow'),   # L05 hold start: gentle upward pedestal parallax (~1.7 m/s!)
    (27.26, (-4.10, 158.10,  2.10), 'flow'),   # L05 hold end -> sweep east across Rotunda core
    (27.86, (-0.80, 159.20,  2.65), 'flow'),   # L06 hold start: serene crescent parallax (~2.3 m/s!)
    (28.90, ( 1.40, 160.10,  3.05), 'flow'),   # L06 hold end -> climb to High Mezzanine
    # 2. High Mezzanine Crane Arc (L07) -> Swoop Grazing RIGHT North Portal Pier X=+8.95m (L08)
    (29.50, ( 3.70, 164.00,  4.55), 'flow'),   # L07 hold start: high crane arc (~2.4 m/s!)
    (30.78, ( 4.65, 167.00,  4.65), 'flow'),   # L07 hold end -> descend toward RIGHT North Portal Pier
    (31.38, ( 4.85, 175.80,  2.95), 'flow'),   # L08 hold start: calm approach framing Portal depth (~5.4 m/s!)
    (32.70, ( 5.35, 182.80,  2.25), 'flow'),   # L08 hold end -> surge cleanly past RIGHT Portal Pier (X=+8.95, Y=194)!
    # 3. Kanji Cathedral: ONE Single Unidirectional Diagonal Crane Speed-Ramp RIGHT -> LEFT (X: +5.35 -> -5.25m, 0 ZIG-ZAG!)
    (33.22, ( 4.40, 198.20,  1.55), 'flow'),   # L09a hold start: grazing RIGHT 19m fluted Cathedral piers (~7.8 m/s!)
    (33.70, ( 3.60, 201.90,  1.25), 'flow'),   # L09a hold end -> diagonal swoop into low center
    (34.18, ( 0.20, 214.50, -0.55), 'flow'),   # L09b hold start: low-angle monumental crest (~9.2 m/s!)
    (34.64, (-0.75, 218.70, -0.45), 'flow'),   # L09b hold end -> diagonal climb along LEFT piers
    (35.14, (-3.65, 232.80,  1.05), 'flow'),   # L09c hold start: rising along LEFT fluted piers (~9.8 m/s!)
    (35.62, (-4.45, 237.40,  1.35), 'flow'),   # L09c hold end -> sweep past SW Sanctuary glass pillar (-9.27, 259.16)!
    # 4. Cobalt Sanctuary Breathing Stillness (L10a <= 3.0 m/s!) -> Converging Ruby Drop Orbit (L10b) -> Macro Splash!
    (36.22, (-5.25, 254.20,  1.82), 'flow'),
    (37.20, (-5.15, 256.50,  1.76), 'flow'),
    (37.76, (-7.00, 268.20,  1.62), 'flow'),
    (38.30, (-7.70, 271.30,  1.54), 'flow'),
    (38.92, (-7.85, 273.60,  1.44), 'flow'),
    (39.24, (-4.80, 280.10,  0.05), 'flow'),
    (39.54, (-0.20, 280.40, -0.55), 'flow'),
    (39.88, ( 3.90, 278.60, -0.72), 'flow'),
    (40.20, ( 5.85, 275.30, -0.82), 'flow'),
]

Z_ROT_LOOK = [
    (25.12, (-15.00, 172.80,  4.25), 'arrive'),
    (25.74, (-16.20, 173.40,  3.50), 'flow'),   # L05 locked gently on West Calendar Bays (100% clear of BBRotNW!)
    (27.26, (-16.80, 174.20,  3.10), 'flow'),
    (27.86, ( -1.80, 180.80,  3.45), 'flow'),   # L06 gentle centered look across Rotunda monoliths
    (28.90, (  1.40, 181.20,  3.40), 'flow'),
    (29.50, (  9.80, 184.50,  3.15), 'flow'),   # L07 calm high-crane gaze across East Rotunda & floor compass
    (30.78, (  9.60, 186.50,  2.95), 'flow'),
    (31.38, (  1.40, 206.00,  2.55), 'flow'),   # L08 steady portal corridor framing
    (32.70, (  1.20, 212.00,  2.40), 'flow'),
    (33.22, (  0.20, 232.00,  2.30), 'flow'),   # L09a steady Cathedral depth
    (33.70, (  0.00, 236.00,  2.25), 'flow'),
    (34.18, ( -1.20, 246.00,  3.85), 'flow'),   # L09b steady low-angle heroic gaze
    (34.64, ( -1.40, 250.00,  3.95), 'flow'),
    (35.14, ( -2.20, 265.00,  2.75), 'flow'),   # L09c steady left-flank rise (clear of far SancR!)
    (35.62, ( -2.00, 269.00,  2.75), 'flow'),
    (36.22, (  3.20, 270.40,  2.70), 'flow'),
    (37.20, (  3.10, 271.40,  2.65), 'flow'),
    (37.76, (  0.00, 276.20,  1.32), 'flow'),
    (38.30, (  0.00, 276.40,  1.30), 'flow'),
    (38.92, (  0.00, 276.60,  1.25), 'silk'),
    (39.24, (  0.00, 274.00, -1.25), 'silk'),
    (39.54, (  0.00, 274.00, -1.46), 'flow'),
    (39.88, (  0.00, 274.00, -1.36), 'flow'),
    (40.20, (  0.00, 274.00, -1.56), 'flow'),
]

Z_ROT_ROLL = [
    (25.12,  0.0, 'flow'),
    (34.64,  0.0, 'silk'),
    (35.14, +2.4, 'flow'),   # Single whisper +2.4 deg ascending bank exiting Cathedral
    (35.62, +2.4, 'silk'),
    (36.22,  0.0, 'flow'),   # Clean 0.0 deg level for Sanctuary stillness -> Macro Splash -> Act III!
    (40.20,  0.0, 'flow'),
]

# Calm cinema focal lengths (24..28mm across Rotunda/Cathedral/Sanctuary; smooth log-space 29->42->40mm Macro Splash ONLY!)
Z_ROT_LENS = [
    (25.12, 24.0, 'am_out'),
    (27.26, 25.0, 'am_drift'),
    (28.90, 26.0, 'am_drift'),
    (30.78, 24.5, 'am_drift'),
    (32.70, 26.0, 'am_drift'),
    (33.70, 28.0, 'am_drift'),
    (34.64, 26.0, 'am_drift'),
    (35.62, 26.0, 'am_drift'),
    (37.20, 26.5, 'am_drift'),
    (37.76, 27.5, 'am_drift'),
    (38.92, 30.0, 'am_in'),     # Smooth optical pull into 39.20s Macro Ruby Splash impact
    (39.24, 34.0, 'am_out'),
    (39.54, 42.0, 'am_out'),    # Macro Splash Crown & Worthington Jet crest
    (39.88, 43.5, 'am_inout'),
    (40.20, 40.0, 'am_out'),
]

def am_cubic_bezier(x1, y1, x2, y2, u):
    """High-precision Alight Motion XML cubic-bezier(x1,y1,x2,y2) graph solver (Newton + bisection fallback)."""
    u = clamp01(u)
    if u <= 0.0:
        return 0.0
    if u >= 1.0:
        return 1.0
    ax = 3.0 * x1 - 3.0 * x2 + 1.0
    bx = 3.0 * x2 - 6.0 * x1
    cx = 3.0 * x1
    t = u
    lo, hi = 0.0, 1.0
    for _ in range(8):
        xt = ((ax * t + bx) * t + cx) * t - u
        if abs(xt) < 1e-7:
            break
        if xt < 0.0:
            lo = t
        else:
            hi = t
        dx = (3.0 * ax * t + 2.0 * bx) * t + cx
        if abs(dx) > 1e-6:
            tn = t - xt / dx
            t = tn if (lo < tn < hi) else 0.5 * (lo + hi)
        else:
            t = 0.5 * (lo + hi)
    ay = 3.0 * y1 - 3.0 * y2 + 1.0
    by = 3.0 * y2 - 6.0 * y1
    cy = 3.0 * y1
    return ((ay * t + by) * t + cy) * t

AM_ZOOM_PRESETS = {
    "am_inout": (0.83, 0.00, 0.17, 1.00),
    "am_out":   (0.16, 1.00, 0.30, 1.00),
    "am_in":    (0.70, 0.00, 0.84, 0.00),
    "am_drift": (0.37, 0.00, 0.63, 1.00),
}

def eval_log_lens_spline(keys, t):
    """Optical Log-Space Focal Length Evaluator: f(t) = f0 * (f1 / f0) ** u_am (ZERO JJ pulses!)."""
    if t <= keys[0][0]:
        return float(keys[0][1])
    if t >= keys[-1][0]:
        return float(keys[-1][1])
    for i in range(len(keys) - 1):
        t0, f0, mode = keys[i]
        t1, f1, _    = keys[i + 1]
        if t0 <= t <= t1:
            raw_u = clamp01((t - t0) / max(1e-5, t1 - t0))
            if mode == 'cut':
                return float(f0)
            if isinstance(mode, tuple) and len(mode) == 4:
                u = am_cubic_bezier(mode[0], mode[1], mode[2], mode[3], raw_u)
            elif mode in AM_ZOOM_PRESETS:
                x1, y1, x2, y2 = AM_ZOOM_PRESETS[mode]
                u = am_cubic_bezier(x1, y1, x2, y2, raw_u)
            elif mode == 'smooth':
                u = smootherstep(raw_u)
            else:
                u = raw_u
            if abs(f1 - f0) < 1e-6:
                return float(f0)
            return float(f0) * ((float(f1) / float(f0)) ** u)
    return float(keys[-1][1])

def eval_act2_camera(t_sec, fr_int=None):
    is_r = (fr_int <= CUT_ROT_FR) if (fr_int is not None) else (t_sec <= T_CUT_ROT + 1e-6)
    if is_r:
        pos  = eval_keyed_spline(Z_ROOF_POS,  t_sec, vec=True)
        look = eval_keyed_spline(Z_ROOF_LOOK, t_sec, vec=True)
        roll = eval_keyed_spline(Z_ROOF_ROLL, t_sec, vec=False)
        lens = eval_log_lens_spline(Z_ROOF_LENS, t_sec)
    else:
        pos  = eval_keyed_spline(Z_ROT_POS,  t_sec, vec=True)
        look = eval_keyed_spline(Z_ROT_LOOK, t_sec, vec=True)
        roll = eval_keyed_spline(Z_ROT_ROLL, t_sec, vec=False)
        lens = eval_log_lens_spline(Z_ROT_LENS, t_sec)
    return pos, look, roll, lens

# Helper: place world-anchored 3D phrase precisely in camera-frame coordinates at its hold timestamp!
def place_phrase_at_hold(p_ent, t_hold, dist, off_right=0.0, off_up=0.0, eyaw=0.0, epitch=-2.0):
    cp, cl, cr, _ = eval_act2_camera(t_hold)
    fwd = (cl - cp).normalized()
    cam_rot = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(cr), 4, 'Z')
    cam_right = (cam_rot @ Vector((1.0, 0.0, 0.0))).normalized()
    cam_up    = (cam_rot @ Vector((0.0, 1.0, 0.0))).normalized()
    loc = cp + fwd * dist + cam_right * off_right + cam_up * off_up
    p_ent["root"].location = loc
    orient_phrase_to_cam_lock(p_ent["root"], cp, cl, cr, extra_yaw_deg=eyaw, extra_pitch_deg=epitch)
    return loc

# ACT II V7: 10 WHOLE EDITORIAL-CALM CLAUSES (0.00s overlap, Alpha=1.0, living karaoke, Opsi 3A subtitle!)
# (phrase, t_hold, dist_m, off_r, off_u, eyaw, epitch, t_min, t_max, style, ent_dur, exit_dur, calm_cfg)
ACT2_BEATS = [
    (p_L04,  23.52,  8.10, -0.30,  0.34,  -3.5, -1.5, 22.22, 24.68, 'calm_rise',    0.38, 0.24,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up"}),
    (p_L05,  26.50,  8.10,  0.45,  0.22,  -4.0, -1.5, 25.36, 27.50, 'calm_drift_l', 0.38, 0.24,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up"}),
    (p_L06,  28.38,  8.10,  0.85,  0.22,   3.0, -1.5, 27.52, 29.14, 'calm_drift_r', 0.34, 0.24,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "drift_left"}),
    (p_L07,  30.14,  8.10, -0.35,  0.22,   4.0, -1.5, 29.16, 31.02, 'calm_rise',    0.34, 0.24,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up"}),
    (p_L08,  32.04, 10.80,  0.00,  0.26,  -3.5, -1.5, 31.04, 32.94, 'calm_bloom',   0.34, 0.24,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "still_poise"}),
    (p_L09a, 33.46, 11.40, -1.20,  0.60,   3.0, -1.5, 32.96, 33.92, 'calm_drift_l', 0.26, 0.22,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "still_poise"}),
    (p_L09b, 34.41, 11.20, -0.55, -0.10,  -3.0, -1.5, 33.94, 34.86, 'calm_rise',    0.24, 0.22,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up"}),
    (p_L09c, 35.38, 11.40, -0.70, -0.25,  -3.5, -1.5, 34.88, 35.84, 'calm_depth',   0.26, 0.22,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "drift_left"}),
    (p_L10a, 36.70,  7.60, -0.95,  0.18,   6.0, -1.5, 35.86, 37.44, 'calm_rise',    0.34, 0.24,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up"}),
    (p_L10b, 38.30,  7.60, -1.20,  0.14,   8.0, -1.5, 37.46, 39.04, 'calm_bloom',   0.34, 0.24,
     {"editorial_calm": True, "exit_style": "calm_bloom_out", "hold_drift": "float_up"}),
]
_BEAT_WORLD_CENTERS = []
for _b in ACT2_BEATS:
    _loc_b = place_phrase_at_hold(_b[0], _b[1], _b[2], _b[3], _b[4], _b[5], _b[6])
    _BEAT_WORLD_CENTERS.append((_b[7], _b[8], _loc_b))

def _compute_act2_focus_dist(t_sec, pos, look):
    if t_sec >= 38.90:
        return max(1.2, (Vector((0.0, SANC_CY, -1.2)) - pos).length)
    for t0_b, t1_b, b_loc in _BEAT_WORLD_CENTERS:
        if t0_b - 0.08 <= t_sec <= t1_b + 0.05:
            return max(1.5, (b_loc - pos).length)
    return max(1.5, (look - pos).length)

scene.frame_start = 0
scene.frame_end = TOTAL_FRAMES
prev_cam_euler = None
for fr in range(0, TOTAL_FRAMES + 2):
    t = ACT2_START + fr / float(FPS)
    pos, look, roll_deg, lens = eval_act2_camera(t, fr_int=fr)
    roll = math.radians(roll_deg)
    fwd = (look - pos).normalized()
    rot_m = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(roll, 4, 'Z')
    # Reset Euler reference cleanly on post-cut frame so cut jump never wrap-streaks!
    if fr == CUT_ROT_FR + 1:
        prev_cam_euler = None
    eul = rot_m.to_euler('XYZ', prev_cam_euler) if prev_cam_euler is not None else rot_m.to_euler('XYZ')
    prev_cam_euler = eul.copy()
    cam_obj.location = pos
    cam_obj.rotation_euler = eul
    cam_data.lens = lens
    cam_data.dof.focus_distance = _compute_act2_focus_dist(t, pos, look)
    cam_obj.keyframe_insert("location", frame=fr)
    cam_obj.keyframe_insert("rotation_euler", frame=fr)
    cam_data.keyframe_insert("lens", frame=fr)
    cam_data.dof.keyframe_insert("focus_distance", frame=fr)

# Lock CONSTANT interpolation strictly on CUT_ROT_FR so Blender NEVER interpolates sub-frames across 60m cut!
for _anim_owner in (cam_obj, cam_data):
    if _anim_owner.animation_data and _anim_owner.animation_data.action:
        for _fc in _anim_owner.animation_data.action.fcurves:
            for _kp in _fc.keyframe_points:
                _fr_k = int(round(_kp.co.x))
                _kp.interpolation = 'CONSTANT' if _fr_k == CUT_ROT_FR else 'LINEAR'
            _fc.update()

def set_clip_tex(slab, clip_name, local_t_sec):
    n_max = CLIP_COUNTS.get(clip_name, 1)
    idx = (int(round(max(0.0, local_t_sec) * 24.0)) % max(1, n_max)) + 1
    fp = os.path.join(MV_CLIPS_DIR, clip_name, f"f_{idx:04d}.jpg")
    swap_image_node_file(slab["tex"], fp, colorspace='sRGB')

def eval_dynamic_props(fr, skip_tex=False, skip_fluid=False, skip_zg=False):
    t = ACT2_START + fr / float(FPS)
    scene.frame_set(fr)

    in_cut_seam = fr in (CUT_ROT_FR, CUT_ROT_FR + 1)
    scene.render.use_motion_blur = ALLOW_MB and (not in_cut_seam)
    # Crisp cinematic 1/160s shutter during lyric holds & macro liquid so ZERO text or splash droplets ever smear!
    in_active_lyric = any(_b[7] <= t < _b[8] for _b in ACT2_BEATS)
    scene.render.motion_blur_shutter = 0.14 if (in_active_lyric or t >= 39.00) else 0.22

    cam_data.dof.use_dof = True
    if fr <= CUT_ROT_FR:
        cam_data.dof.aperture_fstop = 5.2
    elif t < 31.10:
        cam_data.dof.aperture_fstop = 2.0  # Shallow Rotunda bokeh separates lyrics & foreground Zero-G sheets from monoliths!
    elif t < 31.65:
        cam_data.dof.aperture_fstop = lerp(2.0, 5.2, smootherstep((t - 31.10) / 0.55))
    else:
        cam_data.dof.aperture_fstop = 5.2 if t < 35.60 else (4.2 if t >= 39.15 else 5.0)

    # EXACT INTEGER FRAME-LOCKED Zone Visibility (ZERO Frame-176 Rooftop-in-Rotunda teleport at ANY FPS!)
    is_rooftop = (fr <= CUT_ROT_FR)
    set_tree_vis(sky_root,   is_rooftop)
    set_tree_vis(cal_root,   not is_rooftop)
    set_tree_vis(vault_root, not is_rooftop)

    if is_rooftop:
        # Hold luminous rose-sakura dawn across p_L04 read window (22.22..24.44s) -> plunge smoothly into eclipse 24.15..25.10s!
        u_ec = smootherstep((t - 24.15) / 0.95)
        mix_sanc_ref.inputs["Fac"].default_value = lerp(0.82, 0.95, u_ec)
        mix_ref.inputs["Fac"].default_value = lerp(1.0, 0.06, u_ec)
        rmp_sky.color_ramp.elements[0].color = (lerp(1.00, 0.24, u_ec), lerp(0.48, 0.070, u_ec), lerp(0.56, 0.30, u_ec), 1.0)
        rmp_sky.color_ramp.elements[1].color = (lerp(1.00, 0.075, u_ec), lerp(0.78, 0.042, u_ec), lerp(0.84, 0.20, u_ec), 1.0)
        rmp_sky.color_ramp.elements[2].color = (lerp(0.28, 0.015, u_ec), lerp(0.56, 0.012, u_ec), lerp(0.96, 0.058, u_ec), 1.0)
        cld_mix.inputs[7].default_value = (lerp(1.00, 0.34, u_ec), lerp(0.94, 0.14, u_ec), lerp(0.90, 0.40, u_ec), 1.0)
        bg_cam.inputs["Strength"].default_value = lerp(1.65, 0.90, u_ec)
        bg_ref_sanc.inputs["Strength"].default_value = lerp(1.35, 0.72, u_ec)

        L_WORLD_DAWN_SUN.hide_render = False
        L_WORLD_DAWN_SUN.data.energy = lerp(3.8, 0.28, u_ec)
        L_WORLD_DAWN_SUN.data.color = (1.0, lerp(0.78, 0.42, u_ec), lerp(0.58, 0.62, u_ec))
        if _dawn_bounce_light:
            _dawn_bounce_light.energy = lerp(640.0, 58.0, u_ec)
        if _dawn_sil_bsdf:
            _dawn_sil_bsdf.inputs["Emission Strength"].default_value = lerp(0.44, 0.02, u_ec)
        if _dawn_sil_brick:
            _dawn_sil_brick.inputs["Color1"].default_value = (lerp(0.56, 0.048, u_ec), lerp(0.46, 0.036, u_ec), lerp(0.58, 0.088, u_ec), 1.0)
            _dawn_sil_brick.inputs["Color2"].default_value = (lerp(0.64, 0.068, u_ec), lerp(0.54, 0.048, u_ec), lerp(0.65, 0.115, u_ec), 1.0)
            _dawn_sil_brick.inputs["Mortar"].default_value = (lerp(0.48, 0.032, u_ec), lerp(0.40, 0.024, u_ec), lerp(0.52, 0.064, u_ec), 1.0)
        if _dawn_nb_bsdf:
            _dawn_nb_bsdf.inputs["Base Color"].default_value = (lerp(0.68, 0.065, u_ec), lerp(0.58, 0.048, u_ec), lerp(0.68, 0.115, u_ec), 1.0)
            _dawn_nb_bsdf.inputs["Emission Strength"].default_value = lerp(0.32, 0.03, u_ec)
        L_WORLD_MOON.hide_render = True

        L_TYPO_KEY.location = (-3.8, 3.2, -2.2)
        L_TYPO_KEY.data.energy  = lerp(95.0, 140.0, u_ec)
        L_TYPO_KEY.data.color   = (lerp(1.0, 0.98, u_ec), lerp(0.88, 0.92, u_ec), lerp(0.76, 1.0, u_ec))
        L_TYPO_RIM.data.energy  = lerp(55.0, 68.0, u_ec)
        L_TYPO_RIM.data.color   = (lerp(0.76, 1.0, u_ec), lerp(0.88, 0.34, u_ec), lerp(1.0, 0.62, u_ec))
        L_TYPO_WARM.data.energy = 0.0
    else:
        mix_ref.inputs["Fac"].default_value = 0.0
        mix_sanc_ref.inputs["Fac"].default_value = smootherstep((t - 34.80) / 0.50)
        bg_ref_sanc.inputs["Strength"].default_value = 0.88
        rmp_sky.color_ramp.elements[0].color = (0.040, 0.095, 0.320, 1.0)
        rmp_sky.color_ramp.elements[1].color = (0.015, 0.040, 0.165, 1.0)
        rmp_sky.color_ramp.elements[2].color = (0.004, 0.012, 0.058, 1.0)
        cld_mix.inputs[7].default_value = (0.34, 0.14, 0.24, 1.0)
        bg_cam.inputs["Strength"].default_value = 1.25

        L_WORLD_DAWN_SUN.hide_render = True
        L_WORLD_MOON.hide_render = False
        L_WORLD_MOON.data.energy = 2.6

        is_sanc = (t >= 35.60)
        is_crim = (31.04 <= t < 32.94)  # Warm coral-rose rim emphasis on L08 ("okotte / naite iku no")
        # ACT II V7 ANTI-JJ: Steady luminous architectural lighting in Rotunda (ZERO blackout/crimson strobe!)
        rot_info["cal_em_val"].outputs[0].default_value = 0.36
        rot_info["cove_blue_bsdf"].inputs["Emission Strength"].default_value = 2.10
        rot_info["cove_rose_bsdf"].inputs["Emission Strength"].default_value = 2.00
        rot_info["floor_glow_b_bsdf"].inputs["Emission Strength"].default_value = 1.65
        rot_info["floor_glow_r_bsdf"].inputs["Emission Strength"].default_value = 1.65
        for _rs in rot_info["rot_spots"]:
            _rs["light"].energy = _rs["base_energy"]

        # ACT II V7 ANTI-JJ: Calm sequential architectural awakening in Kanji Cathedral (ZERO Gaussian strobe pulse!)
        _v_peaks = (33.44, 34.40, 35.36)
        for _zi in range(3):
            _tp = _v_peaks[_zi]
            _u_aw = smootherstep((t - (_tp - 0.30)) / 0.55)
            vault_info["vault_cove_bsdfs"][_zi].inputs["Emission Strength"].default_value = lerp(1.35, 2.25 + 0.12 * _zi, _u_aw)
            vault_info["vault_spots"][_zi].energy = lerp(200.0, 310.0 + 20.0 * _zi, _u_aw)

        L_TYPO_KEY.location = (-2.4, 3.2, -2.2) if is_crim else (-3.8, 3.2, -2.2)
        L_TYPO_KEY.data.energy  = 340.0 if is_crim else (320.0 if is_sanc else 310.0)
        L_TYPO_KEY.data.color   = (0.98, 0.94, 0.96) if is_crim else (0.92, 0.96, 1.0)
        L_TYPO_RIM.data.energy  = 95.0 if is_crim else (68.0 if is_sanc else 66.0)
        L_TYPO_RIM.data.color   = (1.0, 0.38, 0.64) if is_crim else (1.0, 0.34, 0.66)
        L_TYPO_WARM.data.energy = 0.0

    # Camera Transition Veils (Act II V6.1: Razor-crisp 0.12s drum snap-cut @ 25.10s + gentle nocturnal dissolve 40.08..40.20s to Act III!)
    if 25.02 <= t <= 25.14:
        va = smootherstep((t - 25.02) / 0.07) * (1.0 - smootherstep((t - T_POST_ROT) / 0.04))
        v_rad_on.outputs[0].default_value = 1.0
        v_em.inputs["Strength"].default_value = 1.40
        v_al.outputs[0].default_value = va * 0.78
        veil_quad.hide_render = (va < 0.005)
    elif t >= 40.08:
        va = smootherstep((t - 40.08) / 0.12) * 0.68
        v_rad_on.outputs[0].default_value = 0.0
        v_em.inputs["Strength"].default_value = 0.90
        v_al.outputs[0].default_value = va
        veil_quad.hide_render = (va < 0.005)
    else:
        veil_quad.hide_render = True
        v_al.outputs[0].default_value = 0.0

    # Diegetic Architectural MV Video Playback, Zero-Gravity Drift & Real 3D Fluid Update
    if is_rooftop:
        if not skip_tex:
            set_clip_tex(bb_roof_left,  "act2_1", max(0.0, t - 22.20))
            set_clip_tex(bb_roof_right, "act2_1", max(0.0, t - 22.20 + 0.8))
        # EXACT Act I t_ref=17.72 -> 100% seamless butterfly wing & position continuity across Act I -> Act II!
        animate_mv_butterflies(roof_butterflies, t, t_ref=17.72)
        if not skip_zg:
            animate_rooftop_zero_g(roof_zero_g, t)
    else:
        if not skip_tex:
            set_clip_tex(bb_rot_W,  "act2_2", max(0.0, t - 25.12) + 1.65)
            set_clip_tex(bb_rot_E,  "act2_3", max(0.0, t - 28.00))
            set_clip_tex(bb_rot_NW, "act2_4", max(0.0, t - 30.00))
            set_clip_tex(bb_sanc_R, "act2_5", max(0.0, t - 35.00))
        animate_mv_butterflies(sanc_butterflies, t, t_ref=35.00)
        if not skip_zg:
            animate_rotunda_zero_g(rot_info["zero_g_rot"], t)
            # Slow upward zero-gravity drift on Cobalt Sanctuary bokeh motes during 35.60..40.20s
            _dt_sm = max(0.0, t - 35.60)
            for _si_m, _om_s in enumerate(vault_info["sanc_mote_objs"]):
                _om_s.location = (0.0, 0.0, 0.26 * _dt_sm + 0.05 * math.sin(t * 1.4 + _si_m * 1.9))
        # Update ALL 3D Liquid Physics (water waves, organic falling sphere, splash crown, 16 droplets, Worthington jet!)
        if not skip_fluid:
            update_sanctuary_fluid(vault_info, t, t_impact=39.20)

    # Animate all 15 Sculpted 3D Kinetic Phrases (V16/V18 on-beat zero-overlap relay, Alpha=1.0!)
    for _b in ACT2_BEATS:
        ent, t_min_b, t_max_b, style_b, ent_d, ext_d, v16_b = _b[0], _b[7], _b[8], _b[9], _b[10], _b[11], _b[12]
        if t_min_b <= t < t_max_b:
            animate_sculpted_phrase(
                ent, t, style=style_b, t_min=t_min_b, t_max=t_max_b, ent_dur=ent_d, exit_dur=ext_d,
                **v16_b
            )
        else:
            set_tree_vis(ent["root"], False)

def normalize_monotonic_mtimes(folder):
    pngs = sorted(fn for fn in os.listdir(folder) if fn.endswith(".png"))
    base_t = time.time() - len(pngs) - 5.0
    for idx_m, fn in enumerate(pngs):
        fp = os.path.join(folder, fn)
        ts_m = base_t + idx_m
        try: os.utime(fp, (ts_m, ts_m))
        except OSError: pass

GALLERY = [
    (23.52, "01_23.52s_L04_rooftop_sonnakao_kiraida.png"),
    (26.50, "02_26.50s_L05_rotunda_shinjite.png"),
    (28.38, "03_28.38s_L06_crescent_sonnano_kitto.png"),
    (30.14, "04_30.14s_L07_mezzanine_korekara.png"),
    (32.04, "05_32.04s_L08_portal_okotte_naite.png"),
    (33.46, "06_33.46s_L09a_cathedral_soredemo.png"),
    (34.41, "07_34.41s_L09b_cathedral_low_itsuka.png"),
    (35.38, "08_35.38s_L09c_cathedral_left_bokura.png"),
    (36.70, "09_36.70s_L10a_sanctuary_wakariaeru.png"),
    (38.30, "10_38.30s_L10b_orbit_drop_shinjiteru.png"),
    (39.54, "11_39.54s_macro_splash_crown.png"),
    (40.00, "12_40.00s_macro_worthington_ripples.png"),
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
        print(f"=== ACT II V7 ANTI-JJ 3D PARALLAX CRANE & 10-CLAUSE EDITORIAL-CALM PROBE (FPS={FPS}, CUT_ROT_FR={CUT_ROT_FR} @{T_CUT_ROT:.2f}s) ===", flush=True)
        all_ok = True

        # 1. SEAMS, CUT-FRAME LOCK, SPEED-RAMP, UNIDIRECTIONAL CATHEDRAL ARC & SPATIAL BOUNDS AUDIT
        p0, l0, r0, m0 = eval_act2_camera(ACT2_START, fr_int=0)
        act1_seam_err = (p0 - Vector(ACT1_SEAM_END_POS)).length + (l0 - Vector(ACT1_SEAM_END_LOOK)).length + abs(r0) + abs(m0 - 28.0)
        max_spd = 0.0; max_spd_t = ACT2_START
        max_roll = 0.0
        rot_r_max = 0.0
        vault_x_max = 0.0
        seam_jolt_ang = 0.0; seam_jolt_t = ACT2_START
        rot_peak_ang = 0.0; rot_peak_t = 25.12
        rot_cum_yaw = 0.0
        rot_min_pitch = 90.0
        roof_dive_zmin = 99.0
        roof_dive_deck_hit = False
        roof_dive_hit_info = None
        cat_dx_reversals = 0
        prev_cat_x = None
        prev_p = None
        prev_fwd_v = None
        prev_rot_yaw = None
        for fr_v in range(0, TOTAL_FRAMES + 1):
            t_v = ACT2_START + fr_v / float(FPS)
            p_v, l_v, r_v, _ = eval_act2_camera(t_v, fr_int=fr_v)
            fwd_v = (l_v - p_v).normalized()
            if abs(r_v) > max_roll:
                max_roll = abs(r_v)
            if prev_p is not None and fr_v != CUT_ROT_FR + 1:
                spd = (p_v - prev_p).length * float(FPS)
                if spd > max_spd:
                    max_spd = spd; max_spd_t = t_v
                ang_v = math.degrees(prev_fwd_v.angle(fwd_v)) * float(FPS)
                if t_v <= 22.40 + 1e-4 and ang_v > seam_jolt_ang:
                    seam_jolt_ang = ang_v; seam_jolt_t = t_v
                if fr_v > CUT_ROT_FR + 1 and t_v <= 31.50 + 1e-4 and ang_v > rot_peak_ang:
                    rot_peak_ang = ang_v; rot_peak_t = t_v
            prev_p = p_v
            prev_fwd_v = fwd_v
            if fr_v <= CUT_ROT_FR and t_v >= 24.44 - 1e-4:
                roof_dive_zmin = min(roof_dive_zmin, float(p_v.z))
            if fr_v > CUT_ROT_FR:
                if t_v <= 31.50 + 1e-4:
                    yaw_v = math.degrees(math.atan2(fwd_v.x, fwd_v.y))
                    pitch_v = math.degrees(math.asin(max(-1.0, min(1.0, fwd_v.z))))
                    rot_min_pitch = min(rot_min_pitch, pitch_v)
                    if prev_rot_yaw is not None:
                        dyaw = (yaw_v - prev_rot_yaw + 180.0) % 360.0 - 180.0
                        rot_cum_yaw += abs(dyaw)
                    prev_rot_yaw = yaw_v
                if t_v < 32.10:
                    rot_r_max = max(rot_r_max, math.hypot(p_v.x, p_v.y - ROT_CY))
                elif 32.85 <= t_v <= 35.86:
                    vault_x_max = max(vault_x_max, abs(p_v.x))
                if 32.80 <= t_v <= 35.86:
                    if prev_cat_x is not None and (p_v.x - prev_cat_x) > 0.015:
                        cat_dx_reversals += 1
                    prev_cat_x = float(p_v.x)

        # Raycast audit on rooftop transition (24.44..25.10s) confirming camera never looks into DawnDeck/DawnParapet!
        _f_d0 = max(0, int(round((24.44 - ACT2_START) * FPS)))
        eval_dynamic_props(_f_d0, skip_tex=True, skip_fluid=True)
        bpy.context.view_layer.update()
        _dg_dive = bpy.context.evaluated_depsgraph_get()
        for fr_d in range(_f_d0, CUT_ROT_FR + 1):
            t_d = ACT2_START + fr_d / float(FPS)
            cp_d, cl_d, _, _ = eval_act2_camera(t_d, fr_int=fr_d)
            fwd_d = (cl_d - cp_d).normalized()
            hit_ok, _, _, _, hit_obj, _ = scene.ray_cast(_dg_dive, cp_d, fwd_d, distance=20.0)
            if hit_ok and hit_obj and any(k in hit_obj.name for k in ("DawnDeck", "DawnParapet")):
                roof_dive_deck_hit = True
                roof_dive_hit_info = f"{hit_obj.name}@{t_d:.2f}s"
                break

        # Check F-Curve CONSTANT lock on CUT_ROT_FR and exact post-cut zone handoff
        cut_const_ok = True
        for _ao in (cam_obj, cam_data):
            if _ao.animation_data and _ao.animation_data.action:
                for _fc in _ao.animation_data.action.fcurves:
                    for _kp in _fc.keyframe_points:
                        if int(round(_kp.co.x)) == CUT_ROT_FR and _kp.interpolation != 'CONSTANT':
                            cut_const_ok = False
        eval_dynamic_props(CUT_ROT_FR, skip_tex=True, skip_fluid=True)
        pre_cut_ok = (not sky_root.hide_render) and cal_root.hide_render and (cam_obj.location.y < 120.0)
        eval_dynamic_props(CUT_ROT_FR + 1, skip_tex=True, skip_fluid=True)
        post_cut_ok = sky_root.hide_render and (not cal_root.hide_render) and (cam_obj.location.y > 150.0)
        eval_dynamic_props(TOTAL_FRAMES, skip_tex=True, skip_fluid=True)
        act3_veil_a = float(v_al.outputs[0].default_value)
        act3_seam_ok = (abs(act3_veil_a - 0.68) <= 0.02)

        ok_motion = (
            act1_seam_err <= 0.001
            and cut_const_ok and pre_cut_ok and post_cut_ok and act3_seam_ok
            and max_spd <= 36.0 and max_roll <= 6.0
            and rot_r_max < 21.0 and vault_x_max < 12.0
            and cat_dx_reversals == 0
        )
        print(
            f"[AUDIT_CUT_MOTION] Act1_seam={act1_seam_err:.4f}m | cut_lock={cut_const_ok and pre_cut_ok and post_cut_ok} "
            f"| max_spd={max_spd:.1f}m/s(@{max_spd_t:.2f}s, <=36) | max_roll={max_roll:.1f}d(<=6) "
            f"| rotR={rot_r_max:.2f}m(<21) vaultX={vault_x_max:.2f}m(<12) cat_rev={cat_dx_reversals} | Act3_veil={act3_veil_a:.3f} -> {'PASS' if ok_motion else 'FAIL'}",
            flush=True,
        )
        ok_v5_gates = (
            seam_jolt_ang <= 40.0
            and (not roof_dive_deck_hit) and roof_dive_zmin >= 1.75
            and rot_peak_ang <= 125.0 and rot_cum_yaw <= 210.0 and rot_min_pitch >= -15.0
        )
        print(
            f"[AUDIT_V5_GATES] seam_jolt={seam_jolt_ang:.1f}d/s(@{seam_jolt_t:.2f}s, <=40) "
            f"| dive_zmin={roof_dive_zmin:.2f}m(>=1.75) deck_hit={roof_dive_deck_hit}({roof_dive_hit_info}) "
            f"| rot_peak={rot_peak_ang:.1f}d/s(@{rot_peak_t:.2f}s, <=125) rot_yaw={rot_cum_yaw:.1f}d(<=210) "
            f"rot_min_pitch={rot_min_pitch:+.1f}d(>=-15) -> {'PASS' if ok_v5_gates else 'FAIL'}",
            flush=True,
        )
        if not (ok_motion and ok_v5_gates):
            all_ok = False

        # 2. FULL READ-WINDOW PER-FRAME 10-CLAUSE EDITORIAL-CALM LYRIC, OPSI-3A SUBTITLE & KARAOKE AUDIT
        _bb_screens = {
            "RoofL": bb_roof_left["screen"],
            "RoofR": bb_roof_right["screen"],
            "RotW":  bb_rot_W["screen"],
            "RotE":  bb_rot_E["screen"],
            "RotNW": bb_rot_NW["screen"],
            "SancR": bb_sanc_R["screen"],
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

        def _fast_bb_pts(obj_m):
            mw_m = obj_m.matrix_world
            return [mw_m @ Vector(_c) for _c in obj_m.bound_box]

        zg_ov_hits = []
        for _b in ACT2_BEATS:
            p_ent, t_hold = _b[0], _b[1]
            t_min_b, t_max_b, sty_b, ed_b, xd_b, cfg_b = _b[7], _b[8], _b[9], _b[10], _b[11], _b[12]
            lbl = p_ent["root"].name.replace("Sculpt3D_", "")
            t_all_set = t_min_b + ed_b
            full_hold = (t_max_b - xd_b) - t_all_set
            f_r0 = max(0, int(round((t_all_set - ACT2_START) * FPS)))
            f_r1 = min(TOTAL_FRAMES, int(round((t_max_b - xd_b - ACT2_START) * FPS)))
            u_lo, u_hi, v_lo, v_hi = 9.0, -9.0, 9.0, -9.0
            sub_v_lo, sub_v_hi = 9.0, -9.0
            h_hold = 0.0
            max_smear = 0.0
            max_ang = 0.0
            bb_ov_max = {}
            bb_far_note = {}
            prev_ctr = None
            prev_fwd = None
            for fr_r in range(f_r0, max(f_r0, f_r1) + 1):
                t_r = ACT2_START + fr_r / float(FPS)
                eval_dynamic_props(fr_r, skip_tex=True, skip_fluid=True)
                bpy.context.view_layer.update()
                cp_r, cl_r, _, _ = eval_act2_camera(t_r, fr_int=fr_r)
                fwd_r = (cl_r - cp_r).normalized()
                if prev_fwd is not None:
                    ang_r = math.degrees(prev_fwd.angle(fwd_r)) * float(FPS)
                    if ang_r > max_ang: max_ang = ang_r
                prev_fwd = fwd_r

                rom_pts = []
                for ce in p_ent["chars"]:
                    if (not ce["obj"].hide_render) and ce["obj"].scale.x > 0.01:
                        rom_pts.extend(_fast_bb_pts(ce["obj"]))
                sub_pts = _fast_bb_pts(p_ent["id_obj"]) if (p_ent.get("id_obj") and (not p_ent["id_obj"].hide_render)) else []
                rb = _bb2(_proj_uvz(rom_pts))
                sb = _bb2(_proj_uvz(sub_pts))
                if not rb:
                    continue
                u_lo = min(u_lo, rb[0]); u_hi = max(u_hi, rb[1])
                v_lo = min(v_lo, rb[2]); v_hi = max(v_hi, rb[3])
                if sb:
                    sub_v_lo = min(sub_v_lo, sb[2]); sub_v_hi = max(sub_v_hi, sb[3])
                if abs(t_r - t_hold) <= (0.75 / float(FPS)) or h_hold == 0.0:
                    h_hold = max(h_hold, rb[3] - rb[2])
                # Verify NO foreground Zero-G floating sheet crosses in front of active 3D lyrics!
                _lyric_zmin = min((world_to_camera_view(scene, cam_obj, _p).z for _p in rom_pts), default=99.0)
                _zg_list = roof_zero_g["sheets"] if (fr_r <= CUT_ROT_FR) else rot_info["zero_g_rot"]["sheets"]
                for _zgo, _ in _zg_list:
                    if not _zgo.hide_render:
                        _zmw = _zgo.matrix_world
                        _zuvz = _proj_uvz([_zmw @ Vector(_c) for _c in _zgo.bound_box])
                        if _zuvz and min(_p[2] for _p in _zuvz) < _lyric_zmin + 0.5:
                            _zbb = _bb2(_zuvz)
                            if _ov_area(rb, _zbb) / max(1e-6, (rb[1] - rb[0]) * (rb[3] - rb[2])) > 0.005:
                                zg_ov_hits.append(f"{lbl}@{t_r:.2f}s:{_zgo.name}")
                ctr = ((rb[0] + rb[1]) * 0.5, (rb[2] + rb[3]) * 0.5)
                sh_r = scene.render.motion_blur_shutter if scene.render.use_motion_blur else 0.0
                if prev_ctr is not None:
                    sm_r = math.hypot((ctr[0] - prev_ctr[0]) * 1920.0, (ctr[1] - prev_ctr[1]) * 1080.0) * sh_r
                    if sm_r > max_smear: max_smear = sm_r
                prev_ctr = ctr

                r_area = max(1e-6, (rb[1] - rb[0]) * (rb[3] - rb[2]))
                for bnm, bobj in _bb_screens.items():
                    if bobj and (not bobj.hide_render):
                        bverts = _world_verts(bobj)
                        if not bverts:
                            continue
                        b_ctr = sum(bverts, Vector((0.0, 0.0, 0.0))) / float(len(bverts))
                        b_dist = (b_ctr - cp_r).length
                        bbb = _bb2(_proj_uvz(bverts))
                        ov = _ov_area(rb, bbb) / r_area
                        if ov > 0.005:
                            b_w = (bbb[1] - bbb[0]) if bbb else 0.0
                            if b_dist <= 32.0 or b_w >= 0.045:
                                bb_ov_max[bnm] = max(bb_ov_max.get(bnm, 0.0), ov)
                            else:
                                bb_far_note[bnm] = (round(b_dist, 1), round(b_w * 100.0, 1))

            # Verify Opsi 3A subtitle enters early & fades out LAST + living karaoke contrast!
            fr_sub_early = max(0, int(round((t_min_b + 0.22 - ACT2_START) * FPS)))
            eval_dynamic_props(fr_sub_early, skip_tex=True, skip_fluid=True, skip_zg=True)
            sub_a_early = float(p_ent["id_val"].outputs[0].default_value) if p_ent.get("id_val") else 0.0
            fr_sub_late = min(TOTAL_FRAMES, int(round((t_max_b - xd_b * 0.50 - ACT2_START) * FPS)))
            eval_dynamic_props(fr_sub_late, skip_tex=True, skip_fluid=True, skip_zg=True)
            sub_a_late = float(p_ent["id_val"].outputs[0].default_value) if p_ent.get("id_val") else 0.0

            w0_mid = 0.5 * (p_ent["words_meta"][0][1] + p_ent["words_meta"][0][2])
            t_kar = min(t_max_b - xd_b - 0.06, max(t_all_set + 0.05, w0_mid))
            eval_dynamic_props(max(0, int(round((t_kar - ACT2_START) * FPS))), skip_tex=True, skip_fluid=True, skip_zg=True)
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

            min_hold_req = 0.44 if lbl.startswith("L09") else 0.95
            ok_u = (u_lo >= 0.06 and u_hi <= 0.94)
            ok_v = (v_lo >= 0.20 and v_hi <= 0.88)
            ok_sub = (sub_v_lo >= 0.11)
            ok_h = (h_hold >= 0.090)
            ok_sm = (max_smear <= 6.0)
            ok_ang = (max_ang <= 45.0)
            ok_bb = (len(bb_ov_max) == 0)
            ok_hold = (full_hold >= min_hold_req)
            ok_sub3a = (sub_a_early >= 0.45 and sub_a_late >= 0.60)
            ex_lbl = cfg_b.get("exit_style", "-")
            v_mid_b = 0.5 * (v_lo + v_hi)
            msg = (
                f"[{lbl:5s} read={t_all_set:5.2f}..{t_max_b-xd_b:5.2f}s hold={full_hold:.2f}s "
                f"{sty_b:12s}->{ex_lbl:14s}] "
                f"u[{u_lo:.2f},{u_hi:.2f}] v[{v_lo:.2f},{v_hi:.2f}](m={v_mid_b:.2f}) sub[{sub_v_lo:.2f},{sub_v_hi:.2f}] "
                f"H={h_hold*100:.1f}% sm={max_smear:4.1f}px ang={max_ang:4.1f}d/s "
                f"sub3A=({sub_a_early:.2f},{sub_a_late:.2f}) kar={kar_delta:.2f}"
            )
            if bb_ov_max:
                msg += " bb_ov=" + str({k: f"{v*100:.0f}%" for k, v in bb_ov_max.items()})
            if bb_far_note:
                msg += " far_bokeh=" + str(bb_far_note)
            if not (ok_u and ok_v and ok_sub and ok_h and ok_sm and ok_ang and ok_bb and ok_hold and ok_sub3a and ok_kar):
                fails = [k for k, ok in (
                    ("u", ok_u), ("v", ok_v), ("sub", ok_sub), ("H", ok_h), ("smear", ok_sm),
                    ("ang", ok_ang), ("bb", ok_bb), ("hold", ok_hold), ("sub3A", ok_sub3a), ("karaoke", ok_kar),
                ) if not ok]
                msg += f" !!FAIL:{','.join(fails)}!!"
                all_ok = False
            print(msg, flush=True)

        # Check Hero Fluid Framing (Drop at 38.30s, Splash Crown at 39.54s, Worthington Jet at 40.00s)
        for ts_f, fnm, fobj in (
            (38.30, "LiqDrop", vault_info["drop_obj"]),
            (39.54, "Crown",   vault_info["crown_obj"]),
            (40.00, "Jet",     vault_info["jet_obj"]),
        ):
            fr_f = int(round((ts_f - ACT2_START) * FPS))
            eval_dynamic_props(fr_f, skip_tex=True)
            bpy.context.view_layer.update()
            ebb = _proj_bbox_2d(fobj)
            ok_f = bool(ebb and ebb[0] > 0.05 and ebb[1] < 0.95 and ebb[2] > 0.05 and ebb[3] < 0.95)
            print(f"[FLUID_HERO t={ts_f:5.2f}s {fnm:7s}] bb={tuple(round(x, 2) for x in ebb) if ebb else None} -> {'PASS' if ok_f else 'FAIL'}", flush=True)
            if not ok_f:
                all_ok = False

        # 3. ZERO-OVERLAP, ZERO DUAL-SUBTITLE & ZERO CYCLES DISSOLVE GRAIN AUDIT (analytical pairs + dense seam/midpoint frames!)
        phrase_overlap_hits = []
        dual_sub_frames = []
        dissolve_alpha_frames = []
        def _active_phrase_union_2d(p_ent):
            if p_ent["root"].hide_render:
                return None, False, False
            pts_u = []
            has_semi_a = False
            for _ce in p_ent["chars"]:
                if (not _ce["obj"].hide_render) and _ce["obj"].scale.x > 0.01:
                    pts_u.extend(_fast_bb_pts(_ce["obj"]))
                    if _ce["bsdf"].inputs["Alpha"].default_value < 0.99:
                        has_semi_a = True
            sub_vis = False
            if p_ent.get("id_obj") and (not p_ent["id_obj"].hide_render):
                sa = p_ent["id_val"].outputs[0].default_value if p_ent.get("id_val") else 1.0
                if sa > 0.02:
                    sub_vis = True
                    pts_u.extend(_fast_bb_pts(p_ent["id_obj"]))
            return _bb2(_proj_uvz(pts_u)), sub_vis, has_semi_a

        _ov_frames = {0, TOTAL_FRAMES}
        for _bi in range(len(ACT2_BEATS)):
            _t0_bi, _t1_bi = ACT2_BEATS[_bi][7], ACT2_BEATS[_bi][8]
            if _bi + 1 < len(ACT2_BEATS) and _t1_bi > ACT2_BEATS[_bi + 1][7] + 1e-6:
                phrase_overlap_hits.append((-1, round(_t1_bi, 2), f"time_overlap_{_bi}x{_bi+1}"))
            for _te in (_t0_bi, 0.5 * (_t0_bi + _t1_bi), _t1_bi):
                _fc_e = int(round((_te - ACT2_START) * FPS))
                for _df in range(-3, 4):
                    _fk = _fc_e + _df
                    if 0 <= _fk <= TOTAL_FRAMES:
                        _ov_frames.add(_fk)
        for fr_ov in sorted(_ov_frames):
            t_ov = ACT2_START + fr_ov / float(FPS)
            eval_dynamic_props(fr_ov, skip_tex=True, skip_fluid=True, skip_zg=True)
            bpy.context.view_layer.update()
            vis_boxes = []
            vis_subs = []
            for _bo in ACT2_BEATS:
                _eo = _bo[0]
                _ub, _sv, _sa = _active_phrase_union_2d(_eo)
                _lb = _eo["root"].name.replace("Sculpt3D_", "")
                if _sa:
                    dissolve_alpha_frames.append((fr_ov, round(t_ov, 2), _lb))
                if _ub is not None:
                    vis_boxes.append((_lb, _ub))
                    if _sv:
                        vis_subs.append(_lb)
            if len(vis_subs) >= 2:
                dual_sub_frames.append((fr_ov, round(t_ov, 2), vis_subs))
            for _i1 in range(len(vis_boxes)):
                for _i2 in range(_i1 + 1, len(vis_boxes)):
                    _l1, _b1 = vis_boxes[_i1]
                    _l2, _b2 = vis_boxes[_i2]
                    if _ov_area(_b1, _b2) > 1e-6:
                        phrase_overlap_hits.append((fr_ov, round(t_ov, 2), f"{_l1}x{_l2}"))
        no_phantom_l03b2 = ("Sculpt3D_L03b2" not in bpy.data.objects)
        ok_ov = (not phrase_overlap_hits) and (not dual_sub_frames) and (not dissolve_alpha_frames) and no_phantom_l03b2
        print(
            f"[AUDIT_ZERO_OVERLAP] phrase_2d_overlap={len(phrase_overlap_hits)} {phrase_overlap_hits[:3]} | "
            f"dual_sub={len(dual_sub_frames)} | dissolve_alpha={len(dissolve_alpha_frames)} | "
            f"no_L03b2_phantom={no_phantom_l03b2} -> {'PASS' if ok_ov else 'FAIL'}",
            flush=True,
        )
        if not ok_ov:
            all_ok = False

        # 4. PHYSICAL SHADOW HYGIENE AUDIT
        typo_shadow_casters = [o.name for o in typo_col.objects if o.type == 'MESH' and o.visible_shadow]
        rot_spots = [o.data for o in bpy.data.objects if o.type == 'LIGHT' and o.name.startswith("RotundaSpot_")]
        vlt_spots = [o.data for o in bpy.data.objects if o.type == 'LIGHT' and o.name.startswith("VaultCrimsonSpot_")]
        min_rot_soft = min((ld_s.shadow_soft_size for ld_s in rot_spots), default=0.0)
        min_vlt_soft = min((ld_s.shadow_soft_size for ld_s in vlt_spots), default=0.0)
        water_sh = bool(vault_info["water_obj"].visible_shadow)
        ok_sh = (
            len(typo_shadow_casters) == 0
            and (not veil_quad.visible_shadow)
            and (not veil_quad.visible_diffuse)
            and (not veil_quad.visible_glossy)
            and min_rot_soft >= 0.60
            and min_vlt_soft >= 0.60
            and math.degrees(ld_dsun.angle) >= 9.0
            and math.degrees(ld_moon.angle) >= 8.0
            and (not water_sh)
        )
        print(
            f"[AUDIT_SHADOWS] typo_sh={len(typo_shadow_casters)} veil_sh={veil_quad.visible_shadow} "
            f"rot_soft={min_rot_soft:.2f}m vlt_soft={min_vlt_soft:.2f}m "
            f"dsun_ang={math.degrees(ld_dsun.angle):.1f}d moon_ang={math.degrees(ld_moon.angle):.1f}d "
            f"water_sh={water_sh} -> {'PASS' if ok_sh else 'FAIL'}",
            flush=True,
        )
        if not ok_sh:
            all_ok = False

        # 5. STRICT 0% 3D BVH CLIPPING & FLUID GROUNDING AUDIT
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
            for o in objs:
                eo = o.evaluated_get(_dg_clip)
                me = eo.to_mesh()
                if not me or len(me.polygons) == 0:
                    if me: eo.to_mesh_clear()
                    continue
                mw = eo.matrix_world
                vm = [bm_c.verts.new(mw @ v.co) for v in me.vertices]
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
            return bvh

        clip_hits = []
        _pairs = [
            ("BBRotWest_Root",      "CalHallSteelRibs"),
            ("BBRotEast_Root",      "CalHallSteelRibs"),
            ("BBRotNW_Root",        "CalHallSteelRibs"),
            ("BBAct2SancR_Root",    "BBSancPodium"),
            ("BBSancPodium",        "Act2ContinuousFloor"),
            ("SancWaterBasin",      "SancBasinRim"),
            ("SancWaterBed",        "SancBasinRim"),
            ("SancColonnadeGlass",  "SancColonnadeSteel"),
            ("SancColonnadeGlass",  "SancIceEdges"),
            ("SancColonnadeGlass",  "SancRoseEdges"),
        ]
        _bvh_cache = {}
        for _n1, _n2 in _pairs:
            for _nk in (_n1, _n2):
                if _nk not in _bvh_cache and bpy.data.objects.get(_nk):
                    _bvh_cache[_nk] = _bvh_of(_collect_m(bpy.data.objects.get(_nk)))
            if _n1 in _bvh_cache and _n2 in _bvh_cache:
                _ov_tri = _bvh_cache[_n1].overlap(_bvh_cache[_n2])
                if _ov_tri:
                    clip_hits.append(f"{_n1}x{_n2}({len(_ov_tri)})")

        fluid_clip_hits = []
        for _tf in (39.20, 39.22, 39.40, 39.54, 39.80, 40.00):
            update_sanctuary_fluid(vault_info, _tf, t_impact=39.20)
            bpy.context.view_layer.update()
            for _fnm, _fo in (
                ("Drop", vault_info["drop_obj"]),
                ("Crown", vault_info["crown_obj"]),
                ("Jet", vault_info["jet_obj"]),
                ("Water", vault_info["water_obj"]),
            ):
                if not _fo.hide_render:
                    _zmin_f = min(p.z for p in _world_verts(_fo))
                    if _zmin_f <= -2.194:
                        fluid_clip_hits.append(f"{_fnm}@{_tf:.2f}s(z={_zmin_f:.3f})")

        ok_clip = (not clip_hits) and (not fluid_clip_hits)
        print(
            f"[AUDIT_3D_CLIPPING] arch_prop_hits={len(clip_hits)} {clip_hits[:5]} | "
            f"fluid_ground_hits={len(fluid_clip_hits)} {fluid_clip_hits[:4]} -> {'PASS' if ok_clip else 'FAIL'}",
            flush=True,
        )
        if not ok_clip:
            all_ok = False

        # 6. SCREEN & MONOLITH PANEL ASPECT RATIO AUDIT (all 6 MV screens 16:9 + Rotunda 2:3 + Kanji 1:1)
        ar_bad = []
        for _snm, _tar, _tol in (
            ("Act2RoofTowerL_Screen", 16.0 / 9.0, 0.005),
            ("Act2RoofTowerR_Screen", 16.0 / 9.0, 0.005),
            ("BBRotWest_Screen",      16.0 / 9.0, 0.005),
            ("BBRotEast_Screen",      16.0 / 9.0, 0.005),
            ("BBRotNW_Screen",        16.0 / 9.0, 0.005),
            ("BBAct2SancR_Screen",    16.0 / 9.0, 0.005),
        ):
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
                    ar_bad.append((_snm, round(_err * 100.0, 2)))
        for _mnm, _tar_m, _tol_m in (
            ("CalHallPanelMonoliths", 2048.0 / 3072.0, 0.005),
            ("VaultKanjiMonoliths",   2048.0 / 2048.0, 0.005),
        ):
            _mo = bpy.data.objects.get(_mnm)
            if _mo and _mo.data:
                _mw = _mo.matrix_world
                _max_e = 0.0
                for _poly in _mo.data.polygons:
                    _vs = [_mw @ _mo.data.vertices[vi].co for vi in _poly.vertices]
                    if len(_vs) == 4:
                        _pw = (_vs[1] - _vs[0]).length
                        _ph = (_vs[2] - _vs[1]).length
                        _e = abs((_pw / max(1e-6, _ph)) / _tar_m - 1.0)
                        if _e > _max_e:
                            _max_e = _e
                if _max_e > _tol_m:
                    ar_bad.append((_mnm, round(_max_e * 100.0, 2)))
        ok_ar = (len(ar_bad) == 0)
        print(f"[AUDIT_SCREEN_AR] screen_ar_bad={ar_bad} -> {'PASS' if ok_ar else 'FAIL'}", flush=True)
        if not ok_ar:
            all_ok = False

        # 7. ACT II V7 ANTI-JJ, FOREGROUND ZERO-G CLEARANCE & STILLNESS AUDIT
        zg_bounds_bad = []
        for _t_zg in (25.50, 27.06, 28.90, 30.64):
            _fr_zg = int(round((_t_zg - ACT2_START) * FPS))
            eval_dynamic_props(_fr_zg, skip_tex=True, skip_fluid=True)
            bpy.context.view_layer.update()
            for _zgo, _ in rot_info["zero_g_rot"]["sheets"]:
                _zpts = _world_verts(_zgo)
                _zr = max(math.hypot(p.x, p.y - ROT_CY) for p in _zpts)
                _zz = min(p.z for p in _zpts)
                if _zr >= 20.5 or _zz <= -2.0:
                    zg_bounds_bad.append(f"{_zgo.name}@{_t_zg:.2f}s(R={_zr:.1f},Z={_zz:.2f})")
        # Verify ZERO JJ blackout strobe in Rotunda at 28.88s + calm focal lengths (no 42mm flash-zoom or Cathedral pulse!)
        eval_dynamic_props(int(round((28.88 - ACT2_START) * FPS)), skip_tex=True, skip_fluid=True)
        rot_cal_em = float(rot_info["cal_em_val"].outputs[0].default_value)
        _f_l06_kitto = eval_act2_camera(28.88)[3]
        _cat_lenses = [eval_act2_camera(t_c)[3] for t_c in (33.44, 34.40, 35.36)]
        # Verify Sanctuary L10a Stillness Slow-Drift (36.25..37.20s <= 3.5 m/s!)
        l10a_max_spd = 0.0
        _prev_s = None
        for _fr_s in range(int(round((36.25 - ACT2_START) * FPS)), int(round((37.20 - ACT2_START) * FPS)) + 1):
            _ps, _, _, _ = eval_act2_camera(ACT2_START + _fr_s / float(FPS), fr_int=_fr_s)
            if _prev_s is not None:
                l10a_max_spd = max(l10a_max_spd, (_ps - _prev_s).length * float(FPS))
            _prev_s = _ps

        ok_v7_antijj = (
            len(zg_ov_hits) == 0
            and len(zg_bounds_bad) == 0
            and abs(rot_cal_em - 0.36) < 0.01
            and 24.0 <= _f_l06_kitto <= 27.0
            and all(25.0 <= fl <= 29.0 for fl in _cat_lenses)
            and l10a_max_spd <= 3.5
        )
        print(
            f"[AUDIT_V7_ANTI_JJ] zg_lyric_ov={len(zg_ov_hits)} {zg_ov_hits[:4]} | zg_bounds_bad={len(zg_bounds_bad)} {zg_bounds_bad[:3]} "
            f"| steady_rot_em={rot_cal_em:.2f} | L06_lens={_f_l06_kitto:.1f}mm(no_JJ) "
            f"| cat_lens={[round(x, 1) for x in _cat_lenses]} | L10a_still={l10a_max_spd:.1f}m/s(<=3.5) -> {'PASS' if ok_v7_antijj else 'FAIL'}",
            flush=True,
        )
        if not ok_v7_antijj:
            all_ok = False

        print(f"=== ACT II V7 PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)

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
            fr = int(round((ts_s - ACT2_START) * FPS))
            eval_dynamic_props(fr)
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            rendered_n += 1
            print(f"ACT2_V4_HERO t={ts_s:5.2f}s -> {fname} ({time.time()-t0:.1f}s elapsed)", flush=True)
        normalize_monotonic_mtimes(HERO_DIR)
        print(f"ACT2_V4_HERO_DONE ({rendered_n}) in {time.time()-t0:.1f}s", flush=True)

    elif MODE == "seq":
        is_chunk = (FRAME_START is not None) or (FRAME_END is not None)
        if ONLY_SET is None and (not is_chunk) and (not SKIP_EXISTING):
            for fn in os.listdir(SEQ_DIR):
                if fn.endswith(".png"):
                    try: os.remove(os.path.join(SEQ_DIR, fn))
                    except OSError: pass
        step_uniform = max(1, int(round(FPS / SEQ_FPS)))
        f_lo = max(0, FRAME_START) if FRAME_START is not None else 0
        f_hi = min(TOTAL_FRAMES - 1, FRAME_END) if FRAME_END is not None else (TOTAL_FRAMES - 1)
        frames = list(range(f_lo, f_hi + 1, step_uniform))
        t0 = time.time()
        rendered_n = 0
        skipped_n = 0
        print(f"[ACT2_SEQ] Uniform {SEQ_FPS} FPS (step={step_uniform}/{FPS}f, range={f_lo}..{f_hi}), total={len(frames)} frames, out={SEQ_DIR}", flush=True)
        for idx_s, fr in enumerate(frames):
            prefix = f"{fr + 1:03d}"
            if ONLY_SET is not None and prefix not in ONLY_SET:
                continue
            ts_s = ACT2_START + fr / float(FPS)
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
                print(f"[ACT2_SEQ] rendered={rendered_n} skipped={skipped_n} total={len(frames)} ({prefix} {ts_s:.2f}s) | {el:.1f}s elapsed", flush=True)
        if not is_chunk:
            normalize_monotonic_mtimes(SEQ_DIR)
        print(f"ACT2_SEQ_DONE rendered={rendered_n} skipped={skipped_n} in {(time.time()-t0)/60:.2f}m", flush=True)
