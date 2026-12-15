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
    make_oled_mat,
    make_oled_glass_mat,
    make_frosted_hud_mat,
    add_reflection_plane,
    import_cc0_model,
    build_small_macos_cursor,
    build_click_ripple,
    build_architectural_billboard,
    build_japanese_1k_apartment,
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


PLATE_DYNAMIC_META = {}


def _make_anime_cel_plate(name, img_path, w, h, col, parent, curve_deg=0.0, emit_str=0.92,
                          rim_tint=(1.0, 0.65, 0.75), wind_strength=0.055, eye_uv=(0.50, 0.78),
                          sunset_wrap=0.0, nx=24, nz=32, vg_mode='standing'):
    """
    2.5D Living Official MV Anime Cel Plate (BLENDED alpha -> ZERO dither edges!):
    - Subdivided 24x32 curved grid with 'WindEdge' VertexGroup (outer hair/skirt tips ripple smoothly).
    - Outputs exact anti-aliased alpha to Cycles AOV 'CharAlpha' for Compositor Light Wrap.
    - Optional shader-level warm sunset ambient tint + coral-orange rim light wrap (sunset_wrap > 0)
      so cold cyan rooftop cutouts integrate seamlessly into the blazing peach-coral sunset!
    """
    mat = bpy.data.materials.new(name + "_Mat")
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    nt = mat.node_tree; nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    bsdf  = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.86
    bsdf.inputs["Specular IOR Level"].default_value = 0.08
    bsdf.inputs["Coat Weight"].default_value = 0.0

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.extension = 'CLIP'
    img = bpy.data.images.load(img_path, check_existing=False)
    img.colorspace_settings.name = 'sRGB'
    tex.image = img

    # Subtle UV-masked eyelid blink darkening pulse (only active ~0.14s every ~3.5s around eye_uv!)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])
    dx = nt.nodes.new("ShaderNodeMath"); dx.operation = 'SUBTRACT'; dx.inputs[1].default_value = eye_uv[0]
    dy = nt.nodes.new("ShaderNodeMath"); dy.operation = 'SUBTRACT'; dy.inputs[1].default_value = eye_uv[1]
    sx = nt.nodes.new("ShaderNodeMath"); sx.operation = 'MULTIPLY'; sx.inputs[1].default_value = 11.0
    sy = nt.nodes.new("ShaderNodeMath"); sy.operation = 'MULTIPLY'; sy.inputs[1].default_value = 42.0
    px = nt.nodes.new("ShaderNodeMath"); px.operation = 'POWER';    px.inputs[1].default_value = 2.0
    py = nt.nodes.new("ShaderNodeMath"); py.operation = 'POWER';    py.inputs[1].default_value = 2.0
    d2 = nt.nodes.new("ShaderNodeMath"); d2.operation = 'ADD'
    nt.links.new(sep.outputs["X"], dx.inputs[0]); nt.links.new(dx.outputs["Value"], sx.inputs[0]); nt.links.new(sx.outputs["Value"], px.inputs[0])
    nt.links.new(sep.outputs["Y"], dy.inputs[0]); nt.links.new(dy.outputs["Value"], sy.inputs[0]); nt.links.new(sy.outputs["Value"], py.inputs[0])
    nt.links.new(px.outputs["Value"], d2.inputs[0]); nt.links.new(py.outputs["Value"], d2.inputs[1])
    eye_mr = nt.nodes.new("ShaderNodeMapRange"); eye_mr.clamp = True; eye_mr.interpolation_type = 'SMOOTHSTEP'
    eye_mr.inputs["From Min"].default_value = 0.0; eye_mr.inputs["From Max"].default_value = 1.0
    eye_mr.inputs["To Min"].default_value = 1.0;   eye_mr.inputs["To Max"].default_value = 0.0
    nt.links.new(d2.outputs["Value"], eye_mr.inputs["Value"])

    blink_v = nt.nodes.new("ShaderNodeValue"); blink_v.outputs[0].default_value = 0.0
    if vg_mode == 'fall_couple':
        # Upside-down couple plate: eyes are closed/tiny profile - NEVER paint standing eye_uv=(0.50, 0.78) blink oval onto girl's mint skirt between ankles!
        final_col_sock = tex.outputs["Color"]
    else:
        blink_m = nt.nodes.new("ShaderNodeMath"); blink_m.operation = 'MULTIPLY'; blink_m.use_clamp = True
        nt.links.new(eye_mr.outputs["Result"], blink_m.inputs[0])
        nt.links.new(blink_v.outputs[0], blink_m.inputs[1])

        col_bl = nt.nodes.new("ShaderNodeMix"); col_bl.data_type = 'RGBA'; col_bl.blend_type = 'MIX'
        col_bl.inputs[7].default_value = (0.14, 0.08, 0.14, 1.0)
        nt.links.new(blink_m.outputs["Value"], col_bl.inputs[0])
        nt.links.new(tex.outputs["Color"], col_bl.inputs[6])
        final_col_sock = col_bl.outputs[2]
    if sunset_wrap > 0.001:
        # 1. Warm peach-coral sunset atmospheric grade (melts cold cyan sticker tone into golden-coral sunset!)
        sun_mul = nt.nodes.new("ShaderNodeMix"); sun_mul.data_type = 'RGBA'; sun_mul.blend_type = 'MULTIPLY'
        sun_mul.inputs[0].default_value = min(0.66, sunset_wrap * 0.96)
        sun_mul.inputs[7].default_value = (1.00, 0.60, 0.44, 1.0)
        nt.links.new(final_col_sock, sun_mul.inputs[6])

        # 2. Warm coral-orange directional sunset sky wrap (#FF8C69 -> linear (1.00, 0.26, 0.14)) strongest on top/sunlit edges & alpha fringe!
        sun_top = nt.nodes.new("ShaderNodeMapRange"); sun_top.clamp = True; sun_top.interpolation_type = 'SMOOTHSTEP'
        sun_top.inputs["From Min"].default_value = 0.20; sun_top.inputs["From Max"].default_value = 0.95
        sun_top.inputs["To Min"].default_value = 0.18;   sun_top.inputs["To Max"].default_value = 1.00
        nt.links.new(sep.outputs["Y"], sun_top.inputs["Value"])

        # Grazing silhouette contour rim via Layer Weight + alpha border boost
        al_rim = nt.nodes.new("ShaderNodeMapRange"); al_rim.clamp = True
        al_rim.inputs["From Min"].default_value = 0.15; al_rim.inputs["From Max"].default_value = 0.98
        al_rim.inputs["To Min"].default_value = 1.00;   al_rim.inputs["To Max"].default_value = 0.00
        nt.links.new(tex.outputs["Alpha"], al_rim.inputs["Value"])

        lw_ch = nt.nodes.new("ShaderNodeLayerWeight"); lw_ch.inputs["Blend"].default_value = 0.32
        wrap_m1 = nt.nodes.new("ShaderNodeMath"); wrap_m1.operation = 'MULTIPLY'; wrap_m1.inputs[1].default_value = sunset_wrap * 0.58
        nt.links.new(sun_top.outputs["Result"], wrap_m1.inputs[0])
        wrap_m2 = nt.nodes.new("ShaderNodeMath"); wrap_m2.operation = 'MULTIPLY_ADD'; wrap_m2.use_clamp = True
        wrap_m2.inputs[1].default_value = sunset_wrap * 0.65
        nt.links.new(al_rim.outputs["Result"], wrap_m2.inputs[0])
        nt.links.new(wrap_m1.outputs["Value"], wrap_m2.inputs[2])
        wrap_m3 = nt.nodes.new("ShaderNodeMath"); wrap_m3.operation = 'MULTIPLY_ADD'; wrap_m3.use_clamp = True
        wrap_m3.inputs[1].default_value = sunset_wrap * 0.25
        nt.links.new(lw_ch.outputs["Facing"], wrap_m3.inputs[0])
        nt.links.new(wrap_m2.outputs["Value"], wrap_m3.inputs[2])

        sun_add = nt.nodes.new("ShaderNodeMix"); sun_add.data_type = 'RGBA'; sun_add.blend_type = 'SCREEN'
        sun_add.inputs[7].default_value = (*rim_tint, 1.0)
        nt.links.new(wrap_m3.outputs["Value"], sun_add.inputs[0])
        nt.links.new(sun_mul.outputs[2], sun_add.inputs[6])
        final_col_sock = sun_add.outputs[2]

    # Cycles AOV 'CharAlpha' -> exact cutout alpha contour for Blender Compositor Light Wrap!
    aov_n = nt.nodes.new("ShaderNodeOutputAOV")
    aov_n.aov_name = "CharAlpha"
    nt.links.new(tex.outputs["Alpha"], aov_n.inputs["Value"])

    mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(tex.outputs["Alpha"], mx.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mx.inputs[1])
    if vg_mode == 'fall_couple':
        # Pure unlit NPR anime cel Emission -> ZERO grey wave-normal shading creases on rippling mint skirt!
        cel_em = nt.nodes.new("ShaderNodeEmission")
        cel_em.inputs["Strength"].default_value = emit_str * 1.04
        nt.links.new(final_col_sock, cel_em.inputs["Color"])
        nt.links.new(cel_em.outputs["Emission"], mx.inputs[2])
    else:
        nt.links.new(final_col_sock, bsdf.inputs["Base Color"])
        nt.links.new(final_col_sock, bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emit_str
        nt.links.new(bsdf.outputs["BSDF"], mx.inputs[2])
    nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])

    # Subdivided curved quad grid for smooth hair/skirt wind Wave + Displace ripples!
    bm = bmesh.new()
    uv_l = bm.loops.layers.uv.new("UVMap")
    ang_tot = math.radians(curve_deg)
    rad_c = (w / ang_tot) if abs(ang_tot) > 1e-4 else 0.0
    grid = []
    for iz in range(nz + 1):
        vf = iz / float(nz)
        pz = (vf - 0.5) * h
        row = []
        for ix in range(nx + 1):
            uf = ix / float(nx)
            if abs(ang_tot) > 1e-4:
                a = (uf - 0.5) * ang_tot
                px, py = rad_c * math.sin(a), rad_c * (1.0 - math.cos(a))
            else:
                px, py = (uf - 0.5) * w, 0.0
            row.append(bm.verts.new((px, py, pz)))
        grid.append(row)
    for iz in range(nz):
        v0, v1 = iz / float(nz), (iz + 1) / float(nz)
        for ix in range(nx):
            u0, u1 = ix / float(nx), (ix + 1) / float(nx)
            fc = bm.faces.new((grid[iz][ix], grid[iz][ix + 1], grid[iz + 1][ix + 1], grid[iz + 1][ix]))
            for lp, uvc in zip(fc.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                lp[uv_l].uv = uvc
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name + "M"); bm.to_mesh(m); bm.free(); set_smooth(m)
    o = bpy.data.objects.new(name, m)
    o.data.materials.append(mat)
    o.visible_shadow = False
    link_obj(o, col); o.parent = parent

    # Anatomical VertexGroup weighting: keeps faces & core bodies 100% rock-solid while rippling flowing dress/hair/legs!
    vg = o.vertex_groups.new(name="WindEdge")
    vg_leg = o.vertex_groups.new(name="LegSway") if vg_mode == 'fall_couple' else None
    for vert in o.data.vertices:
        uf = clamp01(vert.co.x / max(1e-4, w) + 0.5)
        vf = clamp01(vert.co.z / max(1e-4, h) + 0.5)
        if vg_mode == 'fall_couple':
            # Verified UV anatomy of mv_fall_couple_hd.png (1466x1127, upside-down diagonal embrace):
            # - Rock-solid LOCK core (boy face u[0.80..0.915] v[0.19..0.33], girl head u[0.66..0.835] v[0.28..0.545], torso/arms u[0.55..0.90] v[0.05..0.48])
            dx_c = (uf - 0.74) / 0.21
            dy_c = (vf - 0.29) / 0.26
            core_lock = clamp01(1.0 - (dx_c * dx_c + dy_c * dy_c))
            # Hero upper-left billowing skirt bell & mint-teal hem (u[0.16..0.68], v[0.48..0.98])
            # Soften tucked calves/ankles pocket (u~0.35, v~0.78) so hem billows cleanly without rubbery dark ankle creases
            skirt_u = clamp01((0.70 - uf) / 0.26) * clamp01((uf - 0.14) / 0.12)
            skirt_v = clamp01((vf - 0.45) / 0.34)
            ankle_soft = clamp01(1.0 - ((uf - 0.35) / 0.11) ** 2 - ((vf - 0.78) / 0.18) ** 2)
            skirt_w = skirt_u * (skirt_v ** 0.85) * (1.0 - 0.55 * ankle_soft)
            # Stray girl hair tuft (u[0.81..0.87], v[0.48..0.60]) & boy back hair edge (u[0.90..0.97], v[0.16..0.38])
            tuft_w = clamp01(1.0 - ((uf - 0.84) / 0.05) ** 2 - ((vf - 0.54) / 0.08) ** 2) * 0.72
            bhair_w = clamp01((uf - 0.895) / 0.055) * clamp01(1.0 - ((vf - 0.27) / 0.14) ** 2) * 0.65
            wt = clamp01(max(skirt_w, tuft_w, bhair_w) * (1.0 - core_lock * 0.98))
            if wt > 0.01:
                vg.add([vert.index], wt, 'REPLACE')
            # Secondary gentle wind sway on boy's extended legs & boots (u[0.04..0.54], v[0.22..0.75])
            leg_u = clamp01((0.55 - uf) / 0.34)
            leg_v = clamp01((vf - 0.20) / 0.12) * clamp01((0.78 - vf) / 0.12)
            wt_leg = clamp01(leg_u * leg_v * 0.85 * (1.0 - core_lock))
            if vg_leg is not None and wt_leg > 0.01:
                vg_leg.add([vert.index], wt_leg, 'REPLACE')
        else:
            edge_x = clamp01((abs(uf - 0.5) - 0.16) / 0.30)
            skirt_w = clamp01((0.38 - vf) / 0.32)
            hair_w  = clamp01((vf - 0.68) / 0.26) * (0.35 + 0.65 * edge_x)
            # Keep head/face core strictly locked at 0.0
            face_core = 1.0 - clamp01((abs(uf - 0.5) / 0.20) ** 2 + ((vf - 0.74) / 0.14) ** 2)
            wt = clamp01(max(skirt_w * (0.45 + 0.55 * edge_x), hair_w, edge_x * 0.55) * (1.0 - face_core))
            if wt > 0.01:
                vg.add([vert.index], wt, 'REPLACE')

    wind_drv = bpy.data.objects.new(f"{name}_WindDriver", None)
    link_obj(wind_drv, col); wind_drv.parent = parent
    tex_w = bpy.data.textures.new(f"{name}_WindCloud", type='CLOUDS')
    tex_w.noise_scale = 0.68 if vg_mode == 'fall_couple' else 0.85
    tex_w.noise_depth = 2
    md = o.modifiers.new("HairSkirtWind", 'DISPLACE')
    md.texture = tex_w
    md.texture_coords = 'OBJECT'
    md.texture_coords_object = wind_drv
    md.vertex_group = "WindEdge"
    md.direction = 'NORMAL'
    md.strength = wind_strength

    wave_skirt, wave_leg = None, None
    if vg_mode == 'fall_couple':
        # 1. Diagonal upward-traveling sinusoidal fabric wave (WOOD BANDS Displace moving along -Z -> true +Z billowing waves across X-Z mesh!)
        tex_wb = bpy.data.textures.new(f"{name}_SkirtBands", type='WOOD')
        tex_wb.wood_type = 'BANDS'; tex_wb.noise_basis_2 = 'SIN'; tex_wb.noise_scale = 0.52
        md_wb = o.modifiers.new("SkirtBillowBands", 'DISPLACE')
        md_wb.texture = tex_wb; md_wb.texture_coords = 'OBJECT'; md_wb.texture_coords_object = wind_drv
        md_wb.vertex_group = "WindEdge"; md_wb.direction = 'NORMAL'; md_wb.strength = 0.16
        # 2. Horizontal X-traveling skirt flutter wave across the 2.1m skirt width (faces strictly locked at wt=0!)
        wave_skirt = o.modifiers.new("SkirtWindWave", 'WAVE')
        wave_skirt.use_x = True; wave_skirt.use_y = False; wave_skirt.use_normal = True
        wave_skirt.use_normal_x = True; wave_skirt.use_normal_y = True; wave_skirt.use_normal_z = True
        wave_skirt.vertex_group = "WindEdge"
        wave_skirt.start_position_x = w * 0.24; wave_skirt.start_position_y = 0.0
        wave_skirt.height = 0.20; wave_skirt.width = 0.95; wave_skirt.narrowness = 1.45; wave_skirt.speed = 1.0
        # 3. Secondary organic aerodynamic sway across extended legs/boots (propagating outward along -X from locked hips!)
        wave_leg = o.modifiers.new("LegWindSway", 'WAVE')
        wave_leg.use_x = True; wave_leg.use_y = False; wave_leg.use_normal = True
        wave_leg.use_normal_x = True; wave_leg.use_normal_y = True; wave_leg.use_normal_z = True
        wave_leg.vertex_group = "LegSway"
        wave_leg.start_position_x = w * 0.10; wave_leg.start_position_y = 0.0
        wave_leg.height = 0.16; wave_leg.width = 1.65; wave_leg.narrowness = 1.05; wave_leg.speed = 1.0

    PLATE_DYNAMIC_META[o.name] = {
        "wind_driver": wind_drv, "blink_val": blink_v,
        "wave_skirt": wave_skirt, "wave_leg": wave_leg,
    }
    return o


