import bpy
import bmesh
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
)


def _add_box(bm, cx, cy, cz, sx, sy, sz, rot_z=0.0):
    r = bmesh.ops.create_cube(bm, size=1.0)
    m = Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(rot_z, 4, 'Z')
    for v in r["verts"]:
        v.co = m @ Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))


def _add_uv_panel(bm, uv_l, corners, u_range=(0.0, 1.0), v_range=(0.0, 1.0)):
    vs = [bm.verts.new(c) for c in corners]
    fc = bm.faces.new(vs)
    u0, u1 = u_range
    v0, v1 = v_range
    for lp, uv in zip(fc.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
        lp[uv_l].uv = uv


def clamp_billboard_struts_radial(bb_entry, cx, cy, r_limit=21.74):
    """
    Trims rear wall-bracket vertices on circular rotunda billboards in-place so struts
    terminate flush against the circular rotunda wall plane without piercing through it.
    """
    root = bb_entry["root"]
    bpy.context.view_layer.update()
    inv_m = root.matrix_world.inverted()
    for ch in root.children:
        if ch.type == 'MESH' and ch.name.endswith("_Steel"):
            me = ch.data
            for v in me.vertices:
                w = root.matrix_world @ v.co
                dx = w.x - cx
                dy = w.y - cy
                rr = math.hypot(dx, dy)
                if rr > r_limit and rr > 1e-4:
                    sc = r_limit / rr
                    w.x = cx + dx * sc
                    w.y = cy + dy * sc
                    v.co = inv_m @ w
            me.update()


def build_calendar_rotunda(col, cc0_dir, tex_assets_dir, cy_center=170.0, radius=22.0):
    """
    ACT II V3 ZONE 4 (Centered at (0, 170, 0), Radius 22.0m = 44m Diameter):
    Monumental 360-degree Circular Surreal Calendar Rotunda designed specifically for
    continuous non-linear 3D orbital cinematography, spiral corkscrews, Hitchcock dolly-zooms,
    and 55-degree bird's-eye overhead crane orbits (ZERO narrow straight corridor rail!).
    - 16 architectural bays wrapping full 360 deg (Bay 0 at North +Y opens cleanly into Kanji Vault)
    - 3 louvered recessed MV gallery media bays positioned at distinct compass azimuths:
      Bay 12 (-90 deg West), Bay 3 (+67.5 deg ENE), Bay 14 (-45 deg NW)
    - Radial brushed-titanium compass/clock floor inlays for dramatic bird's-eye depth
    - Suspended steel-and-glass upper mezzanine catwalk ring + radial skylight oculus ribs
    """
    root = bpy.data.objects.new("Zone4_CalendarRotunda_Root", None)
    link_obj(root, col)
    tex_dir = os.path.join(cc0_dir, "textures")

    # 1. Interior-Trimmed Satin Dark Obsidian-Cobalt Floor (strictly inside Rotunda R<=22.65 + Cathedral + Sanctuary -> 0% outside grey sheet!)
    mat_floor = make_cc0_pbr_mat(
        "Act2ObsidianFloor", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.24, 0.24, 0.24), tint=(0.014, 0.030, 0.082, 1.0), tint_fac=0.92,
        rough_mult=0.46, rough_add=0.14, normal_str=0.72, coat=0.18, coat_rough=0.24,
        val_boost=1.35
    )
    mat_floor.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.28
    bm_fl = bmesh.new()
    z_fl_a2 = -2.20
    r_rot_fl = radius + 0.65
    x_cat_fl = 14.50
    y_j1 = cy_center + math.sqrt(max(1.0, r_rot_fl * r_rot_fl - x_cat_fl * x_cat_fl))
    cy_sanc_fl = cy_center + 104.0  # 274.0 (matches Sanctuary center)
    r_sanc_fl = 42.0
    y_j2 = cy_sanc_fl - math.sqrt(max(1.0, r_sanc_fl * r_sanc_fl - x_cat_fl * x_cat_fl))
    # (a) Rotunda circular interior floor cap (south of y_j1, 0% outside R=22.65m!)
    a_r0 = math.atan2(x_cat_fl, y_j1 - cy_center)
    a_r1 = 2.0 * math.pi - a_r0
    n_arc_r = 48
    vc_r = bm_fl.verts.new((0.0, cy_center, z_fl_a2))
    v_rot_arc = [
        bm_fl.verts.new((
            r_rot_fl * math.sin(lerp(a_r0, a_r1, i / float(n_arc_r))),
            cy_center + r_rot_fl * math.cos(lerp(a_r0, a_r1, i / float(n_arc_r))),
            z_fl_a2,
        ))
        for i in range(n_arc_r + 1)
    ]
    for i in range(n_arc_r):
        bm_fl.faces.new((vc_r, v_rot_arc[i + 1], v_rot_arc[i]))
    bm_fl.faces.new((vc_r, v_rot_arc[0], v_rot_arc[-1]))
    # (b) Cathedral interior floor strip (X[-14.5..+14.5], Y[y_j1..y_j2]) sharing exact boundary edges
    v_c_bl = bm_fl.verts.new((-x_cat_fl, y_j1, z_fl_a2))
    v_c_br = bm_fl.verts.new(( x_cat_fl, y_j1, z_fl_a2))
    v_c_tr = bm_fl.verts.new(( x_cat_fl, y_j2, z_fl_a2))
    v_c_tl = bm_fl.verts.new((-x_cat_fl, y_j2, z_fl_a2))
    bm_fl.faces.new((v_c_bl, v_c_br, v_c_tr, v_c_tl))
    # (c) Sanctuary circular interior atrium floor cap (north of y_j2, R=42.0m inside SancHorizonSil!)
    a_s0 = math.atan2(x_cat_fl, y_j2 - cy_sanc_fl)   # ~+159.8 deg
    a_s1 = -a_s0                                     # ~-159.8 deg
    n_arc_s = 56
    vc_s = bm_fl.verts.new((0.0, cy_sanc_fl, z_fl_a2))
    v_sanc_arc = [
        bm_fl.verts.new((
            r_sanc_fl * math.sin(lerp(a_s0, a_s1, i / float(n_arc_s))),
            cy_sanc_fl + r_sanc_fl * math.cos(lerp(a_s0, a_s1, i / float(n_arc_s))),
            z_fl_a2,
        ))
        for i in range(n_arc_s + 1)
    ]
    for i in range(n_arc_s):
        bm_fl.faces.new((vc_s, v_sanc_arc[i], v_sanc_arc[i + 1]))
    bm_fl.faces.new((vc_s, v_sanc_arc[-1], v_sanc_arc[0]))
    for f_fl in bm_fl.faces:
        f_fl.normal_update()
        if f_fl.normal.z < 0.0:
            f_fl.normal_flip()
    m_fl = bpy.data.meshes.new("Act2FloorM"); bm_fl.to_mesh(m_fl); bm_fl.free()
    o_fl = bpy.data.objects.new("Act2ContinuousFloor", m_fl)
    o_fl.location = (0.0, 0.0, 0.0)
    o_fl.data.materials.append(mat_floor)
    link_obj(o_fl, col); o_fl.parent = root

    # Architectural Radial Compass/Clock Floor Inlay Seams inside Rotunda (looks incredible from Bird's-Eye Orbit!)
    mat_seam = make_pbr_mat("Act2FloorInlaySeam", (0.09, 0.16, 0.30, 1.0), metallic=0.74, roughness=0.34, coat=0.14)
    mat_floor_glow_b = make_pbr_mat("RotFloorGlowBlue", (0.24, 0.50, 1.0, 1.0), 0.0, 0.2, 0.0, emission=(0.20, 0.44, 0.96, 1.0), emission_str=1.65)
    mat_floor_glow_r = make_pbr_mat("RotFloorGlowRose", (0.94, 0.14, 0.46, 1.0), 0.0, 0.2, 0.0, emission=(0.88, 0.12, 0.42, 1.0), emission_str=1.65)

    bm_fs, bm_fgb, bm_fgr = bmesh.new(), bmesh.new(), bmesh.new()
    # Concentric titanium inlay rings + glowing radial compass rings/ticks (looks epic from 48-deg Bird's-Eye Crane!)
    for r_ring, w_ring, bmx_t in (
        (4.5,  0.085, bm_fs),
        (9.5,  0.095, bm_fs),
        (14.8, 0.110, bm_fs),
        (19.8, 0.120, bm_fs),
        (4.64, 0.048, bm_fgr),
        (9.66, 0.045, bm_fgb),
        (14.96, 0.052, bm_fgb),
        (18.60, 0.042, bm_fgr),
    ):
        n_seg = 64
        for si in range(n_seg):
            a0 = (si / n_seg) * 2.0 * math.pi
            a1 = ((si + 1) / n_seg) * 2.0 * math.pi
            am = 0.5 * (a0 + a1)
            seg_l = 2.0 * r_ring * math.sin(math.pi / n_seg) + 0.02
            _add_box(bmx_t, r_ring * math.sin(am), cy_center + r_ring * math.cos(am), -2.194,
                     seg_l, w_ring, 0.012, rot_z=-am)
    # 16 Radial spokes + glowing compass tick dashes fanning outward from R=4.5m to R=21.2m
    for si in range(16):
        ang = (si / 16.0) * 2.0 * math.pi
        rm = 12.85
        _add_box(bm_fs, rm * math.sin(ang), cy_center + rm * math.cos(ang), -2.194,
                 0.075, 16.70, 0.012, rot_z=-ang)
        bm_tk = bm_fgr if (si % 4 == 0) else bm_fgb
        _add_box(bm_tk, 12.2 * math.sin(ang), cy_center + 12.2 * math.cos(ang), -2.192,
                 0.052, 2.20, 0.012, rot_z=-ang)
        _add_box(bm_tk, 7.1 * math.sin(ang), cy_center + 7.1 * math.cos(ang), -2.192,
                 0.042, 1.35, 0.012, rot_z=-ang)
    # Linear Kanji Vault floor inlay lines (Y = 194..256)
    for sx in (-10.5, -5.25, 0.0, 5.25, 10.5):
        _add_box(bm_fs, sx, 224.0, -2.194, 0.055, 62.0, 0.010)
    for y_ln in range(198, 256, 7):
        _add_box(bm_fs, 0.0, float(y_ln), -2.194, 27.0, 0.055, 0.010)

    # 2. Rotunda Architectural Materials (V11 lifted midnight-cobalt concrete & steel -> legible gallery depth, ZERO dead black!)
    mat_wall = make_cc0_pbr_mat(
        "CalHallConcrete", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.28, 0.28, 0.28), tint=(0.032, 0.064, 0.145, 1.0), tint_fac=0.92,
        rough_mult=0.70, rough_add=0.14, normal_str=0.85, coat=0.12, val_boost=1.35
    )
    mat_rib = make_pbr_mat("CalHallDarkRib", (0.042, 0.068, 0.135, 1.0), metallic=0.72, roughness=0.30, coat=0.22)
    mat_niche_glow = make_pbr_mat("CalNicheCobaltTrim", (0.14, 0.32, 0.78, 1.0), 0.0, 0.3, 0.0, emission=(0.12, 0.30, 0.76, 1.0), emission_str=1.15)
    mat_cove_b = make_pbr_mat("CalCoveBlue", (0.28, 0.52, 1.0, 1.0), 0.0, 0.2, 0.0, emission=(0.24, 0.46, 0.96, 1.0), emission_str=2.45)
    mat_cove_r = make_pbr_mat("CalCoveRose", (0.94, 0.16, 0.48, 1.0), 0.0, 0.2, 0.0, emission=(0.90, 0.14, 0.44, 1.0), emission_str=2.35)

    cal_tex_p = os.path.join(tex_assets_dir, "mv_calendar_hall_4k.png")
    mat_cal_panel, tex_cal, _, cal_em_v = make_oled_glass_mat(
        "CalHallGlassMonolith", image_path=cal_tex_p, emission_strength=0.74,
        glass_rough=0.14, coat_wt=0.42, spec_lvl=0.30, vignette=0.20
    )
    # Act II V11: calibrated luminous editorial ice-blue monoliths (em=0.74, Gamma=1.12 -> architecture visible without washing out lyrics!)
    _cnt_cal = mat_cal_panel.node_tree
    _bsdf_cal = _cnt_cal.nodes["Principled BSDF"]
    _gam_cal = _cnt_cal.nodes.new("ShaderNodeGamma")
    _gam_cal.inputs["Gamma"].default_value = 1.12
    _tint_cal = _cnt_cal.nodes.new("ShaderNodeMix")
    _tint_cal.data_type = 'RGBA'
    _tint_cal.blend_type = 'MULTIPLY'
    _tint_cal.inputs[0].default_value = 1.0
    _tint_cal.inputs[7].default_value = (0.82, 0.90, 1.00, 1.0)
    _cnt_cal.links.new(tex_cal.outputs["Color"], _gam_cal.inputs["Color"])
    _cnt_cal.links.new(_gam_cal.outputs["Color"], _tint_cal.inputs[6])
    _cnt_cal.links.new(_tint_cal.outputs[2], _bsdf_cal.inputs["Emission Color"])

    bm_wall, bm_rib, bm_niche, bm_cb, bm_cr = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    bm_pan = bmesh.new()
    uv_pan = bm_pan.loops.layers.uv.new("UVMap")

    # 16 polygonal bays around full 360 deg (bay i spans angle centered at i*22.5 deg; 0 deg = +Y North!)
    n_bays = 16
    d_ang = 2.0 * math.pi / n_bays
    bay_chord = 2.0 * radius * math.sin(d_ang * 0.5)  # ~8.58m wide per bay!
    # Bay 0 (+Y North) and half of Bay 15/1? Keep ONLY Bay 0 & Bay 15/1? Let's make Bay 0 + portal 15m wide:
    # Actually bay_chord = 8.58m; if we open Bays 0 and 15 (Wait: symmetric about +Y means shift bays by +0.5*d_ang so
    # Bay 0 is at +11.25 deg and Bay 15 is at -11.25 deg -> opening Bays 0 & 15 gives a clean 16.8m symmetric North Portal to Kanji Vault!)
    open_portal_bays = {0, 15}
    # 3 recessed MV gallery bays widely spaced (>=67.5 deg apart!) so ZERO second MV bay sneaks behind lyrics!
    # Bay 11: center angle = -101.25 deg (West-SW -> L05b)
    # Bay  3: center angle =  +78.75 deg (East-NE -> L07a)
    # Bay 14: center angle =  -33.75 deg (North-NW -> L08a, 67.5 deg away from Bay 11!)
    mv_recess_bays = {11, 3, 14}

    bay_centers = {}
    for bi in range(n_bays):
        a0 = bi * d_ang
        a1 = (bi + 1) * d_ang
        am = 0.5 * (a0 + a1)
        # Outward radial unit vector (0 deg = +Y, +90 deg = +X)
        rad_v = Vector((math.sin(am), math.cos(am), 0.0))
        tan_v = Vector((math.cos(am), -math.sin(am), 0.0))  # clockwise tangent
        center_wall = Vector((0.0, cy_center, 0.0)) + rad_v * radius
        bay_centers[bi] = (am, rad_v, tan_v, center_wall)

        # Massive architectural pier column at every bay seam a0 (except the single central seam a0=0 inside portal!)
        if bi != 0:
            r_pier = Vector((math.sin(a0), math.cos(a0), 0.0))
            p_pos = Vector((0.0, cy_center, 7.60)) + r_pier * (radius - 0.35)
            _add_box(bm_rib, p_pos.x, p_pos.y, p_pos.z, 0.58, 0.82, 19.60, rot_z=-a0)

        if bi in open_portal_bays:
            # Overhead high lintel connecting across North Portal into Kanji Vault (Z = 14.2..17.6m)
            pos_lint = center_wall + Vector((0.0, 0.0, 15.80))
            _add_box(bm_wall, pos_lint.x, pos_lint.y, pos_lint.z, bay_chord + 0.4, 1.10, 3.60, rot_z=-am)
            _add_box(bm_rib,  pos_lint.x, pos_lint.y, 14.05, bay_chord + 0.2, 1.20, 0.32, rot_z=-am)
            continue

        # Solid structural outer wall backing strictly behind R = radius + 0.42m
        w_back = Vector((0.0, cy_center, 7.60)) + rad_v * (radius + 0.42)
        _add_box(bm_wall, w_back.x, w_back.y, w_back.z, bay_chord + 0.45, 0.84, 19.60, rot_z=-am)

        # Horizontal structural transom beams (Z = -2.08, 6.80, 16.40) + thin mullions (Z = 2.35, 11.60)
        for tz, thk in ((-2.08, 0.28), (6.80, 0.28), (16.40, 0.34)):
            p_tr = Vector((0.0, cy_center, tz)) + rad_v * (radius - 0.14)
            _add_box(bm_rib, p_tr.x, p_tr.y, tz, bay_chord - 0.24, 0.46, thk, rot_z=-am)
        for tz_m in (2.35, 11.60):
            p_m = Vector((0.0, cy_center, tz_m)) + rad_v * (radius - 0.05)
            _add_box(bm_rib, p_m.x, p_m.y, tz_m, bay_chord - 0.32, 0.22, 0.14, rot_z=-am)

        # Baseboard cove accent lighting (alternating royal cobalt & crimson rose around 360 deg)
        bm_c = bm_cr if (bi in (2, 5, 8, 11, 13)) else bm_cb
        p_cv = Vector((0.0, cy_center, -2.14)) + rad_v * (radius - 0.46)
        _add_box(bm_c, p_cv.x, p_cv.y, -2.14, bay_chord - 0.72, 0.08, 0.09, rot_z=-am)

        # Mezzanine cantilevered architectural balcony rail at Z = 10.6m around the rotunda (depth & parallax!)
        p_mz = Vector((0.0, cy_center, 10.60)) + rad_v * (radius - 1.35)
        _add_box(bm_rib, p_mz.x, p_mz.y, 10.60, bay_chord - 0.55, 1.50, 0.24, rot_z=-am)
        p_rl = Vector((0.0, cy_center, 11.55)) + rad_v * (radius - 2.02)
        _add_box(bm_rib, p_rl.x, p_rl.y, 11.55, bay_chord - 0.55, 0.08, 0.08, rot_z=-am)
        bm_mc = bm_cr if (bi % 4 == 1) else bm_cb
        _add_box(bm_mc, p_rl.x, p_rl.y, 10.48, bay_chord - 0.90, 0.06, 0.06, rot_z=-am)

        # Recessed backlit calendar glass monolith panels facing INWARD toward rotunda center!
        # CRITICAL UV ORIENTATION: standing at center facing outward (+rad_v), pL is viewer's LEFT (u=0) and pR is viewer's RIGHT (u=1),
        # z0 is BOTTOM (v=0) and z1 is TOP (v=1), AND (pR - pL) x (+Z) = -rad_v (pointing cleanly INWARD toward camera!).
        # Exact 2:3 aspect ratio matching mv_calendar_hall_4k.png (2048x3072 -> 0.00% stretch!),
        # framed cleanly by dark architectural side pilasters filling the remaining bay chord.
        hw = bay_chord * 0.5 - 0.30
        hw_up = (16.20 - 6.96) * (2.0 / 3.0) * 0.5  # 3.080m -> 6.160m x 9.24m (exact 2:3)
        hw_lo = (6.64 - (-1.92)) * (2.0 / 3.0) * 0.5  # 2.8533m -> 5.7067m x 8.56m (exact 2:3)
        p_in = Vector((0.0, cy_center, 0.0)) + rad_v * (radius - 0.06)
        pL_up = p_in - tan_v * hw_up
        pR_up = p_in + tan_v * hw_up
        pL_lo = p_in - tan_v * hw_lo
        pR_lo = p_in + tan_v * hw_lo

        # Upper tier calendar monolith (Z = 6.96..16.20) always present + crisp side framing pilasters
        c_up = [
            (pL_up.x, pL_up.y, 6.96), (pR_up.x, pR_up.y, 6.96),
            (pR_up.x, pR_up.y, 16.20), (pL_up.x, pL_up.y, 16.20),
        ]
        _add_uv_panel(bm_pan, uv_pan, c_up)
        pil_w_up = max(0.08, hw - hw_up - 0.02)
        pil_c_up = hw_up + 0.02 + pil_w_up * 0.5
        for side_p in (-1.0, 1.0):
            pp_u = Vector((0.0, cy_center, 11.58)) + rad_v * (radius - 0.02) + tan_v * (side_p * pil_c_up)
            _add_box(bm_rib, pp_u.x, pp_u.y, 11.58, pil_w_up, 0.16, 9.24, rot_z=-am)

        # Lower tier (Z = -1.92..6.64): either Calendar Glass Monolith OR Louvered MV Media Niche!
        if bi not in mv_recess_bays:
            c_lo = [
                (pL_lo.x, pL_lo.y, -1.92), (pR_lo.x, pR_lo.y, -1.92),
                (pR_lo.x, pR_lo.y,  6.64), (pL_lo.x, pL_lo.y,  6.64),
            ]
            _add_uv_panel(bm_pan, uv_pan, c_lo)
            pil_w_lo = max(0.08, hw - hw_lo - 0.02)
            pil_c_lo = hw_lo + 0.02 + pil_w_lo * 0.5
            for side_p in (-1.0, 1.0):
                pp_l = Vector((0.0, cy_center, 2.36)) + rad_v * (radius - 0.02) + tan_v * (side_p * pil_c_lo)
                _add_box(bm_rib, pp_l.x, pp_l.y, 2.36, pil_w_lo, 0.16, 8.56, rot_z=-am)
        else:
            p_nb = Vector((0.0, cy_center, 2.36)) + rad_v * (radius - 0.04)
            _add_box(bm_wall, p_nb.x, p_nb.y, 2.36, bay_chord - 0.50, 0.14, 8.50, rot_z=-am)
            for luv_i in range(-7, 8):
                pl = p_nb + tan_v * (luv_i * 0.50) - rad_v * 0.10
                _add_box(bm_rib, pl.x, pl.y, 2.36, 0.14, 0.16, 8.15, rot_z=-am)
            # Cobalt recessed perimeter accent frame around media bay
            p_nt = Vector((0.0, cy_center, 0.0)) + rad_v * (radius - 0.18)
            _add_box(bm_niche, p_nt.x, p_nt.y,  6.52, bay_chord - 0.60, 0.07, 0.08, rot_z=-am)
            _add_box(bm_niche, p_nt.x, p_nt.y, -1.78, bay_chord - 0.60, 0.07, 0.08, rot_z=-am)

    # 3. Radial Skylight Oculus Ring & Roof Truss Spokes Overhead (Z = 16.6m, open sky center R = 8.5m!)
    r_oculus = 8.8
    for si in range(16):
        a0 = si * d_ang
        a1 = (si + 1) * d_ang
        am = 0.5 * (a0 + a1)
        # Oculus inner compression ring segment
        seg_oc = 2.0 * r_oculus * math.sin(d_ang * 0.5) + 0.15
        _add_box(bm_rib, r_oculus * math.sin(am), cy_center + r_oculus * math.cos(am), 16.65,
                 seg_oc, 0.55, 0.52, rot_z=-am)
        # Luminous inner Oculus skylight guide trim (R = 8.46m, clear of steel ring -> visible from Rooftop leap!)
        bm_oc_glow = bm_cr if (si % 4 == 0) else bm_cb
        _add_box(bm_oc_glow, 8.46 * math.sin(am), cy_center + 8.46 * math.cos(am), 16.65,
                 seg_oc - 0.12, 0.08, 0.12, rot_z=-am)
        # Radial roof truss spoke connecting pier top to oculus ring
        rm_sp = 0.5 * (r_oculus + radius)
        len_sp = radius - r_oculus
        _add_box(bm_rib, rm_sp * math.sin(a0), cy_center + rm_sp * math.cos(a0), 16.65,
                 0.36, len_sp, 0.46, rot_z=-a0)

    # 3B. Sealed Solid Annular Rotunda Roof Deck (R=9.05..22.82m, Z=16.94..17.34m) leaving ONLY central R=8.8m Skylight Oculus open!
    bm_rdeck = bmesh.new()
    n_rd = 32
    r_d_in, r_d_out = 9.05, radius + 0.82
    z_d0, z_d1 = 16.94, 17.34
    v_ib, v_it, v_ot, v_ob = [], [], [], []
    for si in range(n_rd):
        ang = (si / float(n_rd)) * 2.0 * math.pi
        sa, ca = math.sin(ang), math.cos(ang)
        v_ib.append(bm_rdeck.verts.new((r_d_in * sa,  cy_center + r_d_in * ca,  z_d0)))
        v_it.append(bm_rdeck.verts.new((r_d_in * sa,  cy_center + r_d_in * ca,  z_d1)))
        v_ot.append(bm_rdeck.verts.new((r_d_out * sa, cy_center + r_d_out * ca, z_d1)))
        v_ob.append(bm_rdeck.verts.new((r_d_out * sa, cy_center + r_d_out * ca, z_d0)))
    for si in range(n_rd):
        sj = (si + 1) % n_rd
        bm_rdeck.faces.new((v_it[si], v_ot[si], v_ot[sj], v_it[sj]))
        bm_rdeck.faces.new((v_ib[sj], v_ob[sj], v_ob[si], v_ib[si]))
        bm_rdeck.faces.new((v_ib[si], v_it[si], v_it[sj], v_ib[sj]))
        bm_rdeck.faces.new((v_ob[sj], v_ot[sj], v_ot[si], v_ob[si]))
    bmesh.ops.recalc_face_normals(bm_rdeck, faces=bm_rdeck.faces)
    m_rd = bpy.data.meshes.new("CalHallRoofDeckM"); bm_rdeck.to_mesh(m_rd); bm_rdeck.free()
    o_rd = bpy.data.objects.new("CalHallRoofDeck", m_rd); o_rd.data.materials.append(mat_rib)
    link_obj(o_rd, col); o_rd.parent = root

    # 3C. Sealed Dark Vestibule Collar bridging Rotunda North Portal (Y=190.56..193.04) cleanly to Kanji Cathedral (0 BVH overlap!)
    bm_vest = bmesh.new()
    for s_v in (-1.0, 1.0):
        _add_box(bm_vest, s_v * 10.65, cy_center + 21.80, 7.56, 3.90, 2.48, 19.48)
    _add_box(bm_vest, 0.0, cy_center + 22.62, 15.68, 17.36, 0.84, 3.24)
    bmesh.ops.recalc_face_normals(bm_vest, faces=bm_vest.faces)
    m_vs = bpy.data.meshes.new("CalHallVestibuleCollarM"); bm_vest.to_mesh(m_vs); bm_vest.free()
    o_vs = bpy.data.objects.new("CalHallVestibuleCollar", m_vs); o_vs.data.materials.append(mat_rib)
    link_obj(o_vs, col); o_vs.parent = root

    for nm, bmx, mt in [
        ("Act2FloorSeams",        bm_fs,   mat_seam),
        ("RotFloorGlowBlue",      bm_fgb,  mat_floor_glow_b),
        ("RotFloorGlowRose",      bm_fgr,  mat_floor_glow_r),
        ("CalHallWallBody",       bm_wall, mat_wall),
        ("CalHallSteelRibs",      bm_rib,  mat_rib),
        ("CalHallNicheTrim",      bm_niche, mat_niche_glow),
        ("CalHallCoveBlue",       bm_cb,   mat_cove_b),
        ("CalHallCoveRose",       bm_cr,   mat_cove_r),
        ("CalHallPanelMonoliths", bm_pan,  mat_cal_panel),
    ]:
        if nm != "CalHallPanelMonoliths":
            bmesh.ops.recalc_face_normals(bmx, faces=bmx.faces)
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free()
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        link_obj(o, col); o.parent = root

    # 4. V11 Two-Tier Architectural Rotunda Lighting + Central Oculus Moonlight Shaft (eliminates L05-L07 black crushing!)
    ld_oc_moon = bpy.data.lights.new("RotundaOculusMoon", type='AREA')
    ld_oc_moon.shape = 'DISK'; ld_oc_moon.size = 11.5
    ld_oc_moon.energy = 2600.0; ld_oc_moon.color = (0.48, 0.72, 1.00)
    ld_oc_moon.spread = math.radians(105.0)
    lo_oc_moon = bpy.data.objects.new("RotundaOculusMoon", ld_oc_moon)
    lo_oc_moon.location = (0.0, cy_center, 16.45)
    lo_oc_moon.rotation_euler = (0.0, 0.0, 0.0)
    lo_oc_moon.visible_camera = False; lo_oc_moon.visible_glossy = True
    link_obj(lo_oc_moon, col); lo_oc_moon.parent = root

    rot_spots = []
    for idx_s in range(6):
        ang = math.radians(idx_s * 60.0 + 20.0)
        is_upper = (idx_s % 2 == 0)
        ld = bpy.data.lights.new(f"RotundaSpot_{idx_s}", type='SPOT')
        base_en = 340.0 if is_upper else 280.0
        ld.energy = base_en
        ld.spot_size = math.radians(102.0 if is_upper else 96.0)
        ld.spot_blend = 0.72
        ld.shadow_soft_size = 0.70
        base_col = (0.48, 0.74, 1.00) if is_upper else (0.96, 0.42, 0.70)
        ld.color = base_col
        lo = bpy.data.objects.new(f"RotundaSpot_{idx_s}", ld)
        rad_sp = 13.5 if is_upper else 12.2
        z_sp = 15.6 if is_upper else 12.0
        lo.location = (rad_sp * math.sin(ang), cy_center + rad_sp * math.cos(ang), z_sp)
        lo.rotation_euler = (math.radians(28.0 if is_upper else 10.0), 0.0, -ang)
        lo.visible_camera = False; lo.visible_glossy = True
        link_obj(lo, col); lo.parent = root
        rot_spots.append({"light": ld, "idx": idx_s, "is_blue": is_upper, "base_energy": base_en})

    # 5. Act II V6: Zero-Gravity Floating Calendar Sheets & Light Dust Motes (100% opaque, visible_shadow=False -> ~0 Cycles cost!)
    zero_g_rot = build_rotunda_zero_g_sheets(col, root, tex_assets_dir, cy_center=cy_center, radius=radius)

    return {
        "root": root,
        "bay_centers": bay_centers,
        "cy": cy_center,
        "radius": radius,
        "rot_spots": rot_spots,
        "cal_em_val": cal_em_v,
        "cove_blue_bsdf": mat_cove_b.node_tree.nodes["Principled BSDF"],
        "cove_rose_bsdf": mat_cove_r.node_tree.nodes["Principled BSDF"],
        "floor_glow_b_bsdf": mat_floor_glow_b.node_tree.nodes["Principled BSDF"],
        "floor_glow_r_bsdf": mat_floor_glow_r.node_tree.nodes["Principled BSDF"],
        "zero_g_rot": zero_g_rot,
    }


