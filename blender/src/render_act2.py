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
# ALL 15 WORLD-ANCHORED 3D SCULPTED LYRIC PHRASES (L04a..L10b)
# Exact timestamps synced directly to data/lyrics.json & audio/audio_v3.wav
# (Phantom p_L03b_2_seam removed: Act I V19 already clears L03b2 cleanly at 22.14s!)
# ---------------------------------------------------------------------------
p_L04a = build_sculpted_3d_phrase(
    "L04a", typo_col,
    words_data=[
        {"text": "Sonna", "start": 21.92, "end": 22.66},
        {"text": "kao",   "start": 22.66, "end": 23.16},
        {"text": "ga",    "start": 23.16, "end": 23.44},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Wajah yang", font_id=FONT_SF_HEAVY,
    size=0.86, id_size=0.490, extrude=0.132, bevel=0.0,
    front_lit=(0.012, 0.056, 0.175, 1.0), front_dim=(0.018, 0.044, 0.125, 1.0),
    side_metal_col=(0.98, 0.90, 0.94, 1.0), side_rough=0.22, side_metallic=0.88,
    tracking=1.05, id_dark=True, lit_emit_cap=0.03,
    center_sub_to_bbox=True, cast_world_shadow=False
)
for _ce4 in p_L04a["chars"]:
    _ce4["bsdf"].inputs["Coat Roughness"].default_value = 0.24
if "SideMetal_L04a" in bpy.data.materials:
    bpy.data.materials["SideMetal_L04a"].node_tree.nodes["Principled BSDF"].inputs["Coat Roughness"].default_value = 0.24

p_L04b = build_sculpted_3d_phrase(
    "L04b", typo_col,
    words_data=[
        {"text": "kirai", "start": 23.44, "end": 24.18},
        {"text": "da",    "start": 24.18, "end": 24.48},
    ],
    font_obj=FONT_CORMORANT_B, id_text="kubenci seperti itu", font_id=FONT_SF_HEAVY,
    size=1.06, id_size=0.560, extrude=0.138, bevel=0.0,
    front_lit=(0.86, 0.006, 0.024, 1.0), front_dim=(0.48, 0.004, 0.018, 1.0),
    side_metal_col=(0.34, 0.040, 0.085, 1.0), side_rough=0.22, side_metallic=0.84,
    tracking=1.06, id_dark=False, lit_emit_cap=0.45, italic_shear=0.20,
    center_sub_to_bbox=True, cast_world_shadow=False
)
if "SideMetal_L04b" in bpy.data.materials:
    bpy.data.materials["SideMetal_L04b"].node_tree.nodes["Principled BSDF"].inputs["Coat Roughness"].default_value = 0.22

p_L05a = build_sculpted_3d_phrase(
    "L05a", typo_col,
    words_data=[
        {"text": "Shinjite", "start": 25.44, "end": 26.22},
        {"text": "itai",     "start": 26.22, "end": 26.40},
        {"text": "kedo",     "start": 26.40, "end": 26.66},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Ingin kupercaya", font_id=FONT_SF_HEAVY,
    size=0.76, id_size=0.500, extrude=0.128, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.86, 0.90, 0.98, 1.0),
    side_metal_col=(0.045, 0.125, 0.340, 1.0), side_rough=0.15, side_metallic=0.92,
    tracking=1.02, word_space=0.64, lit_emit_cap=1.35,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L05b = build_sculpted_3d_phrase(
    "L05b", typo_col,
    words_data=[
        {"text": "shinjirenai", "start": 26.66, "end": 27.24},
        {"text": "koto",        "start": 27.24, "end": 27.52},
    ],
    font_obj=FONT_GOTHIC_BK, id_text="namun tak bisa", font_id=FONT_SF_HEAVY,
    size=0.76, id_size=0.550, extrude=0.130, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.88, 0.92, 0.99, 1.0),
    side_metal_col=(0.055, 0.130, 0.340, 1.0), side_rough=0.14, side_metallic=0.92,
    chrome_front=True, tracking=1.02, word_space=0.64,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L06a = build_sculpted_3d_phrase(
    "L06a", typo_col,
    words_data=[
        {"text": "Sonna no",     "start": 27.52, "end": 28.06},
        {"text": "dou shitatte", "start": 28.06, "end": 28.74},
    ],
    font_obj=FONT_JAKARTA_EB, id_text="Hal semacam itu", font_id=FONT_SF_HEAVY,
    size=0.82, id_size=0.520, extrude=0.124, bevel=0.0,
    front_lit=(1.0, 0.98, 0.99, 1.0), front_dim=(0.88, 0.88, 0.96, 1.0),
    side_metal_col=(0.24, 0.045, 0.165, 1.0), side_rough=0.15, side_metallic=0.90,
    tracking=1.01, word_space=0.60, lit_emit_cap=1.35,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L06b = build_sculpted_3d_phrase(
    "L06b", typo_col,
    words_data=[{"text": "kitto", "start": 28.74, "end": 29.16}],
    font_obj=FONT_CORMORANT_B, id_text="pastilah...", font_id=FONT_SF_HEAVY,
    size=1.06, id_size=0.520, extrude=0.138, bevel=0.0,
    front_lit=(1.00, 0.08, 0.20, 1.0), front_dim=(0.62, 0.032, 0.095, 1.0),
    side_metal_col=(0.14, 0.012, 0.036, 1.0), side_rough=0.24, side_metallic=0.86,
    tracking=1.07, lit_emit_cap=1.48, italic_shear=0.18,
    center_sub_to_bbox=True, cast_world_shadow=False
)
for _ce6b in p_L06b["chars"]:
    _ce6b["bsdf"].inputs["Coat Roughness"].default_value = 0.26
if "SideMetal_L06b" in bpy.data.materials:
    bpy.data.materials["SideMetal_L06b"].node_tree.nodes["Principled BSDF"].inputs["Coat Roughness"].default_value = 0.26

p_L07a = build_sculpted_3d_phrase(
    "L07a", typo_col,
    words_data=[
        {"text": "Korekara", "start": 29.16, "end": 29.88},
        {"text": "datte",    "start": 29.88, "end": 30.28},
    ],
    font_obj=FONT_GOTHIC_BK, id_text="Ke depannya pun", font_id=FONT_SF_HEAVY,
    size=0.80, id_size=0.530, extrude=0.128, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.86, 0.91, 0.99, 1.0),
    side_metal_col=(0.048, 0.130, 0.340, 1.0), side_rough=0.15, side_metallic=0.92,
    tracking=1.02, word_space=0.64, lit_emit_cap=1.35,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L07b = build_sculpted_3d_phrase(
    "L07b", typo_col,
    words_data=[
        {"text": "ikutsu mo", "start": 30.28, "end": 30.74},
        {"text": "atte",      "start": 30.74, "end": 31.04},
    ],
    font_obj=FONT_MINCHO_EB, id_text="akan ada begitu banyak", font_id=FONT_SF_HEAVY,
    size=0.80, id_size=0.520, extrude=0.128, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.88, 0.90, 0.98, 1.0),
    side_metal_col=(0.22, 0.055, 0.24, 1.0), side_rough=0.14, side_metallic=0.92,
    chrome_front=True, curve_radius=7.6, tracking=1.02, word_space=0.64,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L08a = build_sculpted_3d_phrase(
    "L08a", typo_col,
    words_data=[
        {"text": "Sono tanbi", "start": 31.04, "end": 31.64},
        {"text": "okotte",     "start": 31.64, "end": 32.10},
    ],
    font_obj=FONT_JAKARTA_EB, id_text="Setiap kali itu marah", font_id=FONT_SF_HEAVY,
    size=0.84, id_size=0.520, extrude=0.126, bevel=0.0,
    front_lit=(0.94, 0.018, 0.055, 1.0), front_dim=(0.54, 0.010, 0.032, 1.0),
    side_metal_col=(0.44, 0.050, 0.115, 1.0), side_rough=0.22, side_metallic=0.86,
    tracking=1.01, word_space=0.62, lit_emit_cap=0.92,
    center_sub_to_bbox=True, cast_world_shadow=False
)
for _ce8a in p_L08a["chars"]:
    _ce8a["bsdf"].inputs["Coat Roughness"].default_value = 0.24

p_L08b = build_sculpted_3d_phrase(
    "L08b", typo_col,
    words_data=[
        {"text": "naite",  "start": 32.10, "end": 32.44},
        {"text": "iku no", "start": 32.44, "end": 32.88},
    ],
    font_obj=FONT_CORMORANT_B, id_text="lalu menangis", font_id=FONT_SF_HEAVY,
    size=0.94, id_size=0.560, extrude=0.132, bevel=0.0,
    front_lit=(0.96, 0.98, 1.0, 1.0), front_dim=(0.82, 0.88, 0.98, 1.0),
    side_metal_col=(0.045, 0.120, 0.340, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.04, word_space=0.68, lit_emit_cap=1.35, italic_shear=0.18,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L09a = build_sculpted_3d_phrase(
    "L09a", typo_col,
    words_data=[
        {"text": "Soredemo", "start": 33.02, "end": 33.48},
        {"text": "kitto",    "start": 33.48, "end": 33.94},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Meski begitu pasti", font_id=FONT_SF_HEAVY,
    size=0.82, id_size=0.500, extrude=0.132, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.88, 0.88, 0.96, 1.0),
    side_metal_col=(0.30, 0.045, 0.145, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.03, word_space=0.68, lit_emit_cap=1.35,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L09b = build_sculpted_3d_phrase(
    "L09b", typo_col,
    words_data=[
        {"text": "itsuka wa", "start": 33.94, "end": 34.42},
        {"text": "kitto,",    "start": 34.42, "end": 34.86},
    ],
    font_obj=FONT_GOTHIC_BK, id_text="suatu hari nanti", font_id=FONT_SF_HEAVY,
    size=0.88, id_size=0.580, extrude=0.134, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.88, 0.92, 0.99, 1.0),
    side_metal_col=(0.36, 0.050, 0.165, 1.0), side_rough=0.13, side_metallic=0.92,
    chrome_front=True, tracking=1.02, word_space=0.68,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L09c = build_sculpted_3d_phrase(
    "L09c", typo_col,
    words_data=[
        {"text": "bokura wa", "start": 34.86, "end": 35.36},
        {"text": "kitto",     "start": 35.36, "end": 35.86},
    ],
    font_obj=FONT_JAKARTA_EB, id_text="kita berdua pasti", font_id=FONT_SF_HEAVY,
    size=0.96, id_size=0.560, extrude=0.130, bevel=0.0,
    front_lit=(1.0, 0.98, 1.0, 1.0), front_dim=(0.86, 0.90, 0.98, 1.0),
    side_metal_col=(0.14, 0.10, 0.36, 1.0), side_rough=0.14, side_metallic=0.92,
    tracking=1.02, word_space=0.68, lit_emit_cap=1.35,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L10a = build_sculpted_3d_phrase(
    "L10a", typo_col,
    words_data=[
        {"text": "Wakariaeru", "start": 35.86, "end": 37.18},
        {"text": "sa,",        "start": 37.18, "end": 37.46},
    ],
    font_obj=FONT_MINCHO_EB, id_text="Akan saling mengerti,", font_id=FONT_SF_HEAVY,
    size=0.84, id_size=0.540, extrude=0.132, bevel=0.0,
    front_lit=(1.0, 0.99, 1.0, 1.0), front_dim=(0.88, 0.92, 0.99, 1.0),
    side_metal_col=(0.12, 0.24, 0.48, 1.0), side_rough=0.12, side_metallic=0.94,
    curve_radius=8.4, tracking=1.02, word_space=0.66, lit_emit_cap=1.35,
    center_sub_to_bbox=True, cast_world_shadow=False
)

p_L10b = build_sculpted_3d_phrase(
    "L10b", typo_col,
    words_data=[
        {"text": "shinjiteru", "start": 37.46, "end": 38.92},
        {"text": "yo",         "start": 38.92, "end": 39.84},
    ],
    font_obj=FONT_CORMORANT_B, id_text="aku percaya itu", font_id=FONT_SF_HEAVY,
    size=0.72, id_size=0.450, extrude=0.132, bevel=0.0,
    front_lit=(1.0, 0.98, 0.99, 1.0), front_dim=(0.90, 0.88, 0.96, 1.0),
    side_metal_col=(0.48, 0.14, 0.30, 1.0), side_rough=0.12, side_metallic=0.94,
    tracking=1.04, word_space=0.68, lit_emit_cap=1.30, italic_shear=0.18,
    center_sub_to_bbox=True, cast_world_shadow=False
)

# Act II V5: Crisp editorial contrast on Rotunda 3D subtitles (L05a..L07b only; 0% change to world.py or locked 31.50..40.20s!)
for _sub_nm in ("L05a", "L05b", "L06a", "L06b", "L07a", "L07b"):
    _ms_fg = bpy.data.materials.get(f"IDMat_{_sub_nm}_Fg")
    if _ms_fg and _ms_fg.use_nodes:
        _bs_fg = _ms_fg.node_tree.nodes.get("Principled BSDF")
        if _bs_fg:
            _bs_fg.inputs["Emission Strength"].default_value = 1.22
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
# ACT II V6: EDITORIAL DYNAMICS, ZERO-GRAVITY MOTIF, SCALE CONTRAST & CRESCENDO
#   Z_ROOF (fr <= CUT_ROT_FR, 22.20..25.10s):
#     1. 22.20-23.24s : Zero-jolt smooth sky-to-horizon glide matching locked Act I V19 tangent (L04a)
#     2. 23.24-25.10s : Restrained Vertigo Dolly-Zoom (25->36mm) on L04b + anti-gravity petals/sheets -> crisp beat-cut @ 25.10s!
#   Z_ROT_SANC (fr > CUT_ROT_FR, 25.12..40.20s):
#     3. 25.12-26.46s : Arc 1 WIDE Low-Angle Grand Establish (21->23mm, Z=-0.55..1.60m) + Zero-G Calendar Sheets (L05a)
#     4. 26.46-27.34s : Arc 1 TIGHT Asymmetric Split (33mm) framing BBRotWest LEFT + L05b RIGHT
#     5. 27.34-28.50s : Arc 1 Editorial Graphic Hero Close (-4.8 deg bank, larger poster scale) (L06a)
#     6. 28.50-29.04s : Arc 2 Physical 3D Lighting Flip (obsidian vs crimson) + Dramatic Dolly-Zoom (25->42mm) on "kitto" (L06b)
#     7. 29.04-30.08s : Arc 2 Medium-Wide East Glide onto BBRotEast (L07a LEFT with safe "K" margin, BBRotEast RIGHT)
#     8. 30.08-30.88s : Arc 2 High Elevated Arch Float (22.5mm, Z=4.35->3.95m, gentle -9 deg gaze) (L07b)
#     9. 31.26-32.82s : Bay 14 BBRotNW (L08a) -> Portal Slide Reveal into Crimson Kanji Cathedral (L08b)
#    10. 33.16-35.70s : 3-Step Anaphora Crescendo + Sequential Architectural Light Wave + Soft Focal Beat-Breath:
#                       L09a 48mm Telephoto (33.48s) -> L09b Monumental Low-Angle Hero Z=-1.25m (34.42s) -> L09c Surging Ascent (35.36s)
#    11. 36.06-37.28s : Cobalt Sanctuary Breathing Stillness Slow-Drift (<=2.5 m/s) + Rising Zero-G Bokeh Motes (L10a)
#    12. 37.68-40.20s : Converging Intimate Orbit around Ruby Drop (L10b) -> Sculptural Macro Push-In on Splash Crown & Worthington Pearl!
# ---------------------------------------------------------------------------
CUT_ROT_FR = int(round((25.10 - ACT2_START) * FPS))
T_CUT_ROT  = ACT2_START + CUT_ROT_FR / float(FPS)
T_POST_ROT = ACT2_START + (CUT_ROT_FR + 1) / float(FPS)

Z_ROOF_POS = [
    # Exact locked Act I V19 pre-seam ghost anchor (21.56s) -> 0.0000m 22.20s handoff -> zero-jolt smooth glide!
    (21.56, ( 2.66, 100.15,  2.82), 'flow'),
    (22.20, ( 2.35,  99.40,  2.86), 'smooth'),
    (22.84, ( 1.40,  99.90,  2.94), 'flow'),     # L04a silky sky-to-horizon glide (zero 22.23s jolt, smear<=5px!)
    (23.24, ( 0.15, 100.60,  3.02), 'flow'),
    (23.56, (-2.25, 103.90,  3.04), 'flow'),     # L04b Restrained Vertigo Dolly-Zoom pull-back (-2.3m as lens zooms 25->36mm!)
    (24.50, (-1.60, 101.60,  2.94), 'flow'),     # L04b clears -> elevated forward glide over parapet (<=24m/s!)
    (25.10, (-0.20, 113.20,  2.15), 'flow'),     # Strictly Z >= 2.15m (> fence 1.55m, > DawnDeck -0.85m!)
]
Z_ROOF_LOOK = [
    (21.56, ( 3.68, 109.15,  7.18), 'flow'),
    (22.20, ( 3.60, 109.20,  7.55), 'smooth'),
    (22.84, ( 2.15, 111.50,  6.85), 'flow'),
    (23.24, ( 0.90, 113.50,  6.05), 'flow'),
    (23.56, ( 3.90, 117.20,  3.85), 'flow'),
    (24.50, ( 4.40, 117.60,  3.70), 'flow'),
    (25.10, ( 0.00, 134.00,  1.40), 'flow'),
]
Z_ROOF_ROLL = [
    (22.20, 0.0, 'flow'),
    (25.10, 0.0, 'flow'),
]
Z_ROOF_LENS = [
    (22.20, 28.0, 'am_out'),      # Exact 28.0mm Act I seam
    (23.24, 28.0, 'am_drift'),    # Silky S-curve handoff from L04a into L04b (zero sudden jerk!)
    (23.56, 25.0, 'am_vertigo'),  # Calibrated editorial Bezier (0.45,0,0.25,1) log-space vertigo pull 25->36mm!
    (24.50, 36.0, 'am_in'),       # Expo-In (0.70,0,0.84,0) magnetic optical pull accelerating INTO 25.10s drum snap cut!
    (25.10, 24.0, 'am_out'),
]

Z_ROT_POS = [
    # 3. Arc 1 WIDE Low-Angle Grand Pedestal Rise in Southern Calendar Rotunda (L05a)
    (25.12, (-2.50, 154.50, -0.55), 'arrive'),
    (25.56, (-3.20, 155.80,  0.75), 'flow'),
    (26.46, (-3.80, 157.00,  1.60), 'flow'),
    # 4. Arc 1 TIGHT 33mm Asymmetric Split onto West Bay 11 BBRotWest (L05b RIGHT, BBRotWest LEFT)
    (26.74, (-4.80, 157.20,  2.35), 'flow'),
    (27.34, (-4.80, 158.00,  2.40), 'flow'),
    # 5. Arc 1 Editorial Graphic Hero Close across Rotunda with Soft -4.8 deg Bank (L06a)
    (27.68, (-1.60, 159.00,  2.65), 'flow'),
    (28.50, (-0.40, 159.20,  2.80), 'flow'),
    # 6. Arc 2 Physical 3D Lighting Flip + Dramatic Dolly-Zoom (25->42mm) on coral-crimson "kitto" (L06b)
    (28.74, ( 1.60, 159.20,  2.55), 'flow'),
    (29.04, ( 0.20, 156.60,  2.55), 'flow'),
    # 7. Arc 2 Medium-Wide East Glide onto East Bay 3 BBRotEast (L07a LEFT, BBRotEast RIGHT)
    (29.34, ( 2.60, 159.40,  2.65), 'flow'),
    (30.08, ( 3.00, 161.20,  2.75), 'flow'),
    # 8. Arc 2 High Elevated Arch Float (Z=4.35->3.95m, gentle -9 deg gaze, ZERO -42 deg floor plunge!) (L07b)
    (30.38, ( 2.40, 165.80,  4.35), 'flow'),
    (30.88, ( 1.60, 169.00,  3.95), 'flow'),
    (31.06, ( 0.85, 171.80,  3.05), 'flow'),
    # 9. Bay 14 BBRotNW (L08a) -> Portal Slide Reveal into Kanji Cathedral (L08b)
    (31.26, ( 0.90, 173.40,  2.55), 'flow'),
    (31.92, ( 0.50, 174.50,  2.50), 'flow'),
    (32.20, ( 0.80, 182.80,  2.15), 'flow'),
    (32.82, ( 0.00, 189.20,  2.00), 'flow'),
    # 10. 3-Step Kanji Cathedral Crescendo (L09a 48mm Tele -> L09b Monumental Low-Angle Z=-1.25m -> L09c Surging Ascent!)
    (33.14, (-1.60, 197.80,  2.05), 'flow'),
    (33.78, ( 1.20, 207.20,  1.90), 'flow'),
    (34.12, ( 1.40, 215.50, -1.25), 'flow'),
    (34.70, ( 0.30, 222.80, -1.15), 'flow'),
    (35.06, (-1.20, 234.00,  0.85), 'flow'),
    (35.70, (-2.60, 243.50,  1.80), 'flow'),
    # 11. Cobalt Sanctuary Breathing Stillness Slow-Drift (<=2.5 m/s!) (L10a LEFT + BBAct2SancR RIGHT)
    (36.06, (-4.40, 254.20,  1.82), 'flow'),
    (37.28, (-4.80, 257.00,  1.76), 'flow'),
    # 12. Converging Intimate Orbit around Ruby Drop (L10b) -> Sculptural Macro Push-In on Splash Crown & Worthington Pearl!
    (37.68, (-7.00, 268.20,  1.62), 'flow'),
    (38.30, (-7.70, 271.30,  1.54), 'flow'),
    (38.92, (-7.85, 273.60,  1.44), 'flow'),
    (39.24, (-4.80, 280.10,  0.05), 'flow'),
    (39.54, (-0.20, 280.40, -0.55), 'flow'),
    (39.88, ( 3.90, 278.60, -0.72), 'flow'),
    (40.20, ( 5.85, 275.30, -0.82), 'flow'),
]

Z_ROT_LOOK = [
    # 3. L05a looking up WNW across towering Bays 12-13 Calendar Monoliths & floating Zero-G sheets
    (25.12, (-14.00, 174.50,  5.45), 'arrive'),
    (25.56, (-15.20, 174.20,  4.95), 'flow'),
    (26.46, (-16.50, 173.80,  4.45), 'flow'),
    # 4. L05b West Bay 11 BBRotWest LEFT + L05b RIGHT (33mm tight framing!)
    (26.74, (-19.40, 173.20,  2.55), 'flow'),
    (27.34, (-19.00, 173.80,  2.55), 'flow'),
    # 5. L06a Editorial Graphic Sweep across North Portal & Towering Monoliths (soft -4.8 deg bank)
    (27.68, ( -5.20, 181.00,  4.25), 'flow'),
    (28.50, ( -0.40, 181.00,  4.15), 'flow'),
    # 6. L06b Bay 1-2 Calendar Monoliths locked for Dramatic Dolly-Zoom (25->42mm) + Physical Lighting Flip!
    (28.74, ( 10.20, 180.50,  2.75), 'flow'),
    (29.04, ( 10.20, 180.50,  2.75), 'flow'),
    # 7. L07a East Bay 3 BBRotEast RIGHT + L07a LEFT (safe "K" left margin!)
    (29.34, ( 16.40, 181.20,  2.65), 'flow'),
    (30.08, ( 16.80, 182.20,  2.68), 'flow'),
    # 8. L07b Elevated Arch Float gazing gently across glowing compass floor & Rotunda arches
    (30.38, (  5.50, 185.00,  1.35), 'flow'),
    (30.88, (  2.00, 187.50,  1.65), 'flow'),
    (31.06, ( -2.60, 188.00,  2.50), 'flow'),
    # 9. Bay 14 BBRotNW LEFT + L08a RIGHT -> Portal Reveal (L08b)
    (31.26, (-3.60, 188.20,  2.65), 'flow'),
    (31.92, (-3.20, 188.40,  2.65), 'silk'),
    (32.20, ( 0.00, 210.00,  2.65), 'flow'),
    (32.82, ( 0.00, 215.00,  2.65), 'silk'),
    # 10. Kanji Cathedral 3-Step Crescendo (L09a 48mm -> L09b bold low-angle look UP +12d -> L09c surging ascent!)
    (33.16, ( 0.20, 232.00,  2.30), 'flow'),
    (33.78, (-0.30, 236.00,  2.25), 'silk'),
    (34.12, (-0.30, 245.00,  4.45), 'flow'),
    (34.70, (-0.10, 251.00,  4.55), 'silk'),
    (35.06, (-2.00, 266.00,  2.85), 'flow'),
    (35.70, (-1.20, 269.00,  2.85), 'silk'),
    # 11. Sanctuary Breathing Stillness (L10a LEFT + BBAct2SancR RIGHT)
    (36.06, ( 3.40, 269.80,  2.75), 'flow'),
    (37.28, ( 3.20, 271.20,  2.65), 'flow'),
    # 12. Hero Ruby Liquid Orbit -> Sculptural Macro Push-In on Splash Crown & Worthington Pearl!
    (37.68, ( 0.00, 276.20,  1.32), 'flow'),
    (38.30, ( 0.00, 276.40,  1.30), 'flow'),
    (38.92, ( 0.00, 276.60,  1.25), 'silk'),
    (39.24, ( 0.00, 274.00, -1.25), 'silk'),
    (39.54, ( 0.00, 274.00, -1.46), 'flow'),
    (39.88, ( 0.00, 274.00, -1.36), 'flow'),
    (40.20, ( 0.00, 274.00, -1.56), 'flow'),
]

Z_ROT_ROLL = [
    (25.12,  0.0, 'flow'),
    (27.34,  0.0, 'silk'),
    (27.68, -4.8, 'flow'),   # Gentle -4.8 deg directional banking on graphic close L06a
    (28.50, -4.8, 'silk'),
    (28.74,  0.0, 'flow'),   # Crisp 0.0 deg level for Dramatic Dolly-Zoom & Cathedral entry
    (34.70,  0.0, 'silk'),
    (35.06, +3.2, 'flow'),   # Subtle +3.2 deg ascending counter-bank on L09c surging out of Cathedral!
    (35.70, +3.2, 'silk'),
    (36.06,  0.0, 'flow'),   # Clean 0.0 deg level for Sanctuary stillness L10a -> Macro Splash -> Act III!
    (40.20,  0.0, 'flow'),
]

Z_ROT_LENS = [
    (25.12, 21.0, 'am_out'),    # Post-cut Out-Expo silky landing into Wide 21->23mm Cathedral Establish (L05a)
    (26.46, 23.0, 'am_inout'),  # Expo In-Out optical scale jump into Tight 33mm Asymmetric Split (L05b)
    (26.74, 33.0, 'am_out'),
    (27.34, 33.0, 'am_inout'),  # Expo In-Out pull back into Editorial Graphic Close (L06a)
    (27.68, 26.5, 'am_out'),
    (28.50, 26.5, 'am_in'),     # Expo-In anticipation pull-back right INTO 28.74s "kitto" lighting-flip!
    # Dramatic Dolly-Zoom (calibrated Out-Expo (0.22,1,0.36,1) log-space 25->42mm) on "kitto" impact!
    (28.74, 25.0, 'am_kitto'),
    (29.04, 42.0, 'am_inout'),  # Expo In-Out release back to East Bay 3 Glide (L07a)
    (29.34, 25.0, 'am_out'),
    (30.08, 25.0, 'am_inout'),  # Expo In-Out widen into High Elevated Arch Float (L07b)
    (30.38, 22.5, 'am_out'),
    (30.88, 22.5, 'am_inout'),  # Expo In-Out transition to Bay 14 (L08a)
    (31.26, 23.5, 'am_out'),
    (31.92, 23.5, 'am_in'),     # Expo-In Zoom-Through surge piercing Kanji Cathedral Portal (Y=194m -> L08b)!
    (32.20, 26.5, 'am_out'),
    (32.82, 26.5, 'am_inout'),  # Expo In-Out log-space telephoto surge (26.5->48mm) into L09a!
    (33.16, 48.0, 'am_out'),
    (33.78, 48.0, 'am_inout'),  # Expo In-Out log-space wide reveal (48->23.5mm) into Low-Angle Hero L09b!
    (34.12, 23.5, 'am_out'),
    (34.70, 23.5, 'am_inout'),
    (35.06, 23.5, 'am_out'),
    (35.70, 23.5, 'am_inout'),
    # Sanctuary Stillness Slow-Drift (23.5mm) -> Converging Orbit (27->30mm)
    (36.06, 23.5, 'am_out'),
    (37.28, 23.5, 'am_inout'),  # Expo In-Out smooth glide into Ruby Drop Orbit (L10b)
    (37.68, 27.0, 'am_drift'),  # Continuous editorial optical drift (27->30mm) during L10b
    (38.92, 30.0, 'am_in'),     # Expo-In gravitational suction INTO 39.20s liquid splash impact!
    (39.24, 34.0, 'am_out'),    # Out-Expo macro surge straight out of Splash Crown impact (34->42mm)!
    (39.54, 42.0, 'am_out'),    # Velvety Out-Expo crest onto Worthington Jet & Pearl (42->44mm)
    (39.88, 44.0, 'am_inout'),  # Silky Expo In-Out settle (44->40mm) into Act III dissolve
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
    "am_inout":   (0.83, 0.00, 0.17, 1.00),  # Alight Motion Expo/Quint In-Out (inter-shot optical transitions)
    "am_out":     (0.16, 1.00, 0.30, 1.00),  # Alight Motion Out-Expo/Quint (silky post-cut / impact landing)
    "am_in":      (0.70, 0.00, 0.84, 0.00),  # Alight Motion Expo-In (magnetic acceleration into beat/climax)
    "am_vertigo": (0.45, 0.00, 0.25, 1.00),  # Calibrated editorial Dolly-Zoom Bezier (smooth L04b entry, low smear)
    "am_kitto":   (0.22, 1.00, 0.36, 1.00),  # Calibrated punchy Out-Expo for L06b "kitto" (editorial, non-JJ)
    "am_drift":   (0.37, 0.00, 0.63, 1.00),  # Smooth editorial S-drift for continuous optical breathing
}

def eval_log_lens_spline(keys, t):
    """
    Optical Log-Space Focal Length Evaluator: f(t) = f0 * (f1 / f0) ** u_am
    Ensures constant perceived magnification velocity in log-focal space using Alight Motion Cubic-Bezier graphs.
    """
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
        # Act II V6.1: Asymmetric Alight Motion Optical Beat-Pulse in Log-Space (ZERO robotic symmetric Gaussian!)
        # Expo-In (0.70,0,0.84,0) pull (-0.12s -> 0.00s) -> Out-Expo (0.16,1,0.30,1) velvety landing (0.00s -> +0.34s)
        for _tb, _ratio in ((33.48, 1.055), (34.42, 1.085), (35.36, 1.090)):
            _dt_b = t_sec - _tb
            if -0.12 <= _dt_b < 0.0:
                _u_p = am_cubic_bezier(0.70, 0.0, 0.84, 0.0, (_dt_b + 0.12) / 0.12)
                lens *= (_ratio ** _u_p)
            elif 0.0 <= _dt_b <= 0.34:
                _u_r = 1.0 - am_cubic_bezier(0.16, 1.0, 0.30, 1.0, _dt_b / 0.34)
                lens *= (_ratio ** _u_r)
    return pos, look, roll, lens

# Helper: place world-anchored 3D phrase precisely in camera-frame coordinates at its hold timestamp!
# Once placed, it stays 100% STATIC in 3D world space (ZERO HUD lock!) while camera glides/orbits/zooms past it!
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

# ACT II V4 ON-BEAT VOCAL-SYNCED ZERO-OVERLAP RELAY + 5-FAMILY KINETIC TYPOGRAPHY (v16_mode=True)
# Strict relay: t_max[N] <= t_min[N+1] (0.00s overlap across all 14 pairs!), Alpha=1.0 (0 Cycles dissolve grain!)
# (phrase, t_hold, dist_m, off_r, off_u, eyaw, epitch, t_min, t_max, style, ent_dur, exit_dur, v16_cfg)
ACT2_BEATS = [
    (p_L04a, 22.84,  8.40,  0.10,  0.22,  -4.0, -2.0, 22.22, 23.36, 'horizon_rise',   0.24, 0.14,
     {"v16_mode": True, "exit_style": "wind_right",     "sub_style": "rise_soft",    "word_sync": False, "word_ent_dur": None, "hold_drift": "float_up",      "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L04b, 24.05,  9.25, -1.65,  0.08,   6.0, -2.0, 23.36, 24.68, 'beat_snap',      0.24, 0.18,
     {"v16_mode": True, "exit_style": "drop_away",      "sub_style": "word2_sync",   "word_sync": True,  "word_ent_dur": 0.16, "hold_drift": "still_poise",   "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L05a, 26.02,  5.95,  0.18,  0.52,   4.0, -2.0, 25.36, 26.58, 'mech_flip',      0.24, 0.14,
     {"v16_mode": True, "exit_style": "top_flip",       "sub_style": "scale_center", "word_sync": False, "word_ent_dur": None, "hold_drift": "float_up",      "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L05b, 27.06,  9.45,  1.05,  0.12,  -8.0, -2.0, 26.58, 27.46, 'corridor_push',  0.22, 0.14,
     {"v16_mode": True, "exit_style": "sweep_left",     "sub_style": "slide_left",   "word_sync": False, "word_ent_dur": None, "hold_drift": "drift_left",    "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L06a, 28.10,  5.95,  0.72,  0.18,   4.0, -2.0, 27.46, 28.64, 'lateral_whip',   0.22, 0.14,
     {"v16_mode": True, "exit_style": "reverse_flip",   "sub_style": "word2_sync",   "word_sync": True,  "word_ent_dur": 0.18, "hold_drift": "drift_right",   "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L06b, 28.90,  8.40,  0.00,  0.10,  -3.0, -2.0, 28.64, 29.12, 'gravity_drop',   0.16, 0.11,
     {"v16_mode": True, "exit_style": "curtain_split",  "sub_style": "drop_soft",    "word_sync": False, "word_ent_dur": None, "hold_drift": "still_poise",   "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L07a, 29.74,  6.55, -1.18,  0.10,   8.0, -2.0, 29.12, 30.22, 'lateral_whip_r', 0.22, 0.14,
     {"v16_mode": True, "exit_style": "depth_recede",   "sub_style": "slide_right",  "word_sync": True,  "word_ent_dur": 0.16, "hold_drift": "drift_left",    "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L07b, 30.64,  5.30, -0.32,  0.16,  -4.0, -2.0, 30.22, 30.98, 'arch_fan',       0.22, 0.14,
     {"v16_mode": True, "exit_style": "arch_dissolve",  "sub_style": "scale_center", "word_sync": False, "word_ent_dur": None, "hold_drift": "arch_open",     "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L08a, 31.78,  5.50,  0.75,  0.10, -10.0, -2.0, 30.98, 32.04, 'mech_track',     0.22, 0.14,
     {"v16_mode": True, "exit_style": "sweep_right_up", "sub_style": "word2_sync",   "word_sync": True,  "word_ent_dur": 0.16, "hold_drift": "track_breathe", "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L08b, 32.66,  7.60,  0.00,  0.12,   0.0, -2.0, 32.04, 32.94, 'orbital_arc',    0.22, 0.14,
     {"v16_mode": True, "exit_style": "wind_right",     "sub_style": "slide_left",   "word_sync": True,  "word_ent_dur": 0.16, "hold_drift": "drift_right",   "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L09a, 33.62, 13.00, -0.58,  0.18,   0.0, -2.0, 32.94, 33.88, 'mech_flip',      0.22, 0.14,
     {"v16_mode": True, "exit_style": "curtain_split",  "sub_style": "scale_center", "word_sync": True,  "word_ent_dur": 0.16, "hold_drift": "still_poise",   "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L09b, 34.55,  7.15,  0.00,  0.20,   4.0, -2.0, 33.88, 34.80, 'horizon_rise',   0.22, 0.14,
     {"v16_mode": True, "exit_style": "sky_unfurl",     "sub_style": "word2_sync",   "word_sync": True,  "word_ent_dur": 0.16, "hold_drift": "float_up",      "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L09c, 35.56,  6.20, -0.74,  0.14,  -4.0, -2.0, 34.80, 35.80, 'corridor_push',  0.22, 0.14,
     {"v16_mode": True, "exit_style": "sweep_left",     "sub_style": "slide_right",  "word_sync": True,  "word_ent_dur": 0.16, "hold_drift": "drift_left",    "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L10a, 36.70,  7.25, -1.56,  0.15,  10.0, -2.0, 35.80, 37.40, 'arch_fan',       0.26, 0.16,
     {"v16_mode": True, "exit_style": "arch_dissolve",  "sub_style": "rise_soft",    "word_sync": False, "word_ent_dur": None, "hold_drift": "arch_open",     "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
    (p_L10b, 38.30,  7.45, -1.60,  0.08,  10.0, -2.0, 37.40, 39.02, 'petal_bloom',    0.28, 0.22,
     {"v16_mode": True, "exit_style": "ethereal_rise",  "sub_style": "scale_center", "word_sync": False, "word_ent_dur": None, "hold_drift": "float_up",      "min_word_hold": 0.205, "word_lead": 0.07, "stagger_scale": 0.72}),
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
        cam_data.dof.aperture_fstop = 6.2
    elif t < 31.05:
        cam_data.dof.aperture_fstop = 1.8  # Act II V5: shallow Rotunda bokeh separates lyrics from Calendar Monoliths!
    elif t < 31.50:
        cam_data.dof.aperture_fstop = lerp(1.8, 5.6, smootherstep((t - 31.05) / 0.45))
    else:
        cam_data.dof.aperture_fstop = 5.6 if t < 35.0 else (4.2 if t >= 39.15 else 5.2)

    # EXACT INTEGER FRAME-LOCKED Zone Visibility (ZERO Frame-176 Rooftop-in-Rotunda teleport at ANY FPS!)
    is_rooftop = (fr <= CUT_ROT_FR)
    set_tree_vis(sky_root,   is_rooftop)
    set_tree_vis(cal_root,   not is_rooftop)
    set_tree_vis(vault_root, not is_rooftop)

    if is_rooftop:
        u_ec = smootherstep((t - 23.25) / 0.85)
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
        L_TYPO_KEY.data.energy  = lerp(95.0, 175.0, u_ec)
        L_TYPO_KEY.data.color   = (lerp(1.0, 0.98, u_ec), lerp(0.88, 0.92, u_ec), lerp(0.76, 1.0, u_ec))
        L_TYPO_RIM.data.energy  = lerp(55.0, 72.0, u_ec)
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

        is_sanc = (t >= 35.0)
        is_crim = (28.64 <= t < 29.14) or (30.98 <= t < 32.06)  # Luminous centered crimson key on L06b "kitto" & L08a "okotte"!
        is_l09a = (32.94 <= t < 33.90)
        # Act II V6: Physical 3D Lighting Flip on L06b "kitto" (28.64..29.12s, exact 0.48s duration -> 0% duotone filter artifacts!)
        u_flip = smootherstep((t - 28.64) / 0.07) * (1.0 - smootherstep((t - 29.02) / 0.10)) if (28.64 <= t <= 29.12) else 0.0
        rot_info["cal_em_val"].outputs[0].default_value = lerp(0.36, 0.13, u_flip)
        rot_info["cove_blue_bsdf"].inputs["Emission Strength"].default_value = lerp(2.10, 0.18, u_flip)
        rot_info["cove_rose_bsdf"].inputs["Emission Strength"].default_value = lerp(2.00, 4.20, u_flip)
        rot_info["floor_glow_b_bsdf"].inputs["Emission Strength"].default_value = lerp(1.65, 0.16, u_flip)
        rot_info["floor_glow_r_bsdf"].inputs["Emission Strength"].default_value = lerp(1.65, 3.60, u_flip)
        for _rs in rot_info["rot_spots"]:
            if _rs["is_blue"]:
                _rs["light"].energy = _rs["base_energy"] * lerp(1.0, 0.12, u_flip)
            else:
                _rs["light"].energy = _rs["base_energy"] * lerp(1.0, 2.15, u_flip)

        # Act II V6: 3-Step Sequential Architectural Light Awakening in Kanji Cathedral (33.48 / 34.42 / 35.36s "kitto" peaks!)
        _v_peaks = (33.48, 34.42, 35.36)
        for _zi in range(3):
            _tp = _v_peaks[_zi]
            _u_aw = smootherstep((t - (_tp - 0.18)) / 0.24)
            _pulse = math.exp(-(((t - _tp) / 0.24) ** 2))
            _cove_str = lerp(1.15, 2.35 + 0.15 * _zi, _u_aw) + (1.35 + 0.25 * _zi) * _pulse
            _spot_en  = lerp(185.0, 340.0 + 25.0 * _zi, _u_aw) + (190.0 + 30.0 * _zi) * _pulse
            vault_info["vault_cove_bsdfs"][_zi].inputs["Emission Strength"].default_value = _cove_str
            vault_info["vault_spots"][_zi].energy = _spot_en

        L_TYPO_KEY.location = (-1.6, 3.2, -2.2) if is_crim else (-3.8, 3.2, -2.2)
        L_TYPO_KEY.data.energy  = 780.0 if is_l09a else (lerp(360.0, 460.0, u_flip) if is_crim else (310.0 if is_sanc else 290.0))
        L_TYPO_KEY.data.color   = (0.98, 0.94, 0.96) if is_crim else (0.92, 0.96, 1.0)
        L_TYPO_RIM.data.energy  = 160.0 if is_l09a else (lerp(130.0, 240.0, u_flip) if is_crim else (66.0 if is_sanc else 62.0))
        L_TYPO_RIM.data.color   = (1.0, 0.24, 0.52) if u_flip > 0.1 else ((1.0, 0.38, 0.64) if is_crim else (1.0, 0.34, 0.66))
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
    (22.84, "01_22.84s_L04a_crab_sonnakao.png"),
    (24.05, "02_24.05s_L04b_eclipse_kiraida.png"),
    (26.02, "03_26.02s_L05a_pedestal_shinjite.png"),
    (27.06, "04_27.06s_L05b_arcpansnap_shinjirenai.png"),
    (28.18, "05_28.18s_L06a_dutch_sonnano.png"),
    (28.90, "06_28.90s_L06b_vertigo_kitto.png"),
    (29.88, "07_29.88s_L07a_dollyout_korekara.png"),
    (30.64, "08_30.64s_L07b_birdseye_ikutsumo.png"),
    (31.65, "09_31.65s_L08a_jibswoop_okotte.png"),
    (33.55, "10_33.55s_L09a_tele48mm_soredemo.png"),
    (36.68, "11_36.68s_L10a_sanctuary_wakariaeru.png"),
    (38.30, "12_38.30s_L10b_orbit_drop_shinjiteru.png"),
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
        print(f"=== ACT II V6 STRICT PROBE (FPS={FPS}, CUT_ROT_FR={CUT_ROT_FR} @{T_CUT_ROT:.2f}s) ===", flush=True)
        all_ok = True

        # 1. SEAMS, CUT-FRAME LOCK, SPEED-RAMP & SPATIAL BOUNDS AUDIT
        p0, l0, r0, m0 = eval_act2_camera(ACT2_START, fr_int=0)
        act1_seam_err = (p0 - Vector((2.35, 99.40, 2.86))).length + (l0 - Vector((3.60, 109.20, 7.55))).length + abs(r0) + abs(m0 - 28.0)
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
            if fr_v <= CUT_ROT_FR and t_v >= 24.50 - 1e-4:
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
                elif 32.85 <= t_v <= 35.10:
                    vault_x_max = max(vault_x_max, abs(p_v.x))

        # Raycast audit on rooftop transition (24.50..25.10s) confirming camera never looks into DawnDeck/DawnParapet!
        _f_d0 = max(0, int(round((24.50 - ACT2_START) * FPS)))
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
            act1_seam_err <= 0.01
            and cut_const_ok and pre_cut_ok and post_cut_ok and act3_seam_ok
            and max_spd <= 36.0 and max_roll <= 12.0
            and rot_r_max < 21.0 and vault_x_max < 12.0
        )
        print(
            f"[AUDIT_CUT_MOTION] Act1_seam={act1_seam_err:.4f}m | cut_lock={cut_const_ok and pre_cut_ok and post_cut_ok} "
            f"| max_spd={max_spd:.1f}m/s(@{max_spd_t:.2f}s, <=36) | max_roll={max_roll:.1f}d(<=12) "
            f"| rotR={rot_r_max:.2f}m(<21) vaultX={vault_x_max:.2f}m(<12) | Act3_veil={act3_veil_a:.3f} -> {'PASS' if ok_motion else 'FAIL'}",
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

        # 2. FULL READ-WINDOW PER-FRAME LYRIC AUDIT (u, v, smear<=6px, ang<=55d/s, bb_ov=0%, min_word_hold>=0.20s!)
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

        zg_ov_hits = []
        for _b in ACT2_BEATS:
            p_ent, t_hold = _b[0], _b[1]
            t_min_b, t_max_b, sty_b, ed_b, xd_b, v16_b = _b[7], _b[8], _b[9], _b[10], _b[11], _b[12]
            lbl = p_ent["root"].name.replace("Sculpt3D_", "")
            wins_b = compute_word_sync_windows(
                p_ent, t_min_b, t_max_b, ed_b, xd_b,
                word_sync=v16_b.get("word_sync", False),
                word_ent_dur=v16_b.get("word_ent_dur"),
                min_word_hold=v16_b.get("min_word_hold", 0.25),
                word_lead=v16_b.get("word_lead", 0.10),
            )
            t_w1_set = min(w[2] for w in wins_b) if wins_b else (t_min_b + ed_b)
            t_all_set = max(w[2] for w in wins_b) if wins_b else (t_min_b + ed_b)
            min_w_hold = min(w[3] for w in wins_b) if wins_b else ((t_max_b - xd_b) - (t_min_b + ed_b))
            v_start0 = p_ent["words_meta"][0][1] if p_ent.get("words_meta") else t_min_b
            d80_ms = int(round(((t_min_b + ed_b * 0.279) - v_start0) * 1000.0))
            f_r0 = max(0, int(round((t_w1_set - ACT2_START) * FPS)))
            f_r1 = min(TOTAL_FRAMES, int(round((t_max_b - xd_b - ACT2_START) * FPS)))
            u_lo, u_hi, v_lo, v_hi = 9.0, -9.0, 9.0, -9.0
            sub_v_lo, sub_v_hi = 9.0, -9.0
            h_hold = 0.0
            max_smear = 0.0
            max_ang = 0.0
            bb_ov_max = {}
            bb_far_note = {}
            prev_ctr = None
            prev_settled_n = 0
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
                settled_n = 0
                for ce in p_ent["chars"]:
                    _wi = ce.get("word_idx", 0)
                    _tws = wins_b[_wi][2] if _wi < len(wins_b) else (t_min_b + ed_b)
                    if t_r >= _tws - 1e-4 and (not ce["obj"].hide_render) and ce["obj"].scale.x > 0.01:
                        rom_pts.extend(_world_verts(ce["obj"]))
                        settled_n += 1
                sub_pts = _world_verts(p_ent["id_obj"]) if (p_ent.get("id_obj") and (not p_ent["id_obj"].hide_render)) else []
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
                # Act II V6: verify NO foreground Zero-G floating sheet crosses in front of active 3D lyrics!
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
                if prev_ctr is not None and settled_n == prev_settled_n:
                    sm_r = math.hypot((ctr[0] - prev_ctr[0]) * 1920.0, (ctr[1] - prev_ctr[1]) * 1080.0) * sh_r
                    if sm_r > max_smear: max_smear = sm_r
                prev_ctr = ctr
                prev_settled_n = settled_n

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

            ok_u = (u_lo >= 0.07 and u_hi <= 0.93)
            ok_v = (v_lo >= 0.20 and v_hi <= 0.88)
            ok_sub = (sub_v_lo >= 0.12)
            ok_h = (h_hold >= 0.095)
            ok_sm = (max_smear <= 6.0)
            ok_ang = (max_ang <= 55.0)
            ok_bb = (len(bb_ov_max) == 0)
            ok_wh = (min_w_hold >= 0.20)
            ex_lbl = v16_b.get("exit_style", "-")
            ws_tag = "WS" if v16_b.get("word_sync") else "--"
            v_mid_b = 0.5 * (v_lo + v_hi)
            msg = (
                f"[{lbl:5s} {ws_tag} d80={d80_ms:+4d}ms read={t_w1_set:5.2f}..{t_max_b-xd_b:5.2f}s hold={min_w_hold:.2f}s "
                f"{sty_b:14s}->{ex_lbl:14s}] "
                f"u[{u_lo:.2f},{u_hi:.2f}] v[{v_lo:.2f},{v_hi:.2f}](m={v_mid_b:.2f}) sub[{sub_v_lo:.2f},{sub_v_hi:.2f}] "
                f"H={h_hold*100:.1f}% sm={max_smear:4.1f}px ang={max_ang:4.1f}d/s"
            )
            if bb_ov_max:
                msg += " bb_ov=" + str({k: f"{v*100:.0f}%" for k, v in bb_ov_max.items()})
            if bb_far_note:
                msg += " far_bokeh=" + str(bb_far_note)
            if not (ok_u and ok_v and ok_sub and ok_h and ok_sm and ok_ang and ok_bb and ok_wh):
                fails = [k for k, ok in (("u", ok_u), ("v", ok_v), ("sub", ok_sub), ("H", ok_h), ("smear", ok_sm), ("ang", ok_ang), ("bb", ok_bb), ("whold", ok_wh)) if not ok]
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

        # 3. ZERO-OVERLAP, ZERO DUAL-SUBTITLE & ZERO CYCLES DISSOLVE GRAIN AUDIT (all frames 0..TOTAL_FRAMES)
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
                    pts_u.extend(_world_verts(_ce["obj"]))
                    if _ce["bsdf"].inputs["Alpha"].default_value < 0.99:
                        has_semi_a = True
            sub_vis = False
            if p_ent.get("id_obj") and (not p_ent["id_obj"].hide_render):
                sa = p_ent["id_val"].outputs[0].default_value if p_ent.get("id_val") else 1.0
                if sa > 0.02:
                    sub_vis = True
                    pts_u.extend(_world_verts(p_ent["id_obj"]))
            return _bb2(_proj_uvz(pts_u)), sub_vis, has_semi_a

        for fr_ov in range(0, TOTAL_FRAMES + 1):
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

        # 7. ACT II V6 DYNAMIC POLISH, ZERO-G SHEET CLEARANCE, LIGHTING FLIP & STILLNESS AUDIT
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
        # Verify Physical 3D Lighting Flip at L06b peak (28.88s)
        eval_dynamic_props(int(round((28.88 - ACT2_START) * FPS)), skip_tex=True, skip_fluid=True)
        flip_cal_em = float(rot_info["cal_em_val"].outputs[0].default_value)
        flip_blue_en = min(rs["light"].energy for rs in rot_info["rot_spots"] if rs["is_blue"])
        flip_rose_en = max(rs["light"].energy for rs in rot_info["rot_spots"] if not rs["is_blue"])
        # Verify Kanji Cathedral Sequential Light Awakening at 33.48 / 34.42 / 35.36s
        cat_peaks = []
        for _ci_p, _tc_p in enumerate((33.48, 34.42, 35.36)):
            eval_dynamic_props(int(round((_tc_p - ACT2_START) * FPS)), skip_tex=True, skip_fluid=True)
            cat_peaks.append(round(float(vault_info["vault_cove_bsdfs"][_ci_p].inputs["Emission Strength"].default_value), 2))
        # Verify Sanctuary L10a Stillness Slow-Drift (36.15..37.20s <= 3.5 m/s!)
        l10a_max_spd = 0.0
        _prev_s = None
        for _fr_s in range(int(round((36.15 - ACT2_START) * FPS)), int(round((37.20 - ACT2_START) * FPS)) + 1):
            _ps, _, _, _ = eval_act2_camera(ACT2_START + _fr_s / float(FPS), fr_int=_fr_s)
            if _prev_s is not None:
                l10a_max_spd = max(l10a_max_spd, (_ps - _prev_s).length * float(FPS))
            _prev_s = _ps

        ok_v6 = (
            len(zg_ov_hits) == 0
            and len(zg_bounds_bad) == 0
            and flip_cal_em <= 0.16 and flip_blue_en <= 40.0 and flip_rose_en >= 350.0
            and all(p >= 3.0 for p in cat_peaks)
            and l10a_max_spd <= 3.5
        )
        print(
            f"[AUDIT_V6_DYNAMICS] zg_lyric_ov={len(zg_ov_hits)} {zg_ov_hits[:4]} | zg_bounds_bad={len(zg_bounds_bad)} {zg_bounds_bad[:3]} "
            f"| L06b_flip(cal={flip_cal_em:.2f},B={flip_blue_en:.0f}W,R={flip_rose_en:.0f}W) "
            f"| cat_wave={cat_peaks} | L10a_still={l10a_max_spd:.1f}m/s(<=3.5) -> {'PASS' if ok_v6 else 'FAIL'}",
            flush=True,
        )
        # Verify Alight Motion Log-Space Cubic-Bezier zoom curves + L09c subtle banking (+3.2 deg -> 0.0 deg)
        _f_l04b_mid = eval_act2_camera(24.03)[3]
        _f_l06b_mid = eval_act2_camera(28.89)[3]
        _f_cat_pre  = eval_act2_camera(34.36)[3]
        _f_cat_pk   = eval_act2_camera(34.42)[3]
        _f_cat_post = eval_act2_camera(34.56)[3]
        _r_l09c = eval_act2_camera(35.38)[2]
        _r_l10a = eval_act2_camera(36.10)[2]
        ok_am_zoom = (
            30.0 <= _f_l04b_mid <= 34.0
            and 35.0 <= _f_l06b_mid <= 41.5
            and (_f_cat_pk > _f_cat_pre) and (_f_cat_pk > _f_cat_post) and (_f_cat_post > 23.55)
            and abs(_r_l09c - 3.2) <= 0.05 and abs(_r_l10a) <= 0.05
        )
        print(
            f"[AUDIT_V6_AM_ZOOM] log_bezier=True | L04b_mid={_f_l04b_mid:.2f}mm | L06b_kitto={_f_l06b_mid:.2f}mm "
            f"| beat_asym(pre={_f_cat_pre:.2f},pk={_f_cat_pk:.2f},post={_f_cat_post:.2f}mm) "
            f"| L09c_bank={_r_l09c:+.1f}d->L10a={_r_l10a:+.1f}d -> {'PASS' if ok_am_zoom else 'FAIL'}",
            flush=True,
        )
        if not (ok_v6 and ok_am_zoom):
            all_ok = False

        print(f"=== ACT II V6 PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)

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
