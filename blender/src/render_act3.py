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
    animate_sunset_roof,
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
# BUILD ALL 3 ACT III V4 ENVIRONMENTS + NATIVE 3D APPLE MUSIC SING LYRICS (L11 & L13 + OPSI B)
# ---------------------------------------------------------------------------
_am_def_k = 1316 if 1316 in AM_SING_KEYS else (AM_SING_KEYS[0] if AM_SING_KEYS else None)
am_init_p = os.path.join(AM_SING_DIR, f"am_{_am_def_k:04d}.jpg") if _am_def_k is not None else os.path.join(TEX_DIR, "am_base_hd.png")

z6_am   = build_apple_music_studio(col, CC0_DIR, TEX_DIR)
z7_sun  = build_sunset_rooftop_fall(col, CC0_DIR, TEX_DIR)
z8_room = build_dark_teal_bedroom_sanctuary(col, CC0_DIR, TEX_DIR, MV_CLIPS_DIR, am_init_p)

def _make_am_3d_text_mesh(name, text_str, font_obj, font_size, col_target, parent, extrude=0.005):
    cv = bpy.data.curves.new(f"_TmpAM_{name}", type='FONT')
    cv.body = text_str
    cv.font = font_obj
    cv.size = font_size
    cv.align_x = 'LEFT'
    cv.align_y = 'BOTTOM_BASELINE'
    cv.extrude = extrude
    cv.bevel_depth = 0.0
    cv.resolution_u = 12
    tmp = bpy.data.objects.new(f"_TmpAMObj_{name}", cv)
    col_target.objects.link(tmp)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = tmp.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev)
    me.name = f"{name}_Mesh"
    col_target.objects.unlink(tmp)
    bpy.data.objects.remove(tmp)
    bpy.data.curves.remove(cv)
    o = bpy.data.objects.new(name, me)
    o.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    o.visible_shadow = False
    o.visible_diffuse = False
    link_obj(o, col_target)
    o.parent = parent
    xs = [v.co.x for v in me.vertices] if me.vertices else [0.0]
    w_span = max(0.02, max(xs) - min(xs))
    return o, w_span

def _make_am_emissive_mat(name, rgb=(0.95, 0.90, 0.95), emit_str=0.65):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.42
    bsdf.inputs["Specular IOR Level"].default_value = 0.08
    bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Emission Strength"].default_value = emit_str
    return mat, bsdf

def build_am_sing_3d_panel(name, col_target, parent, cx, y_front, cz, panel_w, panel_h,
                           jp_text, line1_words, line2_words, sub_id_text, next_preview_text,
                           t_vocal_start, t_vocal_end):
    """
    Native 3D Apple Music Sing Right-Pane Karaoke Rig (2 Official Fonts Only, ZERO PNG zip dependency!):
    - Works identically on Colab & local, and under motion_preview (skip_tex=True) AND colab_final!
    - Word-by-word karaoke lift + luminous glow synced 100% to data/lyrics.json + Opsi B Indonesian sub.
    - Auto-fits every line strictly inside the masked right-pane width with generous bezel margin.
    """
    root = bpy.data.objects.new(f"AM_Sing3D_{name}_Root", None)
    root.location = (cx, y_front, cz)
    link_obj(root, col_target)
    root.parent = parent

    s = panel_w / 2.05
    max_w = panel_w * 0.88
    x_left = -panel_w * 0.43

    # Subtle coral-pink vertical active bar on the left edge of the active lyric lines
    bm_bar = bmesh.new()
    bmesh.ops.create_cube(bm_bar, size=1.0, matrix=Matrix.Diagonal((0.026 * s, 0.010, 0.62 * s, 1.0)))
    m_bar = bpy.data.meshes.new(f"AM_Bar_{name}M"); bm_bar.to_mesh(m_bar); bm_bar.free()
    o_bar = bpy.data.objects.new(f"AM_Bar_{name}", m_bar)
    mat_bar, bs_bar = _make_am_emissive_mat(f"AM_BarMat_{name}", (1.00, 0.30, 0.56), 0.72)
    o_bar.data.materials.append(mat_bar)
    o_bar.location = (x_left - 0.085 * s, -0.004, 0.14 * s)
    o_bar.visible_shadow = False; o_bar.visible_diffuse = False
    link_obj(o_bar, col_target); o_bar.parent = root

    # 1. JP Original Lyric Header (ShipporiMincho-ExtraBold)
    o_jp, w_jp = _make_am_3d_text_mesh(f"AM_JP_{name}", jp_text, FONT_SERIF, 0.125 * s, col_target, root, extrude=0.004)
    mat_jp, bs_jp = _make_am_emissive_mat(f"AM_JPMat_{name}", (0.96, 0.88, 0.94), 0.62)
    o_jp.data.materials.append(mat_jp)
    sc_jp = min(1.0, max_w / max(1e-4, w_jp))
    o_jp.scale = (sc_jp, sc_jp, 1.0)
    o_jp.location = (x_left, -0.006, 0.58 * s)

    # 2. Hero Word-by-Word Karaoke Lines (PlusJakartaSans-ExtraBold)
    word_entries = []
    for li, (row_words, z_row) in enumerate(((line1_words, 0.25 * s), (line2_words, -0.07 * s))):
        row_objs = []
        gap = 0.078 * s
        raw_total = 0.0
        for wi, (w_txt, ws, we) in enumerate(row_words):
            ow, ww = _make_am_3d_text_mesh(f"AM_W_{name}_{li}_{wi}", w_txt, FONT_SANS, 0.248 * s, col_target, root, extrude=0.006)
            mw, bsw = _make_am_emissive_mat(f"AM_WMat_{name}_{li}_{wi}", (0.80, 0.70, 0.78), 0.52)
            ow.data.materials.append(mw)
            row_objs.append((ow, bsw, ww, ws, we))
            raw_total += ww + (gap if wi < len(row_words) - 1 else 0.0)
        row_sc = min(1.0, max_w / max(1e-4, raw_total))
        cur_x = x_left
        for ow, bsw, ww, ws, we in row_objs:
            ow.location = (cur_x, -0.008, z_row)
            ow.scale = (row_sc, row_sc, 1.0)
            word_entries.append({
                "obj": ow, "bsdf": bsw, "base_x": cur_x, "base_z": z_row,
                "base_sc": row_sc, "start": float(ws), "end": float(we),
            })
            cur_x += (ww + gap) * row_sc

    # 3. Opsi B: Clean Thin Indonesian Translation Line (PlusJakartaSans-ExtraBold)
    o_sub, w_sub = _make_am_3d_text_mesh(f"AM_SubID_{name}", sub_id_text, FONT_SANS, 0.122 * s, col_target, root, extrude=0.004)
    mat_sub, bs_sub = _make_am_emissive_mat(f"AM_SubIDMat_{name}", (0.88, 0.96, 1.00), 0.58)
    o_sub.data.materials.append(mat_sub)
    sc_sub = min(1.0, max_w / max(1e-4, w_sub))
    o_sub.scale = (sc_sub, sc_sub, 1.0)
    o_sub.location = (x_left, -0.006, -0.37 * s)

    # 4. Dim Upcoming Lyric Preview Line (classic Apple Music Sing visual depth!)
    o_nxt, w_nxt = _make_am_3d_text_mesh(f"AM_Next_{name}", next_preview_text, FONT_SANS, 0.145 * s, col_target, root, extrude=0.003)
    mat_nxt, bs_nxt = _make_am_emissive_mat(f"AM_NextMat_{name}", (0.64, 0.54, 0.66), 0.28)
    o_nxt.data.materials.append(mat_nxt)
    sc_nxt = min(1.0, max_w / max(1e-4, w_nxt))
    o_nxt.scale = (sc_nxt, sc_nxt, 1.0)
    o_nxt.location = (x_left, -0.005, -0.68 * s)

    return {
        "name": name, "root": root, "words": word_entries,
        "jp_obj": o_jp, "jp_bsdf": bs_jp,
        "sub_obj": o_sub, "sub_bsdf": bs_sub,
        "next_obj": o_nxt, "next_bsdf": bs_nxt,
        "bar_bsdf": bs_bar,
        "t_vocal_start": float(t_vocal_start), "t_vocal_end": float(t_vocal_end),
        "panel_bounds_local": (cx - panel_w * 0.50, cx + panel_w * 0.50, cz - panel_h * 0.50, cz + panel_h * 0.50),
        "scale_s": s,
    }