def _build_curved_paper_mesh(name, w=0.56, h=0.84, uv_crop=(0.0, 0.0, 1.0, 1.0), curl=0.055):
    """Low-poly 3x4 gently S-curved paper sheet (12 quads, 100% opaque -> negligible Cycles cost)."""
    bm = bmesh.new()
    uv_l = bm.loops.layers.uv.new("UVMap")
    nx, ny = 3, 4
    u0, v0, u1, v1 = uv_crop
    grid = []
    for iy in range(ny + 1):
        vy = iy / float(ny)
        row = []
        for ix in range(nx + 1):
            ux = ix / float(nx)
            px = (ux - 0.5) * w
            pz = (vy - 0.5) * h
            py = curl * math.sin((ux - 0.5) * math.pi) * math.cos((vy - 0.5) * math.pi * 0.85) + 0.35 * curl * math.sin(vy * math.pi)
            row.append(bm.verts.new((px, py, pz)))
        grid.append(row)
    for iy in range(ny):
        for ix in range(nx):
            f = bm.faces.new((grid[iy][ix], grid[iy][ix + 1], grid[iy + 1][ix + 1], grid[iy + 1][ix]))
            uvs = [
                (lerp(u0, u1, ix / float(nx)),       lerp(v0, v1, iy / float(ny))),
                (lerp(u0, u1, (ix + 1) / float(nx)), lerp(v0, v1, iy / float(ny))),
                (lerp(u0, u1, (ix + 1) / float(nx)), lerp(v0, v1, (iy + 1) / float(ny))),
                (lerp(u0, u1, ix / float(nx)),       lerp(v0, v1, (iy + 1) / float(ny))),
            ]
            for lp, uv in zip(f.loops, uvs):
                lp[uv_l].uv = uv
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name); bm.to_mesh(m); bm.free(); set_smooth(m)
    return m