def _animate_plate_living(plate_obj, t, wind_speed=2.6, blink_phase=0.0):
    """Drives procedural hair/skirt wind Wave + Displace modifiers, subtle breathing, and ~3.5s eye blink."""
    meta = PLATE_DYNAMIC_META.get(plate_obj.name)
    if meta:
        meta["wind_driver"].location = (t * wind_speed * 0.45, 0.22 * math.sin(t * 1.4), t * wind_speed)
        if meta.get("wave_skirt") is not None:
            meta["wave_skirt"].time_offset = -t * 5.8
        if meta.get("wave_leg") is not None:
            meta["wave_leg"].time_offset = -t * 3.1
        # Natural 0.14s eye blink every ~3.5s
        cyc = (t + blink_phase) % 3.50
        bl = math.sin(math.pi * (cyc / 0.14)) if cyc < 0.14 else 0.0
        meta["blink_val"].outputs[0].default_value = bl * 0.68
    # Gentle 1.5% sinusoidal breathing on vertical scale
    breath = 1.0 + 0.015 * math.sin(2.0 * math.pi * (t + blink_phase) / 3.2)
    plate_obj.scale = (1.0, 1.0, breath)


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
# ZONE 6 (40.20s - 44.80s): APPLE MUSIC ON REAL MACBOOK PRO INSIDE UNIFIED 1K APARTMENT!
# Replaces disconnected pink-slat studio (0324) with natural diegetic study-desk placement!
# ===========================================================================
def build_apartment_apple_music_scene(col, cc0_dir, tex_assets_dir):
    """
    Reuses the unified intimate Japanese 1K studio apartment (Cold Blue-Violet night mode)
    with the 4K Apple Music UI + 3D tactile '▶ Play' pill + macOS cursor mounted natively onto
    the real 92k-vertex MacBook Pro sitting on the study desk!
    """
    plates_d = os.path.join(tex_assets_dir, "act3_plates")
    with open(os.path.join(tex_assets_dir, "ui_rects.json"), "r", encoding="utf-8") as f:
        rects = json.load(f)
    u0, v0_top, u1, v1_bot = rects["am_play_norm"]

    apt_info = build_japanese_1k_apartment(
        col, cc0_dir, tex_assets_dir=tex_assets_dir,
        origin=(0.0, 0.0, 0.0), length=8.4, width=5.2, height=2.95,
        mode='night_lonely',
        laptop_screen_img=os.path.join(tex_assets_dir, "am_base_hd.png"),
        include_ext_skyline=True, prefix="Apt1K_A3AM"
    )
    root = apt_info["root"]
    mbp = apt_info["macbook"]
    scr_anchor = mbp["screen_anchor"]
    scr_w = mbp["screen_w"]
    scr_h = mbp["screen_h"]

    # 1. TRUE ROUNDED ALPHA-MASKED 3D '▶ Play' PILL BUTTON MOUNTED PROUD IN FRONT OF MACBOOK PRO OLED GLASS!
    # NOTE: scr_frame["screen"] sits at local Y = -0.0018 + (-0.004) = -0.0058 inside screen_anchor!
    # Placing btn_root at Y = -0.0082 puts its 2.2mm brushed metallic body cleanly proud from -0.0060 to -0.0082!
    v_top = 1.0 - v0_top
    v_bot = 1.0 - v1_bot
    bw = (u1 - u0) * scr_w
    bh = (v_top - v_bot) * scr_h
    bx = ((u0 + u1) * 0.5 - 0.5) * scr_w
    bz = ((v_top + v_bot) * 0.5 - 0.5) * scr_h
    by_loc = -0.0082

    btn_root = bpy.data.objects.new("AM_PlayBtn_Root", None)
    btn_root.location = (bx, by_loc, bz)
    link_obj(btn_root, col); btn_root.parent = scr_anchor

    mat_btn_side = make_pbr_mat(
        "AM_PlayBtnSide", (0.76, 0.80, 0.88, 1.0), metallic=0.95, roughness=0.08, coat=1.0,
        emission=(0.24, 0.26, 0.34, 1.0), emission_str=0.14
    )
    m_bs = _make_rounded_pill_body_mesh("AM_PlayBtnBodyM", bw * 0.990, bh * 0.980, 0.0022, rad_frac=0.49, segs_corner=12)
    o_bs = bpy.data.objects.new("AM_PlayBtnBody", m_bs); o_bs.data.materials.append(mat_btn_side)
    o_bs.visible_shadow = False
    link_obj(o_bs, col); o_bs.parent = btn_root

    mat_bf = bpy.data.materials.new("AM_PlayBtnFaceAlphaMat")
    mat_bf.use_nodes = True
    if hasattr(mat_bf, "surface_render_method"):
        mat_bf.surface_render_method = 'BLENDED'
    fnt = mat_bf.node_tree; fnt.nodes.clear()
    f_out  = fnt.nodes.new("ShaderNodeOutputMaterial")
    f_tr   = fnt.nodes.new("ShaderNodeBsdfTransparent")
    f_bsdf = fnt.nodes.new("ShaderNodeBsdfPrincipled")
    f_bsdf.inputs["Base Color"].default_value = (0.04, 0.04, 0.06, 1.0)
    f_bsdf.inputs["Roughness"].default_value = 0.04
    f_bsdf.inputs["IOR"].default_value = 1.52
    f_bsdf.inputs["Coat Weight"].default_value = 1.0
    f_bsdf.inputs["Coat Roughness"].default_value = 0.03
    f_ev  = fnt.nodes.new("ShaderNodeValue"); f_ev.outputs[0].default_value = 0.88
    f_tex = fnt.nodes.new("ShaderNodeTexImage"); f_tex.extension = 'CLIP'
    img_p = bpy.data.images.load(os.path.join(plates_d, "am_btn_play_pill_hd.png"), check_existing=False)
    img_p.colorspace_settings.name = 'sRGB'
    f_tex.image = img_p
    f_mx  = fnt.nodes.new("ShaderNodeMixShader")
    fnt.links.new(f_tex.outputs["Color"], f_bsdf.inputs["Emission Color"])
    fnt.links.new(f_ev.outputs[0], f_bsdf.inputs["Emission Strength"])
    fnt.links.new(f_tex.outputs["Alpha"], f_mx.inputs["Fac"])
    fnt.links.new(f_tr.outputs["BSDF"], f_mx.inputs[1])
    fnt.links.new(f_bsdf.outputs["BSDF"], f_mx.inputs[2])
    fnt.links.new(f_mx.outputs["Shader"], f_out.inputs["Surface"])

    bm_bf = bmesh.new(); uv_bf = bm_bf.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_bf, uv_bf, [
        (-bw * 0.5, -0.0005, -bh * 0.5),
        ( bw * 0.5, -0.0005, -bh * 0.5),
        ( bw * 0.5, -0.0005,  bh * 0.5),
        (-bw * 0.5, -0.0005,  bh * 0.5),
    ])
    m_bf = bpy.data.meshes.new("AM_PlayBtnFaceM"); bm_bf.to_mesh(m_bf); bm_bf.free()
    o_bf = bpy.data.objects.new("AM_PlayBtnFace", m_bf); o_bf.data.materials.append(mat_bf)
    o_bf.visible_shadow = False
    link_obj(o_bf, col); o_bf.parent = btn_root

    # 1B. ALBUM ART PORTAL ('AM_CoverArt_Portal') +0.0005m IN FRONT OF MACBOOK UI COVER BOX (ui_rects.json am_cov_norm!)
    cu0, cv0_top, cu1, cv1_bot = rects["am_cov_norm"]
    cv_top = 1.0 - cv0_top
    cv_bot = 1.0 - cv1_bot
    pw = (cu1 - cu0) * scr_w
    ph = (cv_top - cv_bot) * scr_h
    px = ((cu0 + cu1) * 0.5 - 0.5) * scr_w
    pz = ((cv_top + cv_bot) * 0.5 - 0.5) * scr_h
    # MacBook OLED glass surface sits at local y = -0.0058 -> +0.0005m proud toward camera (-Y) = -0.0063!
    py_portal = -0.0063

    portal_img_p = os.path.join(plates_d, "am_portal_rooftop_preview.png")
    mat_port, _, port_alpha, port_emit = make_oled_mat(
        "AM_CoverArt_PortalMat", image_path=portal_img_p, emission_strength=1.28, alpha=0.0
    )
    bm_pt = bmesh.new(); uv_pt = bm_pt.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_pt, uv_pt, [
        (-pw * 0.5, 0.0, -ph * 0.5), ( pw * 0.5, 0.0, -ph * 0.5),
        ( pw * 0.5, 0.0,  ph * 0.5), (-pw * 0.5, 0.0,  ph * 0.5),
    ])
    m_pt = bpy.data.meshes.new("AM_CoverArt_PortalM"); bm_pt.to_mesh(m_pt); bm_pt.free()
    o_portal = bpy.data.objects.new("AM_CoverArt_Portal", m_pt)
    o_portal.data.materials.append(mat_port)
    o_portal.location = (px, py_portal, pz)
    o_portal.visible_shadow = False
    o_portal.hide_render = True
    link_obj(o_portal, col); o_portal.parent = scr_anchor

    # 2. Proportionally Scaled 3D macOS Cursor & Sleek Pill-Shaped Tactile Glow Halo (REMOVED thick circular white ring -> ZERO Shuffle/Download overlap!)
    cursor_root = build_small_macos_cursor("AM_Cursor", col, scale=0.0115)
    cursor_root.parent = scr_anchor

    # Procedural Pill-Shaped Soft Tactile Glow Halo mounted cleanly behind btn_root (strictly hugs Play pill silhouette!)
    gw, gh = bw * 1.11, bh * 1.32
    mat_pg = bpy.data.materials.new("AM_PillPressGlowMat")
    mat_pg.use_nodes = True
    if hasattr(mat_pg, "surface_render_method"):
        mat_pg.surface_render_method = 'BLENDED'
    gnt = mat_pg.node_tree; gnt.nodes.clear()
    g_out = gnt.nodes.new("ShaderNodeOutputMaterial")
    g_tr  = gnt.nodes.new("ShaderNodeBsdfTransparent")
    g_em  = gnt.nodes.new("ShaderNodeEmission")
    g_em.inputs["Color"].default_value = (1.00, 0.56, 0.68, 1.0)
    g_em.inputs["Strength"].default_value = 1.65
    # Pill SDF in aspect-scaled UV space so glow follows exact stadium/pill contour with silky feather!
    g_tc  = gnt.nodes.new("ShaderNodeTexCoord")
    g_sep = gnt.nodes.new("ShaderNodeSeparateXYZ")
    gnt.links.new(g_tc.outputs["UV"], g_sep.inputs["Vector"])
    g_ax  = gnt.nodes.new("ShaderNodeMath"); g_ax.operation = 'SUBTRACT'; g_ax.inputs[1].default_value = 0.5
    g_ay  = gnt.nodes.new("ShaderNodeMath"); g_ay.operation = 'SUBTRACT'; g_ay.inputs[1].default_value = 0.5
    g_abx = gnt.nodes.new("ShaderNodeMath"); g_abx.operation = 'ABSOLUTE'
    g_aby = gnt.nodes.new("ShaderNodeMath"); g_aby.operation = 'ABSOLUTE'
    asp_p = gw / max(1e-5, gh)
    g_scx = gnt.nodes.new("ShaderNodeMath"); g_scx.operation = 'MULTIPLY'; g_scx.inputs[1].default_value = asp_p
    g_sub = gnt.nodes.new("ShaderNodeMath"); g_sub.operation = 'SUBTRACT'; g_sub.inputs[1].default_value = max(0.0, 0.5 * asp_p - 0.5)
    g_mx0 = gnt.nodes.new("ShaderNodeMath"); g_mx0.operation = 'MAXIMUM';  g_mx0.inputs[1].default_value = 0.0
    g_px  = gnt.nodes.new("ShaderNodeMath"); g_px.operation = 'POWER';     g_px.inputs[1].default_value = 2.0
    g_py  = gnt.nodes.new("ShaderNodeMath"); g_py.operation = 'POWER';     g_py.inputs[1].default_value = 2.0
    g_add = gnt.nodes.new("ShaderNodeMath"); g_add.operation = 'ADD'
    g_sq  = gnt.nodes.new("ShaderNodeMath"); g_sq.operation = 'SQRT'
    gnt.links.new(g_sep.outputs["X"], g_ax.inputs[0]); gnt.links.new(g_ax.outputs["Value"], g_abx.inputs[0])
    gnt.links.new(g_abx.outputs["Value"], g_scx.inputs[0]); gnt.links.new(g_scx.outputs["Value"], g_sub.inputs[0])
    gnt.links.new(g_sub.outputs["Value"], g_mx0.inputs[0]); gnt.links.new(g_mx0.outputs["Value"], g_px.inputs[0])
    gnt.links.new(g_sep.outputs["Y"], g_ay.inputs[0]); gnt.links.new(g_ay.outputs["Value"], g_aby.inputs[0])
    gnt.links.new(g_aby.outputs["Value"], g_py.inputs[0])
    gnt.links.new(g_px.outputs["Value"], g_add.inputs[0]); gnt.links.new(g_py.outputs["Value"], g_add.inputs[1])
    gnt.links.new(g_add.outputs["Value"], g_sq.inputs[0])
    g_mr = gnt.nodes.new("ShaderNodeMapRange"); g_mr.clamp = True; g_mr.interpolation_type = 'SMOOTHSTEP'
    g_mr.inputs["From Min"].default_value = 0.34; g_mr.inputs["From Max"].default_value = 0.50
    g_mr.inputs["To Min"].default_value = 1.0;    g_mr.inputs["To Max"].default_value = 0.0
    gnt.links.new(g_sq.outputs["Value"], g_mr.inputs["Value"])
    pill_glow_al = gnt.nodes.new("ShaderNodeValue"); pill_glow_al.outputs[0].default_value = 0.0
    g_fa = gnt.nodes.new("ShaderNodeMath"); g_fa.operation = 'MULTIPLY'; g_fa.use_clamp = True
    gnt.links.new(g_mr.outputs["Result"], g_fa.inputs[0]); gnt.links.new(pill_glow_al.outputs[0], g_fa.inputs[1])
    g_mix = gnt.nodes.new("ShaderNodeMixShader")
    gnt.links.new(g_fa.outputs["Value"], g_mix.inputs["Fac"])
    gnt.links.new(g_tr.outputs["BSDF"], g_mix.inputs[1]); gnt.links.new(g_em.outputs["Emission"], g_mix.inputs[2])
    gnt.links.new(g_mix.outputs["Shader"], g_out.inputs["Surface"])

    bm_pg = bmesh.new(); uv_pg = bm_pg.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_pg, uv_pg, [
        (-gw * 0.5, 0.0014, -gh * 0.5), ( gw * 0.5, 0.0014, -gh * 0.5),
        ( gw * 0.5, 0.0014,  gh * 0.5), (-gw * 0.5, 0.0014,  gh * 0.5),
    ])
    m_pg = bpy.data.meshes.new("AM_PillPressGlowM"); bm_pg.to_mesh(m_pg); bm_pg.free()
    pill_glow_obj = bpy.data.objects.new("AM_PillPressGlow", m_pg)
    pill_glow_obj.data.materials.append(mat_pg)
    pill_glow_obj.visible_shadow = False
    pill_glow_obj.hide_render = True
    link_obj(pill_glow_obj, col); pill_glow_obj.parent = btn_root

    bpy.context.view_layer.update()
    mw = scr_anchor.matrix_world
    scr_center_w = mw @ Vector((0.0, -0.002, 0.0))
    btn_world    = mw @ Vector((bx, by_loc, bz))
    portal_world = mw @ Vector((px, py_portal, pz))
    scr_normal_w = (mw.to_3x3() @ Vector((0.0, -1.0, 0.0))).normalized()
    scr_right_w  = (mw.to_3x3() @ Vector((1.0,  0.0, 0.0))).normalized()
    scr_up_w     = (mw.to_3x3() @ Vector((0.0,  0.0, 1.0))).normalized()

    return {
        "root": root,
        "apt_info": apt_info,
        "btn_root": btn_root,
        "btn_local": Vector((bx, by_loc, bz)),
        "btn_pos": btn_world,
        "btn_emit": f_ev,
        "portal_obj": o_portal,
        "portal_pos": portal_world,
        "portal_alpha": port_alpha,
        "portal_emit": port_emit,
        "portal_w": pw,
        "portal_h": ph,
        "scr_center": scr_center_w,
        "scr_normal": scr_normal_w,
        "scr_right": scr_right_w,
        "scr_up": scr_up_w,
        "scr_w": scr_w,
        "scr_h": scr_h,
        "cursor_root": cursor_root,
        "pill_glow_obj": pill_glow_obj,
        "pill_glow_al": pill_glow_al,
    }


