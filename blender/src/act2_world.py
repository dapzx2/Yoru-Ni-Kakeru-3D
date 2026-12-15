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
    add_reflection_plane,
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


def clamp_billboard_struts_radial(bb_entry, cx, cy, r_limit=28.72):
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


def build_calendar_rotunda(col, cc0_dir, tex_assets_dir, cy_center=165.0, radius=29.0):
    """
    ACT II ZONE 4 (Centered at (0, 165, 0), Radius 29.0m = 58m Diameter -> North Portal flush at Y=194m!):
    Widened 360-degree Circular Calendar Rotunda pushing outer LED billboards onto distant perimeter walls
    so foreground 3D lyrics stay tack-sharp while distant LED screens melt softly into shallow-DoF bokeh!
    """
    root = bpy.data.objects.new("Zone4_CalendarRotunda_Root", None)
    link_obj(root, col)
    tex_dir = os.path.join(cc0_dir, "textures")

    # 1. Expansive Sleek Mirror-Satin Cold Blue-Violet Obsidian Floor across ENTIRE Act II (X=-120..+120, Y=130..390)
    mat_floor = make_cc0_pbr_mat(
        "Act2ObsidianFloor", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.24, 0.24, 0.24), tint=(0.022, 0.032, 0.115, 1.0), tint_fac=0.90,
        rough_mult=0.14, rough_add=0.035, normal_str=0.10, coat=0.92, coat_rough=0.06,
        val_boost=1.68
    )
    _af_bs = mat_floor.node_tree.nodes["Principled BSDF"]
    _af_bs.inputs["Metallic"].default_value = 0.28
    _af_bs.inputs["Specular IOR Level"].default_value = 0.72
    _af_bs.inputs["Emission Color"].default_value = (0.012, 0.022, 0.088, 1.0)
    _af_bs.inputs["Emission Strength"].default_value = 0.08  # Subtle midnight stone base so Frame 20 center floor never crushes to pitch-black void!
    bm_fl = bmesh.new()
    bmesh.ops.create_grid(bm_fl, x_segments=1, y_segments=1, size=0.5)
    m_fl = bpy.data.meshes.new("Act2FloorM"); bm_fl.to_mesh(m_fl); bm_fl.free()
    o_fl = bpy.data.objects.new("Act2ContinuousFloor", m_fl)
    o_fl.location = (0.0, 260.0, -2.20)
    o_fl.scale = (240.0, 260.0, 1.0)
    o_fl.data.materials.append(mat_floor)
    link_obj(o_fl, col); o_fl.parent = root
    add_reflection_plane("RotundaFloorReflPlane", col, (0.0, cy_center, -2.20), 62.0, 62.0, parent=root, influence_dist=4.5)

    # Architectural Radial Compass/Clock Floor Inlay Seams inside Widened Rotunda (clean open center -> ZERO spokes/rings touching "ikutsu mo atte" on Frame 20!)
    mat_seam = make_pbr_mat("Act2FloorInlaySeam", (0.08, 0.11, 0.26, 1.0), metallic=0.68, roughness=0.38, coat=0.12)
    mat_floor_glow_b = make_pbr_mat("RotFloorGlowBlue", (0.34, 0.42, 1.0, 1.0), 0.0, 0.2, 0.0, emission=(0.30, 0.38, 0.96, 1.0), emission_str=0.65)
    mat_floor_glow_r = make_pbr_mat("RotFloorGlowRose", (0.82, 0.18, 0.56, 1.0), 0.0, 0.2, 0.0, emission=(0.76, 0.14, 0.52, 1.0), emission_str=0.65)

    bm_fs, bm_fgb, bm_fgr = bmesh.new(), bmesh.new(), bmesh.new()
    for r_ring, w_ring, bmx_t in (
        (19.6, 0.150, bm_fs),
        (25.5, 0.165, bm_fs),
        (19.80, 0.115, bm_fgb),
        (24.20, 0.105, bm_fgr),
    ):
        n_seg = 72
        for si in range(n_seg):
            a0 = (si / n_seg) * 2.0 * math.pi
            a1 = ((si + 1) / n_seg) * 2.0 * math.pi
            am = 0.5 * (a0 + a1)
            seg_l = 2.0 * r_ring * math.sin(math.pi / n_seg) + 0.02
            _add_box(bmx_t, r_ring * math.sin(am), cy_center + r_ring * math.cos(am), -2.194,
                     seg_l, w_ring, 0.012, rot_z=-am)
    # Keep subtle structural floor seams STRICTLY on outer perimeter (R = 20..27m) -> ZERO radial spokes behind "ikutsu mo atte" on Frame 20!
    for si in range(16):
        ang = ((si + 0.5) / 16.0) * 2.0 * math.pi
        rm = 23.4
        _add_box(bm_fs, rm * math.sin(ang), cy_center + rm * math.cos(ang), -2.194,
                 0.105, 6.8, 0.012, rot_z=-ang)
    # Linear Kanji Vault floor inlay lines (Y = 194..256)
    for sx in (-10.5, -5.25, 0.0, 5.25, 10.5):
        _add_box(bm_fs, sx, 224.0, -2.194, 0.055, 62.0, 0.010)
    for y_ln in range(198, 256, 7):
        _add_box(bm_fs, 0.0, float(y_ln), -2.194, 27.0, 0.055, 0.010)

    # 2. Rotunda Architectural Materials (Cold Blue-Violet Night; dimmed distant glass monoliths = 0.22!)
    mat_wall = make_cc0_pbr_mat(
        "CalHallConcrete", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.28, 0.28, 0.28), tint=(0.026, 0.036, 0.135, 1.0), tint_fac=0.90,
        rough_mult=0.72, rough_add=0.14, normal_str=0.85, coat=0.08, val_boost=1.58
    )
    mat_rib = make_pbr_mat("CalHallDarkRib", (0.018, 0.022, 0.058, 1.0), metallic=0.78, roughness=0.34, coat=0.14)
    mat_niche_glow = make_pbr_mat("CalNicheCobaltTrim", (0.20, 0.28, 0.78, 1.0), 0.0, 0.3, 0.0, emission=(0.18, 0.26, 0.74, 1.0), emission_str=0.85)
    mat_cove_b = make_pbr_mat("CalCoveBlue", (0.34, 0.44, 1.0, 1.0), 0.0, 0.2, 0.0, emission=(0.30, 0.40, 0.96, 1.0), emission_str=1.9)
    mat_cove_r = make_pbr_mat("CalCoveRose", (0.82, 0.18, 0.56, 1.0), 0.0, 0.2, 0.0, emission=(0.78, 0.16, 0.52, 1.0), emission_str=1.8)

    cal_tex_p = os.path.join(tex_assets_dir, "mv_calendar_hall_4k.png")
    mat_cal_panel, _, _, _ = make_oled_glass_mat(
        "CalHallGlassMonolith", image_path=cal_tex_p, emission_strength=0.22,
        glass_rough=0.18, coat_wt=0.32, spec_lvl=0.24, vignette=0.18
    )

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
        hw = bay_chord * 0.5 - 0.30
        p_in = Vector((0.0, cy_center, 0.0)) + rad_v * (radius - 0.06)
        pL = p_in - tan_v * hw
        pR = p_in + tan_v * hw

        # Upper tier calendar monolith (Z = 6.96..16.20) always present
        c_up = [
            (pL.x, pL.y, 6.96), (pR.x, pR.y, 6.96),
            (pR.x, pR.y, 16.20), (pL.x, pL.y, 16.20),
        ]
        _add_uv_panel(bm_pan, uv_pan, c_up)

        # Lower tier (Z = -1.92..6.64): either Calendar Glass Monolith OR Louvered MV Media Niche!
        if bi not in mv_recess_bays:
            c_lo = [
                (pL.x, pL.y, -1.92), (pR.x, pR.y, -1.92),
                (pR.x, pR.y,  6.64), (pL.x, pL.y,  6.64),
            ]
            _add_uv_panel(bm_pan, uv_pan, c_lo)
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
        # Radial roof truss spoke connecting pier top to oculus ring
        rm_sp = 0.5 * (r_oculus + radius)
        len_sp = radius - r_oculus
        _add_box(bm_rib, rm_sp * math.sin(a0), cy_center + rm_sp * math.cos(a0), 16.65,
                 0.36, len_sp, 0.46, rot_z=-a0)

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

    # 4. Calibrated Architectural Downward Accent Spots (visible_glossy=True so sleek obsidian floor catches lush specular pools with RT=OFF!)
    for idx_s in range(6):
        ang = math.radians(idx_s * 60.0 + 20.0)
        ld = bpy.data.lights.new(f"RotundaSpot_{idx_s}", type='SPOT')
        ld.energy = 380.0 if (idx_s % 2 == 0) else 320.0
        ld.spot_size = math.radians(88.0)
        ld.spot_blend = 0.70
        ld.use_shadow = False
        ld.color = (0.42, 0.52, 1.0) if (idx_s % 2 == 0) else (0.86, 0.24, 0.88)
        lo = bpy.data.objects.new(f"RotundaSpot_{idx_s}", ld)
        lo.location = (14.5 * math.sin(ang), cy_center + 14.5 * math.cos(ang), 12.2)
        lo.rotation_euler = (math.radians(6.0), 0.0, -ang)
        lo.visible_camera = False; lo.visible_glossy = True
        link_obj(lo, col); lo.parent = root

    # Dedicated Architectural Perimeter Cove Glossy Strip Lights (gives crisp pink/cobalt specular bands across Rotunda & Corridor floor with RT=OFF and ZERO center blob on Frame 20!)
    rot_gloss_specs = [
        ("RotArchGlossPinkL", (-7.6, 192.0, 4.2), (math.radians(78.0), 0.0, 0.0), 1.4, 9.5, 420.0, (1.00, 0.16, 0.54)),
        ("RotArchGlossPinkR", ( 7.6, 192.0, 4.2), (math.radians(78.0), 0.0, 0.0), 1.4, 9.5, 420.0, (1.00, 0.16, 0.54)),
        ("RotArchGlossTop",   ( 0.0, 192.5, 11.4),(math.radians(28.0), 0.0, 0.0), 16.0, 1.6, 360.0, (0.96, 0.20, 0.58)),
    ]
    for gi in range(8):
        ang_g = math.radians(gi * 45.0 + 22.5)
        gx = 20.5 * math.sin(ang_g)
        gy = cy_center + 20.5 * math.cos(ang_g)
        gcol = (0.96, 0.18, 0.56) if (gi % 2 == 1) else (0.32, 0.48, 1.00)
        rot_gloss_specs.append((f"RotCoveGloss_{gi}", (gx, gy, 3.6), (math.radians(56.0), 0.0, -ang_g), 9.0, 2.2, 340.0, gcol))
    for r_nm, r_loc, r_rot, r_sx, r_sy, r_en, r_col in rot_gloss_specs:
        l_rg = bpy.data.lights.new(r_nm, type='AREA')
        l_rg.shape = 'RECTANGLE'; l_rg.size = r_sx; l_rg.size_y = r_sy
        l_rg.energy = r_en; l_rg.color = r_col; l_rg.use_shadow = False
        o_rg = bpy.data.objects.new(r_nm, l_rg)
        o_rg.location = r_loc; o_rg.rotation_euler = r_rot
        o_rg.visible_camera = False; o_rg.visible_diffuse = False; o_rg.visible_glossy = True
        link_obj(o_rg, col); o_rg.parent = root

    # Warm crimson guide light washing the NW Rotunda corridor & pillars directly (visible_glossy=False -> ZERO giant blurry hot-pink rectangular blob on Frame 20 floor!)
    ld_pguide = bpy.data.lights.new("RotundaCrimsonCorridorGuideL", type='AREA')
    ld_pguide.shape = 'RECTANGLE'; ld_pguide.size = 8.5; ld_pguide.size_y = 6.0
    ld_pguide.energy = 420.0; ld_pguide.color = (1.00, 0.16, 0.42)
    ld_pguide.use_shadow = False
    lo_pguide = bpy.data.objects.new("RotundaCrimsonCorridorGuideL", ld_pguide)
    lo_pguide.location = (-2.4, cy_center + 14.5, 6.2)
    lo_pguide.rotation_euler = (math.radians(42.0), 0.0, math.radians(-26.0))
    lo_pguide.visible_camera = False; lo_pguide.visible_glossy = False
    link_obj(lo_pguide, col); lo_pguide.parent = root

    emissive_mats = [
        (mat_floor_glow_b, 2.2), (mat_floor_glow_r, 2.0),
        (mat_cove_b, 1.9), (mat_cove_r, 1.8), (mat_niche_glow, 0.85),
    ]
    return {
        "root": root, "bay_centers": bay_centers, "cy": cy_center, "radius": radius,
        "emissive_mats": emissive_mats, "crimson_guide_light": ld_pguide,
        "crimson_shift_mats": [mat_floor_glow_b, mat_cove_b, mat_niche_glow],
    }