def animate_am_sing_3d_panel(panel, t):
    tv0, tv1 = panel["t_vocal_start"], panel["t_vocal_end"]
    s = panel["scale_s"]
    in_active = (tv0 - 0.12 <= t <= tv1 + 0.15)
    u_act = smootherstep((t - (tv0 - 0.12)) / 0.22) * (1.0 - 0.35 * smootherstep((t - tv1) / 0.30))

    panel["bar_bsdf"].inputs["Emission Strength"].default_value = lerp(0.55, 1.52, u_act)
    panel["jp_bsdf"].inputs["Emission Strength"].default_value  = lerp(0.56, 1.12, u_act)
    panel["sub_bsdf"].inputs["Emission Strength"].default_value = lerp(0.56, 1.26, u_act)
    panel["next_bsdf"].inputs["Emission Strength"].default_value = 0.28 + 0.08 * smootherstep((t - (tv1 - 0.65)) / 0.65)

    for we in panel["words"]:
        ws, wt = we["start"], we["end"]
        bs = we["bsdf"]
        ow = we["obj"]
        bsc = we["base_sc"]
        if t < ws - 0.04:
            # Crisp frosted pre-vocal state (ALWAYS legible, never blank!)
            bs.inputs["Base Color"].default_value = (0.82, 0.72, 0.80, 1.0)
            bs.inputs["Emission Color"].default_value = (0.82, 0.72, 0.80, 1.0)
            bs.inputs["Emission Strength"].default_value = 0.54
            ow.location.z = we["base_z"]
            ow.scale = (bsc, bsc, 1.0)
        elif t <= wt + 0.06:
            # Active sung word: Apple Music Sing luminous white lift + gentle scale pop!
            u_in = ease_out_expo(clamp01((t - (ws - 0.04)) / max(0.08, min(0.18, (wt - ws) * 0.45))))
            pulse = math.sin(math.pi * clamp01((t - ws) / max(0.10, wt - ws)))
            lift = (0.018 * u_in + 0.008 * pulse) * s
            sc_m = bsc * (1.0 + 0.045 * u_in + 0.015 * pulse)
            bs.inputs["Base Color"].default_value = (1.00, 0.99, 1.00, 1.0)
            bs.inputs["Emission Color"].default_value = (1.00, 0.98, 1.00, 1.0)
            bs.inputs["Emission Strength"].default_value = lerp(0.60, 1.78, u_in) + 0.14 * pulse
            ow.location.z = we["base_z"] + lift
            ow.scale = (sc_m, sc_m, 1.0)
        else:
            # Already sung word: settles cleanly into lit pearl-white!
            u_st = smootherstep(clamp01((t - wt) / 0.24))
            sc_m = bsc * lerp(1.045, 1.012, u_st)
            bs.inputs["Base Color"].default_value = (0.98, 0.96, 0.99, 1.0)
            bs.inputs["Emission Color"].default_value = (0.98, 0.95, 0.99, 1.0)
            bs.inputs["Emission Strength"].default_value = lerp(1.62, 1.24, u_st) if in_active else 0.92
            ow.location.z = we["base_z"] + lerp(0.018, 0.007, u_st) * s
            ow.scale = (sc_m, sc_m, 1.0)

am_panel_L11 = build_am_sing_3d_panel(
    "L11", typo_col, z8_room["bed_root"],
    cx=1.203, y_front=5.905, cz=2.636, panel_w=2.02, panel_h=2.02,
    jp_text="もう嫌だって 疲れたんだって",
    line1_words=[("Mou", 53.62, 54.14), ("iya", 54.14, 54.40), ("da tte", 54.40, 54.70)],
    line2_words=[("tsukareta", 54.70, 55.28), ("nda tte", 55.28, 56.14)],
    sub_id_text="Sudah muak, aku lelah katamu",
    next_preview_text="Gamushara ni sashinobeta",
    t_vocal_start=53.62, t_vocal_end=56.14,
)

am_panel_L13 = build_am_sing_3d_panel(
    "L13", typo_col, z8_room["sanc_root"],
    cx=0.178, y_front=6.775, cz=2.558, panel_w=2.14, panel_h=2.14,
    jp_text="もう嫌だって 疲れたよなんて",
    line1_words=[("Mou", 61.12, 61.56), ("iya", 61.56, 61.78), ("da tte", 61.78, 62.10)],
    line2_words=[("tsukareta", 62.10, 62.68), ("yo nante", 62.68, 63.50)],
    sub_id_text="\"Aku sudah muak, aku lelah\"",
    next_preview_text="Hontou wa boku mo iitai nda",
    t_vocal_start=61.12, t_vocal_end=63.50,
)

# ---------------------------------------------------------------------------
# CAMERA TRANSITION VEIL (CYCLES-CLEAN: Mode 0 Solid Seam, Mode 1 Sunset Radial Pulse, Mode 2 Wind-Ribbon Wipe!)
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
v_al  = vnt.nodes.new("ShaderNodeValue"); v_al.outputs[0].default_value = 0.0
v_mode = vnt.nodes.new("ShaderNodeValue"); v_mode.outputs[0].default_value = 0.0   # 0=solid, 1=sunset radial, 2=wind wipe
v_fill = vnt.nodes.new("ShaderNodeValue"); v_fill.outputs[0].default_value = 0.0

v_tc  = vnt.nodes.new("ShaderNodeTexCoord")
v_sep = vnt.nodes.new("ShaderNodeSeparateXYZ")
vnt.links.new(v_tc.outputs["Window"], v_sep.inputs["Vector"])

# Mode 1: Radial Warm Sunset Light Pulse centered on Play Pill (0.5, 0.5)
v_dx = vnt.nodes.new("ShaderNodeMath"); v_dx.operation = 'SUBTRACT'; v_dx.inputs[1].default_value = 0.5
v_dy = vnt.nodes.new("ShaderNodeMath"); v_dy.operation = 'SUBTRACT'; v_dy.inputs[1].default_value = 0.5
v_dx2 = vnt.nodes.new("ShaderNodeMath"); v_dx2.operation = 'MULTIPLY'
v_dy2 = vnt.nodes.new("ShaderNodeMath"); v_dy2.operation = 'MULTIPLY'
v_r2  = vnt.nodes.new("ShaderNodeMath"); v_r2.operation = 'ADD'
v_rad = vnt.nodes.new("ShaderNodeMath"); v_rad.operation = 'SQRT'
vnt.links.new(v_sep.outputs["X"], v_dx.inputs[0]); vnt.links.new(v_sep.outputs["Y"], v_dy.inputs[0])
vnt.links.new(v_dx.outputs["Value"], v_dx2.inputs[0]); vnt.links.new(v_dx.outputs["Value"], v_dx2.inputs[1])
vnt.links.new(v_dy.outputs["Value"], v_dy2.inputs[0]); vnt.links.new(v_dy.outputs["Value"], v_dy2.inputs[1])
vnt.links.new(v_dx2.outputs["Value"], v_r2.inputs[0]); vnt.links.new(v_dy2.outputs["Value"], v_r2.inputs[1])
vnt.links.new(v_r2.outputs["Value"], v_rad.inputs[0])
v_rad_mr = vnt.nodes.new("ShaderNodeMapRange"); v_rad_mr.clamp = True; v_rad_mr.interpolation_type = 'SMOOTHSTEP'
v_rad_mr.inputs["From Min"].default_value = 0.00; v_rad_mr.inputs["From Max"].default_value = 0.72
v_rad_mr.inputs["To Min"].default_value = 1.00;   v_rad_mr.inputs["To Max"].default_value = 0.08
vnt.links.new(v_rad.outputs["Value"], v_rad_mr.inputs["Value"])
v_rad_cov = vnt.nodes.new("ShaderNodeMath"); v_rad_cov.operation = 'MAXIMUM'; v_rad_cov.use_clamp = True
vnt.links.new(v_rad_mr.outputs["Result"], v_rad_cov.inputs[0]); vnt.links.new(v_fill.outputs[0], v_rad_cov.inputs[1])
v_sun_cr = vnt.nodes.new("ShaderNodeValToRGB"); v_sun_cr.color_ramp.interpolation = 'EASE'
v_sun_cr.color_ramp.elements[0].position = 0.00; v_sun_cr.color_ramp.elements[0].color = (1.00, 0.74, 0.48, 1.0)
vs1 = v_sun_cr.color_ramp.elements.new(0.45);    vs1.color = (1.00, 0.46, 0.36, 1.0)
v_sun_cr.color_ramp.elements[-1].position = 1.00; v_sun_cr.color_ramp.elements[-1].color = (0.88, 0.20, 0.36, 1.0)
vnt.links.new(v_rad.outputs["Value"], v_sun_cr.inputs["Fac"])
v_sun_em = vnt.nodes.new("ShaderNodeEmission"); v_sun_em.inputs["Strength"].default_value = 1.45
vnt.links.new(v_sun_cr.outputs["Color"], v_sun_em.inputs["Color"])

# Mode 2: Directional Vertical Wind-Ribbon Wipe (Nina Ai Coral <-> Pastel Mint streaks!)
v_wv = vnt.nodes.new("ShaderNodeTexWave")
v_wv.wave_type = 'BANDS'; v_wv.bands_direction = 'X'; v_wv.wave_profile = 'SIN'
v_wv.inputs["Scale"].default_value = 5.5; v_wv.inputs["Distortion"].default_value = 2.4; v_wv.inputs["Detail"].default_value = 2.0
vnt.links.new(v_tc.outputs["Window"], v_wv.inputs["Vector"])
v_wv_mr = vnt.nodes.new("ShaderNodeMapRange"); v_wv_mr.clamp = True; v_wv_mr.interpolation_type = 'SMOOTHSTEP'
v_wv_mr.inputs["From Min"].default_value = 0.22; v_wv_mr.inputs["From Max"].default_value = 0.78
v_wv_mr.inputs["To Min"].default_value = 0.38;   v_wv_mr.inputs["To Max"].default_value = 1.00
vnt.links.new(v_wv.outputs["Fac"], v_wv_mr.inputs["Value"])
v_wv_cov = vnt.nodes.new("ShaderNodeMath"); v_wv_cov.operation = 'MAXIMUM'; v_wv_cov.use_clamp = True
vnt.links.new(v_wv_mr.outputs["Result"], v_wv_cov.inputs[0]); vnt.links.new(v_fill.outputs[0], v_wv_cov.inputs[1])
v_wv_col = vnt.nodes.new("ShaderNodeMix"); v_wv_col.data_type = 'RGBA'
v_wv_col.inputs[6].default_value = (0.96, 0.34, 0.48, 1.0)
v_wv_col.inputs[7].default_value = (0.34, 0.92, 0.74, 1.0)
vnt.links.new(v_wv.outputs["Fac"], v_wv_col.inputs[0])
v_wv_em = vnt.nodes.new("ShaderNodeEmission"); v_wv_em.inputs["Strength"].default_value = 1.25
vnt.links.new(v_wv_col.outputs[2], v_wv_em.inputs["Color"])

