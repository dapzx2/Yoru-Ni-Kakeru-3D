import bpy
import bmesh
import json
import math
import os
import random
from mathutils import Vector, Matrix

from world import (
    clamp01,
    lerp,
    vlerp,
    smootherstep,
    ease_out_expo,
    link_obj,
    set_smooth,
    set_tree_vis,
    make_pbr_mat,
    make_cc0_pbr_mat,
    make_oled_glass_mat,
    import_cc0_model,
    build_small_macos_cursor,
    build_click_ripple,
    build_architectural_billboard,
    build_mv_butterflies,
)


def _add_box(bm, cx, cy, cz, sx, sy, sz, rot_z=0.0, rot_x=0.0, rot_y=0.0):
    r = bmesh.ops.create_cube(bm, size=1.0)
    m = (
        Matrix.Translation((cx, cy, cz))
        @ Matrix.Rotation(rot_z, 4, 'Z')
        @ Matrix.Rotation(rot_y, 4, 'Y')
        @ Matrix.Rotation(rot_x, 4, 'X')
    )
    for v in r["verts"]:
        v.co = m @ Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))


def _add_bar(bm, p0, p1, rad, segs=8):
    v0, v1 = Vector(p0), Vector(p1)
    d = v1 - v0
    ln = d.length
    if ln < 1e-4:
        return
    rot = d.normalized().to_track_quat('Z', 'Y').to_matrix().to_4x4()
    bmesh.ops.create_cone(
        bm, cap_ends=True, segments=segs, radius1=rad, radius2=rad,
        depth=ln, matrix=Matrix.Translation((v0 + v1) * 0.5) @ rot
    )


def _add_uv_quad(bm, uv_l, corners, u_range=(0.0, 1.0), v_range=(0.0, 1.0)):
    vs = [bm.verts.new(c) for c in corners]
    fc = bm.faces.new(vs)
    u0, u1 = u_range
    v0, v1 = v_range
    for lp, uv in zip(fc.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
        lp[uv_l].uv = uv


def _aim_euler(pos, target):
    d = Vector(target) - Vector(pos)
    if d.length < 1e-5:
        return (0.0, 0.0, 0.0)
    return d.normalized().to_track_quat('-Z', 'Y').to_euler()


def _make_beveled_box(name, loc, dims, mat, col, parent, bev_w=0.012, rot=(0.0, 0.0, 0.0)):
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= dims[0]; v.co.y *= dims[1]; v.co.z *= dims[2]
    m = bpy.data.meshes.new(name + "M"); bm.to_mesh(m); bm.free(); set_smooth(m)
    o = bpy.data.objects.new(name, m)
    o.location = loc; o.rotation_euler = rot
    o.data.materials.append(mat)
    if bev_w > 0.0:
        bv = o.modifiers.new("B", 'BEVEL'); bv.width = bev_w; bv.segments = 2
    link_obj(o, col); o.parent = parent
    return o


def _make_lathe(name, profile, loc, mat, col, parent, segs=32):
    bm = bmesh.new()
    rings = []
    for rad, z in profile:
        ring = []
        for i in range(segs):
            a = (i / segs) * 2.0 * math.pi
            ring.append(bm.verts.new((rad * math.cos(a), rad * math.sin(a), z)))
        rings.append(ring)
    for j in range(len(rings) - 1):
        for i in range(segs):
            jn = (i + 1) % segs
            bm.faces.new((rings[j][i], rings[j][jn], rings[j + 1][jn], rings[j + 1][i]))
    bm.faces.new(rings[0][::-1])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name + "M"); bm.to_mesh(m); bm.free(); set_smooth(m)
    o = bpy.data.objects.new(name, m); o.location = loc; o.data.materials.append(mat)
    link_obj(o, col); o.parent = parent
    return o


def _make_anime_cel_plate(name, img_path, w, h, col, parent, curve_deg=0.0, emit_str=0.92, rim_tint=(1.0, 0.65, 0.75),
                          rim_str=0.0, subdiv_xy=None):
    """
    2.5D High-Craft Official MV Anime Cel Plate with razor-clean Cycles Alpha transparency,
    subtle cylindrical curve for natural parallax, optional Fresnel backlit rim-light integration,
    and optional (nx, nz) subdivision for locked-core outer-edge wind flutter.
    """
    mat = bpy.data.materials.new(name + "_Mat")
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    lp    = nt.nodes.new("ShaderNodeLightPath")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    bsdf  = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.82
    bsdf.inputs["Specular IOR Level"].default_value = 0.14
    bsdf.inputs["Coat Weight"].default_value = 0.0

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.extension = 'CLIP'
    img = bpy.data.images.load(img_path, check_existing=False)
    img.colorspace_settings.name = 'sRGB'
    tex.image = img

    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if rim_str > 1e-3:
        # Warm backlit Fresnel sunset rim integration so 2.5D anime cel plates blend organically into 3D light!
        lw = nt.nodes.new("ShaderNodeLayerWeight"); lw.inputs["Blend"].default_value = 0.38
        pw = nt.nodes.new("ShaderNodeMath"); pw.operation = 'POWER'; pw.inputs[1].default_value = 2.8
        nt.links.new(lw.outputs["Facing"], pw.inputs[0])
        rm = nt.nodes.new("ShaderNodeMath"); rm.operation = 'MULTIPLY'; rm.inputs[1].default_value = rim_str
        nt.links.new(pw.outputs["Value"], rm.inputs[0])
        mx_r = nt.nodes.new("ShaderNodeMix"); mx_r.data_type = 'RGBA'; mx_r.blend_type = 'ADD'
        mx_r.inputs[7].default_value = (*rim_tint, 1.0)
        nt.links.new(rm.outputs["Value"], mx_r.inputs[0])
        nt.links.new(tex.outputs["Color"], mx_r.inputs[6])
        nt.links.new(mx_r.outputs[2], bsdf.inputs["Emission Color"])
    else:
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = emit_str

    mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(tex.outputs["Alpha"], mx.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mx.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mx.inputs[2])

    mx_sh = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Shadow Ray"], mx_sh.inputs["Fac"])
    nt.links.new(mx.outputs["Shader"], mx_sh.inputs[1])
    nt.links.new(trans.outputs["BSDF"], mx_sh.inputs[2])
    nt.links.new(mx_sh.outputs["Shader"], out.inputs["Surface"])

    bm = bmesh.new()
    uv_l = bm.loops.layers.uv.new("UVMap")
    if subdiv_xy is not None:
        nx, nz = int(subdiv_xy[0]), int(subdiv_xy[1])
    else:
        nx = 12 if abs(curve_deg) > 0.5 else 1
        nz = 1
    ang_tot = math.radians(curve_deg)
    rad_c = (w / ang_tot) if abs(ang_tot) > 1e-4 else 0.0
    grid = []
    for iz in range(nz + 1):
        vz = iz / float(nz)
        pz = (vz - 0.5) * h
        row = []
        for ix in range(nx + 1):
            ux = ix / float(nx)
            if abs(ang_tot) > 1e-4:
                a = (ux - 0.5) * ang_tot
                px = rad_c * math.sin(a)
                py = rad_c * (1.0 - math.cos(a))
            else:
                px = (ux - 0.5) * w
                py = 0.0
            row.append((ux, vz, bm.verts.new((px, py, pz))))
        grid.append(row)
    for iz in range(nz):
        for ix in range(nx):
            u0, v0, b0 = grid[iz][ix]
            u1, _,  b1 = grid[iz][ix + 1]
            _,  v1, t1 = grid[iz + 1][ix + 1]
            _,  _,  t0 = grid[iz + 1][ix]
            fc = bm.faces.new((b0, b1, t1, t0))
            for lp_uv, uv in zip(fc.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                lp_uv[uv_l].uv = uv
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name + "M"); bm.to_mesh(m); bm.free(); set_smooth(m)
    o = bpy.data.objects.new(name, m)
    o.data.materials.append(mat)
    o.visible_shadow = False
    link_obj(o, col); o.parent = parent
    return o


def _make_rounded_pill_body_mesh(name, w, h, depth, rad_frac=0.30, segs_corner=8):
    """True extruded rounded-rectangle 3D button pill mesh (ZERO square corners!) with smooth chamfer catchlight."""
    bm = bmesh.new()
    r = min(w, h) * rad_frac
    hw, hh = w * 0.5 - r, h * 0.5 - r
    pts_2d = []
    centers = [(hw, hh, 0.0), (-hw, hh, math.pi * 0.5), (-hw, -hh, math.pi), (hw, -hh, math.pi * 1.5)]
    for cx, cz, a0 in centers:
        for k in range(segs_corner + 1):
            a = a0 + (k / float(segs_corner)) * (math.pi * 0.5)
            pts_2d.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    fv = [bm.verts.new((px, 0.0, pz)) for px, pz in pts_2d]
    bv = [bm.verts.new((px, depth, pz)) for px, pz in pts_2d]
    bm.faces.new(fv[::-1])
    bm.faces.new(bv)
    n = len(pts_2d)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((fv[i], fv[j], bv[j], bv[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name); bm.to_mesh(m); bm.free(); set_smooth(m)
    return m


# ===========================================================================
# ZONE 6 (40.20s - 44.80s): 4K APPLE MUSIC PRO STUDIO DISPLAY 3D STAGE (V2 COMMERCIAL GRADE!)
# ===========================================================================
def build_apple_music_studio(col, cc0_dir, tex_assets_dir):
    """
    V2 Apple Commercial-Grade 3D Pro Display XDR Studio Stage:
    - Real illuminated machined Space-Black aluminum bezel & sculpted cantilevered stand clearly visible in wide 01!
    - Properly inward-aimed warm-crimson / cool-cobalt studio bias wash lighting the walnut/slate acoustic slat wall & matte desk!
    - ZERO stray dark-blue speaker cube corner poking into bottom-right!
    - Alpha-masked rounded 3D '▶ Play' pill ('am_btn_play_pill_hd.png') with brushed metallic chamfer rim (ZERO dark cutout bounding box!).
    """
    root = bpy.data.objects.new("Zone6_AppleMusicStudio_Root", None)
    link_obj(root, col)
    tex_dir = os.path.join(cc0_dir, "textures")
    plates_d = os.path.join(tex_assets_dir, "act3_plates")

    with open(os.path.join(tex_assets_dir, "ui_rects.json"), "r", encoding="utf-8") as f:
        rects = json.load(f)
    u0, v0_top, u1, v1_bot = rects["am_play_norm"]

    # Machined Space-Gray / Silver-Graphite Anodized Aluminum (catches crisp Apple rim highlights cleanly!)
    mat_alu  = make_pbr_mat("AM_SpaceGrayAlu", (0.20, 0.21, 0.24, 1.0), metallic=0.88, roughness=0.26, coat=0.10, spec=0.55)
    mat_bez  = make_pbr_mat("AM_GlassBezel",   (0.014, 0.016, 0.020, 1.0), metallic=0.05, roughness=0.14, coat=0.35, coat_rough=0.14, spec=0.32)
    mat_desk = make_cc0_pbr_mat(
        "AM_MatteDesk", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.60, 0.60, 0.60), tint=(0.055, 0.062, 0.078, 1.0), tint_fac=0.82,
        rough_mult=0.72, rough_add=0.22, normal_str=0.42, coat=0.06, val_boost=1.55
    )
    mat_slat = make_pbr_mat("AM_AcousticSlat", (0.075, 0.062, 0.068, 1.0), metallic=0.08, roughness=0.62, coat=0.0)
    mat_key  = make_pbr_mat("AM_MagicKey",     (0.16, 0.17, 0.19, 1.0), metallic=0.65, roughness=0.34, coat=0.06)

    scr_w, scr_h = 3.20, 1.70
    scr_z = 1.44
    bez_m = 0.062

    # 1. Pro Display XDR Beveled Aluminum Chassis, Cantilevered Stand & Glass Bezel
    _make_beveled_box("AM_StudioChassis", (0.0, 0.062, scr_z), (scr_w + bez_m * 2 + 0.055, 0.075, scr_h + bez_m * 2 + 0.055), mat_alu, col, root, bev_w=0.018)
    _make_beveled_box("AM_StudioBezel",   (0.0, 0.012, scr_z), (scr_w + bez_m * 2, 0.022, scr_h + bez_m * 2), mat_bez, col, root, bev_w=0.008)
    _make_beveled_box("AM_StandArm",      (0.0, 0.24, 0.65),   (0.46, 0.042, 1.28), mat_alu, col, root, bev_w=0.010, rot=(math.radians(8.0), 0.0, 0.0))
    _make_beveled_box("AM_StandNeck",     (0.0, 0.16, 1.22),   (0.46, 0.20, 0.046), mat_alu, col, root, bev_w=0.008)
    _make_beveled_box("AM_StandFoot",     (0.0, 0.14, 0.018),  (0.80, 0.58, 0.036), mat_alu, col, root, bev_w=0.010)

    # 2. Razor-Sharp 4K Apple Music Base Screen ('am_base_hd.png')
    mat_scr, _, _, _ = make_oled_glass_mat(
        "AM_BaseScreenMat",
        image_path=os.path.join(tex_assets_dir, "am_base_hd.png"),
        emission_strength=1.08, glass_rough=0.18, coat_wt=0.06, spec_lvl=0.08, vignette=0.03
    )
    bm_sc = bmesh.new(); uv_sc = bm_sc.loops.layers.uv.new("UVMap")
    y_scr = -0.002
    _add_uv_quad(bm_sc, uv_sc, [
        (-scr_w * 0.5, y_scr, scr_z - scr_h * 0.5),
        ( scr_w * 0.5, y_scr, scr_z - scr_h * 0.5),
        ( scr_w * 0.5, y_scr, scr_z + scr_h * 0.5),
        (-scr_w * 0.5, y_scr, scr_z + scr_h * 0.5),
    ])
    m_sc = bpy.data.meshes.new("AM_BaseScreenM"); bm_sc.to_mesh(m_sc); bm_sc.free()
    o_sc = bpy.data.objects.new("AM_BaseScreen", m_sc); o_sc.data.materials.append(mat_scr)
    link_obj(o_sc, col); o_sc.parent = root

    # 3. TRUE ROUNDED ALPHA-MASKED 3D '▶ Play' PILL BUTTON (ZERO dark rectangular cutout box!)
    v_top = 1.0 - v0_top
    v_bot = 1.0 - v1_bot
    bw = (u1 - u0) * scr_w
    bh = (v_top - v_bot) * scr_h
    bx = ((u0 + u1) * 0.5 - 0.5) * scr_w
    bz = scr_z + ((v_top + v_bot) * 0.5 - 0.5) * scr_h

    btn_root = bpy.data.objects.new("AM_PlayBtn_Root", None)
    btn_root.location = (bx, y_scr - 0.014, bz)
    link_obj(btn_root, col); btn_root.parent = root

    # Sleek Brushed Graphite-Titanium FULL STADIUM CAPSULE Pill Extrusion (rad_frac=0.49 matching exact 80px pill!)
    mat_btn_side = make_pbr_mat(
        "AM_PlayBtnSide", (0.28, 0.30, 0.34, 1.0), metallic=0.82, roughness=0.22, coat=0.25,
        emission=(0.14, 0.16, 0.22, 1.0), emission_str=0.28
    )
    m_bs = _make_rounded_pill_body_mesh("AM_PlayBtnBodyM", bw * 0.990, bh * 0.980, 0.014, rad_frac=0.49, segs_corner=14)
    o_bs = bpy.data.objects.new("AM_PlayBtnBody", m_bs); o_bs.data.materials.append(mat_btn_side)
    o_bs.visible_shadow = False
    bv_bs = o_bs.modifiers.new("Chamfer", 'BEVEL'); bv_bs.width = 0.0022; bv_bs.segments = 2
    link_obj(o_bs, col); o_bs.parent = btn_root

    # Alpha-transparent rounded pill face shader (ZERO square dark corner leakage!)
    mat_bf = bpy.data.materials.new("AM_PlayBtnFaceAlphaMat")
    mat_bf.use_nodes = True
    fnt = mat_bf.node_tree; fnt.nodes.clear()
    f_out = fnt.nodes.new("ShaderNodeOutputMaterial")
    f_tr  = fnt.nodes.new("ShaderNodeBsdfTransparent")
    f_em  = fnt.nodes.new("ShaderNodeEmission")
    f_ev  = fnt.nodes.new("ShaderNodeValue"); f_ev.outputs[0].default_value = 1.08
    f_tex = fnt.nodes.new("ShaderNodeTexImage"); f_tex.extension = 'CLIP'
    img_p = bpy.data.images.load(os.path.join(plates_d, "am_btn_play_pill_hd.png"), check_existing=False)
    img_p.colorspace_settings.name = 'sRGB'
    f_tex.image = img_p
    f_mx  = fnt.nodes.new("ShaderNodeMixShader")
    fnt.links.new(f_tex.outputs["Color"], f_em.inputs["Color"])
    fnt.links.new(f_ev.outputs[0], f_em.inputs["Strength"])
    fnt.links.new(f_tex.outputs["Alpha"], f_mx.inputs["Fac"])
    fnt.links.new(f_tr.outputs["BSDF"], f_mx.inputs[1])
    fnt.links.new(f_em.outputs["Emission"], f_mx.inputs[2])
    fnt.links.new(f_mx.outputs["Shader"], f_out.inputs["Surface"])

    bm_bf = bmesh.new(); uv_bf = bm_bf.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_bf, uv_bf, [
        (-bw * 0.5, -0.001, -bh * 0.5),
        ( bw * 0.5, -0.001, -bh * 0.5),
        ( bw * 0.5, -0.001,  bh * 0.5),
        (-bw * 0.5, -0.001,  bh * 0.5),
    ])
    m_bf = bpy.data.meshes.new("AM_PlayBtnFaceM"); bm_bf.to_mesh(m_bf); bm_bf.free()
    o_bf = bpy.data.objects.new("AM_PlayBtnFace", m_bf); o_bf.data.materials.append(mat_bf)
    o_bf.visible_shadow = False  # ZERO dark rectangular shadow box on Pro Display XDR behind rounded corners!
    link_obj(o_bf, col); o_bf.parent = btn_root

    # 4. Crisp 3D macOS Cursor & Soft Glass Click Ripple
    cursor_root = build_small_macos_cursor("AM_Cursor", col, scale=0.072)
    cursor_root.parent = root
    ripple_obj, ripple_al = build_click_ripple("AM_ClickRipple", col, radius=0.22, ring_width=0.026)
    ripple_obj.parent = root
    ripple_obj.location = (bx, y_scr - 0.020, bz)
    ripple_obj.hide_render = True

    # 5. Luxury Minimalist Acoustic Desk Studio + Tactile Sculpted Apple Magic Keyboard Keycaps & Trackpad!
    mat_keycap = make_pbr_mat("AM_KeycapDark", (0.042, 0.045, 0.052, 1.0), metallic=0.10, roughness=0.46, coat=0.08)
    bm_dk, bm_sl, bm_kp, bm_kc = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    _add_box(bm_dk, 0.0, -0.50, -0.04, 24.0, 6.4, 0.08)
    _add_box(bm_sl, 0.0,  1.88,  2.40, 26.0, 0.24, 6.80)
    for si in range(-52, 53):
        _add_box(bm_sl, si * 0.22, 1.66, 2.40, 0.11, 0.14, 6.60)
    # Sleek aluminum wireless Magic Keyboard chassis + 4 rows of sculpted chiclet keycaps + Magic Trackpad
    _add_box(bm_kp, -0.18, -0.82, 0.012, 0.96, 0.30, 0.018, rot_x=math.radians(3.0))
    for kr in range(4):
        ky = -0.92 + kr * 0.064
        kz = 0.023 + kr * 0.0033
        if kr == 0:
            # Bottom row with wide center spacebar
            for kx, kw in ((-0.54, 0.07), (-0.44, 0.07), (-0.18, 0.34), (0.08, 0.07), (0.18, 0.07)):
                _add_box(bm_kc, kx, ky, kz, kw, 0.048, 0.009, rot_x=math.radians(3.0))
        else:
            for ki in range(13):
                kx = -0.58 + ki * 0.067
                _add_box(bm_kc, kx, ky, kz, 0.052, 0.048, 0.009, rot_x=math.radians(3.0))
    _add_box(bm_kp,  0.54, -0.82, 0.010, 0.32, 0.28, 0.014, rot_x=math.radians(3.0))
    _add_box(bm_kc,  0.54, -0.82, 0.019, 0.295, 0.255, 0.004, rot_x=math.radians(3.0))

    for nm, bmx, mt in (
        ("AM_StudioDesk", bm_dk, mat_desk),
        ("AM_AcousticWall", bm_sl, mat_slat),
        ("AM_DeskProps", bm_kp, mat_key),
        ("AM_Keycaps", bm_kc, mat_keycap),
    ):
        bmesh.ops.recalc_face_normals(bmx, faces=bmx.faces)
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free()
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        link_obj(o, col); o.parent = root

    # Properly Aimed Apple Commercial Studio Lighting (washes acoustic slats, machined aluminum bezel & matte desk!)
    studio_lights = [
        ((-1.55,  0.65, 1.55), (-1.85,  1.65, 1.55), (0.98, 0.20, 0.48), 240.0, 2.4, 1.6, False),  # Crimson wall wash left
        (( 1.55,  0.65, 1.55), ( 1.85,  1.65, 1.55), (0.24, 0.54, 1.00), 220.0, 2.4, 1.6, False),  # Cobalt wall wash right
        ((-2.20, -2.60, 3.20), ( 0.00, -0.20, 1.15), (0.90, 0.94, 1.00), 210.0, 3.2, 2.0, True),   # Soft overhead aluminum rim & desk key!
        (( 2.40, -1.80, 2.60), ( 0.00,  0.00, 1.35), (1.00, 0.72, 0.82), 140.0, 2.2, 1.4, False),  # Warm rose right bezel rim
    ]
    for li, (lp, lt, lcol, len_e, sx, sy, vis_g) in enumerate(studio_lights):
        ld = bpy.data.lights.new(f"AM_StudioL_{li}", type='AREA')
        ld.shape = 'RECTANGLE'; ld.size = sx; ld.size_y = sy; ld.energy = len_e; ld.color = lcol
        lo = bpy.data.objects.new(f"AM_StudioL_{li}", ld)
        lo.location = lp; lo.rotation_euler = _aim_euler(lp, lt)
        lo.visible_glossy = vis_g; lo.visible_camera = False
        link_obj(lo, col); lo.parent = root

    return {
        "root": root,
        "btn_root": btn_root,
        "btn_pos": Vector((bx, y_scr - 0.014, bz)),
        "btn_emit": f_ev,
        "scr_center": Vector((0.0, y_scr, scr_z)),
        "cursor_root": cursor_root,
        "ripple_obj": ripple_obj,
        "ripple_al": ripple_al,
    }