build_apple_music_studio = build_apartment_apple_music_scene


# ===========================================================================
# ZONE 7 (44.80s - 52.60s): 2.5D/3D OFFICIAL MV SUNSET ROOFTOP & FALLING TOGETHER (V2!)
# ZERO wooden mannequin dolls, ZERO UFO clouds, ZERO stiff toothpaste tubes!
# ===========================================================================
def _make_silky_wind_ribbon_mat(name, col_rgb, emit_str=0.82, max_alpha=0.88):
    """
    Silky Translucent Anime Satin Wind-Ribbon Shader (BLENDED -> ZERO dither static!):
    Soft UV cross-width feathered edges (V near 0 or 1 fades smoothly to transparent!) so 3D wind banners
    read like luminous anime watercolor/silk wind currents (ZERO opaque toothpaste tubes!).
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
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

    mul1 = nt.nodes.new("ShaderNodeMath"); mul1.operation = 'MULTIPLY'
    mul2 = nt.nodes.new("ShaderNodeMath"); mul2.operation = 'MULTIPLY'; mul2.inputs[1].default_value = max_alpha
    nt.links.new(sep.outputs["X"], rmp_u.inputs["Fac"])
    nt.links.new(sep.outputs["Y"], rmp_v.inputs["Fac"])
    nt.links.new(rmp_u.outputs["Color"], mul1.inputs[0])
    nt.links.new(rmp_v.outputs["Color"], mul1.inputs[1])
    nt.links.new(mul1.outputs["Value"], mul2.inputs[0])

    mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(mul2.outputs["Value"], mx.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mx.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mx.inputs[2])
    nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])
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
    mat_fence = make_pbr_mat("SunFencePlum", (0.13, 0.11, 0.17, 1.0), metallic=0.48, roughness=0.48, coat=0.04)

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
        _add_bar(bm_fn, (x_w, y_fn, 0.10), (x_w + h_fn - 0.10, y_fn, h_fn), 0.0102, segs=5)
        _add_bar(bm_fn, (x_w, y_fn, h_fn), (x_w + h_fn - 0.10, y_fn, 0.10), 0.0102, segs=5)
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

    # TRUE 2.5D PARALLAX OFFICIAL MV ANIME PLATES (cleaned re-matted alpha + warm #FF8C69 coral sunset light-wrap!):
    # Girl (aspect=0.730): lowered to bottom Z=0.38m so straight dress hem hides 100% cleanly behind concrete parapet coping (Z=0.89m)!
    g_h = 2.18; g_w = g_h * 0.730
    roof_girl = _make_anime_cel_plate(
        "MV_RoofGirlPlate", os.path.join(plates_d, "mv_roof_girl_hd.png"),
        w=g_w, h=g_h, col=col, parent=ledge_grp, curve_deg=6.0, emit_str=0.92,
        rim_tint=(1.00, 0.40, 0.20), sunset_wrap=0.54
    )
    roof_girl.location = (-0.60, 1.76, 0.38 + g_h * 0.5)
    roof_girl.rotation_euler = (0.0, 0.0, math.radians(10.0))

    # Boy (aspect=0.808): lowered slightly to -0.07 + b_h*0.5 so fingertip NEVER pokes stray cyan sliver at bottom of Frame 29!
    b_h = 1.98; b_w = b_h * 0.808
    roof_boy = _make_anime_cel_plate(
        "MV_RoofBoyPlate", os.path.join(plates_d, "mv_roof_boy_hd.png"),
        w=b_w, h=b_h, col=col, parent=ledge_grp, curve_deg=4.0, emit_str=0.90,
        rim_tint=(1.00, 0.38, 0.18), sunset_wrap=0.62
    )
    roof_boy.location = (1.15, -2.45, -0.07 + b_h * 0.5)
    roof_boy.rotation_euler = (0.0, 0.0, math.radians(10.0))

    # Dainty Sunset Mint Butterflies positioned strictly well away from camera, top border & Girl's crown!
    roof_sun_bfly = build_mv_butterflies(col, roof_root, [
        {"pos": (-3.6,  3.8, 2.6), "scale": 0.20, "yaw":  22, "pitch": 18, "phase": 0.4, "freq": 3.6, "drift": ( 0.14, 0.12, 0.12)},
        {"pos": ( 4.8,  3.6, 2.3), "scale": 0.22, "yaw": -26, "pitch": 22, "phase": 1.8, "freq": 4.0, "drift": (-0.12, 0.14, 0.12)},
        {"pos": ( 2.2,  7.4, 3.6), "scale": 0.22, "yaw": -18, "pitch": 22, "phase": 3.1, "freq": 3.5, "drift": (-0.10, 0.12, 0.12)},
        {"pos": ( 4.9,  7.4, 2.6), "scale": 0.22, "yaw": -18, "pitch": 20, "phase": 4.4, "freq": 3.9, "drift": (-0.10, 0.12, 0.12)},
    ], prefix="SunRoofBfly")

    ld_ss = bpy.data.lights.new("SunsetHeroSun", type='SUN')
    ld_ss.energy = 4.0; ld_ss.color = (1.0, 0.56, 0.36); ld_ss.angle = math.radians(3.8)
    lo_ss = bpy.data.objects.new("SunsetHeroSun", ld_ss)
    lo_ss.rotation_euler = Vector((-0.55, 0.65, -0.52)).normalized().to_track_quat('-Z', 'Y').to_euler()
    lo_ss.visible_glossy = False
    link_obj(lo_ss, col); lo_ss.parent = roof_root

    # -----------------------------------------------------------------------
    # PART 7B: ICONIC 3D FREEFALL TOGETHER + SILKY WIDE TRANSLUCENT SATIN WIND BANNERS (Y = 220m)
    # -----------------------------------------------------------------------
    fall_root = bpy.data.objects.new("Zone7B_SunsetFall_Root", None)
    fall_root.location = (0.0, 220.0, 0.0)
    link_obj(fall_root, col)

    # Razor-Clean Living Official MV Embracing Couple ('mv_fall_couple_hd.png'):
    # Dense 48x40 subdivided curved mesh + anatomical FallSkirtWind/LegSway Wave & Displace modifiers (faces & core 100% locked!)
    fc_h = 3.20; fc_w = fc_h * 1.301
    fall_couple = _make_anime_cel_plate(
        "MV_FallCouplePlate", os.path.join(plates_d, "mv_fall_couple_hd.png"),
        w=fc_w, h=fc_h, col=col, parent=fall_root, curve_deg=14.0, emit_str=0.96,
        rim_tint=(1.00, 0.56, 0.74), wind_strength=0.17, sunset_wrap=0.16,
        nx=48, nz=40, vg_mode='fall_couple'
    )
    fall_couple.location = (0.0, 0.0, 0.0)

    # 24 SILKY TRANSLUCENT SATIN 3D WIND-RIBBON BANNERS:
    # - 18 wide ribbons sweeping BEHIND couple (Y = +2.2..+11.5m)
    # - 6 sleek gossamer FOREGROUND parallax ribbons strictly in OUTER LATERAL CORRIDORS (|X| >= 2.95m, Y = -2.85..-1.65m -> ZERO face/head occlusion across entire X_cam [-1.65..+1.85] sweep!)
    mat_rib_mint  = _make_silky_wind_ribbon_mat("FallSilkMint",  (0.36, 0.96, 0.74), emit_str=0.88, max_alpha=0.72)
    mat_rib_coral = _make_silky_wind_ribbon_mat("FallSilkCoral", (0.98, 0.44, 0.58), emit_str=0.86, max_alpha=0.72)
    mat_rib_teal  = _make_silky_wind_ribbon_mat("FallSilkTeal",  (0.24, 0.54, 0.64), emit_str=0.68, max_alpha=0.66)
    mat_rib_crim  = _make_silky_wind_ribbon_mat("FallSilkCrim",  (1.00, 0.18, 0.48), emit_str=1.45, max_alpha=0.68)
    mat_rib_fg_m  = _make_silky_wind_ribbon_mat("FallSilkFGMint",  (0.46, 0.98, 0.84), emit_str=1.02, max_alpha=0.38)
    mat_rib_fg_c  = _make_silky_wind_ribbon_mat("FallSilkFGCoral", (1.00, 0.50, 0.68), emit_str=0.98, max_alpha=0.36)

    fg_specs = [
        # (bx, by, w_rib, amp, freq, spd) - geometrically guaranteed |X_proj| > 2.65m clear of couple & faces at all X_cam!
        (-2.98, -1.65, 0.19, 0.25, 0.36, 19.0),
        ( 3.02, -1.65, 0.19, 0.25, 0.38, 20.5),
        (-3.42, -2.25, 0.23, 0.28, 0.34, 22.0),
        ( 3.46, -2.25, 0.23, 0.28, 0.35, 23.2),
        (-3.92, -2.80, 0.26, 0.30, 0.32, 24.5),
        ( 3.96, -2.80, 0.26, 0.30, 0.33, 25.5),
    ]
    ribbons = []
    rib_mats = [mat_rib_mint, mat_rib_coral, mat_rib_teal, mat_rib_mint, mat_rib_coral, mat_rib_crim]
    for ri in range(24):
        is_fg = (ri >= 18)
        if is_fg:
            fg_i = ri - 18
            bx, by, w_rib, amp, freq, spd = fg_specs[fg_i]
            z_len = rng.uniform(16.0, 22.0)
            mt_use = mat_rib_fg_m if (fg_i % 2 == 0) else mat_rib_fg_c
            sp_len = 28.0
        else:
            ang = lerp(-math.pi * 0.72, math.pi * 0.72, (ri / 17.0)) + rng.uniform(-0.08, 0.08)
            dist = rng.uniform(4.2, 11.5)
            bx = dist * math.sin(ang)
            by = abs(dist * math.cos(ang)) + 2.8  # Strictly >= +2.8m behind couple so EEVEE BLENDED origin-sort NEVER draws behind-ribbons over faces!
            w_rib = rng.uniform(0.95, 2.15)
            z_len = rng.uniform(28.0, 38.0)
            amp = rng.uniform(0.55, 1.45)
            freq = rng.uniform(0.22, 0.40)
            mt_use = rib_mats[ri % len(rib_mats)]
            spd = rng.uniform(7.2, 12.2)
            sp_len = 36.0

        # Build ribbon mesh centered at LOCAL (0, 0, pz) and set true world-relative (bx, by, z) on orib.location!
        # CRITICAL FOR EEVEE NEXT: BLENDED transparency sorts by OBJECT ORIGIN distance to camera!
        pts, wds = [], []
        n_pts = 64
        for k in range(n_pts):
            u = k / float(n_pts - 1)
            pz = (u - 0.5) * z_len
            px = amp * math.sin(pz * freq + ri * 1.1)
            py = amp * 0.36 * math.cos(pz * freq * 0.75 - ri)
            pts.append((px, py, pz))
            wds.append(w_rib * (0.65 + 0.35 * math.sin(math.pi * u)))
        mr = _build_silky_banner_mesh(
            f"FallSilkRibM_{ri}", pts, wds,
            face_center_xy=(-bx, (-7.5 if is_fg else -2.0) - by),
        )
        orib = bpy.data.objects.new(f"FallSilkRib_{ri}", mr)
        orib.data.materials.append(mt_use)
        orib.location = (bx, by, 0.0)
        orib.visible_shadow = False
        sub_r = orib.modifiers.new("Smooth", 'SUBSURF'); sub_r.levels = 1; sub_r.render_levels = 1
        link_obj(orib, col); orib.parent = fall_root
        ribbons.append({
            "obj": orib,
            "x0": bx,
            "y0": by,
            "z0": rng.uniform(-sp_len * 0.45, sp_len * 0.45),
            "speed": spd,
            "span": sp_len,
        })

    # FOREGROUND & BACKGROUND PARALLAX PETALS + SOFT AIR WISPS (36 particles sandwiching couple cleanly!)
    mat_fg_petal  = make_pbr_mat("FallFGPetal",  (1.0, 0.44, 0.66, 1.0), 0.0, 0.30, 0.0, emission=(1.0, 0.38, 0.62, 1.0), emission_str=1.45, alpha=0.84)
    mat_fg_mint   = make_pbr_mat("FallFGMint",   (0.42, 0.98, 0.82, 1.0), 0.0, 0.28, 0.0, emission=(0.38, 0.96, 0.80, 1.0), emission_str=1.60, alpha=0.84)
    fg_particles = []
    for pi in range(36):
        is_fg_p = (pi < 22)
        side_s = -1.0 if (pi % 2 == 0) else 1.0
        if is_fg_p:
            # Foreground parallax petals strictly IN FRONT OF couple (Y = -3.4..-1.15m), keeping faces pocket clear!
            px_f = side_s * rng.uniform(1.85, 4.35) if (pi % 3 != 0) else rng.uniform(-2.60, 0.15)
            py_f = rng.uniform(-3.40, -1.15)
            spd_p = rng.uniform(19.0, 30.0)
            sc_p = rng.uniform(0.038, 0.068)
        else:
            # Background depth petals behind couple (Y = +1.4..+5.5m)
            px_f = rng.uniform(-4.80, 4.80)
            py_f = rng.uniform(1.40, 5.50)
            spd_p = rng.uniform(11.0, 18.0)
            sc_p = rng.uniform(0.055, 0.095)
        pz_0 = rng.uniform(-12.0, 12.0)
        bm_fp = bmesh.new()
        vs_pt = [
            bm_fp.verts.new((0.0, 0.0, sc_p * 1.45)),
            bm_fp.verts.new((sc_p * 0.72, 0.02, 0.0)),
            bm_fp.verts.new((0.0, 0.0, -sc_p * 1.15)),
            bm_fp.verts.new((-sc_p * 0.72, -0.02, 0.0)),
        ]
        bm_fp.faces.new(vs_pt)
        bmesh.ops.recalc_face_normals(bm_fp, faces=bm_fp.faces)
        mt_fp = mat_fg_petal if (pi % 2 == 0) else mat_fg_mint
        m_fp = bpy.data.meshes.new(f"FallFGPartM_{pi}"); bm_fp.to_mesh(m_fp); bm_fp.free(); set_smooth(m_fp)
        o_fp = bpy.data.objects.new(f"FallFGPart_{pi}", m_fp)
        o_fp.data.materials.append(mt_fp)
        o_fp.location = (px_f, py_f, pz_0)
        o_fp.visible_shadow = False
        link_obj(o_fp, col); o_fp.parent = fall_root
        fg_particles.append({
            "obj": o_fp, "x0": px_f, "y0": py_f, "z0": pz_0,
            "speed": spd_p, "span": 26.0, "is_streak": False, "phase": rng.uniform(0.0, 6.28),
        })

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
        "roof_boy": roof_boy,
        "roof_bfly": roof_sun_bfly,
        "fall_root": fall_root,
        "fall_couple": fall_couple,
        "ribbons": ribbons,
        "fg_particles": fg_particles,
        "fall_bfly": fall_bfly,
    }


def animate_rooftop_chars(sun_info, t):
    """Drives hair/skirt wind Displace ripples, 1.5% vertical breathing, and ~3.5s blinks on Sunset Rooftop 2.5D characters!"""
    _animate_plate_living(sun_info["roof_girl"], t, wind_speed=2.4, blink_phase=0.35)
    _animate_plate_living(sun_info["roof_boy"],  t, wind_speed=2.0, blink_phase=1.80)


def animate_sunset_fall(sun_info, t, t_fall_start=47.40):
    """Upward foreground+background wind-banner tunnel, parallax petals, and living Wave+Displace fabric/hair/leg motion on Couple!"""
    dt = max(0.0, t - t_fall_start)
    u_prog = clamp01(dt / 5.20)
    c = sun_info["fall_couple"]
    # Buoyant organic freefall S-drift + graceful 3D turn & weightless breathing
    c.location = (
        0.34 * math.sin(dt * 1.18) - 0.12 * math.cos(dt * 0.65),
        0.18 * math.cos(dt * 0.92),
        lerp(0.24, -0.22, u_prog) + 0.22 * math.sin(dt * 1.48),
    )
    c.rotation_euler = (
        math.radians(5.2 * math.sin(dt * 1.05)),
        math.radians(lerp(-9.5, 10.5, smootherstep(u_prog)) + 3.6 * math.cos(dt * 0.95)),
        math.radians(lerp(-8.5, 9.5, smootherstep(u_prog)) + 2.8 * math.sin(dt * 0.80)),
    )
    sc_br = 1.0 + 0.018 * math.sin(dt * 2.35)
    c.scale = (sc_br, 1.0, sc_br)
    _animate_plate_living(c, t, wind_speed=6.4, blink_phase=0.90)
    for rb in sun_info["ribbons"]:
        sp = rb["span"]
        rb["obj"].location = (rb["x0"], rb["y0"], ((rb["z0"] + dt * rb["speed"] + sp * 0.5) % sp) - sp * 0.5)
    for fp in sun_info.get("fg_particles", []):
        sp = fp["span"]
        z_cur = ((fp["z0"] + dt * fp["speed"] + sp * 0.5) % sp) - sp * 0.5
        ph = fp["phase"]
        fp["obj"].location = (fp["x0"] + 0.26 * math.sin(dt * 3.1 + ph), fp["y0"], z_cur)
        fp["obj"].rotation_euler = (dt * 4.8 + ph, dt * 3.4, dt * 5.2 + ph)


# ===========================================================================
# ZONE 8 (52.60s - 67.50s):
#   PART 8A: SAME UNIFIED JAPANESE 1K APARTMENT IN SUNSET ZERO-G MODE (replaces empty pink-arch room 0426!)
#   PART 8B: MIDNIGHT BLUE + NEON MAGENTA NIGHT CLOUD SANCTUARY WITH FRAMELESS FROSTED-GLASS HUD (replaces rigid TV bezel 0501!)
# ===========================================================================
def _make_soft_cloud_mat(name, core_rgb=(0.04, 0.07, 0.24), rim_rgb=(0.98, 0.14, 0.58), max_alpha=0.42):
    """Feathery BLENDED translucent 3D night-cloud shader (ZERO DITHERED sandpaper noise!)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    nt = mat.node_tree; nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    em    = nt.nodes.new("ShaderNodeEmission")
    lw    = nt.nodes.new("ShaderNodeLayerWeight"); lw.inputs["Blend"].default_value = 0.42
    tc    = nt.nodes.new("ShaderNodeTexCoord")
    ns    = nt.nodes.new("ShaderNodeTexNoise")
    ns.inputs["Scale"].default_value = 2.6; ns.inputs["Detail"].default_value = 6.0; ns.inputs["Roughness"].default_value = 0.65
    nt.links.new(tc.outputs["Object"], ns.inputs["Vector"])

    # Soft center-dense, feathered-edge facing opacity modulated by 3D noise
    inv_f = nt.nodes.new("ShaderNodeMath"); inv_f.operation = 'SUBTRACT'; inv_f.inputs[0].default_value = 1.0
    nt.links.new(lw.outputs["Facing"], inv_f.inputs[1])
    pw = nt.nodes.new("ShaderNodeMath"); pw.operation = 'POWER'; pw.inputs[1].default_value = 1.9
    nt.links.new(inv_f.outputs["Value"], pw.inputs[0])
    nr = nt.nodes.new("ShaderNodeMapRange"); nr.clamp = True
    nr.inputs["From Min"].default_value = 0.30; nr.inputs["From Max"].default_value = 0.78
    nr.inputs["To Min"].default_value = 0.32; nr.inputs["To Max"].default_value = 1.0
    nt.links.new(ns.outputs["Fac"], nr.inputs["Value"])
    m1 = nt.nodes.new("ShaderNodeMath"); m1.operation = 'MULTIPLY'
    m2 = nt.nodes.new("ShaderNodeMath"); m2.operation = 'MULTIPLY'; m2.inputs[1].default_value = max_alpha
    nt.links.new(pw.outputs["Value"], m1.inputs[0]); nt.links.new(nr.outputs["Result"], m1.inputs[1])
    nt.links.new(m1.outputs["Value"], m2.inputs[0])

    # Color blends Midnight Blue cloud heart to Neon Magenta backlit grazing rim!
    cmix = nt.nodes.new("ShaderNodeMix"); cmix.data_type = 'RGBA'
    cmix.inputs[6].default_value = (*core_rgb, 1.0)
    cmix.inputs[7].default_value = (*rim_rgb, 1.0)
    nt.links.new(lw.outputs["Facing"], cmix.inputs[0])
    nt.links.new(cmix.outputs[2], em.inputs["Color"])
    em.inputs["Strength"].default_value = 0.62

    mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(m2.outputs["Value"], mx.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mx.inputs[1])
    nt.links.new(em.outputs["Emission"], mx.inputs[2])
    nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])
    return mat


