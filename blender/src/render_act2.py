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
    eval_keyed_spline, build_am_buttery_track, make_dawn_neighbor_mat,
    DAWN_SUN_RAY_DIR, build_shared_world_sky_cam, update_shared_world_sky_cam,
    orient_phrase_to_cam_lock, link_obj, set_tree_vis, make_pbr_mat,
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
    motion_preview_transparent_bounces=6,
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
    apply_glare_safe(c_gl, threshold=1.55, size=7, mix=-0.56)
    c_out = cnt.nodes.new("CompositorNodeComposite")
    cnt.links.new(c_rl.outputs["Image"], c_gl.inputs["Image"])
    cnt.links.new(c_gl.outputs["Image"], c_out.inputs["Image"])
else:
    scene.use_nodes = False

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
bg_ref_d = wnt.nodes.new("ShaderNodeBackground"); bg_ref_d.inputs["Strength"].default_value = 1.38
wnt.links.new(env_night.outputs["Color"], bg_ref_n.inputs["Color"])
wnt.links.new(env_dawn.outputs["Color"],  bg_ref_d.inputs["Color"])
mix_ref = wnt.nodes.new("ShaderNodeMixShader")
wnt.links.new(bg_ref_n.outputs["Background"], mix_ref.inputs[1])
wnt.links.new(bg_ref_d.outputs["Background"], mix_ref.inputs[2])

# V11 Shared Procedural Sky Branch (1:1 identical with Act I V25 at 22.20s seam!)
sky_nodes = build_shared_world_sky_cam(wnt, w_tc, w_sep)
bg_cam = sky_nodes["bg_cam"]

# Pure Procedural Cobalt Twilight Reflection Environment for Sanctuary (ZERO foreign HDRI towers in water!)
bg_ref_sanc = wnt.nodes.new("ShaderNodeBackground")
bg_ref_sanc.inputs["Strength"].default_value = 0.85
wnt.links.new(sky_nodes["cld_mix"].outputs[2], bg_ref_sanc.inputs["Color"])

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
ld_dsun.energy = 3.2; ld_dsun.color = (1.0, 0.74, 0.52); ld_dsun.angle = math.radians(10.0)
L_WORLD_DAWN_SUN = bpy.data.objects.new("WorldDawnSun", ld_dsun)
L_WORLD_DAWN_SUN.rotation_euler = DAWN_SUN_RAY_DIR.to_track_quat('-Z', 'Y').to_euler()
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
# A. Seam Zone 3 Elevated Dawn Rooftop (Z=+29.50m, exact 0.0000m match to Act I V23 22.20s -> Opsi C2 Skylight Oculus dive!)
ROOF_Z_OFFSET = 29.50
ROT_Y_SHIFT   = -34.0

sky_root = build_hyperreal_dawn_rooftop(
    col, CC0_DIR, tex_assets_dir=TEX_DIR, y_center=100.0,
    support_tower_h=44.0, horizon_min_y_off=108.0, horizon_z_base=-36.0,
)
sky_root.location = (0.0, 0.0, ROOF_Z_OFFSET)
_dawn_bounce_light = next((o.data for o in sky_root.children_recursive if o.name == "DawnSkyBounce" and o.type == 'LIGHT'), None)
_dawn_sil_mat  = bpy.data.materials.get("DawnSkylineSil")
_dawn_sil_bsdf = _dawn_sil_mat.node_tree.nodes.get("Principled BSDF") if _dawn_sil_mat else None
_dawn_sil_brick = next((n for n in _dawn_sil_mat.node_tree.nodes if n.type == 'TEX_BRICK'), None) if _dawn_sil_mat else None

mat_dawn_nb = make_dawn_neighbor_mat("Act2RoofNeighborMat")
_dawn_nb_bsdf  = mat_dawn_nb.node_tree.nodes.get("Principled BSDF")
_dawn_nb_brick = next((n for n in mat_dawn_nb.node_tree.nodes if n.type == 'TEX_BRICK'), None)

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