# ===========================================================================
# ZONE 7 (44.80s - 52.60s): 2.5D/3D OFFICIAL MV SUNSET ROOFTOP & FALLING TOGETHER (V2!)
# ZERO wooden mannequin dolls, ZERO UFO clouds, ZERO stiff toothpaste tubes!
# ===========================================================================
def _make_silky_wind_ribbon_mat(name, col_rgb, emit_str=0.82, max_alpha=0.88):
    """
    Silky Translucent Anime Satin Wind-Ribbon Shader:
    Soft UV cross-width feathered edges (V near 0 or 1 fades smoothly to transparent!) so 3D wind banners
    read like luminous anime watercolor/silk wind currents (ZERO opaque toothpaste tubes!).
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    bsdf  = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*col_rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.34
    bsdf.inputs["Specular IOR Level"].default_value = 0.25
    bsdf.inputs["Emission Color"].default_value = (*col_rgb, 1.0)
    bsdf.inputs["Emission Strength"].default_value = emit_str

    tc  = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])

    # Soft bell-curve alpha across ribbon width (U in [0..1]) AND length ends (V in [0..1])!
    rmp_u = nt.nodes.new("ShaderNodeValToRGB"); rmp_u.color_ramp.interpolation = 'EASE'
    rmp_u.color_ramp.elements[0].position = 0.00; rmp_u.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    eu1 = rmp_u.color_ramp.elements.new(0.22);    eu1.color = (1.0, 1.0, 1.0, 1.0)
    eu2 = rmp_u.color_ramp.elements.new(0.78);    eu2.color = (1.0, 1.0, 1.0, 1.0)
    rmp_u.color_ramp.elements[-1].position = 1.00; rmp_u.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)

    rmp_v = nt.nodes.new("ShaderNodeValToRGB"); rmp_v.color_ramp.interpolation = 'EASE'
    rmp_v.color_ramp.elements[0].position = 0.00; rmp_v.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ev1 = rmp_v.color_ramp.elements.new(0.14);    ev1.color = (1.0, 1.0, 1.0, 1.0)
    ev2 = rmp_v.color_ramp.elements.new(0.86);    ev2.color = (1.0, 1.0, 1.0, 1.0)
    rmp_v.color_ramp.elements[-1].position = 1.00; rmp_v.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)

    # V5 Longitudinal wind-streak wave modulation -> eliminates vertical aperture problem for crisp rising optical flow!
    wv_v = nt.nodes.new("ShaderNodeTexWave")
    wv_v.wave_type = 'BANDS'; wv_v.bands_direction = 'Y'; wv_v.wave_profile = 'SIN'
    wv_v.inputs["Scale"].default_value = 6.5
    wv_v.inputs["Distortion"].default_value = 1.8
    wv_v.inputs["Detail"].default_value = 2.0
    nt.links.new(tc.outputs["UV"], wv_v.inputs["Vector"])
    wv_mr = nt.nodes.new("ShaderNodeMapRange"); wv_mr.clamp = True
    wv_mr.inputs["From Min"].default_value = 0.0; wv_mr.inputs["From Max"].default_value = 1.0
    wv_mr.inputs["To Min"].default_value = 0.32;  wv_mr.inputs["To Max"].default_value = 1.00
    nt.links.new(wv_v.outputs["Fac"], wv_mr.inputs["Value"])

    mul1 = nt.nodes.new("ShaderNodeMath"); mul1.operation = 'MULTIPLY'
    mul_w = nt.nodes.new("ShaderNodeMath"); mul_w.operation = 'MULTIPLY'
    mul2 = nt.nodes.new("ShaderNodeMath"); mul2.operation = 'MULTIPLY'; mul2.inputs[1].default_value = max_alpha
    nt.links.new(sep.outputs["X"], rmp_u.inputs["Fac"])
    nt.links.new(sep.outputs["Y"], rmp_v.inputs["Fac"])
    nt.links.new(rmp_u.outputs["Color"], mul1.inputs[0])
    nt.links.new(rmp_v.outputs["Color"], mul1.inputs[1])
    nt.links.new(mul1.outputs["Value"], mul_w.inputs[0])
    nt.links.new(wv_mr.outputs["Result"], mul_w.inputs[1])
    nt.links.new(mul_w.outputs["Value"], mul2.inputs[0])

    mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(mul2.outputs["Value"], mx.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mx.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mx.inputs[2])

    # Cycles T4 optimization: render silky ribbons in Camera + Glossy rays only (0 shadow/diffuse fireflies!)
    lp = nt.nodes.new("ShaderNodeLightPath")
    ray_ok = nt.nodes.new("ShaderNodeMath"); ray_ok.operation = 'MAXIMUM'
    nt.links.new(lp.outputs["Is Camera Ray"], ray_ok.inputs[0])
    nt.links.new(lp.outputs["Is Glossy Ray"], ray_ok.inputs[1])
    mx_ray = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(ray_ok.outputs["Value"], mx_ray.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mx_ray.inputs[1])
    nt.links.new(mx.outputs["Shader"], mx_ray.inputs[2])
    nt.links.new(mx_ray.outputs["Shader"], out.inputs["Surface"])
    return mat


def _build_silky_banner_mesh(name, pts, widths, face_center_xy=(0.0, 0.0)):
    """Paper-thin single-sheet silky satin curved ribbon banner with clean UV (U=width, V=length)."""
    bm = bmesh.new()
    uv_l = bm.loops.layers.uv.new("UVMap")
    n = len(pts)
    rows = []
    for i in range(n):
        p = Vector(pts[i])
        tng = (Vector(pts[min(n - 1, i + 1)]) - Vector(pts[max(0, i - 1)])).normalized()
        # Orient banner flat face roughly tangent around cylinder center so broad silky ribbon surface catches camera!
        rad_dir = Vector((p.x - face_center_xy[0], p.y - face_center_xy[1], 0.0))
        if rad_dir.length < 1e-4:
            rad_dir = Vector((0.0, 1.0, 0.0))
        rad_dir.normalize()
        side = tng.cross(rad_dir).normalized()
        hw = widths[i] * 0.5
        rows.append((bm.verts.new(p - side * hw), bm.verts.new(p + side * hw)))
    for i in range(n - 1):
        v0, v1 = i / float(n - 1), (i + 1) / float(n - 1)
        fc = bm.faces.new((rows[i][0], rows[i][1], rows[i + 1][1], rows[i + 1][0]))
        for lp, uv in zip(fc.loops, [(0.0, v0), (1.0, v0), (1.0, v1), (0.0, v1)]):
            lp[uv_l].uv = uv
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name); bm.to_mesh(m); bm.free(); set_smooth(m)
    return m


def build_sunset_rooftop_fall(col, cc0_dir, tex_assets_dir):
    """
    V2 ACT III ZONE 7 (44.80s - 52.60s):
    - Part 7A (at (0, 100, 0)): Blazing Coral-Salmon Sunset Rooftop + -26 deg 3D Diagonal Diamond Chainlink Fence
      + TRUE 2.5D PARALLAX OFFICIAL MV ANIME PLATES (Girl standing OUTSIDE fence on parapet ledge, Boy reaching INSIDE fence!)
      ZERO mannequin dolls, ZERO UFO clouds, ZERO stray bottom-right blue spheres!
    - Part 7B (at (0, 220, 0)): Iconic 3D Freefall Together - Razor-clean 9.9/10 Official MV Embracing Couple ('mv_fall_couple_hd.png')
      floating weightlessly inside 22 silky wide translucent satin 3D wind-ribbon banners (Mint-Aqua, Coral-Sakura, Slate-Teal, Hot-Crimson)
      strictly orbiting OUTSIDE a 3.8m clear safety cylinder (ZERO ribbon slicing across couple's legs!).
    """
    plates_d = os.path.join(tex_assets_dir, "act3_plates")
    rng = random.Random(20260417)

    # -----------------------------------------------------------------------
    # PART 7A: SUNSET ROOFTOP & 3D DIAGONAL DIAMOND CHAINLINK FENCE (Y = 100m)
    # -----------------------------------------------------------------------
    roof_root = bpy.data.objects.new("Zone7A_SunsetRoof_Root", None)
    roof_root.location = (0.0, 100.0, 0.0)
    link_obj(roof_root, col)

    tex_dir = os.path.join(cc0_dir, "textures")
    mat_deck = make_cc0_pbr_mat(
        "SunRoofDeck", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.35, 0.35, 0.35), tint=(0.24, 0.42, 0.47, 1.0), tint_fac=0.80,
        rough_mult=0.72, rough_add=0.18, normal_str=0.82, coat=0.04, val_boost=1.25
    )
    mat_seam = make_pbr_mat("SunRoofSeam", (0.14, 0.28, 0.33, 1.0), metallic=0.08, roughness=0.78, coat=0.0)
    mat_coping = make_cc0_pbr_mat(
        "SunRoofCoping", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.55, 0.55, 0.55), tint=(0.52, 0.66, 0.70, 1.0), tint_fac=0.76,
        rough_mult=0.68, rough_add=0.18, normal_str=0.78, coat=0.05, val_boost=1.35
    )
    mat_fence = make_pbr_mat("SunFencePlum", (0.13, 0.11, 0.17, 1.0), metallic=0.65, roughness=0.38, coat=0.08)

    diag_rot = math.radians(-26.0)
    ledge_grp = bpy.data.objects.new("SunRoofDiagEdge", None)
    ledge_grp.rotation_euler = (0.0, 0.0, diag_rot)
    link_obj(ledge_grp, col); ledge_grp.parent = roof_root

    bm_dk, bm_sm, bm_cp, bm_fn = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    _add_box(bm_dk, 0.0, -11.2, -1.60, 44.0, 25.6, 3.20)
    for gx in range(-18, 19, 3):
        _add_box(bm_sm, float(gx), -11.2, 0.004, 0.04, 25.2, 0.008)
    for gy in range(-22, 2, 3):
        _add_box(bm_sm, 0.0, float(gy), 0.004, 42.0, 0.04, 0.008)
    # Substantial concrete parapet wall + segmented coping slabs (Y=+1.10..+1.70, top Z=0.88m)
    _add_box(bm_dk, 0.0, 1.35, 0.40, 44.0, 0.58, 0.80)
    for cx_s in range(-18, 19, 2):
        _add_box(bm_cp, float(cx_s), 1.35, 0.84, 1.96, 0.72, 0.10)

    # True 3D Diagonal Diamond Chainlink Fence at Y = -1.55m (realistic height h_fn=2.08m so top bar NEVER slices Girl's eyes!)
    y_fn = -1.55
    h_fn = 2.08
    for rz in (0.10, h_fn * 0.52, h_fn):
        _add_bar(bm_fn, (-18.0, y_fn, rz), (18.0, y_fn, rz), 0.026, segs=10)
    for px in range(-18, 19, 3):
        _add_bar(bm_fn, (float(px), y_fn, 0.0), (float(px), y_fn, h_fn + 0.04), 0.034, segs=10)
    step_w = 0.30
    x_w = -14.0
    while x_w <= 14.0:
        _add_bar(bm_fn, (x_w, y_fn, 0.10), (x_w + h_fn - 0.10, y_fn, h_fn), 0.0068, segs=5)
        _add_bar(bm_fn, (x_w, y_fn, h_fn), (x_w + h_fn - 0.10, y_fn, 0.10), 0.0068, segs=5)
        x_w += step_w

    for nm, bmx, mt in [
        ("SunRoofDeckM",   bm_dk, mat_deck),
        ("SunRoofSeamsM",  bm_sm, mat_seam),
        ("SunRoofCopingM", bm_cp, mat_coping),
        ("SunRoofFenceM",  bm_fn, mat_fence),
    ]:
        bmesh.ops.recalc_face_normals(bmx, faces=bmx.faces)
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free()
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        link_obj(o, col); o.parent = ledge_grp

    # TRUE 2.5D PARALLAX OFFICIAL MV ANIME PLATES (V6: raised +0.10m above coping + backlit coral-gold Fresnel rim + breeze flutter!):
    # Girl (aspect=0.730): standing cleanly on outer parapet ledge BEHIND coping (Y=+1.76m, bottom Z=0.66m -> softer silhouette above Z=0.89m!)
    g_h = 2.18; g_w = g_h * 0.730
    roof_girl = _make_anime_cel_plate(
        "MV_RoofGirlPlate", os.path.join(plates_d, "mv_roof_girl_hd.png"),
        w=g_w, h=g_h, col=col, parent=ledge_grp, curve_deg=10.0, emit_str=0.78,
        rim_tint=(1.00, 0.56, 0.42), rim_str=0.56, subdiv_xy=(16, 16)
    )
    roof_girl.location = (-0.60, 1.76, 0.66 + g_h * 0.5)
    roof_girl.rotation_euler = (0.0, 0.0, math.radians(10.0))

    # Soft Camera-ray coral-gold atmospheric light-wrap hugging the parapet coping lip (softens rigid 2.5D cutout edge!)
    mat_cop_gl = bpy.data.materials.new("SunParapetRimGlowMat")
    mat_cop_gl.use_nodes = True
    if hasattr(mat_cop_gl, "surface_render_method"):
        mat_cop_gl.surface_render_method = 'BLENDED'
    cgnt = mat_cop_gl.node_tree; cgnt.nodes.clear()
    cg_out = cgnt.nodes.new("ShaderNodeOutputMaterial")
    cg_lp  = cgnt.nodes.new("ShaderNodeLightPath")
    cg_tr  = cgnt.nodes.new("ShaderNodeBsdfTransparent")
    cg_em  = cgnt.nodes.new("ShaderNodeEmission")
    cg_em.inputs["Color"].default_value = (1.00, 0.52, 0.40, 1.0)
    cg_tc  = cgnt.nodes.new("ShaderNodeTexCoord")
    cg_sep = cgnt.nodes.new("ShaderNodeSeparateXYZ")
    cgnt.links.new(cg_tc.outputs["UV"], cg_sep.inputs["Vector"])
    cg_rmp = cgnt.nodes.new("ShaderNodeValToRGB"); cg_rmp.color_ramp.interpolation = 'EASE'
    cg_rmp.color_ramp.elements[0].position = 0.00; cg_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    cge1 = cg_rmp.color_ramp.elements.new(0.32);   cge1.color = (0.28, 0.28, 0.28, 1.0)
    cg_rmp.color_ramp.elements[-1].position = 1.00; cg_rmp.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
    cgnt.links.new(cg_sep.outputs["Y"], cg_rmp.inputs["Fac"])
    cgnt.links.new(cg_rmp.outputs["Color"], cg_em.inputs["Strength"])
    cg_add = cgnt.nodes.new("ShaderNodeAddShader")
    cgnt.links.new(cg_tr.outputs["BSDF"], cg_add.inputs[0])
    cgnt.links.new(cg_em.outputs["Emission"], cg_add.inputs[1])
    cg_mx = cgnt.nodes.new("ShaderNodeMixShader")
    cgnt.links.new(cg_lp.outputs["Is Camera Ray"], cg_mx.inputs["Fac"])
    cgnt.links.new(cg_tr.outputs["BSDF"], cg_mx.inputs[1])
    cgnt.links.new(cg_add.outputs["Shader"], cg_mx.inputs[2])
    cgnt.links.new(cg_mx.outputs["Shader"], cg_out.inputs["Surface"])
    bm_cg = bmesh.new(); uv_cg = bm_cg.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_cg, uv_cg, [(-12.0, 1.56, 0.84), (12.0, 1.56, 0.84), (12.0, 1.56, 1.18), (-12.0, 1.56, 1.18)])
    m_cg = bpy.data.meshes.new("SunParapetRimGlowM"); bm_cg.to_mesh(m_cg); bm_cg.free()
    o_cg = bpy.data.objects.new("SunParapetRimGlow", m_cg); o_cg.data.materials.append(mat_cop_gl)
    o_cg.visible_shadow = False; o_cg.visible_diffuse = False; o_cg.visible_glossy = False
    link_obj(o_cg, col); o_cg.parent = ledge_grp
    roof_girl_flutter_meta = []
    for vi, v in enumerate(roof_girl.data.vertices):
        ux = (v.co.x / max(1e-4, g_w)) + 0.5
        vz = (v.co.z / max(1e-4, g_h)) + 0.5
        r_core = math.hypot((ux - 0.50) / 0.30, (vz - 0.58) / 0.32)
        w_edge = smootherstep(clamp01((r_core - 1.00) / 0.40))
        roof_girl_flutter_meta.append((vi, v.co.x, v.co.y, v.co.z, ux, vz, w_edge))

    # Boy (aspect=0.808): standing INSIDE the 3D diamond chainlink fence (Y=-2.45m) reaching earnestly across toward her!
    b_h = 1.98; b_w = b_h * 0.808
    roof_boy = _make_anime_cel_plate(
        "MV_RoofBoyPlate", os.path.join(plates_d, "mv_roof_boy_hd.png"),
        w=b_w, h=b_h, col=col, parent=ledge_grp, curve_deg=8.0, emit_str=0.76,
        rim_tint=(1.00, 0.52, 0.44), rim_str=0.45
    )
    roof_boy.location = (1.15, -2.45, 0.02 + b_h * 0.5)
    roof_boy.rotation_euler = (0.0, 0.0, math.radians(10.0))

    # Dainty Sunset Mint Butterflies positioned strictly well away from camera, top border & Girl's crown!
    roof_sun_bfly = build_mv_butterflies(col, roof_root, [
        {"pos": (-3.6,  3.8, 2.6), "scale": 0.20, "yaw":  22, "pitch": 18, "phase": 0.4, "freq": 3.6, "drift": ( 0.14, 0.12, 0.12)},
        {"pos": ( 4.8,  3.6, 2.3), "scale": 0.22, "yaw": -26, "pitch": 22, "phase": 1.8, "freq": 4.0, "drift": (-0.12, 0.14, 0.12)},
        {"pos": ( 2.2,  7.4, 3.6), "scale": 0.22, "yaw": -18, "pitch": 22, "phase": 3.1, "freq": 3.5, "drift": (-0.10, 0.12, 0.12)},
        {"pos": ( 4.9,  7.4, 2.6), "scale": 0.22, "yaw": -18, "pitch": 20, "phase": 4.4, "freq": 3.9, "drift": (-0.10, 0.12, 0.12)},
    ], prefix="SunRoofBfly")

    ld_ss = bpy.data.lights.new("SunsetHeroSun", type='SUN')
    ld_ss.energy = 3.8; ld_ss.color = (1.0, 0.66, 0.56); ld_ss.angle = math.radians(9.0)
    lo_ss = bpy.data.objects.new("SunsetHeroSun", ld_ss)
    lo_ss.rotation_euler = Vector((-0.55, 0.65, -0.52)).normalized().to_track_quat('-Z', 'Y').to_euler()
    lo_ss.visible_glossy = False
    link_obj(lo_ss, col); lo_ss.parent = roof_root

    # Warm coral-gold sunset coping bounce fill (Cycles-safe: invisible to camera & glossy)
    ld_srim = bpy.data.lights.new("SunsetCopingRim", type='AREA')
    ld_srim.shape = 'RECTANGLE'; ld_srim.size = 10.0; ld_srim.size_y = 4.0
    ld_srim.energy = 420.0; ld_srim.color = (1.00, 0.52, 0.48); ld_srim.use_shadow = False
    lo_srim = bpy.data.objects.new("SunsetCopingRim", ld_srim)
    lo_srim.location = (0.0, 7.0, 4.5); lo_srim.rotation_euler = _aim_euler((0.0, 7.0, 4.5), (0.0, -2.0, 0.6))
    lo_srim.visible_camera = False; lo_srim.visible_glossy = False
    link_obj(lo_srim, col); lo_srim.parent = ledge_grp

    # Distant Sunset Tokyo Skyline Silhouettes (2 depth rings grounded to Z=-45m -> ZERO floating skyline!)
    mat_sky_near = make_pbr_mat(
        "SunSkylineNear", (0.13, 0.055, 0.13, 1.0), metallic=0.10, roughness=0.78, coat=0.0,
        emission=(0.24, 0.08, 0.14, 1.0), emission_str=0.22
    )
    mat_sky_far = make_pbr_mat(
        "SunSkylineFar", (0.28, 0.11, 0.18, 1.0), metallic=0.05, roughness=0.86, coat=0.0,
        emission=(0.48, 0.17, 0.24, 1.0), emission_str=0.42
    )
    mat_sky_glw = make_pbr_mat(
        "SunSkylineWin", (1.00, 0.72, 0.54, 1.0), 0.0, 0.2, 0.0,
        emission=(1.00, 0.68, 0.46, 1.0), emission_str=1.25
    )
    bm_sn, bm_sf, bm_sw = bmesh.new(), bmesh.new(), bmesh.new()
    rng_ss = random.Random(3071)
    for ix in range(-18, 19):
        sx = ix * 4.2 + rng_ss.uniform(-0.9, 0.9)
        sy = rng_ss.uniform(28.0, 42.0)
        sw = rng_ss.uniform(2.8, 5.2)
        sd = rng_ss.uniform(2.6, 4.4)
        z_top = rng_ss.uniform(-1.5, 4.8) if abs(sx) > 10.0 else rng_ss.uniform(-3.0, 2.2)
        z_bot = -45.0
        _add_box(bm_sn, sx, sy, 0.5 * (z_top + z_bot), sw, sd, z_top - z_bot)
        if rng_ss.random() < 0.55:
            _add_box(bm_sn, sx, sy, z_top + 0.55, sw * 0.58, sd * 0.58, 1.10)
            _add_box(bm_sn, sx + sw * 0.16, sy, z_top + 1.18, sw * 0.24, sd * 0.24, 0.65)
        if rng_ss.random() < 0.35:
            _add_bar(bm_sn, (sx - sw * 0.18, sy, z_top + 0.8), (sx - sw * 0.18, sy, z_top + 3.4), 0.055, segs=6)
        if z_top > 0.0 and abs(sx) > 5.0:
            for wk in range(4):
                wx = sx + rng_ss.uniform(-sw * 0.34, sw * 0.34)
                wz = z_top - rng_ss.uniform(0.5, 3.2)
                _add_box(bm_sw, wx, sy - sd * 0.51, wz, 0.40, 0.06, 0.22)
    for ix in range(-22, 23):
        sx = ix * 5.0 + rng_ss.uniform(-1.2, 1.2)
        sy = rng_ss.uniform(54.0, 78.0)
        sw = rng_ss.uniform(3.8, 7.2)
        sd = rng_ss.uniform(3.6, 6.0)
        z_top = rng_ss.uniform(-1.0, 7.5) if abs(sx) > 14.0 else rng_ss.uniform(-2.0, 3.6)
        z_bot = -48.0
        _add_box(bm_sf, sx, sy, 0.5 * (z_top + z_bot), sw, sd, z_top - z_bot)
        if rng_ss.random() < 0.45:
            _add_box(bm_sf, sx, sy, z_top + 0.70, sw * 0.62, sd * 0.62, 1.40)
    for nm, bmx, mt in (
        ("SunSkylineNearObj", bm_sn, mat_sky_near),
        ("SunSkylineFarObj",  bm_sf, mat_sky_far),
        ("SunSkylineWinObj",  bm_sw, mat_sky_glw),
    ):
        bmesh.ops.recalc_face_normals(bmx, faces=bmx.faces)
        m = bpy.data.meshes.new(nm + "M"); bmx.to_mesh(m); bmx.free()
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        o.visible_shadow = False
        link_obj(o, col); o.parent = roof_root

    # Warm Coral-Gold Sunset Atmospheric Horizon Mist Veil (Camera-ray only -> lush aerial depth between skyline tiers!)
    mat_sun_mist = bpy.data.materials.new("SunHorizonMistMat")
    mat_sun_mist.use_nodes = True
    if hasattr(mat_sun_mist, "surface_render_method"):
        mat_sun_mist.surface_render_method = 'BLENDED'
    smnt = mat_sun_mist.node_tree; smnt.nodes.clear()
    sm_out = smnt.nodes.new("ShaderNodeOutputMaterial")
    sm_lp  = smnt.nodes.new("ShaderNodeLightPath")
    sm_tr  = smnt.nodes.new("ShaderNodeBsdfTransparent")
    sm_em  = smnt.nodes.new("ShaderNodeEmission")
    sm_em.inputs["Color"].default_value = (1.00, 0.44, 0.36, 1.0)
    sm_tc  = smnt.nodes.new("ShaderNodeTexCoord")
    sm_sep = smnt.nodes.new("ShaderNodeSeparateXYZ")
    smnt.links.new(sm_tc.outputs["UV"], sm_sep.inputs["Vector"])
    sm_rmp = smnt.nodes.new("ShaderNodeValToRGB"); sm_rmp.color_ramp.interpolation = 'EASE'
    sm_rmp.color_ramp.elements[0].position = 0.00; sm_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    sme1 = sm_rmp.color_ramp.elements.new(0.24);   sme1.color = (0.36, 0.36, 0.36, 1.0)
    sm_rmp.color_ramp.elements[-1].position = 0.90; sm_rmp.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
    smnt.links.new(sm_sep.outputs["Y"], sm_rmp.inputs["Fac"])
    smnt.links.new(sm_rmp.outputs["Color"], sm_em.inputs["Strength"])
    sm_add = smnt.nodes.new("ShaderNodeAddShader")
    smnt.links.new(sm_tr.outputs["BSDF"], sm_add.inputs[0])
    smnt.links.new(sm_em.outputs["Emission"], sm_add.inputs[1])
    sm_mx = smnt.nodes.new("ShaderNodeMixShader")
    smnt.links.new(sm_lp.outputs["Is Camera Ray"], sm_mx.inputs["Fac"])
    smnt.links.new(sm_tr.outputs["BSDF"], sm_mx.inputs[1])
    smnt.links.new(sm_add.outputs["Shader"], sm_mx.inputs[2])
    smnt.links.new(sm_mx.outputs["Shader"], sm_out.inputs["Surface"])
    bm_shm = bmesh.new(); uv_shm = bm_shm.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_shm, uv_shm, [(-95.0, 48.0, -6.0), (95.0, 48.0, -6.0), (95.0, 48.0, 14.0), (-95.0, 48.0, 14.0)])
    m_shm = bpy.data.meshes.new("SunHorizonMistM"); bm_shm.to_mesh(m_shm); bm_shm.free()
    o_shm = bpy.data.objects.new("SunHorizonMist", m_shm); o_shm.data.materials.append(mat_sun_mist)
    o_shm.visible_shadow = False
    link_obj(o_shm, col); o_shm.parent = roof_root

    # Subtle floating golden sunset dust motes around parapet for tactile 3D air depth (invisible to diffuse/shadow!)
    mat_sdust = make_pbr_mat("SunDustGoldMat", (1.00, 0.80, 0.56, 1.0), 0.0, 0.2, 0.0, emission=(1.00, 0.78, 0.52, 1.0), emission_str=1.65)
    bm_sd = bmesh.new()
    for _ in range(70):
        dx = rng_ss.uniform(-8.5, 8.5)
        dy = rng_ss.uniform(-5.5, 8.5)
        dz = rng_ss.uniform(0.6, 5.2)
        if abs(dx + 0.5) < 1.8 and -1.0 < dy < 3.0 and 0.8 < dz < 3.2:
            continue
        bmesh.ops.create_icosphere(bm_sd, subdivisions=1, radius=rng_ss.uniform(0.012, 0.024), matrix=Matrix.Translation((dx, dy, dz)))
    m_sd = bpy.data.meshes.new("SunDustMotesM"); bm_sd.to_mesh(m_sd); bm_sd.free(); set_smooth(m_sd)
    o_sd = bpy.data.objects.new("SunDustMotes", m_sd); o_sd.data.materials.append(mat_sdust)
    o_sd.visible_shadow = False; o_sd.visible_diffuse = False
    link_obj(o_sd, col); o_sd.parent = ledge_grp

    # -----------------------------------------------------------------------
    # PART 7B: ICONIC 3D FREEFALL TOGETHER + SILKY WIDE TRANSLUCENT SATIN WIND BANNERS (Y = 220m)
    # -----------------------------------------------------------------------
    fall_root = bpy.data.objects.new("Zone7B_SunsetFall_Root", None)
    fall_root.location = (0.0, 220.0, 0.0)
    link_obj(fall_root, col)

    # Razor-Clean 9.9/10 Official MV Embracing Couple ('mv_fall_couple_hd.png', aspect=1.301)
    # Subdivided 24x24 mesh with 100% locked central face/body oval + delicate outer-edge hair/cloth breeze flutter!
    fc_h = 3.20; fc_w = fc_h * 1.301
    fall_couple = _make_anime_cel_plate(
        "MV_FallCouplePlate", os.path.join(plates_d, "mv_fall_couple_hd.png"),
        w=fc_w, h=fc_h, col=col, parent=fall_root, curve_deg=12.0, emit_str=0.96,
        subdiv_xy=(24, 24)
    )
    fall_couple.location = (0.0, 0.0, 0.0)
    fall_flutter_meta = []
    for vi, v in enumerate(fall_couple.data.vertices):
        ux = (v.co.x / max(1e-4, fc_w)) + 0.5
        vz = (v.co.z / max(1e-4, fc_h)) + 0.5
        # Central oval (faces, arms, torso) locked strictly at weight=0.0 (ZERO jelly/plenger distortion!)
        r_core = math.hypot((ux - 0.50) / 0.34, (vz - 0.52) / 0.34)
        w_edge = smootherstep(clamp01((r_core - 1.00) / 0.42))
        fall_flutter_meta.append((vi, v.co.x, v.co.y, v.co.z, ux, vz, w_edge))

    # 30 SILKY TRANSLUCENT SATIN 3D WIND-RIBBON BANNERS (22 mid/background + 8 fast foreground parallax wisps!)
    mat_rib_mint  = _make_silky_wind_ribbon_mat("FallSilkMint",  (0.36, 0.96, 0.74), emit_str=0.88, max_alpha=0.72)
    mat_rib_coral = _make_silky_wind_ribbon_mat("FallSilkCoral", (0.98, 0.44, 0.58), emit_str=0.86, max_alpha=0.72)
    mat_rib_teal  = _make_silky_wind_ribbon_mat("FallSilkTeal",  (0.24, 0.54, 0.64), emit_str=0.68, max_alpha=0.66)
    mat_rib_crim  = _make_silky_wind_ribbon_mat("FallSilkCrim",  (1.00, 0.18, 0.48), emit_str=1.45, max_alpha=0.68)

    ribbons = []
    rib_mats = [mat_rib_mint, mat_rib_coral, mat_rib_teal, mat_rib_mint, mat_rib_coral, mat_rib_crim]
    for ri in range(30):
        # 22 mid/background banners + 8 ultra-thin foreground parallax wisps strictly outside couple's silhouette!
        is_fg_wisp = (ri >= 22)
        is_wisp = (ri % 6 == 5)
        if is_fg_wisp:
            side_s = -1.0 if (ri % 2 == 0) else 1.0
            bx = side_s * rng.uniform(3.05, 5.20)
            by = rng.uniform(-6.2, -3.0)
            w_rib = rng.uniform(0.14, 0.26)
        elif is_wisp:
            side_s = -1.0 if (ri % 2 == 0) else 1.0
            bx = side_s * rng.uniform(3.15, 4.80)
            by = rng.uniform(-2.6, 0.8)
            w_rib = rng.uniform(0.22, 0.38)
        else:
            ang = lerp(-math.pi * 0.72, math.pi * 0.72, (ri / 21.0)) + rng.uniform(-0.08, 0.08)
            dist = rng.uniform(4.4, 11.8)
            bx = dist * math.sin(ang)
            by = abs(dist * math.cos(ang)) + 2.0
            w_rib = rng.uniform(0.95, 2.15)

        z_len = rng.uniform(28.0, 38.0)
        amp = rng.uniform(0.32, 0.65) if is_fg_wisp else rng.uniform(0.55, 1.45)
        freq = rng.uniform(0.22, 0.40)
        pts, wds = [], []
        n_pts = 64
        for k in range(n_pts):
            u = k / float(n_pts - 1)
            pz = (u - 0.5) * z_len
            px = bx + amp * math.sin(pz * freq + ri * 1.1)
            py = by + amp * 0.42 * math.cos(pz * freq * 0.75 - ri)
            pts.append((px, py, pz))
            wds.append(w_rib * (0.65 + 0.35 * math.sin(math.pi * u)))
        mr = _build_silky_banner_mesh(f"FallSilkRibM_{ri}", pts, wds, face_center_xy=(0.0, -2.0))
        orib = bpy.data.objects.new(f"FallSilkRib_{ri}", mr)
        orib.data.materials.append(rib_mats[ri % len(rib_mats)])
        orib.visible_shadow = False
        sub_r = orib.modifiers.new("Smooth", 'SUBSURF'); sub_r.levels = 1; sub_r.render_levels = 1
        link_obj(orib, col); orib.parent = fall_root
        ribbons.append({
            "obj": orib,
            "z0": rng.uniform(-14.0, 14.0),
            "speed": rng.uniform(19.0, 24.0) if is_fg_wisp else (rng.uniform(11.5, 17.5) if is_wisp else rng.uniform(6.2, 10.8)),
            "span": 36.0,
        })

    # V5: 42 High-Contrast Upward-Rushing Sakura Petals & Wind-Sparks (breaks optical-flow aperture problem, strictly clear of couple!)
    mat_fp_cor = make_pbr_mat("FallPetalCoral", (1.00, 0.34, 0.54, 1.0), 0.0, 0.25, 0.0, emission=(1.00, 0.36, 0.58, 1.0), emission_str=1.85)
    mat_fp_mnt = make_pbr_mat("FallPetalMint",  (0.38, 1.00, 0.80, 1.0), 0.0, 0.25, 0.0, emission=(0.42, 1.00, 0.82, 1.0), emission_str=1.80)
    fall_petals = []
    for pgi, (pmt, p_spd, p_cnt) in enumerate(((mat_fp_cor, 21.5, 22), (mat_fp_mnt, 27.5, 20))):
        bm_fp = bmesh.new()
        placed_p = 0
        while placed_p < p_cnt:
            px = rng.uniform(-6.8, 6.8)
            py = rng.uniform(-6.6, 5.5)
            pz = rng.uniform(-16.0, 16.0)
            # Keep central couple cylinder (|X| < 2.65m, Y in [-3.4..+1.8]) 100% clear!
            if abs(px) < 2.65 and -3.4 < py < 1.8:
                continue
            sc_p = rng.uniform(0.085, 0.175)
            rot_m = Matrix.Rotation(rng.uniform(0, math.tau), 4, 'Z') @ Matrix.Rotation(rng.uniform(-0.8, 0.8), 4, 'X')
            bmesh.ops.create_icosphere(
                bm_fp, subdivisions=1, radius=1.0,
                matrix=Matrix.Translation((px, py, pz)) @ rot_m @ Matrix.Diagonal((sc_p * 0.55, sc_p * 0.14, sc_p * 1.45, 1.0))
            )
            placed_p += 1
        bmesh.ops.recalc_face_normals(bm_fp, faces=bm_fp.faces)
        mfp = bpy.data.meshes.new(f"FallUpwardPetalsM_{pgi}"); bm_fp.to_mesh(mfp); bm_fp.free(); set_smooth(mfp)
        ofp = bpy.data.objects.new(f"FallUpwardPetals_{pgi}", mfp); ofp.data.materials.append(pmt)
        ofp.visible_shadow = False; ofp.visible_diffuse = False
        link_obj(ofp, col); ofp.parent = fall_root
        fall_petals.append({"obj": ofp, "speed": p_spd, "span": 32.0, "z0": pgi * 6.0})

    # Dainty Pastel-Mint Butterflies swirling gracefully around the freefalling couple!
    fall_bfly = build_mv_butterflies(col, fall_root, [
        {"pos": (-2.6, -0.8, -0.8), "scale": 0.24, "yaw":  28, "pitch": 20, "phase": 0.2, "freq": 4.2, "drift": ( 0.10, 0.08, 0.52)},
        {"pos": ( 2.5,  0.5,  0.8), "scale": 0.26, "yaw": -24, "pitch": 18, "phase": 1.5, "freq": 3.8, "drift": (-0.10, 0.10, 0.58)},
        {"pos": (-1.8,  2.2,  1.8), "scale": 0.28, "yaw":  18, "pitch": 24, "phase": 2.7, "freq": 4.0, "drift": ( 0.12, 0.08, 0.46)},
        {"pos": ( 2.9, -1.0, -1.6), "scale": 0.22, "yaw": -30, "pitch": 22, "phase": 3.9, "freq": 4.4, "drift": (-0.10, 0.08, 0.54)},
        {"pos": ( 0.6,  2.8, -0.8), "scale": 0.28, "yaw":  12, "pitch": 16, "phase": 5.1, "freq": 3.7, "drift": ( 0.08, 0.08, 0.50)},
    ], prefix="SunFallBfly")

    return {
        "roof_root": roof_root,
        "roof_girl": roof_girl,
        "roof_girl_flutter_meta": roof_girl_flutter_meta,
        "roof_dust": o_sd,
        "roof_boy": roof_boy,
        "roof_bfly": roof_sun_bfly,
        "fall_root": fall_root,
        "fall_couple": fall_couple,
        "fall_flutter_meta": fall_flutter_meta,
        "ribbons": ribbons,
        "fall_petals": fall_petals,
        "fall_bfly": fall_bfly,
    }


def animate_sunset_roof(sun_info, t, t_roof_start=44.80):
    """Delicate outer-edge hair/hem rooftop sunset breeze flutter + golden dust drift (100% locked face/body core!)."""
    dt = max(0.0, t - t_roof_start)
    g = sun_info.get("roof_girl")
    g_meta = sun_info.get("roof_girl_flutter_meta")
    if g and g_meta and g.data and len(g.data.vertices) == len(g_meta):
        verts = g.data.vertices
        for vi, bx, by, bz, ux, vz, we in g_meta:
            if we <= 1e-4:
                continue
            ph = dt * 6.5 - vz * 6.0 + ux * 2.8
            dy = (0.018 * math.sin(ph) + 0.007 * math.cos(ph * 1.6)) * we
            dz = (0.009 * math.cos(ph * 0.85)) * we
            verts[vi].co = (bx, by + dy, bz + dz)
        g.data.update()
    dust = sun_info.get("roof_dust")
    if dust:
        dust.location = (0.14 * math.sin(dt * 0.9), 0.10 * math.cos(dt * 0.7), 0.16 * dt)


def animate_sunset_fall(sun_info, t, t_fall_start=47.40):
    """Smooth upward silky wind-banner velocity tunnel + subtle outer-edge hair/cloth flutter (100% locked face/body core!)."""
    dt = max(0.0, t - t_fall_start)
    u_prog = clamp01(dt / 5.20)
    c = sun_info["fall_couple"]
    c.location = (0.14 * math.sin(dt * 1.05), 0.08 * math.cos(dt * 0.85), lerp(0.14, -0.10, u_prog) + 0.10 * math.sin(dt * 1.3))
    c.rotation_euler = (
        math.radians(2.2 * math.sin(dt * 0.9)),
        math.radians(lerp(-5.5, 6.2, smootherstep(u_prog)) + 1.8 * math.cos(dt * 0.8)),
        math.radians(lerp(-4.5, 5.5, smootherstep(u_prog))),
    )
    f_meta = sun_info.get("fall_flutter_meta")
    if f_meta and c.data and len(c.data.vertices) == len(f_meta):
        verts = c.data.vertices
        for vi, bx, by, bz, ux, vz, we in f_meta:
            if we <= 1e-4:
                continue
            ph = dt * 9.5 - vz * 7.2 + ux * 3.1
            dy = (0.026 * math.sin(ph) + 0.010 * math.cos(ph * 1.7 + 0.6)) * we
            dz = (0.014 * math.cos(ph * 0.9)) * we
            verts[vi].co = (bx, by + dy, bz + dz)
        c.data.update()
    for rb in sun_info["ribbons"]:
        sp = rb["span"]
        rb["obj"].location.z = ((rb["z0"] + dt * rb["speed"] + sp * 0.5) % sp) - sp * 0.5
    for fp in sun_info.get("fall_petals", []):
        sp_p = fp["span"]
        fp["obj"].location.z = ((fp["z0"] + dt * fp["speed"] + sp_p * 0.5) % sp_p) - sp_p * 0.5
        fp["obj"].rotation_euler = (0.0, 0.0, math.radians(dt * 12.0))


def _apply_am_right_pane_backdrop(mat, top_rgb=(0.24, 0.055, 0.125), bot_rgb=(0.075, 0.095, 0.205)):
    """
    Cleanly replaces the Apple Music right lyrics pane (UV x in [0.51..0.97], y in [0.13..0.90]) with a
    smooth Apple Music swirling rose-plum-indigo glass backdrop while keeping the left album art, title,
    Lossless badge, live ticking clock, scrub bar, transport row, top-right controls, and bottom-right A文
    icon 100% untouched! Guarantees identical clean backing on Colab (blank zip) AND local (prevents double-text)
    for our native 3D Apple Music Sing karaoke lyrics!
    """
    if not mat or not mat.use_nodes:
        return
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is None or not bsdf.inputs["Emission Color"].is_linked:
        return
    orig_em_sock = bsdf.inputs["Emission Color"].links[0].from_socket
    orig_bc_sock = bsdf.inputs["Base Color"].links[0].from_socket if bsdf.inputs["Base Color"].is_linked else orig_em_sock

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])

    def _band_mask(sock, lo, hi, feather=0.025):
        m_lo = nt.nodes.new("ShaderNodeMapRange"); m_lo.clamp = True; m_lo.interpolation_type = 'SMOOTHSTEP'
        m_lo.inputs["From Min"].default_value = lo; m_lo.inputs["From Max"].default_value = lo + feather
        nt.links.new(sock, m_lo.inputs["Value"])
        m_hi = nt.nodes.new("ShaderNodeMapRange"); m_hi.clamp = True; m_hi.interpolation_type = 'SMOOTHSTEP'
        m_hi.inputs["From Min"].default_value = hi - feather; m_hi.inputs["From Max"].default_value = hi
        m_hi.inputs["To Min"].default_value = 1.0; m_hi.inputs["To Max"].default_value = 0.0
        nt.links.new(sock, m_hi.inputs["Value"])
        mul = nt.nodes.new("ShaderNodeMath"); mul.operation = 'MULTIPLY'
        nt.links.new(m_lo.outputs["Result"], mul.inputs[0])
        nt.links.new(m_hi.outputs["Result"], mul.inputs[1])
        return mul.outputs["Value"]

    mx_u = _band_mask(sep.outputs["X"], 0.495, 0.975, feather=0.032)
    mx_v = _band_mask(sep.outputs["Y"], 0.115, 0.910, feather=0.035)
    mask_all = nt.nodes.new("ShaderNodeMath"); mask_all.operation = 'MULTIPLY'
    nt.links.new(mx_u, mask_all.inputs[0])
    nt.links.new(mx_v, mask_all.inputs[1])

    # Lush vertical Apple Music Sing rose-plum -> deep indigo mesh backdrop
    grad = nt.nodes.new("ShaderNodeMix"); grad.data_type = 'RGBA'; grad.blend_type = 'MIX'
    grad.inputs[6].default_value = (*bot_rgb, 1.0)
    grad.inputs[7].default_value = (*top_rgb, 1.0)
    nt.links.new(sep.outputs["Y"], grad.inputs[0])

    mix_em = nt.nodes.new("ShaderNodeMix"); mix_em.data_type = 'RGBA'; mix_em.blend_type = 'MIX'
    nt.links.new(mask_all.outputs["Value"], mix_em.inputs[0])
    nt.links.new(orig_em_sock, mix_em.inputs[6])
    nt.links.new(grad.outputs[2], mix_em.inputs[7])
    nt.links.new(mix_em.outputs[2], bsdf.inputs["Emission Color"])
    if orig_bc_sock == orig_em_sock:
        nt.links.new(mix_em.outputs[2], bsdf.inputs["Base Color"])


# ===========================================================================
# ZONE 8 (52.60s - 67.50s): DARK-TEAL NEON-PINK ARCH BEDROOM (V2: SCULPTED ACT I BED + REAL ROOM LIGHT!)
# -> DEEP VIOLET-INDIGO MINT-BUTTERFLY SANCTUARY (V2: ZERO 3D-ON-2D COLLISION & DAINTY BUTTERFLIES!)
# ===========================================================================
def build_dark_teal_bedroom_sanctuary(col, cc0_dir, tex_assets_dir, mv_clips_dir, am_init_img):
    tex_dir = os.path.join(cc0_dir, "textures")
    mod_dir = os.path.join(cc0_dir, "models")
    rng = random.Random(20260418)

    # -----------------------------------------------------------------------
    # PART 8A: DARK-TEAL NEON-PINK ARCH BEDROOM (Origin (0, 360, 0), MV 02:38!)
    # -----------------------------------------------------------------------
    bed_root = bpy.data.objects.new("Zone8A_DarkTealBed_Root", None)
    bed_root.location = (0.0, 360.0, 0.0)
    link_obj(bed_root, col)

    # Richly lit velvety Ocean-Teal plaster walls + REAL CC0 Smoked-Oak Wood Plank Floor ('plank_flooring_02'!)
    mat_teal_w = make_cc0_pbr_mat(
        "BedTealPlasterV2", os.path.join(tex_dir, "painted_plaster_wall"),
        scale=(0.55, 0.55, 0.55), tint=(0.072, 0.265, 0.365, 1.0), tint_fac=0.86,
        rough_mult=0.78, rough_add=0.16, normal_str=0.52, coat=0.04, val_boost=1.78
    )
    mat_teal_slat = make_pbr_mat("BedTealArchSlatV2", (0.058, 0.215, 0.305, 1.0), metallic=0.06, roughness=0.58, coat=0.04)
    mat_oak_fl = make_cc0_pbr_mat(
        "BedSmokedOakV2", os.path.join(tex_dir, "plank_flooring_02"),
        scale=(0.48, 0.48, 0.48), tint=(0.040, 0.056, 0.078, 1.0), tint_fac=0.84,
        rough_mult=0.62, rough_add=0.20, normal_str=0.92, coat=0.06, coat_rough=0.30, val_boost=1.08
    )
    mat_rug = make_cc0_pbr_mat(
        "BedWovenRugV2", os.path.join(tex_dir, "painted_plaster_wall"),
        scale=(6.5, 6.5, 6.5), tint=(0.042, 0.088, 0.118, 1.0), tint_fac=0.88,
        rough_mult=0.90, rough_add=0.08, normal_str=0.78, coat=0.0, val_boost=1.05
    )
    mat_rug_tr = make_pbr_mat("BedWovenRugTrim", (0.075, 0.135, 0.175, 1.0), metallic=0.0, roughness=0.94, coat=0.0, spec=0.05)
    mat_trim_dk = make_pbr_mat("BedDarkSteelTrimV2", (0.065, 0.088, 0.118, 1.0), metallic=0.76, roughness=0.30, coat=0.12)
    # V6 Velvet Rose-Magenta Recessed Arch Plaster (matte architectural surface lit by real recessed cove lights -> ZERO flat sticker!)
    mat_pink_gl = make_cc0_pbr_mat(
        "BedHotPinkArchV6", os.path.join(tex_dir, "painted_plaster_wall"),
        scale=(0.65, 0.65, 0.65), tint=(0.56, 0.055, 0.22, 1.0), tint_fac=0.90,
        rough_mult=0.82, rough_add=0.14, normal_str=0.48, coat=0.04, val_boost=1.45
    )
    _bs_pk = mat_pink_gl.node_tree.nodes.get("Principled BSDF")
    if _bs_pk:
        _bs_pk.inputs["Emission Color"].default_value = (0.72, 0.06, 0.28, 1.0)
        _bs_pk.inputs["Emission Strength"].default_value = 0.16
    mat_arch_rev = make_pbr_mat("BedArchIntradosV6", (0.28, 0.065, 0.175, 1.0), metallic=0.04, roughness=0.66, coat=0.04,
                                emission=(0.48, 0.07, 0.22, 1.0), emission_str=0.08)

    # V6 Luminous Nocturnal Tokyo Sky Gradient behind recessed window (replaces flat dark 0.34 TV-box backdrop!)
    mat_cyan_gl = bpy.data.materials.new("BedCyanWindowGradV6")
    mat_cyan_gl.use_nodes = True
    cynt = mat_cyan_gl.node_tree; cynt.nodes.clear()
    cy_out = cynt.nodes.new("ShaderNodeOutputMaterial")
    cy_em  = cynt.nodes.new("ShaderNodeEmission")
    cy_em.inputs["Strength"].default_value = 0.68
    cy_tc  = cynt.nodes.new("ShaderNodeTexCoord")
    cy_sep = cynt.nodes.new("ShaderNodeSeparateXYZ")
    cynt.links.new(cy_tc.outputs["Object"], cy_sep.inputs["Vector"])
    cy_mr = cynt.nodes.new("ShaderNodeMapRange"); cy_mr.clamp = True
    cy_mr.inputs["From Min"].default_value = -2.0; cy_mr.inputs["From Max"].default_value = 11.5
    cynt.links.new(cy_sep.outputs["Z"], cy_mr.inputs["Value"])
    cy_rmp = cynt.nodes.new("ShaderNodeValToRGB"); cy_rmp.color_ramp.interpolation = 'EASE'
    cy_rmp.color_ramp.elements[0].position = 0.00; cy_rmp.color_ramp.elements[0].color = (0.025, 0.16, 0.28, 1.0)
    cye1 = cy_rmp.color_ramp.elements.new(0.32);   cye1.color = (0.055, 0.34, 0.50, 1.0)
    cye2 = cy_rmp.color_ramp.elements.new(0.68);   cye2.color = (0.022, 0.16, 0.32, 1.0)
    cy_rmp.color_ramp.elements[-1].position = 1.00; cy_rmp.color_ramp.elements[-1].color = (0.012, 0.05, 0.15, 1.0)
    cynt.links.new(cy_mr.outputs["Result"], cy_rmp.inputs["Fac"])
    cynt.links.new(cy_rmp.outputs["Color"], cy_em.inputs["Color"])
    cynt.links.new(cy_em.outputs["Emission"], cy_out.inputs["Surface"])

    # Subtle Fresnel Architectural Window Glass (shadow/diffuse ray bypass -> crisp specular catchlight, ZERO Cycles noise!)
    mat_win_glass = bpy.data.materials.new("BedWinGlassV6")
    mat_win_glass.use_nodes = True
    if hasattr(mat_win_glass, "surface_render_method"):
        mat_win_glass.surface_render_method = 'BLENDED'
    wgnt = mat_win_glass.node_tree; wgnt.nodes.clear()
    wg_out = wgnt.nodes.new("ShaderNodeOutputMaterial")
    wg_lp  = wgnt.nodes.new("ShaderNodeLightPath")
    wg_tr  = wgnt.nodes.new("ShaderNodeBsdfTransparent")
    wg_bs  = wgnt.nodes.new("ShaderNodeBsdfPrincipled")
    wg_bs.inputs["Base Color"].default_value = (0.06, 0.18, 0.26, 1.0)
    wg_bs.inputs["Roughness"].default_value = 0.06
    wg_bs.inputs["Specular IOR Level"].default_value = 0.72
    wg_bs.inputs["Coat Weight"].default_value = 0.85
    wg_bs.inputs["Coat Roughness"].default_value = 0.04
    wg_lw  = wgnt.nodes.new("ShaderNodeLayerWeight"); wg_lw.inputs["Blend"].default_value = 0.22
    wg_mr  = wgnt.nodes.new("ShaderNodeMapRange"); wg_mr.clamp = True
    wg_mr.inputs["To Min"].default_value = 0.05; wg_mr.inputs["To Max"].default_value = 0.16
    wgnt.links.new(wg_lw.outputs["Fresnel"], wg_mr.inputs["Value"])
    wg_mx1 = wgnt.nodes.new("ShaderNodeMixShader")
    wgnt.links.new(wg_mr.outputs["Result"], wg_mx1.inputs["Fac"])
    wgnt.links.new(wg_tr.outputs["BSDF"], wg_mx1.inputs[1])
    wgnt.links.new(wg_bs.outputs["BSDF"], wg_mx1.inputs[2])
    wg_mx2 = wgnt.nodes.new("ShaderNodeMixShader")
    wgnt.links.new(wg_lp.outputs["Is Camera Ray"], wg_mx2.inputs["Fac"])
    wgnt.links.new(wg_tr.outputs["BSDF"], wg_mx2.inputs[1])
    wgnt.links.new(wg_mx1.outputs["Shader"], wg_mx2.inputs[2])
    wgnt.links.new(wg_mx2.outputs["Shader"], wg_out.inputs["Surface"])

    # Deep Midnight-Teal Japanese Draped Linen Curtain Material (matches Zone 8A mood, soft translucent sheen!)
    mat_curtain = bpy.data.materials.new("BedLinenCurtainV6")
    mat_curtain.use_nodes = True
    ctnt = mat_curtain.node_tree; ctnt.nodes.clear()
    ct_out = ctnt.nodes.new("ShaderNodeOutputMaterial")
    ct_bs  = ctnt.nodes.new("ShaderNodeBsdfPrincipled")
    ct_bs.inputs["Base Color"].default_value = (0.045, 0.145, 0.215, 1.0)
    ct_bs.inputs["Roughness"].default_value = 0.90
    ct_bs.inputs["Sheen Weight"].default_value = 0.65
    ct_bs.inputs["Specular IOR Level"].default_value = 0.14
    ct_tr  = ctnt.nodes.new("ShaderNodeBsdfTranslucent")
    ct_tr.inputs["Color"].default_value = (0.10, 0.34, 0.48, 1.0)
    ct_mx  = ctnt.nodes.new("ShaderNodeMixShader")
    ct_mx.inputs["Fac"].default_value = 0.18
    ctnt.links.new(ct_bs.outputs["BSDF"], ct_mx.inputs[1])
    ctnt.links.new(ct_tr.outputs["BSDF"], ct_mx.inputs[2])
    ctnt.links.new(ct_mx.outputs["Shader"], ct_out.inputs["Surface"])

    mat_cove_cy = make_pbr_mat("BedCoveCyanV2",      (0.16, 0.72, 0.94, 1.0), 0.0, 0.20, 0.0, emission=(0.18, 0.74, 0.96, 1.0), emission_str=1.65)
    mat_cove_pk = make_pbr_mat("BedCovePinkV2",      (0.96, 0.16, 0.48, 1.0), 0.0, 0.20, 0.0, emission=(0.98, 0.18, 0.50, 1.0), emission_str=1.65)
    mat_sky_bld = make_pbr_mat("BedExtTokyoTower",   (0.024, 0.068, 0.115, 1.0), metallic=0.12, roughness=0.72, coat=0.04, emission=(0.015, 0.055, 0.095, 1.0), emission_str=0.22)
    mat_sky_win = make_pbr_mat("BedExtTokyoWin",     (0.55, 0.88, 0.96, 1.0), 0.0, 0.2, 0.0, emission=(0.45, 0.84, 0.96, 1.0), emission_str=0.85)
    mat_sky_wpk = make_pbr_mat("BedExtTokyoWinPk",   (0.96, 0.42, 0.62, 1.0), 0.0, 0.2, 0.0, emission=(0.92, 0.38, 0.58, 1.0), emission_str=0.75)

    # High-Craft Sculpted Act I MV Bed & Furniture Materials (adapted cleanly to Zone 8A Dark-Teal/Rose mood!)
    mat_bed_wood = make_pbr_mat("BedV2Walnut",    (0.18, 0.12, 0.14, 1.0), metallic=0.0, roughness=0.58, coat=0.04, spec=0.22)
    mat_duvet    = make_pbr_mat("BedV2DuvetTeal", (0.12, 0.32, 0.40, 1.0), metallic=0.0, roughness=0.90, coat=0.0,  spec=0.08)
    mat_sheet    = make_pbr_mat("BedV2SheetIce",  (0.74, 0.80, 0.86, 1.0), metallic=0.0, roughness=0.88, coat=0.0,  spec=0.08)
    mat_pil_rose = make_pbr_mat("BedV2PilRose",   (0.76, 0.26, 0.44, 1.0), metallic=0.0, roughness=0.88, coat=0.0,  spec=0.08)
    mat_pil_teal = make_pbr_mat("BedV2PilTeal",   (0.16, 0.42, 0.52, 1.0), metallic=0.0, roughness=0.88, coat=0.0,  spec=0.08)
    mat_nightstd = make_pbr_mat("BedV2Nightstd",  (0.14, 0.22, 0.28, 1.0), metallic=0.0, roughness=0.68, coat=0.04, spec=0.18)
    mat_brass    = make_pbr_mat("BedV2Brass",     (0.84, 0.68, 0.42, 1.0), metallic=0.85, roughness=0.34, coat=0.0)
    mat_wain_ml  = make_pbr_mat("BedWainMoldV6",  (0.095, 0.305, 0.405, 1.0), metallic=0.04, roughness=0.62, coat=0.04, spec=0.18)
    mat_lamp_shd = make_pbr_mat("BedV2LampShade", (0.98, 0.82, 0.80, 1.0), metallic=0.0, roughness=0.85, coat=0.0, emission=(1.0, 0.68, 0.64, 1.0), emission_str=1.95)
    mat_vase_gl  = make_pbr_mat("BedV2BudVase",   (0.55, 0.78, 0.86, 1.0), metallic=0.0, roughness=0.26, coat=0.22, spec=0.45)
    mat_stem     = make_pbr_mat("BedV2Stem",      (0.16, 0.38, 0.30, 1.0), metallic=0.0, roughness=0.68)
    mat_petal    = make_pbr_mat("BedV2Petal",     (0.96, 0.92, 0.96, 1.0), metallic=0.0, roughness=0.72, emission=(0.96, 0.88, 0.94, 1.0), emission_str=0.26)
    mat_pollen   = make_pbr_mat("BedV2Pollen",    (0.96, 0.74, 0.28, 1.0), metallic=0.0, roughness=0.65, emission=(0.98, 0.74, 0.26, 1.0), emission_str=0.35)

    bm_w, bm_sl, bm_f, bm_tr, bm_pk, bm_ar, bm_br, bm_wn, bm_cy, bm_ccy, bm_cpk, bm_sb, bm_sw, bm_swp, bm_rg, bm_rgt = (
        bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(),
        bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(),
        bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    )

    # V6 Proportionate Architectural Room Shell (X in [-6.725, +5.95], Y in [-7.5, +6.2], lowered ceiling Z = 4.68m!)
    ceil_z = 4.68
    _add_box(bm_f, -0.35, -0.65, -0.08, 14.8, 14.8, 0.16)
    _add_box(bm_w, -0.35, -0.65,  ceil_z + 0.08, 14.8, 14.8, 0.16)
    # 3 Recessed Architectural Walnut Ceiling Beams (bottom Z = 4.52m -> +1.47m headroom above max cam Z=3.05m!)
    for by_c in (-3.80, -0.40, 3.00):
        _add_box(bm_tr, -0.39, by_c, ceil_z - 0.08, 12.68, 0.18, 0.16)
    # Dark charcoal-teal woven rug tucked gracefully beside loft bed
    _add_box(bm_rgt, 2.45, 1.20, 0.008, 3.80, 3.20, 0.014)
    _add_box(bm_rg,  2.45, 1.20, 0.012, 3.64, 3.04, 0.014)

    # Back feature wall (Y = +5.88m, Z in [0..4.68m]): STRICTLY NON-OVERLAPPING PANELS (ZERO coplanar Z-fighting!)
    _add_box(bm_w, -4.79, 5.88, ceil_z * 0.5, 4.42, 0.36, ceil_z)
    _add_box(bm_w,  4.365, 5.88, ceil_z * 0.5, 3.57, 0.36, ceil_z)
    _add_box(bm_w,  0.00, 5.88, 0.565, 5.16, 0.36, 1.13)
    _add_box(bm_w,  0.00, 5.88, 0.5 * (4.07 + ceil_z), 5.16, 0.36, ceil_z - 4.07)
    _add_box(bm_w,  0.00, 6.22, 2.60, 5.55, 0.16, 3.25)
    for sx_rib in (-4.6, -4.22, -3.84, -3.46, -3.08, 3.08, 3.46, 3.84, 4.22, 4.60):
        _add_box(bm_sl, sx_rib, 5.68, ceil_z * 0.5, 0.09, 0.06, ceil_z - 0.12)
    # Ultra-slim recessed titanium bezel flush inside the architectural plaster opening (5.12 x 2.88m at Y=5.94m)
    _add_box(bm_tr,  0.00, 5.92, 4.07, 5.20, 0.12, 0.04)
    _add_box(bm_tr,  0.00, 5.92, 1.13, 5.20, 0.12, 0.04)
    _add_box(bm_tr, -2.58, 5.92, 2.60, 0.04, 0.12, 2.98)
    _add_box(bm_tr,  2.58, 5.92, 2.60, 0.04, 0.12, 2.98)
    _add_box(bm_ccy, 0.00, 5.96, 4.04, 5.10, 0.03, 0.025)
    _add_box(bm_cpk, 0.00, 5.96, 1.16, 5.10, 0.03, 0.025)
    # Sleek floating architectural walnut media credenza with vertical wood slats beneath recessed AM Wall!
    _make_beveled_box("BedV2CredenzaTop", (0.0, 5.48, 0.56), (4.80, 0.56, 0.05), mat_bed_wood, col, bed_root, bev_w=0.008)
    _make_beveled_box("BedV2CredenzaBox", (0.0, 5.50, 0.34), (4.68, 0.48, 0.38), mat_nightstd, col, bed_root, bev_w=0.010)
    for cs_i in range(-18, 19):
        _add_box(bm_sl, cs_i * 0.125, 5.245, 0.34, 0.036, 0.026, 0.34)

    # Left Wall (X_inner = -6.725m -> X_outer = -7.550m, 0.825m DEEP RECESSED BAY WINDOW!):
    # Strictly non-overlapping panels around window Y in [-2.95..+3.15], Z in [1.14..4.38] (ZERO Z-fighting!)
    _add_box(bm_w, -7.1375, -5.30, ceil_z * 0.5, 0.825, 4.70, ceil_z)
    _add_box(bm_w, -7.1375,  4.70, ceil_z * 0.5, 0.825, 3.10, ceil_z)
    _add_box(bm_w, -7.1375,  0.10, 0.57,         0.825, 6.10, 1.14)
    _add_box(bm_w, -7.1375,  0.10, 0.5 * (4.38 + ceil_z), 0.825, 6.10, ceil_z - 4.38)
    # Architectural Baseboard (14cm) + Wainscot Chair-Rail (Z=1.08m) + Fluted Wall Panels flanking Left Window!
    _add_box(bm_tr, -6.705, -0.70, 0.07, 0.04, 13.8, 0.14)
    _add_box(bm_wn, -6.705, -5.30, 1.08, 0.035, 4.55, 0.055)
    _add_box(bm_wn, -6.705,  4.70, 1.08, 0.035, 2.95, 0.055)
    for sy_l in (-5.8, -5.45, -5.10, -4.75, -4.40, 3.85, 4.20, 4.55, 4.90, 5.25):
        _add_box(bm_sl, -6.70, sy_l, 2.86, 0.04, 0.08, 3.32)

    # Recessed twilight cyan-indigo sky gradient backdrop far behind exterior skyline (X = -26m!)
    _add_box(bm_cy, -26.0, 0.10, 4.50, 0.20, 36.0, 18.0)
    # Multi-tiered distant Tokyo midnight skyscraper silhouettes + rooftop spires + curated subtle window lights!
    ext_towers = [
        (-13.5, -4.2, 2.6, 2.4, 3.8, True),
        (-15.5, -1.6, 2.4, 2.2, 4.6, False),
        (-14.2,  0.9, 2.8, 2.4, 4.2, True),
        (-16.5,  3.6, 2.6, 2.2, 4.9, False),
        (-19.5, -3.0, 3.4, 2.8, 6.2, True),
        (-20.2,  0.2, 3.2, 2.6, 6.8, True),
        (-19.0,  2.8, 3.2, 2.8, 5.8, False),
    ]
    for tx, ty, tw, td, th, has_spire in ext_towers:
        _add_box(bm_sb, tx, ty, th * 0.5 - 1.2, td, tw, th)
        _add_box(bm_sb, tx, ty, th - 1.2 + 0.42, td * 0.65, tw * 0.65, 0.84)
        if has_spire:
            _add_bar(bm_sb, (tx, ty, th - 1.2 + 0.84), (tx, ty, th - 1.2 + 2.35), 0.04, segs=6)
        for wy_i in range(-2, 3):
            wy_pos = ty + wy_i * (tw * 0.19)
            for wz_i in range(2, int(th) + 1):
                wz_pos = wz_i * 0.68 - 0.5
                # Keep clean dark silhouette behind cosmos flower & central L12b/L12c subtitle band!
                if (-2.6 <= wy_pos <= 2.4) and (1.55 <= wz_pos <= 3.15):
                    continue
                if ((wy_i * 7 + wz_i * 13 + int(abs(tx) * 3)) % 4) == 0:
                    bm_wt = bm_swp if ((wy_i + wz_i) % 3 == 0) else bm_sw
                    _add_box(bm_wt, tx + td * 0.51, wy_pos, wz_pos, 0.03, 0.24, 0.13)

    # Thick 3D Stepped Window Casing, Outer Sash Frame, 2 Structural Mullions (Y=-1.25,+1.45), Upper Transom (Z=3.74m) & Deep Walnut Sill!
    for my in (-2.95, 3.15):
        _add_box(bm_tr, -6.74, my, 2.76, 0.14, 0.11, 3.30)   # Inner casing jamb
        _add_box(bm_tr, -7.42, my, 2.76, 0.16, 0.11, 3.26)   # Outer sash jamb
    _add_box(bm_tr, -6.74, 0.10, 4.38, 0.14, 6.32, 0.11)     # Inner top lintel casing
    _add_box(bm_tr, -7.42, 0.10, 4.35, 0.16, 6.20, 0.10)     # Outer top sash rail
    _add_box(bm_tr, -7.42, 0.10, 1.18, 0.16, 6.20, 0.08)     # Outer bottom sash track
    # Two slim structural vertical mullions (central 2.70m vista unobstructed behind L12b/L12c!) + upper transom (Z=3.74m > text!)
    for my_m in (-1.25, 1.45):
        _add_box(bm_tr, -7.36, my_m, 2.76, 0.09, 0.075, 3.20)
    _add_box(bm_tr, -7.36, 0.10, 3.74, 0.09, 6.12, 0.068)
    _add_box(bm_ccy, -6.78, 0.10, 4.32, 0.04, 6.08, 0.032)   # Subtle upper window soffit cyan glow accent!
    # Deep 0.82m Beveled Walnut Window Bench Sill (protruding gracefully into room, top Z=1.16m!)
    _make_beveled_box("BedWinWalnutSill", (-7.06, 0.10, 1.125), (0.82, 6.40, 0.07), mat_bed_wood, col, bed_root, bev_w=0.012)
    # Subtle Fresnel Reflective Glass Pane at outer sash (X=-7.40m, visible_shadow=False -> zero Cycles noise!)
    bm_wg = bmesh.new(); uv_wg = bm_wg.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_wg, uv_wg, [(-7.40, -2.92, 1.18), (-7.40, 3.12, 1.18), (-7.40, 3.12, 4.34), (-7.40, -2.92, 4.34)])
    m_wg = bpy.data.meshes.new("BedWinGlassPaneM"); bm_wg.to_mesh(m_wg); bm_wg.free()
    o_wg = bpy.data.objects.new("BedWinGlassPane", m_wg); o_wg.data.materials.append(mat_win_glass)
    o_wg.visible_shadow = False; o_wg.visible_diffuse = False
    link_obj(o_wg, col); o_wg.parent = bed_root

    # True 3D Pleated Draped Japanese Linen Curtains flanking Left Window (STRICTLY outside Y in [-2.35..+2.55], X <= -6.34m!)
    # Curtain rod + pelmet valance at Z = 4.46m (completely above window & text!)
    _add_bar(bm_tr, (-6.48, -3.72, 4.46), (-6.48, 3.92, 4.46), 0.022, segs=12)
    for br_y in (-3.62, -2.55, 2.75, 3.82):
        _add_box(bm_br, -6.60, br_y, 4.46, 0.24, 0.035, 0.035)
    _add_box(bm_tr, -6.52, 0.10, 4.56, 0.42, 7.72, 0.14)  # Architectural ceiling curtain pelmet box
    for c_nm, y_c0, y_c1, s_sgn in (("BedCurtainL", -3.48, -2.38, -1.0), ("BedCurtainR", 2.58, 3.68, 1.0)):
        bm_ct = bmesh.new()
        ny_ct, nz_ct = 32, 20
        ct_rows = []
        y_mid_ct = 0.5 * (y_c0 + y_c1)
        w_ct = abs(y_c1 - y_c0)
        z_bot_ct, z_top_ct = 0.05, 4.44
        for iz in range(nz_ct + 1):
            vz = iz / float(nz_ct)
            pz = lerp(z_bot_ct, z_top_ct, vz)
            pinch = 0.14 * math.sin(vz * math.pi)
            gather = lerp(1.06, 0.92, vz)
            row = []
            for iy in range(ny_ct + 1):
                uy = iy / float(ny_ct)
                pleat = (
                    0.095 * math.sin(uy * math.pi * 11.0 + s_sgn * 0.7)
                    + 0.028 * math.sin(uy * math.pi * 21.0 + vz * 1.4)
                ) * lerp(1.10, 0.45, vz)
                py = y_mid_ct + (uy - 0.5) * w_ct * gather + s_sgn * pinch * (1.0 - uy if s_sgn > 0 else uy)
                # Clamp strictly outside Y in [-2.35..+2.55] and X <= -6.34m!
                py = min(-2.36, py) if s_sgn < 0 else max(2.56, py)
                px = min(-6.34, -6.48 + pleat)
                row.append(bm_ct.verts.new((px, py, pz)))
            ct_rows.append(row)
        for iz in range(nz_ct):
            for iy in range(ny_ct):
                bm_ct.faces.new((ct_rows[iz][iy], ct_rows[iz][iy + 1], ct_rows[iz + 1][iy + 1], ct_rows[iz + 1][iy]))
        bmesh.ops.recalc_face_normals(bm_ct, faces=bm_ct.faces)
        m_ct = bpy.data.meshes.new(c_nm + "M"); bm_ct.to_mesh(m_ct); bm_ct.free(); set_smooth(m_ct)
        o_ct = bpy.data.objects.new(c_nm, m_ct); o_ct.data.materials.append(mat_curtain)
        o_ct.visible_shadow = False
        link_obj(o_ct, col); o_ct.parent = bed_root

    # Right Wall (V6 MODERATE TIGHTENING X_inner = +5.95m): TRUE 0.85m DEEP RECESSED 3D PINK ARCH ALCOVE + MOLDING + COVE!
    x_rw_in = 5.95
    x_rw_bk = 6.80  # 0.85m true architectural niche depth!
    arch_cy = 1.20
    arch_r  = 1.92
    arch_w  = arch_r * 2.0
    z_spr   = 2.52  # Apex Z = 2.52 + 1.92 = 4.44m (< ceil_z 4.68m!)

    # Full-height solid Right Wall piers strictly flanking the arched cutout (ZERO coplanar overlap!)
    _add_box(bm_w, 0.5 * (x_rw_in + 6.45), 0.5 * (-7.65 + (arch_cy - arch_r)), ceil_z * 0.5, 0.50, (arch_cy - arch_r) - (-7.65), ceil_z)
    _add_box(bm_w, 0.5 * (x_rw_in + 6.45), 0.5 * ((arch_cy + arch_r) + 5.70),  ceil_z * 0.5, 0.50, 5.70 - (arch_cy + arch_r),     ceil_z)
    # Curved architectural spandrel above the semicircular arch opening (X = x_rw_in..x_rw_bk, Z = arc..ceil_z)
    n_arc = 28
    arc_pts = [
        (arch_cy - arch_r * math.cos(math.pi * i / n_arc), z_spr + arch_r * math.sin(math.pi * i / n_arc))
        for i in range(n_arc + 1)
    ]
    sp_in_arc  = [bm_w.verts.new((x_rw_in, ay, az)) for ay, az in arc_pts]
    sp_in_top  = [bm_w.verts.new((x_rw_in, ay, ceil_z)) for ay, _ in arc_pts]
    sp_bk_arc  = [bm_w.verts.new((x_rw_bk, ay, az)) for ay, az in arc_pts]
    sp_bk_top  = [bm_w.verts.new((x_rw_bk, ay, ceil_z)) for ay, _ in arc_pts]
    for i in range(n_arc):
        bm_w.faces.new((sp_in_arc[i], sp_in_top[i], sp_in_top[i + 1], sp_in_arc[i + 1]))
        bm_w.faces.new((sp_bk_arc[i + 1], sp_bk_top[i + 1], sp_bk_top[i], sp_bk_arc[i]))
    # True 0.85m deep 3D Barrel-Vault Intrados (arch ceiling) + vertical side cheeks inside alcove!
    ir_in = [bm_ar.verts.new((x_rw_in, ay, az)) for ay, az in arc_pts]
    ir_bk = [bm_ar.verts.new((x_rw_bk, ay, az)) for ay, az in arc_pts]
    for i in range(n_arc):
        bm_ar.faces.new((ir_in[i], ir_in[i + 1], ir_bk[i + 1], ir_bk[i]))
    _add_box(bm_ar, 0.5 * (x_rw_in + x_rw_bk), arch_cy - arch_r - 0.02, z_spr * 0.5, x_rw_bk - x_rw_in, 0.04, z_spr)
    _add_box(bm_ar, 0.5 * (x_rw_in + x_rw_bk), arch_cy + arch_r + 0.02, z_spr * 0.5, x_rw_bk - x_rw_in, 0.04, z_spr)
    # Recessed Velvet Rose-Magenta Fluted Back Wall at X = +6.80m (real architectural flutes catching cove shadow!)
    _add_box(bm_pk, x_rw_bk + 0.06, arch_cy, ceil_z * 0.5, 0.12, arch_w + 0.20, ceil_z)
    for fl_i in range(-9, 10):
        fy = arch_cy + fl_i * 0.195
        dy_f = abs(fy - arch_cy)
        if dy_f < arch_r - 0.06:
            z_fl_top = z_spr + math.sqrt(max(0.0, arch_r * arch_r - dy_f * dy_f)) - 0.02
            _add_box(bm_pk, x_rw_bk - 0.025, fy, z_fl_top * 0.5, 0.05, 0.095, z_fl_top)
    # Stepped 3D Titanium + Warm Brass Architrave Molding framing the front opening (X = x_rw_in - 0.04m!)
    for i in range(n_arc):
        a0, a1 = math.pi * i / n_arc, math.pi * (i + 1) / n_arc
        p0_o = (x_rw_in - 0.035, arch_cy - (arch_r + 0.075) * math.cos(a0), z_spr + (arch_r + 0.075) * math.sin(a0))
        p1_o = (x_rw_in - 0.035, arch_cy - (arch_r + 0.075) * math.cos(a1), z_spr + (arch_r + 0.075) * math.sin(a1))
        _add_bar(bm_tr, p0_o, p1_o, 0.055, segs=10)
        p0_b = (x_rw_in - 0.048, arch_cy - (arch_r + 0.015) * math.cos(a0), z_spr + (arch_r + 0.015) * math.sin(a0))
        p1_b = (x_rw_in - 0.048, arch_cy - (arch_r + 0.015) * math.cos(a1), z_spr + (arch_r + 0.015) * math.sin(a1))
        _add_bar(bm_br, p0_b, p1_b, 0.022, segs=8)
        # Hidden recessed rose-magenta cove neon tucked BEHIND arch lip (X = x_rw_in + 0.09m -> washes vault, ZERO flat glare!)
        p0_c = (x_rw_in + 0.09, arch_cy - (arch_r - 0.02) * math.cos(a0), z_spr + (arch_r - 0.02) * math.sin(a0))
        p1_c = (x_rw_in + 0.09, arch_cy - (arch_r - 0.02) * math.cos(a1), z_spr + (arch_r - 0.02) * math.sin(a1))
        _add_bar(bm_cpk, p0_c, p1_c, 0.018, segs=6)
    for sgn_a in (-1.0, 1.0):
        ay_o = arch_cy + sgn_a * (arch_r + 0.075)
        ay_b = arch_cy + sgn_a * (arch_r + 0.015)
        _add_bar(bm_tr, (x_rw_in - 0.035, ay_o, 0.0), (x_rw_in - 0.035, ay_o, z_spr), 0.055, segs=10)
        _add_bar(bm_br, (x_rw_in - 0.048, ay_b, 0.0), (x_rw_in - 0.048, ay_b, z_spr), 0.022, segs=8)
        _add_bar(bm_cpk, (x_rw_in + 0.09, arch_cy + sgn_a * (arch_r - 0.02), 0.25),
                         (x_rw_in + 0.09, arch_cy + sgn_a * (arch_r - 0.02), z_spr), 0.018, segs=6)

    # Right Wall Architectural Baseboard, Wainscot Chair-Rail & Fluted Side Paneling flanking the Arch!
    _add_box(bm_tr, x_rw_in - 0.02, -4.20, 0.07, 0.04, 6.90, 0.14)
    _add_box(bm_tr, x_rw_in - 0.02,  4.40, 0.07, 0.04, 2.55, 0.14)
    _add_box(bm_wn, x_rw_in - 0.02, -4.20, 1.08, 0.035, 6.80, 0.055)
    _add_box(bm_wn, x_rw_in - 0.02,  4.40, 1.08, 0.035, 2.45, 0.055)
    for sy_r in (-6.2, -5.85, -5.50, -5.15, -4.80, -2.15, -1.80, -1.45, -1.10, 3.65, 4.00, 4.35, 4.70, 5.05):
        _add_box(bm_sl, x_rw_in - 0.02, sy_r, 2.86, 0.04, 0.08, 3.32)

    # Architectural ceiling soffit + perimeter cove light washes (calibrated to lowered Z = 4.68m & X_right = 5.95m!)
    _add_box(bm_tr,  -0.39,  5.66, ceil_z - 0.08, 12.68, 0.14, 0.14)
    _add_box(bm_tr,  -6.65, -0.65, ceil_z - 0.08, 0.14, 13.4, 0.14)
    _add_box(bm_tr,  x_rw_in - 0.07, -0.65, ceil_z - 0.08, 0.14, 13.4, 0.14)
    _add_box(bm_ccy, -6.56, -0.65, ceil_z - 0.12, 0.035, 12.8, 0.035)
    _add_box(bm_cpk, x_rw_in - 0.14, -0.65, ceil_z - 0.12, 0.035, 12.8, 0.035)

    for nm, bmx, mt in [
        ("BedTealWalls",  bm_w,   mat_teal_w),
        ("BedTealSlats",  bm_sl,  mat_teal_slat),
        ("BedOakFloor",   bm_f,   mat_oak_fl),
        ("BedWovenRug",   bm_rg,  mat_rug),
        ("BedRugTrim",    bm_rgt, mat_rug_tr),
        ("BedDarkTrim",   bm_tr,  mat_trim_dk),
        ("BedPinkArch",   bm_pk,  mat_pink_gl),
        ("BedArchVault",  bm_ar,  mat_arch_rev),
        ("BedArchBrass",  bm_br,  mat_brass),
        ("BedWainMold",   bm_wn,  mat_wain_ml),
        ("BedCyanWin",    bm_cy,  mat_cyan_gl),
        ("BedCoveCy",     bm_ccy, mat_cove_cy),
        ("BedCovePk",     bm_cpk, mat_cove_pk),
        ("BedExtTowers",  bm_sb,  mat_sky_bld),
        ("BedExtWinCy",   bm_sw,  mat_sky_win),
        ("BedExtWinPk",   bm_swp, mat_sky_wpk),
    ]:
        bmesh.ops.recalc_face_normals(bmx, faces=bmx.faces)
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free()
        if nm == "BedArchVault":
            set_smooth(m)
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        if nm in ("BedCoveCy", "BedCovePk", "BedCyanWin"):
            o.visible_shadow = False
        link_obj(o, col); o.parent = bed_root

    # V6 PROPORTIONATE LOFT-SCALED SCULPTED MV BED (tucked into 0.85m Pink Arch alcove, front X=3.39m -> +1.33m clear of camera!)
    bed_x, bed_y, z_fl = 4.60, arch_cy, 0.0
    bed_w, bed_l = 2.46, 2.40
    _make_beveled_box("BedV2Frame", (bed_x, bed_y, z_fl + 0.27), (bed_l, bed_w, 0.18), mat_bed_wood, col, bed_root, bev_w=0.015)
    for lx in (-bed_l * 0.44, bed_l * 0.44):
        for ly in (-bed_w * 0.44, bed_w * 0.44):
            _make_lathe(f"BedV2Leg_{lx:.1f}_{ly:.1f}", [(0.026, 0.0), (0.040, 0.19)], (bed_x + lx, bed_y + ly, z_fl), mat_bed_wood, col, bed_root, segs=16)
    hb_x = bed_x + bed_l * 0.5 - 0.05
    _make_beveled_box("BedV2HPostL", (hb_x, bed_y - bed_w * 0.48, z_fl + 0.76), (0.085, 0.085, 1.18), mat_bed_wood, col, bed_root, bev_w=0.010)
    _make_beveled_box("BedV2HPostR", (hb_x, bed_y + bed_w * 0.48, z_fl + 0.76), (0.085, 0.085, 1.18), mat_bed_wood, col, bed_root, bev_w=0.010)
    _make_beveled_box("BedV2HBotR",  (hb_x, bed_y, z_fl + 0.36), (0.060, bed_w * 0.94, 0.072), mat_bed_wood, col, bed_root, bev_w=0.008)
    # Smooth arched top headboard beam + 15 vertical spindles (apex Z = 1.56m!)
    bm_ha = bmesh.new(); ha_rings = []
    for ai in range(25):
        ua = ai / 24.0
        ay = lerp(-bed_w * 0.49, bed_w * 0.49, ua)
        az = z_fl + 1.30 + 0.26 * math.sin(math.pi * ua)
        ha_rings.append([
            bm_ha.verts.new((hb_x - 0.038, bed_y + ay, az - 0.042)),
            bm_ha.verts.new((hb_x + 0.038, bed_y + ay, az - 0.042)),
            bm_ha.verts.new((hb_x + 0.038, bed_y + ay, az + 0.042)),
            bm_ha.verts.new((hb_x - 0.038, bed_y + ay, az + 0.042)),
        ])
    for ai in range(24):
        for k in range(4):
            kn = (k + 1) % 4
            bm_ha.faces.new((ha_rings[ai][k], ha_rings[ai][kn], ha_rings[ai + 1][kn], ha_rings[ai + 1][k]))
    bmesh.ops.recalc_face_normals(bm_ha, faces=bm_ha.faces)
    m_ha = bpy.data.meshes.new("BedV2HArchM"); bm_ha.to_mesh(m_ha); bm_ha.free(); set_smooth(m_ha)
    o_ha = bpy.data.objects.new("BedV2HArch", m_ha); o_ha.data.materials.append(mat_bed_wood)
    link_obj(o_ha, col); o_ha.parent = bed_root
    for si in range(15):
        us = (si + 1) / 16.0
        sy = lerp(-bed_w * 0.44, bed_w * 0.44, us)
        h_s = (z_fl + 1.30 + 0.25 * math.sin(math.pi * us)) - (z_fl + 0.36)
        _make_beveled_box(f"BedV2Slat_{si}", (hb_x, bed_y + sy, z_fl + 0.36 + h_s * 0.5), (0.032, 0.046, h_s), mat_bed_wood, col, bed_root, bev_w=0.005)
    # Subsurf Rounded Mattress + 32x32 Organically Rumpled Sculpted Duvet!
    o_mat = _make_beveled_box("BedV2Mattress", (bed_x - 0.02, bed_y, z_fl + 0.48), (bed_l - 0.14, bed_w - 0.12, 0.26), mat_sheet, col, bed_root, bev_w=0.048)
    ss_m = o_mat.modifiers.new("SoftMat", 'SUBSURF'); ss_m.levels = 1; ss_m.render_levels = 2
    bm_dv = bmesh.new(); dv_verts = []
    dv_x0, dv_x1 = bed_x - bed_l * 0.50 - 0.09, bed_x + bed_l * 0.22
    dv_y0, dv_y1 = bed_y - bed_w * 0.50 - 0.11, bed_y + bed_w * 0.50 + 0.11
    for ix in range(33):
        ux = ix / 32.0; px = lerp(dv_x0, dv_x1, ux); row = []
        for iy in range(33):
            uy = iy / 32.0; py = lerp(dv_y0, dv_y1, uy)
            drop = min(1.0, math.hypot(max(0.0, abs(uy - 0.5) - 0.40) / 0.10, max(0.0, 0.09 - ux) / 0.09))
            fold = (0.030 * math.sin(ux * 9.5 + uy * 4.2) + 0.015 * math.cos(ux * 16.0 - uy * 11.5)) * (1.0 - 0.55 * drop)
            row.append(bm_dv.verts.new((px, py, (z_fl + 0.645) - 0.32 * (drop ** 1.65) + fold)))
        dv_verts.append(row)
    for ix in range(32):
        for iy in range(32):
            bm_dv.faces.new((dv_verts[ix][iy], dv_verts[ix + 1][iy], dv_verts[ix + 1][iy + 1], dv_verts[ix][iy + 1]))
    bmesh.ops.recalc_face_normals(bm_dv, faces=bm_dv.faces)
    m_dv = bpy.data.meshes.new("BedV2DuvetM"); bm_dv.to_mesh(m_dv); bm_dv.free(); set_smooth(m_dv)
    o_dv = bpy.data.objects.new("BedV2Duvet", m_dv); o_dv.data.materials.append(mat_duvet)
    sol_d = o_dv.modifiers.new("DuvetThick", 'SOLIDIFY'); sol_d.thickness = 0.048; sol_d.offset = 0.0
    ss_d  = o_dv.modifiers.new("DuvetSmooth", 'SUBSURF'); ss_d.levels = 2; ss_d.render_levels = 2
    link_obj(o_dv, col); o_dv.parent = bed_root
    # Subsurf Puffed Sleeping Pillows + CC0 Throw Pillows!
    for pi_idx, (py_off, yaw_p) in enumerate(((-0.54, 5.0), (0.54, -6.0))):
        bm_p = bmesh.new(); bmesh.ops.create_cube(bm_p, size=1.0)
        bmesh.ops.subdivide_edges(bm_p, edges=bm_p.edges, cuts=4, use_grid_fill=True)
        for v in bm_p.verts:
            r2 = min(1.0, (v.co.x * 2.0) ** 2 + (v.co.y * 2.0) ** 2)
            v.co.x *= 0.52; v.co.y *= 0.84; v.co.z *= 0.21 * (0.65 + 0.55 * max(0.0, 1.0 - r2 * 0.72))
        m_p = bpy.data.meshes.new(f"BedV2PilM_{pi_idx}"); bm_p.to_mesh(m_p); bm_p.free(); set_smooth(m_p)
        o_p = bpy.data.objects.new(f"BedV2Pil_{pi_idx}", m_p)
        o_p.location = (hb_x - 0.36, bed_y + py_off, z_fl + 0.70)
        o_p.rotation_euler = (0.0, math.radians(-16.0), math.radians(yaw_p))
        o_p.data.materials.append(mat_sheet)
        ss_p = o_p.modifiers.new("Smooth", 'SUBSURF'); ss_p.levels = 2; ss_p.render_levels = 2
        link_obj(o_p, col); o_p.parent = bed_root
    pil_hold = import_cc0_model("BedV2RealPillows", os.path.join(mod_dir, "throw_pillows_01"), col, parent=bed_root,
                                location=(hb_x - 0.64, bed_y, z_fl + 0.66), rotation=(0.0, 0.0, math.radians(-90.0)), scale=0.88)
    if pil_hold:
        pc = 0
        for ch in pil_hold.children_recursive:
            if ch.type == 'MESH':
                for im_i in range(len(ch.data.materials)):
                    ch.data.materials[im_i] = mat_pil_rose if (pc % 2 == 0) else mat_pil_teal; pc += 1

    # Twin Proportionate 3-Drawer Nightstands + Flared-Shade Glowing Bedside Lamp + Lived-In CC0 Nightstand Props!
    ns_x = 5.56; ns_top = 0.67
    for ns_i, ns_y in enumerate((bed_y - 1.66, bed_y + 1.66)):
        _make_beveled_box(f"BedV2NS_{ns_i}", (ns_x, ns_y, 0.38), (0.56, 0.70, 0.58), mat_nightstd, col, bed_root, bev_w=0.012)
        for lx in (-0.23, 0.23):
            for ly in (-0.29, 0.29):
                _make_lathe(f"BedV2NSL_{ns_i}_{lx:.1f}_{ly:.1f}", [(0.018, 0.0), (0.024, 0.10)], (ns_x + lx, ns_y + ly, 0.0), mat_bed_wood, col, bed_root, segs=12)
        for dr_i in range(3):
            dz = 0.19 + dr_i * 0.18
            _make_beveled_box(f"BedV2NSD_{ns_i}_{dr_i}", (ns_x - 0.285, ns_y, dz), (0.024, 0.60, 0.145), mat_nightstd, col, bed_root, bev_w=0.006)
            bm_kn = bmesh.new(); bmesh.ops.create_uvsphere(bm_kn, u_segments=12, v_segments=8, radius=0.018)
            m_kn = bpy.data.meshes.new(f"BedV2NSK_{ns_i}_{dr_i}"); bm_kn.to_mesh(m_kn); bm_kn.free(); set_smooth(m_kn)
            o_kn = bpy.data.objects.new(f"BedV2NSK_{ns_i}_{dr_i}", m_kn); o_kn.location = (ns_x - 0.314, ns_y, dz); o_kn.data.materials.append(mat_brass)
            link_obj(o_kn, col); o_kn.parent = bed_root
    lamp_nx, lamp_ny = ns_x - 0.02, bed_y - 1.72
    _make_lathe("BedV2LampBase",  [(0.105, 0.0), (0.115, 0.02), (0.075, 0.09), (0.090, 0.19), (0.046, 0.29), (0.026, 0.34)], (lamp_nx, lamp_ny, ns_top), mat_sheet, col, bed_root, segs=32)
    o_lshd = _make_lathe("BedV2LampShade", [(0.215, 0.27), (0.142, 0.56), (0.136, 0.56), (0.208, 0.27)], (lamp_nx, lamp_ny, ns_top), mat_lamp_shd, col, bed_root, segs=32)
    o_lshd.visible_shadow = False
    ld_nl = bpy.data.lights.new("BedNightstandLampGlow", type='POINT')
    ld_nl.energy = 68.0; ld_nl.shadow_soft_size = 0.34; ld_nl.color = (1.00, 0.72, 0.64)
    lo_nl = bpy.data.objects.new("BedNightstandLampGlow", ld_nl)
    lo_nl.location = (lamp_nx - 0.06, lamp_ny, ns_top + 0.42); lo_nl.visible_glossy = False
    link_obj(lo_nl, col); lo_nl.parent = bed_root
    import_cc0_model("BedNSAlarmClock", os.path.join(mod_dir, "alarm_clock_01"), col, parent=bed_root,
                     location=(ns_x - 0.08, bed_y - 1.44, ns_top), rotation=(0.0, 0.0, math.radians(-105.0)), scale=0.92)
    import_cc0_model("BedNSBooks", os.path.join(mod_dir, "book_encyclopedia_set_01"), col, parent=bed_root,
                     location=(ns_x - 0.02, bed_y + 1.54, ns_top), rotation=(0.0, 0.0, math.radians(-90.0)), scale=0.95)
    import_cc0_model("BedNSPlant", os.path.join(mod_dir, "potted_plant_04"), col, parent=bed_root,
                     location=(ns_x - 0.04, bed_y + 1.82, ns_top), rotation=(0.0, 0.0, math.radians(-40.0)), scale=0.88)

    # V6 Lived-In Side-Wall & Corner Furnishing (100% existing CC0 assets in assets_colab.zip, STRICTLY outside camera path!)
    # 1. Right Wall South Console + Desk Lamp + Vintage Camera + Framed MV Art Print (X = +5.46, Y = -3.45)
    cab_y = -3.45
    import_cc0_model("BedRightCabinet", os.path.join(mod_dir, "modern_wooden_cabinet"), col, parent=bed_root,
                     location=(5.46, cab_y, 0.0), rotation=(0.0, 0.0, math.radians(-90.0)), scale=1.08)
    cab_top_z = 0.680 * 1.08
    import_cc0_model("BedRightDeskLamp", os.path.join(mod_dir, "desk_lamp_arm_01"), col, parent=bed_root,
                     location=(5.42, cab_y - 0.62, cab_top_z), rotation=(0.0, 0.0, math.radians(-68.0)), scale=0.92)
    import_cc0_model("BedRightCamera", os.path.join(mod_dir, "Camera_01"), col, parent=bed_root,
                     location=(5.44, cab_y + 0.18, cab_top_z), rotation=(0.0, 0.0, math.radians(-115.0)), scale=1.05)
    import_cc0_model("BedRightBooks", os.path.join(mod_dir, "book_encyclopedia_set_01"), col, parent=bed_root,
                     location=(5.46, cab_y + 0.62, cab_top_z), rotation=(0.0, 0.0, math.radians(-90.0)), scale=1.00)
    fp_art_r = os.path.join(mv_clips_dir, "poster_1_fence.jpg")
    if os.path.exists(fp_art_r):
        _make_beveled_box("BedArtFrameR", (x_rw_in - 0.025, cab_y, 2.22), (0.04, 1.50, 0.87), mat_trim_dk, col, bed_root, bev_w=0.008)
        mat_art_r, _, _, _ = make_oled_glass_mat("BedArtMatR", image_path=fp_art_r, emission_strength=0.34, glass_rough=0.24, coat_wt=0.08, spec_lvl=0.10, vignette=0.0)
        bm_ar2 = bmesh.new(); uv_ar2 = bm_ar2.loops.layers.uv.new("UVMap")
        _add_uv_quad(bm_ar2, uv_ar2, [
            (x_rw_in - 0.048, cab_y + 0.71, 2.22 - 0.40),
            (x_rw_in - 0.048, cab_y - 0.71, 2.22 - 0.40),
            (x_rw_in - 0.048, cab_y - 0.71, 2.22 + 0.40),
            (x_rw_in - 0.048, cab_y + 0.71, 2.22 + 0.40),
        ])
        m_ar2 = bpy.data.meshes.new("BedArtPrintRM"); bm_ar2.to_mesh(m_ar2); bm_ar2.free()
        o_ar2 = bpy.data.objects.new("BedArtPrintR", m_ar2); o_ar2.data.materials.append(mat_art_r); o_ar2.visible_shadow = False
        link_obj(o_ar2, col); o_ar2.parent = bed_root
    # 2. Right Wall North Tall Botanical Money-Tree in Ceramic Planter (frames AM Wall -> Pink Arch sweep!)
    _make_lathe("BedNorthPlanter", [(0.21, 0.0), (0.26, 0.42), (0.24, 0.42), (0.19, 0.02)], (5.22, 4.42, 0.0), mat_nightstd, col, bed_root, segs=24)
    import_cc0_model("BedNorthTree", os.path.join(mod_dir, "pachira_aquatica_01"), col, parent=bed_root,
                     location=(5.22, 4.42, 0.30), rotation=(0.0, 0.0, math.radians(-145.0)), scale=0.90, pick_mesh_indices=[3, 7])
    # 3. Left Wall South Mid-Century Reading Chair + Sculpted Brass Floor Lamp (X = -5.65, Y = -4.65)
    chair_b = import_cc0_model("BedReadingChair", os.path.join(mod_dir, "mid_century_lounge_chair"), col, parent=bed_root,
                               location=(-5.62, -4.55, 0.0), rotation=(0.0, 0.0, math.radians(42.0)), scale=0.86)
    if chair_b:
        for ch in chair_b.children_recursive:
            if ch.type == 'MESH' and ch.data:
                for si_c, ms_c in enumerate(ch.data.materials):
                    mn_c = (ms_c.name if ms_c else "").lower()
                    if any(k in mn_c for k in ("fabric", "cushion", "leather", "cloth", "seat")):
                        ch.data.materials[si_c] = mat_pil_rose
    _make_lathe("BedFloorLampBase", [(0.18, 0.0), (0.16, 0.03), (0.022, 0.05), (0.018, 1.56)], (-6.12, -5.58, 0.0), mat_brass, col, bed_root, segs=24)
    o_flsh = _make_lathe("BedFloorLampShade", [(0.24, 1.46), (0.16, 1.82), (0.155, 1.82), (0.232, 1.46)], (-6.12, -5.58, 0.0), mat_lamp_shd, col, bed_root, segs=28)
    o_flsh.visible_shadow = False
    ld_fl = bpy.data.lights.new("BedFloorLampGlow", type='POINT')
    ld_fl.energy = 52.0; ld_fl.shadow_soft_size = 0.36; ld_fl.color = (1.00, 0.74, 0.66)
    lo_fl = bpy.data.objects.new("BedFloorLampGlow", ld_fl)
    lo_fl.location = (-5.95, -5.48, 1.62); lo_fl.visible_glossy = False
    link_obj(lo_fl, col); lo_fl.parent = bed_root
    # 4. Left Wall North Steel Frame Shelves (X = -6.08, Y = +4.65)
    import_cc0_model("BedNorthShelf", os.path.join(mod_dir, "steel_frame_shelves_01"), col, parent=bed_root,
                     location=(-6.10, 4.65, 0.0), rotation=(0.0, 0.0, math.radians(90.0)), scale=0.92)
    # 5. Overhead Modern Ceiling Pendant Lamp (safely Z >= 3.92m -> +0.87m above max cam Z=3.05m, visible_shadow=False!)
    pend_b = import_cc0_model("BedCeilingPendant", os.path.join(mod_dir, "modern_ceiling_lamp_01"), col, parent=bed_root,
                              location=(0.45, 1.20, ceil_z - 0.76), rotation=(0.0, 0.0, 0.0), scale=0.90)
    if pend_b:
        for ch in pend_b.children_recursive:
            if ch.type == 'MESH':
                ch.visible_shadow = False

    # Proportional Window Sill Props tucked on deep 0.82m Walnut Bench Sill (ALL strictly Z <= 1.72m -> 0% text occlusion!)
    sill_z = 1.16
    for vi, (vy, vsc) in enumerate(((-1.72, 0.96), (-1.36, 0.76))):
        _make_lathe(f"BedV2BudVase_{vi}", [
            (0.046 * vsc, 0.0), (0.064 * vsc, 0.06 * vsc), (0.056 * vsc, 0.12 * vsc),
            (0.022 * vsc, 0.19 * vsc), (0.028 * vsc, 0.25 * vsc), (0.024 * vsc, 0.25 * vsc)
        ], (-6.92, vy, sill_z), mat_vase_gl, col, bed_root, segs=28)
    # Graceful single cosmos flower rising delicately from first bud vase (top Z = 1.63m <= 1.72m!)
    bm_cs = bmesh.new()
    _add_bar(bm_cs, (-6.92, -1.72, sill_z + 0.14), (-6.86, -1.69, sill_z + 0.42), 0.005, segs=8)
    m_cs = bpy.data.meshes.new("BedV2CosmosStemM"); bm_cs.to_mesh(m_cs); bm_cs.free(); set_smooth(m_cs)
    o_cs = bpy.data.objects.new("BedV2CosmosStem", m_cs); o_cs.data.materials.append(mat_stem); link_obj(o_cs, col); o_cs.parent = bed_root
    bm_cp = bmesh.new(); fl_c = Vector((-6.86, -1.69, sill_z + 0.43))
    for pk in range(8):
        ang = 2.0 * math.pi * pk / 8.0
        bmesh.ops.create_icosphere(bm_cp, subdivisions=2, radius=1.0,
                                   matrix=Matrix.Translation(fl_c + Vector((0.0, 0.042 * math.cos(ang), 0.042 * math.sin(ang)))) @ Matrix.Diagonal((0.008, 0.032, 0.016, 1.0)))
    m_cp = bpy.data.meshes.new("BedV2CosmosPetM"); bm_cp.to_mesh(m_cp); bm_cp.free(); set_smooth(m_cp)
    o_cp = bpy.data.objects.new("BedV2CosmosPet", m_cp); o_cp.data.materials.append(mat_petal); link_obj(o_cp, col); o_cp.parent = bed_root
    # Left & Right Sill Lived-In Clusters (books, ceramic vase, potted plant, standing frame -> ALL <= Z=1.68m!)
    import_cc0_model("BedSillBooksL", os.path.join(mod_dir, "book_encyclopedia_set_01"), col, parent=bed_root,
                     location=(-6.96, -2.30, sill_z), rotation=(0.0, 0.0, math.radians(90.0)), scale=0.88)
    import_cc0_model("BedSillVaseL", os.path.join(mod_dir, "ceramic_vase_01"), col, parent=bed_root,
                     location=(-6.96, -2.02, sill_z), rotation=(0.0, 0.0, math.radians(24.0)), scale=0.66)
    import_cc0_model("BedSillFrameR", os.path.join(mod_dir, "standing_picture_frame_01"), col, parent=bed_root,
                     location=(-6.92, 1.84, sill_z), rotation=(0.0, 0.0, math.radians(74.0)), scale=0.90)
    import_cc0_model("BedSillPlantR", os.path.join(mod_dir, "potted_plant_04"), col, parent=bed_root,
                     location=(-6.94, 2.26, sill_z), rotation=(0.0, 0.0, math.radians(48.0)), scale=0.86)

    # ARCHITECTURALLY EMBEDDED 4K APPLE MUSIC SING GLASS SCREEN (flush inside recessed wall niche, clean right backdrop for native 3D karaoke!)
    mat_am_bed, tex_am_bed, _, _ = make_oled_glass_mat(
        "AM_WallBedScreenMat", image_path=am_init_img,
        emission_strength=1.22, glass_rough=0.16, coat_wt=0.12, spec_lvl=0.09, vignette=0.0
    )
    _apply_am_right_pane_backdrop(mat_am_bed, top_rgb=(0.24, 0.055, 0.125), bot_rgb=(0.065, 0.095, 0.195))
    bm_amb = bmesh.new(); uv_amb = bm_amb.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_amb, uv_amb, [
        (-2.56, 5.95, 1.16), (2.56, 5.95, 1.16),
        ( 2.56, 5.95, 4.04), (-2.56, 5.95, 4.04),
    ])
    m_amb = bpy.data.meshes.new("AM_WallBedScreenM"); bm_amb.to_mesh(m_amb); bm_amb.free()
    o_amb = bpy.data.objects.new("AM_WallBedScreen", m_amb); o_amb.data.materials.append(mat_am_bed)
    link_obj(o_amb, col); o_amb.parent = bed_root

    # Place recessed MV gallery wall strictly on Rear Wall behind camera (0.0, -7.15, 2.65) -> ZERO edge intrusion on 09/10/11!
    bb_bed_mv = build_architectural_billboard(
        "BBAct3BedMV", col, w=3.20, h=1.80,
        image_path=os.path.join(mv_clips_dir, "act3_2", "f_0001.jpg"),
        truss_style='facade_bracket', emission_strength=0.90,
        spill_color=(0.18, 0.72, 0.94), spill_energy=55.0, parent=bed_root
    )
    bb_bed_mv["root"].location = (0.0, -7.15, 2.65)
    bb_bed_mv["root"].rotation_euler = (0.0, 0.0, math.radians(180.0))

    # V6 ARCHITECTURAL BEDROOM + REAL RECESSED ARCH COVE LIGHTING (calibrated for Z=4.68m ceiling & X_right=5.95m!)
    bed_lights = [
        ((-5.85,  0.10, 2.75), ( 2.20,  1.20, 1.80), (0.20, 0.78, 0.98), 440.0, 5.2, 2.6),  # Left Cyan Window across room
        (( 6.08,  1.20, 2.45), ( 6.80,  1.20, 2.45), (1.00, 0.16, 0.46), 310.0, 3.2, 2.8),  # Hidden Cove Wash BACK into fluted Pink Arch!
        (( 6.38,  1.20, 4.22), ( 6.38,  1.20, 1.10), (1.00, 0.44, 0.64), 165.0, 2.4, 0.55), # Arch Vault Downlight grazing headboard & flutes!
        (( 5.10,  1.20, 2.65), (-2.20,  1.40, 1.80), (0.98, 0.24, 0.56), 240.0, 3.0, 2.6),  # Soft Rose Alcove Spill into room
        (( 0.00,  3.80, 4.38), ( 0.00,  5.60, 2.20), (0.62, 0.84, 0.98), 300.0, 5.6, 2.2),  # Ceiling back-wall wash around AM Sing
        (( 0.00, -1.80, 4.36), ( 0.00,  2.00, 1.20), (0.48, 0.78, 0.92), 255.0, 5.8, 4.4),  # Soft ambient room fill
        ((-1.80,  0.10, 2.65), (-6.70,  0.10, 2.35), (0.26, 0.70, 0.88), 280.0, 5.6, 3.2),  # Left-wall teal plaster bounce
        (( 1.80,  1.20, 2.65), ( 5.95,  1.20, 2.35), (0.32, 0.64, 0.82), 235.0, 5.2, 3.2),  # Right-wall teal plaster bounce
    ]
    for bi, (lp, lt, lcol, en, sx, sy) in enumerate(bed_lights):
        ld = bpy.data.lights.new(f"BedArchLV2_{bi}", type='AREA')
        ld.shape = 'RECTANGLE'; ld.size = sx; ld.size_y = sy; ld.energy = en; ld.color = lcol
        lo = bpy.data.objects.new(f"BedArchLV2_{bi}", ld)
        lo.location = lp; lo.rotation_euler = _aim_euler(lp, lt)
        lo.visible_glossy = False; lo.visible_camera = False
        link_obj(lo, col); lo.parent = bed_root

    bed_butterflies = build_mv_butterflies(col, bed_root, [
        {"pos": (-3.8, 3.2, 2.4), "scale": 0.18, "yaw":  24, "pitch": 18, "phase": 0.5, "freq": 3.8, "drift": ( 0.08, 0.10, 0.12)},
        {"pos": ( 3.6, 3.8, 3.2), "scale": 0.20, "yaw": -28, "pitch": 20, "phase": 2.1, "freq": 4.0, "drift": (-0.08, 0.10, 0.14)},
        {"pos": (-1.4, 2.0, 3.9), "scale": 0.17, "yaw":  16, "pitch": 22, "phase": 3.7, "freq": 3.5, "drift": ( 0.06, 0.08, 0.10)},
    ], prefix="Act3BedBfly")

    # -----------------------------------------------------------------------
    # PART 8B: DEEP VIOLET-INDIGO MINT-BUTTERFLY SANCTUARY (Origin (0, 440, 0), L13-L14!)
    # -----------------------------------------------------------------------
    sanc_root = bpy.data.objects.new("Zone8B_VioletSanc_Root", None)
    sanc_root.location = (0.0, 440.0, 0.0)
    link_obj(sanc_root, col)

    mat_ind_fl = make_cc0_pbr_mat(
        "IndSancFloor", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.24, 0.24, 0.24), tint=(0.018, 0.016, 0.068, 1.0), tint_fac=0.92,
        rough_mult=0.46, rough_add=0.16, normal_str=0.68, coat=0.16, coat_rough=0.24, val_boost=1.35
    )
    mat_ind_fl.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.26
    mat_ind_col = make_pbr_mat("IndSancCol",  (0.042, 0.038, 0.142, 1.0), metallic=0.22, roughness=0.45, coat=0.08, coat_rough=0.28)
    mat_mint_ed = make_pbr_mat("IndMintEdge", (0.58, 1.00, 0.78, 1.0), 0.0, 0.2, 0.0, emission=(0.54, 1.00, 0.76, 1.0), emission_str=2.1)
    mat_ice_ed  = make_pbr_mat("IndIceEdge",  (0.42, 0.86, 1.00, 1.0), 0.0, 0.2, 0.0, emission=(0.38, 0.84, 1.00, 1.0), emission_str=1.9)
    # Brushed Aerospace Titanium (gleams crisply with twilight specular rim highlights instead of matte black!)
    mat_stanch  = make_pbr_mat("IndStanchion", (0.15, 0.17, 0.23, 1.0), metallic=0.92, roughness=0.22, coat=0.22, spec=0.60)

    bm_sf, bm_sc, bm_me, bm_ie, bm_st = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    _add_box(bm_sf, 0.0, 20.0, -0.10, 160.0, 180.0, 0.20)
    for sx in (-6.5, -3.2, 3.2, 6.5):
        _add_box(bm_st, sx, 18.0, 0.005, 0.055, 86.0, 0.010)
    # V5: Glowing architectural floor perspective cross-ribs (adds crisp foreground/midground floor motion parallax!)
    for gy in (12.0, 18.0, 24.0, 30.0, 36.0, 42.0, 48.0, 54.0):
        _add_box(bm_ie if (int(gy) % 12 == 0) else bm_me, 0.0, gy, 0.008, 26.0, 0.065, 0.014)
    # Widened Sanctuary colonnade (X=+-16.5m) + V5 Deep Twilight Flank Colonnade & Overhead Ribs (Y=26..56m, X=+-13.6m)!
    for side in (-1.0, 1.0):
        for py in (-12.0, -4.0, 4.0, 12.0, 18.0):
            _add_box(bm_sc, side * 16.5, py, 8.50, 1.35, 1.85, 17.20)
            bm_e = bm_me if (int(abs(py)) % 8 == 4) else bm_ie
            _add_box(bm_e, side * 15.78, py - 0.80, 8.20, 0.06, 0.06, 15.80)
        _add_box(bm_sc, side * 16.5, 3.0, 16.80, 1.45, 34.0, 1.20)
        # V5 Deep Flank Twilight Piers (Y_local = 26..56m -> eliminates empty violet void in 63.5..67.2s while 100% clear of L14a/L14b!)
        for py_d in (26.0, 36.0, 46.0, 56.0):
            _add_box(bm_sc, side * 13.6, py_d, 8.20, 1.20, 1.65, 16.60)
            bm_ed = bm_me if (int(py_d) % 20 == 6) else bm_ie
            _add_box(bm_ed, side * 12.94, py_d - 0.72, 8.00, 0.075, 0.075, 15.20)
        _add_box(bm_sc, side * 13.6, 41.0, 16.20, 1.30, 34.0, 1.05)
    # High vaulted sanctuary ceiling cross-beams at Z=15.6m (frames upper sky depth without touching L14a/L14b!)
    for py_b in (26.0, 36.0, 46.0, 56.0):
        _add_box(bm_sc, 0.0, py_b, 15.80, 27.6, 0.85, 0.72)
        _add_box(bm_ie, 0.0, py_b - 0.44, 15.42, 26.0, 0.055, 0.055)

    # V5: 2 Dedicated Foreground Graze Sanctuary Piers (tracked individually by [AM_OCCLUSION_GATE] -> 0% L13/L14 occlusion!)
    fg_graze_objs = []
    for g_nm, gx, gy, g_mat_e in (
        ("IndFgGrazePierL", -10.50, 22.50, mat_mint_ed),
        ("IndFgGrazePierR",  11.80, 22.00, mat_ice_ed),
    ):
        bm_gp = bmesh.new()
        _add_box(bm_gp, gx, gy, 7.60, 0.92, 1.35, 15.40)
        bmesh.ops.recalc_face_normals(bm_gp, faces=bm_gp.faces)
        mgp = bpy.data.meshes.new(g_nm + "M"); bm_gp.to_mesh(mgp); bm_gp.free()
        ogp = bpy.data.objects.new(g_nm, mgp); ogp.data.materials.append(mat_ind_col)
        link_obj(ogp, col); ogp.parent = sanc_root
        fg_graze_objs.append(ogp)
        bm_ge = bmesh.new()
        _add_box(bm_ge, gx + (0.48 if gx < 0 else -0.48), gy - 0.62, 7.40, 0.065, 0.065, 14.40)
        bmesh.ops.recalc_face_normals(bm_ge, faces=bm_ge.faces)
        mge = bpy.data.meshes.new(g_nm + "EdgeM"); bm_ge.to_mesh(mge); bm_ge.free()
        oge = bpy.data.objects.new(g_nm + "Edge", mge); oge.data.materials.append(g_mat_e); oge.visible_shadow = False
        link_obj(oge, col); oge.parent = sanc_root

    # V5: 24 Floating Twilight Mint/Rose Sanctuary Light Petals strictly flanking outer corridor (|X| in [5.5..12.8m])
    bm_sp = bmesh.new()
    for _ in range(24):
        s_side = -1.0 if rng.random() < 0.5 else 1.0
        spx = s_side * rng.uniform(5.6, 12.2)
        spy = rng.uniform(14.0, 44.0)
        spz = rng.uniform(1.4, 9.2)
        sc_sp = rng.uniform(0.08, 0.16)
        rm_sp = Matrix.Rotation(rng.uniform(0, math.tau), 4, 'Z') @ Matrix.Rotation(rng.uniform(-0.7, 0.7), 4, 'X')
        bmesh.ops.create_icosphere(
            bm_sp, subdivisions=1, radius=1.0,
            matrix=Matrix.Translation((spx, spy, spz)) @ rm_sp @ Matrix.Diagonal((sc_sp * 0.55, sc_sp * 0.18, sc_sp * 1.35, 1.0))
        )
    bmesh.ops.recalc_face_normals(bm_sp, faces=bm_sp.faces)
    msp = bpy.data.meshes.new("IndSancPetalsM"); bm_sp.to_mesh(msp); bm_sp.free(); set_smooth(msp)
    osp = bpy.data.objects.new("IndSancPetals", msp); osp.data.materials.append(mat_mint_ed)
    osp.visible_shadow = False; osp.visible_diffuse = False
    link_obj(osp, col); osp.parent = sanc_root
    # Panoramic twilight Tokyo skyline grounded to Z=-24m strictly BELOW L14a/L14b sky reading band + micro-windows + atmospheric mist!
    bm_sw_m, bm_sw_r = bmesh.new(), bmesh.new()
    for ix in range(-22, 23):
        hx = ix * 4.5 + rng.uniform(-0.8, 0.8)
        hy = rng.uniform(54.0, 82.0)
        hw = rng.uniform(3.4, 5.8)
        hd = 4.8
        z_top = rng.uniform(1.10, 3.25) if abs(hx) > 8.0 else rng.uniform(0.80, 2.05)
        z_bot = -24.0
        _add_box(bm_sc, hx, hy, 0.5 * (z_top + z_bot), hw, hd, z_top - z_bot)
        if z_top > 1.35:
            for wk in range(2):
                wx = hx + rng.uniform(-hw * 0.30, hw * 0.30)
                wz = rng.uniform(0.45, z_top - 0.30)
                (bm_sw_m if ((ix + wk) % 2 == 0) else bm_sw_r).verts.ensure_lookup_table()
                _add_box(bm_sw_m if ((ix + wk) % 2 == 0) else bm_sw_r, wx, hy - hd * 0.51, wz, 0.34, 0.06, 0.18)
    mat_sanc_wm = make_pbr_mat("IndHorizonWinMint", (0.48, 0.96, 0.82, 1.0), 0.0, 0.2, 0.0, emission=(0.45, 0.95, 0.80, 1.0), emission_str=1.35)
    mat_sanc_wr = make_pbr_mat("IndHorizonWinRose", (0.98, 0.42, 0.68, 1.0), 0.0, 0.2, 0.0, emission=(0.95, 0.38, 0.65, 1.0), emission_str=1.20)
    for w_nm, w_bm, w_mt in (("IndHorizonWinMintObj", bm_sw_m, mat_sanc_wm), ("IndHorizonWinRoseObj", bm_sw_r, mat_sanc_wr)):
        bmesh.ops.recalc_face_normals(w_bm, faces=w_bm.faces)
        wm = bpy.data.meshes.new(w_nm + "M"); w_bm.to_mesh(wm); w_bm.free()
        wo = bpy.data.objects.new(w_nm, wm); wo.data.materials.append(w_mt); wo.visible_shadow = False
        link_obj(wo, col); wo.parent = sanc_root

    # Soft twilight atmospheric horizon mist veil (Camera-ray only -> dissolves horizon seam seamlessly!)
    mat_sanc_mist = bpy.data.materials.new("IndHorizonMistMat")
    mat_sanc_mist.use_nodes = True
    if hasattr(mat_sanc_mist, "surface_render_method"):
        mat_sanc_mist.surface_render_method = 'BLENDED'
    mnt = mat_sanc_mist.node_tree; mnt.nodes.clear()
    m_out = mnt.nodes.new("ShaderNodeOutputMaterial")
    m_lp  = mnt.nodes.new("ShaderNodeLightPath")
    m_tr  = mnt.nodes.new("ShaderNodeBsdfTransparent")
    m_em  = mnt.nodes.new("ShaderNodeEmission")
    m_em.inputs["Color"].default_value = (0.14, 0.12, 0.46, 1.0)
    m_tc  = mnt.nodes.new("ShaderNodeTexCoord")
    m_sep = mnt.nodes.new("ShaderNodeSeparateXYZ")
    mnt.links.new(m_tc.outputs["UV"], m_sep.inputs["Vector"])
    m_rmp = mnt.nodes.new("ShaderNodeValToRGB"); m_rmp.color_ramp.interpolation = 'EASE'
    m_rmp.color_ramp.elements[0].position = 0.00; m_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    me1 = m_rmp.color_ramp.elements.new(0.18);    me1.color = (0.34, 0.34, 0.34, 1.0)
    m_rmp.color_ramp.elements[-1].position = 0.92; m_rmp.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
    mnt.links.new(m_sep.outputs["Y"], m_rmp.inputs["Fac"])
    mnt.links.new(m_rmp.outputs["Color"], m_em.inputs["Strength"])
    m_add = mnt.nodes.new("ShaderNodeAddShader")
    mnt.links.new(m_tr.outputs["BSDF"], m_add.inputs[0])
    mnt.links.new(m_em.outputs["Emission"], m_add.inputs[1])
    m_mx = mnt.nodes.new("ShaderNodeMixShader")
    mnt.links.new(m_lp.outputs["Is Camera Ray"], m_mx.inputs["Fac"])
    mnt.links.new(m_tr.outputs["BSDF"], m_mx.inputs[1])
    mnt.links.new(m_add.outputs["Shader"], m_mx.inputs[2])
    mnt.links.new(m_mx.outputs["Shader"], m_out.inputs["Surface"])
    bm_hm = bmesh.new(); uv_hm = bm_hm.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_hm, uv_hm, [(-95.0, 62.0, -0.5), (95.0, 62.0, -0.5), (95.0, 62.0, 11.5), (-95.0, 62.0, 11.5)])
    m_hm = bpy.data.meshes.new("IndHorizonMistM"); bm_hm.to_mesh(m_hm); bm_hm.free()
    o_hm = bpy.data.objects.new("IndHorizonMist", m_hm); o_hm.data.materials.append(mat_sanc_mist); o_hm.visible_shadow = False
    link_obj(o_hm, col); o_hm.parent = sanc_root

    # GROUNDED MONUMENTAL APPLE MUSIC SING ARCHITECTURAL MONOLITH (center (-1.10, 6.80, 2.52)) - 9.4->9.8 HERO!
    mx_c, my_c, mz_c = -1.10, 6.80, 2.52
    mw_s, mh_s = 5.44, 3.06
    _add_box(bm_st, mx_c, my_c + 0.08, 0.44, mw_s + 0.84, 0.72, 0.88)
    _add_box(bm_me, mx_c, my_c - 0.29, 0.86, mw_s + 0.62, 0.04, 0.04)
    _add_box(bm_st, mx_c - mw_s * 0.5 - 0.22, my_c + 0.06, 4.20, 0.26, 0.34, 8.40)
    _add_box(bm_st, mx_c + mw_s * 0.5 + 0.22, my_c + 0.06, 4.20, 0.26, 0.34, 8.40)
    _add_box(bm_st, mx_c, my_c + 0.14, mz_c, mw_s + 0.30, 0.22, mh_s + 0.30)
    _add_box(bm_ie, mx_c, my_c + 0.02, mz_c + mh_s * 0.5 + 0.16, mw_s + 0.24, 0.04, 0.04)
    _add_box(bm_ie, mx_c, my_c + 0.02, mz_c - mh_s * 0.5 - 0.16, mw_s + 0.24, 0.04, 0.04)

    for nm, bmx, mt in [
        ("IndSancFloorM", bm_sf, mat_ind_fl),
        ("IndSancColsM",  bm_sc, mat_ind_col),
        ("IndMintEdgesM", bm_me, mat_mint_ed),
        ("IndIceEdgesM",  bm_ie, mat_ice_ed),
        ("IndStanchM",    bm_st, mat_stanch),
    ]:
        bmesh.ops.recalc_face_normals(bmx, faces=bmx.faces)
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free()
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        link_obj(o, col); o.parent = sanc_root

    mat_am_sanc, tex_am_sanc, _, _ = make_oled_glass_mat(
        "AM_MonolithSancMat", image_path=am_init_img,
        emission_strength=1.22, glass_rough=0.18, coat_wt=0.05, spec_lvl=0.05, vignette=0.0
    )
    _apply_am_right_pane_backdrop(mat_am_sanc, top_rgb=(0.26, 0.060, 0.145), bot_rgb=(0.080, 0.085, 0.220))
    bm_ams = bmesh.new(); uv_ams = bm_ams.loops.layers.uv.new("UVMap")
    y_mf = my_c + 0.02
    _add_uv_quad(bm_ams, uv_ams, [
        (mx_c - mw_s * 0.5, y_mf, mz_c - mh_s * 0.5),
        (mx_c + mw_s * 0.5, y_mf, mz_c - mh_s * 0.5),
        (mx_c + mw_s * 0.5, y_mf, mz_c + mh_s * 0.5),
        (mx_c - mw_s * 0.5, y_mf, mz_c + mh_s * 0.5),
    ])
    m_ams = bpy.data.meshes.new("AM_MonolithSancM"); bm_ams.to_mesh(m_ams); bm_ams.free()
    o_ams = bpy.data.objects.new("AM_MonolithSanc", m_ams); o_ams.data.materials.append(mat_am_sanc)
    link_obj(o_ams, col); o_ams.parent = sanc_root

    # Permanent Architectural MV Gallery Tower placed cleanly forward-right (100% OFF on 12, u_max <= 0.96 on 13 & 14!)
    bb_sanc_mv = build_architectural_billboard(
        "BBAct3SancMV", col, w=5.60, h=3.15,
        image_path=os.path.join(mv_clips_dir, "act3_4", "f_0001.jpg"),
        truss_style='rooftop_tower', leg_height=2.2, emission_strength=0.94,
        spill_color=(0.48, 0.96, 0.76), spill_energy=110.0, parent=sanc_root
    )
    bb_sanc_mv["root"].location = (8.80, 30.80, 3.68)
    bb_sanc_mv["root"].rotation_euler = (0.0, 0.0, math.radians(-22.0))

    # 12 HAND-CURATED DAINTY Pastel-Mint Butterflies framing pure sky negative space (ZERO bezel/letter/neon collisions!)
    sanc_bfly_specs = [
        # Framing AM Monolith (12) cleanly on left/right flanks
        {"pos": (-5.8,  5.2, 3.8), "scale": 0.21, "yaw":  24, "pitch": 18, "phase": 0.4, "freq": 3.5, "drift": ( 0.06, 0.08, 0.10)},
        {"pos": ( 2.8,  5.6, 4.4), "scale": 0.20, "yaw": -22, "pitch": 20, "phase": 1.6, "freq": 3.8, "drift": (-0.06, 0.08, 0.12)},
        {"pos": (-4.8,  8.5, 1.8), "scale": 0.19, "yaw":  18, "pitch": 16, "phase": 2.9, "freq": 3.4, "drift": ( 0.06, 0.06, 0.10)},
        # Framing L14a & L14b (13 & 14) poetically in upper/lower pure violet sky WELL CLEAR of letters & SancMV bezel!
        {"pos": (-4.2, 24.0, 6.8), "scale": 0.23, "yaw":  26, "pitch": 22, "phase": 0.8, "freq": 3.6, "drift": ( 0.08, 0.10, 0.12)},
        {"pos": ( 0.6, 26.5, 7.6), "scale": 0.22, "yaw": -18, "pitch": 18, "phase": 2.1, "freq": 3.9, "drift": (-0.06, 0.08, 0.12)},
        {"pos": ( 4.4, 24.5, 7.4), "scale": 0.21, "yaw": -28, "pitch": 24, "phase": 3.5, "freq": 3.7, "drift": (-0.08, 0.10, 0.10)},
        {"pos": (-3.6, 28.0, 1.9), "scale": 0.21, "yaw":  22, "pitch": 16, "phase": 4.2, "freq": 3.5, "drift": ( 0.06, 0.08, 0.10)},
        {"pos": ( 3.4, 29.0, 2.0), "scale": 0.20, "yaw":  14, "pitch": 20, "phase": 5.0, "freq": 4.0, "drift": ( 0.06, 0.08, 0.12)},
        {"pos": (13.4, 29.5, 6.9), "scale": 0.22, "yaw": -24, "pitch": 20, "phase": 1.1, "freq": 3.6, "drift": (-0.06, 0.08, 0.10)},
        {"pos": (-6.4, 34.0, 5.2), "scale": 0.23, "yaw":  28, "pitch": 18, "phase": 2.6, "freq": 3.4, "drift": ( 0.08, 0.10, 0.12)},
        {"pos": ( 5.2, 34.5, 6.2), "scale": 0.22, "yaw": -20, "pitch": 22, "phase": 3.9, "freq": 3.8, "drift": (-0.08, 0.08, 0.10)},
        {"pos": (-1.2, 36.0, 8.2), "scale": 0.24, "yaw":  16, "pitch": 20, "phase": 4.8, "freq": 3.5, "drift": ( 0.06, 0.10, 0.12)},
    ]
    sanc_butterflies = build_mv_butterflies(col, sanc_root, sanc_bfly_specs, prefix="Act3IndBfly")

    # Grazing brushed-titanium specular rim light positioned laterally so titanium gleams cleanly with ZERO OLED glass washout!
    ld_ti = bpy.data.lights.new("IndTitaniumRim", type='AREA')
    ld_ti.shape = 'RECTANGLE'; ld_ti.size = 3.2; ld_ti.size_y = 2.6; ld_ti.energy = 260.0; ld_ti.color = (0.72, 0.86, 1.00)
    lo_ti = bpy.data.objects.new("IndTitaniumRim", ld_ti)
    lo_ti.location = (-5.8, 5.4, 5.0); lo_ti.rotation_euler = _aim_euler((-5.8, 5.4, 5.0), (-1.1, 6.8, 2.5))
    lo_ti.visible_glossy = True; lo_ti.visible_camera = False
    link_obj(lo_ti, col); lo_ti.parent = sanc_root

    for si, (sx, sy, sz, scol, sen) in enumerate((
        (-4.5,  2.0, 10.5, (0.45, 0.96, 0.78), 320.0),
        ( 4.5, 16.0, 11.2, (0.52, 0.44, 1.00), 340.0),
        (-1.1,  4.2,  5.6, (0.94, 0.36, 0.62), 180.0),
    )):
        ld = bpy.data.lights.new(f"IndSancSpot_{si}", type='SPOT')
        ld.energy = sen; ld.spot_size = math.radians(86.0); ld.spot_blend = 0.70; ld.color = scol
        ld.shadow_soft_size = 0.65
        lo = bpy.data.objects.new(f"IndSancSpot_{si}", ld)
        lo.location = (sx, sy, sz)
        lo.visible_glossy = False; lo.visible_camera = False
        link_obj(lo, col); lo.parent = sanc_root

    return {
        "bed_root": bed_root,
        "tex_am_bed": tex_am_bed,
        "am_bed_obj": o_amb,
        "bb_bed_mv": bb_bed_mv,
        "bed_bfly": bed_butterflies,
        "sanc_root": sanc_root,
        "tex_am_sanc": tex_am_sanc,
        "am_sanc_obj": o_ams,
        "bb_sanc_mv": bb_sanc_mv,
        "sanc_bfly": sanc_butterflies,
        "sanc_fg_piers": fg_graze_objs,
        "sanc_petals": osp,
    }