def _make_calendar_paper_mat(name, tex_assets_dir, tint=(0.94, 0.90, 0.96, 1.0), em_str=0.30):
    """Opaque matte editorial paper shader sampling mv_calendar_hall_4k.png (0% transparency bounce overhead)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.72
    bsdf.inputs["Specular IOR Level"].default_value = 0.18
    bsdf.inputs["Emission Strength"].default_value = em_str
    tex = nt.nodes.new("ShaderNodeTexImage")
    cal_p = os.path.join(tex_assets_dir, "mv_calendar_hall_4k.png")
    if os.path.exists(cal_p):
        img = bpy.data.images.load(cal_p, check_existing=True)
        img.colorspace_settings.name = 'sRGB'
        tex.image = img
    mix_c = nt.nodes.new("ShaderNodeMix")
    mix_c.data_type = 'RGBA'; mix_c.blend_type = 'MULTIPLY'
    mix_c.inputs[0].default_value = 1.0
    mix_c.inputs[7].default_value = tint
    nt.links.new(tex.outputs["Color"], mix_c.inputs[6])
    nt.links.new(mix_c.outputs[2], bsdf.inputs["Base Color"])
    nt.links.new(mix_c.outputs[2], bsdf.inputs["Emission Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def build_rooftop_zero_g_drift(col, parent, tex_assets_dir):
    """
    Act II V6 (22.20 - 25.10s): Restrained anti-gravity foreshadowing near the Dawn Rooftop parapet.
    10 coral/sakura petals + 6 crisp calendar paper sheets lift gently upward during the eclipse vertigo
    without crossing the active lyric reading corridor (X in [-3.2, +2.6], Y in [105, 112]).
    """
    grp = bpy.data.objects.new("RoofZeroG_Root", None)
    link_obj(grp, col); grp.parent = parent

    mat_sheet = _make_calendar_paper_mat("RoofZeroGSheetMat", tex_assets_dir, tint=(1.00, 0.86, 0.90, 1.0), em_str=0.22)
    mat_petal = make_pbr_mat(
        "RoofZeroGPetalMat", (0.98, 0.36, 0.56, 1.0), metallic=0.0, roughness=0.45, coat=0.10,
        emission=(0.98, 0.32, 0.52, 1.0), emission_str=0.35
    )

    # 6 Calendar sheets strictly in left/right/far parapet zones (zero L04a/L04b text overlap!)
    sheet_specs = [
        {"pos": (-7.4, 111.5, 0.65), "sc": 0.72, "vy": 0.45, "vz": 1.35, "rx": 18, "ry": -22, "rz":  25, "ph": 0.2, "crop": (0.05, 0.50, 0.48, 0.95)},
        {"pos": ( 8.2, 113.2, 0.90), "sc": 0.78, "vy": 0.35, "vz": 1.50, "rx": -14, "ry": 26, "rz": -35, "ph": 1.3, "crop": (0.50, 0.50, 0.95, 0.95)},
        {"pos": (-5.8, 115.8, 1.40), "sc": 0.86, "vy": 0.30, "vz": 1.65, "rx": 24, "ry":  14, "rz":  12, "ph": 2.4, "crop": (0.05, 0.05, 0.48, 0.48)},
        {"pos": ( 9.8, 116.5, 1.90), "sc": 0.90, "vy": 0.25, "vz": 1.45, "rx": -20, "ry": -18, "rz": -48, "ph": 3.5, "crop": (0.50, 0.05, 0.95, 0.48)},
        {"pos": (-4.4, 118.2, 1.15), "sc": 0.82, "vy": 0.40, "vz": 1.55, "rx": 12, "ry": -28, "rz":  40, "ph": 4.6, "crop": (0.20, 0.25, 0.70, 0.75)},
        {"pos": ( 6.5, 119.0, 2.20), "sc": 0.88, "vy": 0.30, "vz": 1.40, "rx": -16, "ry": 20, "rz": -20, "ph": 5.3, "crop": (0.30, 0.45, 0.80, 0.95)},
    ]
    sheets = []
    for idx, sp in enumerate(sheet_specs):
        m = _build_curved_paper_mesh(f"RoofZeroGSheetM_{idx}", w=0.52 * sp["sc"], h=0.78 * sp["sc"], uv_crop=sp["crop"], curl=0.05)
        o = bpy.data.objects.new(f"RoofZeroGSheet_{idx}", m)
        o.data.materials.append(mat_sheet)
        o.visible_shadow = False
        o.location = sp["pos"]
        link_obj(o, col); o.parent = grp
        sheets.append((o, sp))

    # 10 Nina Ai coral-pink petals drifting upward along parapet horizon
    bm_pt = bmesh.new()
    bmesh.ops.create_grid(bm_pt, x_segments=2, y_segments=2, size=0.08)
    for v in bm_pt.verts:
        v.co.y *= 1.45
        v.co.z += 0.025 * (v.co.x * v.co.x * 40.0 - v.co.y * v.co.y * 15.0)
    m_pt = bpy.data.meshes.new("RoofZeroGPetalM"); bm_pt.to_mesh(m_pt); bm_pt.free(); set_smooth(m_pt)
    rng = random.Random(20260422)
    petals = []
    for pi in range(10):
        side_x = -1.0 if (pi % 2 == 0) else 1.0
        px = side_x * rng.uniform(3.8, 9.5)
        py = rng.uniform(109.5, 118.5)
        pz = rng.uniform(0.2, 2.4)
        o = bpy.data.objects.new(f"RoofZeroGPetal_{pi}", m_pt)
        o.data.materials.append(mat_petal)
        o.visible_shadow = False
        o.location = (px, py, pz)
        sc = rng.uniform(0.85, 1.45)
        o.scale = (sc, sc, sc)
        link_obj(o, col); o.parent = grp
        petals.append((o, {
            "pos": (px, py, pz),
            "vz": rng.uniform(1.05, 1.85),
            "ph": rng.uniform(0.0, 6.28),
            "wx": rng.uniform(0.25, 0.65),
        }))
    return {"root": grp, "sheets": sheets, "petals": petals}


def animate_rooftop_zero_g(zg_info, t):
    """Smooth anti-gravity lift starting subtly at 23.25s and blooming across 23.50..25.10s."""
    u_on = smootherstep((t - 23.25) / 0.55)
    dt = max(0.0, t - 23.25)
    show = (t >= 23.22)
    for o, sp in zg_info["sheets"]:
        o.hide_render = not show; o.hide_viewport = not show
        if not show:
            continue
        x0, y0, z0 = sp["pos"]
        ph = sp["ph"]
        lift = sp["vz"] * (0.45 * dt + 0.55 * dt * dt * 0.45)
        sway_x = 0.28 * math.sin(t * 1.9 + ph)
        o.location = (x0 + sway_x, y0 + sp["vy"] * dt, z0 + lift)
        o.rotation_euler = (
            math.radians(sp["rx"]) + 0.35 * math.sin(t * 2.4 + ph),
            math.radians(sp["ry"]) + 0.52 * math.cos(t * 2.0 + ph * 1.2),
            math.radians(sp["rz"]) + 0.42 * dt,
        )
        sc_u = max(0.01, u_on)
        o.scale = (sc_u, sc_u, sc_u)
    for o, sp in zg_info["petals"]:
        o.hide_render = not show; o.hide_viewport = not show
        if not show:
            continue
        x0, y0, z0 = sp["pos"]
        ph = sp["ph"]
        lift = sp["vz"] * (0.50 * dt + 0.50 * dt * dt * 0.45)
        o.location = (x0 + sp["wx"] * math.sin(t * 2.3 + ph), y0 + 0.35 * dt, z0 + lift)
        o.rotation_euler = (t * 2.2 + ph, math.sin(t * 2.8 + ph) * 1.1, t * 1.6 - ph)


def build_rotunda_zero_g_sheets(col, parent, tex_assets_dir, cy_center=170.0, radius=22.0):
    """
    Act II V6 (25.12 - 31.26s): 20 zero-gravity floating 3D calendar paper sheets + 48 upward-drifting
    light dust motes strictly placed in upper architectural air & outer perimeter rings (R = 13.5..19.5m)
    so they enrich scale & bokeh parallax with ZERO obstruction of active 3D lyrics and ~0 Cycles overhead!
    """
    grp = bpy.data.objects.new("RotZeroG_Root", None)
    link_obj(grp, col); grp.parent = parent

    mat_s_ice  = _make_calendar_paper_mat("RotZeroGSheetIce",  tex_assets_dir, tint=(0.80, 0.90, 1.00, 1.0), em_str=0.34)
    mat_s_rose = _make_calendar_paper_mat("RotZeroGSheetRose", tex_assets_dir, tint=(1.00, 0.72, 0.86, 1.0), em_str=0.36)

    rng = random.Random(20260425)
    crops = [
        (0.04, 0.52, 0.48, 0.96), (0.52, 0.52, 0.96, 0.96),
        (0.04, 0.04, 0.48, 0.48), (0.52, 0.04, 0.96, 0.48),
        (0.22, 0.28, 0.74, 0.80), (0.10, 0.35, 0.62, 0.88),
    ]
    sheets = []
    # 12 High-Vault Zero-G Sheets (Z = 6.2..12.6m, R = 14.0..18.8m -> strictly OUTSIDE R=8.8m Oculus dive funnel!)
    #  8 Mid-Perimeter Zero-G Sheets (Z = -0.6..2.6m, R = 16.5..19.2m -> softly bokeh-blurred behind lyrics at f/2.0!)
    #  4 Foreground-Parallax Flank Zero-G Sheets placed clear of Oculus/Mezzanine/Compass lyric sightlines!
    for idx in range(24):
        is_high = (idx < 12)
        is_fg   = (idx >= 20)
        if is_high:
            # Split cleanly around North Portal corridor (|ang| >= 30 deg -> 0% L08 occlusion, frames portal wings!)
            high_angles = [-128.0, -108.0, -88.0, -68.0, -48.0, -30.0, 30.0, 48.0, 68.0, 88.0, 108.0, 128.0]
            ang_deg = high_angles[idx] + rng.uniform(-3.0, 3.0)
            rad = rng.uniform(14.0, 18.8)
            z0 = rng.uniform(6.2, 12.6)
            w_s = rng.uniform(0.56, 0.82)
        elif is_fg:
            fg_specs = [
                (-136.0, 13.8, 7.80, 0.46),
                ( -52.0, 14.6, 5.20, 0.46),
                ( +52.0, 14.8, 3.80, 0.46),
                (+132.0, 13.4, 0.85, 0.44),
            ]
            ang_deg, rad, z0, w_s = fg_specs[idx - 20]
        else:
            # Placed far behind lyrics (R = 16.6..19.1m, clearly behind texts at 5-9m and clear of R=21.74m walls!)
            mid_angles = [-92.0, -72.0, -56.0, -24.0, 14.0, 38.0, 62.0, 88.0]
            ang_deg = mid_angles[idx - 12]
            rad = rng.uniform(16.6, 19.1)
            z0 = rng.uniform(-0.4, 2.2)
            w_s = rng.uniform(0.48, 0.66)
        ang = math.radians(ang_deg)
        x0 = rad * math.sin(ang)
        y0 = cy_center + rad * math.cos(ang)
        m = _build_curved_paper_mesh(f"RotZeroGSheetM_{idx}", w=w_s, h=w_s * 1.5, uv_crop=crops[idx % len(crops)], curl=0.055)
        o = bpy.data.objects.new(f"RotZeroGSheet_{idx}", m)
        o.data.materials.append(mat_s_rose if (idx % 4 == 1) else mat_s_ice)
        o.visible_shadow = False
        o.location = (x0, y0, z0)
        link_obj(o, col); o.parent = grp
        sheets.append((o, {
            "x0": x0, "y0": y0, "z0": z0, "ang": ang,
            "vz": rng.uniform(0.28, 0.46) if is_fg else rng.uniform(0.32, 0.56),
            "ph": rng.uniform(0.0, 6.28),
            "rx0": rng.uniform(-0.35, 0.35),
            "ry0": rng.uniform(-0.35, 0.35),
            "flip_group": idx % 3,
            "z_lo": 5.2 if is_high else (4.2 if idx == 20 else (-0.2 if is_fg else -1.2)),
            "z_span": 8.6 if is_high else (4.8 if idx == 20 else (5.4 if is_fg else 4.4)),
        }))

    # 48 Zero-Gravity Light Dust Motes (2 merged opaque meshes for ultra-fast Cycles BVH & zero per-mote overhead!)
    mat_m_ice  = make_pbr_mat("RotZeroGMoteIce",  (0.48, 0.78, 1.0, 1.0), 0.0, 0.2, 0.0, emission=(0.45, 0.76, 1.0, 1.0), emission_str=3.4)
    mat_m_rose = make_pbr_mat("RotZeroGMoteRose", (1.00, 0.36, 0.66, 1.0), 0.0, 0.2, 0.0, emission=(1.00, 0.32, 0.62, 1.0), emission_str=3.6)
    bm_mi, bm_mr = bmesh.new(), bmesh.new()
    for mi in range(48):
        ang = rng.uniform(-math.pi * 0.78, math.pi * 0.78)
        rad = rng.uniform(11.8, 19.6)
        mx = rad * math.sin(ang)
        my = cy_center + rad * math.cos(ang)
        mz = rng.uniform(-0.8, 12.2)
        bmx = bm_mr if (mi % 3 == 0) else bm_mi
        bmesh.ops.create_icosphere(bmx, subdivisions=1, radius=rng.uniform(0.026, 0.058), matrix=Matrix.Translation((mx, my, mz)))
    mote_objs = []
    for nm, bmx, mt in (("RotZeroGMotesIce", bm_mi, mat_m_ice), ("RotZeroGMotesRose", bm_mr, mat_m_rose)):
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free(); set_smooth(m)
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        o.visible_shadow = False; link_obj(o, col); o.parent = grp
        mote_objs.append(o)

    return {"root": grp, "sheets": sheets, "mote_objs": mote_objs}


def animate_rotunda_zero_g(zg_rot, t):
    """
    Zero-gravity upward drift + subtle 130 BPM snare-synced 3D page-flip on floating Rotunda sheets.
    Snare beats in Rotunda: ~25.55, 26.47, 27.40, 28.32, 29.24, 30.17, 31.09s (0.923s interval).
    """
    dt = max(0.0, t - 25.12)
    snare_times = (25.55, 26.47, 27.40, 28.32, 29.24, 30.17, 31.09)
    for o, sp in zg_rot["sheets"]:
        ph = sp["ph"]
        z_rel = ((sp["z0"] - sp["z_lo"]) + sp["vz"] * dt) % sp["z_span"]
        z_now = sp["z_lo"] + z_rel
        # Cumulative smooth 180-deg page flip on this sheet's staggered snare hits
        flip_rad = 0.0
        for s_idx, ts in enumerate(snare_times):
            if (s_idx % 3) == sp["flip_group"]:
                flip_rad += math.pi * smootherstep((t - ts) / 0.28)
        o.location = (
            sp["x0"] + 0.18 * math.sin(t * 1.15 + ph),
            sp["y0"] + 0.18 * math.cos(t * 1.05 + ph),
            z_now,
        )
        o.rotation_euler = (
            sp["rx0"] + 0.22 * math.sin(t * 1.4 + ph),
            sp["ry0"] + flip_rad + 0.16 * math.cos(t * 1.2 + ph),
            -sp["ang"] + 0.28 * math.sin(t * 0.9 + ph),
        )
    # Slow upward zero-gravity drift on light dust motes
    for idx_m, om in enumerate(zg_rot["mote_objs"]):
        om.location = (0.0, 0.0, 0.28 * dt + 0.06 * math.sin(t * 1.3 + idx_m * 2.1))


def _make_real_ruby_liquid_mat(name="RealRubyLiquidMat"):
    """
    Physically authentic Cycles refractive liquid material (IOR 1.333 water/ruby-ink!) using
    Beer-Lambert Volume Absorption - crystal clear glossy Fresnel highlights + jewel ruby interior,
    calibrated density so thin splash sheets gleam translucent crimson instead of dark grey facets!
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (1.00, 0.94, 0.96, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.008
    bsdf.inputs["IOR"].default_value = 1.333
    bsdf.inputs["Transmission Weight"].default_value = 0.98
    bsdf.inputs["Coat Weight"].default_value = 1.0
    bsdf.inputs["Coat Roughness"].default_value = 0.006
    bsdf.inputs["Specular IOR Level"].default_value = 0.56
    bsdf.inputs["Emission Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 0.0

    # Physical Volume Absorption + Subtle Translucent Ruby Volume Scatter -> rich jewel liquid glow!
    v_abs = nt.nodes.new("ShaderNodeVolumeAbsorption")
    v_abs.inputs["Color"].default_value = (0.94, 0.032, 0.16, 1.0)
    v_abs.inputs["Density"].default_value = 2.45
    v_sct = nt.nodes.new("ShaderNodeVolumeScatter")
    v_sct.inputs["Color"].default_value = (1.00, 0.14, 0.34, 1.0)
    v_sct.inputs["Density"].default_value = 0.30
    v_sct.inputs["Anisotropy"].default_value = 0.62
    v_add = nt.nodes.new("ShaderNodeAddShader")

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    nt.links.new(v_abs.outputs["Volume"], v_add.inputs[0])
    nt.links.new(v_sct.outputs["Volume"], v_add.inputs[1])
    nt.links.new(v_add.outputs["Shader"], out.inputs["Volume"])
    return mat


def _build_polar_water_mesh(name, radius=7.50, n_ang=96, n_rad=56):
    """
    High-resolution concentric polar water surface mesh (5,376 smooth faces) with dense
    radial clustering near the splash zone (r = R * (i/N)^1.48) and a tiny smooth center cap
    so 3D physical gravity-capillary wave ripples deform cleanly with ZERO radial pleats.
    """
    bm = bmesh.new()
    rings = []
    r_inner = 0.035
    for ir in range(n_rad + 1):
        u = ir / n_rad
        r = r_inner + (radius - r_inner) * (u ** 1.48)
        ring = []
        for ia in range(n_ang):
            ang = (ia / n_ang) * 2.0 * math.pi
            ring.append(bm.verts.new((r * math.cos(ang), r * math.sin(ang), 0.0)))
        rings.append(ring)
    # Tiny flat inner center polygon (r = 3.5cm) avoids radial fan pinching
    bm.faces.new(rings[0])
    for ir in range(n_rad):
        for ia in range(n_ang):
            jn = (ia + 1) % n_ang
            bm.faces.new((rings[ir][ia], rings[ir + 1][ia], rings[ir + 1][jn], rings[ir][jn]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name); bm.to_mesh(m); bm.free(); set_smooth(m)
    # Cache polar coordinates (r, ang) for ultra-fast per-frame physical wave evaluation!
    polar = []
    for v in m.vertices:
        polar.append((math.hypot(v.co.x, v.co.y), math.atan2(v.co.y, v.co.x)))
    return m, polar


def _build_organic_sphere_mesh(name, n_u=44, n_v=28):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=n_u, v_segments=n_v, radius=1.0)
    m = bpy.data.meshes.new(name); bm.to_mesh(m); bm.free(); set_smooth(m)
    base_dirs = [v.co.copy() for v in m.vertices]
    return m, base_dirs


def _build_splash_crown_mesh(name, n_ang=96, n_prof=32):
    """
    Smooth CLOSED continuous toroidal-cross-section liquid chalice mesh (continuous smooth profile loop
    around outer meniscus -> flaring chalice wall -> rounded bulbous surface-tension rim apex -> inner bowl
    -> inner base seal). Combined with SUBSURF level 2, eliminates ALL sharp triangular crystal facets!
    """
    bm = bmesh.new()
    rings = []
    for ip in range(n_prof):
        ring = []
        for ia in range(n_ang):
            ang = (ia / n_ang) * 2.0 * math.pi
            ring.append(bm.verts.new((math.cos(ang), math.sin(ang), ip / float(n_prof))))
        rings.append(ring)
    for ip in range(n_prof):
        ip_n = (ip + 1) % n_prof
        for ia in range(n_ang):
            jn = (ia + 1) % n_ang
            bm.faces.new((rings[ip][ia], rings[ip][jn], rings[ip_n][jn], rings[ip_n][ia]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name); bm.to_mesh(m); bm.free(); set_smooth(m)
    return m, n_ang, n_prof


def _build_worthington_jet_mesh(name, n_ang=48, n_h=28):
    """Smooth closed liquid column with rounded bulbous dome cap (Worthington rebound jet)."""
    bm = bmesh.new()
    rings = []
    for ih in range(n_h):
        u = ih / n_h  # 0 .. (n_h-1)/n_h
        ring = []
        for ia in range(n_ang):
            ang = (ia / n_ang) * 2.0 * math.pi
            ring.append(bm.verts.new((0.25 * math.cos(ang), 0.25 * math.sin(ang), u)))
        rings.append(ring)
    v_top = bm.verts.new((0.0, 0.0, 1.0))
    for ih in range(n_h - 1):
        for ia in range(n_ang):
            jn = (ia + 1) % n_ang
            bm.faces.new((rings[ih][ia], rings[ih][jn], rings[ih + 1][jn], rings[ih + 1][ia]))
    for ia in range(n_ang):
        jn = (ia + 1) % n_ang
        bm.faces.new((rings[-1][ia], rings[-1][jn], v_top))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name); bm.to_mesh(m); bm.free(); set_smooth(m)
    return m, n_ang, n_h


def build_kanji_sanctuary(col, cc0_dir, tex_assets_dir, y_start=194.0, y_vault_end=248.0, cy_sanc=274.0):
    """
    ACT II V3 ZONE 5:
    - Y = 194..248m (Width 28m, |X| = 14.0m): Grand Widened Crimson Kanji Crest Cathedral Vault
      enabling wide 130-deg horizontal pendulum orbits + worm's-eye grazing sweeps!
    - Center (0, 274, 0), Radius 17.5m: Full 360-degree 16-Pillar Cobalt Bokeh Sanctuary Atrium
      + 360-deg deeply grounded midnight Tokyo skyline ring
      + REAL Cycles 3D Physical Liquid Basin (5,376-face animated wave surface, submerged caustic bed,
        organic wobbling ruby-liquid sphere with Beer-Lambert volume absorption, solid double-walled
        sculpted coronet splash crown, 16 ballistic parabolic satellite droplets, and Worthington jet!).
    """
    root = bpy.data.objects.new("Zone5_KanjiVault_Root", None)
    link_obj(root, col)
    tex_dir = os.path.join(cc0_dir, "textures")
    rng = random.Random(20260414)

    mat_conc = make_cc0_pbr_mat(
        "VaultConcreteDark", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.26, 0.26, 0.26), tint=(0.012, 0.024, 0.072, 1.0), tint_fac=0.96,
        rough_mult=0.70, rough_add=0.14, normal_str=0.88, coat=0.10, val_boost=1.15
    )
    mat_steel = make_pbr_mat("VaultSteel", (0.016, 0.024, 0.056, 1.0), metallic=0.76, roughness=0.34, coat=0.12, coat_rough=0.24)
    mat_pillar_gl = make_pbr_mat("VaultPillarGlass", (0.014, 0.028, 0.082, 1.0), metallic=0.42, roughness=0.26, coat=0.18, coat_rough=0.22, spec=0.38)
    mat_crim_cove = make_pbr_mat("VaultCrimsonCove", (0.98, 0.12, 0.42, 1.0), 0.0, 0.2, 0.0, emission=(0.94, 0.10, 0.38, 1.0), emission_str=1.9)
    # Act II V6: 3 sequential Kanji Cathedral bay cove zones for architectural heartbeat awakening (0% equalizer tackiness!)
    mat_crim_zones = [
        make_pbr_mat(f"VaultCrimsonCove_Z{zi}", (0.98, 0.12, 0.42, 1.0), 0.0, 0.2, 0.0, emission=(0.94, 0.10, 0.38, 1.0), emission_str=1.9)
        for zi in range(3)
    ]
    mat_ice_trim  = make_pbr_mat("SancIceTrim", (0.42, 0.72, 1.0, 1.0), 0.0, 0.2, 0.0, emission=(0.34, 0.62, 0.96, 1.0), emission_str=1.45)

    kj_tex_p = os.path.join(tex_assets_dir, "mv_kanji_crest_4k.png")
    mat_kj_panel, _, _, _ = make_oled_glass_mat(
        "VaultKanjiWallGlass", image_path=kj_tex_p, emission_strength=0.90,
        glass_rough=0.14, coat_wt=0.40, spec_lvl=0.28, vignette=0.14
    )

    bm_vc, bm_vs, bm_vcr, bm_kj = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    bm_vcr_zones = [bmesh.new(), bmesh.new(), bmesh.new()]
    uv_kj = bm_kj.loops.layers.uv.new("UVMap")

    # 1. Grand Monumental Transition Portal Archway at Y = 194.0m (Rotunda -> Widened Crimson Kanji Vault)
    for side in (-1.0, 1.0):
        _add_box(bm_vc,  side * 10.60, 194.0, 6.80, 3.20, 1.80, 18.20)
        _add_box(bm_vs,  side *  8.95, 194.0, 6.80, 0.22, 1.90, 18.30)
        _add_box(bm_vcr, side *  8.82, 194.0, 6.20, 0.08, 0.14, 15.80)
    _add_box(bm_vc,  0.0, 194.0, 14.80, 24.40, 1.85, 2.80)
    _add_box(bm_vs,  0.0, 194.0, 13.35, 18.00, 1.95, 0.28)
    _add_box(bm_vcr, 0.0, 193.02, 13.35, 17.40, 0.09, 0.09)

    # 2. Widened Crimson Kanji Cathedral Vault (Y = 196..248m, |X| = 14.0m = 28m wide!)
    n_vbays = 6
    vlen = (y_vault_end - 196.0) / n_vbays  # 8.67m bays
    for side in (-1.0, 1.0):
        _add_box(bm_vc, side * 14.40, 222.0, 7.20, 0.85, 54.0, 19.20)
        for bi in range(n_vbays):
            ya = 196.0 + bi * vlen
            yb = ya + vlen
            ym = 0.5 * (ya + yb)
            # Fluted Concrete Cathedral Piers (|X| = 13.15m)
            for sub_f in (-0.36, 0.0, 0.36):
                _add_box(bm_vc, side * 13.15, ya + sub_f * 1.05, 7.20, 0.96, 0.26, 19.00)
            _add_box(bm_vs, side * 12.64, ya, 7.20, 0.14, 1.08, 19.05)

            # Tall backlit Kanji Crest recessed walls (2 monumental tiers, exact 1:1 square matching 2048x2048 -> 0.00% stretch!)
            y0_k = ya + 0.65
            y1_k = yb - 0.65
            w_k = y1_k - y0_k  # 7.3667m exact 1:1 height
            xk = side * 13.88
            for z0_k, z1_k in ((-1.55, -1.55 + w_k), (6.66, 6.66 + w_k)):
                if side < 0:
                    ck = [(xk, y0_k, z0_k), (xk, y1_k, z0_k), (xk, y1_k, z1_k), (xk, y0_k, z1_k)]
                else:
                    ck = [(xk, y1_k, z0_k), (xk, y0_k, z0_k), (xk, y0_k, z1_k), (xk, y1_k, z1_k)]
                _add_uv_panel(bm_kj, uv_kj, ck)
            _add_box(bm_vs,  side * 13.75, ym, -1.68, 0.34, vlen - 1.0, 0.24)
            _add_box(bm_vs,  side * 13.75, ym,  6.24, 0.34, vlen - 1.0, 0.34)
            _add_box(bm_vs,  side * 13.75, ym, 14.16, 0.34, vlen - 1.0, 0.24)
            z_idx_v = min(2, bi // 2)
            _add_box(bm_vcr_zones[z_idx_v], side * 13.52, ym, -2.14, 0.09, vlen - 1.1, 0.10)
            # Subtle vertical architectural light rib along pier inner reveal (clear of VaultSteel |X|=12.57..12.71!)
            _add_box(bm_vcr_zones[z_idx_v], side * 12.52, ya, 7.20, 0.055, 0.08, 17.60)
        _add_box(bm_vc, side * 13.15, y_vault_end, 7.20, 1.00, 1.15, 19.00)
        _add_box(bm_vs, side * 13.15, 222.0, 16.20, 0.72, 52.0, 0.48)
    for yb_sky in (202.0, 213.0, 224.0, 235.0, 246.0):
        _add_box(bm_vs, 0.0, yb_sky, 16.20, 27.60, 0.42, 0.48)

    for nm, bmx, mt in [
        ("VaultConcrete",       bm_vc,  mat_conc),
        ("VaultSteel",          bm_vs,  mat_steel),
        ("VaultCrimsonCove",    bm_vcr, mat_crim_cove),
        ("VaultCrimsonCove_Z0", bm_vcr_zones[0], mat_crim_zones[0]),
        ("VaultCrimsonCove_Z1", bm_vcr_zones[1], mat_crim_zones[1]),
        ("VaultCrimsonCove_Z2", bm_vcr_zones[2], mat_crim_zones[2]),
        ("VaultKanjiMonoliths", bm_kj,  mat_kj_panel),
    ]:
        bmesh.ops.recalc_face_normals(bmx, faces=bmx.faces)
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free()
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        link_obj(o, col); o.parent = root

    vault_spots = []
    for idx_v, vy in enumerate((205.0, 220.0, 236.0)):
        ld = bpy.data.lights.new(f"VaultCrimsonSpot_{idx_v}", type='SPOT')
        ld.energy = 320.0; ld.spot_size = math.radians(92.0); ld.spot_blend = 0.72
        ld.shadow_soft_size = 0.65
        ld.color = (0.98, 0.18, 0.48) if (idx_v % 2 == 0) else (0.36, 0.60, 1.0)
        lo = bpy.data.objects.new(f"VaultCrimsonSpot_{idx_v}", ld)
        lo.location = ((-3.8 if idx_v % 2 == 0 else 3.8), vy, 11.4)
        lo.rotation_euler = (math.radians(6.0), 0.0, 0.0)
        lo.visible_camera = False; lo.visible_glossy = False
        link_obj(lo, col); lo.parent = root
        vault_spots.append(ld)

    # 3. FULL 360-DEGREE Cobalt Bokeh Sanctuary Colonnade (Center (0, 274, 0), Radius 17.5m, 14 monolith pillars!)
    # Open South entry gap around 180 deg (-Y toward Kanji Vault) so camera glides seamlessly in,
    # while ALL other azimuths (-150..+150 deg) feature majestic colonnade parallax during the 220-deg orbit!
    bm_sc_gl, bm_sc_st, bm_sc_ic, bm_sc_cr = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    cx_a, cy_a, r_a = 0.0, cy_sanc, 17.5
    col_angles = [
        -148.0, -128.0, -108.0, -88.0, -68.0, -48.0, -28.0,
          28.0,   48.0,   68.0,  88.0, 108.0, 128.0, 148.0,
    ]
    for i_p, th_deg in enumerate(col_angles):
        th = math.radians(th_deg)
        px = cx_a + r_a * math.sin(th)
        py = cy_a + r_a * math.cos(th)
        h_p = 20.6
        cz_p = -2.20 + h_p * 0.5
        rot_p = Matrix.Translation((px, py, cz_p)) @ Matrix.Rotation(-th, 4, 'Z')

        r_g = bmesh.ops.create_cube(bm_sc_gl, size=1.0)
        for v in r_g["verts"]:
            v.co.x *= 1.18; v.co.y *= 1.65; v.co.z *= h_p
            v.co = rot_p @ v.co
        # Exterior left/right structural steel flange fins outside glass half-width (|x|=0.595..0.675 -> 0 BVH overlap!)
        for fl_s in (-1.0, 1.0):
            r_s = bmesh.ops.create_cube(bm_sc_st, size=1.0)
            for v in r_s["verts"]:
                v.co.x = v.co.x * 0.08 + fl_s * 0.635
                v.co.y *= 0.34
                v.co.z *= h_p + 0.12
                v.co = rot_p @ v.co
        bm_trim = bm_sc_cr if (i_p % 3 == 0) else bm_sc_ic
        in_off = rot_p @ Vector((-math.copysign(0.635, th_deg), -0.68, 0.0))
        r_t = bmesh.ops.create_cube(bm_trim, size=1.0)
        for v in r_t["verts"]:
            v.co = Vector((v.co.x * 0.055 + in_off.x, v.co.y * 0.055 + in_off.y, v.co.z * (h_p - 0.6) + cz_p))

    for nm, bmx, mt in [
        ("SancColonnadeGlass", bm_sc_gl, mat_pillar_gl),
        ("SancColonnadeSteel", bm_sc_st, mat_steel),
        ("SancIceEdges",       bm_sc_ic, mat_ice_trim),
        ("SancRoseEdges",      bm_sc_cr, mat_crim_cove),
    ]:
        bmesh.ops.recalc_face_normals(bmx, faces=bmx.faces)
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free()
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        link_obj(o, col); o.parent = root

    # Full 360-deg Atmospheric Bokeh Motes strictly outside R = 19..34m (zero clutter behind lyrics!)
    mat_bk_blue = make_pbr_mat("SancBokehBlue", (0.29, 0.42, 0.88, 1.0), 0.0, 0.2, 0.0, emission=(0.29, 0.42, 0.88, 1.0), emission_str=5.0)
    mat_bk_mag  = make_pbr_mat("SancBokehMag",  (0.96, 0.10, 0.60, 1.0), 0.0, 0.2, 0.0, emission=(0.96, 0.10, 0.60, 1.0), emission_str=5.4)
    bm_bb, bm_bm = bmesh.new(), bmesh.new()
    for mi in range(72):
        ang = rng.uniform(-math.pi, math.pi)
        # Keep Vault corridor entrance clean
        if abs(ang) > 2.65:
            ang *= 0.65
        dist = rng.uniform(19.0, 34.0)
        mx = math.sin(ang) * dist
        my = cy_sanc + math.cos(ang) * dist
        mz = rng.uniform(-0.6, 13.0)
        rad = rng.uniform(0.06, 0.16)
        bmx = bm_bm if (mi % 3 == 0) else bm_bb
        bmesh.ops.create_icosphere(bmx, subdivisions=2, radius=rad, matrix=Matrix.Translation((mx, my, mz)))
    sanc_mote_objs = []
    for nm, bmx, mt in (("SancBokehMotBlue", bm_bb, mat_bk_blue), ("SancBokehMotMag", bm_bm, mat_bk_mag)):
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free(); set_smooth(m)
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        o.visible_shadow = False; link_obj(o, col); o.parent = root
        sanc_mote_objs.append(o)

    # Full 360-deg 2-Ring Distant Tokyo Midnight Skyline with Procedural Micro-Windows & Atmospheric Cobalt Mist!
    def _make_sanc_horizon_mat(name, win_em=0.42, mist_em=0.18, win_thresh=0.58):
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = nt.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (0.008, 0.018, 0.052, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.24
        bsdf.inputs["Roughness"].default_value = 0.56
        bsdf.inputs["Coat Weight"].default_value = 0.14

        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])

        # Crisp micro-window brick grid masked by low-freq Noise (~20% lit windows, ice-blue + rare coral-rose!)
        br = nt.nodes.new("ShaderNodeTexBrick")
        br.offset = 0.0; br.squash = 1.0
        br.inputs["Scale"].default_value = 0.90
        br.inputs["Mortar Size"].default_value = 0.24
        br.inputs["Mortar Smooth"].default_value = 0.05
        br.inputs["Brick Width"].default_value = 0.62
        br.inputs["Row Height"].default_value = 0.36
        br.inputs["Color1"].default_value = (0.28, 0.62, 1.00, 1.0)
        br.inputs["Color2"].default_value = (0.90, 0.30, 0.56, 1.0)
        br.inputs["Mortar"].default_value = (0.0, 0.0, 0.0, 1.0)
        nt.links.new(tc.outputs["Object"], br.inputs["Vector"])

        ns = nt.nodes.new("ShaderNodeTexNoise")
        ns.inputs["Scale"].default_value = 0.16
        ns.inputs["Detail"].default_value = 2.0
        ns.inputs["Roughness"].default_value = 0.50
        nt.links.new(tc.outputs["Object"], ns.inputs["Vector"])

        n_rmp = nt.nodes.new("ShaderNodeValToRGB")
        n_rmp.color_ramp.elements[0].position = win_thresh; n_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        n_rmp.color_ramp.elements[1].position = min(0.95, win_thresh + 0.14); n_rmp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        nt.links.new(ns.outputs["Fac"], n_rmp.inputs["Fac"])

        # Mask out windows on underground bases (Z < -1.2) and roof caps
        z_win_mask = nt.nodes.new("ShaderNodeMapRange"); z_win_mask.clamp = True
        z_win_mask.inputs["From Min"].default_value = -1.2
        z_win_mask.inputs["From Max"].default_value = 0.8
        z_win_mask.inputs["To Min"].default_value = 0.0
        z_win_mask.inputs["To Max"].default_value = 1.0
        nt.links.new(sep.outputs["Z"], z_win_mask.inputs["Value"])

        w_fac = nt.nodes.new("ShaderNodeMath"); w_fac.operation = 'MULTIPLY'
        nt.links.new(n_rmp.outputs["Color"], w_fac.inputs[0])
        nt.links.new(z_win_mask.outputs["Result"], w_fac.inputs[1])

        # Vertical midnight-cobalt atmospheric horizon mist gradient at lower elevations
        mist_map = nt.nodes.new("ShaderNodeMapRange"); mist_map.clamp = True
        mist_map.inputs["From Min"].default_value = -6.0
        mist_map.inputs["From Max"].default_value = 11.5
        mist_map.inputs["To Min"].default_value = 1.0
        mist_map.inputs["To Max"].default_value = 0.0
        nt.links.new(sep.outputs["Z"], mist_map.inputs["Value"])

        mist_col_mix = nt.nodes.new("ShaderNodeMix"); mist_col_mix.data_type = 'RGBA'
        mist_col_mix.inputs[6].default_value = (0.012, 0.026, 0.072, 1.0)
        mist_col_mix.inputs[7].default_value = (0.032, 0.074, 0.215, 1.0)
        nt.links.new(mist_map.outputs["Result"], mist_col_mix.inputs[0])

        em_col_mix = nt.nodes.new("ShaderNodeMix"); em_col_mix.data_type = 'RGBA'
        nt.links.new(w_fac.outputs["Value"], em_col_mix.inputs[0])
        nt.links.new(mist_col_mix.outputs[2], em_col_mix.inputs[6])
        nt.links.new(br.outputs["Color"], em_col_mix.inputs[7])

        em_str_map = nt.nodes.new("ShaderNodeMapRange"); em_str_map.clamp = True
        em_str_map.inputs["From Min"].default_value = 0.0
        em_str_map.inputs["From Max"].default_value = 1.0
        em_str_map.inputs["To Min"].default_value = mist_em
        em_str_map.inputs["To Max"].default_value = win_em
        nt.links.new(w_fac.outputs["Value"], em_str_map.inputs["Value"])

        nt.links.new(em_col_mix.outputs[2], bsdf.inputs["Emission Color"])
        nt.links.new(em_str_map.outputs["Result"], bsdf.inputs["Emission Strength"])
        return mat

    mat_sanc_sky_sil = _make_sanc_horizon_mat("SancTokyoHorizonSil", win_em=0.44, mist_em=0.22, win_thresh=0.58)
    mat_sanc_sky_far = _make_sanc_horizon_mat("SancTokyoHorizonSilFar", win_em=0.18, mist_em=0.14, win_thresh=0.66)

    bm_hs = bmesh.new()
    for ia in range(44):
        ang_d = -155.0 + (ia / 43.0) * 310.0  # wraps around W -> N -> E -> SE/SW leaving South Vault clean
        ang = math.radians(ang_d)
        r_sky = rng.uniform(48.0, 72.0)
        hx = r_sky * math.sin(ang)
        hy = cy_sanc + r_sky * math.cos(ang)
        hbw = rng.uniform(4.2, 7.2)
        z_top_s = rng.uniform(5.2, 13.5)
        z_bot_s = -22.0
        _add_box(bm_hs, hx, hy, 0.5 * (z_top_s + z_bot_s), hbw, 5.2, z_top_s - z_bot_s, rot_z=-ang)
        if rng.random() > 0.45:
            _add_box(bm_hs, hx, hy, z_top_s + 0.9, hbw * 0.55, 3.0, 1.8, rot_z=-ang)
    m_hs = bpy.data.meshes.new("SancHorizonSilM"); bm_hs.to_mesh(m_hs); bm_hs.free()
    o_hs = bpy.data.objects.new("SancHorizonSil", m_hs)
    o_hs.data.materials.append(mat_sanc_sky_sil)
    link_obj(o_hs, col); o_hs.parent = root

    # Second deeper atmospheric Tokyo skyline ring (R = 78..108m) for orbital parallax depth!
    bm_hs2 = bmesh.new()
    for ia2 in range(34):
        ang_d2 = -152.0 + (ia2 / 33.0) * 304.0
        ang2 = math.radians(ang_d2)
        r_sky2 = rng.uniform(78.0, 108.0)
        hx2 = r_sky2 * math.sin(ang2)
        hy2 = cy_sanc + r_sky2 * math.cos(ang2)
        hbw2 = rng.uniform(6.4, 11.2)
        z_top_s2 = rng.uniform(9.5, 20.5)
        z_bot_s2 = -26.0
        _add_box(bm_hs2, hx2, hy2, 0.5 * (z_top_s2 + z_bot_s2), hbw2, 7.2, z_top_s2 - z_bot_s2, rot_z=-ang2)
        if rng.random() > 0.50:
            _add_box(bm_hs2, hx2, hy2, z_top_s2 + 1.4, hbw2 * 0.48, 4.2, 2.8, rot_z=-ang2)
    m_hs2 = bpy.data.meshes.new("SancHorizonSilFarM"); bm_hs2.to_mesh(m_hs2); bm_hs2.free()
    o_hs2 = bpy.data.objects.new("SancHorizonSilFar", m_hs2)
    o_hs2.data.materials.append(mat_sanc_sky_far)
    link_obj(o_hs2, col); o_hs2.parent = root

    # -----------------------------------------------------------------------
    # 4. REAL PHYSICAL 3D LIQUID WATER BASIN & SUBMERGED CAUSTIC BED
    # -----------------------------------------------------------------------
    # Subtle deep underwater obsidian bed tint (delicate ruby-indigo radial depth, ZERO flat opaque pink ring!)
    mat_bed = bpy.data.materials.new("SancWaterBedCausticMat")
    mat_bed.use_nodes = True
    bnt = mat_bed.node_tree; bnt.nodes.clear()
    b_out  = bnt.nodes.new("ShaderNodeOutputMaterial")
    b_bsdf = bnt.nodes.new("ShaderNodeBsdfPrincipled")
    b_bsdf.inputs["Base Color"].default_value = (0.004, 0.010, 0.032, 1.0)
    b_bsdf.inputs["Roughness"].default_value = 0.72
    b_tc   = bnt.nodes.new("ShaderNodeTexCoord")
    b_sub  = bnt.nodes.new("ShaderNodeVectorMath"); b_sub.operation = 'SUBTRACT'; b_sub.inputs[1].default_value = (0.5, 0.5, 0.0)
    b_len  = bnt.nodes.new("ShaderNodeVectorMath"); b_len.operation = 'LENGTH'
    b_rmp  = bnt.nodes.new("ShaderNodeValToRGB")
    b_rmp.color_ramp.interpolation = 'EASE'
    b_rmp.color_ramp.elements[0].position = 0.00; b_rmp.color_ramp.elements[0].color = (0.42, 0.025, 0.14, 1.0)
    be1 = b_rmp.color_ramp.elements.new(0.22);    be1.color = (0.14, 0.022, 0.12, 1.0)
    be2 = b_rmp.color_ramp.elements.new(0.46);    be2.color = (0.016, 0.045, 0.14, 1.0)
    b_rmp.color_ramp.elements[-1].position = 0.72; b_rmp.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
    b_em_v = bnt.nodes.new("ShaderNodeValue"); b_em_v.outputs[0].default_value = 0.16
    bnt.links.new(b_tc.outputs["UV"], b_sub.inputs[0])
    bnt.links.new(b_sub.outputs["Vector"], b_len.inputs[0])
    bnt.links.new(b_len.outputs["Value"], b_rmp.inputs["Fac"])
    bnt.links.new(b_rmp.outputs["Color"], b_bsdf.inputs["Emission Color"])
    bnt.links.new(b_em_v.outputs[0], b_bsdf.inputs["Emission Strength"])
    bnt.links.new(b_bsdf.outputs["BSDF"], b_out.inputs["Surface"])

    bm_bd = bmesh.new()
    bmesh.ops.create_circle(bm_bd, cap_ends=True, radius=7.42, segments=96)
    uv_bd = bm_bd.loops.layers.uv.new("UVMap")
    for f in bm_bd.faces:
        for lp in f.loops:
            lp[uv_bd].uv = ((lp.vert.co.x / 7.42) * 0.5 + 0.5, (lp.vert.co.y / 7.42) * 0.5 + 0.5)
    m_bd = bpy.data.meshes.new("SancWaterBedM"); bm_bd.to_mesh(m_bd); bm_bd.free()
    o_bd = bpy.data.objects.new("SancWaterBed", m_bd)
    o_bd.location = (0.0, cy_sanc, -2.196)
    o_bd.data.materials.append(mat_bed)
    link_obj(o_bd, col); o_bd.parent = root

    # REAL Physical Cycles Refractive Liquid Water Surface (IOR 1.333, animated 3D concentric wave vertices!)
    mat_water = bpy.data.materials.new("SancRealLiquidWater")
    mat_water.use_nodes = True
    wnt = mat_water.node_tree; wnt.nodes.clear()
    w_out  = wnt.nodes.new("ShaderNodeOutputMaterial")
    w_bsdf = wnt.nodes.new("ShaderNodeBsdfPrincipled")
    w_bsdf.inputs["Base Color"].default_value = (0.04, 0.14, 0.38, 1.0)
    w_bsdf.inputs["Metallic"].default_value = 0.0
    w_bsdf.inputs["Roughness"].default_value = 0.014
    w_bsdf.inputs["IOR"].default_value = 1.333
    w_bsdf.inputs["Transmission Weight"].default_value = 0.86
    w_bsdf.inputs["Coat Weight"].default_value = 0.92
    w_bsdf.inputs["Coat Roughness"].default_value = 0.010
    w_bsdf.inputs["Specular IOR Level"].default_value = 0.58
    wnt.links.new(w_bsdf.outputs["BSDF"], w_out.inputs["Surface"])

    m_wt, wt_polar = _build_polar_water_mesh("SancRealWaterM", radius=7.42, n_ang=96, n_rad=56)
    o_wt = bpy.data.objects.new("SancWaterBasin", m_wt)
    o_wt.location = (0.0, cy_sanc, -2.14)  # elevated 6cm above obsidian curb base so 3D waves sit inside basin!
    o_wt.data.materials.append(mat_water)
    o_wt.visible_shadow = False  # let caustic rays pass cleanly onto submerged bed
    link_obj(o_wt, col); o_wt.parent = root

    # Beveled obsidian stone basin curb ring (R=7.44..7.90m, Z=-2.20..-2.01m -> cradles the water pool cleanly!)
    mat_curb = make_pbr_mat("SancBasinStoneCurb", (0.018, 0.028, 0.064, 1.0), metallic=0.32, roughness=0.34, coat=0.15)
    bm_wr = bmesh.new()
    n_seg_r = 96
    r_in, r_out = 7.44, 7.90
    z0_c, z1_c = -2.20, -2.01
    v_in_b, v_in_t, v_out_t, v_out_b = [], [], [], []
    for i in range(n_seg_r):
        ang = (i / n_seg_r) * 2.0 * math.pi
        ca, sa = math.cos(ang), math.sin(ang)
        v_in_b.append(bm_wr.verts.new((r_in * ca, cy_sanc + r_in * sa, z0_c)))
        v_in_t.append(bm_wr.verts.new((r_in * ca, cy_sanc + r_in * sa, z1_c)))
        v_out_t.append(bm_wr.verts.new((r_out * ca, cy_sanc + r_out * sa, z1_c)))
        v_out_b.append(bm_wr.verts.new((r_out * ca, cy_sanc + r_out * sa, z0_c)))
    for i in range(n_seg_r):
        j = (i + 1) % n_seg_r
        bm_wr.faces.new((v_in_t[i], v_out_t[i], v_out_t[j], v_in_t[j]))
        bm_wr.faces.new((v_out_b[i], v_out_b[j], v_out_t[j], v_out_t[i]))
        bm_wr.faces.new((v_in_b[j], v_in_b[i], v_in_t[i], v_in_t[j]))
    bmesh.ops.recalc_face_normals(bm_wr, faces=bm_wr.faces)
    m_wr = bpy.data.meshes.new("SancBasinRimM"); bm_wr.to_mesh(m_wr); bm_wr.free(); set_smooth(m_wr)
    o_wr = bpy.data.objects.new("SancBasinRim", m_wr)
    o_wr.data.materials.append(mat_curb)
    es_wr = o_wr.modifiers.new("CrispCurb", 'EDGE_SPLIT')
    es_wr.split_angle = math.radians(35.0); es_wr.use_edge_angle = True
    link_obj(o_wr, col); o_wr.parent = root

    # -----------------------------------------------------------------------
    # 5. REAL 3D FLUID IMPACT SYSTEM: ORGANIC LIQUID DROPLET + CORONET SPLASH CROWN
    #    + 16 BALLISTIC SATELLITE DROPLETS + WORTHINGTON REBOUND JET (ZERO KETUPAT!)
    # -----------------------------------------------------------------------
    mat_ruby_liq = _make_real_ruby_liquid_mat("RealRubyLiquidMat")

    fluid_root = bpy.data.objects.new("SanctuaryFluid_Root", None)
    fluid_root.location = (0.0, cy_sanc, -2.14)  # local Z=0 is exact water surface plane!
    link_obj(fluid_root, col); fluid_root.parent = root

    # A. Organic Wobbling Falling Liquid Sphere (with Beer-Lambert ruby absorption, ZERO pointy cone!)
    m_drop, drop_dirs = _build_organic_sphere_mesh("HeroLiquidDropM", n_u=44, n_v=28)
    o_drop = bpy.data.objects.new("HeroLiquidDrop", m_drop)
    o_drop.data.materials.append(mat_ruby_liq)
    o_drop.visible_shadow = False
    link_obj(o_drop, col); o_drop.parent = fluid_root

    # 3 tiny organic wake micro-beads trailing behind the falling liquid sphere
    wake_drops = []
    for wi in range(3):
        bm_w = bmesh.new(); bmesh.ops.create_icosphere(bm_w, subdivisions=3, radius=1.0)
        mw = bpy.data.meshes.new(f"FluidWakeDropM_{wi}"); bm_w.to_mesh(mw); bm_w.free(); set_smooth(mw)
        ow = bpy.data.objects.new(f"FluidWakeDrop_{wi}", mw)
        ow.data.materials.append(mat_ruby_liq)
        ow.visible_shadow = False
        link_obj(ow, col); ow.parent = fluid_root
        wake_drops.append(ow)

    # B. Smooth Subdivided Surface-Tension Liquid Chalice Splash Crown + 9 Rounded Crest-Tip Beads!
    m_crown, cr_nang, cr_nprof = _build_splash_crown_mesh("FluidSplashCrownM", n_ang=96, n_prof=32)
    o_crown = bpy.data.objects.new("FluidSplashCrown", m_crown)
    o_crown.data.materials.append(mat_ruby_liq)
    o_crown.visible_shadow = False
    sub_cr = o_crown.modifiers.new("SmoothLiquidCrown", 'SUBSURF')
    sub_cr.levels = 2; sub_cr.render_levels = 2
    link_obj(o_crown, col); o_crown.parent = fluid_root

    # 9 Rounded Surface-Tension Liquid Crest-Tip Pearls perched organically right atop the 9 smooth chalice lobes!
    crown_beads = []
    for cbi in range(9):
        bm_cb = bmesh.new(); bmesh.ops.create_icosphere(bm_cb, subdivisions=3, radius=1.0)
        m_cb = bpy.data.meshes.new(f"FluidCrownBeadM_{cbi}"); bm_cb.to_mesh(m_cb); bm_cb.free(); set_smooth(m_cb)
        o_cb = bpy.data.objects.new(f"FluidCrownBead_{cbi}", m_cb)
        o_cb.data.materials.append(mat_ruby_liq)
        o_cb.visible_shadow = False
        link_obj(o_cb, col); o_cb.parent = fluid_root
        crown_beads.append(o_cb)

    # C. 16 Ballistic Parabolic Satellite Liquid Droplets launched from crown tips!
    sat_drops = []
    sat_specs = []
    for si in range(16):
        ang = (si / 16.0) * 2.0 * math.pi + rng.uniform(-0.12, 0.12)
        sat_specs.append({
            "ang": ang,
            "r0": rng.uniform(0.72, 1.15),
            "z0": rng.uniform(0.58, 0.92),
            "vr": rng.uniform(1.05, 2.25),
            "vz": rng.uniform(1.30, 2.45),
            "rad": rng.uniform(0.042, 0.088),
            "t_launch": rng.uniform(0.10, 0.24),
        })
        bm_s = bmesh.new(); bmesh.ops.create_icosphere(bm_s, subdivisions=3, radius=1.0)
        ms = bpy.data.meshes.new(f"FluidSatDropM_{si}"); bm_s.to_mesh(ms); bm_s.free(); set_smooth(ms)
        os_d = bpy.data.objects.new(f"FluidSatDrop_{si}", ms)
        os_d.data.materials.append(mat_ruby_liq)
        os_d.visible_shadow = False
        link_obj(os_d, col); os_d.parent = fluid_root
        sat_drops.append(os_d)

    # D. Rising Worthington Rebound Liquid Column (Subsurf 2 silky dome!) + 2 Pinched Rising Liquid Pearls!
    m_jet, jet_nang, jet_nh = _build_worthington_jet_mesh("FluidWorthingtonJetM", n_ang=48, n_h=28)
    o_jet = bpy.data.objects.new("FluidWorthingtonJet", m_jet)
    o_jet.data.materials.append(mat_ruby_liq)
    o_jet.visible_shadow = False
    sub_jt = o_jet.modifiers.new("SmoothWorthingtonJet", 'SUBSURF')
    sub_jt.levels = 2; sub_jt.render_levels = 2
    link_obj(o_jet, col); o_jet.parent = fluid_root

    pinch_drops = []
    for pi in range(2):
        bm_p = bmesh.new(); bmesh.ops.create_icosphere(bm_p, subdivisions=3, radius=1.0)
        mp = bpy.data.meshes.new(f"FluidPinchPearlM_{pi}"); bm_p.to_mesh(mp); bm_p.free(); set_smooth(mp)
        op = bpy.data.objects.new(f"FluidPinchPearl_{pi}", mp)
        op.data.materials.append(mat_ruby_liq)
        op.visible_shadow = False
        link_obj(op, col); op.parent = fluid_root
        pinch_drops.append(op)

    # E. Physically Calibrated Fluid Lights (ZERO visible_glossy giant water slabs & ZERO white bulb inside jet!)
    # 1. Pure transmission/diffuse ruby glow placed cleanly OUTSIDE/BELOW center (visible_glossy=False -> NEVER renders white orb inside jet!)
    ld_caust = bpy.data.lights.new("FluidCausticPointL", type='POINT')
    ld_caust.energy = 180.0; ld_caust.color = (1.0, 0.08, 0.30); ld_caust.shadow_soft_size = 0.65
    lo_caust = bpy.data.objects.new("FluidCausticPointL", ld_caust)
    lo_caust.location = (0.0, 0.0, -0.18)
    lo_caust.visible_glossy = False; lo_caust.visible_camera = False; lo_caust.visible_transmission = False
    link_obj(lo_caust, col); lo_caust.parent = fluid_root

    # 2. Broad soft rim illumination for volume scatter inside ruby liquid (visible_glossy=False -> ZERO white water corner blobs!)
    ld_spec = bpy.data.lights.new("FluidSpecularRimL", type='AREA')
    ld_spec.shape = 'DISK'; ld_spec.size = 5.0
    ld_spec.energy = 680.0; ld_spec.color = (0.72, 0.88, 1.0)
    lo_spec = bpy.data.objects.new("FluidSpecularRimL", ld_spec)
    lo_spec.location = (-4.5, 6.2, 4.4)
    lo_spec.rotation_euler = Vector((4.5, -6.2, -4.4)).normalized().to_track_quat('-Z', 'Y').to_euler()
    lo_spec.visible_glossy = False; lo_spec.visible_camera = False; lo_spec.visible_transmission = False
    link_obj(lo_spec, col); lo_spec.parent = fluid_root

    # 3. Warm rose backlight illuminating translucent ruby liquid volume (visible_glossy=False -> ZERO pink disc softbox on sphere!)
    ld_rim2 = bpy.data.lights.new("FluidRoseRimL", type='AREA')
    ld_rim2.shape = 'DISK'; ld_rim2.size = 4.6
    ld_rim2.energy = 620.0; ld_rim2.color = (1.0, 0.18, 0.48)
    lo_rim2 = bpy.data.objects.new("FluidRoseRimL", ld_rim2)
    lo_rim2.location = (5.4, -4.4, 3.6)
    lo_rim2.rotation_euler = Vector((-5.4, 4.4, -3.6)).normalized().to_track_quat('-Z', 'Y').to_euler()
    lo_rim2.visible_glossy = False; lo_rim2.visible_camera = False; lo_rim2.visible_transmission = False
    link_obj(lo_rim2, col); lo_rim2.parent = fluid_root

    # 4. Tiny HIGH pinpoint jewel specular accent lights (Z=+9.8m, small 0.35m -> crisp subtle liquid sparkles, NEVER flat slabs!)
    for gi, (gx, gy, gz, gcol, gen) in enumerate((
        (-7.5, 10.0, 10.5, (0.78, 0.90, 1.0), 420.0),
        ( 8.5, -8.5,  9.8, (1.00, 0.36, 0.66), 360.0),
    )):
        lg = bpy.data.lights.new(f"FluidJewelGlint_{gi}", type='AREA')
        lg.shape = 'DISK'; lg.size = 0.38
        lg.energy = gen; lg.color = gcol
        og = bpy.data.objects.new(f"FluidJewelGlint_{gi}", lg)
        og.location = (gx, gy, gz)
        og.rotation_euler = Vector((-gx, -gy, -gz)).normalized().to_track_quat('-Z', 'Y').to_euler()
        og.visible_glossy = True; og.visible_camera = False; og.visible_transmission = False
        link_obj(og, col); og.parent = fluid_root

    return {
        "root": root,
        "fluid_root": fluid_root,
        "water_obj": o_wt,
        "water_polar": wt_polar,
        "bed_emit_val": b_em_v,
        "drop_obj": o_drop,
        "drop_dirs": drop_dirs,
        "wake_drops": wake_drops,
        "crown_obj": o_crown,
        "crown_dims": (cr_nang, cr_nprof),
        "crown_beads": crown_beads,
        "sat_drops": sat_drops,
        "sat_specs": sat_specs,
        "jet_obj": o_jet,
        "jet_dims": (jet_nang, jet_nh),
        "pinch_drops": pinch_drops,
        "caustic_light": ld_caust,
        "caustic_obj": lo_caust,
        "spec_light": ld_spec,
        "rim2_light": ld_rim2,
        "vault_cove_bsdfs": [mz.node_tree.nodes["Principled BSDF"] for mz in mat_crim_zones],
        "vault_spots": vault_spots,
        "sanc_mote_objs": sanc_mote_objs,
    }


def update_sanctuary_fluid(finfo, t, t_impact=39.20):
    """
    Deterministic per-frame 3D fluid physics evaluator for Sanctuary Water Basin & Ruby Liquid Splash!
    Timeline:
      t < 37.45        : Gentle ambient capillary ripples on water pool; droplet not yet entered.
      37.45 .. 38.85   : Organic wobbling liquid ruby sphere descends gracefully and hovers at Z_local = +3.35m
                         (world Z = +1.21m), wobbling via real Rayleigh surface-tension harmonics!
      38.85 .. 39.20   : Accelerating gravity plunge + aerodynamic elongation + 3 trailing wake droplets.
      39.20 .. 39.25   : Clean squash merge into impact crater (ZERO half-submerged ketupat clipping!).
      39.22 .. 39.96   : Solid double-walled 11-coronet sculpted liquid Splash Crown flares & rises (peak 39.54s)
                         launching 16 ballistic parabolic satellite liquid droplets across the air!
      39.56 .. 40.20   : Rising central Worthington rebound liquid jet pinches off 2 floating ruby pearls
                         while real 3D physical concentric gravity-capillary waves radiate across the 15m pool!
    """
    o_wt = finfo["water_obj"]
    wt_polar = finfo["water_polar"]
    o_drop = finfo["drop_obj"]
    drop_dirs = finfo["drop_dirs"]
    wake_drops = finfo["wake_drops"]
    o_crown = finfo["crown_obj"]
    cr_nang, cr_nprof = finfo["crown_dims"]
    crown_beads = finfo["crown_beads"]
    sat_drops = finfo["sat_drops"]
    sat_specs = finfo["sat_specs"]
    o_jet = finfo["jet_obj"]
    jet_nang, jet_nh = finfo["jet_dims"]
    pinch_drops = finfo["pinch_drops"]
    ld_caust = finfo["caustic_light"]
    lo_caust = finfo["caustic_obj"]
    bed_em = finfo["bed_emit_val"]

    dt = t - t_impact  # negative before impact, 0.0..1.00 after impact!

    # 1. REAL 3D PHYSICAL WATER SURFACE WAVE DISPLACEMENT
    me_wt = o_wt.data
    verts_wt = me_wt.vertices
    if dt <= 0.0:
        # Subtle organic breeze capillary ripples across pool before impact
        for idx, (r, ang) in enumerate(wt_polar):
            edge_fade = clamp01((7.40 - r) / 0.85)
            z = 0.008 * edge_fade * (
                math.sin(2.1 * r - 2.6 * t + 0.4 * math.sin(2.0 * ang))
                + 0.45 * math.cos(3.7 * r + 1.8 * t - ang)
            )
            verts_wt[idx].co.z = max(-0.046, z)
    else:
        r_front = 0.28 + 5.20 * (dt ** 0.88)
        cav_amp = -0.34 * math.sin(math.pi * clamp01(dt / 0.42)) * (1.0 - clamp01((dt - 0.36) / 0.16))
        swell_amp = 0.16 * math.sin(math.pi * clamp01((dt - 0.36) / 0.56))
        wave_env = clamp01(dt / 0.08) * lerp(1.0, 0.62, clamp01(dt / 1.10))
        for idx, (r, ang) in enumerate(wt_polar):
            edge_fade = clamp01((7.40 - r) / 0.65)
            # Central impact cavity -> Worthington base swell
            z_cav = (cav_amp + swell_amp) * math.exp(-((r / 0.68) ** 2))
            # Physical damped concentric gravity-capillary wave train
            front_win = 1.0 - smootherstep((r - r_front) / 0.65)
            back_win = smootherstep((r - 0.18) / 0.42)
            # Organic slight azimuthal variation so waves feel genuinely fluid, not sterile CAD rings!
            phase_jit = 0.20 * math.sin(5.0 * ang + 0.8) + 0.12 * math.cos(8.0 * ang - 1.1)
            k_wave = (
                0.155 * math.sin(6.4 * r - 17.5 * dt + phase_jit)
                + 0.052 * math.sin(11.8 * r - 27.0 * dt - 0.6 * phase_jit)
                + 0.022 * math.cos(17.5 * r - 35.0 * dt)
            )
            z_rip = wave_env * front_win * back_win * math.exp(-0.34 * r) * k_wave
            # Ambient micro-shimmer outside wavefront
            z_amb = 0.007 * math.sin(2.2 * r - 2.6 * t + ang)
            verts_wt[idx].co.z = max(-0.046, edge_fade * (z_cav + z_rip + z_amb))
    me_wt.update()

    # 2. ORGANIC WOBBLING FALLING RUBY LIQUID SPHERE (ZERO CONE, ZERO KETUPAT!)
    if t < 37.45 or t >= 39.24:
        o_drop.hide_render = True; o_drop.hide_viewport = True
        for ow in wake_drops:
            ow.hide_render = True; ow.hide_viewport = True
    else:
        o_drop.hide_render = False; o_drop.hide_viewport = False
        if t < 38.20:
            u_arr = ease_out_expo(clamp01((t - 37.45) / 0.75))
            z_loc = lerp(11.50, 3.45, u_arr)
            stretch_z = lerp(1.24, 1.02, u_arr)
            rad_base = 0.44
        elif t < 38.88:
            z_loc = 3.45 + 0.11 * math.sin((t - 38.20) * 2.8)
            stretch_z = 1.0 + 0.08 * math.sin((t - 38.20) * 5.2)
            rad_base = 0.44
        elif t < 39.20:
            u_fall = clamp01((t - 38.88) / 0.32)
            z_loc = lerp(3.45, 0.36, u_fall * u_fall)
            # Aerodynamic teardrop-less smooth prolate stretch as liquid accelerates!
            stretch_z = lerp(1.02, 1.42, smootherstep(u_fall))
            rad_base = 0.44
        else:
            # 39.20..39.24: Rapid liquid flatten into cavity!
            u_sq = clamp01((t - 39.20) / 0.04)
            z_loc = lerp(0.36, 0.04, u_sq)
            stretch_z = lerp(1.42, 0.32, u_sq)
            rad_base = lerp(0.44, 0.62, u_sq)

        o_drop.location = (0.0, 0.0, z_loc)
        # Deform sphere smoothly via physical Rayleigh surface-tension spherical harmonics (Y_20 + Y_32)!
        me_d = o_drop.data
        inv_xy = 1.0 / math.sqrt(max(0.25, stretch_z))
        wob_t = t * 5.6
        for idx, d0 in enumerate(drop_dirs):
            nx, ny, nz = d0.x, d0.y, d0.z
            ang = math.atan2(ny, nx)
            # Organic fluid wobble harmonics (smooth liquid surface tension - zero sharp points!)
            y20 = 0.055 * (3.0 * nz * nz - 1.0) * math.sin(wob_t)
            y32 = 0.032 * (1.0 - nz * nz) * nz * math.cos(2.0 * ang + wob_t * 0.78)
            y33 = 0.024 * ((1.0 - nz * nz) ** 1.5) * math.sin(3.0 * ang - wob_t * 0.64)
            rr = rad_base * (1.0 + y20 + y32 + y33)
            # Keep impact squash strictly above SancWaterBed (world Z=-2.196 -> fluid local Z=-0.056)
            dz_v = max(-0.042 - z_loc, nz * rr * stretch_z)
            me_d.vertices[idx].co = Vector((nx * rr * inv_xy, ny * rr * inv_xy, dz_v))
        me_d.update()

        # 3 Organic wake micro-droplets trailing behind during descent
        show_wake = (38.25 <= t < 39.22)
        for wi, ow in enumerate(wake_drops):
            ow.hide_render = not show_wake; ow.hide_viewport = not show_wake
            if show_wake:
                w_off = (wi + 1) * 0.42
                ang_w = wi * 2.15 + t * 1.4
                r_w = 0.10 + 0.06 * wi
                sc_w = 0.085 - 0.018 * wi
                ow.location = (r_w * math.cos(ang_w), r_w * math.sin(ang_w), z_loc + 0.52 + w_off)
                ow.scale = (sc_w, sc_w, sc_w * 1.28)

    # 3. SMOOTH SURFACE-TENSION LIQUID CHALICE SPLASH CROWN + 9 ROUNDED CREST BEADS (39.21 .. 39.96s)
    if 0.01 <= dt <= 0.78:
        o_crown.hide_render = False; o_crown.hide_viewport = False
        u_cr = clamp01((dt - 0.01) / 0.77)
        rise_h = math.sin(math.pi * (u_cr ** 0.78))
        h_crown = max(0.05, 0.96 * rise_h)
        r_base = lerp(0.42, 1.65, u_cr ** 0.72)
        flare_top = lerp(0.16, 0.68, u_cr ** 0.68) * rise_h
        half_thk_wall = lerp(0.068, 0.042, u_cr)
        lip_rad = lerp(0.088, 0.068, u_cr) * (0.45 + 0.55 * rise_h)

        # Build continuous closed smooth 32-point cross-section profile around (outer -> rounded rim lip -> inner -> meniscus base)!
        me_c = o_crown.data
        v_c = me_c.vertices
        for ia in range(cr_nang):
            ang = (ia / cr_nang) * 2.0 * math.pi
            # Smooth organic 9-lobe surface-tension chalice wave (ZERO jagged triangular crystal teeth!)
            lobe = 0.14 * math.sin(9.0 * ang) + 0.05 * math.cos(5.0 * ang - 0.7)
            h_ang = h_crown * (1.0 + lobe)
            r_top_ang = r_base + flare_top + 0.08 * lobe
            ca, sa = math.cos(ang), math.sin(ang)

            for ip in range(cr_nprof):
                # Closed smooth parametric cross-section s in [0..1):
                #  0..11  : Outer wall rising cleanly from water meniscus (z=-0.04) up to lip neck (z=h_ang - lip_rad)
                # 12..19  : Smooth rounded semicircular bulbous liquid lip apex curling gracefully over top!
                # 20..29  : Inner concave bowl curving down to inner base
                # 30..31  : Submerged smooth base seal beneath water surface
                if ip <= 11:
                    u = ip / 11.0
                    z_p = lerp(-0.032, h_ang - lip_rad, u)
                    r_mid = r_base + (r_top_ang - r_base) * (u ** 1.38) + 0.24 * ((1.0 - u) ** 2.8)
                    thk = half_thk_wall * (1.0 + 0.55 * ((1.0 - u) ** 2))
                    r_p = r_mid + thk
                elif ip <= 19:
                    # Smooth bulbous semicircular rounded torus lip!
                    phi = ((ip - 11) / 8.0) * math.pi  # 0 (outer rim) -> pi/2 (rounded apex!) -> pi (inner rim)
                    r_p = r_top_ang + lip_rad * math.cos(phi)
                    z_p = (h_ang - lip_rad) + lip_rad * math.sin(phi) * 1.15
                elif ip <= 29:
                    u = 1.0 - (ip - 19) / 10.0  # 1 at top -> 0 at inner base
                    z_p = lerp(-0.032, h_ang - lip_rad, u)
                    r_mid = r_base + (r_top_ang - r_base) * (u ** 1.38)
                    thk = half_thk_wall * (1.0 + 0.35 * ((1.0 - u) ** 2))
                    r_p = max(0.12, r_mid - thk)
                else:
                    # Smooth bottom submerged U-seal strictly above SancWaterBed (local Z >= -0.044 -> world Z >= -2.184)
                    u_b = (ip - 29) / 3.0
                    r_p = lerp(max(0.12, r_base - half_thk_wall * 1.35), r_base + 0.24 + half_thk_wall * 1.55, u_b)
                    z_p = -0.044
                v_c[ip * cr_nang + ia].co = Vector((r_p * ca, r_p * sa, z_p))
        me_c.update()

        # Position 9 organic glossy beaded crest pearls right atop the 9 smooth chalice peaks (sin(9*ang)=+1)!
        show_cb = (0.08 <= dt <= 0.65)
        for cbi, o_cb in enumerate(crown_beads):
            o_cb.hide_render = not show_cb; o_cb.hide_viewport = not show_cb
            if show_cb:
                ang_pk = (cbi * 2.0 * math.pi + math.pi * 0.5) / 9.0
                lobe_pk = 0.14 + 0.05 * math.cos(5.0 * ang_pk - 0.7)
                h_pk = h_crown * (1.0 + lobe_pk)
                r_pk = r_base + flare_top + 0.08 * lobe_pk
                # Gently lift bead slightly off the crest as splash matures (pinch-off look!)
                u_lift = smootherstep((dt - 0.12) / 0.42)
                rd_b = lerp(0.062, 0.082, math.sin(math.pi * clamp01((dt - 0.08) / 0.57)))
                o_cb.location = ((r_pk + 0.04 * u_lift) * math.cos(ang_pk),
                                 (r_pk + 0.04 * u_lift) * math.sin(ang_pk),
                                 h_pk + 0.05 + 0.14 * u_lift)
                o_cb.scale = (rd_b, rd_b, rd_b * 1.18)
    else:
        o_crown.hide_render = True; o_crown.hide_viewport = True
        for o_cb in crown_beads:
            o_cb.hide_render = True; o_cb.hide_viewport = True

    # 4. 16 BALLISTIC PARABOLIC SATELLITE LIQUID DROPLETS (39.30 .. 40.20s)
    g_grav = 4.6
    for os_d, sp in zip(sat_drops, sat_specs):
        tau = dt - sp["t_launch"]
        if tau <= 0.0:
            os_d.hide_render = True; os_d.hide_viewport = True
            continue
        r_p = sp["r0"] + sp["vr"] * tau
        z_p = sp["z0"] + sp["vz"] * tau - 0.5 * g_grav * tau * tau
        if z_p < 0.02:
            os_d.hide_render = True; os_d.hide_viewport = True
            continue
        os_d.hide_render = False; os_d.hide_viewport = False
        ca, sa = math.cos(sp["ang"]), math.sin(sp["ang"])
        os_d.location = (r_p * ca, r_p * sa, z_p)
        # Elongate subtly along velocity vector (authentic high-speed liquid droplet stretch!)
        vz_now = sp["vz"] - g_grav * tau
        vel_v = Vector((sp["vr"] * ca, sp["vr"] * sa, vz_now))
        if vel_v.length > 0.05:
            os_d.rotation_euler = vel_v.normalized().to_track_quat('Z', 'Y').to_euler()
        rd = sp["rad"]
        elong = clamp01(vel_v.length / 4.5) * 0.42
        os_d.scale = (rd * (1.0 - 0.16 * elong), rd * (1.0 - 0.16 * elong), rd * (1.0 + elong))

    # 5. RISING WORTHINGTON REBOUND LIQUID JET (TRUE SPHERICAL ROUNDED BULB APEX!) + 2 PINCHED LIQUID PEARLS
    dt_jet = dt - 0.34
    if 0.0 <= dt_jet <= 0.72:
        o_jet.hide_render = False; o_jet.hide_viewport = False
        u_j = clamp01(dt_jet / 0.72)
        h_jet = 1.38 * math.sin(math.pi * (u_j ** 0.74))
        bulb_r = 0.215  # Smooth rounded spherical liquid bulb radius at jet apex!
        z_bulb_c = max(bulb_r + 0.10, h_jet - bulb_r)
        me_j = o_jet.data
        v_j = me_j.vertices
        n_stem = jet_nh - 9  # Bottom 19 rings = flared meniscus stem + neck pinch; Top 9 rings = smooth spherical dome!
        for ih in range(jet_nh):
            if ih < n_stem:
                u = ih / float(n_stem)
                z_u = lerp(-0.042, z_bulb_c - 0.05, u)
                r_base_j = 0.54 * ((1.0 - u) ** 2.6) + 0.145
                neck_pinch = 1.0 - 0.36 * math.exp(-(((u - 0.86) / 0.14) ** 2)) * clamp01(u_j * 1.6)
                r_u = max(0.075, r_base_j * neck_pinch)
                sw_f = u
            else:
                # Smooth trigonometric spherical cap bulb (phi from -0.35 rad up to +pi/2 - 0.08 rad -> ZERO pointy diamond!)
                u_cap = (ih - n_stem) / 9.0
                phi = lerp(-0.35, math.pi * 0.46, u_cap)
                r_u = max(0.025, bulb_r * math.cos(phi))
                z_u = z_bulb_c + bulb_r * math.sin(phi)
                sw_f = 1.0
            sw_x = 0.024 * math.sin(sw_f * 3.0 + t * 3.8) * sw_f
            sw_y = 0.020 * math.cos(sw_f * 2.6 - t * 3.2) * sw_f
            for ia in range(jet_nang):
                ang = (ia / jet_nang) * 2.0 * math.pi
                v_j[ih * jet_nang + ia].co = Vector((r_u * math.cos(ang) + sw_x, r_u * math.sin(ang) + sw_y, z_u))
        # Smooth spherical dome apex pole
        v_j[jet_nh * jet_nang].co = Vector((0.024 * math.sin(3.0 + t * 3.8), 0.020 * math.cos(2.6 - t * 3.2), z_bulb_c + bulb_r))
        me_j.update()
    else:
        o_jet.hide_render = True; o_jet.hide_viewport = True

    # 2 Pinched Spherical Ruby Liquid Pearls detaching cleanly above Worthington Jet!
    for pi, op in enumerate(pinch_drops):
        t_pinch = 0.50 + pi * 0.11
        tau_p = dt - t_pinch
        if tau_p <= 0.0:
            op.hide_render = True; op.hide_viewport = True
        else:
            z_pr = (1.36 - pi * 0.24) + (1.65 - pi * 0.35) * tau_p - 0.5 * 3.8 * tau_p * tau_p
            if z_pr < 0.08:
                op.hide_render = True; op.hide_viewport = True
            else:
                op.hide_render = False; op.hide_viewport = False
                rd = 0.155 - pi * 0.042
                wob = 1.0 + 0.10 * math.sin(tau_p * 16.0 + pi)
                op.location = (0.04 * (1 if pi == 0 else -1), 0.03 * pi, z_pr)
                op.scale = (rd / math.sqrt(wob), rd / math.sqrt(wob), rd * wob)

    # 6. Dynamic Ruby Caustic & Volume Illumination (ALWAYS below water surface, visible_glossy=False -> ZERO white lightbulb!)
    if t < 37.45:
        ld_caust.energy = 32.0
        lo_caust.location = (0.0, 0.0, -0.18)
        bed_em.outputs[0].default_value = 0.10
    elif dt < 0.0:
        u_app = clamp01((t - 37.45) / 1.75)
        ld_caust.energy = lerp(45.0, 190.0, u_app)
        lo_caust.location = (0.0, 0.0, -0.18)
        bed_em.outputs[0].default_value = lerp(0.12, 0.24, u_app)
    else:
        pulse = 1.0 + 0.45 * math.exp(-dt * 2.2)
        ld_caust.energy = 210.0 * pulse
        lo_caust.location = (0.0, 0.0, -0.16)
        bed_em.outputs[0].default_value = lerp(0.32, 0.16, smootherstep(dt / 0.95))