# EXACT 1:1 match to Act I V24 BBRoofNeighborTowerL & R: strictly outside Rotunda (R>32m) & 39m grounded into earth (0% floating!)
bb_roof_left = _build_roof_tower(
    "Act2RoofLeftGrp", "Act2RoofTowerL", "Act2RoofBldgL", "act2_1",
    (-31.50, 127.0, 1.85), (-32.20, 128.2, -22.85), 30.0, (1.0, 0.70, 0.78),
    w=5.8, h=3.26, leg_height=3.4, bldg_size=(7.2, 5.6, 39.0)
)
bb_roof_right = _build_roof_tower(
    "Act2RoofRightGrp", "Act2RoofTowerR", "Act2RoofBldgR", "act2_1",
    (31.80, 127.0, 2.85), (32.60, 128.2, -22.55), -32.0, (1.0, 0.74, 0.78),
    w=5.6, h=3.15, leg_height=4.3, bldg_size=(7.0, 5.4, 39.0)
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

# B. Zone 4 Expansive 44m-Diameter Calendar Rotunda (World Center (0, 136), Radius 22.0m, Skylight Oculus Z=+16.65m!)
ROT_CY   = 170.0
ROT_CY_W = ROT_CY + ROT_Y_SHIFT  # 136.0 world Y (outer south wall Y=113.16m, cleanly clear of DawnDeck Y<=113.0m!)
ROT_R    = 22.0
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
# Shift entire clamped Rotunda + billboards together into world position (World Center (0, 136))!
cal_root.location = (0.0, ROT_Y_SHIFT, 0.0)

# C. Zone 5 Widened Crimson Kanji Cathedral (World Y=160..214) + Cobalt Sanctuary & REAL 3D Fluid Engine (World Center 0, 240)
SANC_CY   = 274.0
SANC_CY_W = SANC_CY + ROT_Y_SHIFT  # 240.0 world Y
vault_info = build_kanji_sanctuary(col, CC0_DIR, TEX_DIR, y_start=194.0, y_vault_end=248.0, cy_sanc=SANC_CY)
vault_root = vault_info["root"]
vault_root.location = (0.0, ROT_Y_SHIFT, 0.0)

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
    _rmax = max(math.hypot(p.x, p.y - ROT_CY_W) for p in _pts)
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
v_cmix.inputs[6].default_value = (0.006, 0.009, 0.036, 1.0)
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
    front_lit=(0.12, 0.003, 0.026, 1.0), front_dim=(0.36, 0.14, 0.26, 1.0),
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
    size=0.80, id_size=0.415, extrude=0.136, bevel=0.0,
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
# ACT II V12: FPV CINEWHOOP / K-POP BOLT-CAM CHOREOGRAPHY + LOCKED MACRO SPLASH SEAM (0 HARD CUTS!)
#   - Exact 0.0000m Act I V26 seam at 22.20s -> 30-deg Reverse Bulkhead High-Arc Orbit (L04) -> Zero-G Crest + Banked Corkscrew Oculus Plunge!
#   - 3-Tier Rotunda Orbital Spiral (30..34 deg CW/CCW locked onto L05/L06/L07) + fast-shutter helical drops!
#   - North Portal Pillar-Graze (L08) + Unidirectional Cathedral Diagonal Arc (cat_rev=0, 14..18 deg arcs on L09a-c)!
#   - Weightless Sanctuary Colonnade Orbit (L10a calm emotional breath) -> Spiral Convergence (L10b) -> 100% LOCKED Macro Ruby Splash!
ACT1_SEAM_PRE_POS  = ( 4.35, 102.40, ROOF_Z_OFFSET + 2.45)
ACT1_SEAM_PRE_LOOK = ( 1.80, 111.50, ROOF_Z_OFFSET + 3.25)
ACT1_SEAM_END_POS  = ( 4.80, 102.60, ROOF_Z_OFFSET + 2.85)
ACT1_SEAM_END_LOOK = ( 1.60, 112.00, ROOF_Z_OFFSET + 3.55)
ACT1_SEAM_END_LENS = 40.0

ACT2_POS = [
    # 1. Exact 0.0000m Rooftop Continuation (L04 30d CW Reverse Bulkhead Orbit) -> Zero-G Hang-Time Crest -> Banked Corkscrew Oculus Plunge!
    (21.95, ACT1_SEAM_PRE_POS, 'flow'),
    (22.20, ACT1_SEAM_END_POS, 'am_settle'),
    (22.56, ( 4.10, 103.20, ROOF_Z_OFFSET + 3.25), 'am_settle'), # Grazing west door & conduits of RoofBulkhead
    (23.38, ( 1.55, 102.80, ROOF_Z_OFFSET + 3.45), 'am_glide'),  # L04 high-arc rooftop orbit apex
    (24.40, (-1.45, 104.00, ROOF_Z_OFFSET + 3.55), 'am_settle'), # Hold calm through L04 FULL exit (24.42s -> 0% exit smear!)
    (24.80, (-0.65, 113.20, ROOF_Z_OFFSET + 3.88), 'flow'),      # Zero-G Hang-Time Crest (+2.33m above DawnFence Z=31.05m!)
    (25.12, ( 1.60, 123.00, 27.60), 'flow'),                     # Banked plunge arc over parapet edge (-12.5 deg bank, 22mm!)
    (25.44, ( 2.85, 132.60, 17.20), 'flow'),                     # Corkscrew entry through Skylight Oculus (r=4.44m <= 5.5m!)
    # 2. Calendar Rotunda 3-Tier Orbital Spiral (Symmetric text normals <=22d, held calm through full exit!)
    (25.68, ( 1.65, 133.20, 14.25), 'am_settle'),                # L05 arrives right at t_min=25.68s (+2.7m ABOVE rail 11.55m!)
    (26.48, (-0.50, 131.00, 14.05), 'am_glide'),                 # L05 symmetric upper orbit apex
    (27.22, (-3.40, 129.60, 13.85), 'am_settle'),                # Hold calm through L05 FULL exit (27.24s -> 0% exit smear!)
    (27.44, (-4.10, 131.80, 10.30), 'flow'),                     # Mid-swoop 4 helical pass near Zero-G sheets (23mm wide!)
    (27.64, (-3.90, 134.80,  7.25), 'am_settle'),                # L06 arrives right at t_min=27.64s (high-angle -3 deg)
    (28.38, (-1.10, 133.40,  6.80), 'am_glide'),                 # L06 symmetric mid-tier orbit apex
    (29.04, ( 2.00, 133.00,  6.35), 'am_settle'),                # Hold calm through L06 FULL exit (29.06s -> 0% exit smear!)
    (29.22, ( 3.55, 132.20,  3.70), 'flow'),                     # Mid-swoop 5 rapid drop past BBRotEast (24mm wide!)
    (29.38, ( 4.20, 132.50,  1.10), 'am_settle'),                # L07 arrives right at t_min=29.38s (Compass Floor hero, vspan=13.2m!)
    (30.16, ( 1.40, 133.20,  0.90), 'am_glide'),                 # L07 symmetric floor-skimming orbit apex
    (30.86, (-1.20, 135.40,  1.40), 'am_settle'),                # Hold calm through L07 FULL exit (30.88s -> 0% exit smear!)
    (31.06, ( 0.90, 142.00,  2.95), 'flow'),                     # Swoop to North Portal (+10.5 deg bank, 24mm wide!)
    (31.26, ( 2.40, 148.40,  4.10), 'am_settle'),                # L08 arrives cleanly at entrance (rotR <= 17.5m!)
    (32.06, ( 4.60, 152.20,  5.35), 'am_glide'),                 # L08 grazing right portal pier (rotR=16.8m < 18m!)
    (32.76, ( 6.30, 159.20,  6.95), 'am_settle'),                # Hold calm through L08 FULL exit (32.78s, peak X before 32.80s!)
    # 3. Kanji Cathedral Unidirectional Diagonal Bolt-Cam Arc RIGHT -> LEFT (cat_rev=0, monotonic X: +6.3 -> -8.25, vspan>=7.2m!)
    (33.00, ( 5.80, 166.80,  8.45), 'am_settle'),                # L09a arrives right at t_min=33.00s (Z=+8.45m high!)
    (33.79, ( 3.10, 173.00,  6.55), 'am_settle'),                # Hold calm through L09a FULL exit (33.81s -> 0% exit smear!)
    (33.92, ( 2.25, 176.40,  3.80), 'flow'),                     # Mid-swoop 6 rapid drop (28mm wide, <=45 m/s!)
    (34.04, ( 1.35, 179.60,  1.15), 'am_settle'),                # L09b arrives right at t_min=34.04s (Worm's-Eye +14d!)
    (34.82, (-3.10, 187.80,  1.35), 'am_settle'),                # Hold calm through L09b FULL exit (34.84s -> 0% exit smear!)
    (34.93, (-4.40, 191.00,  3.00), 'flow'),                     # Mid-swoop 7 ascending left sweep (28mm wide, <=46 m/s!)
    (35.04, (-5.60, 194.20,  4.65), 'am_settle'),                # L09c arrives cleanly right at entrance (Mid-Left Flank!)
    (35.80, (-7.85, 208.80,  5.10), 'am_settle'),                # Hold calm through L09c FULL exit (35.82s -> 0% exit smear!)
    (35.96, (-8.20, 214.50,  3.60), 'flow'),                     # Monotonic X past 35.86s (cat_rev=0!)
    # 4. Cobalt Sanctuary Weightless Colonnade Orbit (L10a calm breath <=3.8m/s) -> Rule-of-Thirds L10b/Drop -> LOCKED Macro Splash!
    (36.12, (-7.40, 219.80,  2.15), 'am_settle'),                # L10a arrives cleanly at t_min=36.12s (41mm calm orbit!)
    (36.80, (-5.75, 220.60,  2.08), 'am_glide'),                 # L10a calm orbital apex (~2.7 m/s!)
    (37.42, (-4.20, 221.40,  2.00), 'am_settle'),                # Hold calm through L10a FULL exit (37.44s -> 0% exit smear!)
    (37.70, (-3.15, 228.80,  2.25), 'am_settle'),                # L10b arrives right at t_min=37.70s (symmetric orbit!)
    (38.36, (-4.45, 230.90,  1.80), 'am_glide'),                 # L10b Rule-of-Thirds orbit: text left, ruby sphere right!
    (38.98, (-5.40, 233.60,  1.15), 'am_glide'),                 # LOCKED South-West rim Macro Ruby Splash entry!
    (39.24, (-3.15, 233.80,  0.05), 'flow'),                     # LOCKED South rim impact
    (39.54, (-0.70, 233.65, -0.55), 'flow'),                     # LOCKED South rim Splash Crown
    (39.88, ( 1.55, 233.85, -0.72), 'flow'),                     # LOCKED South rim Worthington Jet
    (40.20, ( 3.05, 234.45, -0.82), 'flow'),                     # LOCKED South-East rim Ripples -> Act III V3!
]

ACT2_LOOK = [
    (21.95, ACT1_SEAM_PRE_LOOK, 'flow'),
    (22.20, ACT1_SEAM_END_LOOK, 'am_settle'),
    # L04 locked orbital target (0.40, 113.80, ROOF + 4.35) held steadily through 24.40s!
    (22.56, ( 0.40, 113.80, ROOF_Z_OFFSET + 4.35), 'am_settle'),
    (23.38, ( 0.40, 113.80, ROOF_Z_OFFSET + 4.35), 'am_glide'),
    (24.40, ( 0.40, 113.80, ROOF_Z_OFFSET + 4.35), 'am_settle'),
    # Bridge 2 Zero-G Crest -> Corkscrew Oculus plunge gaze
    (24.80, (-0.80, 132.50, 29.80), 'flow'),
    (25.12, (-1.60, 135.40, 18.80), 'flow'),
    (25.44, (-3.70, 139.20, 14.35), 'flow'),
    # L05 locked orbital target (-3.90, 141.00, 14.15) held steadily through 27.22s (calm Rotunda rot_peak <= 150d/s!)
    (25.68, (-3.90, 141.00, 14.15), 'am_settle'),
    (26.48, (-3.90, 141.00, 14.15), 'am_glide'),
    (27.22, (-3.90, 141.00, 14.15), 'am_settle'),
    (27.44, (-1.50, 143.20, 10.20), 'flow'),
    # L06 locked orbital target (0.55, 144.80, 6.75) held steadily through 29.04s!
    (27.64, ( 0.55, 144.80,  6.75), 'am_settle'),
    (28.38, ( 0.55, 144.80,  6.75), 'am_glide'),
    (29.04, ( 0.55, 144.80,  6.75), 'am_settle'),
    (29.22, ( 1.60, 145.20,  4.85), 'flow'),
    # L07 locked orbital target (2.60, 145.60, 3.15) held steadily through 30.86s (calm Rotunda rot_peak <= 145d/s!)
    (29.38, ( 2.60, 145.60,  3.15), 'am_settle'),
    (30.16, ( 2.60, 145.60,  3.15), 'am_glide'),
    (30.86, ( 2.60, 145.60,  3.15), 'am_settle'),
    (31.06, ( 2.00, 158.00,  4.40), 'flow'),
    # L08 locked orbital target (1.40, 168.50, 5.50) held steadily through 32.76s!
    (31.26, ( 1.40, 168.50,  5.50), 'am_settle'),
    (32.06, ( 1.40, 168.50,  5.50), 'am_glide'),
    (32.76, ( 1.40, 168.50,  5.50), 'am_settle'),
    # L09a locked orbital target (1.60, 183.50, 6.45) held steadily through 33.79s!
    (33.00, ( 1.60, 183.50,  6.45), 'am_settle'),
    (33.79, ( 1.60, 183.50,  6.45), 'am_settle'),
    (33.92, ( 0.25, 191.00,  5.35), 'flow'),
    # L09b locked orbital target (-0.80, 198.20, 4.65) held steadily through 34.82s!
    (34.04, (-0.80, 198.20,  4.65), 'am_settle'),
    (34.82, (-0.80, 198.20,  4.65), 'am_settle'),
    (34.93, (-2.35, 207.50,  5.15), 'flow'),
    # L09c locked orbital target (-3.80, 217.20, 5.55) held steadily through 35.80s!
    (35.04, (-3.80, 217.20,  5.55), 'am_settle'),
    (35.80, (-3.80, 217.20,  5.55), 'am_settle'),
    (35.96, (-1.40, 226.00,  3.50), 'flow'),
    # L10a locked orbital target (0.20, 232.60, 2.45) held steadily through 37.42s!
    (36.12, ( 0.20, 232.60,  2.45), 'am_settle'),
    (36.80, ( 0.20, 232.60,  2.45), 'am_glide'),
    (37.42, ( 0.20, 232.60,  2.45), 'am_settle'),
    # L10b Rule-of-Thirds target (-1.15, 240.35, 1.55) keeps ruby droplet cleanly on right (u~0.59..0.68), text cleanly left -> LOCKED Splash!
    (37.70, (-1.15, 240.35,  1.55), 'am_settle'),
    (38.36, (-1.15, 240.35,  1.55), 'am_glide'),
    (38.98, (-1.12, 240.30,  1.42), 'am_settle'),
    (39.14, (-0.30, 240.00, -0.30), 'flow'),
    (39.26, ( 0.00, 240.00, -1.25), 'flow'),
    (39.54, ( 0.00, 240.00, -1.46), 'flow'),
    (39.88, ( 0.00, 240.00, -1.36), 'flow'),
    (40.20, ( 0.00, 240.00, -1.56), 'flow'),
]

ACT2_ROLL = [
    (22.20,   0.0, 'flow'),
    (22.56,  -2.0, 'am_settle'),
    (23.38,  -1.0, 'flow'),
    (24.40,   0.0, 'am_settle'),
    (24.80,  -4.0, 'flow'),
    (25.12, -12.5, 'flow'),   # Banked Corkscrew Oculus Plunge!
    (25.44, -10.0, 'flow'),
    (25.72,  -2.2, 'am_settle'),
    (26.48,   0.0, 'flow'),
    (27.22,  +1.2, 'am_settle'),
    (27.44, +11.5, 'flow'),   # Swoop 4 Helical Drop bank
    (27.68,  +2.2, 'am_settle'),
    (28.38,   0.0, 'flow'),
    (29.04,  -1.5, 'am_settle'),
    (29.22, -11.0, 'flow'),   # Swoop 5 Compass Floor Drop bank
    (29.42,  -2.2, 'am_settle'),
    (30.16,   0.0, 'flow'),
    (30.86,  +1.5, 'am_settle'),
    (31.06, +10.5, 'flow'),   # North Portal swoop bank
    (31.30,  +2.8, 'am_settle'),
    (32.06,  +1.2, 'flow'),
    (32.76,   0.0, 'am_settle'),
    (33.04,  +1.8, 'am_settle'),
    (33.79,   0.0, 'am_settle'),
    (33.92,  -9.5, 'flow'),   # Swoop 6 Bolt-Cam Drop bank
    (34.08,  -1.5, 'am_settle'),
    (34.82,  +1.0, 'am_settle'),
    (34.93, +10.0, 'flow'),   # Swoop 7 Diagonal Left Ascent bank
    (35.08,  +2.8, 'am_settle'),
    (35.80,  +1.2, 'am_settle'),
    (35.96,  +3.2, 'flow'),
    (36.14,   0.0, 'am_settle'),  # Clean 0.0 deg level for L10a Sanctuary stillness!
    (37.42,   0.0, 'am_settle'),
    (37.74,  -2.8, 'am_settle'),
    (38.36,  -1.5, 'flow'),
    (38.98,   0.0, 'flow'),       # LOCKED 0.0 deg Macro Ruby Splash -> Act III!
    (40.20,   0.0, 'flow'),
]

# Dynamic Log-Space Lens Envelope: hold steady through every lyric exit (smear <= 4.5px), 22-29mm swoops -> 36-42mm orbits!
ACT2_LENS = [
    (22.20, ACT1_SEAM_END_LENS, 'am_drift'),
    (23.38, 42.0, 'am_drift'),
    (24.40, 40.5, 'am_drift'),  # Hold steady through L04 FULL exit!
    (24.80, 26.0, 'am_drift'),
    (25.12, 22.0, 'am_drift'),  # Wide 22mm Corkscrew Oculus Plunge!
    (25.44, 22.5, 'am_drift'),
    (25.70, 36.5, 'am_drift'),  # Settled at L05 entrance!
    (26.48, 38.0, 'am_drift'),  # L05 telephoto upper gallery orbit
    (27.22, 38.0, 'am_drift'),  # Hold steady through L05 FULL exit!
    (27.44, 23.5, 'am_drift'),  # Swoop 4 wide 23.5mm helical drop
    (27.66, 36.5, 'am_drift'),  # Settled at L06 entrance!
    (28.38, 38.0, 'am_drift'),  # L06 mid-tier orbit
    (29.04, 37.5, 'am_drift'),  # Hold steady through L06 FULL exit!
    (29.22, 24.0, 'am_drift'),  # Swoop 5 wide 24mm floor drop
    (29.40, 38.0, 'am_drift'),  # Settled at L07 entrance!
    (30.16, 40.0, 'am_drift'),  # L07 compass floor low-angle orbit
    (30.86, 39.0, 'am_drift'),  # Hold steady through L07 FULL exit!
    (31.06, 24.5, 'am_drift'),  # North Portal swoop wide 24.5mm
    (31.28, 35.5, 'am_drift'),  # Settled at L08 entrance!
    (32.06, 36.5, 'am_drift'),  # L08 portal reveal orbit
    (32.76, 37.0, 'am_drift'),  # Hold steady through L08 FULL exit!
    (33.00, 37.0, 'am_drift'),
    (33.79, 38.0, 'am_drift'),  # Hold steady through L09a FULL exit!
    (33.92, 29.0, 'am_drift'),  # Swoop 6 crisp drop 29mm (rate <= 4.5/s!)
    (34.04, 36.0, 'am_drift'),  # Settled at L09b entrance!
    (34.82, 36.5, 'am_drift'),  # Hold steady through L09b FULL exit!
    (34.93, 29.5, 'am_drift'),  # Swoop 7 diagonal ascent 29.5mm (rate <= 4.5/s!)
    (35.04, 37.0, 'am_drift'),  # Settled at L09c entrance!
    (35.80, 38.0, 'am_drift'),  # Hold steady through L09c FULL exit!
    (35.96, 30.0, 'am_drift'),  # Smooth release into Sanctuary
    (36.14, 41.0, 'am_drift'),  # Settled at L10a entrance!
    (36.80, 42.0, 'am_drift'),  # L10a weightless 42mm colonnade orbit
    (37.42, 41.5, 'am_drift'),  # Hold steady through L10a FULL exit!
    (37.70, 38.5, 'am_drift'),  # Settled at L10b entrance!
    (38.36, 37.5, 'am_drift'),  # L10b Rule-of-Thirds orbit
    (38.94, 36.5, 'am_drift'),  # Hold steady through L10b FULL exit!
    (39.10, 33.5, 'am_in'),     # Smooth glide into LOCKED 39.20s Macro Ruby Splash!
    (39.24, 34.0, 'am_out'),
    (39.54, 42.0, 'am_out'),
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

def _act2_tau_fn(t):
    # Exact 0.0 inertia at 22.20s Act I seam; smooth 0.036s during Rotunda/Cathedral swoops (rot_peak<=150d/s)!
    if t <= 22.35:
        return 0.0
    if t < 22.62:
        return 0.042 * smootherstep((t - 22.35) / 0.27)
    if 24.36 <= t <= 25.82:
        return 0.024
    if (27.18 <= t <= 27.72) or (29.00 <= t <= 29.46) or (30.82 <= t <= 31.34) or (33.76 <= t <= 35.10):
        return 0.048
    if t >= 38.90:
        return 0.042
    return 0.040

def _act2_breath_fn(t):
    if t <= 22.45 or t >= 39.10:
        return 0.0
    w_in  = smootherstep((t - 22.45) / 0.35) if t < 22.80 else 1.0
    w_out = 1.0 - smootherstep((t - 38.75) / 0.35) if t > 38.75 else 1.0
    w_div = 0.15 if (24.40 <= t <= 25.82) else 0.70
    return w_in * w_out * w_div

def _act2_banking_fn(t):
    # Explicit artistic banking is driven cleanly by ACT2_ROLL; keep zero extra dynamic bank during reads & Macro Splash!
    if t <= 25.82 or t >= 38.80:
        return 0.0
    if (25.75 <= t <= 27.16) or (27.70 <= t <= 29.00) or (29.44 <= t <= 30.82) or (31.32 <= t <= 32.72) or (33.02 <= t <= 33.74) or (34.06 <= t <= 34.74) or (35.04 <= t <= 35.74) or (36.12 <= t <= 38.98):
        return 0.0
    return 0.25

_ACT2_CAM_EVAL = build_am_buttery_track(
    ACT2_POS, ACT2_LOOK, ACT2_ROLL,
    lambda ts: eval_log_lens_spline(ACT2_LENS, ts),
    t_start=ACT2_START, t_end=ACT2_END,
    tau_fn=_act2_tau_fn, breath_fn=_act2_breath_fn, banking_fn=_act2_banking_fn, sim_hz=240,
    max_roll_deg=14.0, max_bank_deg=2.0, bank_gain=0.035,
)

def eval_act2_camera(t_sec, fr_int=None):
    return _ACT2_CAM_EVAL(t_sec)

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

# ACT II V12.1: 10 WHOLE EDITORIAL-CALM CLAUSES (Symmetric text normals <=22d, 0% exit smear, 0% L10b x LiqDrop overlap!)
# (phrase, t_hold, dist_m, off_r, off_u, eyaw, epitch, t_min, t_max, style, ent_dur, exit_dur, calm_cfg)
ACT2_BEATS = [
    (p_L04,  23.38, 11.10,  0.00,  0.08,   0.0, -1.5, 22.22, 24.42, 'calm_rise',    0.34, 0.22,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up",    "energy_tier": 0.10}),
    (p_L05,  26.48, 11.00,  0.00,  0.14,   0.0, -1.5, 25.68, 27.24, 'calm_drift_l', 0.28, 0.20,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "still_poise", "energy_tier": 0.28}),
    (p_L06,  28.38, 11.75,  0.00,  0.12,   0.0, -1.5, 27.64, 29.06, 'calm_drift_r', 0.28, 0.18,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "drift_left",  "energy_tier": 0.42}),
    (p_L07,  30.16, 13.10,  0.00,  0.12,   0.0, -1.5, 29.38, 30.88, 'calm_rise',    0.28, 0.20,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up",    "energy_tier": 0.52}),
    (p_L08,  32.06, 17.20,  0.00,  0.20,   0.0, -1.5, 31.24, 32.78, 'calm_bloom',   0.28, 0.20,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "still_poise", "energy_tier": 0.62}),
    (p_L09a, 33.40, 14.00, -0.30,  0.30,  -3.0, -1.5, 33.00, 33.81, 'calm_drift_l', 0.18, 0.18,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "still_poise", "energy_tier": 0.60}),
    (p_L09b, 34.44, 14.20,  0.00,  0.10,  +3.0, -1.5, 34.04, 34.84, 'calm_rise',    0.17, 0.18,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up",    "energy_tier": 0.80}),
    (p_L09c, 35.42, 14.50, +0.25,  0.25,  +3.0, -1.5, 35.02, 35.82, 'calm_depth',   0.17, 0.18,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "drift_left",  "energy_tier": 1.00}),
    (p_L10a, 36.80, 12.10,  0.00,  0.14,  +3.0, -1.5, 36.12, 37.44, 'calm_rise',    0.20, 0.16,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up",    "energy_tier": 0.15}),
    (p_L10b, 38.36, 11.45, -1.45,  0.50,   0.0, -1.5, 37.70, 39.02, 'calm_unison',  0.20, 0.16,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "float_up",    "energy_tier": 0.30}),
]
_BEAT_WORLD_CENTERS = []
for _b in ACT2_BEATS:
    _loc_b = place_phrase_at_hold(_b[0], _b[1], _b[2], _b[3], _b[4], _b[5], _b[6])
    _BEAT_WORLD_CENTERS.append((_b[7], _b[8], _loc_b))