# Select Mode 0 (solid), Mode 1 (sunset radial), or Mode 2 (wind wipe) cleanly!
v_is_m1 = vnt.nodes.new("ShaderNodeMath"); v_is_m1.operation = 'GREATER_THAN'; v_is_m1.inputs[1].default_value = 0.5
v_is_m2 = vnt.nodes.new("ShaderNodeMath"); v_is_m2.operation = 'GREATER_THAN'; v_is_m2.inputs[1].default_value = 1.5
vnt.links.new(v_mode.outputs[0], v_is_m1.inputs[0]); vnt.links.new(v_mode.outputs[0], v_is_m2.inputs[0])

v_em_01 = vnt.nodes.new("ShaderNodeMixShader")
vnt.links.new(v_is_m1.outputs["Value"], v_em_01.inputs["Fac"])
vnt.links.new(v_em.outputs["Emission"], v_em_01.inputs[1]); vnt.links.new(v_sun_em.outputs["Emission"], v_em_01.inputs[2])
v_em_all = vnt.nodes.new("ShaderNodeMixShader")
vnt.links.new(v_is_m2.outputs["Value"], v_em_all.inputs["Fac"])
vnt.links.new(v_em_01.outputs["Shader"], v_em_all.inputs[1]); vnt.links.new(v_wv_em.outputs["Emission"], v_em_all.inputs[2])

v_cov_01 = vnt.nodes.new("ShaderNodeMix"); v_cov_01.data_type = 'FLOAT'
vnt.links.new(v_is_m1.outputs["Value"], v_cov_01.inputs[0])
v_cov_01.inputs[2].default_value = 1.0
vnt.links.new(v_rad_cov.outputs["Value"], v_cov_01.inputs[3])
v_cov_all = vnt.nodes.new("ShaderNodeMix"); v_cov_all.data_type = 'FLOAT'
vnt.links.new(v_is_m2.outputs["Value"], v_cov_all.inputs[0])
vnt.links.new(v_cov_01.outputs[0], v_cov_all.inputs[2]); vnt.links.new(v_wv_cov.outputs["Value"], v_cov_all.inputs[3])

v_fac_fin = vnt.nodes.new("ShaderNodeMath"); v_fac_fin.operation = 'MULTIPLY'; v_fac_fin.use_clamp = True
vnt.links.new(v_al.outputs[0], v_fac_fin.inputs[0]); vnt.links.new(v_cov_all.outputs[0], v_fac_fin.inputs[1])