def _make_real_ruby_liquid_mat(name="RealRubyLiquidMat"):
    """
    EEVEE-Next Clean Liquid Ruby Fresnel Glass Shader (ZERO DITHERED sandpaper static!):
    Uses BLENDED Fresnel transparency + high-gloss liquid specular coat + luminous inner sakura-ruby
    rim highlight so droplets, splash crown & Worthington jet sparkle cleanly at 14-20 samples!
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    nt = mat.node_tree
    nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    bsdf  = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.48, 0.018, 0.11, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.08
    bsdf.inputs["Roughness"].default_value = 0.018
    bsdf.inputs["IOR"].default_value = 1.333
    bsdf.inputs["Transmission Weight"].default_value = 0.0
    bsdf.inputs["Coat Weight"].default_value = 1.0
    bsdf.inputs["Coat Roughness"].default_value = 0.010
    bsdf.inputs["Specular IOR Level"].default_value = 0.78

    lw = nt.nodes.new("ShaderNodeLayerWeight"); lw.inputs["Blend"].default_value = 0.34
    # Deep crimson heart transitioning to vibrant luminous sakura-magenta rim at grazing angles!
    rmp_c = nt.nodes.new("ShaderNodeValToRGB"); rmp_c.color_ramp.interpolation = 'EASE'
    rmp_c.color_ramp.elements[0].position = 0.00; rmp_c.color_ramp.elements[0].color = (0.36, 0.012, 0.09, 1.0)
    re1 = rmp_c.color_ramp.elements.new(0.45);    re1.color = (0.94, 0.06, 0.28, 1.0)
    rmp_c.color_ramp.elements[-1].position = 0.92; rmp_c.color_ramp.elements[-1].color = (1.00, 0.56, 0.76, 1.0)
    nt.links.new(lw.outputs["Facing"], rmp_c.inputs["Fac"])
    nt.links.new(rmp_c.outputs["Color"], bsdf.inputs["Emission Color"])

    em_mr = nt.nodes.new("ShaderNodeMapRange"); em_mr.clamp = True
    em_mr.inputs["From Min"].default_value = 0.0; em_mr.inputs["From Max"].default_value = 1.0
    em_mr.inputs["To Min"].default_value   = 0.32; em_mr.inputs["To Max"].default_value  = 1.45
    nt.links.new(lw.outputs["Facing"], em_mr.inputs["Value"])
    nt.links.new(em_mr.outputs["Result"], bsdf.inputs["Emission Strength"])

    # Smooth Fresnel opacity (translucent ruby glass center 0.68 -> solid mirror rim 0.98!)
    op_mr = nt.nodes.new("ShaderNodeMapRange"); op_mr.clamp = True
    op_mr.inputs["From Min"].default_value = 0.0; op_mr.inputs["From Max"].default_value = 1.0
    op_mr.inputs["To Min"].default_value   = 0.68; op_mr.inputs["To Max"].default_value  = 0.98
    nt.links.new(lw.outputs["Facing"], op_mr.inputs["Value"])

    mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(op_mr.outputs["Result"], mx.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mx.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mx.inputs[2])
    nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])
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
        scale=(0.26, 0.26, 0.26), tint=(0.022, 0.026, 0.092, 1.0), tint_fac=0.90,
        rough_mult=0.70, rough_add=0.14, normal_str=0.88, coat=0.10, val_boost=1.60
    )
    mat_steel = make_pbr_mat("VaultSteel", (0.018, 0.022, 0.058, 1.0), metallic=0.76, roughness=0.34, coat=0.12, coat_rough=0.24)
    mat_pillar_gl = make_pbr_mat("VaultPillarGlass", (0.018, 0.024, 0.088, 1.0), metallic=0.42, roughness=0.26, coat=0.18, coat_rough=0.22, spec=0.38)
    mat_crim_cove = make_pbr_mat("VaultCrimsonCove", (0.86, 0.14, 0.54, 1.0), 0.0, 0.2, 0.0, emission=(0.82, 0.12, 0.50, 1.0), emission_str=1.85)
    mat_ice_trim  = make_pbr_mat("SancIceTrim", (0.42, 0.58, 1.0, 1.0), 0.0, 0.2, 0.0, emission=(0.36, 0.50, 0.96, 1.0), emission_str=1.45)

    kj_tex_p = os.path.join(tex_assets_dir, "mv_kanji_crest_4k.png")
    mat_kj_panel, _, _, _ = make_oled_glass_mat(
        "VaultKanjiWallGlass", image_path=kj_tex_p, emission_strength=0.42,
        glass_rough=0.16, coat_wt=0.34, spec_lvl=0.26, vignette=0.16
    )

    bm_vc, bm_vs, bm_vcr, bm_kj = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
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

            # Tall backlit Kanji Crest recessed walls (2 monumental tiers)
            y0_k = ya + 0.65
            y1_k = yb - 0.65
            xk = side * 13.88
            for z0_k, z1_k in ((-1.92, 6.20), (6.58, 14.80)):
                if side < 0:
                    ck = [(xk, y0_k, z0_k), (xk, y1_k, z0_k), (xk, y1_k, z1_k), (xk, y0_k, z1_k)]
                else:
                    ck = [(xk, y1_k, z0_k), (xk, y0_k, z0_k), (xk, y0_k, z1_k), (xk, y1_k, z1_k)]
                _add_uv_panel(bm_kj, uv_kj, ck)
            _add_box(bm_vs,  side * 13.75, ym, 6.39, 0.34, vlen - 1.0, 0.26)
            _add_box(bm_vcr, side * 13.52, ym, -2.14, 0.09, vlen - 1.1, 0.10)
        _add_box(bm_vc, side * 13.15, y_vault_end, 7.20, 1.00, 1.15, 19.00)
        _add_box(bm_vs, side * 13.15, 222.0, 16.20, 0.72, 52.0, 0.48)
    for yb_sky in (202.0, 213.0, 224.0, 235.0, 246.0):
        _add_box(bm_vs, 0.0, yb_sky, 16.20, 27.60, 0.42, 0.48)

    for nm, bmx, mt in [
        ("VaultConcrete",       bm_vc,  mat_conc),
        ("VaultSteel",          bm_vs,  mat_steel),
        ("VaultCrimsonCove",    bm_vcr, mat_crim_cove),
        ("VaultKanjiMonoliths", bm_kj,  mat_kj_panel),
    ]:
        bmesh.ops.recalc_face_normals(bmx, faces=bmx.faces)
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free()
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        link_obj(o, col); o.parent = root

    for idx_v, vy in enumerate((205.0, 220.0, 236.0)):
        ld = bpy.data.lights.new(f"VaultCrimsonSpot_{idx_v}", type='SPOT')
        ld.energy = 420.0; ld.spot_size = math.radians(96.0); ld.spot_blend = 0.74
        ld.use_shadow = False
        ld.color = (0.98, 0.18, 0.48) if (idx_v % 2 == 0) else (0.36, 0.60, 1.0)
        lo = bpy.data.objects.new(f"VaultCrimsonSpot_{idx_v}", ld)
        lo.location = ((-3.8 if idx_v % 2 == 0 else 3.8), vy, 11.4)
        lo.rotation_euler = (math.radians(6.0), 0.0, 0.0)
        lo.visible_camera = False; lo.visible_glossy = True
        link_obj(lo, col); lo.parent = root

    add_reflection_plane("VaultCorridorReflPlane", col, (0.0, 222.0, -2.20), 28.0, 56.0, parent=root, influence_dist=4.5)
    add_reflection_plane("SancPoolReflPlane", col, (0.0, cy_sanc, -2.14), 38.0, 38.0, parent=root, influence_dist=4.5)

    # 2B. SLEEK DARK REFLECTIVE GLASS BRIDGE COLONNADE (Y = 223..251m, |X| = 6.2m & 9.4m -> 52mm Telephoto Bridge to Sanctuary for Frame 22!)
    # Strictly keeps center |X| < 5.4m wide open for camera & L09b/L09c glide, while filling 52mm telephoto flanks with reflective dark glass fins & cyan/magenta strips!
    mat_br_glass = make_pbr_mat("VaultBridgeGlass", (0.010, 0.016, 0.056, 1.0), metallic=0.38, roughness=0.14, coat=0.92, coat_rough=0.06, spec=0.68)
    mat_br_cyan  = make_pbr_mat("VaultBridgeCyan",  (0.14, 0.88, 1.00, 1.0), 0.0, 0.18, 0.0, emission=(0.14, 0.88, 1.00, 1.0), emission_str=2.85)
    mat_br_mag   = make_pbr_mat("VaultBridgeMag",   (1.00, 0.16, 0.56, 1.0), 0.0, 0.18, 0.0, emission=(1.00, 0.16, 0.56, 1.0), emission_str=2.65)
    bm_bg, bm_bc, bm_bm = bmesh.new(), bmesh.new(), bmesh.new()
    for bi_g, py_g in enumerate((224.0, 230.0, 236.0, 242.0, 248.0)):
        is_c = (bi_g % 2 == 0)
        bm_e = bm_bc if is_c else bm_bm
        bm_e2 = bm_bm if is_c else bm_bc
        for side in (-1.0, 1.0):
            # Inner sleek dark smoked-glass architectural fin (|X| = 6.70m -> generous framing breathing room around "Soredemo kitto"!)
            _add_box(bm_bg, side * 6.70, py_g, 4.40, 0.62, 1.45, 13.40)
            _add_box(bm_e,  side * 6.36, py_g - 0.68, 4.20, 0.075, 0.075, 12.60)
            # Recessed secondary dark glass monolith pillar (|X| = 9.75m, deeper parallax layer!)
            _add_box(bm_bg, side * 9.75, py_g + 2.8, 5.20, 0.92, 1.85, 15.20)
            _add_box(bm_e2, side * 9.25, py_g + 2.1, 4.80, 0.09, 0.09, 13.80)
        # Overhead minimalist slim dark-glass arch rib + faint cyan/magenta under-glow
        _add_box(bm_bg, 0.0, py_g, 11.20, 14.30, 0.36, 0.42)
        _add_box(bm_e,  0.0, py_g - 0.18, 10.98, 12.70, 0.06, 0.06)
    # Recessed luminous floor guide ribbons reflecting along the dark corridor floor (X = +/-4.4m, Z = -2.17m)
    for side in (-1.0, 1.0):
        _add_box(bm_bc if side < 0 else bm_bm, side * 4.45, 236.0, -2.17, 0.085, 28.0, 0.025)
    for nm_b, bmx_b, mt_b in (
        ("VaultBridgeGlassM", bm_bg, mat_br_glass),
        ("VaultBridgeCyanM",  bm_bc, mat_br_cyan),
        ("VaultBridgeMagM",   bm_bm, mat_br_mag),
    ):
        bmesh.ops.recalc_face_normals(bmx_b, faces=bmx_b.faces)
        m_b = bpy.data.meshes.new(nm_b); bmx_b.to_mesh(m_b); bmx_b.free()
        o_b = bpy.data.objects.new(nm_b, m_b); o_b.data.materials.append(mt_b)
        o_b.visible_shadow = False
        link_obj(o_b, col); o_b.parent = root

    # Soft Cyan-Magenta Sanctuary Horizon Backlight Veil (Y = 256.5m, BLENDED, faded smoothly across 32.85..34.18s for Frame 22!)
    mat_bhor = bpy.data.materials.new("VaultBridgeHorizonMat")
    mat_bhor.use_nodes = True
    if hasattr(mat_bhor, "surface_render_method"):
        mat_bhor.surface_render_method = 'BLENDED'
    hnt = mat_bhor.node_tree; hnt.nodes.clear()
    h_out = hnt.nodes.new("ShaderNodeOutputMaterial")
    h_tr  = hnt.nodes.new("ShaderNodeBsdfTransparent")
    h_em  = hnt.nodes.new("ShaderNodeEmission"); h_em.inputs["Strength"].default_value = 1.28
    h_tc  = hnt.nodes.new("ShaderNodeTexCoord")
    h_sep = hnt.nodes.new("ShaderNodeSeparateXYZ")
    hnt.links.new(h_tc.outputs["UV"], h_sep.inputs["Vector"])
    # Horizontal cyan (left) -> royal indigo (center) -> neon magenta (right) sanctuary aura
    h_cr = hnt.nodes.new("ShaderNodeValToRGB"); h_cr.color_ramp.interpolation = 'EASE'
    h_cr.color_ramp.elements[0].position = 0.08; h_cr.color_ramp.elements[0].color = (0.08, 0.72, 0.96, 1.0)
    he1 = h_cr.color_ramp.elements.new(0.50);    he1.color = (0.16, 0.24, 0.78, 1.0)
    h_cr.color_ramp.elements[-1].position = 0.92; h_cr.color_ramp.elements[-1].color = (0.98, 0.14, 0.56, 1.0)
    hnt.links.new(h_sep.outputs["X"], h_cr.inputs["Fac"])
    hnt.links.new(h_cr.outputs["Color"], h_em.inputs["Color"])
    # Smooth elliptical horizon falloff (brightest near center-low horizon v~0.35, feathering cleanly to 0 at edges!)
    h_dx = hnt.nodes.new("ShaderNodeMath"); h_dx.operation = 'SUBTRACT'; h_dx.inputs[1].default_value = 0.50
    h_dy = hnt.nodes.new("ShaderNodeMath"); h_dy.operation = 'SUBTRACT'; h_dy.inputs[1].default_value = 0.36
    h_sx = hnt.nodes.new("ShaderNodeMath"); h_sx.operation = 'MULTIPLY'; h_sx.inputs[1].default_value = 2.10
    h_sy = hnt.nodes.new("ShaderNodeMath"); h_sy.operation = 'MULTIPLY'; h_sy.inputs[1].default_value = 2.40
    h_px = hnt.nodes.new("ShaderNodeMath"); h_px.operation = 'POWER';    h_px.inputs[1].default_value = 2.0
    h_py = hnt.nodes.new("ShaderNodeMath"); h_py.operation = 'POWER';    h_py.inputs[1].default_value = 2.0
    h_d2 = hnt.nodes.new("ShaderNodeMath"); h_d2.operation = 'ADD'
    hnt.links.new(h_sep.outputs["X"], h_dx.inputs[0]); hnt.links.new(h_dx.outputs["Value"], h_sx.inputs[0]); hnt.links.new(h_sx.outputs["Value"], h_px.inputs[0])
    hnt.links.new(h_sep.outputs["Y"], h_dy.inputs[0]); hnt.links.new(h_dy.outputs["Value"], h_sy.inputs[0]); hnt.links.new(h_sy.outputs["Value"], h_py.inputs[0])
    hnt.links.new(h_px.outputs["Value"], h_d2.inputs[0]); hnt.links.new(h_py.outputs["Value"], h_d2.inputs[1])
    h_mr = hnt.nodes.new("ShaderNodeMapRange"); h_mr.clamp = True; h_mr.interpolation_type = 'SMOOTHSTEP'
    h_mr.inputs["From Min"].default_value = 0.0; h_mr.inputs["From Max"].default_value = 1.0
    h_mr.inputs["To Min"].default_value = 0.50;  h_mr.inputs["To Max"].default_value = 0.0
    hnt.links.new(h_d2.outputs["Value"], h_mr.inputs["Value"])
    bhor_al = hnt.nodes.new("ShaderNodeValue"); bhor_al.outputs[0].default_value = 0.0
    h_mul = hnt.nodes.new("ShaderNodeMath"); h_mul.operation = 'MULTIPLY'; h_mul.use_clamp = True
    hnt.links.new(h_mr.outputs["Result"], h_mul.inputs[0]); hnt.links.new(bhor_al.outputs[0], h_mul.inputs[1])
    h_mx = hnt.nodes.new("ShaderNodeMixShader")
    hnt.links.new(h_mul.outputs["Value"], h_mx.inputs["Fac"])
    hnt.links.new(h_tr.outputs["BSDF"], h_mx.inputs[1]); hnt.links.new(h_em.outputs["Emission"], h_mx.inputs[2])
    hnt.links.new(h_mx.outputs["Shader"], h_out.inputs["Surface"])

    bm_bh = bmesh.new(); uv_bh = bm_bh.loops.layers.uv.new("UVMap")
    _add_uv_panel(bm_bh, uv_bh, [(-15.0, 256.5, -2.2), (15.0, 256.5, -2.2), (15.0, 256.5, 13.8), (-15.0, 256.5, 13.8)])
    m_bh = bpy.data.meshes.new("VaultBridgeHorizonGlowM"); bm_bh.to_mesh(m_bh); bm_bh.free()
    o_bhor = bpy.data.objects.new("VaultBridgeHorizonGlow", m_bh); o_bhor.data.materials.append(mat_bhor)
    o_bhor.visible_shadow = False; o_bhor.hide_render = True
    link_obj(o_bhor, col); o_bhor.parent = root

    # Soft Glossy Cyan-Magenta Corridor Floor Reflection Shimmer Strips (zero-shadow specular ribbons on dark floor!)
    for gl_nm, gl_loc, gl_col in (
        ("VaultBridgeGlossL", (-5.2, 238.0, 2.4), (0.14, 0.86, 1.00)),
        ("VaultBridgeGlossR", ( 5.2, 238.0, 2.4), (1.00, 0.16, 0.58)),
    ):
        ld_gl = bpy.data.lights.new(gl_nm, type='AREA')
        ld_gl.shape = 'RECTANGLE'; ld_gl.size = 2.4; ld_gl.size_y = 26.0
        ld_gl.energy = 260.0; ld_gl.color = gl_col; ld_gl.use_shadow = False
        o_gl = bpy.data.objects.new(gl_nm, ld_gl)
        o_gl.location = gl_loc
        o_gl.visible_camera = False; o_gl.visible_diffuse = False; o_gl.visible_glossy = True
        link_obj(o_gl, col); o_gl.parent = root

    # Subtle Architectural Rim Wash for Inner Kanji Vault Columns (prevents pitch-black crushed corridor walls on Frames 15/18!)
    ld_vrim = bpy.data.lights.new("VaultColumnRimFill", type='AREA')
    ld_vrim.shape = 'RECTANGLE'; ld_vrim.size = 16.0; ld_vrim.size_y = 44.0
    ld_vrim.energy = 460.0; ld_vrim.color = (0.36, 0.42, 0.96); ld_vrim.use_shadow = False
    lo_vrim = bpy.data.objects.new("VaultColumnRimFill", ld_vrim)
    lo_vrim.location = (0.0, 220.0, 12.5)
    lo_vrim.visible_camera = False; lo_vrim.visible_glossy = True
    link_obj(lo_vrim, col); lo_vrim.parent = root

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
        r_s = bmesh.ops.create_cube(bm_sc_st, size=1.0)
        for v in r_s["verts"]:
            v.co.x *= 1.32; v.co.y *= 0.30; v.co.z *= h_p + 0.15
            v.co = rot_p @ v.co
        bm_trim = bm_sc_cr if (i_p % 3 == 0) else bm_sc_ic
        in_off = rot_p @ Vector((-math.copysign(0.60, th_deg), -0.68, 0.0))
        r_t = bmesh.ops.create_cube(bm_trim, size=1.0)
        for v in r_t["verts"]:
            # Thickened 1.7x (0.095m) neon pillar edge strips -> ZERO 720p dotted aliasing on Frame 23!
            v.co = Vector((v.co.x * 0.095 + in_off.x, v.co.y * 0.095 + in_off.y, v.co.z * (h_p - 0.6) + cz_p))
        # Subtle glossy floor reflection bounce point light near pillar base so obsidian Sanctuary floor catches neon streaks with RT=OFF!
        if i_p % 2 == 0:
            lp_g = bpy.data.lights.new(f"SancPillarFloorGloss_{i_p}", type='POINT')
            lp_g.energy = 140.0; lp_g.shadow_soft_size = 1.6; lp_g.use_shadow = False
            lp_g.color = (0.96, 0.14, 0.56) if (i_p % 3 == 0) else (0.36, 0.58, 1.00)
            op_g = bpy.data.objects.new(f"SancPillarFloorGloss_{i_p}", lp_g)
            op_g.location = (in_off.x * 0.92, cy_a + (in_off.y - cy_a) * 0.92, -1.05)
            op_g.visible_camera = False; op_g.visible_diffuse = False; op_g.visible_glossy = True
            link_obj(op_g, col); op_g.parent = root

    sanc_pillars_objs = []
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
        sanc_pillars_objs.append(o)

    # Full 360-deg Atmospheric Bokeh Motes strictly outside R = 19..34m (zero clutter behind lyrics!)
    mat_bk_blue = make_pbr_mat("SancBokehBlue", (0.29, 0.42, 0.88, 1.0), 0.0, 0.2, 0.0, emission=(0.29, 0.42, 0.88, 1.0), emission_str=5.0)
    mat_bk_mag  = make_pbr_mat("SancBokehMag",  (0.96, 0.10, 0.60, 1.0), 0.0, 0.2, 0.0, emission=(0.96, 0.10, 0.60, 1.0), emission_str=5.4)
    bm_bb, bm_bm = bmesh.new(), bmesh.new()
    for mi in range(64):
        ang = rng.uniform(-math.pi, math.pi)
        # Keep Vault corridor entrance & far-left silhouette edge clean
        if abs(ang) > 2.55:
            ang *= 0.60
        dist = rng.uniform(21.0, 34.0)
        mx = math.sin(ang) * dist
        my = cy_sanc + math.cos(ang) * dist
        mz = rng.uniform(0.6, 11.5)
        rad = rng.uniform(0.07, 0.15)
        bmx = bm_bm if (mi % 3 == 0) else bm_bb
        bmesh.ops.create_icosphere(bmx, subdivisions=2, radius=rad, matrix=Matrix.Translation((mx, my, mz)))
    for nm, bmx, mt in (("SancBokehMotBlue", bm_bb, mat_bk_blue), ("SancBokehMotMag", bm_bm, mat_bk_mag)):
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free(); set_smooth(m)
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        o.visible_shadow = False; link_obj(o, col); o.parent = root

    # Full 360-deg Distant Tokyo Midnight Skyline Ring (R = 46..72m around (0,274), bases grounded to Z=-22m!)
    mat_sanc_sky_sil = make_pbr_mat(
        "SancTokyoHorizonSil", (0.008, 0.018, 0.052, 1.0), metallic=0.18, roughness=0.68, coat=0.05,
        emission=(0.012, 0.026, 0.074, 1.0), emission_str=0.22
    )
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

    bm_bd = bmesh.new(); bmesh.ops.create_grid(bm_bd, x_segments=1, y_segments=1, size=7.50)
    uv_bd = bm_bd.loops.layers.uv.new("UVMap")
    for f in bm_bd.faces:
        for lp in f.loops:
            lp[uv_bd].uv = ((lp.vert.co.x / 7.50) * 0.5 + 0.5, (lp.vert.co.y / 7.50) * 0.5 + 0.5)
    m_bd = bpy.data.meshes.new("SancWaterBedM"); bm_bd.to_mesh(m_bd); bm_bd.free()
    o_bd = bpy.data.objects.new("SancWaterBed", m_bd)
    o_bd.location = (0.0, cy_sanc, -2.28)
    o_bd.data.materials.append(mat_bed)
    o_bd.hide_render = True  # Keep hidden beneath opaque mirror water -> ZERO submerged purple polygon clipping on Frame 25!
    link_obj(o_bd, col); o_bd.parent = root

    # Physically-Shaded Dimensional Liquid Ripple Shader (Normal-slope meniscus gradient + directional liquid gloss + Selective RT reflections -> ZERO flat matte salmon rings on Frame 26!)
    mat_water = bpy.data.materials.new("SancRealLiquidWater")
    mat_water.use_nodes = True
    wnt = mat_water.node_tree; wnt.nodes.clear()
    w_out  = wnt.nodes.new("ShaderNodeOutputMaterial")
    w_bsdf = wnt.nodes.new("ShaderNodeBsdfPrincipled")
    w_bsdf.inputs["Base Color"].default_value = (0.006, 0.018, 0.075, 1.0)
    w_bsdf.inputs["Metallic"].default_value = 0.22
    w_bsdf.inputs["Roughness"].default_value = 0.032
    w_bsdf.inputs["IOR"].default_value = 1.333
    w_bsdf.inputs["Transmission Weight"].default_value = 0.0
    w_bsdf.inputs["Coat Weight"].default_value = 1.0
    w_bsdf.inputs["Coat Roughness"].default_value = 0.015
    w_bsdf.inputs["Specular IOR Level"].default_value = 0.85

    # Drive dimensional wave-crest magenta-rose meniscus + asymmetric directional liquid sheen from true 3D wave surface Normal!
    w_geo  = wnt.nodes.new("ShaderNodeNewGeometry")
    w_nsep = wnt.nodes.new("ShaderNodeSeparateXYZ")
    wnt.links.new(w_geo.outputs["Normal"], w_nsep.inputs["Vector"])
    # Wave slope magnitude (1.0 - Normal.Z): 0 on flat water troughs, rises smoothly on curved wave crests!
    w_slp  = wnt.nodes.new("ShaderNodeMath"); w_slp.operation = 'SUBTRACT'; w_slp.inputs[0].default_value = 1.0
    wnt.links.new(w_nsep.outputs["Z"], w_slp.inputs[1])
    w_slpr = wnt.nodes.new("ShaderNodeMapRange"); w_slpr.clamp = True; w_slpr.interpolation_type = 'SMOOTHSTEP'
    w_slpr.inputs["From Min"].default_value = 0.002; w_slpr.inputs["From Max"].default_value = 0.055
    w_slpr.inputs["To Min"].default_value   = 0.00;  w_slpr.inputs["To Max"].default_value   = 1.00
    wnt.links.new(w_slp.outputs["Value"], w_slpr.inputs["Value"])

    # Directional rim shimmer along (-0.55, +0.83) so every ripple ring has a bright backlit crest & deep indigo shadow side (TRUE 3D liquid volume, ZERO flat 2D circles!)
    w_dot = wnt.nodes.new("ShaderNodeVectorMath"); w_dot.operation = 'DOT_PRODUCT'
    w_dot.inputs[1].default_value = (-0.55, 0.83, 0.0)
    wnt.links.new(w_geo.outputs["Normal"], w_dot.inputs[0])
    w_dir = wnt.nodes.new("ShaderNodeMapRange"); w_dir.clamp = True; w_dir.interpolation_type = 'SMOOTHSTEP'
    w_dir.inputs["From Min"].default_value = -0.26; w_dir.inputs["From Max"].default_value = 0.26
    w_dir.inputs["To Min"].default_value   = 0.14;  w_dir.inputs["To Max"].default_value   = 1.00
    wnt.links.new(w_dot.outputs["Value"], w_dir.inputs["Value"])

    # Radial envelope fading smoothly outward across pool basin
    w_tc  = wnt.nodes.new("ShaderNodeTexCoord")
    w_len = wnt.nodes.new("ShaderNodeVectorMath"); w_len.operation = 'LENGTH'
    w_rf  = wnt.nodes.new("ShaderNodeMapRange"); w_rf.clamp = True; w_rf.interpolation_type = 'SMOOTHSTEP'
    w_rf.inputs["From Min"].default_value = 0.15; w_rf.inputs["From Max"].default_value = 5.4
    w_rf.inputs["To Min"].default_value   = 1.00; w_rf.inputs["To Max"].default_value   = 0.08
    wnt.links.new(w_tc.outputs["Object"], w_len.inputs[0])
    wnt.links.new(w_len.outputs["Value"], w_rf.inputs["Value"])

    w_m1 = wnt.nodes.new("ShaderNodeMath"); w_m1.operation = 'MULTIPLY'
    w_m2 = wnt.nodes.new("ShaderNodeMath"); w_m2.operation = 'MULTIPLY'
    wnt.links.new(w_slpr.outputs["Result"], w_m1.inputs[0])
    wnt.links.new(w_dir.outputs["Result"],  w_m1.inputs[1])
    wnt.links.new(w_m1.outputs["Value"],    w_m2.inputs[0])
    wnt.links.new(w_rf.outputs["Result"],   w_m2.inputs[1])

    # Rich 4-stop glossy liquid color ramp: deep midnight trough -> velvet violet-rose slope -> luminous sakura-magenta crest -> crisp pearl glint!
    w_rmp = wnt.nodes.new("ShaderNodeValToRGB"); w_rmp.color_ramp.interpolation = 'EASE'
    w_rmp.color_ramp.elements[0].position = 0.00; w_rmp.color_ramp.elements[0].color = (0.008, 0.022, 0.095, 1.0)
    we1 = w_rmp.color_ramp.elements.new(0.24);    we1.color = (0.28, 0.04, 0.24, 1.0)
    we2 = w_rmp.color_ramp.elements.new(0.58);    we2.color = (0.94, 0.12, 0.46, 1.0)
    w_rmp.color_ramp.elements[-1].position = 0.94; w_rmp.color_ramp.elements[-1].color = (1.00, 0.66, 0.86, 1.0)
    wnt.links.new(w_m2.outputs["Value"], w_rmp.inputs["Fac"])
    wnt.links.new(w_rmp.outputs["Color"], w_bsdf.inputs["Emission Color"])

    w_es = wnt.nodes.new("ShaderNodeMapRange"); w_es.clamp = True
    w_es.inputs["From Min"].default_value = 0.0;  w_es.inputs["From Max"].default_value = 1.0
    w_es.inputs["To Min"].default_value   = 0.14; w_es.inputs["To Max"].default_value   = 1.25
    wnt.links.new(w_m2.outputs["Value"], w_es.inputs["Value"])
    wnt.links.new(w_es.outputs["Result"], w_bsdf.inputs["Emission Strength"])
    wnt.links.new(w_bsdf.outputs["BSDF"], w_out.inputs["Surface"])

    m_wt, wt_polar = _build_polar_water_mesh("SancRealWaterM", radius=7.50, n_ang=96, n_rad=56)
    o_wt = bpy.data.objects.new("SancWaterBasin", m_wt)
    o_wt.location = (0.0, cy_sanc, -2.14)  # elevated 6cm above obsidian curb base so 3D waves sit inside basin!
    o_wt.data.materials.append(mat_water)
    # Subdivision Surface level 2 -> silky smooth circular Worthington ripples (ZERO faceted straight segments on Frame 26!)
    sub_wt = o_wt.modifiers.new("SmoothWaterRipples", 'SUBSURF')
    sub_wt.levels = 2; sub_wt.render_levels = 2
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

    # 5. Circle Match-Cut Overhead Pink-Magenta Soft Point Accent (visible_glossy=False -> ZERO giant flat pink sphere slabs at 10-11 o'clock on Frame 26!)
    ld_mring = bpy.data.lights.new("FluidMagentaHaloRingL", type='POINT')
    ld_mring.shadow_soft_size = 0.65
    ld_mring.energy = 0.0; ld_mring.color = (1.00, 0.14, 0.46)
    ld_mring.use_shadow = False
    lo_mring = bpy.data.objects.new("FluidMagentaHaloRingL", ld_mring)
    lo_mring.location = (-1.4, 2.2, 4.8)
    lo_mring.visible_glossy = False; lo_mring.visible_camera = False; lo_mring.visible_transmission = True
    link_obj(lo_mring, col); lo_mring.parent = fluid_root

    sanc_emissive_mats = [
        (mat_crim_cove, 1.85), (mat_ice_trim, 1.45),
        (mat_br_cyan, 2.85), (mat_br_mag, 2.65),
        (mat_bk_blue, 5.0), (mat_bk_mag, 5.4),
    ]

    return {
        "root": root,
        "bridge_horizon_obj": o_bhor,
        "bridge_horizon_al": bhor_al,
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
        "magenta_ring_light": ld_mring,
        "sanc_pillars_objs": sanc_pillars_objs,
        "emissive_mats": sanc_emissive_mats,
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
            edge_fade = clamp01((7.45 - r) / 0.85)
            z = 0.008 * edge_fade * (
                math.sin(2.1 * r - 2.6 * t + 0.4 * math.sin(2.0 * ang))
                + 0.45 * math.cos(3.7 * r + 1.8 * t - ang)
            )
            verts_wt[idx].co.z = z
    else:
        r_front = 0.28 + 5.20 * (dt ** 0.88)
        cav_amp = -0.34 * math.sin(math.pi * clamp01(dt / 0.42)) * (1.0 - clamp01((dt - 0.36) / 0.16))
        swell_amp = 0.16 * math.sin(math.pi * clamp01((dt - 0.36) / 0.56))
        wave_env = clamp01(dt / 0.08) * lerp(1.0, 0.62, clamp01(dt / 1.10))
        for idx, (r, ang) in enumerate(wt_polar):
            edge_fade = clamp01((7.45 - r) / 0.65)
            # Central impact cavity -> Worthington base swell
            z_cav = (cav_amp + swell_amp) * math.exp(-((r / 0.68) ** 2))
            # Physical damped concentric gravity-capillary wave train
            front_win = 1.0 - smootherstep((r - r_front) / 0.65)
            back_win = smootherstep((r - 0.18) / 0.42)
            # Pure symmetric concentric circular ripples for Circle Match-Cut at dt>=0.48 -> ZERO eccentric split rings or dark crescent slits on Frame 26!
            jit_fade = 1.0 - smootherstep((dt - 0.30) / 0.18)
            phase_jit = jit_fade * (0.024 * math.sin(5.0 * ang + 0.8) + 0.014 * math.cos(8.0 * ang - 1.1))
            k_wave = (
                0.088 * math.sin(5.6 * r - 16.0 * dt + phase_jit)
                + 0.018 * jit_fade * math.sin(10.8 * r - 25.0 * dt)
            )
            z_rip = wave_env * front_win * back_win * math.exp(-0.32 * r) * k_wave
            # Ambient micro-shimmer outside wavefront (smooth symmetric fade during nadir lock)
            z_amb = jit_fade * 0.006 * math.sin(2.2 * r - 2.6 * t + ang)
            verts_wt[idx].co.z = edge_fade * (z_cav + z_rip + z_amb)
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
            # Organic fluid wobble harmonics (smooth liquid surface tension — zero sharp points!)
            y20 = 0.055 * (3.0 * nz * nz - 1.0) * math.sin(wob_t)
            y32 = 0.032 * (1.0 - nz * nz) * nz * math.cos(2.0 * ang + wob_t * 0.78)
            y33 = 0.024 * ((1.0 - nz * nz) ** 1.5) * math.sin(3.0 * ang - wob_t * 0.64)
            rr = rad_base * (1.0 + y20 + y32 + y33)
            me_d.vertices[idx].co = Vector((nx * rr * inv_xy, ny * rr * inv_xy, nz * rr * stretch_z))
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
                    z_p = lerp(-0.06, h_ang - lip_rad, u)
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
                    z_p = lerp(-0.06, h_ang - lip_rad, u)
                    r_mid = r_base + (r_top_ang - r_base) * (u ** 1.38)
                    thk = half_thk_wall * (1.0 + 0.35 * ((1.0 - u) ** 2))
                    r_p = max(0.12, r_mid - thk)
                else:
                    # Smooth bottom submerged U-seal tucked safely beneath opaque water surface (ZERO clipping sub-polygons!)
                    u_b = (ip - 29) / 3.0
                    r_p = lerp(max(0.12, r_base - half_thk_wall * 1.15), r_base + 0.14 + half_thk_wall * 1.25, u_b)
                    z_p = -0.05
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
                z_u = lerp(-0.05, z_bulb_c - 0.05, u)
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