def _compute_act2_focus_dist(t_sec, pos, look):
    if t_sec >= 38.90:
        return max(1.2, (Vector((0.0, SANC_CY_W, -1.2)) - pos).length)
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

# 0 Hard Cuts -> smooth continuous LINEAR per-frame camera F-Curves across entire Act II!
for _anim_owner in (cam_obj, cam_data):
    if _anim_owner.animation_data and _anim_owner.animation_data.action:
        for _fc in _anim_owner.animation_data.action.fcurves:
            for _kp in _fc.keyframe_points:
                _kp.interpolation = 'LINEAR'
            _fc.update()

def set_clip_tex(slab, clip_name, local_t_sec):
    n_max = CLIP_COUNTS.get(clip_name, 1)
    idx = (int(round(max(0.0, local_t_sec) * 24.0)) % max(1, n_max)) + 1
    fp = os.path.join(MV_CLIPS_DIR, clip_name, f"f_{idx:04d}.jpg")
    swap_image_node_file(slab["tex"], fp, colorspace='sRGB')

def eval_dynamic_props(fr, skip_tex=None, skip_fluid=False, skip_zg=False):
    if skip_tex is None:
        skip_tex = SKIP_TEX_DEFAULT
    t = ACT2_START + fr / float(FPS)
    scene.frame_set(fr)

    scene.render.use_motion_blur = ALLOW_MB
    # V12.1 Fast-Shutter FPV Discipline: 0.080 across swoops & lyric exit tails, 0.095 during orbits, 0.14 Macro Splash!
    in_bridge_surge = (
        (24.40 <= t <= 25.68) or (27.20 <= t <= 27.68) or (29.02 <= t <= 29.42)
        or (30.84 <= t <= 31.30) or (33.78 <= t <= 34.08) or (34.80 <= t <= 35.06)
        or (35.78 <= t <= 36.14)
    )
    in_lyric_exit = any((_b[8] - _b[11]) <= t < _b[8] for _b in ACT2_BEATS)
    in_active_lyric = any(_b[7] <= t < _b[8] for _b in ACT2_BEATS)
    scene.render.motion_blur_shutter = 0.080 if (in_bridge_surge or in_lyric_exit) else (0.095 if in_active_lyric else (0.14 if t >= 39.00 else 0.16))

    cam_data.dof.use_dof = True
    if t < 25.42:
        cam_data.dof.aperture_fstop = 5.2
    elif t < 25.80:
        cam_data.dof.aperture_fstop = lerp(5.2, 2.2, smootherstep((t - 25.42) / 0.38))
    elif t < 31.10:
        cam_data.dof.aperture_fstop = 2.2  # Gentle Rotunda bokeh separates lyrics & Zero-G sheets from monoliths!
    elif t < 31.65:
        cam_data.dof.aperture_fstop = lerp(2.2, 5.2, smootherstep((t - 31.10) / 0.55))
    else:
        cam_data.dof.aperture_fstop = 5.2 if t < 35.60 else (4.2 if t >= 39.15 else 5.0)

    # True Connected 3D World Visibility: Rotunda stays continuously ON from 22.20s (0% pop-in!), hidden organically below parapet during L04!
    is_rooftop_vis = (t <= 25.85)
    is_rot_vis     = True
    is_vault_vis   = (t >= 25.90)
    set_tree_vis(sky_root,   is_rooftop_vis)
    set_tree_vis(cal_root,   is_rot_vis)
    set_tree_vis(vault_root, is_vault_vis)

    # Continuous Dawn Sakura -> Midnight Rotunda atmospheric morph across 24.15..25.10s (1:1 identical with Act I V25 at 22.20s!)
    u_ec = smootherstep((t - 24.15) / 0.95)
    u_sil_dark = smootherstep((t - 23.60) / 0.70)  # Darken DawnTokyoHorizon cleanly by 24.30s (0% bright white blocks on Oculus dive!)
    u_rot_ref = smootherstep((t - 24.15) / 1.25)   # 0.0 at 22.20s (exact Act I match!) -> 1.0 pure indigo inside Rotunda by 25.40s!
    mix_ref.inputs["Fac"].default_value = lerp(1.0, 0.0, u_ec)
    mix_sanc_ref.inputs["Fac"].default_value = u_rot_ref
    bg_ref_sanc.inputs["Strength"].default_value = lerp(1.32, 0.88, u_ec)
    update_shared_world_sky_cam(
        sky_nodes,
        c0=(lerp(1.00, 0.032, u_ec), lerp(0.50, 0.082, u_ec), lerp(0.44, 0.300, u_ec)),
        c1=(lerp(0.98, 0.016, u_ec), lerp(0.56, 0.042, u_ec), lerp(0.68, 0.170, u_ec)),
        c2=(lerp(0.54, 0.007, u_ec), lerp(0.50, 0.018, u_ec), lerp(0.84, 0.088, u_ec)),
        c3=(lerp(0.13, 0.003, u_ec), lerp(0.26, 0.009, u_ec), lerp(0.66, 0.042, u_ec)),
        cloud_body=(lerp(0.92, 0.08, u_ec), lerp(0.70, 0.12, u_ec), lerp(0.80, 0.28, u_ec)),
        cloud_rim=(lerp(1.00, 0.10, u_ec), lerp(0.88, 0.14, u_ec), lerp(0.72, 0.32, u_ec)),
        cloud_str=lerp(0.42, 0.22, u_ec),
        corona_fac=1.0 - u_ec,
        bg_strength=lerp(1.32, 1.20, u_ec),
    )

    L_WORLD_DAWN_SUN.hide_render = (u_ec >= 0.99)
    L_WORLD_DAWN_SUN.data.energy = lerp(3.20, 0.0, u_ec)
    L_WORLD_DAWN_SUN.data.color = (1.0, lerp(0.74, 0.42, u_ec), lerp(0.52, 0.62, u_ec))
    L_WORLD_MOON.hide_render = (u_ec <= 0.01)
    L_WORLD_MOON.data.energy = lerp(0.0, 2.6, u_ec)

    if is_rooftop_vis:
        if _dawn_bounce_light:
            _dawn_bounce_light.energy = lerp(260.0, 48.0, u_ec)
        if _dawn_sil_bsdf:
            _dawn_sil_bsdf.inputs["Emission Strength"].default_value = lerp(0.36, 0.02, u_sil_dark)
        if _dawn_sil_brick:
            _dawn_sil_brick.inputs["Color1"].default_value = (lerp(0.50, 0.030, u_sil_dark), lerp(0.40, 0.032, u_sil_dark), lerp(0.56, 0.088, u_sil_dark), 1.0)
            _dawn_sil_brick.inputs["Color2"].default_value = (lerp(0.60, 0.042, u_sil_dark), lerp(0.48, 0.044, u_sil_dark), lerp(0.64, 0.115, u_sil_dark), 1.0)
            _dawn_sil_brick.inputs["Mortar"].default_value = (lerp(0.42, 0.020, u_sil_dark), lerp(0.34, 0.022, u_sil_dark), lerp(0.48, 0.064, u_sil_dark), 1.0)
        if _dawn_nb_bsdf:
            _dawn_nb_bsdf.inputs["Emission Strength"].default_value = lerp(0.26, 0.02, u_sil_dark)
        if _dawn_nb_brick:
            _dawn_nb_brick.inputs["Color1"].default_value = (lerp(0.48, 0.032, u_sil_dark), lerp(0.40, 0.030, u_sil_dark), lerp(0.54, 0.088, u_sil_dark), 1.0)
            _dawn_nb_brick.inputs["Color2"].default_value = (lerp(0.62, 0.046, u_sil_dark), lerp(0.52, 0.042, u_sil_dark), lerp(0.64, 0.115, u_sil_dark), 1.0)
            _dawn_nb_brick.inputs["Mortar"].default_value = (lerp(0.28, 0.018, u_sil_dark), lerp(0.24, 0.018, u_sil_dark), lerp(0.34, 0.056, u_sil_dark), 1.0)

    if is_rot_vis:
        # ACT II V11 ANTI-JJ: Steady luminous architectural lighting in Rotunda (em=0.74 -> legible monoliths, ZERO strobe!)
        rot_info["cal_em_val"].outputs[0].default_value = 0.74
        rot_info["cove_blue_bsdf"].inputs["Emission Strength"].default_value = 2.45
        rot_info["cove_rose_bsdf"].inputs["Emission Strength"].default_value = 2.35
        rot_info["floor_glow_b_bsdf"].inputs["Emission Strength"].default_value = 1.65
        rot_info["floor_glow_r_bsdf"].inputs["Emission Strength"].default_value = 1.65
        for _rs in rot_info["rot_spots"]:
            _rs["light"].energy = _rs["base_energy"]

    if is_vault_vis:
        # ACT II V8 ANTI-JJ: Calm sequential architectural awakening in Kanji Cathedral (ZERO Gaussian strobe pulse!)
        _v_peaks = (33.44, 34.40, 35.36)
        for _zi in range(3):
            _tp = _v_peaks[_zi]
            _u_aw = smootherstep((t - (_tp - 0.30)) / 0.55)
            vault_info["vault_cove_bsdfs"][_zi].inputs["Emission Strength"].default_value = lerp(1.35, 2.25 + 0.12 * _zi, _u_aw)
            vault_info["vault_spots"][_zi].energy = lerp(200.0, 310.0 + 20.0 * _zi, _u_aw)

    if t < 25.10:
        L_TYPO_KEY.location = (-3.8, 3.2, -2.2)
        L_TYPO_KEY.data.energy  = lerp(95.0, 310.0, u_ec)
        L_TYPO_KEY.data.color   = (lerp(1.0, 0.92, u_ec), lerp(0.88, 0.96, u_ec), lerp(0.76, 1.0, u_ec))
        L_TYPO_RIM.data.energy  = lerp(55.0, 66.0, u_ec)
        L_TYPO_RIM.data.color   = (lerp(0.76, 1.0, u_ec), lerp(0.88, 0.34, u_ec), lerp(1.0, 0.66, u_ec))
        L_TYPO_WARM.data.energy = 0.0
    else:
        is_sanc = (t >= 35.60)
        is_crim = (31.04 <= t < 32.94)  # Warm coral-rose rim emphasis on L08 ("okotte / naite iku no")
        L_TYPO_KEY.location = (-2.4, 3.2, -2.2) if is_crim else (-3.8, 3.2, -2.2)
        L_TYPO_KEY.data.energy  = 340.0 if is_crim else (320.0 if is_sanc else 310.0)
        L_TYPO_KEY.data.color   = (0.98, 0.94, 0.96) if is_crim else (0.92, 0.96, 1.0)
        L_TYPO_RIM.data.energy  = 95.0 if is_crim else (68.0 if is_sanc else 66.0)
        L_TYPO_RIM.data.color   = (1.0, 0.38, 0.64) if is_crim else (1.0, 0.34, 0.66)
        L_TYPO_WARM.data.energy = 0.0

    # Camera Transition Veil: ZERO mid-Act cut flash! Full opaque nocturnal cross-veil 39.95..40.20s (solid va=1.00 @ 40.17..40.20s) to Act III!
    if t >= 39.95:
        va = smootherstep((t - 39.95) / 0.22) if t < 40.17 else 1.00
        v_rad_on.outputs[0].default_value = 0.0
        v_em.inputs["Strength"].default_value = 0.72
        v_al.outputs[0].default_value = va
        veil_quad.hide_render = (va < 0.005)
    else:
        veil_quad.hide_render = True
        v_al.outputs[0].default_value = 0.0

    # Diegetic Architectural MV Video Playback, Zero-Gravity Drift & Real 3D Fluid Update
    if is_rooftop_vis:
        if not skip_tex:
            set_clip_tex(bb_roof_left,  "act2_1", max(0.0, t - 22.20))
            set_clip_tex(bb_roof_right, "act2_1", max(0.0, t - 22.20 + 0.8))
        # EXACT Act I t_ref=17.72 -> 100% seamless butterfly wing & position continuity across Act I -> Act II!
        animate_mv_butterflies(roof_butterflies, t, t_ref=17.72)
        if not skip_zg:
            animate_rooftop_zero_g(roof_zero_g, t)
    if is_rot_vis:
        if not skip_tex:
            set_clip_tex(bb_rot_W,  "act2_2", max(0.0, t - 25.12) + 1.65)
            set_clip_tex(bb_rot_E,  "act2_3", max(0.0, t - 28.00))
            set_clip_tex(bb_rot_NW, "act2_4", max(0.0, t - 30.00))
        if not skip_zg:
            animate_rotunda_zero_g(rot_info["zero_g_rot"], t)
    if is_vault_vis:
        if not skip_tex:
            set_clip_tex(bb_sanc_R, "act2_5", max(0.0, t - 35.00))
        animate_mv_butterflies(sanc_butterflies, t, t_ref=35.00)
        if not skip_zg:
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
    imgs = sorted(fn for fn in os.listdir(folder) if fn.endswith((".png", ".jpg")))
    base_t = time.time() - len(imgs) - 5.0
    for idx_m, fn in enumerate(imgs):
        fp = os.path.join(folder, fn)
        ts_m = base_t + idx_m
        try: os.utime(fp, (ts_m, ts_m))
        except OSError: pass