v_mx = vnt.nodes.new("ShaderNodeMixShader")
vnt.links.new(v_fac_fin.outputs["Value"], v_mx.inputs["Fac"])
vnt.links.new(v_tr.outputs["BSDF"], v_mx.inputs[1])
vnt.links.new(v_em_all.outputs["Shader"], v_mx.inputs[2])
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
    "am_in":    (0.70, 0.00, 0.84, 0.00),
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
            (40.20, (-3.65, -5.85, 1.98), 'am_glide'),
            (41.45, (-2.05, -4.25, 1.54), 'flow'),
            (42.85, (-0.70, -2.75, 1.36), 'am_settle'),
            (44.56, (_btn_p.x, -1.58, _btn_p.z + 0.04), 'am_settle'),
            (44.62, (_btn_p.x, -1.52, _btn_p.z + 0.04), 'flow'),
            (44.80, (_btn_p.x, -0.58, _btn_p.z + 0.01), 'am_snap'),   # V6 Screen-punch zoom straight into Play pill!
        ],
        "look": [
            (40.20, ( 0.15, 0.00, 1.18), 'am_glide'),
            (41.45, ( 0.04, 0.00, 1.24), 'flow'),
            (42.85, (_btn_p.x + 0.10, 0.00, _btn_p.z + 0.05), 'am_settle'),
            (44.56, (_btn_p.x, 0.00, _btn_p.z), 'am_settle'),
            (44.62, (_btn_p.x, 0.00, _btn_p.z), 'flow'),
            (44.80, (_btn_p.x, 0.00, _btn_p.z), 'am_snap'),
        ],
        "roll": [(40.20, -5.8, 'am_glide'), (41.45, -2.8, 'flow'), (42.85, -0.8, 'am_settle'), (44.80, 0.0, 'flow')],
        "lens": [
            (40.20, 23.0, 'am_drift'), (41.45, 28.5, 'am_drift'),
            (42.85, 38.0, 'am_out'),   (44.56, 52.0, 'am_drift'),
            (44.62, 53.0, 'am_in'),    (44.80, 78.0, 'am_in'),
        ],
        "tau": lambda t: 0.0 if t >= 44.20 else 0.040,
        "breath": lambda t: 0.0 if t >= 44.10 else 0.45,
        "bank": lambda t: 0.0,
    },
    {
        # V6 Sunset Rooftop: Calm medium-wide crane preserving lush Girl silhouette @ 46.80s (dist >= 5.2m, ang <= 13d)
        # -> 47.12..47.40s Parapet Pitch-Over Dive (pitch_drop >= 24d, banking -8.5d into Freefall wind-ribbon wipe!)
        "name": "S1_Sunset_Roof", "zone": "sun_roof", "t0": 44.80, "t1": 47.40,
        "pos": [
            (44.80, (-1.65, 93.40, 2.02), 'am_glide'),
            (45.55, (-1.30, 95.20, 2.25), 'am_glide'),   # Still 02: diamond chainlink foreground + Girl & Boy!
            (46.40, (-1.10, 96.35, 2.34), 'am_glide'),   # Glides cleanly +0.26m OVER 2.08m fence top rail!
            (46.80, (-1.05, 96.62, 2.36), 'am_settle'),  # Heroic medium distance (dist=5.45m, ang=11.5d -> non-thin silhouette!)
            (47.12, (-0.88, 97.20, 2.40), 'flow'),       # Launch smoothly toward right parapet edge (roof_dist >= 4.90m through 47.10s!)
            (47.40, ( 1.45, 101.05, 2.05), 'am_snap'),   # Pitch-over dive +1.16m over coping & +1.48m clear right of Girl!
        ],
        "look": [
            (44.80, ( 0.12, 100.40,  1.58), 'am_glide'),
            (45.55, ( 0.15, 101.40,  1.65), 'am_glide'),
            (46.40, ( 0.16, 101.85,  1.72), 'am_glide'),
            (46.80, ( 0.16, 101.90,  1.72), 'am_settle'),
            (47.12, ( 0.35, 102.20,  1.50), 'flow'),
            (47.40, ( 2.40, 106.80, -2.95), 'am_snap'),  # Steep -39 deg pitch-over into sunset sky!
        ],
        "roll": [(44.80, -2.0, 'am_glide'), (46.40, 1.0, 'am_glide'), (47.12, 1.5, 'flow'), (47.40, -8.5, 'am_snap')],
        "lens": [
            (44.80, 24.0, 'am_out'),   (45.55, 27.5, 'am_drift'),
            (46.40, 28.5, 'am_drift'), (46.80, 28.0, 'am_drift'),
            (47.12, 26.5, 'am_in'),    (47.40, 21.5, 'am_in'),
        ],
        "tau": lambda t: 0.012 if t >= 47.10 else 0.045,
        "breath": lambda t: 0.0 if t >= 47.10 else 0.45,
        "bank": lambda t: 0.0 if t >= 47.10 else 0.20,
    },
    {
        # V5 Freefall Together: 3D Corkscrew S-Dive & Sweeping Radial Dolly (fall_ang <= 25 deg <= 28 deg, 4.5-6.8 px/f flow!)
        "name": "S2_Freefall", "zone": "sun_fall", "t0": 47.40, "t1": 52.60,
        "pos": [
            (47.40, (-2.90, 209.60,  2.55), 'am_glide'),
            (48.60, (-1.60, 212.20,  0.85), 'am_glide'),
            (49.70, ( 2.10, 213.40, -0.75), 'am_glide'),
            (50.65, ( 2.35, 211.80, -1.55), 'am_glide'),   # Still 03: dramatic low-right embrace + rising petals!
            (51.65, ( 0.40, 210.40, -2.35), 'am_glide'),
            (52.60, (-1.95, 211.80, -2.10), 'flow'),
        ],
        "look": [
            (47.40, (0.00, 220.00,  0.10), 'am_glide'),
            (48.60, (0.00, 220.00,  0.04), 'am_glide'),
            (49.70, (0.00, 220.00, -0.02), 'am_glide'),
            (50.65, (0.00, 220.00, -0.06), 'am_glide'),
            (51.65, (0.00, 220.00, -0.14), 'am_glide'),
            (52.60, (0.00, 220.00, -0.20), 'flow'),
        ],
        "roll": [
            (47.40, -10.2, 'am_glide'), (48.60, -4.5, 'am_glide'),
            (49.70,   7.5, 'am_glide'), (50.65,  9.4, 'am_glide'),
            (51.65,   2.5, 'am_glide'), (52.60, -6.5, 'flow'),
        ],
        "lens": [
            (47.40, 22.5, 'am_drift'), (48.60, 29.0, 'am_drift'),
            (49.70, 35.0, 'am_drift'), (50.65, 30.5, 'am_drift'),
            (51.65, 25.5, 'am_drift'), (52.60, 23.0, 'am_drift'),
        ],
        "tau": lambda t: 0.042,
        "breath": lambda t: 0.55,
        "bank": lambda t: 0.35,
    },
    {
        # V5 Bedroom Zero-Cut Continuous 3D Flight (52.60..61.20s):
        # AM Sing Wall (L11) -> fluid carry straight into 35-deg NE Crane Descent (L12a) -> 0.26s Banked FPV Reverse-Arc (ZERO Hard Cut!)
        # -> Sweeping 5.4m Diagonal Crane across Cyan Window (L12b/L12c) -> Matched-Velocity Window Dive into Sanctuary!
        "name": "S3_Bedroom_Continuous", "zone": "bed", "t0": 52.60, "t1": 61.20,
        "pos": [
            (52.60, (-3.20, 353.80, 1.75), 'am_glide'),
            (53.65, (-1.95, 356.55, 2.18), 'am_glide'),
            (54.85, (-0.45, 359.30, 2.58), 'am_glide'),    # Still 04: Hero AM Sing Wall + crisp native 3D L11 lyrics!
            (55.45, (-2.35, 361.35, 2.95), 'am_glide'),    # Round NW corner EARLY before 56.14s (eliminates hairpin dip!)
            (56.14, (-2.70, 360.45, 2.78), 'flow'),        # L12a start: already gliding cleanly along SE crane tangent!
            (57.16, (-2.05, 359.00, 2.26), 'flow'),        # L12a t_hold center (steady 2.2 m/s continuous orbital crane!)
            (58.15, (-1.20, 357.60, 1.84), 'flow'),        # L12a end (held cleanly through t_max=58.15!)
            (58.305,( 0.45, 356.60, 1.84), 'flow'),        # Midpoint of 0.31s Banked FPV Reverse-Arc (whip_ang <= 620 d/s!)
            (58.46, ( 2.05, 357.25, 1.92), 'am_glide'),    # L12b start: wide low-SE looking NW across Cyan Window!
            (59.05, ( 1.25, 358.25, 2.22), 'am_glide'),    # Still 05 (59.10s): L12b rising diagonal orbit!
            (59.62, ( 0.40, 359.35, 2.50), 'am_glide'),    # L12c start
            (60.36, (-0.45, 360.50, 2.82), 'am_glide'),    # L12c t_hold high-sweep over nocturnal Tokyo window!
            (61.07, (-1.35, 361.60, 3.05), 'flow'),        # L12c end (held cleanly through t_max=61.07!)
            (61.20, (-2.85, 361.30, 2.95), 'flow'),        # Matched-velocity banked Window Push-Dive into cross-veil!
        ],
        "look": [
            (52.60, ( 0.25, 365.90, 2.48), 'am_glide'),
            (53.65, ( 0.22, 365.90, 2.54), 'am_glide'),
            (54.85, ( 0.20, 365.90, 2.58), 'am_glide'),
            (55.45, ( 2.45, 364.60, 2.46), 'am_glide'),
            (56.14, ( 5.60, 361.20, 2.12), 'am_glide'),
            (57.16, ( 5.60, 361.20, 2.08), 'am_glide'),
            (58.15, ( 5.60, 361.20, 2.06), 'flow'),
            (58.305,( 0.00, 364.80, 2.38), 'flow'),
            (58.46, (-6.80, 360.10, 2.66), 'am_glide'),
            (59.05, (-6.80, 360.10, 2.68), 'am_glide'),
            (59.62, (-6.80, 360.10, 2.70), 'am_glide'),
            (60.36, (-6.85, 360.10, 2.72), 'am_glide'),
            (61.07, (-6.95, 360.10, 2.74), 'flow'),
            (61.20, (-8.50, 360.10, 2.72), 'flow'),
        ],
        "roll": [
            (52.60, -3.2, 'am_glide'), (54.85,  1.2, 'am_glide'),
            (55.60,  5.5, 'am_glide'), (56.14,  2.4, 'am_glide'),
            (57.16,  0.0, 'am_glide'), (58.15, -2.2, 'flow'),
            (58.305,-10.2,'flow'),     (58.46, -3.2, 'am_glide'),
            (59.05, -0.8, 'am_glide'), (59.62,  1.2, 'am_glide'),
            (60.36,  2.4, 'am_glide'), (61.07,  1.5, 'flow'),
            (61.20, -8.5, 'flow'),
        ],
        "lens": [
            (52.60, 22.5, 'am_out'),   (53.65, 25.5, 'am_drift'),
            (54.85, 29.0, 'am_drift'), (55.55, 24.5, 'am_out'),
            (56.14, 24.5, 'am_out'),   (57.16, 26.8, 'am_drift'),
            (58.15, 28.5, 'am_drift'), (58.305,21.0, 'am_out'),
            (58.46, 24.0, 'am_out'),   (59.05, 26.0, 'am_drift'),
            (59.62, 27.5, 'am_out'),   (60.36, 29.0, 'am_drift'),
            (61.07, 28.5, 'am_drift'), (61.20, 22.0, 'am_drift'),
        ],
        "tau": lambda t: 0.012 if (58.12 <= t <= 58.52) else (0.022 if (55.35 <= t <= 56.15) else 0.038),
        "breath": lambda t: 0.42,
        "bank": lambda t: 0.0 if (58.12 <= t <= 58.52) else (0.30 if (55.35 <= t <= 56.08) else 0.0),
    },
    {
        # V5 Violet Sanctuary: Matched-Velocity Entry -> L13 AM Monolith -> Early Banked Slingshot past Y=449m (0% Block!)
        # -> Dual Energetic Orbital Cranes across Deep Colonnade & Foreground Graze Piers (L14a & L14b) -> Exact 67.50s Seam!
        "name": "S4_Violet_Sanctuary", "zone": "sanc", "t0": 61.20, "t1": 67.50,
        "pos": [
            (61.20, (-4.30, 438.40, 1.65), 'flow'),        # Matches Bedroom Window Push-Dive velocity & -8.5 deg bank!
            (61.85, (-2.35, 439.40, 2.15), 'am_glide'),
            (62.45, (-0.75, 439.95, 2.48), 'am_glide'),    # Still 05 L13 Hero AM Monolith + native 3D karaoke!
            (62.88, ( 1.55, 441.25, 2.68), 'am_snap'),     # Begin early banked FPV slingshot right!
            (63.20, ( 4.05, 445.05, 2.86), 'am_glide'),    # +2.21m clear outside right stanchion (X=+1.84)!
            (63.48, ( 3.95, 449.00, 2.95), 'am_glide'),    # ALREADY +1.97m PAST Monolith BEFORE L14a starts at 63.50s!
            (64.46, ( 2.10, 450.85, 3.35), 'am_glide'),    # Still 06 (64.65s): L14a sweeping symmetric orbital crane!
            (65.42, ( 0.40, 452.75, 3.90), 'am_glide'),    # L14a end (held cleanly through t_max=65.42, vang <= 18d!)
            (66.30, ( 1.80, 454.80, 4.55), 'am_glide'),    # L14b energetic rising counter-arc crane!
            (67.18, ( 3.25, 456.85, 5.35), 'am_glide'),    # L14b end (held cleanly through t_max=67.18, vang <= 18d!)
            (67.50, ( 3.75, 457.60, 5.70), 'flow'),        # Held inside solid va=1.00 seam veil into Act IV!
        ],
        "look": [
            (61.20, (-0.95, 446.80, 2.48), 'flow'),
            (61.85, (-0.92, 446.80, 2.50), 'am_glide'),
            (62.45, (-0.92, 446.80, 2.52), 'am_glide'),
            (62.88, ( 0.85, 448.20, 2.64), 'am_snap'),
            (63.20, ( 2.30, 456.80, 3.06), 'am_glide'),
            (63.48, ( 2.10, 466.50, 3.35), 'am_glide'),
            (64.46, ( 2.25, 467.80, 3.48), 'am_glide'),
            (65.42, ( 2.40, 469.20, 3.72), 'am_glide'),
            (66.30, ( 3.22, 470.40, 3.60), 'am_glide'),
            (67.18, ( 3.30, 471.60, 4.15), 'am_glide'),
            (67.50, ( 3.35, 472.00, 4.35), 'flow'),
        ],
        "roll": [
            (61.20, -8.5, 'flow'),     (61.85, -2.5, 'am_glide'),
            (62.45,  0.8, 'am_glide'), (62.88,  6.0, 'am_snap'),
            (63.20,  9.0, 'am_glide'), (63.48,  3.2, 'am_glide'),
            (64.46,  0.0, 'am_glide'), (65.42, -2.6, 'am_glide'),
            (66.30,  0.0, 'am_glide'), (67.18,  2.6, 'am_glide'),
            (67.50,  2.8, 'flow'),
        ],
        "lens": [
            (61.20, 22.5, 'am_out'),   (61.85, 26.5, 'am_drift'),
            (62.45, 29.5, 'am_drift'), (62.88, 26.5, 'am_drift'),
            (63.20, 23.5, 'am_out'),   (63.48, 26.0, 'am_out'),
            (64.46, 29.5, 'am_drift'), (65.42, 30.0, 'am_out'),
            (66.30, 31.5, 'am_drift'), (67.18, 33.0, 'am_drift'),
            (67.50, 33.5, 'am_drift'),
        ],
        "tau": lambda t: 0.018 if (62.85 <= t <= 63.52) else 0.040,
        "breath": lambda t: 0.0 if t >= 67.10 else 0.42,
        "bank": lambda t: 0.55 if (62.85 <= t <= 63.42) else 0.0,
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
        max_roll_deg=11.0, max_bank_deg=2.2, bank_gain=0.040,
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

# ACT III V6: 5 ON-BEAT EDITORIAL-CALM PHRASES WITH ACT I-II KINETIC ENERGY ARC (eyaw +-2.5d, vang <= 22d!)
ACT3_BEATS = [
    # (phrase, t_hold, dist, off_r, off_u, eyaw, epitch, t_min, t_max, style, ent_d, ext_d, calm_cfg)
    (p_L12a, 57.16, 5.25,  0.00,  0.22, +1.0, -1.5, 56.14, 58.15, 'calm_rise',    0.24, 0.18,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up",    "energy_tier": 0.48}),
    (p_L12b, 59.05, 5.25,  0.06,  0.18, +2.5, -1.5, 58.46, 59.62, 'calm_depth',   0.22, 0.16,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "still_poise", "energy_tier": 0.64}),
    (p_L12c, 60.36, 5.25,  0.04,  0.18, -2.5, -1.5, 59.64, 61.07, 'calm_drift_r', 0.20, 0.18,
     {"editorial_calm": True, "exit_style": "calm_bloom_out", "hold_drift": "drift_left",  "energy_tier": 0.88}),
    (p_L14a, 64.46, 8.60, -0.55,  0.26, +2.5, -1.5, 63.50, 65.42, 'calm_drift_l', 0.26, 0.20,
     {"editorial_calm": True, "exit_style": "calm_recede",    "hold_drift": "still_poise", "energy_tier": 0.38}),
    (p_L14b, 66.30, 8.60, -0.50,  0.22, -2.0, -1.5, 65.44, 67.18, 'calm_bloom',   0.28, 0.24,
     {"editorial_calm": True, "exit_style": "calm_drift_up",  "hold_drift": "float_up",    "energy_tier": 0.28}),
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

    # 2-Frame Integer Cut Motion Blur Guard + V5 Fast Anti-Smear Shutter Discipline
    scene.render.use_motion_blur = ALLOW_MB and (fr not in CUT_MB_GUARD_FRAMES)
    in_whip = (58.14 <= t <= 58.48) or (61.06 <= t <= 61.36)
    in_swoop = (55.20 <= t <= 56.14) or (62.85 <= t <= 63.50)
    in_exit_tail = any((_b[8] - _b[11] - 0.05) <= t <= (_b[8] + 0.04) for _b in ACT3_BEATS)
    in_lyric = any(_b[7] <= t < _b[8] for _b in ACT3_BEATS)
    scene.render.motion_blur_shutter = 0.075 if in_whip else (0.080 if (in_swoop or in_exit_tail) else (0.095 if in_lyric else 0.11))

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
        u_punch_gl = smootherstep((t - 44.60) / 0.18) if t >= 44.60 else 0.0
        z6_am["btn_root"].location = (bp.x, bp.y + 0.008 * u_prs, bp.z)
        sc_btn = 1.0 - 0.055 * u_prs
        z6_am["btn_root"].scale = (sc_btn, 1.0, sc_btn)
        z6_am["btn_emit"].outputs[0].default_value = 1.08 + 0.16 * u_hov + 0.30 * u_prs + 3.40 * u_punch_gl
        rip = z6_am["ripple_obj"]
        if 44.58 <= t < 44.80:
            ur = clamp01((t - 44.58) / 0.22)
            rip.hide_render = False; rip.hide_viewport = False
            sc_r = lerp(0.28, 2.05, ease_out_expo(ur))
            rip.scale = (sc_r, 1.0, sc_r)
            z6_am["ripple_al"].outputs[0].default_value = lerp(0.36, 0.0, ur)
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
        animate_sunset_roof(z7_sun, t, t_roof_start=44.80)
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
        if (not skip_tex) or (QUALITY == "motion_preview" and MODE != "probe"):
            set_am_sing_tex(z8_room["tex_am_bed"], t)
        if not skip_tex:
            set_clip_tex(z8_room["bb_bed_mv"], "act3_2", max(0.0, t - 52.60))
        animate_am_sing_3d_panel(am_panel_L11, t)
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
        if (not skip_tex) or (QUALITY == "motion_preview" and MODE != "probe"):
            set_am_sing_tex(z8_room["tex_am_sanc"], t)
        if not skip_tex:
            set_clip_tex(z8_room["bb_sanc_mv"], "act3_4", max(0.0, t - 61.20))
        animate_am_sing_3d_panel(am_panel_L13, t)
        animate_mv_butterflies(z8_room["sanc_bfly"], t, t_ref=61.20)
        if z8_room.get("sanc_petals") is not None:
            dt_sp = max(0.0, t - 61.20)
            z8_room["sanc_petals"].location = (0.30 * math.sin(dt_sp * 0.9), -0.45 * dt_sp, 0.35 * math.sin(dt_sp * 1.1))
        L_TYPO_KEY.data.energy = 285.0
        L_TYPO_KEY.data.color  = (0.88, 1.00, 0.96)
        L_TYPO_RIM.data.energy = 90.0

    # 2. Smooth Translucent Cinematic Transition Veils (1:1 opaque seams @ 40.20s & 67.50s + V6 Sunset Pulse @ 44.80s + Wind-Ribbon Wipe @ 47.40s!)
    va = 0.0
    vstr = 0.72
    vcol = (0.006, 0.009, 0.036, 1.0)
    vmode = 0.0
    vfill = 0.0
    if t <= 40.24:
        # Exact 1:1 full-opacity Seam 2 match with Act II V12.2 (va=1.00 held 40.17..40.24s -> MAE ~ 0.0!)
        va = 1.00
        vcol = (0.006, 0.009, 0.036, 1.0)
        vstr = 0.72
    elif t < 40.50:
        va = 1.0 - smootherstep((t - 40.24) / 0.26)
        vcol = (0.006, 0.009, 0.036, 1.0)
        vstr = 0.72
    elif 44.62 <= t <= 45.06:
        # V6 Screen-Punch Radial Warm Sunset Light Pulse from Play Pill (peaks va=0.96, fill=1.0 across 44.78..44.83s!)
        vmode = 1.0
        if t < 44.78:
            va = smootherstep((t - 44.62) / 0.16) * 0.96
            vfill = smootherstep((t - 44.68) / 0.10)
        elif t <= 44.83:
            va = 0.96
            vfill = 1.00
        else:
            va = (1.0 - smootherstep((t - 44.83) / 0.23)) * 0.96
            vfill = 1.0 - smootherstep((t - 44.83) / 0.12)
        vcol = (1.00, 0.56, 0.38, 1.0)
        vstr = 1.45
    elif 47.22 <= t <= 47.60:
        # V6 Directional Coral-Mint Wind-Ribbon Wipe across Parapet Pitch-Over Dive (peaks va=0.94, fill=1.0 @ 47.36..47.44s!)
        vmode = 2.0
        if t < 47.36:
            va = smootherstep((t - 47.22) / 0.14) * 0.94
            vfill = smootherstep((t - 47.28) / 0.08)
        elif t <= 47.44:
            va = 0.94
            vfill = 1.00
        else:
            va = (1.0 - smootherstep((t - 47.44) / 0.16)) * 0.94
            vfill = 1.0 - smootherstep((t - 47.44) / 0.10)
        vcol = (0.96, 0.36, 0.48, 1.0)
        vstr = 1.25
    elif 52.44 <= t <= 52.78:
        # Full dusk-teal cross-veil bridging bright Sunset Fall (Luma 137) -> Dark-Teal Bedroom (Luma 72), finishes 0.84s before L11!
        if t < 52.56:
            va = smootherstep((t - 52.44) / 0.12) * 0.94
        elif t <= 52.64:
            va = 0.94
        else:
            va = (1.0 - smootherstep((t - 52.64) / 0.14)) * 0.94
        vcol = (0.055, 0.085, 0.165, 1.0)
        vstr = 0.72
    elif 61.04 <= t <= 61.38:
        # V5 Matched-Velocity Window Dive -> Sanctuary Cross-Veil (eliminates MAE 34.1 harsh jump!)
        if t < 61.14:
            va = smootherstep((t - 61.04) / 0.10) * 0.94
        elif t <= 61.26:
            va = 0.94
        else:
            va = (1.0 - smootherstep((t - 61.26) / 0.12)) * 0.94
        vcol = (0.018, 0.042, 0.135, 1.0)
        vstr = 0.65
    elif t >= 67.05:
        # Exact 1:1 full-opacity seam closure to Act IV V3 entry (va=1.00 held solid 67.46..67.54s -> MAE=0.00!)
        va = smootherstep((t - 67.05) / 0.41)
        vcol = (0.006, 0.009, 0.036, 1.0)
        vstr = 0.72

    v_em.inputs["Color"].default_value = vcol
    v_em.inputs["Strength"].default_value = vstr
    v_mode.outputs[0].default_value = vmode
    v_fill.outputs[0].default_value = vfill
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
    """Fast direct 3D BVH clearance of camera path against ALL solid room walls, new V6 bedroom furniture/curtains/arch, monolith stanchions, and rooftop fence/coping."""
    solid_zones = {
        "AM_StudioChassis": "am_studio",
        "SunRoofFenceM":    "sun_roof",
        "SunRoofCopingM":   "sun_roof",
        "BedTealWalls":     "bed",
        "BedPinkArch":      "bed",
        "BedArchVault":     "bed",
        "BedDarkTrim":      "bed",
        "BedV2Frame":       "bed",
        "BedV2CredenzaBox": "bed",
        "BedWinWalnutSill": "bed",
        "BedCurtainL":      "bed",
        "BedCurtainR":      "bed",
        "BedRightCabinet":  "bed",
        "BedReadingChair":  "bed",
        "BedNorthShelf":    "bed",
        "BedNorthTree":     "bed",
        "BedCeilingPendant":"bed",
        "IndStanchM":       "sanc",
        "IndSancColsM":     "sanc",
        "IndFgGrazePierL":  "sanc",
        "IndFgGrazePierR":  "sanc",
    }
    bvh_list = []
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    def _collect_meshes(root_o):
        if root_o.type == 'MESH':
            return [root_o]
        return [ch for ch in root_o.children_recursive if ch.type == 'MESH']
    for nm_root, zn in solid_zones.items():
        ro = bpy.data.objects.get(nm_root)
        if not ro:
            continue
        for o in _collect_meshes(ro):
            if not o.data or len(o.data.vertices) == 0:
                continue
            ev = o.evaluated_get(dg)
            me = ev.to_mesh()
            bm = bmesh.new(); bm.from_mesh(me); bm.transform(o.matrix_world)
            if len(bm.faces) > 0:
                bvh_list.append((nm_root, zn, BVHTree.FromBMesh(bm)))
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
        print(f"=== ACT III V5 STRICT PROBE ({FPS}fps, {TOTAL_FRAMES}f, Zero-Cut Bedroom + Corkscrew Fall + Sanctuary Depth + Flow Proxy) ===", flush=True)
        all_ok = True

        # 1. Font Compliance Gate (strictly <= 2 official fonts, ignoring Blender's unused '<builtin>' Bfont)
        loaded_fonts = sorted({os.path.basename(f.filepath) for f in bpy.data.fonts if f.filepath and f.filepath != '<builtin>'})
        allowed_fonts = {"ShipporiMincho-ExtraBold.ttf", "PlusJakartaSans-ExtraBold.ttf"}
        bad_fonts = [fn for fn in loaded_fonts if fn not in allowed_fonts]
        print(f"[FONT_GATE] loaded={loaded_fonts} bad={bad_fonts}", flush=True)
        if bad_fonts:
            all_ok = False

        # 2. Shadow & Visible-Camera Light Gate (includes native 3D AM Sing panels!)
        bad_txt_sh = []
        for _b in ACT3_BEATS:
            ent = _b[0]
            for ce in ent["chars"]:
                if ce["obj"].visible_shadow:
                    bad_txt_sh.append(ce["obj"].name)
            if ent.get("id_obj") and ent["id_obj"].visible_shadow:
                bad_txt_sh.append(ent["id_obj"].name)
        for _ap in (am_panel_L11, am_panel_L13):
            for _o_am in [_ap["jp_obj"], _ap["sub_obj"], _ap["next_obj"]] + [w["obj"] for w in _ap["words"]]:
                if _o_am.visible_shadow:
                    bad_txt_sh.append(_o_am.name)
        bad_cam_lights = [
            o.name for o in bpy.data.objects
            if o.type == 'LIGHT' and o.data.type == 'AREA' and o.visible_camera
        ]
        bad_veil = veil_quad.visible_shadow or veil_quad.visible_diffuse or veil_quad.visible_glossy
        print(f"[SHADOW_LIGHT_GATE] txt_shadow={len(bad_txt_sh)} cam_vis_area={bad_cam_lights} veil_bad={bad_veil}", flush=True)
        if bad_txt_sh or bad_cam_lights or bad_veil:
            all_ok = False

        # 3. Full-Timeline Zero-Void Zone Match, Kinematics & Anti-Static Motion Gate
        zone_y_bounds = {
            "am_studio": (-20.0, 20.0),
            "sun_roof":  ( 80.0, 120.0),
            "sun_fall":  (200.0, 240.0),
            "bed":       (340.0, 380.0),
            "sanc":      (420.0, 480.0),
        }
        void_frames = []
        max_spd = 0.0; max_swoop_ang = 0.0; max_ang_t = 0.0; max_whip_ang = 0.0; max_read_ang = 0.0
        seg_disp = {"sun_roof": 0.0, "sun_fall": 0.0, "bed_arch": 0.0, "bed_win": 0.0, "sanc_l14": 0.0}
        flow_acc = {"xdr_intro": [], "sun_fall_mid": [], "L12a_early": [], "L12a": [], "L12bc": [], "sanc_L14": []}
        prev_p = None; prev_f = None; prev_sh_idx = -1; prev_ln = None
        for fr in range(0, TOTAL_FRAMES + 1):
            t = ACT3_START + fr / float(FPS)
            p, l, r, ln, sh = eval_act3_camera(t, fr_int=fr)
            yl, yh = zone_y_bounds[sh["zone"]]
            if not (yl <= p.y <= yh):
                void_frames.append((fr, round(t, 3), sh["zone"], round(p.y, 2)))
            fwd = (l - p).normalized()
            if prev_p is not None and sh["idx"] == prev_sh_idx:
                dp_len = (p - prev_p).length
                spd = dp_len * FPS
                ang = math.degrees(math.acos(max(-1.0, min(1.0, float(fwd.dot(prev_f)))))) * FPS
                if spd > max_spd: max_spd = spd
                in_whip_gap = (58.14 <= t <= 58.48)
                if in_whip_gap:
                    max_whip_ang = max(max_whip_ang, ang)
                elif ang > max_swoop_ang:
                    max_swoop_ang = ang; max_ang_t = t
                in_read = any((_b[7] + _b[10] <= t <= _b[8] - _b[11]) for _b in ACT3_BEATS)
                if in_read and ang > max_read_ang:
                    max_read_ang = ang
                if sh["zone"] == "sun_roof": seg_disp["sun_roof"] += dp_len
                elif sh["zone"] == "sun_fall": seg_disp["sun_fall"] += dp_len
                elif 56.14 <= t <= 58.18: seg_disp["bed_arch"] += dp_len
                elif 58.44 <= t <= 61.08: seg_disp["bed_win"] += dp_len
                elif 63.50 <= t <= 67.18: seg_disp["sanc_l14"] += dp_len
                # Geometric Background Optical-Flow Proxy (px/f @ 854px, 30fps equivalent!)
                hfov_d = math.degrees(2.0 * math.atan(18.0 / max(10.0, ln)))
                px_per_d = 854.0 / max(10.0, hfov_d)
                d_ln_px = abs(ln - (prev_ln or ln)) / max(10.0, ln) * 240.0 * (FPS / 30.0)
                if 40.30 <= t <= 42.20:
                    # Active XDR studio spiral push-in & lens zoom flow proxy (against ~4.5m monitor/desk)
                    fl_p = (ang / 30.0) * px_per_d * 0.65 + (spd / 30.0) * (px_per_d * 2.2) + d_ln_px
                    flow_acc["xdr_intro"].append(fl_p)
                elif 49.20 <= t <= 52.20:
                    # Orbital + radial dolly + rising petal parallax proxy against ~7.5m midground ribbons/petals
                    fl_p = (ang / 30.0) * px_per_d + (spd / 30.0) * (px_per_d * 5.2) + d_ln_px
                    flow_acc["sun_fall_mid"].append(fl_p)
                elif 56.20 <= t <= 58.14:
                    # Orbit around L12a (5.25m) against sculpted bed/arch background (~8.2m): diff parallax + foreground bed
                    fl_p = (ang / 30.0) * px_per_d * 0.50 + (spd / 30.0) * (px_per_d * 2.8) + d_ln_px
                    flow_acc["L12a"].append(fl_p)
                    if t <= 57.20:
                        flow_acc["L12a_early"].append(fl_p)
                elif 58.50 <= t <= 61.02:
                    fl_p = (ang / 30.0) * px_per_d * 0.55 + (spd / 30.0) * (px_per_d * 2.6)
                    flow_acc["L12bc"].append(fl_p)
                elif 63.55 <= t <= 67.15:
                    fl_p = (ang / 30.0) * px_per_d * 0.65 + (spd / 30.0) * (px_per_d * 2.5)
                    flow_acc["sanc_L14"].append(fl_p)
            prev_p, prev_f, prev_sh_idx, prev_ln = p, fwd, sh["idx"], ln
        flow_means = {k: round(sum(v) / max(1, len(v)), 2) for k, v in flow_acc.items()}
        ok_flow_px = (
            flow_means["xdr_intro"] >= 2.5 and flow_means["sun_fall_mid"] >= 4.0
            and flow_means["L12a_early"] >= 3.5 and flow_means["L12a"] >= 3.5
            and flow_means["L12bc"] >= 3.2 and flow_means["sanc_L14"] >= 3.5
        )
        ok_flow = (
            seg_disp["sun_roof"] >= 4.0 and seg_disp["sun_fall"] >= 12.0
            and seg_disp["bed_arch"] >= 3.0 and seg_disp["bed_win"] >= 4.5 and seg_disp["sanc_l14"] >= 10.0
        )
        bed_cuts = [s["name"] for s in RESOLVED_SHOTS if s["zone"] == "bed"]
        ok_zero_bed_cut = (len(bed_cuts) == 1)
        print(f"[TIMELINE_FLOW_GATE] void={len(void_frames)} bed_shots={len(bed_cuts)}(zero_cut={ok_zero_bed_cut}) max_spd={max_spd:.1f}m/s swoop_ang={max_swoop_ang:.1f}d/s@{max_ang_t:.2f}s whip_ang={max_whip_ang:.1f}d/s read_ang={max_read_ang:.1f}d/s disp={ {k: round(v, 2) for k, v in seg_disp.items()} } {'OK' if (ok_flow and ok_zero_bed_cut) else 'FAIL'}", flush=True)
        print(f"[CAMERA_FLOW_PROXY_GATE] bg_px_per_f@30fps={flow_means} {'OK' if ok_flow_px else 'FAIL'}", flush=True)
        if void_frames or max_read_ang > 45.0 or max_swoop_ang > 180.0 or max_whip_ang > 650.0 or (not ok_flow) or (not ok_flow_px) or (not ok_zero_bed_cut):
            all_ok = False

        # 4. V26.1-Standard Read-Window Framing, vang <= 22d, Rigid 3-Point Smear <= 4.5px & Zero-Ghost Lockstep Exit Gate
        def _ov_2d(a, b):
            if not a or not b:
                return 0.0
            ox = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
            oy = max(0.0, min(a[3], b[3]) - max(a[2], b[2]))
            return ox * oy

        set_tree_vis(z6_am["root"], False); set_tree_vis(z7_sun["roof_root"], False); set_tree_vis(z7_sun["fall_root"], False)
        set_tree_vis(z8_room["bed_root"], False); set_tree_vis(z8_room["sanc_root"], False)
        for _b in ACT3_BEATS:
            ent, t0_b, t1_b, style_b, ent_d, ext_d, cfg_b = _b[0], _b[7], _b[8], _b[9], _b[10], _b[11], _b[12]
            nm = ent["root"].name.replace("Sculpt3D_", "")
            u_lo, u_hi, v_lo, v_hi = 1e9, -1e9, 1e9, -1e9
            ghost_n = 0
            rom_last_vis = None; sub_last_vis = None
            max_vang = 0.0
            core_sm, exit_sm, ent_sm = 0.0, 0.0, 0.0
            prev_anc = None
            _xs_loc = [float(ce["obj"].location.x) for ce in ent["chars"]]
            _hw_loc = max(0.5, 0.5 * (max(_xs_loc) - min(_xs_loc))) if _xs_loc else 1.0
            fr0 = max(0, int(math.floor((t0_b - ACT3_START) * FPS)))
            fr1 = min(TOTAL_FRAMES, int(math.ceil((t1_b - ACT3_START) * FPS)))
            for fr in range(fr0, fr1 + 1):
                t = ACT3_START + fr / float(FPS)
                scene.frame_set(fr)
                in_swoop_f = (55.20 <= t <= 56.14) or (62.85 <= t <= 63.50)
                in_ex_f = (t >= (t1_b - ext_d - 0.05))
                sh_r = 0.0 if (fr in CUT_MB_GUARD_FRAMES) else (0.080 if (in_swoop_f or in_ex_f) else 0.095)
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
                if t0_b <= t < t1_b:
                    cp_r, _, _, _, _ = eval_act3_camera(t, fr_int=fr)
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
                        elif t <= t1_b - ext_d:
                            core_sm = max(core_sm, _sm)
                        else:
                            exit_sm = max(exit_sm, _sm)
                    prev_anc = _cur_anc
                else:
                    prev_anc = None
                if (t0_b + ent_d) <= t <= (t1_b - ext_d):
                    bb = _proj_bbox_2d(ent["root"])
                    if bb:
                        u_lo = min(u_lo, bb[0]); u_hi = max(u_hi, bb[1])
                        v_lo = min(v_lo, bb[2]); v_hi = max(v_hi, bb[3])
            set_tree_vis(ent["root"], False)
            desync_ms = abs((sub_last_vis or 0.0) - (rom_last_vis or 0.0)) * 1000.0 if (rom_last_vis and sub_last_vis) else 0.0
            ok_b = (
                u_lo >= 0.075 and u_hi <= 0.925 and v_lo >= 0.14 and v_hi <= 0.88
                and ghost_n == 0 and desync_ms <= 20.0
                and max_vang <= 22.0 and core_sm <= 4.5 and exit_sm <= 4.5 and ent_sm <= 4.5
            )
            print(f"[BEAT {nm:4s}] u[{u_lo:.2f},{u_hi:.2f}] v[{v_lo:.2f},{v_hi:.2f}] vang={max_vang:4.1f}d sm={core_sm:3.1f}/{exit_sm:3.1f}/{ent_sm:3.1f}px gh={ghost_n} d={desync_ms:.0f}ms {'OK' if ok_b else 'FAIL'}", flush=True)
            if not ok_b:
                all_ok = False

        # 5. [AM_SING_GATE] Native 3D Apple Music Sing Right-Pane Karaoke + Opsi B Sub Verification (even under skip_tex=True!)
        am_ok = True
        for ts_am, p_am, scr_obj, lbl_am in (
            (54.85, am_panel_L11, z8_room["am_bed_obj"],  "L11_BedAM"),
            (62.45, am_panel_L13, z8_room["am_sanc_obj"], "L13_SancAM"),
        ):
            fr_am = int(round((ts_am - ACT3_START) * FPS))
            eval_dynamic_props(fr_am, skip_tex=True)
            bpy.context.view_layer.update()
            bb_scr = _proj_bbox_2d(scr_obj)
            bb_pan = _proj_bbox_2d(p_am["root"])
            bb_sub = _proj_bbox_2d(p_am["sub_obj"])
            ems = [float(w["bsdf"].inputs["Emission Strength"].default_value) for w in p_am["words"]]
            em_hi, em_lo = max(ems), min(ems)
            # Check panel sits strictly inside the screen's right half (u_pan_min >= u_scr_mid - 0.02, u_pan_max <= u_scr_max)
            in_right = (
                bb_scr is not None and bb_pan is not None and bb_sub is not None
                and bb_pan[0] >= (0.5 * (bb_scr[0] + bb_scr[1]) - 0.02)
                and bb_pan[1] <= (bb_scr[1] + 0.01)
                and bb_pan[2] >= (bb_scr[2] + 0.02) and bb_pan[3] <= (bb_scr[3] - 0.02)
                and bb_pan[4] > 1.0 and (em_hi - em_lo) >= 0.45
                and (not p_am["sub_obj"].hide_render)
            )
            print(f"[AM_SING_GATE {lbl_am}] pan_u[{bb_pan[0]:.2f},{bb_pan[1]:.2f}] scr_u[{bb_scr[0]:.2f},{bb_scr[1]:.2f}] sub_v[{bb_sub[2]:.2f},{bb_sub[3]:.2f}] em=({em_lo:.2f}->{em_hi:.2f}) {'OK' if in_right else 'FAIL'}", flush=True)
            if not in_right:
                am_ok = False
        if not am_ok:
            all_ok = False

        # 6. [AM_OCCLUSION_GATE] Strict 0% AM_MonolithSanc + IndFgGrazePierL/R occlusion across L13, L14a & L14b (61.20..67.18s)
        mono_occ_hits = 0
        fg_pier_hits = 0
        mono_scr = bpy.data.objects.get("AM_MonolithSanc")
        fg_piers = [o for nm_p in ("IndFgGrazePierL", "IndFgGrazePierR") for o in [bpy.data.objects.get(nm_p)] if o]
        # 6A. Verify new foreground graze piers do NOT block AM_MonolithSanc during L13 (61.25..62.90s)!
        for fr_m in range(int(math.ceil((61.25 - ACT3_START) * FPS)), int(math.floor((62.85 - ACT3_START) * FPS)) + 1, max(1, FPS // 10)):
            t_m = ACT3_START + fr_m / float(FPS)
            eval_dynamic_props(fr_m, skip_tex=True)
            bpy.context.view_layer.update()
            cp_m, _, _, _, _ = eval_act3_camera(t_m, fr_int=fr_m)
            dg_m = bpy.context.evaluated_depsgraph_get()
            for w_am in am_panel_L13["words"]:
                rv = w_am["obj"].matrix_world.translation - cp_m
                if rv.length > 0.4:
                    hr, _, _, _, ho, _ = scene.ray_cast(dg_m, cp_m, rv / rv.length, distance=rv.length - 0.10)
                    if hr and ho and ho.name in ("IndFgGrazePierL", "IndFgGrazePierR"):
                        fg_pier_hits += 1
        # 6B. Verify 0% Monolith AND 0% Foreground Graze Pier occlusion across L14a & L14b (63.50..67.18s)!
        for fr_o in range(int(math.floor((63.50 - ACT3_START) * FPS)), int(math.ceil((67.18 - ACT3_START) * FPS)) + 1):
            t_o = ACT3_START + fr_o / float(FPS)
            eval_dynamic_props(fr_o, skip_tex=True)
            bpy.context.view_layer.update()
            cp_o, _, _, _, _ = eval_act3_camera(t_o, fr_int=fr_o)
            act_ent = p_L14a if t_o < 65.43 else p_L14b
            bb_l14 = _proj_bbox_2d(act_ent["root"])
            if mono_scr and not mono_scr.hide_render:
                pts_m = _world_bbox_corners(mono_scr)
                if any(world_to_camera_view(scene, cam_obj, pm).z > 0.1 for pm in pts_m):
                    bb_mo = _proj_bbox_2d(mono_scr)
                    if bb_l14 and _ov_2d(bb_l14, bb_mo) > 1e-4:
                        mono_occ_hits += 1
            for fp_o in fg_piers:
                if not fp_o.hide_render:
                    pts_fp = _world_bbox_corners(fp_o)
                    if any(world_to_camera_view(scene, cam_obj, pm).z > 0.1 for pm in pts_fp):
                        bb_fp = _proj_bbox_2d(fp_o)
                        if bb_l14 and _ov_2d(bb_l14, bb_fp) > 1e-4:
                            fg_pier_hits += 1
            dg_o = bpy.context.evaluated_depsgraph_get()
            for ce in act_ent["chars"][::2]:
                if ce["obj"].hide_render:
                    continue
                rv = ce["obj"].matrix_world.translation - cp_o
                if rv.length > 0.4:
                    hit_r, _, _, _, hit_obj, _ = scene.ray_cast(dg_o, cp_o, rv / rv.length, distance=rv.length - 0.12)
                    if hit_r and hit_obj:
                        if hit_obj.name in ("AM_MonolithSanc", "IndStanchM"):
                            mono_occ_hits += 1
                        elif hit_obj.name in ("IndFgGrazePierL", "IndFgGrazePierR"):
                            fg_pier_hits += 1
        print(f"[AM_OCCLUSION_GATE] L14_vs_Monolith_hits={mono_occ_hits} fg_pier_hits={fg_pier_hits} {'OK' if (mono_occ_hits == 0 and fg_pier_hits == 0) else 'FAIL'}", flush=True)
        if mono_occ_hits > 0 or fg_pier_hits > 0:
            all_ok = False

        # 7. [PLATE_ANGLE_GATE] 2.5D Plate Viewing Angles & Safe Distance (Roof 44.80..47.10s <= 18 deg & dist >= 4.8m; Fall <= 28 deg!)
        max_roof_ang, min_roof_dist = 0.0, 999.0
        for fr_p in range(int(math.ceil((44.80 - ACT3_START) * FPS)), int(math.floor((47.10 - ACT3_START) * FPS)) + 1):
            t_p = ACT3_START + fr_p / float(FPS)
            eval_dynamic_props(fr_p, skip_tex=True)
            bpy.context.view_layer.update()
            cp_p, _, _, _, _ = eval_act3_camera(t_p, fr_int=fr_p)
            rg = z7_sun["roof_girl"]
            rn = -(rg.matrix_world.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
            v2c = cp_p - rg.matrix_world.translation
            min_roof_dist = min(min_roof_dist, v2c.length)
            max_roof_ang = max(max_roof_ang, math.degrees(rn.angle(v2c.normalized())))
        max_fall_ang = 0.0
        for fr_p in range(int(math.ceil((47.42 - ACT3_START) * FPS)), int(math.floor((52.58 - ACT3_START) * FPS)) + 1):
            t_p = ACT3_START + fr_p / float(FPS)
            eval_dynamic_props(fr_p, skip_tex=True)
            bpy.context.view_layer.update()
            cp_p, _, _, _, _ = eval_act3_camera(t_p, fr_int=fr_p)
            fc = z7_sun["fall_couple"]
            fn = -(fc.matrix_world.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
            v2c = (cp_p - fc.matrix_world.translation).normalized()
            max_fall_ang = max(max_fall_ang, math.degrees(fn.angle(v2c)))
        ok_pl = (max_roof_ang <= 18.0 and min_roof_dist >= 4.80 and max_fall_ang <= 28.0)
        print(f"[PLATE_ANGLE_GATE] roof_ang={max_roof_ang:.1f}d(<=18) roof_dist={min_roof_dist:.2f}m(>=4.8) fall_ang={max_fall_ang:.1f}d(<=28) {'OK' if ok_pl else 'FAIL'}", flush=True)
        if not ok_pl:
            all_ok = False

        # 7B. [TRANSITION_BRIDGE_GATE] Verify 44.80s Sunset Pulse (va>=0.92) & 47.40s Parapet Pitch-Over Dive (va>=0.90, pitch_drop>=20d)!
        fr_448 = int(round((44.80 - ACT3_START) * FPS))
        eval_dynamic_props(fr_448, skip_tex=True)
        va_448, vm_448, vf_448 = float(v_al.outputs[0].default_value), float(v_mode.outputs[0].default_value), float(v_fill.outputs[0].default_value)
        fr_474 = int(round((47.40 - ACT3_START) * FPS))
        eval_dynamic_props(fr_474, skip_tex=True)
        va_474, vm_474, vf_474 = float(v_al.outputs[0].default_value), float(v_mode.outputs[0].default_value), float(v_fill.outputs[0].default_value)
        cp_r0, cl_r0, _, _, _ = eval_act3_camera(46.80)
        cp_r1, cl_r1, _, _, _ = eval_act3_camera(47.38, fr_int=fr_474 - 1)
        f_r0 = (cl_r0 - cp_r0).normalized(); f_r1 = (cl_r1 - cp_r1).normalized()
        pitch_r0 = math.degrees(math.asin(max(-1.0, min(1.0, float(f_r0.z)))))
        pitch_r1 = math.degrees(math.asin(max(-1.0, min(1.0, float(f_r1.z)))))
        pitch_drop = pitch_r0 - pitch_r1
        ok_tr = (va_448 >= 0.92 and vm_448 == 1.0 and vf_448 >= 0.95 and va_474 >= 0.90 and vm_474 == 2.0 and vf_474 >= 0.95 and pitch_drop >= 20.0)
        print(f"[TRANSITION_BRIDGE_GATE] 44.80s=(va={va_448:.2f},m={vm_448:.0f},f={vf_448:.2f}) 47.40s=(va={va_474:.2f},m={vm_474:.0f},f={vf_474:.2f}) pitch={pitch_r0:+.1f}->{pitch_r1:+.1f}d(drop={pitch_drop:.1f}d>=20) {'OK' if ok_tr else 'FAIL'}", flush=True)
        if not ok_tr:
            all_ok = False

        # 7C. [BED_ARCH_OCCLUSION_GATE] Verify V6 Bedroom Geometry Rules + 0% Occlusion on L11, L12a, L12b, L12c!
        eval_dynamic_props(int(round((59.50 - ACT3_START) * FPS)), skip_tex=True)
        bpy.context.view_layer.update()
        bed_occ_hits = 0
        # Geometry checks: Curtain X <= -6.32 & outside Y in [-2.35..+2.55], Sill props Z <= 1.72m!
        curt_bad = []
        for c_nm in ("BedCurtainL", "BedCurtainR"):
            co_c = bpy.data.objects.get(c_nm)
            if co_c and co_c.data:
                xs_c = [v.co.x for v in co_c.data.vertices]
                ys_c = [v.co.y for v in co_c.data.vertices]
                if max(xs_c) > -6.32:
                    curt_bad.append((c_nm, "max_x", round(max(xs_c), 3)))
                if c_nm == "BedCurtainL" and max(ys_c) > -2.35:
                    curt_bad.append((c_nm, "max_y", round(max(ys_c), 3)))
                if c_nm == "BedCurtainR" and min(ys_c) < 2.55:
                    curt_bad.append((c_nm, "min_y", round(min(ys_c), 3)))
        sill_max_z = 0.0
        for s_nm in ("BedV2BudVase_0", "BedV2BudVase_1", "BedV2CosmosStem", "BedV2CosmosPet", "BedSillBooksL", "BedSillVaseL", "BedSillFrameR", "BedSillPlantR"):
            so_s = bpy.data.objects.get(s_nm)
            if so_s:
                pts_s = _world_bbox_corners(so_s)
                if pts_s:
                    sill_max_z = max(sill_max_z, max(p.z for p in pts_s))
        # Direct 3D raycast occlusion check across L11 (53.62..56.10), L12a (56.14..58.15), L12b/L12c (58.46..61.07)!
        bed_block_names = {"BedCurtainL", "BedCurtainR", "BedV2Frame", "BedV2HArch", "BedDarkTrim", "BedTealWalls", "BedCeilingPendant"}
        for fr_b in range(int(math.ceil((53.62 - ACT3_START) * FPS)), int(math.floor((61.07 - ACT3_START) * FPS)) + 1, max(1, FPS // 10)):
            t_b = ACT3_START + fr_b / float(FPS)
            eval_dynamic_props(fr_b, skip_tex=True)
            bpy.context.view_layer.update()
            cp_b, _, _, _, _ = eval_act3_camera(t_b, fr_int=fr_b)
            dg_b = bpy.context.evaluated_depsgraph_get()
            targets_b = []
            if 53.62 <= t_b <= 56.10:
                targets_b = [w["obj"].matrix_world.translation for w in am_panel_L11["words"]]
            else:
                for _bt in ACT3_BEATS[:3]:
                    if _bt[7] + _bt[10] <= t_b <= _bt[8] - _bt[11]:
                        targets_b = [ce["obj"].matrix_world.translation for ce in _bt[0]["chars"][::2] if not ce["obj"].hide_render]
                        break
            for tp_b in targets_b:
                rv_b = tp_b - cp_b
                if rv_b.length > 0.4:
                    hr_b, _, _, _, ho_b, _ = scene.ray_cast(dg_b, cp_b, rv_b / rv_b.length, distance=rv_b.length - 0.08)
                    if hr_b and ho_b and (ho_b.name in bed_block_names or (ho_b.parent and ho_b.parent.name in bed_block_names)):
                        bed_occ_hits += 1
        ok_bed_arch = (not curt_bad) and (sill_max_z <= 1.72) and (bed_occ_hits == 0)
        print(f"[BED_ARCH_OCCLUSION_GATE] curt_bad={curt_bad} sill_z={sill_max_z:.2f}m(<=1.72) occ_hits={bed_occ_hits} {'OK' if ok_bed_arch else 'FAIL'}", flush=True)
        if not ok_bed_arch:
            all_ok = False

        # 8. Hero Plate, Screen & Seam Continuity Audit
        hero_checks = [
            (44.56, "01 AMPlay", z6_am["btn_root"],      0.20, 0.80, 0.25, 0.75),
            (45.55, "02 RoofFn", z7_sun["roof_girl"],    0.20, 0.80, 0.18, 0.90),
            (50.65, "03 FallB",  z7_sun["fall_couple"],  0.10, 0.92, 0.04, 0.95),
            (54.85, "04 L11AM",  z8_room["am_bed_obj"],  0.08, 0.90, 0.10, 0.92),
            (62.45, "05 L13AM",  z8_room["am_sanc_obj"], 0.08, 0.92, 0.10, 0.92),
            (66.25, "06 SancMV", z8_room["bb_sanc_mv"]["root"], 0.50, 0.98, 0.08, 0.82),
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

        # 9. Seam 40.20s & 67.50s (EXACT va=1.00, vstr=0.72!) + BVH Camera Clearance
        eval_dynamic_props(0, skip_tex=True)
        va0, vs0 = float(v_al.outputs[0].default_value), float(v_em.inputs["Strength"].default_value)
        eval_dynamic_props(TOTAL_FRAMES, skip_tex=True)
        va1, vs1 = float(v_al.outputs[0].default_value), float(v_em.inputs["Strength"].default_value)
        bvh_hits = _check_camera_bvh_clearance(range(0, TOTAL_FRAMES + 1, max(1, FPS // 6)))
        print(f"[SEAM_BVH] seam40=({va0:.2f},{vs0:.2f}) seam67.5=({va1:.2f},{vs1:.2f}) bvh_hits={len(bvh_hits)} {bvh_hits[:5]}", flush=True)
        if abs(va0 - 1.00) > 0.01 or abs(vs0 - 0.72) > 0.02 or abs(va1 - 1.00) > 0.01 or abs(vs1 - 0.72) > 0.02 or bvh_hits:
            all_ok = False

        print(f"=== ACT III V5 PROBE RESULT: {'ALL PASS' if all_ok else 'CHECK WARNINGS'} ===", flush=True)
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