def _build_soft_night_clouds(col, parent, rng):
    """Layered wispy Midnight-Blue & Neon-Magenta cloud banks cradling the frameless Frosted-Glass HUD."""
    mat_c1 = _make_soft_cloud_mat("SancNightCloudBlue", (0.035, 0.068, 0.25), (0.88, 0.14, 0.56), max_alpha=0.46)
    mat_c2 = _make_soft_cloud_mat("SancNightCloudMag",  (0.065, 0.045, 0.28), (1.00, 0.18, 0.62), max_alpha=0.40)

    cloud_specs = [
        # Flanking & cradling the frameless AM Sing Frosted-Glass HUD (-1.10, 6.80, 2.86) cleanly ABOVE floor & BEHIND HUD!
        ((-6.2,  9.8, 2.15), (3.8, 1.8, 1.15), mat_c1),
        (( 4.2, 10.2, 2.10), (3.6, 1.9, 1.10), mat_c2),
        ((-1.2, 11.4, 1.85), (5.8, 2.2, 0.95), mat_c1),
        ((-4.8,  9.6, 1.80), (4.4, 2.0, 0.85), mat_c1),
        (( 3.2,  9.8, 1.80), (4.4, 2.0, 0.85), mat_c2),
        # Strictly ABOVE floor (Z >= 2.6m -> ZERO flat elliptical disc-floor intersections on Frame 39!) & BEHIND L14a/L14b (Y >= 28m)!
        ((-9.2, 28.5, 3.20), (6.0, 2.8, 1.55), mat_c1),
        (( 8.6, 29.0, 3.10), (5.8, 2.8, 1.50), mat_c2),
        ((-2.0, 35.0, 2.95), (8.2, 3.2, 1.45), mat_c1),
        (( 6.5, 37.5, 3.45), (6.8, 3.0, 1.60), mat_c2),
        ((-10.0, 41.0, 5.10), (6.4, 2.8, 1.80), mat_c2),
        # Elevated misty horizon veil bands (Z >= 2.8m -> ZERO floor disc rings, smoothly hides distant horizon transition!)
        ((-16.0, 54.0, 3.10), (13.0, 4.4, 2.20), mat_c1),
        ((  0.0, 58.0, 3.00), (17.0, 4.8, 2.25), mat_c2),
        (( 16.0, 54.0, 3.10), (13.0, 4.4, 2.20), mat_c1),
    ]
    cloud_objs = []
    for ci, (loc, scl, mt) in enumerate(cloud_specs):
        bm = bmesh.new()
        for pi in range(5):
            off = Vector((rng.uniform(-0.48, 0.48), rng.uniform(-0.28, 0.28), rng.uniform(-0.22, 0.26)))
            rad = rng.uniform(0.52, 0.88)
            bmesh.ops.create_icosphere(bm, subdivisions=3, radius=rad, matrix=Matrix.Translation(off))
        m = bpy.data.meshes.new(f"SancNightCloudM_{ci}"); bm.to_mesh(m); bm.free(); set_smooth(m)
        o = bpy.data.objects.new(f"SancNightCloud_{ci}", m)
        o.location = loc; o.scale = scl
        o.data.materials.append(mt)
        o.visible_shadow = False
        link_obj(o, col); o.parent = parent
        cloud_objs.append(o)
    return cloud_objs