GALLERY = [
    (23.52, "01_23.52s_L04_rooftop_sonnakao_kiraida.png"),
    (24.80, "02_24.80s_oculus_panoramic_skyline.png"),
    (26.50, "03_26.50s_L05_rotunda_shinjite.png"),
    (28.38, "04_28.38s_L06_crescent_sonnano_kitto.png"),
    (30.14, "05_30.14s_L07_mezzanine_korekara.png"),
    (32.04, "06_32.04s_L08_portal_okotte_naite.png"),
    (33.46, "07_33.46s_L09a_cathedral_soredemo.png"),
    (34.41, "08_34.41s_L09b_cathedral_low_itsuka.png"),
    (35.38, "09_35.38s_L09c_cathedral_left_bokura.png"),
    (36.70, "10_36.70s_L10a_sanctuary_wakariaeru.png"),
    (38.30, "11_38.30s_L10b_orbit_drop_shinjiteru.png"),
    (39.54, "12_39.54s_macro_splash_crown.png"),
    (40.00, "13_40.00s_macro_worthington_ripples.png"),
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
        print(f"=== ACT II V12 FPV BOLT-CAM, DYNAMIC LENS & CONNECTED 3D WORLD PROBE (FPS={FPS}) ===", flush=True)
        all_ok = True

        # 1. SEAMS, ZERO-CUT MOTION, BANKED CORKSCREW OCULUS BRIDGE, SOUTH-RIM SPLASH & UNIDIRECTIONAL CATHEDRAL AUDIT
        p0, l0, r0, m0 = eval_act2_camera(ACT2_START, fr_int=0)
        act1_seam_err = (p0 - Vector(ACT1_SEAM_END_POS)).length + (l0 - Vector(ACT1_SEAM_END_LOOK)).length + abs(r0) + abs(m0 - ACT1_SEAM_END_LENS)
        max_spd = 0.0; max_spd_t = ACT2_START
        max_roll = 0.0
        max_roll_read = 0.0
        rot_r_max = 0.0
        vault_x_max = 0.0
        seam_jolt_ang = 0.0; seam_jolt_t = ACT2_START
        rot_peak_ang = 0.0; rot_peak_t = 25.68
        rot_cum_yaw = 0.0
        max_lens_rate = 0.0; prev_lens_v = None
        rot_z_min, rot_z_max = 999.0, -999.0
        cat_z_min, cat_z_max = 999.0, -999.0
        oculus_cross_r = 99.0; oculus_cross_t = 25.42; oculus_best_dz = 99.0
        bridge_min_pitch = 90.0; bridge_max_shutter = 0.0
        hang_apex_z = -99.0; hang_max_dp = 0.0
        sanc_splash_max_dyaw = 0.0; sanc_splash_min_fwdy = 99.0
        rot_read_min_pitch = 90.0; rot_read_max_pitch = -90.0
        cat_dx_reversals = 0
        prev_cat_x = None
        prev_p = None
        prev_fwd_v = None
        prev_pitch_v = None
        prev_rot_yaw = None
        prev_sanc_yaw = None
        for fr_v in range(0, TOTAL_FRAMES + 1):
            t_v = ACT2_START + fr_v / float(FPS)
            p_v, l_v, r_v, f_v = eval_act2_camera(t_v, fr_int=fr_v)
            fwd_v = (l_v - p_v).normalized()
            pitch_v = math.degrees(math.asin(max(-1.0, min(1.0, fwd_v.z))))
            yaw_all = math.degrees(math.atan2(fwd_v.x, fwd_v.y))
            if abs(r_v) > max_roll:
                max_roll = abs(r_v)
            if any((_b[7] + _b[10]) <= t_v <= (_b[8] - _b[11]) for _b in ACT2_BEATS):
                max_roll_read = max(max_roll_read, abs(r_v))
            if prev_lens_v is not None:
                # Log-space optical zoom speed check (blocks 1-2 frame JJ lens spikes while allowing smooth swoop pulls!)
                lr_v = abs(math.log(max(1.0, f_v) / max(1.0, prev_lens_v))) * float(FPS)
                if lr_v > max_lens_rate:
                    max_lens_rate = lr_v
            prev_lens_v = f_v
            if prev_p is not None:
                spd = (p_v - prev_p).length * float(FPS)
                if spd > max_spd:
                    max_spd = spd; max_spd_t = t_v
                ang_v = math.degrees(prev_fwd_v.angle(fwd_v)) * float(FPS)
                if t_v <= 22.40 + 1e-4 and ang_v > seam_jolt_ang:
                    seam_jolt_ang = ang_v; seam_jolt_t = t_v
                if 25.68 <= t_v <= 31.50 + 1e-4 and ang_v > rot_peak_ang:
                    rot_peak_ang = ang_v; rot_peak_t = t_v
                if 24.42 <= t_v <= 24.80 and prev_pitch_v is not None:
                    dp_v = abs(pitch_v - prev_pitch_v) * float(FPS)
                    if dp_v > hang_max_dp: hang_max_dp = dp_v
            if 24.50 <= t_v <= 24.88:
                hang_apex_z = max(hang_apex_z, float(p_v.z))
            if t_v >= 38.90:
                sanc_splash_min_fwdy = min(sanc_splash_min_fwdy, float(fwd_v.y))
                if prev_sanc_yaw is not None:
                    dy_s = abs(((yaw_all - prev_sanc_yaw + 180.0) % 360.0) - 180.0) * float(FPS)
                    if dy_s > sanc_splash_max_dyaw: sanc_splash_max_dyaw = dy_s
                prev_sanc_yaw = yaw_all
            prev_p = p_v
            prev_fwd_v = fwd_v
            prev_pitch_v = pitch_v

            if 24.42 <= t_v <= 25.68:
                bridge_min_pitch = min(bridge_min_pitch, pitch_v)
                dz_oc = abs(float(p_v.z) - 16.65)
                if dz_oc < oculus_best_dz:
                    oculus_best_dz = dz_oc
                    oculus_cross_r = math.hypot(p_v.x, p_v.y - ROT_CY_W)
                    oculus_cross_t = t_v
                eval_dynamic_props(fr_v, skip_tex=True, skip_fluid=True, skip_zg=True)
                bridge_max_shutter = max(bridge_max_shutter, float(scene.render.motion_blur_shutter))

            if 25.68 <= t_v <= 31.50 + 1e-4:
                yaw_v = yaw_all
                if prev_rot_yaw is not None:
                    dyaw = (yaw_v - prev_rot_yaw + 180.0) % 360.0 - 180.0
                    rot_cum_yaw += abs(dyaw)
                prev_rot_yaw = yaw_v
            if (25.68 <= t_v <= 27.22) or (27.66 <= t_v <= 29.02) or (29.40 <= t_v <= 30.84):
                rot_read_min_pitch = min(rot_read_min_pitch, pitch_v)
                rot_read_max_pitch = max(rot_read_max_pitch, pitch_v)
            if 25.68 <= t_v <= 32.70:
                rot_z_min = min(rot_z_min, float(p_v.z))
                rot_z_max = max(rot_z_max, float(p_v.z))
                if t_v < 32.10:
                    rot_r_max = max(rot_r_max, math.hypot(p_v.x, p_v.y - ROT_CY_W))
            if 32.85 <= t_v <= 35.86:
                vault_x_max = max(vault_x_max, abs(p_v.x))
            if 33.20 <= t_v <= 35.65:
                cat_z_min = min(cat_z_min, float(p_v.z))
                cat_z_max = max(cat_z_max, float(p_v.z))
            if 32.80 <= t_v <= 35.86:
                if prev_cat_x is not None and (p_v.x - prev_cat_x) > 0.015:
                    cat_dx_reversals += 1
                prev_cat_x = float(p_v.x)

        # Bridge 2 raycast collision audit (24.44..25.78s): verify camera trajectory NEVER pierces DawnDeck/Parapet/Fence/Oculus Steel!
        bridge_hit_info = None
        _f_b0 = max(0, int(round((24.44 - ACT2_START) * FPS)))
        _f_b1 = min(TOTAL_FRAMES, int(round((25.78 - ACT2_START) * FPS)))
        eval_dynamic_props(int(round((25.10 - ACT2_START) * FPS)), skip_tex=True, skip_fluid=True, skip_zg=True)
        bpy.context.view_layer.update()
        _dg_bridge = bpy.context.evaluated_depsgraph_get()
        for fr_d in range(_f_b0, _f_b1):
            t_d0 = ACT2_START + fr_d / float(FPS)
            t_d1 = ACT2_START + (fr_d + 1) / float(FPS)
            p_d0, _, _, _ = eval_act2_camera(t_d0, fr_int=fr_d)
            p_d1, _, _, _ = eval_act2_camera(t_d1, fr_int=fr_d + 1)
            seg_v = p_d1 - p_d0
            seg_len = seg_v.length
            if seg_len > 1e-4:
                hit_ok, _, _, _, hit_obj, _ = scene.ray_cast(_dg_bridge, p_d0, seg_v / seg_len, distance=seg_len + 0.25)
                if hit_ok and hit_obj and any(k in hit_obj.name for k in ("DawnDeck", "DawnParapet", "DawnFence", "CalHallSteelRibs", "CalHallWallBody")):
                    bridge_hit_info = f"{hit_obj.name}@{t_d0:.2f}s"
                    break

        # Verify DawnTokyoHorizon sits strictly outside Rotunda north wall (Y_min > 215m), panoramic X span >= 220m & grounded deep (Z_min <= -4m)!
        _hor_obj = bpy.data.objects.get("DawnTokyoHorizon")
        _hor_pts = _world_verts(_hor_obj) if _hor_obj else []
        hor_ymin = min((p.y for p in _hor_pts), default=999.0)
        hor_zmin = min((p.z for p in _hor_pts), default=-99.0)
        hor_xspan = (max((p.x for p in _hor_pts), default=0.0) - min((p.x for p in _hor_pts), default=0.0)) if _hor_pts else 0.0
        _nbl_pts = _world_verts(bpy.data.objects.get("Act2RoofBldgL")) if bpy.data.objects.get("Act2RoofBldgL") else []
        _nbr_pts = _world_verts(bpy.data.objects.get("Act2RoofBldgR")) if bpy.data.objects.get("Act2RoofBldgR") else []
        nb_zmin = max(min((p.z for p in _nbl_pts), default=-99.0), min((p.z for p in _nbr_pts), default=-99.0))

        # Verify Rotunda top (Z=17.4m) NEVER peeks above bottom of camera frame during L04 (22.20..24.44s) despite cal_root continuously ON!
        rot_peek_l04 = False
        _rot_top_pts = [Vector((22.0 * math.sin(math.radians(a)), ROT_CY_W + 22.0 * math.cos(math.radians(a)), 17.40)) for a in range(-75, 76, 15)]
        for _tl4 in (22.20, 23.00, 23.80, 24.44):
            _fl4 = int(round((_tl4 - ACT2_START) * FPS))
            eval_dynamic_props(_fl4, skip_tex=True, skip_fluid=True, skip_zg=True)
            bpy.context.view_layer.update()
            for _rtp in _rot_top_pts:
                _co_rt = world_to_camera_view(scene, cam_obj, _rtp)
                if _co_rt.z > 0.5 and 0.0 <= _co_rt.x <= 1.0 and _co_rt.y >= 0.0:
                    # Confirm DawnParapet/DawnDeck occludes it from camera if above v=0
                    _dg_l4 = bpy.context.evaluated_depsgraph_get()
                    _cp_l4 = eval_act2_camera(_tl4)[0]
                    _rv_l4 = _rtp - _cp_l4
                    _hk4, _, _, _, _ho4, _ = scene.ray_cast(_dg_l4, _cp_l4, _rv_l4 / _rv_l4.length, distance=_rv_l4.length - 0.5)
                    if not (_hk4 and _ho4 and any(k in _ho4.name for k in ("DawnDeck", "DawnParapet", "DawnSupportTower"))):
                        rot_peek_l04 = True
                        break
            if rot_peek_l04:
                break

        # Verify 0 Hard Cuts (0 CONSTANT keyframes on camera) & exact 0.680 Act III veil!
        const_kps = 0
        for _ao in (cam_obj, cam_data):
            if _ao.animation_data and _ao.animation_data.action:
                for _fc in _ao.animation_data.action.fcurves:
                    for _kp in _fc.keyframe_points:
                        if _kp.interpolation == 'CONSTANT':
                            const_kps += 1
        eval_dynamic_props(int(round((40.17 - ACT2_START) * FPS)), skip_tex=True, skip_fluid=True, skip_zg=True)
        act3_veil_4017 = float(v_al.outputs[0].default_value)
        eval_dynamic_props(TOTAL_FRAMES, skip_tex=True, skip_fluid=True, skip_zg=True)
        act3_veil_a = float(v_al.outputs[0].default_value)
        act3_veil_s = float(v_em.inputs["Strength"].default_value)
        act3_seam_ok = (act3_veil_4017 >= 0.99 and abs(act3_veil_a - 1.00) <= 0.01 and abs(act3_veil_s - 0.72) <= 0.02)

        ok_motion = (
            act1_seam_err <= 0.001
            and const_kps == 0 and act3_seam_ok
            and max_spd <= 52.0 and max_roll <= 14.5 and max_roll_read <= 4.5
            and rot_r_max < 18.0 and vault_x_max < 10.5
            and cat_dx_reversals == 0
            and seam_jolt_ang <= 40.0
            and rot_peak_ang <= 165.0 and rot_cum_yaw <= 300.0
        )
        print(
            f"[AUDIT_CONNECTED_MOTION] cuts={const_kps} Act1_seam={act1_seam_err:.4f}m seam_jolt={seam_jolt_ang:.1f}d/s(<=40) "
            f"| max_spd={max_spd:.1f}m/s(@{max_spd_t:.2f}s, <=52) roll(all={max_roll:.1f}d<=14.5, read={max_roll_read:.1f}d<=4.5) "
            f"| rotR={rot_r_max:.2f}m(<18) vaultX={vault_x_max:.2f}m(<10.5) cat_rev={cat_dx_reversals} "
            f"| rot_peak={rot_peak_ang:.1f}d/s(<=165) rot_yaw={rot_cum_yaw:.1f}d | Act3_veil={act3_veil_a:.3f} -> {'PASS' if ok_motion else 'FAIL'}",
            flush=True,
        )
        # V10 Arch/Horizon/Hang-Time/Splash Forensic Checks:
        _fl_o = bpy.data.objects.get("Act2ContinuousFloor")
        outside_floor_exposed = any(
            (p.y < 153.35 and math.hypot(p.x, p.y - ROT_CY_W) > 22.85)
            for p in (_world_verts(_fl_o) if _fl_o else [])
        )
        _rd_o = bpy.data.objects.get("CalHallRoofDeck")
        _rd_rs = [math.hypot(p.x, p.y - ROT_CY_W) for p in (_world_verts(_rd_o) if _rd_o else [])]
        rotunda_roof_sealed = bool(_rd_rs and min(_rd_rs) <= 9.15 and max(_rd_rs) >= 22.70)
        vestibule_sealed = ("CalHallVestibuleCollar" in bpy.data.objects)
        eval_dynamic_props(int(round((24.30 - ACT2_START) * FPS)), skip_tex=True, skip_fluid=True, skip_zg=True)
        sil_dark_2430 = float(_dawn_sil_bsdf.inputs["Emission Strength"].default_value) if _dawn_sil_bsdf else 0.0
        eval_dynamic_props(int(round((25.65 - ACT2_START) * FPS)), skip_tex=True, skip_fluid=True, skip_zg=True)
        rot_ref_2565 = float(mix_sanc_ref.inputs["Fac"].default_value)
        rotunda_ref_indigo = (rot_ref_2565 >= 0.98)

        # V11b Frustum Bottom Audit (24.40..25.20s): verify 0 DawnTokyoHorizon base vertices ever float inside viewport (v >= 0.0)!
        _hor_bot_pts = [p for p in _hor_pts if p.z <= hor_zmin + 0.25]
        hor_bot_in_frame = 0
        for _fr_hb in range(int(round((24.40 - ACT2_START) * FPS)), int(round((25.20 - ACT2_START) * FPS)) + 1):
            scene.frame_set(_fr_hb)
            bpy.context.view_layer.update()
            for _bp in _hor_bot_pts:
                _co_bp = world_to_camera_view(scene, cam_obj, _bp)
                if _co_bp.z > 0.5 and -0.05 <= _co_bp.x <= 1.05 and _co_bp.y >= 0.0:
                    hor_bot_in_frame += 1
                    break

        ok_oculus = (
            oculus_cross_r <= 5.80
            and bridge_min_pitch >= -46.0
            and bridge_max_shutter <= 0.10
            and (bridge_hit_info is None)
            and hor_ymin > 215.0 and hor_zmin <= -280.0 and hor_bot_in_frame == 0 and hor_xspan >= 220.0 and nb_zmin <= -8.0
            and sil_dark_2430 <= 0.05
            and (not rot_peek_l04)
            and (not outside_floor_exposed)
            and rotunda_roof_sealed and vestibule_sealed and rotunda_ref_indigo
            and hang_apex_z >= (ROOF_Z_OFFSET + 3.55) and hang_max_dp <= 75.0
            and sanc_splash_max_dyaw <= 85.0 and sanc_splash_min_fwdy >= 0.25
        )
        print(
            f"[AUDIT_OCULUS_BRIDGE] oculus_r={oculus_cross_r:.2f}m(@{oculus_cross_t:.2f}s, <=5.8m) "
            f"| hang(z={hang_apex_z:.2f}m,dp={hang_max_dp:.1f}d/s<=75) | dive_min_pitch={bridge_min_pitch:+.1f}d "
            f"| path_hit={bridge_hit_info} | hor(ymin={hor_ymin:.1f}m>215,zmin={hor_zmin:.1f}m<=-280,bot_vis={hor_bot_in_frame},xspan={hor_xspan:.0f}m>=220,sil2430={sil_dark_2430:.2f}) nb_z={nb_zmin:.1f}m "
            f"| floor_ext={outside_floor_exposed} roof_seal={rotunda_roof_sealed} vest={vestibule_sealed} ref_ind={rot_ref_2565:.2f} "
            f"| splash(dyaw={sanc_splash_max_dyaw:.1f}d/s<=85,fwdy={sanc_splash_min_fwdy:+.2f}) | rot_peek_L04={rot_peek_l04} "
            f"-> {'PASS' if ok_oculus else 'FAIL'}",
            flush=True,
        )
        if not (ok_motion and ok_oculus):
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
        mezz_occ_hits = []
        mezz_bg_cut_l05 = False
        drop_l10b_ov_hits = []
        for _b in ACT2_BEATS:
            p_ent, t_hold = _b[0], _b[1]
            t_min_b, t_max_b, sty_b, ed_b, xd_b, cfg_b = _b[7], _b[8], _b[9], _b[10], _b[11], _b[12]
            lbl = p_ent["root"].name.replace("Sculpt3D_", "")
            t_all_set = t_min_b + ed_b
            full_hold = (t_max_b - xd_b) - t_all_set
            f_ent0 = max(0, int(round((t_min_b + 0.05 - ACT2_START) * FPS)))
            f_r0 = max(0, int(round((t_all_set - ACT2_START) * FPS)))
            f_r1 = min(TOTAL_FRAMES, int(round((t_max_b - xd_b - ACT2_START) * FPS)))
            # V12.1 Full-Exit Smear & Symmetric Text-Normal View Angle Audit through FULL exit (t_max)!
            f_r1_ext = min(TOTAL_FRAMES, int(round((t_max_b - 0.30 * xd_b - ACT2_START) * FPS)))
            f_exit_end = min(TOTAL_FRAMES, int(round((t_max_b - ACT2_START) * FPS)))
            u_lo, u_hi, v_lo, v_hi = 9.0, -9.0, 9.0, -9.0
            sub_v_lo, sub_v_hi = 9.0, -9.0
            h_hold = 0.0
            max_smear = 0.0
            ent_smear = 0.0
            exit_smear = 0.0
            max_view_ang = 0.0
            max_ang = 0.0
            bb_ov_max = {}
            bb_far_note = {}
            prev_ctr = None
            prev_fwd = None
            for fr_r in range(f_ent0, max(f_r0, f_exit_end) + 1):
                t_r = ACT2_START + fr_r / float(FPS)
                in_ent_phase = (fr_r < f_r0)
                in_read_core = (f_r0 <= fr_r <= f_r1)
                in_margin_win = (f_r0 <= fr_r <= f_r1_ext)
                in_exit_phase = (fr_r > f_r1)
                eval_dynamic_props(fr_r, skip_tex=True, skip_fluid=(lbl != "L10b"))
                bpy.context.view_layer.update()
                cp_r, cl_r, _, _ = eval_act2_camera(t_r, fr_int=fr_r)
                fwd_r = (cl_r - cp_r).normalized()
                if in_read_core and prev_fwd is not None:
                    ang_r = math.degrees(prev_fwd.angle(fwd_r)) * float(FPS)
                    if ang_r > max_ang: max_ang = ang_r
                prev_fwd = fwd_r

                rom_pts = []
                for ce in p_ent["chars"]:
                    if (not ce["obj"].hide_render) and ce["obj"].scale.x > 0.05:
                        rom_pts.extend(_fast_bb_pts(ce["obj"]))
                sub_pts = _fast_bb_pts(p_ent["id_obj"]) if (p_ent.get("id_obj") and (not p_ent["id_obj"].hide_render)) else []
                rb = _bb2(_proj_uvz(rom_pts))
                sb = _bb2(_proj_uvz(sub_pts))
                if not rb:
                    prev_ctr = None
                    continue
                if in_margin_win:
                    u_lo = min(u_lo, rb[0]); u_hi = max(u_hi, rb[1])
                    v_lo = min(v_lo, rb[2]); v_hi = max(v_hi, rb[3])
                if in_read_core and sb:
                    sub_v_lo = min(sub_v_lo, sb[2]); sub_v_hi = max(sub_v_hi, sb[3])
                if in_read_core and (abs(t_r - t_hold) <= (0.75 / float(FPS)) or h_hold == 0.0):
                    h_hold = max(h_hold, rb[3] - rb[2])
                # Exact 3D Text Surface Normal Viewing Angle (front face = local -Y -> must stay <= 22.0 deg!)
                _txt_n = -(p_ent["root"].matrix_world.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
                _to_cam_v = (cp_r - p_ent["root"].matrix_world.translation).normalized()
                _vang = math.degrees(_txt_n.angle(_to_cam_v))
                if _vang > max_view_ang:
                    max_view_ang = _vang
                # Bug 1 Gate: 0% 2D overlap between L10b (Romaji + Subtitle) and falling Ruby Droplet / wake drops!
                if lbl == "L10b":
                    _drop_objs = [vault_info["drop_obj"]] + list(vault_info["wake_drops"])
                    for _do in _drop_objs:
                        if _do and (not _do.hide_render):
                            _dbb = _bb2(_proj_uvz(_fast_bb_pts(_do)))
                            if _dbb:
                                _pad_d = 0.012
                                _dbb_p = (_dbb[0] - _pad_d, _dbb[1] + _pad_d, _dbb[2] - _pad_d, _dbb[3] + _pad_d)
                                if _ov_area(rb, _dbb_p) > 1e-6 or (sb and _ov_area(sb, _dbb_p) > 1e-6):
                                    drop_l10b_ov_hits.append(f"{_do.name}@{t_r:.2f}s(rb={round(rb[1],2)}vs_d={round(_dbb[0],2)})")
                if in_read_core:
                    # Verify NO foreground Zero-G floating sheet crosses in front of active 3D lyrics!
                    _lyric_zmin = min((world_to_camera_view(scene, cam_obj, _p).z for _p in rom_pts), default=99.0)
                    _zg_list = roof_zero_g["sheets"] if (t_r < 25.00) else rot_info["zero_g_rot"]["sheets"]
                    for _zgo, _ in _zg_list:
                        if not _zgo.hide_render:
                            _zmw = _zgo.matrix_world
                            _zuvz = _proj_uvz([_zmw @ Vector(_c) for _c in _zgo.bound_box])
                            if _zuvz and min(_p[2] for _p in _zuvz) < _lyric_zmin + 0.5:
                                _zbb = _bb2(_zuvz)
                                if _ov_area(rb, _zbb) / max(1e-6, (rb[1] - rb[0]) * (rb[3] - rb[2])) > 0.005:
                                    zg_ov_hits.append(f"{lbl}@{t_r:.2f}s:{_zgo.name}")
                    # Verify 0% Mezzanine/Rotunda structural occlusion AND 0% background Mezzanine handrail line cutting L05!
                    if lbl in ("L05", "L06", "L07") and (fr_r == f_r0 or fr_r == f_r1 or (fr_r - f_r0) % 6 == 0):
                        _dg_mz = bpy.context.evaluated_depsgraph_get()
                        for ce in p_ent["chars"]:
                            if (not ce["obj"].hide_render) and ce["obj"].scale.x > 0.01:
                                _c_ctr = ce["obj"].matrix_world.translation
                                _rv = _c_ctr - cp_r
                                _rd = _rv.length
                                if _rd > 0.4:
                                    _h_ok, _, _, _, _h_ob, _ = scene.ray_cast(_dg_mz, cp_r, _rv / _rd, distance=_rd - 0.25)
                                    if _h_ok and _h_ob and any(k in _h_ob.name for k in ("CalHallSteelRibs", "CalHallWallBody", "CalHallCove")):
                                        mezz_occ_hits.append(f"{lbl}@{t_r:.2f}s:{_h_ob.name}")
                        if lbl == "L05":
                            # Project background Mezzanine handrail (R=20.0m, Z=11.55m) along L05 gaze azimuth -> must stay BELOW L05 Romaji!
                            _g_xy = Vector((fwd_r.x, fwd_r.y))
                            if _g_xy.length > 1e-4:
                                _g_xy.normalize()
                                _rail_pt = Vector((_g_xy.x * 20.0, ROT_CY_W + _g_xy.y * 20.0, 11.55))
                                _co_rl = world_to_camera_view(scene, cam_obj, _rail_pt)
                                if _co_rl.z > 0.5 and _co_rl.y > rb[2]:
                                    mezz_bg_cut_l05 = True
                # V12 Honest Fixed-Span 3-Point Text-Surface Smear Audit (rigid left + center + right phrase anchors x shutter, immune to stagger!)
                _xs_loc = [float(ce["obj"].location.x) for ce in p_ent["chars"]]
                _hw_loc = max(0.5, 0.5 * (max(_xs_loc) - min(_xs_loc))) if _xs_loc else 1.0
                _mw_p = p_ent["root"].matrix_world
                _anc_pts = [
                    _mw_p @ Vector((-_hw_loc, 0.0, 0.0)),
                    _mw_p @ Vector((0.0, 0.0, 0.0)),
                    _mw_p @ Vector((+_hw_loc, 0.0, 0.0)),
                ]
                _cur_uvs = []
                for _ap in _anc_pts:
                    _co_a = world_to_camera_view(scene, cam_obj, _ap)
                    if _co_a.z > 0.1:
                        _cur_uvs.append((_co_a.x, _co_a.y))
                sh_r = scene.render.motion_blur_shutter if scene.render.use_motion_blur else 0.0
                if prev_ctr is not None and len(prev_ctr) == len(_cur_uvs):
                    sm_r = max(
                        (math.hypot((cu[0] - pu[0]) * 1920.0, (cu[1] - pu[1]) * 1080.0) * sh_r for cu, pu in zip(_cur_uvs, prev_ctr)),
                        default=0.0,
                    )
                    if in_ent_phase:
                        if sm_r > ent_smear: ent_smear = sm_r
                    elif in_read_core:
                        if sm_r > max_smear: max_smear = sm_r
                    elif in_exit_phase:
                        if sm_r > exit_smear: exit_smear = sm_r
                prev_ctr = _cur_uvs

                if in_read_core:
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

            # Verify Opsi 3A subtitle enters early, trails Romaji briefly (u_out=0.35), and clears CLEANLY (u_out=0.90 <= 0.02)!
            fr_sub_early = max(0, int(round((t_min_b + 0.22 - ACT2_START) * FPS)))
            eval_dynamic_props(fr_sub_early, skip_tex=True, skip_fluid=True, skip_zg=True)
            sub_a_early = float(p_ent["id_val"].outputs[0].default_value) if p_ent.get("id_val") else 0.0
            fr_sub_late = min(TOTAL_FRAMES, int(round((t_max_b - xd_b * 0.65 - ACT2_START) * FPS)))
            eval_dynamic_props(fr_sub_late, skip_tex=True, skip_fluid=True, skip_zg=True)
            sub_a_late = float(p_ent["id_val"].outputs[0].default_value) if p_ent.get("id_val") else 0.0
            fr_sub_tail = min(TOTAL_FRAMES, int(round((t_max_b - xd_b * 0.10 - ACT2_START) * FPS)))
            eval_dynamic_props(fr_sub_tail, skip_tex=True, skip_fluid=True, skip_zg=True)
            sub_a_tail = 0.0 if (p_ent["root"].hide_render or (p_ent.get("id_obj") and p_ent["id_obj"].hide_render)) else (float(p_ent["id_val"].outputs[0].default_value) if p_ent.get("id_val") else 0.0)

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

            # Measure exact Unison Lockstep Exit Desync (<= 20ms AND ZERO subtitle/shadow ghost whenever Romaji scale <= 0.05!)
            _t_rf_h, _t_rl_h, _t_sb_h = None, None, None
            sub_ghost_hits = 0
            _n_ex_s = int(round(xd_b * 500)) + 2
            for _ks in range(_n_ex_s):
                _ts_e = (t_max_b - xd_b) + _ks * 0.002
                if _ts_e >= t_max_b:
                    _ts_e = t_max_b - 1e-4
                animate_sculpted_phrase(p_ent, _ts_e, style=sty_b, t_min=t_min_b, t_max=t_max_b, ent_dur=ed_b, exit_dur=xd_b, **cfg_b)
                _any_h = any(ce["obj"].hide_render for ce in p_ent["chars"])
                _all_h = all(ce["obj"].hide_render for ce in p_ent["chars"])
                _sub_h = bool(p_ent.get("id_obj") and p_ent["id_obj"].hide_render)
                _rom_max_sc = max((0.0 if ce["obj"].hide_render else float(ce["obj"].scale.x)) for ce in p_ent["chars"])
                if _rom_max_sc <= 0.05:
                    _id_vis = bool(p_ent.get("id_obj") and (not p_ent["id_obj"].hide_render))
                    _sh_vis = bool(p_ent.get("sh_obj") and (not p_ent["sh_obj"].hide_render))
                    if _id_vis or _sh_vis:
                        sub_ghost_hits += 1
                if _any_h and _t_rf_h is None: _t_rf_h = _ts_e
                if _all_h and _t_rl_h is None: _t_rl_h = _ts_e
                if _sub_h and _t_sb_h is None: _t_sb_h = _ts_e
            if _t_rf_h is None: _t_rf_h = t_max_b
            if _t_rl_h is None: _t_rl_h = t_max_b
            if _t_sb_h is None: _t_sb_h = t_max_b
            exit_desync_ms = max(abs(_t_rl_h - _t_rf_h), abs(_t_rl_h - _t_sb_h)) * 1000.0

            min_hold_req = 0.44 if lbl.startswith("L09") else 0.95
            ok_u = (u_lo >= 0.05 and u_hi <= 0.95)
            ok_v = (v_lo >= 0.20 and v_hi <= 0.90)
            ok_sub = (sub_v_lo >= 0.11)
            ok_h = (h_hold >= 0.090)
            ok_sm = (max_smear <= 4.5 and exit_smear <= 4.5 and ent_smear <= 4.5)
            ok_vang = (max_view_ang <= 22.0)
            ok_ang = (max_ang <= 55.0)
            ok_bb = (len(bb_ov_max) == 0)
            ok_drop = (len(drop_l10b_ov_hits) == 0) if lbl == "L10b" else True
            ok_hold = (full_hold >= min_hold_req)
            ok_sub3a = (sub_a_early >= 0.45 and sub_a_late >= 0.45 and sub_a_tail <= 0.02 and exit_desync_ms <= 20.0 and sub_ghost_hits == 0)
            ex_lbl = cfg_b.get("exit_style", "-")
            v_mid_b = 0.5 * (v_lo + v_hi)
            msg = (
                f"[{lbl:5s} read={t_all_set:5.2f}..{t_max_b-xd_b:5.2f}s hold={full_hold:.2f}s "
                f"{sty_b:12s}->{ex_lbl:14s}] "
                f"u[{u_lo:.2f},{u_hi:.2f}] v[{v_lo:.2f},{v_hi:.2f}](m={v_mid_b:.2f}) sub[{sub_v_lo:.2f},{sub_v_hi:.2f}] "
                f"H={h_hold*100:.1f}% sm={max_smear:3.1f}/{exit_smear:3.1f}/{ent_smear:3.1f}px vang={max_view_ang:4.1f}d(<=22) ang={max_ang:4.1f}d/s "
                f"sub3A=({sub_a_early:.2f},{sub_a_late:.2f},{sub_a_tail:.2f},d={exit_desync_ms:.0f}ms,gh={sub_ghost_hits}) kar={kar_delta:.2f}"
            )
            if lbl == "L10b":
                msg += f" drop_ov={len(drop_l10b_ov_hits)}"
            if bb_ov_max:
                msg += " bb_ov=" + str({k: f"{v*100:.0f}%" for k, v in bb_ov_max.items()})
            if bb_far_note:
                msg += " far_bokeh=" + str(bb_far_note)
            if not (ok_u and ok_v and ok_sub and ok_h and ok_sm and ok_vang and ok_ang and ok_bb and ok_drop and ok_hold and ok_sub3a and ok_kar):
                fails = [k for k, ok in (
                    ("u", ok_u), ("v", ok_v), ("sub", ok_sub), ("H", ok_h), ("smear", ok_sm), ("vang", ok_vang),
                    ("ang", ok_ang), ("bb", ok_bb), ("drop_ov", ok_drop), ("hold", ok_hold), ("sub3A", ok_sub3a), ("karaoke", ok_kar),
                ) if not ok]
                msg += f" !!FAIL:{','.join(fails)}!!"
                if lbl == "L10b" and drop_l10b_ov_hits:
                    msg += f" hits={drop_l10b_ov_hits[:3]}"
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
            ("DawnSupportTower",      "CalHallWallBody"),
            ("DawnSkybridgeSteel",    "CalHallWallBody"),
            ("CalHallVestibuleCollar", "VaultConcrete"),
            ("Act2RoofBldgL",         "CalHallSteelRibs"),
            ("Act2RoofBldgR",       "CalHallSteelRibs"),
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

        # 7. ACT II V9 ROTUNDA LEVELING, MEZZANINE CLEARANCE, VERTICAL SPAN & ANTI-JJ AUDIT
        rot_vspan = rot_z_max - rot_z_min
        cat_vspan = cat_z_max - cat_z_min
        ok_rot_mezz = (
            rot_read_min_pitch >= -12.0 and rot_read_max_pitch <= 16.0
            and rot_vspan >= 9.0 and cat_vspan >= 7.0
            and len(mezz_occ_hits) == 0
            and (not mezz_bg_cut_l05)
        )
        print(
            f"[AUDIT_ROTUNDA_LEVEL_MEZZ] L05..07_pitch=[{rot_read_min_pitch:+.1f}d,{rot_read_max_pitch:+.1f}d]([-12,+16]) "
            f"| rot_vspan={rot_vspan:.1f}m(>=9) cat_vspan={cat_vspan:.1f}m(>=7) "
            f"| mezz_lyric_ov={len(mezz_occ_hits)} mezz_bg_cut_L05={mezz_bg_cut_l05} -> {'PASS' if ok_rot_mezz else 'FAIL'}",
            flush=True,
        )
        if not ok_rot_mezz:
            all_ok = False

        zg_bounds_bad = []
        for _t_zg in (25.90, 27.06, 28.90, 30.64):
            _fr_zg = int(round((_t_zg - ACT2_START) * FPS))
            eval_dynamic_props(_fr_zg, skip_tex=True, skip_fluid=True)
            bpy.context.view_layer.update()
            for _zgo, _ in rot_info["zero_g_rot"]["sheets"]:
                _zpts = _world_verts(_zgo)
                _zr = max(math.hypot(p.x, p.y - ROT_CY_W) for p in _zpts)
                _zz = min(p.z for p in _zpts)
                if _zr >= 20.5 or _zz <= -2.0:
                    zg_bounds_bad.append(f"{_zgo.name}@{_t_zg:.2f}s(R={_zr:.1f},Z={_zz:.2f})")
        # Verify ZERO JJ blackout strobe in Rotunda + smooth dynamic log-space lens envelope (21.5..44mm, no 1-2f spikes!)
        eval_dynamic_props(int(round((28.88 - ACT2_START) * FPS)), skip_tex=True, skip_fluid=True)
        rot_cal_em = float(rot_info["cal_em_val"].outputs[0].default_value)
        _all_lenses = [eval_act2_camera(ACT2_START + fr_l / float(FPS))[3] for fr_l in range(0, TOTAL_FRAMES + 1)]
        _lens_min, _lens_max = min(_all_lenses), max(_all_lenses)
        # Verify Sanctuary L10a Calm Orbital Breath (36.20..37.34s <= 4.5 m/s!)
        l10a_max_spd = 0.0
        _prev_s = None
        for _fr_s in range(int(round((36.20 - ACT2_START) * FPS)), int(round((37.34 - ACT2_START) * FPS)) + 1):
            _ps, _, _, _ = eval_act2_camera(ACT2_START + _fr_s / float(FPS), fr_int=_fr_s)
            if _prev_s is not None:
                l10a_max_spd = max(l10a_max_spd, (_ps - _prev_s).length * float(FPS))
            _prev_s = _ps

        ok_v12_antijj = (
            len(zg_ov_hits) == 0
            and len(zg_bounds_bad) == 0
            and abs(rot_cal_em - 0.74) < 0.01
            and ("RotundaOculusMoon" in bpy.data.objects)
            and ("SancHorizonSilFar" in bpy.data.objects)
            and 21.5 <= _lens_min and _lens_max <= 44.5
            and max_lens_rate <= 6.5
            and l10a_max_spd <= 4.5
        )
        print(
            f"[AUDIT_V12_ANTI_JJ] zg_lyric_ov={len(zg_ov_hits)} {zg_ov_hits[:4]} | zg_bounds_bad={len(zg_bounds_bad)} {zg_bounds_bad[:3]} "
            f"| steady_rot_em={rot_cal_em:.2f}(0.74) | lens_env=[{_lens_min:.1f}..{_lens_max:.1f}mm] rate={max_lens_rate:.2f}/s(<=6.5) "
            f"| L10a_orbit={l10a_max_spd:.1f}m/s(<=4.5) -> {'PASS' if ok_v12_antijj else 'FAIL'}",
            flush=True,
        )
        if not ok_v12_antijj:
            all_ok = False

        print(f"=== ACT II V12 PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)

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
            fr = int(round((ts_s - ACT2_START) * FPS))
            eval_dynamic_props(fr)
            scene.render.filepath = out_p
            bpy.ops.render.render(write_still=True)
            rendered_n += 1
            print(f"ACT2_V12_HERO t={ts_s:5.2f}s -> {out_fn} ({time.time()-t0:.1f}s elapsed)", flush=True)
        normalize_monotonic_mtimes(HERO_DIR)
        print(f"ACT2_V12_HERO_DONE ({rendered_n}) in {time.time()-t0:.1f}s", flush=True)

    elif MODE == "seq":
        is_chunk = (FRAME_START is not None) or (FRAME_END is not None)
        if ONLY_SET is None and (not is_chunk) and (not SKIP_EXISTING):
            for fn in os.listdir(SEQ_DIR):
                if fn.endswith((".png", ".jpg")):
                    try: os.remove(os.path.join(SEQ_DIR, fn))
                    except OSError: pass
        step_uniform = max(1, int(round(FPS / SEQ_FPS)))
        f_lo = max(0, FRAME_START) if FRAME_START is not None else 0
        # Include TOTAL_FRAMES (exact 40.20s seam frame 540@30fps / 1080@60fps) matching render_master_full.py!
        f_hi = min(TOTAL_FRAMES, FRAME_END) if FRAME_END is not None else TOTAL_FRAMES
        frames = list(range(f_lo, f_hi + 1, step_uniform))
        t0 = time.time()
        rendered_n = 0
        skipped_n = 0
        print(f"[ACT2_SEQ] Uniform {SEQ_FPS} FPS (step={step_uniform}/{FPS}f, range={f_lo}..{f_hi}, ext={OUT_EXT}), total={len(frames)} frames, out={SEQ_DIR}", flush=True)
        for idx_s, fr in enumerate(frames):
            prefix = f"{fr + 1:03d}"
            if ONLY_SET is not None and prefix not in ONLY_SET:
                continue
            ts_s = ACT2_START + fr / float(FPS)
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
                print(f"[ACT2_SEQ] rendered={rendered_n} skipped={skipped_n} total={len(frames)} ({prefix} {ts_s:.2f}s) | {el:.1f}s elapsed", flush=True)
        if not is_chunk:
            normalize_monotonic_mtimes(SEQ_DIR)
        print(f"ACT2_SEQ_DONE rendered={rendered_n} skipped={skipped_n} in {(time.time()-t0)/60:.2f}m", flush=True)