def _make_crisp_lyrics_overlay_mat(name, image_path=None, emission_strength=1.52):
    """
    Separated Pure-Emission Crisp PIL Lyrics Layer (ZERO glass blur/roughness/tint!).
    Uses Cubic texture interpolation + BLENDED alpha + LightPath Shadow Ray Bypass.
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    nt = mat.node_tree; nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    em    = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = emission_strength
    tex   = nt.nodes.new("ShaderNodeTexImage")
    tex.extension = 'CLIP'
    tex.interpolation = 'Cubic'
    if image_path and os.path.exists(image_path):
        im = bpy.data.images.load(image_path, check_existing=False)
        im.colorspace_settings.name = 'sRGB'
        tex.image = im
    fade_v = nt.nodes.new("ShaderNodeValue"); fade_v.outputs[0].default_value = 1.0
    al_m   = nt.nodes.new("ShaderNodeMath"); al_m.operation = 'MULTIPLY'; al_m.use_clamp = True
    nt.links.new(tex.outputs["Alpha"], al_m.inputs[0])
    nt.links.new(fade_v.outputs[0], al_m.inputs[1])
    nt.links.new(tex.outputs["Color"], em.inputs["Color"])
    mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(al_m.outputs["Value"], mx.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mx.inputs[1])
    nt.links.new(em.outputs["Emission"], mx.inputs[2])
    lp = nt.nodes.new("ShaderNodeLightPath")
    sh_mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Shadow Ray"], sh_mx.inputs["Fac"])
    nt.links.new(mx.outputs["Shader"], sh_mx.inputs[1])
    nt.links.new(trans.outputs["BSDF"], sh_mx.inputs[2])
    nt.links.new(sh_mx.outputs["Shader"], out.inputs["Surface"])
    return mat, tex, fade_v


def build_dark_teal_bedroom_sanctuary(col, cc0_dir, tex_assets_dir, mv_clips_dir, am_init_img, lyr_init_img=None):
    tex_dir = os.path.join(cc0_dir, "textures")
    rng = random.Random(20260418)

    # -----------------------------------------------------------------------
    # PART 8A: EXACT SAME UNIFIED 1K APARTMENT IN SUNSET ZERO-G MODE (Origin (0, 360, 0)!)
    # Blazing Orange-Coral-Pink sunset shafts through wide-open balcony doors, billowing sheer curtains,
    # levitating personal props, and a frameless translucent Frosted-Glass Apple Music Sing HUD!
    # -----------------------------------------------------------------------
    apt_sunset = build_japanese_1k_apartment(
        col, cc0_dir, tex_assets_dir=tex_assets_dir,
        origin=(0.0, 360.0, 0.0), length=8.4, width=5.2, height=2.95,
        mode='sunset_zero_g',
        laptop_screen_img=os.path.join(tex_assets_dir, "am_base_hd.png"),
        include_ext_skyline=True, prefix="Apt1K_A3Sun"
    )
    bed_root = apt_sunset["root"]

    # Sleek High-Contrast Rose-Plum Frosted-Glass Apple Music Sing HUD (L11) + Separated Crisp 1280x1280 PIL Lyrics Layer!
    mat_am_bed, tex_am_bed, _, _ = make_frosted_hud_mat(
        "AM_SunsetRoomHUDMat", image_path=am_init_img,
        emission_strength=1.42, center_alpha=0.998, edge_feather=0.018,
        frost_tint=(0.010, 0.005, 0.018, 1.0), frost_opacity=0.996,
        shadow_ray_bypass=True, rim_border=0.06,
        contrast_gamma=1.00, dark_tint_add=(0.052, 0.010, 0.024),
        specular_ior=0.06, coat_weight=0.08
    )
    bm_amb = bmesh.new(); uv_amb = bm_amb.loops.layers.uv.new("UVMap")
    hw_b, hh_b = 0.78, 0.44
    cx_b, cy_b, cz_b = -0.14, 4.88, 1.38
    _add_uv_quad(bm_amb, uv_amb, [
        (cx_b - hw_b, cy_b, cz_b - hh_b), (cx_b + hw_b, cy_b, cz_b - hh_b),
        (cx_b + hw_b, cy_b, cz_b + hh_b), (cx_b - hw_b, cy_b, cz_b + hh_b),
    ])
    m_amb = bpy.data.meshes.new("AM_WallBedScreenM"); bm_amb.to_mesh(m_amb); bm_amb.free()
    o_amb = bpy.data.objects.new("AM_WallBedScreen", m_amb); o_amb.data.materials.append(mat_am_bed)
    o_amb.visible_shadow = False
    link_obj(o_amb, col); o_amb.parent = bed_root

    # Dedicated Separated Crisp High-Res PIL Lyrics Quad (+0.010m proud of frosted glass -> ZERO glass blur on JP + 1.6x Romaji!)
    mat_lyr_bed, tex_lyr_bed, _ = _make_crisp_lyrics_overlay_mat("AM_BedLyricsCrispMat", image_path=lyr_init_img, emission_strength=1.55)
    lu0, lu1 = 0.515, 0.975
    lv0, lv1 = 0.050, 0.950
    lx0_b = (cx_b - hw_b) + lu0 * (2.0 * hw_b)
    lx1_b = (cx_b - hw_b) + lu1 * (2.0 * hw_b)
    lz0_b = (cz_b - hh_b) + lv0 * (2.0 * hh_b)
    lz1_b = (cz_b - hh_b) + lv1 * (2.0 * hh_b)
    bm_lb = bmesh.new(); uv_lb = bm_lb.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_lb, uv_lb, [
        (lx0_b, cy_b - 0.010, lz0_b), (lx1_b, cy_b - 0.010, lz0_b),
        (lx1_b, cy_b - 0.010, lz1_b), (lx0_b, cy_b - 0.010, lz1_b),
    ])
    m_lb = bpy.data.meshes.new("AM_BedLyricsCrispM"); bm_lb.to_mesh(m_lb); bm_lb.free()
    o_lb = bpy.data.objects.new("AM_BedLyricsCrisp", m_lb); o_lb.data.materials.append(mat_lyr_bed)
    o_lb.visible_shadow = False
    link_obj(o_lb, col); o_lb.parent = o_amb

    # 100% OPAQUE Album Cover Art Quad parented to AM_WallBedScreen -> ZERO sliding-door mullion cutting girl's face on Frame 34!
    cov_bed_fp = os.path.join(tex_assets_dir, "act3_plates", "am_sanc_cover_opaque.png")
    if os.path.exists(cov_bed_fp):
        mat_cov_b = bpy.data.materials.new("AM_BedCoverOpaqueMat")
        mat_cov_b.use_nodes = True
        cnt_b = mat_cov_b.node_tree; cnt_b.nodes.clear()
        cb_out = cnt_b.nodes.new("ShaderNodeOutputMaterial")
        cb_bs  = cnt_b.nodes.new("ShaderNodeBsdfPrincipled")
        cb_bs.inputs["Base Color"].default_value = (0.01, 0.01, 0.02, 1.0)
        cb_bs.inputs["Roughness"].default_value = 0.08
        cb_bs.inputs["Coat Weight"].default_value = 0.55
        cb_bs.inputs["Coat Roughness"].default_value = 0.06
        cb_bs.inputs["Emission Strength"].default_value = 1.24
        cb_tx = cnt_b.nodes.new("ShaderNodeTexImage"); cb_tx.extension = 'CLIP'
        im_cb = bpy.data.images.load(cov_bed_fp, check_existing=True); im_cb.colorspace_settings.name = 'sRGB'
        cb_tx.image = im_cb
        cnt_b.links.new(cb_tx.outputs["Color"], cb_bs.inputs["Emission Color"])
        cnt_b.links.new(cb_bs.outputs["BSDF"], cb_out.inputs["Surface"])
        cu0_b, cu1_b = 0.1246, 0.4371
        cv0_b, cv1_b = 1.0 - 0.6847, 1.0 - 0.1292
        bx0 = (cx_b - hw_b) + cu0_b * (2.0 * hw_b)
        bx1 = (cx_b - hw_b) + cu1_b * (2.0 * hw_b)
        bz0 = (cz_b - hh_b) + cv0_b * (2.0 * hh_b)
        bz1 = (cz_b - hh_b) + cv1_b * (2.0 * hh_b)
        bm_cbv = bmesh.new(); uv_cbv = bm_cbv.loops.layers.uv.new("UVMap")
        _add_uv_quad(bm_cbv, uv_cbv, [
            (bx0, cy_b - 0.008, bz0), (bx1, cy_b - 0.008, bz0),
            (bx1, cy_b - 0.008, bz1), (bx0, cy_b - 0.008, bz1),
        ])
        m_cbv = bpy.data.meshes.new("AM_BedCoverOpaqueM"); bm_cbv.to_mesh(m_cbv); bm_cbv.free()
        o_cbv = bpy.data.objects.new("AM_BedCoverOpaque", m_cbv)
        o_cbv.data.materials.append(mat_cov_b)
        o_cbv.visible_shadow = False
        link_obj(o_cbv, col); o_cbv.parent = o_amb

    bed_butterflies = build_mv_butterflies(col, bed_root, [
        {"pos": (-1.45, 5.4, 1.85), "scale": 0.14, "yaw":  24, "pitch": 18, "phase": 0.5, "freq": 3.8, "drift": ( 0.06, 0.08, 0.10)},
        {"pos": ( 1.35, 7.2, 2.05), "scale": 0.15, "yaw": -28, "pitch": 20, "phase": 2.1, "freq": 4.0, "drift": (-0.06, 0.08, 0.10)},
        {"pos": (-0.45, 7.8, 1.45), "scale": 0.14, "yaw":  16, "pitch": 22, "phase": 3.7, "freq": 3.5, "drift": ( 0.05, 0.06, 0.08)},
    ], prefix="Act3BedBfly")

    # -----------------------------------------------------------------------
    # PART 8B: MIDNIGHT BLUE + NEON MAGENTA NIGHT CLOUD SANCTUARY (Origin (0, 440, 0), L13-L14!)
    # DELETED rigid TV bezel, 8.4m columns, 6.28m plinth & neon frame bars ->
    # FRAMELESS TRANSLUCENT FROSTED-GLASS HUD melting smoothly into layered 3D night clouds!
    # -----------------------------------------------------------------------
    sanc_root = bpy.data.objects.new("Zone8B_VioletSanc_Root", None)
    sanc_root.location = (0.0, 440.0, 0.0)
    link_obj(sanc_root, col)

    mat_ind_fl = make_cc0_pbr_mat(
        "IndSancFloor", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.24, 0.24, 0.24), tint=(0.012, 0.020, 0.085, 1.0), tint_fac=0.92,
        rough_mult=0.18, rough_add=0.04, normal_str=0.22, coat=0.90, coat_rough=0.08, val_boost=1.40
    )
    _fl_nt = mat_ind_fl.node_tree
    _fl_bs = _fl_nt.nodes["Principled BSDF"]
    _fl_bs.inputs["Metallic"].default_value = 0.26
    _fl_bs.inputs["Specular IOR Level"].default_value = 0.68
    # Smooth horizon-distance indigo-sky melt gradient matching sky horizon color (0.020, 0.042, 0.235) -> ZERO sharp horizon cut line on Frame 39!
    _f_tc = _fl_nt.nodes.new("ShaderNodeTexCoord")
    _f_sep = _fl_nt.nodes.new("ShaderNodeSeparateXYZ")
    _f_mr = _fl_nt.nodes.new("ShaderNodeMapRange"); _f_mr.clamp = True; _f_mr.interpolation_type = 'SMOOTHSTEP'
    _f_mr.inputs["From Min"].default_value = 32.0; _f_mr.inputs["From Max"].default_value = 145.0
    _f_mr.inputs["To Min"].default_value = 0.04;   _f_mr.inputs["To Max"].default_value = 1.08
    _fl_nt.links.new(_f_tc.outputs["Object"], _f_sep.inputs["Vector"])
    _fl_nt.links.new(_f_sep.outputs["Y"], _f_mr.inputs["Value"])
    _fl_bs.inputs["Emission Color"].default_value = (0.020, 0.042, 0.235, 1.0)
    _fl_nt.links.new(_f_mr.outputs["Result"], _fl_bs.inputs["Emission Strength"])

    mat_ind_col = make_pbr_mat("IndSancCol",  (0.022, 0.036, 0.145, 1.0), metallic=0.24, roughness=0.45, coat=0.08, coat_rough=0.28)
    mat_mag_ed  = make_pbr_mat("IndMagEdge",  (1.00, 0.14, 0.58, 1.0), 0.0, 0.2, 0.0, emission=(1.00, 0.12, 0.56, 1.0), emission_str=2.3)
    mat_ice_ed  = make_pbr_mat("IndIceEdge",  (0.32, 0.62, 1.00, 1.0), 0.0, 0.2, 0.0, emission=(0.28, 0.58, 1.00, 1.0), emission_str=1.9)
    mat_floor_l = make_pbr_mat("IndFloorLine",(0.08, 0.12, 0.26, 1.0), metallic=0.80, roughness=0.28, coat=0.16)

    bm_sf, bm_sc, bm_me, bm_ie = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    _add_box(bm_sf, 0.0, 120.0, -0.04, 280.0, 440.0, 0.24)
    add_reflection_plane("IndSancFloorReflPlane", col, (0.0, 22.0, 0.08), 64.0, 80.0, parent=sanc_root, influence_dist=5.0)
    for side in (-1.0, 1.0):
        for py in (-12.0, -4.0, 4.0, 12.0, 18.0):
            _add_box(bm_sc, side * 16.5, py, 8.50, 1.35, 1.85, 17.20)
            bm_e = bm_me if (int(abs(py)) % 8 == 4) else bm_ie
            _add_box(bm_e, side * 15.78, py - 0.80, 8.20, 0.10, 0.10, 15.80)
        _add_box(bm_sc, side * 16.5, 3.0, 16.80, 1.45, 34.0, 1.20)
    for ix in range(-18, 19):
        hx = ix * 4.6 + rng.uniform(-0.8, 0.8)
        hy = rng.uniform(54.0, 76.0)
        z_top = rng.uniform(0.65, 1.85)
        _add_box(bm_sc, hx, hy, 0.5 * (z_top - 4.0), rng.uniform(3.4, 5.8), 4.6, z_top + 4.0)

    for nm, bmx, mt in [
        ("IndSancFloorM", bm_sf, mat_ind_fl),
        ("IndSancColsM",  bm_sc, mat_ind_col),
        ("IndMagEdgesM",  bm_me, mat_mag_ed),
        ("IndIceEdgesM",  bm_ie, mat_ice_ed),
    ]:
        bmesh.ops.recalc_face_normals(bmx, faces=bmx.faces)
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free()
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        link_obj(o, col); o.parent = sanc_root

    # Soft Layered BLENDED 3D Midnight-Blue & Neon-Magenta Clouds!
    sanc_clouds = _build_soft_night_clouds(col, sanc_root, rng)

    # TRUE 3D CHAMFERED SMOKED-GLASS MONOLITH (Frame 38 - 62.45s):
    # - Real 0.088m 3D chamfered glass slab + slim 0.024m machined brushed metallic-glass perimeter edge (ZERO thick blurry white 2D halo!)
    # - Natural +10.0 deg 3D yaw perspective angle + atmospheric rose-magenta & cool-indigo glow spill onto nearby Sanctuary clouds & floor!
    # - Separated Layer 1 (clean dark smoked backdrop + left UI) + Opaque 4K Cover Art + Layer 2 (1280x1280 crisp PIL lyrics overlay)!
    mx_c, my_c, mz_c = -0.95, 6.80, 2.92
    mw_s, mh_s, md_s = 5.20, 2.925, 0.088
    am_mono_root = bpy.data.objects.new("AM_Monolith_Root", None)
    am_mono_root.location = (mx_c, my_c, mz_c)
    am_mono_root.rotation_euler = (0.0, 0.0, math.radians(10.0))
    link_obj(am_mono_root, col); am_mono_root.parent = sanc_root

    # 1. Solid 3D Chamfered Smoked-Glass Slab Body (real physical thickness + crisp specular bevel, blocks rear butterflies!)
    mat_slab = make_pbr_mat(
        "AM_MonolithGlassSlabMat", (0.012, 0.014, 0.044, 1.0),
        metallic=0.28, roughness=0.10, coat=1.0, coat_rough=0.04, spec=0.85
    )
    o_slab = _make_beveled_box("AM_MonolithGlassSlab", (0.0, 0.0, 0.0), (mw_s, md_s, mh_s), mat_slab, col, am_mono_root, bev_w=0.018)
    o_slab.visible_shadow = False

    # 2. Slim Razor-Crisp 3D Chamfered Metallic-Glass Perimeter Frame (0.024m slim architectural rim catching crisp specular highlights!)
    mat_rim_edge = make_pbr_mat(
        "AM_MonolithSlimEdgeMat", (0.28, 0.34, 0.56, 1.0),
        metallic=0.84, roughness=0.14, coat=1.0, coat_rough=0.05,
        emission=(0.48, 0.60, 0.96, 1.0), emission_str=0.38
    )
    fw_t = 0.024
    fd_t = md_s + 0.008
    for fnm, floc, fdim in (
        ("AM_MonoEdgeTop", (0.0, 0.0,  mh_s * 0.5 + fw_t * 0.45), (mw_s + fw_t * 1.9, fd_t, fw_t)),
        ("AM_MonoEdgeBot", (0.0, 0.0, -mh_s * 0.5 - fw_t * 0.45), (mw_s + fw_t * 1.9, fd_t, fw_t)),
        ("AM_MonoEdgeL",   (-mw_s * 0.5 - fw_t * 0.45, 0.0, 0.0), (fw_t, fd_t, mh_s + fw_t * 0.1)),
        ("AM_MonoEdgeR",   ( mw_s * 0.5 + fw_t * 0.45, 0.0, 0.0), (fw_t, fd_t, mh_s + fw_t * 0.1)),
    ):
        o_fe = _make_beveled_box(fnm, floc, fdim, mat_rim_edge, col, am_mono_root, bev_w=0.006)
        o_fe.visible_shadow = False

    # 3. Front Clean Backdrop Quad (ZERO blurry white rim_border=0.0 -> flush inside slim 3D metallic-glass bezel!)
    mat_am_sanc, tex_am_sanc, am_sanc_fade, _ = make_frosted_hud_mat(
        "AM_CloudFrostedHUDMat", image_path=am_init_img,
        emission_strength=1.32, center_alpha=0.99, edge_feather=0.006,
        frost_tint=(0.012, 0.014, 0.048, 1.0), frost_opacity=0.92,
        shadow_ray_bypass=True, rim_border=0.0,
        specular_ior=0.08, coat_weight=0.14
    )
    y_front = -md_s * 0.5 - 0.002
    bm_ams = bmesh.new(); uv_ams = bm_ams.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_ams, uv_ams, [
        (-mw_s * 0.498, y_front, -mh_s * 0.498),
        ( mw_s * 0.498, y_front, -mh_s * 0.498),
        ( mw_s * 0.498, y_front,  mh_s * 0.498),
        (-mw_s * 0.498, y_front,  mh_s * 0.498),
    ])
    m_ams = bpy.data.meshes.new("AM_MonolithSancM"); bm_ams.to_mesh(m_ams); bm_ams.free()
    o_ams = bpy.data.objects.new("AM_MonolithSanc", m_ams); o_ams.data.materials.append(mat_am_sanc)
    o_ams.visible_shadow = False
    link_obj(o_ams, col); o_ams.parent = am_mono_root

    # 4. 100% OPAQUE Album Cover Art Quad parented cleanly to AM_Monolith_Root (moves in lockstep with +10 deg 3D yaw!)
    cov_op_fp = os.path.join(tex_assets_dir, "act3_plates", "am_sanc_cover_opaque.png")
    if os.path.exists(cov_op_fp):
        mat_cov_op = bpy.data.materials.new("AM_SancCoverOpaqueMat")
        mat_cov_op.use_nodes = True
        cnt_c = mat_cov_op.node_tree; cnt_c.nodes.clear()
        c_out = cnt_c.nodes.new("ShaderNodeOutputMaterial")
        c_bs  = cnt_c.nodes.new("ShaderNodeBsdfPrincipled")
        c_bs.inputs["Base Color"].default_value = (0.01, 0.01, 0.02, 1.0)
        c_bs.inputs["Roughness"].default_value = 0.08
        c_bs.inputs["Coat Weight"].default_value = 0.55
        c_bs.inputs["Coat Roughness"].default_value = 0.06
        c_bs.inputs["Emission Strength"].default_value = 1.24
        c_tx = cnt_c.nodes.new("ShaderNodeTexImage"); c_tx.extension = 'CLIP'
        im_c = bpy.data.images.load(cov_op_fp, check_existing=False); im_c.colorspace_settings.name = 'sRGB'
        c_tx.image = im_c
        cnt_c.links.new(c_tx.outputs["Color"], c_bs.inputs["Emission Color"])
        cnt_c.links.new(c_bs.outputs["BSDF"], c_out.inputs["Surface"])

        cu0_s, cu1_s = 0.1246, 0.4371
        cv0_s, cv1_s = 1.0 - 0.6847, 1.0 - 0.1292
        cx0 = -mw_s * 0.498 + cu0_s * (mw_s * 0.996)
        cx1 = -mw_s * 0.498 + cu1_s * (mw_s * 0.996)
        cz0 = -mh_s * 0.498 + cv0_s * (mh_s * 0.996)
        cz1 = -mh_s * 0.498 + cv1_s * (mh_s * 0.996)
        bm_cov = bmesh.new(); uv_cov = bm_cov.loops.layers.uv.new("UVMap")
        _add_uv_quad(bm_cov, uv_cov, [
            (cx0, y_front - 0.004, cz0), (cx1, y_front - 0.004, cz0),
            (cx1, y_front - 0.004, cz1), (cx0, y_front - 0.004, cz1),
        ])
        m_cov = bpy.data.meshes.new("AM_SancCoverOpaqueM"); bm_cov.to_mesh(m_cov); bm_cov.free()
        o_cov = bpy.data.objects.new("AM_SancCoverOpaque", m_cov)
        o_cov.data.materials.append(mat_cov_op)
        o_cov.visible_shadow = False
        link_obj(o_cov, col); o_cov.parent = am_mono_root

    # 5. Separated Crisp High-Res 1280x1280 PIL Lyrics Layer (+0.007m proud of glass face -> ZERO glass blur!)
    mat_lyr_sanc, tex_lyr_sanc, am_lyr_sanc_fade = _make_crisp_lyrics_overlay_mat(
        "AM_SancLyricsCrispMat", image_path=lyr_init_img, emission_strength=1.56
    )
    lx0_s = -mw_s * 0.498 + 0.515 * (mw_s * 0.996)
    lx1_s = -mw_s * 0.498 + 0.975 * (mw_s * 0.996)
    lz0_s = -mh_s * 0.498 + 0.050 * (mh_s * 0.996)
    lz1_s = -mh_s * 0.498 + 0.950 * (mh_s * 0.996)
    bm_ls = bmesh.new(); uv_ls = bm_ls.loops.layers.uv.new("UVMap")
    _add_uv_quad(bm_ls, uv_ls, [
        (lx0_s, y_front - 0.007, lz0_s), (lx1_s, y_front - 0.007, lz0_s),
        (lx1_s, y_front - 0.007, lz1_s), (lx0_s, y_front - 0.007, lz1_s),
    ])
    m_ls = bpy.data.meshes.new("AM_SancLyricsCrispM"); bm_ls.to_mesh(m_ls); bm_ls.free()
    o_ls = bpy.data.objects.new("AM_SancLyricsCrisp", m_ls); o_ls.data.materials.append(mat_lyr_sanc)
    o_ls.visible_shadow = False
    link_obj(o_ls, col); o_ls.parent = am_mono_root

    # 6. Physical Atmospheric Spill Lights from 3D Glass Monolith onto nearby Sanctuary clouds & obsidian floor!
    for sp_nm, sp_loc, sp_rot, sp_sx, sp_sy, sp_en, sp_col in (
        ("AM_MonoSpillBack",  (0.0,  0.35,  0.0), (math.radians(-90.0), 0.0, 0.0), 4.6, 2.4, 240.0, (0.98, 0.24, 0.62)),
        ("AM_MonoSpillFloor", (0.0, -0.30, -1.6), (0.0, 0.0, 0.0),                 4.8, 1.4, 180.0, (0.64, 0.36, 0.98)),
        ("AM_MonoEdgeKeyL",   (-3.6, -1.4,  0.6), (math.radians(-68.0), 0.0, math.radians(-58.0)), 1.4, 3.2, 210.0, (0.56, 0.78, 1.00)),
    ):
        l_sp = bpy.data.lights.new(sp_nm, type='AREA')
        l_sp.shape = 'RECTANGLE'; l_sp.size = sp_sx; l_sp.size_y = sp_sy
        l_sp.energy = sp_en; l_sp.color = sp_col; l_sp.use_shadow = False
        o_sp = bpy.data.objects.new(sp_nm, l_sp)
        o_sp.location = sp_loc; o_sp.rotation_euler = sp_rot
        o_sp.visible_camera = False; o_sp.visible_glossy = True
        link_obj(o_sp, col); o_sp.parent = am_mono_root

    # Distant Midnight Skyline LED Tower pushed far back to (14.5, 42.0, 4.6) -> blurred softly by shallow DoF!
    bb_sanc_mv = build_architectural_billboard(
        "BBAct3SancMV", col, w=6.00, h=3.38,
        image_path=os.path.join(mv_clips_dir, "act3_4", "f_0001.jpg"),
        truss_style='rooftop_tower', leg_height=2.8, emission_strength=0.88,
        spill_color=(1.00, 0.18, 0.62), spill_energy=110.0, parent=sanc_root
    )
    bb_sanc_mv["root"].location = (14.50, 42.00, 4.60)
    bb_sanc_mv["root"].rotation_euler = (0.0, 0.0, math.radians(-26.0))

    # Keep ALL foreground Sanctuary butterflies cleanly OUTSIDE the 3D Glass Monolith silhouette (ZERO clipping/overlap on Frame 38!)
    sanc_bfly_specs = [
        {"pos": (-5.8,  5.2, 3.8), "scale": 0.21, "yaw":  24, "pitch": 18, "phase": 0.4, "freq": 3.5, "drift": ( 0.06, 0.08, 0.10)},
        {"pos": ( 4.8,  5.4, 4.9), "scale": 0.20, "yaw": -22, "pitch": 20, "phase": 1.6, "freq": 3.8, "drift": (-0.06, 0.08, 0.12)},
        {"pos": (-5.2,  8.2, 1.8), "scale": 0.19, "yaw":  18, "pitch": 16, "phase": 2.9, "freq": 3.4, "drift": ( 0.06, 0.06, 0.10)},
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

    # Midnight Blue + Neon Magenta Sanctuary Atmospheric Spots (visible_glossy=True -> shimmering obsidian floor reflections with RT=OFF!)
    for si, (sx, sy, sz, scol, sen) in enumerate((
        (-4.5,  2.0, 10.5, (0.24, 0.48, 1.00), 420.0),
        ( 4.5, 16.0, 11.2, (1.00, 0.14, 0.58), 440.0),
        (-1.1,  6.2,  5.8, (0.96, 0.18, 0.66), 320.0),
        ( 2.8, 28.0,  9.5, (0.38, 0.52, 1.00), 480.0),
    )):
        ld = bpy.data.lights.new(f"IndSancSpot_{si}", type='SPOT')
        ld.energy = sen; ld.spot_size = math.radians(92.0); ld.spot_blend = 0.72; ld.color = scol
        ld.use_shadow = False
        lo = bpy.data.objects.new(f"IndSancSpot_{si}", ld)
        lo.location = (sx, sy, sz)
        lo.visible_glossy = True; lo.visible_camera = False
        link_obj(lo, col); lo.parent = sanc_root

    # Dedicated Glossy Magenta & Ice-Blue Horizon Floor Shimmer Strips (zero-shadow, pure specular on mirror floor!)
    for sg_nm, sg_loc, sg_rot, sg_sx, sg_sy, sg_en, sg_col in (
        ("IndFloorGlossHUD",  (-1.1,  9.2, 2.8), (math.radians(72.0), 0.0, 0.0), 6.2, 3.4, 240.0, (0.96, 0.24, 0.66)),
        ("IndFloorGlossSkyL", (-8.0, 32.0, 5.5), (math.radians(65.0), 0.0, 0.0), 14.0, 4.5, 360.0, (0.24, 0.44, 1.00)),
        ("IndFloorGlossSkyR", ( 8.0, 34.0, 5.5), (math.radians(65.0), 0.0, 0.0), 14.0, 4.5, 360.0, (1.00, 0.16, 0.60)),
    ):
        l_sg = bpy.data.lights.new(sg_nm, type='AREA')
        l_sg.shape = 'RECTANGLE'; l_sg.size = sg_sx; l_sg.size_y = sg_sy
        l_sg.energy = sg_en; l_sg.color = sg_col; l_sg.use_shadow = False
        o_sg = bpy.data.objects.new(sg_nm, l_sg)
        o_sg.location = sg_loc; o_sg.rotation_euler = sg_rot
        o_sg.visible_camera = False; o_sg.visible_diffuse = False; o_sg.visible_glossy = True
        link_obj(o_sg, col); o_sg.parent = sanc_root

    return {
        "bed_root": bed_root,
        "apt_sunset": apt_sunset,
        "tex_am_bed": tex_am_bed,
        "tex_lyr_bed": tex_lyr_bed,
        "am_bed_obj": o_amb,
        "bed_bfly": bed_butterflies,
        "sanc_root": sanc_root,
        "sanc_clouds": sanc_clouds,
        "tex_am_sanc": tex_am_sanc,
        "tex_lyr_sanc": tex_lyr_sanc,
        "am_sanc_fade": am_sanc_fade,
        "am_lyr_sanc_fade": am_lyr_sanc_fade,
        "am_sanc_obj": am_mono_root,
        "bb_sanc_mv": bb_sanc_mv,
        "sanc_bfly": sanc_butterflies,
        "emissive_mats": [(mat_mag_ed, 2.3), (mat_ice_ed, 1.9)],
    }
